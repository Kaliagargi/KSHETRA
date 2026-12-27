import { useCallback, useEffect, useState } from 'react';
import { api, uploadFile, type CaseFull, type FollowUp } from '../api';
import { go } from '../App';
import type { Shot } from '../draft';
import { shortDate, type Key } from '../i18n';
import { Alert, Bar, PrivateFile, useErrorText, useLang, useMissingText, useT } from '../ui';
import { CONSENTS, VIEWS, type Field, type View } from '../vocab';
import { statusKey } from './Home';
import { PhotoCard } from './PhotoCard';
import { ReadBack } from './ReadBack';

export function ReportPage({ id }: { id: string }) {
  const t = useT();
  const lang = useLang();
  const words = useErrorText();
  const missingText = useMissingText();
  const [c, setC] = useState<CaseFull | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(() => { api<CaseFull>('GET', `/cases/${id}`).then((x) => { setC(x); setError(''); }).catch((e) => setError(words(e))); }, [id]);
  useEffect(load, [load]);

  if (!c) return <><Bar title={t('myReports')} onBack={() => go('/')} /><main>{error ? <><Alert>{error}</Alert><button type="button" className="second" onClick={load}>{t('retry')}</button></> : <p role="status">…</p>}</main></>;
  const s = statusKey(c);
  const editable = !c.withdrawn_at && (c.status === 'draft' || c.status === 'needs_evidence' || (c.status === 'submitted' && !c.reviews.some((r) => r.round === c.round)));
  const correct = (f: Field, value: any) => api<CaseFull>('POST', `/cases/${id}/observations`, { answers: [{ field: f, value, source: 'corrected' }] }).then(setC).catch((e) => setError(words(e)));
  const asked = [...c.transitions].reverse().find((x) => x.event === 'evidence_requested');
  const due = c.follow_ups.find((f) => f.status === 'due');
  const w = c.context.weather?.result, sat = c.context.satellite?.result;
  const answers = Object.fromEntries(Object.entries(c.answers).map(([k, value]) => [k, { value, source: 'selected' as const }]));
  return (
    <>
      <Bar title={c.code} onBack={() => go('/')}><span className={`tag ${s}`}>{t(s)}</span></Bar>
      <main>
        {c.kind === 'demonstration' && <p className="practice">{t('practiceBanner')}</p>}
        {error && <Alert>{error}</Alert>}
        {c.status === 'needs_evidence' && !c.withdrawn_at && <MoreEvidence c={c} note={asked?.reason ?? ''} onDone={setC} />}
        {c.status === 'draft' && !c.withdrawn_at && <button type="button" className="main" onClick={() => api<CaseFull>('POST', `/cases/${id}/submit`).then(setC).catch((e) => setError(words(e)))}>{t('send')}</button>}
        {c.reviews.length > 0 && (
          <section className="answer"><h2>{t('specialistSays')}</h2>
            {c.reviews_differ && <p className="warn">{t('differ')}</p>}
            {c.reviews.map((r) => (
              <article key={r.at}>
                <p className="muted">{shortDate(lang, r.at)}</p>
                {r.is_practice && <p className="practice">{t('practiceReview')}</p>}
                <p className="advice">{r.next_step}</p>
                {r.inspection_needed && <p><b>{t('inspectYes')}</b></p>}
                <p>{t('possible')}: {r.causes.map((x) => t(`x.${x}` as Key)).join(', ')}</p>
                {r.provisional && <p className="muted">{t('provisional')}</p>}
              </article>
            ))}
          </section>
        )}
        {!c.reviews.length && c.status === 'submitted' && !c.withdrawn_at && <p>{t('sentBody')}</p>}
        {due && !c.withdrawn_at && <Follow c={c} f={due} onDone={setC} />}
        {c.follow_ups.some((f) => f.status === 'done') && <p className="ok">{t('followDone')}</p>}
        {c.media.length > 0 && <section><h2>{t('photos')}</h2><div className="photos">
          {c.media.filter((m) => m.status === 'stored').map((m) => m.view === 'voice'
            ? <PrivateFile key={m.id} id={m.id} audio alt={t('recorded')} />
            : <figure key={m.id}><PrivateFile id={m.id} alt={t(`p.${m.view}` as Key)} /><figcaption>{t(`p.${m.view}` as Key)}</figcaption></figure>)}
        </div></section>}
        {Object.keys(c.answers).length > 0 && <section><h2>{t('answers')}</h2><ReadBack answers={answers} onChange={editable ? correct : undefined} /></section>}
        {(w?.usable || sat?.usable) && <section><h2>{t('around')}</h2>
          {w?.usable && <p>{t('weatherLine', { from: shortDate(lang, w.from), to: shortDate(lang, w.to), rain: w.rain_total_mm, max: w.mean_max_c, hum: w.mean_humidity })} <small>Open-Meteo, CC BY 4.0</small></p>}
          {sat?.usable && <p>{t('satLine', { date: shortDate(lang, sat.current.date), ndvi: sat.current.ndvi, n: sat.current.usable_pixels })} {t('satLimit')} <small>Copernicus Sentinel-2</small></p>}
        </section>}
        {!c.withdrawn_at && c.missing.length > 0 && <section><h2>{t('missing')}</h2><ul>{c.missing.map((m) => <li key={m.item}>{missingText(m)}</li>)}</ul></section>}
        <Permissions c={c} onDone={setC} />
      </main>
    </>
  );
}

