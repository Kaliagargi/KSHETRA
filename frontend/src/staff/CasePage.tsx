import { useEffect, useRef, useState } from 'react';
import { api, type CaseFull, type MediaRow } from '../api';
import type { Key } from '../i18n';
import { PrivateFile, useAnswerText, useT } from '../ui';
import { EXTRA, PLAN, STORY } from '../vocab';
import { BASES, CAUSES, day, FINDINGS, plain, problem, reason, STATUS, when } from './words';

type Act = (method: string, path: string, body?: unknown) => Promise<boolean>;

export function CasePage({ id, curator }: { id: string; curator: boolean }) {
  const [c, setC] = useState<CaseFull | null>(null);
  const [error, setError] = useState('');
  const [zoom, setZoom] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { api<CaseFull>('GET', `/cases/${id}`).then(setC).catch((e) => setError(problem(e))); }, [id]);
  const waiting = !!c?.photos_waiting && !c.my_review_saved;
  useEffect(() => {
    if (!waiting) return;
    // Photos appear on their own once the check has finished. The form keeps what was typed.
    const timer = setInterval(() => { api<CaseFull>('GET', `/cases/${id}`).then(setC).catch(() => {}); }, 4000);
    return () => clearInterval(timer);
  }, [waiting, id]);
  useEffect(() => { if (zoom) dialog.current?.showModal(); }, [zoom]);
  const act: Act = async (method, path, body) => {
    try { setC(await api<CaseFull>(method, path, body)); setError(''); return true; } catch (e) { setError(problem(e)); return false; }
  };
  if (!c) return error ? <p className="alert" role="alert">{error}</p> : <p role="status">Loading case…</p>;
  return (
    <>
      <h1>{c.code} {c.kind === 'demonstration' && <span className="tag practice-tag">Practice case</span>}</h1>
      <p className="muted">{c.withdrawn_at ? 'Withdrawn' : STATUS[c.status]} · {c.district} · visit {day(c.visit_date)} · {{ gu: 'Gujarati', hi: 'Hindi', en: 'English' }[c.language]}{c.entered_by === 'helper' && ' · entered by a helper'}{c.round > 1 && ` · round ${c.round}`}</p>
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="columns">
        <Evidence c={c} curator={curator} act={act} onZoom={setZoom} />
        <div>
          {!curator && !c.my_review_saved && c.status === 'submitted' && <ReviewForm c={c} act={act} />}
          {c.suggestions_hidden && <p className="note">Software suggestions exist for some cases. They stay hidden until you save your own assessment.</p>}
          <Opinions c={c} />
          {!!c.suggestions?.length && <Suggestions c={c} />}
          {curator && !c.withdrawn_at && <CuratorTools c={c} act={act} />}
          {curator && <Trail c={c} />}
        </div>
      </div>
      <dialog ref={dialog} onClose={() => setZoom('')} onClick={() => dialog.current?.close()} aria-label="Photo, full size">{zoom && <img src={zoom} alt="Photo, full size" />}</dialog>
    </>
  );
}

