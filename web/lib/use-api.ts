"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, apiFetch, type Job, withWakeRetry } from "@/lib/api";
import { goToLogin } from "@/lib/session";

/** Loads one address and gives data, error and a way to load again. */
export function useApi<T>(path: string) {
  const [state, setState] = useState<{ data?: T; error?: unknown }>({});
  const newest = useRef(0);
  const reload = useCallback(async () => {
    const mine = ++newest.current;
    try {
      const data = await withWakeRetry(() => apiFetch<T>(path));
      if (mine === newest.current) setState({ data });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) goToLogin();
      else if (mine === newest.current) setState((old) => ({ ...old, error }));
    }
  }, [path]);
  useEffect(() => {
    // The state changes only after the answer arrives.
    void reload();
  }, [reload]);
  return { ...state, reload };
}

/** Runs a change once at a time and keeps its error for the form. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = useCallback(async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await withWakeRetry(action);
      return true;
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 401) goToLogin();
      setError(problem);
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run };
}

const FIRST_WAIT_MS = 3000;
const LONGEST_WAIT_MS = 10_000;

/** Follows a job until it ends. Asks less and less often, and not while the page is hidden. */
export function useJob(jobId: string | null, onEnd: (job: Job) => void) {
  const [job, setJob] = useState<Job | null>(null);
  const ended = useRef(onEnd);
  useEffect(() => {
    ended.current = onEnd;
  }, [onEnd]);
  useEffect(() => {
    if (!jobId) return;
    let wait = FIRST_WAIT_MS;
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    const ask = async () => {
      if (!document.hidden) {
        try {
          const found = await apiFetch<Job>(`/jobs/${jobId}`);
          if (stopped) return;
          setJob(found);
          if (found.status === "done" || found.status === "failed") {
            ended.current(found);
            return;
          }
        } catch {
          // A lost connection: keep asking.
        }
        wait = Math.min(wait * 1.3, LONGEST_WAIT_MS);
      }
      if (!stopped) timer = setTimeout(ask, wait);
    };
    timer = setTimeout(ask, 1000);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [jobId]);
  return job?.id === jobId ? job : null;
}
