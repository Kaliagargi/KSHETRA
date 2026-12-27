import { useState } from 'react';
import type { Answer } from '../draft';
import type { Key } from '../i18n';
import { Choices, useAnswerText, useT } from '../ui';
import { EXTRA, PLAN, STORY, type Field } from '../vocab';

/** Reads the answers back. Tapping "change" opens the same choices again. */
export function ReadBack({ answers, onChange }: { answers: Record<string, Answer>; onChange?: (f: Field, v: any) => void }) {
  const t = useT();
  const text = useAnswerText();
  const [open, setOpen] = useState<Field | null>(null);
  const fields = [...STORY, ...PLAN, ...EXTRA.filter((f) => answers[f])];
  return (
    <dl className="readback">
      {answers.story_text?.value && <div><dt>{t('q.story_text')}</dt><dd>“{answers.story_text.value}”</dd></div>}
      {fields.map((f) => (
        <div key={f} className={answers[f] ? '' : 'gap'}>
          {open === f && onChange ? <><Choices field={f} value={answers[f]?.value} onChange={(v) => onChange(f, v)} /><button type="button" className="second" onClick={() => setOpen(null)}>{t('save')}</button></> : <>
            <dt>{t(`q.${f}` as Key)}</dt>
            <dd>{text(f, answers[f]?.value)}{onChange && answers[f]?.source === 'server' && <small>{t('fromWords')}</small>}</dd>
            {onChange && <button type="button" className="link" onClick={() => setOpen(f)} aria-label={`${t('change')}: ${t(`q.${f}` as Key)}`}>{t('change')}</button>}
          </>}
        </div>
      ))}
    </dl>
  );
}
