import os
import time
import random
import hmac
import streamlit as st
from debate_engine import Engine, DebateError, CloudflareError, ORDER, CATEGORIES, is_user, choose_category

st.set_page_config(page_title='Debate Arena AI', page_icon='🎙️', layout='wide')

def config(name, default=''):
    try:
        return st.secrets.get(name, os.getenv(name, default))
    except Exception:
        return os.getenv(name, default)

st.title('Debate Arena · AI')
st.caption('ASIAN DEBATE / 3 VS 3 / LIVE AI PRACTICE · Cloudflare edition 3.0')
key = str(config('CLOUDFLARE_API_TOKEN')).strip()
account_id = str(config('CLOUDFLARE_ACCOUNT_ID')).strip()
code = str(config('CLUB_ACCESS_CODE'))
if not key or not account_id or not code or str(config('ADULT_APPROVED')).lower() != 'true' or str(config('PROVIDER_APPROVED_FOR_STUDENTS')).lower() != 'true':
    st.info('管理者による初期設定が必要です。顧問・保護者による利用条件・安全性の確認、API設定、部活用アクセスコードが必要です。')
    st.stop()
if not st.session_state.get('authorized'):
    st.write('部活用の練習サイトです。AIの出力には誤りがあり得ます。')
    st.write('入力したスピーチは生成・安全チェックのためCloudflare Workers AIに送信されます。氏名、学校名、連絡先など個人情報は入力しないでください。')
    with st.form('access'):
        attempt = st.text_input('部活用アクセスコード', type='password')
        consent = st.checkbox('保護者の同意を得ており、利用上の注意を理解しました（13歳以上）')
        if st.form_submit_button('Enter'):
            if consent and hmac.compare_digest(attempt.encode(), code.encode()):
                st.session_state.authorized=True
                st.rerun()
            else:
                st.error('アクセスコードと同意を確認してください。')
    st.stop()

try:
    engine = Engine(key, account_id, str(config('CLOUDFLARE_MODEL','@cf/openai/gpt-oss-20b')), int(config('DAILY_GENERATION_LIMIT',150)))
except (DebateError, ValueError):
    st.error('管理者にAccount ID、モデル、利用上限の設定を確認してもらってください。')
    st.stop()
ss=st.session_state
for k,v in {'phase':'setup','seen':[],'history':[],'index':0,'bot':None,'vocab':None,'judge':None,'calls':0,'notes':'','deadline':None,'remaining':1200,'match_id':0}.items():
    if k not in ss: ss[k]=v

def show_api_error(exc):
    # Do not display raw API errors, request content, headers, or credentials.
    status = exc.status if isinstance(exc, CloudflareError) else None
    code = exc.code if isinstance(exc, CloudflareError) else None
    if status == 'TIMEOUT': reason = 'TIMEOUT: AIの応答が時間内に届きませんでした。'
    elif status == 'CONNECTION': reason = 'CONNECTION: AIサーバーに接続できませんでした。'
    elif status == 401: reason = '401: API Tokenの認証に失敗しました。'
    elif status == 403: reason = '403: 権限、利用条件、または無料プラン対象モデルかを確認してください。'
    elif status == 404: reason = '404: Account IDまたはモデルを確認してください。'
    elif status == 429 and str(code) == '3036': reason = '429: 本日のCloudflare無料枠を使い切りました。'
    elif status == 429: reason = '429: 無料枠、混雑、またはリクエスト頻度の上限です。'
    elif status == 400: reason = '400: APIリクエストの設定を確認してください。'
    elif isinstance(status,int) and status >= 500: reason = '5xx: AIサービス側の一時的な問題です。'
    elif status == 'FORMAT': reason = 'FORMAT: AIサービスから予期しない形式の応答がありました。'
    else: reason = 'APP ERROR: アプリ内部の処理に失敗しました。'
    st.error(reason + ' 管理者に確認を依頼してください。')

