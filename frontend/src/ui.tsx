import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { ApiError, getFile, isOffline } from './api';
import { isKey, say, type Key, type Lang } from './i18n';
import { ALONE, MULTI, OPTIONS, type Field } from './vocab';

export const LangContext = createContext<Lang>('gu');
export const useLang = () => useContext(LangContext);
export function useT() {
  const lang = useLang();
  return (key: Key, vars?: Record<string, string | number>) => say(lang, key, vars);
}

export function useErrorText() {
  const t = useT();
  return (e: unknown) => {
    if (isOffline(e)) return t('e.offline');
    const key = `e.${e instanceof ApiError ? e.code : 'any'}`;
    return t(isKey(key) ? key : 'e.any');
  };
}

const VOICE: Record<Lang, string> = { gu: 'gu', hi: 'hi', en: 'en' };
/** Reads a text aloud. Shown only when this phone has a voice for the language. */
export function Listen({ text }: { text: string }) {
  const lang = useLang();
  const t = useT();
  const [voice, setVoice] = useState<SpeechSynthesisVoice | null>(null);
  useEffect(() => {
    const synth = window.speechSynthesis;
    if (!synth) return;
    const find = () => setVoice(synth.getVoices().find((v) => v.lang.toLowerCase().startsWith(VOICE[lang])) ?? null);
    find();
    synth.addEventListener?.('voiceschanged', find);
    return () => { synth.removeEventListener?.('voiceschanged', find); synth.cancel(); };
  }, [lang]);
  if (!voice) return null;
  return (
    <button type="button" className="listen" onClick={() => {
      const u = new SpeechSynthesisUtterance(text);
      u.voice = voice; u.lang = voice.lang; u.rate = 0.9;
      speechSynthesis.cancel(); speechSynthesis.speak(u);
    }}><span aria-hidden>▶</span> {t('listen')}</button>
  );
}

/** Large answer buttons for one question. */
export function Choices({ field, value, onChange }: { field: Field; value: any; onChange: (v: any) => void }) {
  const t = useT();
  const multi = MULTI.includes(field);
  const picked: string[] = Array.isArray(value) ? value : value ? [value] : [];
  const tap = (o: string) => {
    if (!multi || o === 'unknown') return onChange(o);
    if (ALONE.includes(o)) return onChange([o]);
    const rest = picked.filter((p) => p !== 'unknown' && !ALONE.includes(p));
    const next = rest.includes(o) ? rest.filter((p) => p !== o) : [...rest, o];
    onChange(next.length ? next : 'unknown');
  };
  return (
    <fieldset className="choices">
      <legend>{t(`q.${field}`)} <Listen text={t(`q.${field}`)} /></legend>
      <div className="chips">
        {[...OPTIONS[field], 'unknown'].map((o) => (
          <button type="button" key={o} className={'chip' + (o === 'unknown' ? ' quiet' : '')} aria-pressed={picked.includes(o)} onClick={() => tap(o)}>
            {t(`v.${o}` as Key)}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

export function useAnswerText() {
  const t = useT();
  return (field: string, value: any): string => {
    if (value === null || value === undefined || value === '') return t('notAnswered');
    if (field === 'purchase_amount_inr') return `₹${value}`;
    if (field === 'story_text' || field === 'purchase_item') return String(value);
    return (Array.isArray(value) ? value : [value]).map((v) => (isKey(`v.${v}`) ? t(`v.${v}` as Key) : v)).join(', ');
  };
}

export function useMissingText() {
  const t = useT();
  return ({ item, reason }: { item: string; reason: string }) => {
    const view = item.replace('photo_', '');
    const name = item.startsWith('photo_') ? `${t('m.photo')}: ${t(`p.${view}` as Key)}`
      : isKey(`m.${item}`) ? t(`m.${item}` as Key) : t(`q.${item}` as Key).replace(/\?$/, '');
    const why = isKey(`why.${reason}`) ? t(`why.${reason}` as Key) : isKey(`k.${reason}`) ? t(`k.${reason}` as Key)
      : ['not_taken', 'not_answered', 'not_given', 'no_boundary'].includes(reason) ? '' : t('why.none');
    return why ? `${name} (${why})` : name;
  };
}

/** A private picture or voice note. It needs the sign-in token, so it cannot be a plain link. */
export function PrivateFile({ id, alt, audio, onOpen }: { id: string; alt: string; audio?: boolean; onOpen?: (url: string) => void }) {
  const [url, setUrl] = useState('');
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let made = '', gone = false;
    getFile(`/media/${id}/content`).then((b) => {
      if (gone) return;
      made = URL.createObjectURL(b);
      setUrl(made);
    }).catch(() => !gone && setFailed(true));
    return () => { gone = true; if (made) URL.revokeObjectURL(made); };
  }, [id]);
  if (failed) return <div className="photo-empty" role="img" aria-label={alt}>–</div>;
  if (!url) return <div className="photo-empty" aria-busy="true" />;
  if (audio) return <audio controls src={url} aria-label={alt} />;
  return onOpen ? <button type="button" className="photo-open" onClick={() => onOpen(url)}><img src={url} alt={alt} /></button> : <img src={url} alt={alt} />;
}

export function Alert({ children }: { children: ReactNode }) {
  return <p className="alert" role="alert">{children}</p>;
}
export function Bar({ title, onBack, children }: { title: string; onBack: () => void; children?: ReactNode }) {
  const t = useT();
  return <header className="bar"><button type="button" className="back" onClick={onBack} aria-label={t('back')}>←</button><h1>{title}</h1>{children}</header>;
}
/** Stands in for a map that could not be loaded, for example without a connection. */
export function MapOff(_: object) {
  const t = useT();
  return <p className="muted">{t('mapOff')}</p>;
}