function Evidence({ c, curator, act, onZoom }: { c: CaseFull; curator: boolean; act: Act; onZoom: (u: string) => void }) {
  const t = useT();
  const text = useAnswerText();
  const label = (m: MediaRow) => t(`p.${m.view}` as Key);
  const w = c.context.weather?.result, sat = c.context.satellite?.result;
  const files = c.media.filter((m) => m.status === 'stored');
  const missingName = (item: string) => item.startsWith('photo_') ? `Photo: ${t(`p.${item.slice(6)}` as Key).toLowerCase()}` : item in { field_boundary: 1, weather: 1, satellite: 1 } ? t(`m.${item}` as Key) : t(`q.${item}` as Key);
  return (
    <div>
      <section><h2>Photos</h2>
        {!files.some((m) => m.view !== 'voice') && <p className="muted">No photos to show.</p>}
        {!!c.photos_waiting && <p className="note">{c.photos_waiting} photo{c.photos_waiting > 1 ? 's are' : ' is'} still being checked and will appear once cleared.</p>}
        <div className="photos">
          {files.filter((m) => m.view !== 'voice').map((m) => (
            <figure key={m.id}><PrivateFile id={m.id} alt={label(m)} onOpen={onZoom} />
              <figcaption>{label(m)}{m.follow_up_id && ' (follow-up)'}<small>{m.captured_at ? when(m.captured_at) : 'Time not known'}</small>
                {m.quality?.problems.map((p) => <span key={p} className="tag needs_evidence">{plain(p)}</span>)}
                {curator && m.quality?.concerns.map((p) => <span key={p} className="tag withdrawn">{plain(p)}</span>)}
                {curator && <small>{{ checking: 'Being checked', cleared: 'Reviewers can see this', held: 'Hidden until you decide', rejected: 'Kept from reviewers' }[m.sharing]}</small>}
                {curator && !c.withdrawn_at && m.sharing !== 'cleared' && <button type="button" className="second" onClick={() => act('POST', `/media/${m.id}/sharing`, { decision: 'cleared' })}>Show to reviewers</button>}
                {curator && !c.withdrawn_at && m.sharing !== 'rejected' && <button type="button" className="link" onClick={() => act('POST', `/media/${m.id}/sharing`, { decision: 'rejected' })}>Keep from reviewers</button>}
              </figcaption></figure>))}
        </div>
        {files.filter((m) => m.view === 'voice').map((m) => <PrivateFile key={m.id} id={m.id} audio alt="Voice note" />)}
      </section>
      <section><h2>What the grower said</h2>
        <dl className="readback">
          {c.answers.story_text && <div><dt>In their words</dt><dd lang={c.language}>“{c.answers.story_text}”</dd></div>}
          {[...STORY, ...EXTRA, ...PLAN].filter((f) => f in c.answers).map((f) => <div key={f}><dt>{t(`q.${f}` as Key)}</dt><dd>{text(f, c.answers[f])}</dd></div>)}
          {c.answers.purchase_item && <div><dt>Plans to buy</dt><dd>{c.answers.purchase_item}{c.answers.purchase_amount_inr != null && `, about ₹${c.answers.purchase_amount_inr}`}</dd></div>}
          <div><dt>Crop age</dt><dd>{c.plot.crop_age_days != null ? `About ${c.plot.crop_age_days} days` : 'Not known'}{c.plot.variety && `, variety ${c.plot.variety}`}{c.plot.irrigation && `, ${c.plot.irrigation} watering`}</dd></div>
        </dl>
      </section>
      <section><h2>Missing evidence</h2>{c.missing.length ? <ul>{c.missing.map((m) => <li key={m.item}>{missingName(m.item)} <span className="muted">({reason(m.reason)})</span></li>)}</ul> : <p>Nothing is missing.</p>}</section>
      {(w?.usable || sat?.usable) && <section><h2>Field context</h2>
        {w?.usable && <p>{day(w.from)} to {day(w.to)}: {w.rain_total_mm} mm rain, average high {w.mean_max_c}°C, humidity {w.mean_humidity}%. <small>{w.source}, {w.location === 'district_centre' ? 'taken at the district centre' : 'within about 1 km of the field'}, {w.days_with_data} of 14 days.</small></p>}
        {sat?.usable && <p>Greenness (NDVI) {sat.current.ndvi} on {day(sat.current.date)}, from {sat.current.usable_pixels} of {sat.current.pixels_inside} pixels.{sat.earlier ? ` On ${day(sat.earlier.date)} it was ${sat.earlier.ndvi}.` : ` No comparison: ${plain(sat.no_comparison).toLowerCase()}.`} <small>Sentinel-2, 10 m pixels. It cannot show the cause of leaf curl.</small></p>}
      </section>}
      {c.follow_ups.filter((f) => f.answers).map((f) => <section key={f.id}><h2>Follow-up, {day(f.done_at)}</h2>
        <p>Plants: {plain(f.answers!.change).toLowerCase()}. Bought something: {f.answers!.purchased}{f.answers!.purchase_item && ` (${f.answers!.purchase_item})`}. Cost: {f.answers!.cost_inr == null ? 'not known' : `₹${f.answers!.cost_inr}`}. Other assessment: {plain(f.answers!.other_assessment).toLowerCase()}.</p></section>)}
    </div>
  );
}

function Checks({ legend, options, value, onChange, alone }: { legend: string; options: Record<string, string>; value: string[]; onChange: (v: string[]) => void; alone?: string }) {
  const tap = (k: string) => {
    if (value.includes(k)) onChange(value.filter((x) => x !== k));
    else onChange(k === alone ? [k] : [...value.filter((x) => x !== alone), k]);
  };
  return <fieldset className="checks"><legend>{legend}</legend>{Object.entries(options).map(([k, name]) => <label key={k} className="check"><input type="checkbox" checked={value.includes(k)} onChange={() => tap(k)} /><span>{name}</span></label>)}</fieldset>;
}

