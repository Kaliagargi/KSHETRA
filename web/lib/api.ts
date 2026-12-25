import type { components } from "@/lib/api-types";
import type { MessageKey } from "@/lib/messages";

type Schemas = components["schemas"];
export type Me = Schemas["Me"];
export type Field = Schemas["FieldOut"];
export type FieldRow = Schemas["FieldRow"];
export type FieldIn = Schemas["FieldIn"];
export type Irrigation = Schemas["IrrigationOut"];
export type Prediction = Schemas["PredictionOut"];
export type Depth = Schemas["DepthOut"];
export type Job = Schemas["JobOut"];
export type CropMatch = Schemas["CropMatchOut"];
export type CropRow = Schemas["CropRow"];
export type CropDetail = Schemas["CropDetail"];
export type Evaluation = Schemas["EvaluationOut"];
export type UserRow = Schemas["UserOut"];
export type System = Schemas["SystemOut"];
export type NewUser = Schemas["UserIn"];
export type Label = Prediction["label"];
export type Boundary = FieldIn["boundary"];

/** A refused request. `code` is stable; `error.<code>` is its text in both languages. */
export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
    readonly detail: string | null = null,
  ) {
    super(code);
  }
}

let csrf = "";
export function setCsrf(token: string) {
  csrf = token;
}

export async function apiFetch<T>(
  path: string,
  options: { method?: string; body?: unknown; key?: string } = {},
): Promise<T> {
  const headers: Record<string, string> = { "X-CSRF-Token": csrf };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.key) headers["Idempotency-Key"] = options.key;
  let reply: Response;
  try {
    reply = await fetch(`/api/v1${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError("offline", 0);
  }
  const text = await reply.text();
  const isJson = reply.headers.get("content-type")?.includes("json");
  const data = text && isJson ? JSON.parse(text) : null;
  if (!reply.ok) {
    const fallback = reply.status >= 502 ? "starting_up" : "error";
    throw new ApiError(data?.code ?? fallback, reply.status, data?.detail ?? null);
  }
  return data as T;
}

const WAKE_TRIES = 12;

/** The database sleeps when nobody uses it. Waits for it, telling the page while it does. */
export async function withWakeRetry<T>(
  action: () => Promise<T>,
  onWaiting: (waiting: boolean) => void = () => {},
  pauseMs = 3000,
): Promise<T> {
  for (let attempt = 1; ; attempt++) {
    try {
      const result = await action();
      onWaiting(false);
      return result;
    } catch (error) {
      const waking = error instanceof ApiError && error.code === "starting_up";
      if (!waking || attempt === WAKE_TRIES) {
        onWaiting(false);
        throw error;
      }
      onWaiting(true);
      await new Promise((resolve) => setTimeout(resolve, pauseMs));
    }
  }
}

/** Repeating a request with the same key can never save something twice. */
export function newKey(): string {
  return crypto.randomUUID();
}

export function errorKey(error: unknown): MessageKey {
  const code = error instanceof ApiError ? error.code : "error";
  return `error.${code}` as MessageKey;
}
