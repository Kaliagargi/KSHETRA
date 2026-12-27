import { useEffect, useState } from 'react';
import { api, getSession, setSession, type CaseRow, type Session } from '../api';
import { go } from '../App';
import { LangContext } from '../ui';
import { CasePage } from './CasePage';
import { Exports, FollowUps, Numbers, Sources, Withdrawals } from './Curator';
import { day, problem, STATUS } from './words';

const TABS = [['', 'Cases'], ['follow-ups', 'Follow-ups'], ['exports', 'Exports'], ['numbers', 'Numbers'], ['withdrawals', 'Withdrawals'], ['sources', 'Sources']];

/** Specialist and curator screens, in English. */
export default function Staff({ path }: { path: string }) {
  const user = getSession()?.user;
  const [, , page = '', id] = path.split('/');
  if (!user || user.role === 'grower') return <Login grower={!!user} />;
  const curator = user.role === 'curator';
  const tabs = curator ? TABS : TABS.filter(([k]) => k === '' || k === 'sources');
  const out = async () => { await api('POST', '/logout').catch(() => {}); setSession(null); };
  return (
    <LangContext.Provider value="en">
      <div className="staff">
        <header className="top">
          <div className="brand"><img src="/icon.svg" alt="" width="32" height="32" /><strong>Kshetra review</strong></div>
          <nav aria-label="Sections">{tabs.map(([k, name]) => <a key={k} href={`#/staff/${k}`} aria-current={page === k || (k === '' && page === 'case') ? 'page' : undefined}>{name}</a>)}</nav>
          <span>{user.code}{user.is_practice && ' (practice)'} <button type="button" className="link" onClick={out}>Sign out</button></span>
        </header>
        <main>
          {page === 'case' && id ? <CasePage key={id} id={id} curator={curator} />
            : page === 'sources' ? <Sources curator={curator} />
            : curator && page === 'follow-ups' ? <FollowUps />
            : curator && page === 'exports' ? <Exports />
            : curator && page === 'numbers' ? <Numbers />
            : curator && page === 'withdrawals' ? <Withdrawals />
            : <Queue curator={curator} />}
        </main>
      </div>
    </LangContext.Provider>
  );
}

function Login({ grower }: { grower: boolean }) {
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  if (grower) {
    return <main className="login"><h1>This phone holds a grower’s reports</h1>
      <p>Signing in here would replace them. Use another browser or a private window for specialist work.</p><a href="#/">Back to the reports</a></main>;
  }
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try { setSession(await api<Session>('POST', '/login', { login, password })); go('/staff'); } catch (x) { setError(problem(x)); }
  };
  return (
    <main className="login"><h1>Specialist sign-in</h1>
      <form onSubmit={submit}>
        <label>Login<input value={login} autoComplete="username" autoCapitalize="none" onChange={(e) => setLogin(e.target.value)} /></label>
        <label>Password<input type="password" value={password} autoComplete="current-password" onChange={(e) => setPassword(e.target.value)} /></label>
        {error && <p className="alert" role="alert">{error}</p>}
        <button type="submit" className="main" disabled={!login || !password}>Sign in</button>
      </form>
      <p className="muted">Accounts are made by the project team.</p><a href="#/">Grower app</a>
    </main>
  );
}

function Queue({ curator }: { curator: boolean }) {
  const [rows, setRows] = useState<CaseRow[] | null>(null);
  const [error, setError] = useState('');
  const [show, setShow] = useState<'open' | 'all'>('open');
  useEffect(() => { api<CaseRow[]>('GET', '/cases').then(setRows).catch((e) => setError(problem(e))); }, []);
  if (error) return <p className="alert" role="alert">{error}</p>;
  if (!rows) return <p role="status">Loading cases…</p>;
  const todo = (c: CaseRow) => !c.withdrawn_at && (curator ? c.status === 'submitted' || c.status === 'needs_evidence' : c.status === 'submitted' && !c.my_review_saved);
  const list = show === 'open' ? rows.filter(todo).reverse() : rows;
  return (
    <>
      <h1>{curator ? 'Cases' : 'Cases assigned to you'}</h1>
      <div className="langs" role="group" aria-label="Filter">
        <button type="button" aria-pressed={show === 'open'} onClick={() => setShow('open')}>To do ({rows.filter(todo).length})</button>
        <button type="button" aria-pressed={show === 'all'} onClick={() => setShow('all')}>All ({rows.length})</button>
      </div>
      {!list.length ? <p className="muted">{show === 'open' ? 'Nothing is waiting.' : 'No cases yet.'}</p> : (
        <div className="scroll"><table>
          <thead><tr><th>Case</th><th>Submitted</th><th>District</th><th>State</th>{curator && <><th>Reviewers</th><th>Needs attention</th></>}</tr></thead>
          <tbody>{list.map((c) => (
            <tr key={c.id}>
              <td><a href={`#/staff/case/${c.id}`}>{c.code}</a>{c.kind === 'demonstration' && <span className="tag practice-tag">Practice</span>}</td>
              <td>{c.submitted_at ? day(c.submitted_at) : '–'}</td><td>{c.district}</td>
              <td>{c.withdrawn_at ? 'Withdrawn' : STATUS[c.status]}</td>
              {curator && <><td>{c.assigned}</td><td>{[!c.assigned && !c.withdrawn_at && 'no reviewer', c.photos_held ? `${c.photos_held} photo${c.photos_held > 1 ? 's' : ''} to check` : '', c.reviews_differ && 'reviewers disagree'].filter(Boolean).join(', ') || '–'}</td></>}
            </tr>))}</tbody>
        </table></div>
      )}
    </>
  );
}
