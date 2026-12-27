import { createStore, del, get, set } from 'idb-keyval';
import { api, ApiError, getSession, setSession, uploadFile, type CaseFull, type Plot, type Session } from './api';
import type { Lang } from './i18n';
import type { Consent, View } from './vocab';

export interface Shot { clientId: string; blob: Blob; takenAt: string; problems: string[]; sent?: boolean }
export interface Answer { value: any; source: 'selected' | 'corrected' | 'server' }
export interface Draft {
  clientId: string;
  practice: boolean;
  keepOnPhone: boolean;
  helper: boolean;
  lang: Lang;
  consents: Partial<Record<Consent, boolean>>;
  phone: string;
  plotId?: string;
  newPlot: { client_id: string; nickname: string; district: string; planted_on: string; variety: string; irrigation: string };
  answers: Record<string, Answer>;
  shots: Partial<Record<View, Shot>>;
  voice?: Shot;
  step: number;
  /** The grower pressed "send", but the server has not confirmed it yet. */
  wantsSending: boolean;
  caseId?: string;
  code?: string;
  updatedAt: number;
}

export const newDraft = (lang: Lang): Draft => ({
  clientId: crypto.randomUUID(), practice: false, keepOnPhone: false, helper: false, lang, consents: {}, phone: '',
  newPlot: { client_id: crypto.randomUUID(), nickname: '', district: '', planted_on: '', variety: '', irrigation: '' },
  answers: {}, shots: {}, step: 1, wantsSending: false, updatedAt: Date.now(),
});

const box = createStore('kshetra', 'drafts');
const WEEK = 7 * 24 * 3600 * 1000;

export async function loadDraft(): Promise<Draft | null> {
  const d = await get<Draft>('current', box).catch(() => undefined);
  if (d && Date.now() - d.updatedAt > WEEK) {
    await clearDraft();
    return null;
  }
  return d ?? null;
}
/** Returns true only once the phone has really stored it. */
export async function saveDraft(d: Draft): Promise<boolean> {
  if (!d.keepOnPhone) return false;
  try {
    await set('current', { ...d, updatedAt: Date.now() }, box);
    return true;
  } catch {
    return false;
  }
}
export const clearDraft = () => del('current', box).catch(() => {});

type Progress = (view: string, share: number) => void;

/** Makes the server match the draft. Every request carries an ID made on the phone, so repeating it is safe. */
async function push(d: Draft, onProgress?: Progress): Promise<CaseFull> {
  if (!getSession()) setSession(await api<Session>('POST', '/growers', { language: d.lang }));
  if (d.phone && d.consents.follow_up) await api('PUT', '/me/phone', { phone: d.phone });
  if (!d.plotId) {
    const p = d.newPlot;
    const made = await api<Plot>('POST', '/plots', {
      ...p, nickname: p.nickname || null, planted_on: p.planted_on || null, variety: p.variety || null, irrigation: p.irrigation || null,
    });
    d.plotId = made.id;
  }
  let c = await api<CaseFull>('POST', '/cases', {
    client_id: d.clientId, plot_id: d.plotId, kind: d.practice ? 'demonstration' : 'prospective', language: d.lang,
    entered_by: d.helper ? 'helper' : 'grower', consents: d.consents,
  });
  d.caseId = c.id;
  d.code = c.code;
  if (c.status !== 'draft') return c;
  const own = Object.entries(d.answers).filter(([, a]) => a.source !== 'server');
  if (own.length) {
    c = await api('POST', `/cases/${c.id}/observations`, { answers: own.map(([field, a]) => ({ field, value: a.value, source: a.source })) });
  }
  const files: [string, Shot][] = Object.entries(d.shots);
  if (d.voice) files.push(['voice', d.voice]);
  for (const [view, shot] of files) {
    if (shot.sent) continue;
    await uploadFile(c.id, { clientId: shot.clientId, view, blob: shot.blob, takenAt: shot.takenAt }, (n) => onProgress?.(view, n));
    shot.sent = true;
    onProgress?.(view, 1);
  }
  c = await api('GET', `/cases/${c.id}`);
  for (const [field, value] of Object.entries(c.answers)) {
    if (!d.answers[field] && !field.startsWith('skip_')) d.answers[field] = { value, source: 'server' };
  }
  return c;
}

let last: Promise<unknown> = Promise.resolve();
/** One sync at a time, so two taps cannot race each other. */
export function sync(d: Draft, onProgress?: Progress): Promise<CaseFull> {
  const run = last.catch(() => {}).then(() => push(d, onProgress));
  last = run;
  return run;
}

/** Sends the report. If a photo cannot be used, the report still goes and the photo is named in `lost`. */
export async function sendReport(d: Draft, onProgress?: Progress): Promise<{ sent: CaseFull; lost: string[] }> {
  const lost: string[] = [];
  for (;;) {
    try {
      const c = await sync(d, onProgress);
      const sent = c.status === 'draft' ? await api<CaseFull>('POST', `/cases/${c.id}/submit`) : c;
      await clearDraft();
      return { sent, lost };
    } catch (e) {
      const refused = e instanceof ApiError && e.status === 422 && /^(photo|voice)_/.test(e.code);
      // Files go one after another, so the refused one is the first that has not been sent.
      const bad = refused ? (Object.keys(d.shots) as View[]).find((v) => !d.shots[v]!.sent) ?? (d.voice ? 'voice' : undefined) : undefined;
      if (!bad) throw e;
      lost.push(bad);
      if (bad === 'voice') d.voice = undefined;
      else delete d.shots[bad];
    }
  }
}