def api(fn,*args):
    if ss.calls >= 16:
        st.warning('この試合のAI利用回数上限に達しました。')
        return None
    ss.calls += 1
    try:
        with st.spinner('AI is thinking…'):
            return fn(*args)
    except DebateError as e:
        st.warning(str(e))
    except Exception as e:
        show_api_error(e)
    return None

def set_timer(seconds):
    ss.deadline=None; ss.remaining=seconds

def advance():
    ss.index += 1; ss.bot=None
    if ss.index == len(ORDER):
        ss.phase='result'; set_timer(0)
    else:
        set_timer(240 if ORDER[ss.index][1]=='Reply' else 300)

def load_bot():
    if ss.phase=='match' and not is_user(ss.side,ss.role,ORDER[ss.index]) and ss.bot is None:
        s,r=ORDER[ss.index]
        ss.bot=api(engine.speech,ss.motion,ss.difficulty,s,r,ss.history)

@st.fragment(run_every=1)
def timer(seconds):
    if ss.deadline is not None:
        ss.remaining=max(0,int(ss.deadline-time.monotonic()+0.999))
        if not ss.remaining: ss.deadline=None
    m,s=divmod(ss.remaining,60)
    st.metric('Time remaining',f'{m:02d}:{s:02d}')
    a,b=st.columns(2)
    if a.button('Pause' if ss.deadline else 'Start',key='timer_toggle',disabled=ss.remaining==0):
        ss.deadline=None if ss.deadline is not None else time.monotonic()+ss.remaining
        st.rerun(scope='fragment')
    if b.button('Reset',key='timer_reset'):
        set_timer(seconds); st.rerun(scope='fragment')

GUIDES={
'Construct': 'Stance → Definition / model (if needed) → Rebuttal (OPP) → Assertion → Reason → Mechanism → Example → Impact.\n\n**Our first argument is that …** / **By X, we mean …**',
'Attacker':'Rebuttal → Reconstruction → Second argument (claim, reason, mechanism, example, impact) → Comparison.\n\n**They argued that … However, …** / **Our first speaker has demonstrated …**',
'Whip':'Roadmap → Clash 1 and Clash 2 (importance, both sides, rebuttal, comparison, impact) → Conclusion. No new argument.\n\n**The central clash is whether …** / **Even if their claim is true, our impact is greater because …**',
'Reply':'Introduction → Two decisive clashes → Weighing → Verdict. No new argument or rebuttal.\n\n**The decisive difference between the two sides is …**'}

def optional_help():
    with st.expander('Optional Help · 役割別テンプレート'):
        role='Reply' if ss.phase=='match' and ORDER[ss.index][1]=='Reply' and is_user(ss.side,ss.role,ORDER[ss.index]) else ss.role
        st.markdown(GUIDES[role]); st.markdown('**Rebuttal:** no link / not unique / not important / even if.\n\n**Weighing:** magnitude / probability / severity / scale / timeframe / reversibility.')
    with st.expander('Motion Vocabulary · 論題別用語集'):
        if ss.vocab is None:
            if st.button('Generate vocabulary',key='vocab_gen'):
                ss.vocab=api(engine.vocabulary,ss.motion,ss.category,ss.difficulty)
        if ss.vocab:
            st.text(ss.vocab)
            st.download_button('Save vocabulary (.txt)',ss.vocab,file_name='motion_vocabulary.txt',mime='text/plain')
    with st.expander('Debate Notes'):
        st.text_area('自分用メモ（AIには送信しません）',key='notes',height=180)
    if ss.history:
        with st.expander('Speech archive · 発表済みスピーチ'):
            for h in ss.history:
                st.markdown(f"**{h['side']} · {h['role']} {'(YOU)' if h['user'] else '(AI)'}**")
                st.write(h['speech']); st.divider()

