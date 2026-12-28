import { useCallback, useEffect, useRef, useState } from 'react';
import { api, getSession, isOffline, loadConfig, type CaseFull, type Config, type Plot, type Summary } from '../api';
import { go } from '../App';
import { clearDraft, loadDraft, newDraft, saveDraft, sendReport, sync, type Draft, type Shot } from '../draft';
import { districtName, type Key } from '../i18n';
import { Alert, Bar, Choices, Listen, useErrorText, useLang, useMissingText, useT } from '../ui';
import { CONSENTS, PLAN, STORY, VIEWS, type Field, type View } from '../vocab';
import { PhotoCard } from './PhotoCard';
import { ReadBack } from './ReadBack';
import { VoiceNote } from './VoiceNote';

const STEPS = 6;

export function Wizard() {
  const t = useT();
  const lang = useLang();
  const words = useErrorText();
  const [d, setD] = useState<Draft | null>(null);
  const live = useRef<Draft | null>(null); // the newest draft, also for work that is still running
  const [config, setConfig] = useState<Config | null>(null);
  const [stored, setStored] = useState(false);
  const [saving, setSaving] = useState(false);
  const newestSave = useRef(0);
  const [progress, setProgress] = useState<Record<string, number>>({});
  const [done, setDone] = useState<{ sent: CaseFull; lost: string[] } | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    loadDraft().then((old) => {
      live.current = old ? { ...old, lang } : newDraft(lang);
      setD(live.current);
      setStored(!!old);
    });
    loadConfig().then(setConfig).catch((e) => setError(words(e)));
  }, []);

  /** Shows the draft again and stores it on the phone, if that is allowed. */
  const keep = useCallback(async () => {
    const now = live.current!, mine = ++newestSave.current;
    setD({ ...now });
    setSaving(true);
    const ok = await saveDraft(now);
    if (mine !== newestSave.current) return; // a later change is still being stored
    setStored(ok);
    setSaving(false);
  }, []);
  const edit = useCallback((change: (x: Draft) => void) => { change(live.current!); keep(); }, [keep]);

  const busyInBackground = useRef(false);
  /** Sends what is ready while the grower carries on. A failure here is fine: "send" tries again. */
  const background = useCallback(() => {
    if (busyInBackground.current) return;
    busyInBackground.current = true;
    sync(live.current!, (v, n) => setProgress((p) => ({ ...p, [v]: n }))).catch(() => {}).finally(() => { busyInBackground.current = false; keep(); });
  }, [keep]);

  const send = useCallback(async () => {
    const now = live.current!;
    setSending(true); setError('');
    now.wantsSending = true;
    await keep();
    try {
      setDone(await sendReport(now, (v, n) => setProgress((p) => ({ ...p, [v]: n }))));
    } catch (e) {
      if (!isOffline(e)) now.wantsSending = false;
      setError(isOffline(e) ? '' : words(e));
      await keep();
    }
    setSending(false);
  }, [keep]);

  const waiting = !!d?.wantsSending && !sending && !done;
  useEffect(() => {
    if (!waiting) return;
    // Try again when the signal returns, and every 15 seconds in case the phone did not notice.
    const timer = setInterval(send, 15000);
    window.addEventListener('online', send);
    return () => { clearInterval(timer); window.removeEventListener('online', send); };
  }, [waiting, send]);

  if (error && !config) return <><Bar title={t('report')} onBack={() => go('/')} /><main><Alert>{error}</Alert></main></>;
  if (!d || !config) return <p className="pad" role="status">…</p>;
  if (done) return <Sent {...done} />;

  const to = (step: number) => {
    edit((x) => { x.step = step; });
    window.scrollTo(0, 0);
    if (step > 2) background();
  };
  const back = () => (d.step > 1 ? to(d.step - 1) : go('/'));
  const step = { d, edit, next: () => to(d.step + 1) };
  return (
    <>
      <Bar title={t(`step${d.step}` as Key)} onBack={back}><span className="count">{d.step}/{STEPS}</span></Bar>
      <progress className="steps" value={d.step} max={STEPS} aria-hidden />
      <main>
        {d.practice && <p className="practice">{t('practiceBanner')}</p>}
        {d.step === 1 && <Consent {...step} config={config} />}
        {d.step === 2 && <Field_ {...step} config={config} />}
        {d.step === 3 && <Story {...step} />}
        {d.step === 4 && <Photos {...step} progress={progress} />}
        {d.step === 5 && <Clarify {...step} keep={keep} />}
        {d.step === 6 && <Review d={d} sending={sending} stored={stored} send={send} fix={to} />}
        {error && <Alert>{error}</Alert>}
        {d.step > 1 && <p className="saved" role="status">{saving ? '…' : t(stored ? 'onPhone' : 'notSaved')}</p>}
      </main>
    </>
  );
}

