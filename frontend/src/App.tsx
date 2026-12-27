import { lazy, Suspense, useEffect, useState } from 'react';
import { api, getSession } from './api';
import { Home } from './grower/Home';
import { ReportPage } from './grower/ReportPage';
import { Settings } from './grower/Settings';
import { Wizard } from './grower/Wizard';
import { LangContext, MapOff, useT } from './ui';
import type { Lang } from './i18n';

const Staff = lazy(() => import('./staff/Staff'));
const FieldMap = lazy(() => import('./grower/FieldMap').catch(() => ({ default: MapOff })));

export const go = (path: string) => { location.hash = path; };

export function App() {
  const [path, setPath] = useState(location.hash.slice(1) || '/');
  const [lang, setLang] = useState<Lang>((localStorage.getItem('kshetra.lang') as Lang) || 'gu');
  const [, redraw] = useState(0);

  useEffect(() => {
    const moved = () => { setPath(location.hash.slice(1) || '/'); window.scrollTo(0, 0); };
    const session = () => redraw((n) => n + 1);
    window.addEventListener('hashchange', moved);
    window.addEventListener('session', session);
    return () => { window.removeEventListener('hashchange', moved); window.removeEventListener('session', session); };
  }, []);
  const staff = path.startsWith('/staff');
  useEffect(() => { document.documentElement.lang = staff ? 'en' : lang; }, [lang, staff]);

  const choose = (l: Lang) => {
    localStorage.setItem('kshetra.lang', l);
    setLang(l);
    if (getSession()?.user.role === 'grower') api('PUT', '/me/language', { language: l }).catch(() => {});
  };

  const [, page, id] = path.split('/');
  return (
    <LangContext.Provider value={lang}>
      <Suspense fallback={<p className="pad" role="status">…</p>}>
        {staff ? <Staff path={path} />
          : page === 'report' ? <Wizard />
          : page === 'case' && id ? <ReportPage key={id} id={id} />
          : page === 'field' && id ? <Shell><FieldMap key={id} plotId={id} /></Shell>
          : page === 'settings' ? <Settings onLang={choose} />
          : <Home onLang={choose} />}
      </Suspense>
    </LangContext.Provider>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  const t = useT();
  return <><header className="bar"><a className="back" href="#/">← {t('back')}</a></header><main>{children}</main></>;
}