if ss.phase=='setup':
    st.subheader('Choose your role')
    role=st.radio('Role',['Construct','Attacker','Whip'],index=2,horizontal=True)
    category=st.selectbox('Motion category',['Random']+CATEGORIES)
    difficulty=st.radio('Difficulty',['Basic','Tournament','Advanced'],horizontal=True)
    if st.button('Start random debate →',type='primary',use_container_width=True):
        ss.calls=0
        cat=choose_category(category)
        item=api(engine.motion,cat,difficulty,ss.seen)
        if item:
            ss.seen=(ss.seen+[item['motion']])[-40:]
            ss.motion=item['motion']; ss.japanese=item['japanese']; ss.category=cat; ss.difficulty=difficulty; ss.role=role; ss.side=random.choice(['GOV','OPP'])
            ss.history=[]; ss.index=0; ss.bot=None; ss.vocab=None; ss.judge=None; ss.notes=''; ss.match_id+=1; ss.phase='prep'; set_timer(1200); st.rerun()
    st.stop()

left,right=st.columns([4,1])
left.caption(f'{ss.category}  /  {ss.difficulty}  /  YOU: {ss.side} · {ss.role}')
if right.button('New match'):
    ss.phase='setup'; ss.deadline=None; st.rerun()
st.header(ss.motion)
with st.expander('日本語訳'):
    st.write(ss.japanese)

if ss.phase=='prep':
    st.subheader('Preparation'); timer(1200)
    st.write('Prepare your case, potential responses and comparison criteria.')
    if st.button('Begin debate →',type='primary',use_container_width=True):
        ss.phase='match'; set_timer(300); ss.bot_pending=True; st.rerun()
    optional_help()
elif ss.phase=='match':
    st.progress(ss.index/len(ORDER),text=f'Speech {ss.index+1} / {len(ORDER)}')
    st.caption(' → '.join(f'{s} {r}' + (' ●' if i==ss.index else '') for i,(s,r) in enumerate(ORDER)))
    s,r=ORDER[ss.index]; you=is_user(ss.side,ss.role,(s,r))
    st.subheader(f'{s} · {r} — '+('YOUR TURN' if you else 'AI TEAMMATE' if s==ss.side else 'AI OPPONENT'))
    if you:
        timer(240 if r=='Reply' else 300)
        st.write('スピーチを声に出して練習し、AIに分析してほしい内容を入力してください。音声の自動認識は未対応です。')
        with st.form(f'speech_{ss.match_id}_{ss.index}'):
            text=st.text_area('Your speech / transcript',height=220,max_chars=5000)
            if st.form_submit_button('Submit speech & continue →',type='primary',use_container_width=True):
                if not text.strip():
                    st.warning('AIの反論・評価に必要なため、英文またはスピーチの要点を入力してください。')
                else:
                    try:
                        engine.moderate(text)
                        ss.history.append({'side':s,'role':r,'user':True,'speech':text.strip()}); advance(); ss.bot_pending=True; st.rerun()
                    except DebateError as e: st.warning(str(e))
                    except Exception as e: show_api_error(e)
    else:
        if ss.pop('bot_pending',False) and ss.bot is None:
            load_bot()
        if ss.bot is None:
            st.warning('スピーチがまだ生成されていません。')
            if st.button('Retry AI speech',type='primary'):
                load_bot()
        if ss.bot is not None:
            st.text(ss.bot)
            st.caption(f'{len(ss.bot.split())} words')
            if st.button('Next speaker →',type='primary',use_container_width=True):
                ss.history.append({'side':s,'role':r,'user':False,'speech':ss.bot}); advance(); ss.bot_pending=True; st.rerun()
    optional_help()
else:
    st.success('Match complete')
    if ss.judge is None:
        if st.button('Get AI judge feedback',type='primary',use_container_width=True):
            ss.judge=api(engine.judge,ss.motion,ss.side,ss.role,ss.history)
    if ss.judge:
        st.text(ss.judge)
        st.download_button('Save feedback (.txt)',ss.judge,file_name='debate_feedback.txt',mime='text/plain')
    optional_help()
    if st.button('Practice another motion →',use_container_width=True):
        ss.phase='setup'; st.rerun()

st.caption('AI practice only · AI can make mistakes · Report problems to your club supervisor.')