function ReviewForm({ c, act }: { c: CaseFull; act: Act }) {
  const [r, setR] = useState({ findings: [] as string[], causes: [] as string[], basis: '', certainty: '', inspection: '', referral_reason: '', next_step: '', notes: '' });
  const [ask, setAsk] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof r) => (v: any) => setR((x) => ({ ...x, [k]: v?.target ? v.target.value : v }));
  const ready = r.findings.length && r.causes.length && r.basis && r.certainty && r.inspection && r.next_step.trim().length > 2 && (r.inspection === 'no' || r.referral_reason.trim());
  const run = async (path: string, body: unknown) => { setBusy(true); await act('POST', path, body); setBusy(false); };
  return (
    <section className="panel"><h2>Your assessment</h2>
      <p className="muted">It is saved once and cannot be edited afterwards.</p>
      <Checks legend="What can you see?" options={FINDINGS} value={r.findings} onChange={set('findings')} />
      <Checks legend="Possible causes" options={CAUSES} value={r.causes} onChange={set('causes')} alone="unresolved" />
      <label>Based on<select value={r.basis} onChange={set('basis')}><option value="">Choose</option>{Object.entries(BASES).map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select>
        {r.basis === 'photo_review' && <small>An opinion from photos alone is kept as provisional.</small>}</label>
      <label>How sure are you?<select value={r.certainty} onChange={set('certainty')}><option value="">Choose</option><option value="low">Not sure</option><option value="medium">Fairly sure</option><option value="high">Very sure</option></select></label>
      <label>Does someone need to inspect the field?<select value={r.inspection} onChange={set('inspection')}><option value="">Choose</option><option value="yes">Yes</option><option value="no">No</option></select></label>
      {r.inspection === 'yes' && <label>Why is an inspection needed?<textarea rows={2} maxLength={1000} value={r.referral_reason} onChange={set('referral_reason')} /></label>}
      <label>Next step for the grower<textarea rows={3} maxLength={1000} lang={c.language} value={r.next_step} onChange={set('next_step')} /><small>The grower sees this as you write it, so use {{ gu: 'Gujarati', hi: 'Hindi', en: 'English' }[c.language]} if you can.</small></label>
      <label>Notes for the project team<textarea rows={2} maxLength={4000} value={r.notes} onChange={set('notes')} /></label>
      <button type="button" className="main" disabled={!ready || busy} onClick={() => run(`/cases/${c.id}/reviews`, { findings: r.findings, causes: r.causes, basis: r.basis, certainty: r.certainty, inspection_needed: r.inspection === 'yes', referral_reason: r.inspection === 'yes' ? r.referral_reason : '', next_step: r.next_step, notes: r.notes })}>Save assessment</button>
      <details><summary>Ask the grower for more instead</summary>
        <label>What do you need?<textarea rows={2} maxLength={500} lang={c.language} value={ask} onChange={(e) => setAsk(e.target.value)} /></label>
        <button type="button" className="second" disabled={ask.trim().length < 3 || busy} onClick={() => run(`/cases/${c.id}/request-evidence`, { note: ask })}>Send request</button>
      </details>
    </section>
  );
}

function Opinions({ c }: { c: CaseFull }) {
  if (!c.reviews.length) return null;
  return <section><h2>Assessments</h2>
    {c.reviews_differ && <p className="warn">The reviewers disagree. Both opinions are kept.</p>}
    {c.reviews.map((r) => <article key={r.at} className="panel">
      <p><b>{r.reviewer}</b>, {r.speciality ?? 'speciality not given'} · {when(r.at)}{c.round > 1 && ` · round ${r.round}`}</p>
      <p>{r.is_practice && <span className="tag practice-tag">Practice review</span>}{r.provisional && <span className="tag needs_evidence">Provisional</span>}{r.saw_suggestions_before && <span className="tag withdrawn">Had seen suggestions</span>}</p>
      <p>Seen: {r.findings.map((x) => FINDINGS[x]).join(', ')}</p><p>Possible causes: <b>{r.causes.map((x) => CAUSES[x]).join(', ')}</b></p>
      <p>{BASES[r.basis]}. Certainty: {r.certainty}. {r.inspection_needed ? `Inspection needed: ${r.referral_reason}` : 'No inspection needed.'}</p><p>Next step: {r.next_step}</p>{r.notes && <p className="muted">{r.notes}</p>}</article>)}
  </section>;
}

function Suggestions({ c }: { c: CaseFull }) {
  const latest = Object.values(Object.fromEntries(c.suggestions!.filter((s) => s.kind !== 'image_baseline').map((s) => [s.kind, s])));
  return <section><h2>Software suggestions</h2><p className="muted">Not a diagnosis, and not part of any specialist’s opinion.</p>
    {latest.map((s) => <article key={s.kind} className="panel"><p><b>{s.kind === 'rules' ? 'Rules' : 'Gemini'}</b> <small>{s.version} · {when(s.at)}</small></p>
      {s.kind === 'rules' ? <><p>{{ refer: 'Suggested an inspection', deferred: 'Had too little to go on', no_referral: 'Saw no reason for an inspection' }[s.output.referral as string]}.</p>{s.output.reasons.length > 0 && <ul>{s.output.reasons.map((r: string) => <li key={r}>{plain(r)}</li>)}</ul>}</>
        : s.output.failed ? <p>Gemini gave no usable reply, so the rules chose the question.</p>
        : <p>Saw: {s.output.observations.map((o: any) => `${FINDINGS[o.finding]?.toLowerCase()} (${plain(o.photo).toLowerCase()})`).join(', ') || 'nothing certain'}.</p>}</article>)}
    {c.suggestions!.filter((s) => s.kind === 'image_baseline').map((s) => <article key={s.at} className="panel"><p><b>Image model</b> <small>{s.version}</small></p><p>{plain(s.output.symptom_class)}. {s.output.limit}</p></article>)}
  </section>;
}