interface StepProps { d: Draft; edit: (c: (x: Draft) => void) => void; next: () => void }

function Consent({ d, edit, next, config }: StepProps & { config: Config }) {
  const t = useT();
  const [bad, setBad] = useState(false);
  const locked = !!d.caseId; // permissions were sent with the case; later changes are made on the report page
  const start = (practice: boolean) => {
    if (d.consents.follow_up && d.phone && !/^\+?[0-9]{10,14}$/.test(d.phone)) return setBad(true);
    if (!locked) edit((x) => { x.practice = practice; });
    next();
  };
  const shown = CONSENTS.filter((c) => (c !== 'external_processing' || config.gemini) && (c !== 'field_data' || config.weather || config.satellite));
  return (
    <>
      <p>{t('consentIntro')}</p>
      {shown.map((c) => (
        <div key={c} className="consent">
          <label className="check">
            <input type="checkbox" disabled={locked} checked={!!d.consents[c]} onChange={(e) => edit((x) => { x.consents[c] = e.target.checked; })} />
            <span><b>{t(`c.${c}`)}</b><small>{t(`c.${c}.why`)}</small></span>
          </label>
          <Listen text={`${t(`c.${c}`)}. ${t(`c.${c}.why`)}`} />
          {c === 'follow_up' && d.consents.follow_up && (
            <label className="sub">{t('phone')} <em>({t('optional')})</em>
              <input inputMode="tel" autoComplete="tel" value={d.phone} onChange={(e) => { setBad(false); edit((x) => { x.phone = e.target.value.replace(/[\s-]/g, ''); }); }} />
              <small>{t('phoneWhy')}</small></label>
          )}
        </div>
      ))}
      <div className="consent">
        <label className="check">
          <input type="checkbox" checked={d.keepOnPhone} onChange={(e) => { if (!e.target.checked) clearDraft(); edit((x) => { x.keepOnPhone = e.target.checked; }); }} />
          <span><b>{t('c.phone_draft')}</b><small>{t('c.phone_draft.why')}</small></span>
        </label>
      </div>
      <label className="check helper"><input type="checkbox" disabled={locked} checked={d.helper} onChange={(e) => edit((x) => { x.helper = e.target.checked; })} /><span>{t('helper')}</span></label>
      {bad && <Alert>{t('e.phone')}</Alert>}
      {locked ? <button type="button" className="main" onClick={next}>{t('next')}</button> : <>
        <button type="button" className="main" disabled={!d.consents.case_handling} onClick={() => start(false)}>{t('startReal')}</button>
        <button type="button" className="second" onClick={() => start(true)}>{t('startPractice')}</button>
      </>}
    </>
  );
}

