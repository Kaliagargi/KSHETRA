import { lazy, Suspense, useEffect, useState } from 'react';
import { api, getSession, isOffline, type CaseRow, type Plot } from '../api';
import { go } from '../App';
import { loadDraft, saveDraft, sendReport, type Draft } from '../draft';
import { districtName, shortDate, type Lang } from '../i18n';
import { MapOff, useLang, useT } from '../ui';

const PlotsMap = lazy(() => import('./PlotsMap').catch(() => ({ default: MapOff })));

export function statusKey(c: { status: string; withdrawn_at: string | null; reviews: number | unknown[] }) {
  if (c.withdrawn_at) return 'withdrawn' as const;
  if (c.status === 'needs_evidence' || c.status === 'draft') return c.status;
  return (Array.isArray(c.reviews) ? c.reviews.length : c.reviews) ? ('reviewed' as const) : ('submitted' as const);
}

export function LangPicker({ onLang }: { onLang: (l: Lang) => void }) {
  const lang = useLang();
  return (
    <div className="langs" role="group" aria-label="Language">
      {([['gu', 'ગુજરાતી'], ['hi', 'हिंदी'], ['en', 'English']] as const).map(([l, name]) => (
        <button type="button" key={l} lang={l} aria-pressed={l === lang} onClick={() => onLang(l)}>{name}</button>
      ))}
    </div>
  );
}

export function Home({ onLang }: { onLang: (l: Lang) => void }) {
  const t = useT();
  const lang = useLang();
  const [rows, setRows] = useState<CaseRow[]>([]);
  const [plots, setPlots] = useState<Plot[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);

  useEffect(() => {
    let gone = false, timer = 0, wait = 3000;
    const refresh = () => {
      if (getSession()?.user.role !== 'grower') return;
      api<CaseRow[]>('GET', '/cases').then((r) => !gone && setRows(r)).catch(() => {});
      api<Plot[]>('GET', '/plots').then((p) => !gone && setPlots(p)).catch(() => {});
    };
    const resume = async () => {
      const d = await loadDraft();
      if (gone) return;
      setDraft(d);
      if (!d?.wantsSending) return;
      // A report the grower already sent, but which never got through.
      try {
        await sendReport(d);
        if (!gone) setDraft(null);
        refresh();
      } catch (e) {
        if (isOffline(e)) {
          // A weak signal often drops one request without the phone noticing, so do not wait for "online".
          clearTimeout(timer);
          if (!gone) timer = window.setTimeout(resume, wait);
          wait = Math.min(wait * 2, 60000);
        } else d.wantsSending = false; // needs the grower: show it as unfinished again
        await saveDraft(d);
        if (!gone) setDraft({ ...d });
      }
    };
    refresh();
    resume();
    window.addEventListener('online', resume);
    return () => { gone = true; clearTimeout(timer); window.removeEventListener('online', resume); };
  }, []);

  // The draft on this phone has its own button above. Any other unsent report stays reachable here.
  const list = rows.filter((c) => c.status !== 'draft' || (c.client_id !== draft?.clientId && !c.withdrawn_at));
  return (
    <>
      <header className="top">
        <div className="brand"><img src="/icon.svg" alt="" width="36" height="36" /><strong>{t('app')}</strong></div>
        <a href="#/settings">{t('settings')}</a>
      </header>
      <main className="home">
        <LangPicker onLang={onLang} />
        <button type="button" className="hero" onClick={() => go('/report')}>
          <span>{draft && !draft.wantsSending ? t('continueDraft') : t('report')}</span><small>{t('reportSub')}</small>
        </button>
        {draft?.wantsSending && <p className="note" role="status">{t('waitingSignal')}</p>}
        <section>
          <h2>{t('myReports')}</h2>
          {!list.length && <p className="muted">{t('noReports')}</p>}
          <ul className="rows">
            {list.map((c) => {
              const s = statusKey(c);
              return (
                <li key={c.id}><a href={`#/case/${c.id}`}>
                  <span><b>{shortDate(lang, c.created_at)}</b><small>{c.code}{c.kind === 'demonstration' && ` · ${t('practice')}`}</small></span>
                  <span className={`tag ${s}`}>{t(s)}</span>
                </a></li>
              );
            })}
          </ul>
        </section>
        <section>
          <h2>{t('myFields')}</h2>
          <Suspense fallback={<div className="map" />}><PlotsMap plots={plots} /></Suspense>
          <ul className="rows">
            {plots.map((p) => (
              <li key={p.id}><a href={`#/field/${p.id}`}><span><b>{p.nickname || districtName(lang, p.district)}</b><small>{p.code}</small></span><span className="link">{t(p.boundary ? 'change' : 'markField')}</span></a></li>
            ))}
          </ul>
        </section>
      </main>
    </>
  );
}
