import { useEffect, useState } from 'react';
import { api, getFile } from '../api';
import { day, plain, problem, when } from './words';

function useList<T>(path: string) {
  const [rows, setRows] = useState<T | null>(null);
  const [error, setError] = useState('');
  const load = () => api<T>('GET', path).then((r) => { setRows(r); setError(''); }).catch((e) => setError(problem(e)));
  useEffect(() => { load(); }, [path]);
  return { rows, error, setError, load };
}
const Problem = ({ text }: { text: string }) => (text ? <p className="alert" role="alert">{text}</p> : null);

interface ExportRow { id: string; number: number; purpose: string; practice: boolean; at: string; cases: string[]; withdrawn_since: string[]; left_out?: Record<string, number> }
const LEFT_OUT: Record<string, string> = { withdrawn: 'withdrawn', practice_case: 'practice', real_case: 'real, not practice', no_permission: 'no permission for this use', not_closed: 'still open', no_review: 'no specialist review', not_curated: 'not checked by a curator' };

export function Exports() {
  const { rows, error, setError, load } = useList<ExportRow[]>('/exports');
  const [purpose, setPurpose] = useState('training');
  const [practice, setPractice] = useState(false);
  const [made, setMade] = useState<ExportRow | null>(null);
  const make = async () => {
    try { setMade(await api('POST', '/exports', { purpose, practice })); load(); } catch (e) { setError(problem(e)); }
  };
  const save = async (e: ExportRow) => {
    try {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(await getFile(`/exports/${e.id}/file`));
      a.download = `export-${String(e.number).padStart(4, '0')}-${e.purpose}.zip`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    } catch (x) { setError(problem(x)); load(); }
  };
  return (
    <><h1>Exports</h1><Problem text={error} />
      <section className="panel narrow"><h2>New export</h2>
        <label>Purpose<select value={purpose} onChange={(e) => setPurpose(e.target.value)}><option value="training">Training a model</option><option value="evaluation">Testing a model</option><option value="display">Showing to others</option></select></label>
        <label className="check"><input type="checkbox" checked={practice} onChange={(e) => setPractice(e.target.checked)} /><span>Practice cases only. The file is marked as practice data.</span></label>
        <button type="button" className="main" onClick={make}>Make export</button>
        {made && <div role="status"><p className="ok">Export {made.number} holds {made.cases.length} case{made.cases.length === 1 ? '' : 's'}.</p>{!!Object.keys(made.left_out ?? {}).length && <p>Left out: {Object.entries(made.left_out!).map(([k, n]) => `${n} ${LEFT_OUT[k] ?? k}`).join(', ')}.</p>}</div>}
      </section>
      {!!rows?.length && <div className="scroll"><table><thead><tr><th>No.</th><th>Made</th><th>Purpose</th><th>Cases</th><th></th></tr></thead><tbody>
        {rows.map((e) => <tr key={e.id}><td>{e.number}</td><td>{when(e.at)}</td><td>{plain(e.purpose)}{e.practice && <span className="tag practice-tag">Practice</span>}</td><td>{e.cases.join(', ') || 'none'}</td>
          <td>{e.withdrawn_since.length ? <span className="warn">Do not use: {e.withdrawn_since.join(', ')} withdrawn since</span> : <button type="button" className="link" onClick={() => save(e)}>Download</button>}</td></tr>)}
      </tbody></table></div>}
    </>
  );
}

export function Numbers() {
  const { rows: n, error } = useList<any>('/metrics');
  if (!n) return error ? <Problem text={error} /> : <p role="status">Loading…</p>;
  const r = n.referral, value = (x: number | null, unit: string) => (x == null ? 'no data yet' : `${x} ${unit}`);
  const line = (name: string, v: string) => <tr key={name}><th scope="row">{name}</th><td>{v}</td></tr>;
  return (
    <><h1>Numbers</h1><p>Real cases only. Practice and withdrawn cases are not counted.</p>
      <div className="scroll"><table className="numbers">
        <tbody>
          {line('Reports finished', `${n.completed} of ${n.started} started, from ${n.farms} farm${n.farms === 1 ? '' : 's'}`)}
          {line('Middle time to finish a report', value(n.median_minutes_to_submit, 'minutes'))}
          {line('Photos taken again', String(n.photo_retakes))}{line('Answers corrected', String(n.corrections))}{line('Questions left unanswered', String(n.unanswered_questions))}
          {line('Reviewed', `${n.reviewed} of ${n.completed}`)}{line('Middle wait for a review', value(n.median_hours_to_review, 'hours'))}
          {line('Left unresolved', `${n.unresolved} of ${n.reviewed}`)}{line('Reviewers disagreed', `${n.disagreements} of ${n.reviewed}`)}
        </tbody></table></div>
      <h2>Did the app send the right cases for inspection?</h2>
      <div className="scroll"><table><thead><tr><th>Specialist’s view</th><th>Cases</th><th>App suggested it</th><th>App did not</th><th>App had too little to go on</th></tr></thead><tbody>
        <tr><th scope="row">Inspection needed</th><td>{r.needed}</td><td>{r.needed_and_referred}</td><td>{r.needed_but_missed}</td><td>{r.needed_but_deferred}</td></tr>
        <tr><th scope="row">Not needed</th><td>{r.not_needed}</td><td>{r.not_needed_but_referred}</td><td>{r.not_needed - r.not_needed_but_referred - r.not_needed_but_deferred}</td><td>{r.not_needed_but_deferred}</td></tr>
        <tr><th scope="row">Specialists differ</th><td>{r.specialists_differ}</td><td>–</td><td>–</td><td>–</td></tr>
      </tbody></table></div>
      <h2>Purchases</h2>
      <p>{n.purchases.intended} grower report{n.purchases.intended === 1 ? '' : 's'} planned a purchase. Later, {n.purchases.later_bought} bought, {n.purchases.later_did_not_buy} did not, and {n.purchases.not_known} are not known. This does not show money saved.</p>
    </>
  );
}

