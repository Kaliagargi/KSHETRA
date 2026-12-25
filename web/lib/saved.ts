import type { Prediction } from "@/lib/api";
import type { Corner } from "@/lib/geo";

/** Kept on this phone only, so a lost connection does not lose work. Cleared at logout. */
const PREFIX = "kshetra:";

function read<T>(name: string): T | null {
  try {
    const text = localStorage.getItem(PREFIX + name);
    return text ? (JSON.parse(text) as T) : null;
  } catch {
    return null;
  }
}

function write(name: string, value: unknown) {
  try {
    localStorage.setItem(PREFIX + name, JSON.stringify(value));
  } catch {
    // Storage is full or switched off. The app still works.
  }
}

export const saveDraftBoundary = (corners: Corner[]) => write("draft", corners);
export const readDraftBoundary = () => read<Corner[]>("draft") ?? [];
export const clearDraftBoundary = () => saveDraftBoundary([]);
export const saveLastResult = (fieldId: string, result: Prediction) =>
  write(`result:${fieldId}`, result);
export const readLastResult = (fieldId: string) => read<Prediction>(`result:${fieldId}`);

export function forgetEverything() {
  try {
    for (const name of Object.keys(localStorage)) {
      if (name.startsWith(PREFIX)) localStorage.removeItem(name);
    }
  } catch {
    // Nothing was stored.
  }
}
