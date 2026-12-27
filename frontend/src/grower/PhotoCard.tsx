import { useEffect, useRef, useState } from 'react';
import type { Shot } from '../draft';
import type { Key } from '../i18n';
import { preparePhoto } from '../photo';
import { Alert, Listen, useT } from '../ui';
import { SKIP_REASONS, type View } from '../vocab';

interface Props {
  view: View; shot?: Shot; skip?: string; progress?: number;
  onShot: (s: Shot) => void; onRetake: () => void; onSkip?: (reason: string | null) => void;
}

/** One guided photo: how to take it, a check on the phone, then retake, keep or skip with a reason. */
export function PhotoCard({ view, shot, skip, progress, onShot, onRetake, onSkip }: Props) {
  const t = useT();
  const camera = useRef<HTMLInputElement>(null);
  const gallery = useRef<HTMLInputElement>(null);
  const [url, setUrl] = useState('');
  const [bad, setBad] = useState(false);
  const [busy, setBusy] = useState(false);
  const [skipping, setSkipping] = useState(false);

  useEffect(() => {
    if (!shot) return setUrl('');
    const u = URL.createObjectURL(shot.blob);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [shot?.blob]);

  const pick = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setBusy(true); setBad(false); setSkipping(false);
    try {
      const { blob, quality, takenAt } = await preparePhoto(file);
      onShot({ clientId: crypto.randomUUID(), blob, takenAt, problems: quality.problems });
    } catch { setBad(true); }
    setBusy(false);
  };
  const again = () => { onRetake(); camera.current?.click(); };
  const name = t(`p.${view}` as Key), how = t(`p.${view}.how` as Key);
  return (
    <section className="photo-card" aria-label={name}>
      <h2>{name} <Listen text={`${name}. ${how}`} /></h2>
      <p>{how}</p>
      <input ref={camera} hidden type="file" accept="image/*" capture="environment" onChange={pick} data-testid={`camera-${view}`} />
      <input ref={gallery} hidden type="file" accept="image/*" onChange={pick} />
      {url && <img src={url} alt={name} />}
      {bad && <Alert>{t('badPhoto')}</Alert>}
      {shot && !shot.sent && shot.problems.map((p) => <p key={p} className="warn" role="status">{t(`b.${p}` as Key)}</p>)}
      {shot?.sent ? <p className="ok" role="status">✓ {t('photoSent')}</p>
        : progress !== undefined && progress < 1 && <label className="muted">{t('uploading')} <progress value={progress} /></label>}
      {skip && !shot && <p className="muted">{t('skipped')}: {t(`k.${skip}` as Key)}</p>}
      <div className="row">
        <button type="button" className={shot ? 'second' : 'main'} disabled={busy} onClick={shot ? again : () => camera.current?.click()}>{t(shot ? 'retake' : 'takePhoto')}</button>
        {!shot && <button type="button" className="second" disabled={busy} onClick={() => gallery.current?.click()}>{t('fromGallery')}</button>}
      </div>
      {onSkip && !shot && !skipping && <button type="button" className="link" onClick={() => setSkipping(true)}>{t('skipPhoto')}</button>}
      {onSkip && !shot && skipping && (
        <fieldset className="choices"><legend>{t('skipWhy')}</legend><div className="chips">
          {SKIP_REASONS.map((r) => <button type="button" key={r} className="chip" aria-pressed={skip === r} onClick={() => { onSkip(r); setSkipping(false); }}>{t(`k.${r}`)}</button>)}
        </div></fieldset>
      )}
    </section>
  );
}
