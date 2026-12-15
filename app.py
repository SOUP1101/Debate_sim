import os
import time
import random
import hmac
import streamlit as st
from debate_engine import Engine, DebateError, ORDER, CATEGORIES, is_user, choose_category

st.set_page_config(page_title='Debate Arena AI', page_icon='🎙️', layout='wide')

def config(name, default=''):
    try:
        return st.secrets.get(name, os.getenv(name, default))
    except Exception:
        return os.getenv(name, default)

st.title('Debate Arena · AI')
st.caption('ASIAN DEBATE / 3 VS 3 / LIVE AI PRACTICE')
key = str(config('OPENAI_API_KEY'))
code = str(config('CLUB_ACCESS_CODE'))
if not key or not code or str(config('ADULT_APPROVED')).lower() != 'true':
    st.info('管理者による初期設定が必要です。顧問・保護者の承認、API設定、部活用アクセスコードを用意してください。')
    st.stop()
if not st.session_state.get('authorized'):
    st.write('部活用の練習サイトです。AIの出力には誤りがあり得ます。')
    st.write('入力したスピーチは生成・安全チェックのためAIサービスに送信されます。氏名、学校名、連絡先など個人情報は入力しないでください。')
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

engine = Engine(key, str(config('OPENAI_MODEL','gpt-4.1-mini')), int(config('DAILY_GENERATION_LIMIT',150)))
ss=st.session_state
for k,v in {'phase':'setup','seen':[],'history':[],'index':0,'bot':None,'vocab':None,'judge':None,'calls':0,'notes':'','deadline':None,'remaining':1200,'match_id':0}.items():
    if k not in ss: ss[k]=v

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
    except Exception:
        st.error('AIに接続できませんでした。管理者にAPIキー、モデル、利用上限、接続状況の確認を依頼してください。')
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
        ss.deadline=None if ss.deadline else time.monotonic()+ss.remaining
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
            st.markdown(ss.vocab)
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
        ss.phase='match'; set_timer(300); load_bot(); st.rerun()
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
            text=st.text_area('Your speech / transcript',height=220,max_chars=10000)
            if st.form_submit_button('Submit speech & continue →',type='primary',use_container_width=True):
                if not text.strip():
                    st.warning('AIの反論・評価に必要なため、英文またはスピーチの要点を入力してください。')
                else:
                    try:
                        engine.moderate(text)
                        ss.history.append({'side':s,'role':r,'user':True,'speech':text.strip()}); advance(); load_bot(); st.rerun()
                    except DebateError as e: st.warning(str(e))
                    except Exception: st.error('安全チェックに接続できませんでした。再試行してください。')
    elif ss.bot is None:
        st.warning('スピーチがまだ生成されていません。')
        if st.button('Retry AI speech',type='primary'):
            load_bot(); st.rerun()
    else:
        st.markdown(ss.bot)
        st.caption(f'{len(ss.bot.split())} words')
        if st.button('Next speaker →',type='primary',use_container_width=True):
            ss.history.append({'side':s,'role':r,'user':False,'speech':ss.bot}); advance(); load_bot(); st.rerun()
    optional_help()
else:
    st.success('Match complete')
    if ss.judge is None:
        if st.button('Get AI judge feedback',type='primary',use_container_width=True):
            ss.judge=api(engine.judge,ss.motion,ss.side,ss.role,ss.history)
    if ss.judge:
        st.markdown(ss.judge)
        st.download_button('Save feedback (.txt)',ss.judge,file_name='debate_feedback.txt',mime='text/plain')
    optional_help()
    if st.button('Practice another motion →',use_container_width=True):
        ss.phase='setup'; st.rerun()

st.caption('AI practice only · AI can make mistakes · Report problems to your club supervisor.')
