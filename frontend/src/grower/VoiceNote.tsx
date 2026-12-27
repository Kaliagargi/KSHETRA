import { useEffect, useRef, useState } from 'react';
import type { Shot } from '../draft';
import { Alert, useT } from '../ui';

const LIMIT_S = 120;

export function VoiceNote({ note, onNote }: { note?: Shot; onNote: (n?: Shot) => void }) {
  const t = useT();
  const rec = useRef<MediaRecorder | null>(null);
  const [seconds, setSeconds] = useState(-1);
  const [failed, setFailed] = useState(false);
  const [url, setUrl] = useState('');

  useEffect(() => {
    if (!note) return setUrl('');
    const u = URL.createObjectURL(note.blob);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [note?.blob]);
  useEffect(() => {
    if (seconds < 0) return;
    if (seconds >= LIMIT_S) rec.current?.stop();
    const timer = setTimeout(() => setSeconds((s) => (s < 0 ? s : s + 1)), 1000);
    return () => clearTimeout(timer);
  }, [seconds]);
  useEffect(() => () => rec.current?.stream.getTracks().forEach((x) => x.stop()), []);

  const start = async () => {
    setFailed(false);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const r = new MediaRecorder(stream, { audioBitsPerSecond: 32000 });
      const parts: Blob[] = [];
      r.ondataavailable = (e) => parts.push(e.data);
      r.onstop = () => {
        stream.getTracks().forEach((x) => x.stop());
        setSeconds(-1);
        const blob = new Blob(parts, { type: r.mimeType });
        if (blob.size) onNote({ clientId: crypto.randomUUID(), blob, takenAt: new Date().toISOString(), problems: [] });
      };
      rec.current = r;
      r.start();
      setSeconds(0);
    } catch { setFailed(true); }
  };
  if (!navigator.mediaDevices || !window.MediaRecorder) return null;
  return (
    <div className="voice">
      {seconds >= 0
        ? <button type="button" className="recording" onClick={() => rec.current?.stop()}>■ {t('stop')} · {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</button>
        : <button type="button" className="second" onClick={start}><span aria-hidden>●</span> {t('record')}</button>}
      {url && seconds < 0 && <div className="row"><audio controls src={url} aria-label={t('recorded')} />{!note?.sent && <button type="button" className="link" onClick={() => onNote(undefined)}>{t('delete')}</button>}</div>}
      {failed && <Alert>{t('noMic')}</Alert>}
    </div>
  );
}