function MoreEvidence({ c, note, onDone }: { c: CaseFull; note: string; onDone: (c: CaseFull) => void }) {
  const t = useT();
  const words = useErrorText();
  const [shots, setShots] = useState<Partial<Record<View, Shot>>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const send = async () => {
    setBusy(true); setError('');
    try {
      for (const v of VIEWS) {
        const s = shots[v];
        if (!s || s.sent) continue;
        await uploadFile(c.id, { clientId: s.clientId, view: v, blob: s.blob, takenAt: s.takenAt });
        setShots((x) => ({ ...x, [v]: { ...s, sent: true } }));
      }
      onDone(await api('POST', `/cases/${c.id}/submit`));
    } catch (e) { setError(words(e)); }
    setBusy(false);
  };
  return (
    <section className="nextstep"><h2>{t('theyAsk')}</h2><p className="advice">{note}</p>
      {VIEWS.map((v) => <PhotoCard key={v} view={v} shot={shots[v]} onShot={(s) => setShots((x) => ({ ...x, [v]: s }))} onRetake={() => {}} />)}
      {error && <Alert>{error}</Alert>}
      <button type="button" className="main" disabled={busy} onClick={send}>{t(busy ? 'sending' : 'sendMore')}</button>
    </section>
  );
}

function Pick({ label, options, value, onPick }: { label: string; options: [string, string][]; value: string; onPick: (v: string) => void }) {
  return <fieldset className="choices"><legend>{label}</legend><div className="chips">{options.map(([v, name]) => <button type="button" key={v} className="chip" aria-pressed={value === v} onClick={() => onPick(v)}>{name}</button>)}</div></fieldset>;
}