export function FollowUps() {
  const { rows, error } = useList<any[]>('/follow-ups');
  return <><h1>Follow-ups to chase</h1><Problem text={error} />{rows && !rows.length && <p className="muted">None are due.</p>}
    {!!rows?.length && <div className="scroll"><table><thead><tr><th>Case</th><th>Ask between</th><th>Language</th><th>Phone</th></tr></thead><tbody>
      {rows.map((f) => <tr key={f.code}><td><a href={`#/staff/case/${f.case_id}`}>{f.code}</a>{f.kind === 'demonstration' && <span className="tag practice-tag">Practice</span>}</td><td>{day(f.due_from)} and {day(f.due_to)}</td><td>{{ gu: 'Gujarati', hi: 'Hindi', en: 'English' }[f.language as string]}</td><td>{f.phone ?? 'not given'}</td></tr>)}
    </tbody></table></div>}</>;
}

export function Withdrawals() {
  const { rows, error, setError, load } = useList<any[]>('/deletions');
  const [sure, setSure] = useState<number | null>(null);
  const run = (id: number) => api('POST', `/deletions/${id}/carry-out`).then(() => { setSure(null); load(); }).catch((e) => setError(problem(e)));
  return <><h1>Withdrawals</h1><p>Withdrawn cases are hidden from reviewers and exports at once. Deleting the files and answers is done here and is permanent.</p><Problem text={error} />
    {rows && !rows.length && <p className="muted">No withdrawals.</p>}
    {!!rows?.length && <div className="scroll"><table><thead><tr><th>Case</th><th>To delete</th><th>Asked</th><th>Done</th></tr></thead><tbody>
      {rows.map((d) => <tr key={d.id}><td>{d.code}</td><td>{d.action === 'delete_field_boundary' ? 'Field outline' : 'Photos, voice notes and answers'}</td><td>{when(d.requested_at)}</td>
        <td>{d.done_at ? when(d.done_at) : sure === d.id ? <><button type="button" className="text-danger" onClick={() => run(d.id)}>Delete for good</button> <button type="button" className="link" onClick={() => setSure(null)}>Cancel</button></> : <button type="button" className="link" onClick={() => setSure(d.id)}>Delete now</button>}</td></tr>)}
    </tbody></table></div>}</>;
}

export function Sources({ curator }: { curator: boolean }) {
  const [q, setQ] = useState('');
  const [asked, setAsked] = useState('');
  const { rows, error, setError, load } = useList<any[]>(`/sources?q=${encodeURIComponent(asked)}`);
  const flip = (id: number) => api('POST', `/sources/${id}/approve`).then(load).catch((e) => setError(problem(e)));
  return <><h1>Sources</h1><p>Short passages from official pages. Growers are not shown these.</p>
    <form className="row" onSubmit={(e) => { e.preventDefault(); setAsked(q); }}><input aria-label="Search the passages" value={q} onChange={(e) => setQ(e.target.value)} /><button type="submit" className="second">Search</button></form><Problem text={error} />
    {rows && !rows.length && <p className="muted">{asked ? 'No passage matches.' : 'No approved passages yet.'}</p>}
    {rows?.map((s) => <article key={s.id} className="panel"><p><b>{s.title}</b> · {s.region} · {s.published ?? 'no date given'}</p><blockquote>{s.passage}</blockquote>
      <p><a href={s.url} target="_blank" rel="noreferrer">{s.publisher}</a> <small>checked {day(s.checked_on)}</small></p>{s.flag && <p className="warn">{s.flag}</p>}
      {curator && <button type="button" className="second" onClick={() => flip(s.id)}>{s.approved ? 'Hide from reviewers' : 'Approve for reviewers'}</button>}</article>)}</>;
}