function Field_({ d, edit, next, config }: StepProps & { config: Config }) {
  const t = useT();
  const lang = useLang();
  const [plots, setPlots] = useState<Plot[]>([]);
  useEffect(() => { if (getSession()) api<Plot[]>('GET', '/plots').then(setPlots).catch(() => {}); }, []);
  const p = d.newPlot;
  const set = (k: keyof Draft['newPlot']) => (e: { target: { value: string } }) => edit((x) => { x.newPlot[k] = e.target.value; });
  const locked = !!d.caseId;
  const today = new Date().toISOString().slice(0, 10);
  const oldest = new Date(Date.now() - 499 * 864e5).toISOString().slice(0, 10);
  const wrongDate = !!p.planted_on && (p.planted_on > today || p.planted_on < oldest);
  return (
    <>
      {plots.length > 0 && (
        <div className="chips">
          {plots.map((x) => <button type="button" key={x.id} className="chip" disabled={locked} aria-pressed={d.plotId === x.id} onClick={() => edit((y) => { y.plotId = x.id; })}>{x.nickname || districtName(lang, x.district)} <small>{x.code}</small></button>)}
          {!locked && <button type="button" className="chip" aria-pressed={!d.plotId} onClick={() => edit((y) => { y.plotId = undefined; })}>+ {t('newField')}</button>}
        </div>
      )}
      {!d.plotId && <>
        <label>{t('district')}
          <select value={p.district} onChange={set('district')}><option value="">{t('choose')}</option>{Object.keys(config.districts).map((x) => <option key={x} value={x}>{districtName(lang, x)}</option>)}</select></label>
        <p>{t('crop')}: <b>{t('chilli')}</b></p>
        <label>{t('planted')}
          <input type="date" value={p.planted_on} min={oldest} max={today} aria-invalid={wrongDate} onChange={set('planted_on')} /></label>
        <button type="button" className="chip quiet" aria-pressed={!p.planted_on} onClick={() => set('planted_on')({ target: { value: '' } })}>{t('dontKnow')}</button>
        <details><summary>{t('moreDetails')} <em>({t('optional')})</em></summary>
          <label>{t('nickname')}<input maxLength={60} value={p.nickname} onChange={set('nickname')} /></label>
          <label>{t('variety')}<input maxLength={80} value={p.variety} onChange={set('variety')} /></label>
          <label>{t('water')}<select value={p.irrigation} onChange={set('irrigation')}><option value="">{t('dontKnow')}</option>
            {(['drip', 'furrow', 'flood', 'sprinkler', 'rainfed'] as const).map((w) => <option key={w} value={w}>{t(`w.${w}`)}</option>)}</select></label>
        </details>
      </>}
      <button type="button" className="main" disabled={!d.plotId && (!p.district || wrongDate)} onClick={next}>{t('next')}</button>
    </>
  );
}

function Story({ d, edit, next }: StepProps) {
  const t = useT();
  const answer = (f: Field | 'purchase_item' | 'purchase_amount_inr' | 'story_text', value: any) => edit((x) => {
    // A change to something the server already read counts as a correction.
    x.answers[f] = { value, source: x.answers[f]?.source === 'server' ? 'corrected' : 'selected' };
  });
  const amount = d.answers.purchase_amount_inr?.value;
  return (
    <>
      <VoiceNote note={d.voice} onNote={(n) => edit((x) => { x.voice = n; })} />
      <label>{t('storyLabel')} <em>({t('optional')})</em>
        <textarea rows={3} maxLength={2000} placeholder={t('storyHint')} value={d.answers.story_text?.value ?? ''} onChange={(e) => answer('story_text', e.target.value)} /></label>
      {[...STORY, ...PLAN].map((f) => <Choices key={f} field={f} value={d.answers[f]?.value} onChange={(v) => answer(f, v)} />)}
      {d.answers.purchase_intent?.value === 'yes' && <>
        <label>{t('q.purchase_item')} <em>({t('optional')})</em><input maxLength={120} value={d.answers.purchase_item?.value ?? ''} onChange={(e) => answer('purchase_item', e.target.value)} /></label>
        <label>{t('q.purchase_amount_inr')} <em>({t('optional')})</em><input type="number" inputMode="numeric" min={0} max={1000000} value={amount ?? ''} onChange={(e) => answer('purchase_amount_inr', e.target.value === '' ? null : Math.min(1e6, Math.max(0, Number(e.target.value))))} /></label>
      </>}
      <button type="button" className="main" onClick={() => {
        // The plan is always on record before the app gives any guidance, even if the answer is "I don't know".
        for (const f of PLAN) if (!d.answers[f]) answer(f, 'unknown');
        next();
      }}>{t('next')}</button>
    </>
  );
}

function Photos({ d, edit, next, progress }: StepProps & { progress: Record<string, number> }) {
  const t = useT();
  const shoot = (v: View) => (s: Shot) => edit((x) => { x.shots[v] = s; delete x.answers[`skip_${v}`]; });
  const retake = () => { if (d.caseId) api('POST', `/cases/${d.caseId}/events`, { name: 'retake' }).catch(() => {}); };
  return (
    <>
      <p>{t('noFaces')}</p>
      {VIEWS.map((v) => (
        <PhotoCard key={v} view={v} shot={d.shots[v]} progress={progress[v]} skip={d.answers[`skip_${v}`]?.value} onShot={shoot(v)} onRetake={retake}
          onSkip={(r) => edit((x) => { x.answers[`skip_${v}`] = { value: r, source: 'selected' }; })} />
      ))}
      <button type="button" className="main" onClick={next}>{t('next')}</button>
    </>
  );
}

