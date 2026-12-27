import { useState } from 'react';
import { api, getSession, setSession, type Session } from '../api';
import { go } from '../App';
import type { Lang } from '../i18n';
import { Alert, Bar, useErrorText, useT } from '../ui';
import { LangPicker } from './Home';

export function Settings({ onLang }: { onLang: (l: Lang) => void }) {
  const t = useT();
  const words = useErrorText();
  const session = getSession();
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const open = async () => {
    try {
      const s = await api<Session>('POST', '/recover', { code });
      setSession({ ...s, recovery_code: code.toUpperCase() });
      go('/');
    } catch (e) { setError(words(e)); }
  };
  return (
    <>
      <Bar title={t('settings')} onBack={() => go('/')} />
      <main>
        <section><h2>{t('language')}</h2><LangPicker onLang={onLang} /></section>
        {session?.recovery_code && (
          <section><h2>{t('code')}</h2><p className="code" translate="no">{session.recovery_code}</p><p className="muted">{t('codeWhy')}</p></section>
        )}
        <section>
          <h2>{t('haveCode')}</h2>
          {session?.recovery_code && <p className="muted">{t('codeSwap')}</p>}
          <input value={code} onChange={(e) => setCode(e.target.value)} aria-label={t('haveCode')} placeholder="XXXX-XXXX-XXXX" autoCapitalize="characters" autoComplete="off" />
          {error && <Alert>{error}</Alert>}
          <button type="button" className="second" disabled={code.length < 12} onClick={open}>{t('openReports')}</button>
        </section>
        <p><a href="#/staff">{t('staff')}</a></p>
      </main>
    </>
  );
}