const CHECKS: Record<string, string> = {
  no_duplicate: 'It is not a duplicate of another case', permissions_checked: 'The permissions cover this use', gaps_checked: 'Missing fields are recorded correctly',
  evidence_supports_label: 'The evidence supports the conclusion',
};

function CuratorTools({ c, act }: { c: CaseFull; act: Act }) {
  const [people, setPeople] = useState<{ id: string; code: string; speciality: string | null; is_practice: boolean }[]>([]);
  const [dup, setDup] = useState<{ same_photo: string[]; same_plot_and_time: string[] } | null>(null);
  const [who, setWho] = useState('');
  const [why, setWhy] = useState('');
  const [checks, setChecks] = useState<string[]>(Object.entries(c.curation?.checks ?? {}).filter(([, v]) => v).map(([k]) => k));
  const [notes, setNotes] = useState(c.curation?.notes ?? '');
  useEffect(() => {
    api('GET', '/reviewers').then(setPeople).catch(() => {});
    api('GET', `/cases/${c.id}/duplicates`).then(setDup).catch(() => {});
  }, [c.id]);
  const open = c.status === 'submitted' || c.status === 'needs_evidence';
  const free = people.filter((p) => p.is_practice === (c.kind === 'demonstration') && !c.assigned.some((a: any) => a.id === p.id));
  const same = dup && [...dup.same_photo, ...dup.same_plot_and_time];
  return (
    <section className="panel"><h2>Curator</h2>
      <p>Reviewers: {c.assigned.map((a: any) => `${a.code} (${a.speciality ?? '–'})`).join(', ') || 'none yet'}</p>
      {open && <div className="row"><select aria-label="Add a reviewer" value={who} onChange={(e) => setWho(e.target.value)}><option value="">Add a reviewer</option>{free.map((p) => <option key={p.id} value={p.id}>{p.code} – {p.speciality ?? 'no speciality'}</option>)}</select>
        <button type="button" className="second" disabled={!who} onClick={() => act('POST', `/cases/${c.id}/assign`, { reviewer_id: who }).then(() => setWho(''))}>Assign</button></div>}
      {c.status === 'submitted' && c.reviews.length > 0 && <><label>Close as unresolved, because<textarea rows={2} value={why} onChange={(e) => setWhy(e.target.value)} /></label><button type="button" className="second" disabled={why.trim().length < 3} onClick={() => act('POST', `/cases/${c.id}/close-unresolved`, { note: why })}>Close case</button></>}
      {(c.status === 'assessed' || c.status === 'unresolved') && <>
        <p>Permission for research and training: <b>{c.permissions?.training ? 'given' : 'not given'}</b>. For showing: <b>{c.permissions?.display ? 'given' : 'not given'}</b>.</p>
        {dup && <p>{same!.length ? `Possible duplicates: ${[...new Set(same)].join(', ')}` : 'No other case has the same photo, or the same plot within three days.'}</p>}
        <Checks legend="Check before export" options={CHECKS} value={checks} onChange={setChecks} />
        <label>Notes<textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
        <button type="button" className="main" onClick={() => act('PUT', `/cases/${c.id}/curation`, { ...Object.fromEntries(Object.keys(CHECKS).map((k) => [k, checks.includes(k)])), notes })}>Save checks</button>
        {c.curation && <p className="ok">{c.curation.eligible ? 'All checks passed. The case can be exported.' : 'Saved. The case stays out of exports until every check passes.'}</p>}
      </>}
    </section>
  );
}

function Trail({ c }: { c: CaseFull }) {
  const text = useAnswerText();
  return <details><summary>Full history</summary>
    <ul>{c.transitions.map((x, i) => <li key={i}>{when(x.at)}: {plain(x.event)}{x.reason && ` (${x.reason})`}</li>)}</ul>
    {!!c.history?.length && <ul>{c.history.map((h, i) => <li key={i}>{when(h.at)}: {plain(h.field)} = {text(h.field, h.value)} <span className="muted">({h.source})</span></li>)}</ul>}
  </details>;
}