function Clarify({ d, edit, next, keep }: StepProps & { keep: () => Promise<void> }) {
  const t = useT();
  const words = useErrorText();
  const [question, setQuestion] = useState<Field | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'offline'>('loading');
  const [error, setError] = useState('');
  const ask = async () => {
    setState('loading'); setError('');
    try {
      const c = await sync(d);
      await keep();
      const q = await api<{ question: Field | null }>('POST', `/cases/${c.id}/clarify`);
      setQuestion(q.question);
      setState('ready');
    } catch (e) {
      setState('offline');
      setError(isOffline(e) ? '' : words(e));
    }
  };
  useEffect(() => { ask(); }, []);
  return (
    <>
      <p>{t('readBack')}</p>
      <ReadBack answers={d.answers} onChange={(f, v) => edit((x) => { x.answers[f] = { value: v, source: 'corrected' }; })} />
      {state === 'loading' && <p className="muted" role="status">…</p>}
      {state === 'offline' && (error ? <Alert>{error}</Alert> : <p className="note" role="status">{t('offlineQuestions')}</p>)}
      {state === 'ready' && question && (
        <section className="question"><h2>{t('oneMore')}</h2>
          <Choices field={question} value={d.answers[question]?.value} onChange={(v) => edit((x) => { x.answers[question] = { value: v, source: 'selected' }; })} />
          <button type="button" className="second" disabled={!d.answers[question]} onClick={ask}>{t('save')}</button>
        </section>
      )}
      <button type="button" className="main" disabled={state === 'loading'} onClick={next}>{t('next')}</button>
    </>
  );
}

function Review({ d, sending, stored, send, fix }: { d: Draft; sending: boolean; stored: boolean; send: () => void; fix: (step: number) => void }) {
  const t = useT();
  const missingText = useMissingText();
  const [s, setS] = useState<Summary | null>(null);
  useEffect(() => {
    let gone = false;
    sync(d).then((c) => api<Summary>('GET', `/cases/${c.id}/summary`)).then((x) => !gone && setS(x)).catch(() => {});
    return () => { gone = true; };
  }, []);
  const photoStep = s && ['add_photo', 'retake_photo', 'add_underside'].includes(s.next_step);
  const line = s && t(`n.${s.next_step}` as Key);
  return (
    <>
      {s && line && (
        <section className="nextstep">
          <h2>{t('oneNext')} <Listen text={`${line} ${t('uncertain')}`} /></h2>
          <p><b>{line}</b></p>
          {s.reasons.length > 0 && <ul>{s.reasons.map((r) => <li key={r}>{t(`r.${r}` as Key)}</li>)}</ul>}
          <p>{t('uncertain')}</p>
          {photoStep && <button type="button" className="second" onClick={() => fix(4)}>{t('takePhoto')}</button>}
        </section>
      )}
      <section><h2>{t('answers')}</h2><ReadBack answers={d.answers} /><button type="button" className="link" onClick={() => fix(5)}>{t('change')}</button></section>
      {s && <section><h2>{t('missing')}</h2>{s.missing.length ? <ul>{s.missing.map((m) => <li key={m.item}>{missingText(m)}</li>)}</ul> : <p>{t('nothingMissing')}</p>}</section>}
      {d.code && <p>{t('caseId')}: <b translate="no">{d.code}</b></p>}
      {d.wantsSending && !sending && <p className="note" role="status">{t('waitingSignal')} {!stored && t('keepOpen')}</p>}
      <button type="button" className="main" disabled={sending} onClick={send}>{t(sending ? 'sending' : d.wantsSending ? 'retry' : 'send')}</button>
      {stored && <button type="button" className="second" onClick={() => go('/')}>{t('later')}</button>}
    </>
  );
}

function Sent({ sent, lost }: { sent: CaseFull; lost: string[] }) {
  const t = useT();
  return (
    <main className="sent">
      <p className="tick" aria-hidden>✓</p>
      <h1>{t('sentTitle')}</h1>
      <p>{t('caseId')}</p><p className="code" translate="no">{sent.code}</p>
      {sent.kind === 'demonstration' && <p className="practice">{t('practiceBanner')}</p>}
      {lost.length > 0 && <Alert>{t('badPhoto')}</Alert>}
      <p>{t('sentBody')}</p>
      <button type="button" className="main" onClick={() => go(`/case/${sent.id}`)}>{t('next')}</button>
    </main>
  );
}