function Follow({ c, f, onDone }: { c: CaseFull; f: FollowUp; onDone: (c: CaseFull) => void }) {
  const t = useT();
  const lang = useLang();
  const words = useErrorText();
  const [a, setA] = useState({ change: '', purchased: '', purchase_item: '', cost: '', zero: false, evidence: '', other: '' });
  const [shot, setShot] = useState<Shot>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (k: keyof typeof a) => (v: any) => setA((x) => ({ ...x, [k]: v }));
  if (c.kind !== 'demonstration' && new Date(f.due_from) > new Date()) return <p className="note">{t('followWhen', { from: shortDate(lang, f.due_from), to: shortDate(lang, f.due_to) })}</p>;
  const bought = a.purchased === 'yes';
  const zero = bought && a.cost !== '' && Number(a.cost) === 0;
  const send = async () => {
    setBusy(true); setError('');
    try {
      if (shot && !shot.sent) {
        await uploadFile(c.id, { clientId: shot.clientId, view: 'whole_plant', blob: shot.blob, takenAt: shot.takenAt, followUpId: f.id });
        setShot({ ...shot, sent: true });
      }
      onDone(await api('POST', `/cases/${c.id}/follow-ups/${f.id}`, {
        change: a.change, purchased: a.purchased, purchase_item: (bought && a.purchase_item) || null, cost_inr: bought && a.cost !== '' ? Number(a.cost) : null,
        zero_confirmed: zero && a.zero, cost_evidence: bought && a.cost !== '' ? a.evidence || 'none' : 'none', other_assessment: a.other || 'unknown',
      }));
    } catch (e) { setError(words(e)); }
    setBusy(false);
  };
  const unsure: [string, string] = ['unknown', t('dontKnow')];
  return (
    <section className="nextstep"><h2>{t('followTitle')}</h2>
      <Pick label={t('followTitle')} value={a.change} onPick={set('change')} options={[['better', t('f.better')], ['same', t('f.same')], ['worse', t('f.worse')], unsure]} />
      <Pick label={t('bought')} value={a.purchased} onPick={set('purchased')} options={[['yes', t('v.yes')], ['no', t('v.no')], unsure]} />
      {bought && <>
        <label>{t('q.purchase_item')}<input maxLength={120} value={a.purchase_item} onChange={(e) => set('purchase_item')(e.target.value)} /></label>
        <label>{t('cost')}<input type="number" inputMode="numeric" min={0} max={1000000} value={a.cost} onChange={(e) => set('cost')(e.target.value)} /><small>{t('costUnknown')}</small></label>
        {zero && <label className="check"><input type="checkbox" checked={a.zero} onChange={(e) => set('zero')(e.target.checked)} /><span>{t('zeroSure')}</span></label>}
        {a.cost !== '' && !zero && <Pick label={t('costHow')} value={a.evidence} onPick={set('evidence')} options={[['receipt', t('e.receipt')], ['remembered', t('e.remembered')]]} />}
      </>}
      <Pick label={t('someoneLooked')} value={a.other} onPick={set('other')} options={[['none', t('a.none')], ['field_inspection', t('a.field_inspection')], ['lab_test', t('a.lab_test')], unsure]} />
      <h3>{t('newPhoto')} <em>({t('optional')})</em></h3>
      <PhotoCard view="whole_plant" shot={shot} onShot={setShot} onRetake={() => {}} />
      {error && <Alert>{error}</Alert>}
      <button type="button" className="main" disabled={busy || !a.change || !a.purchased || (zero && !a.zero)} onClick={send}>{t(busy ? 'sending' : 'save')}</button>
    </section>
  );
}

function Permissions({ c, onDone }: { c: CaseFull; onDone: (c: CaseFull) => void }) {
  const t = useT();
  const words = useErrorText();
  const [sure, setSure] = useState(false);
  const [error, setError] = useState('');
  if (c.withdrawn_at) return <p className="note">{t('withdrawn')}</p>;
  const take = (kind: string) => api<CaseFull>('POST', `/cases/${c.id}/withdraw`, { permissions: [kind] }).then((x) => { onDone(x); setSure(false); }).catch((e) => setError(words(e)));
  return (
    <section><h2>{t('myPermissions')}</h2>
      <ul className="rows perms">
        {CONSENTS.filter((k) => k !== 'case_handling').map((k) => (
          <li key={k}><span>{t(`c.${k}`)}</span>{c.permissions?.[k]
            ? <button type="button" className="link" onClick={() => take(k)} aria-label={`${t('takeBack')}: ${t(`c.${k}`)}`}>{t('takeBack')}</button>
            : <small className="muted">{t('notGiven')}</small>}</li>
        ))}
      </ul>
      {error && <Alert>{error}</Alert>}
      {sure ? <div className="danger"><p>{t('takeBackSure')}</p><div className="row"><button type="button" className="main bad" onClick={() => take('case_handling')}>{t('takeBackAll')}</button><button type="button" className="second" onClick={() => setSure(false)}>{t('cancel')}</button></div></div>
        : <button type="button" className="text-danger" onClick={() => setSure(true)}>{t('takeBackAll')}</button>}
    </section>
  );
}
