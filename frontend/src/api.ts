export class ApiError extends Error {
  constructor(public status: number, public code: string, public detail: Record<string, unknown> = {}) {
    super(code);
  }
}
/** True when trying again later could help: no signal, or the server is briefly unavailable. */
export const isOffline = (e: unknown) => e instanceof ApiError && (e.status === 0 || e.status >= 502);

export interface Me { role: 'grower' | 'reviewer' | 'curator'; code: string; language: string; speciality: string | null; is_practice: boolean }
export interface Session { token: string; user: Me; recovery_code?: string }

const KEY = 'kshetra.session';
let session: Session | null = JSON.parse(localStorage.getItem(KEY) ?? 'null');
export const getSession = () => session;
export function setSession(s: Session | null) {
  session = s;
  if (s) localStorage.setItem(KEY, JSON.stringify(s));
  else localStorage.removeItem(KEY);
  window.dispatchEvent(new Event('session'));
}

async function send(method: string, path: string, body?: unknown, raw?: Blob): Promise<Response> {
  const used = session?.token;
  const headers: Record<string, string> = {};
  if (used) headers.Authorization = `Bearer ${used}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let r: Response;
  try {
    r = await fetch('/api' + path, {
      method, headers, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
      signal: AbortSignal.timeout(45_000),
    });
  } catch {
    throw new ApiError(0, 'offline');
  }
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail;
    if (r.status === 401 && used && session?.token === used) {
      if (session.user.role !== 'grower') setSession(null); // staff sign in again
      else if (await renew(session)) return send(method, path, body, raw);
    }
    throw new ApiError(r.status, detail?.code ?? 'any', detail && !Array.isArray(detail) ? detail : {});
  }
  return r;
}

/** A grower's session lasts 90 days. The recovery code kept on this phone starts a new one. */
async function renew(old: Session): Promise<boolean> {
  if (!old.recovery_code) return false;
  const r = await fetch('/api/recover', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code: old.recovery_code }),
  }).catch(() => null);
  if (!r?.ok) return false;
  setSession({ ...(await r.json()), recovery_code: old.recovery_code });
  return true;
}

export async function api<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await send(method, path, body);
  return r.status === 204 ? (undefined as T) : r.json();
}
export const getFile = async (path: string) => (await send('GET', path)).blob();

export async function sha256(blob: Blob): Promise<string> {
  const d = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer());
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

export interface Upload { clientId: string; view: string; blob: Blob; takenAt?: string; followUpId?: string }
export interface MediaRow {
  id: string; client_id: string; view: string; status: string; sharing: string; follow_up_id: string | null;
  captured_at: string | null; mime: string | null;
  quality: { problems: string[]; concerns: string[] } | null;
}

/** Sends a file in pieces. Calling it again after a dropped connection carries on where it stopped. */
export async function uploadFile(caseId: string, u: Upload, onProgress?: (share: number) => void): Promise<MediaRow> {
  let m = await api('POST', `/cases/${caseId}/media`, {
    client_id: u.clientId, view: u.view, size: u.blob.size, sha256: await sha256(u.blob),
    captured_at: u.takenAt, follow_up_id: u.followUpId,
  });
  while (m.status === 'uploading') {
    // Pieces are sent in order, so what has arrived is always one unbroken run from the start.
    const at = m.received;
    const r = await send('PUT', `/media/${m.id}/chunks/${at}`, undefined, u.blob.slice(at, at + m.chunk_size));
    m = await r.json();
    onProgress?.(m.received / m.size);
  }
  return m;
}

export interface Plot {
  id: string; client_id: string; code: string; nickname: string | null; district: string; planted_on: string | null;
  boundary: { type: 'Polygon'; coordinates: number[][][] } | null;
}
export interface Review {
  at: string; round: number; findings: string[]; causes: string[]; basis: string; certainty: string;
  inspection_needed: boolean; referral_reason: string; next_step: string; provisional: boolean; is_practice: boolean;
  reviewer?: string; speciality?: string; notes?: string; saw_suggestions_before?: boolean;
}
export interface FollowUp { id: string; due_from: string; due_to: string; status: string; answers: Record<string, any> | null; done_at: string }
export interface CaseRow {
  id: string; client_id: string; code: string; kind: string; status: string; round: number; visit_date: string;
  created_at: string; submitted_at: string | null; withdrawn_at: string | null; district: string; language: string;
  entered_by: string; plot_id: string; plot_code: string; reviews: any; reviews_differ: boolean; follow_up_from?: string | null;
  my_review_saved?: boolean; assigned?: any; photos_held?: number;
}
export interface CaseFull extends Omit<CaseRow, 'reviews'> {
  answers: Record<string, any>; media: MediaRow[]; missing: { item: string; reason: string }[];
  context: Record<string, { status: string; reason?: string; result?: any }>;
  transitions: { event: string; from: string | null; to: string; at: string; reason: string }[];
  follow_ups: FollowUp[]; permissions?: Record<string, boolean>; reviews: Review[];
  plot: { code: string; nickname?: string | null; planted_on: string | null; variety: string | null; irrigation: string | null; crop_age_days: number | null };
  suggestions?: { kind: string; version: string; output: any; at: string }[] | null;
  suggestions_hidden?: boolean; photos_waiting?: number;
  history?: { field: string; value: any; source: string; at: string }[];
  curation?: { checks: Record<string, boolean>; eligible: boolean; notes: string } | null;
}
export interface Summary {
  referral: string; reasons: string[]; next_step: string; missing: { item: string; reason: string }[]; photos: Record<string, string>;
}
export interface Config { districts: Record<string, [number, number]>; gemini: boolean; weather: boolean; satellite: boolean }

export async function loadConfig(): Promise<Config> {
  try {
    const c = await api<Config>('GET', '/config');
    localStorage.setItem('kshetra.config', JSON.stringify(c));
    return c;
  } catch (e) {
    const old = localStorage.getItem('kshetra.config');
    if (old) return JSON.parse(old);
    throw e;
  }
}
