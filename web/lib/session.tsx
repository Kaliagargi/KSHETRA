"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ErrorNote, WakingNotice } from "@/components/notices";
import { ApiError, apiFetch, errorKey, type Me, setCsrf, withWakeRetry } from "@/lib/api";
import { useText } from "@/lib/i18n";
import { forgetEverything } from "@/lib/saved";

type Session = { me: Me; setMe: (me: Me) => void; logOut: () => Promise<void> };
const Context = createContext<Session | null>(null);

export function goToLogin() {
  const here = window.location.pathname;
  // A full page load, so nothing of the old session stays in memory.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign(`/login?next=${encodeURIComponent(here)}`);
}

/** Loads who is logged in. The server checks every request again; this only guides the page. */
export function SessionProvider(props: { children: React.ReactNode }) {
  const [me, set] = useState<Me | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [waiting, setWaiting] = useState(false);
  const { setLanguage, t } = useText();

  const setMe = useCallback(
    (next: Me) => {
      setCsrf(next.csrf_token);
      setLanguage(next.language);
      set(next);
    },
    [setLanguage],
  );
  useEffect(() => {
    withWakeRetry(() => apiFetch<Me>("/me"), setWaiting).then(setMe, (problem) => {
      if (problem instanceof ApiError && problem.status === 401) goToLogin();
      else setError(problem);
    });
  }, [setMe]);

  const logOut = useCallback(async () => {
    const { url } = await apiFetch<{ url: string }>("/auth/logout", { method: "POST" });
    forgetEverything();
    window.location.assign(url);
  }, []);

  if (error) return <ErrorNote text={t(errorKey(error))} />;
  if (!me) return waiting ? <WakingNotice /> : <p className="quiet">{t("app.loading")}</p>;
  return <Context.Provider value={{ me, setMe, logOut }}>{props.children}</Context.Provider>;
}

export function useSession(): Session {
  const found = useContext(Context);
  if (!found) throw new Error("SessionProvider is missing");
  return found;
}

/** Sends people away from pages that are not for them. */
export function useRole(...roles: Me["role"][]): boolean {
  const { me } = useSession();
  const router = useRouter();
  const allowed = roles.includes(me.role);
  useEffect(() => {
    if (!allowed) router.replace("/fields");
  }, [allowed, router]);
  return allowed;
}
