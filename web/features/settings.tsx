"use client";

import { useState } from "react";
import { LanguageSwitch } from "@/components/language-switch";
import { ErrorNote } from "@/components/notices";
import { apiFetch, errorKey, type Me } from "@/lib/api";
import { useText } from "@/lib/i18n";
import { forgetEverything } from "@/lib/saved";
import { useSession } from "@/lib/session";
import { useAction } from "@/lib/use-api";

export function Settings() {
  const { t } = useText();
  const { me, setMe, logOut } = useSession();
  const { busy, error, run } = useAction();
  const save = (change: { language?: Me["language"]; confirm_estimates?: boolean }) =>
    run(async () => {
      setMe(await apiFetch<Me>("/me/settings", { method: "PATCH", body: change }));
    });
  return (
    <div className="stack">
      <h1>{t("nav.settings")}</h1>
      <p className="quiet">{t("settings.who", { name: me.display_name, username: me.username })}</p>
      <section>
        <h2>{t("settings.language")}</h2>
        <LanguageSwitch onChange={(language) => void save({ language })} />
      </section>
      <section>
        <label className="toggle">
          <input
            type="checkbox"
            role="switch"
            checked={me.confirm_estimates}
            disabled={busy}
            onChange={(event) => void save({ confirm_estimates: event.target.checked })}
          />
          <span>
            <strong>{t("settings.confirm")}</strong>
            <span className="hint">{t("settings.confirm_hint")}</span>
          </span>
        </label>
      </section>
      {error !== null && <ErrorNote text={t(errorKey(error))} />}
      <section>
        <h2>{t("settings.data")}</h2>
        <p>
          <a className="button" href="/api/v1/me/export" download>
            {t("settings.export")}
          </a>
        </p>
        <DeleteAccount />
      </section>
      <button onClick={() => void logOut()}>{t("settings.logout")}</button>
    </div>
  );
}

function DeleteAccount() {
  const { t } = useText();
  const { me } = useSession();
  const { busy, error, run } = useAction();
  const [typed, setTyped] = useState("");
  const remove = async () => {
    const options = { method: "DELETE", body: { username: typed } };
    if (await run(() => apiFetch("/me", options))) {
      forgetEverything();
      // A full page load, so nothing of the old account stays in memory.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign("/");
    }
  };
  return (
    <details>
      <summary>{t("settings.delete")}</summary>
      <p>{t("settings.delete_text")}</p>
      <label>
        {t("settings.delete_type", { username: me.username })}
        <input
          value={typed}
          autoCapitalize="none"
          onChange={(event) => setTyped(event.target.value)}
        />
      </label>
      <button className="danger" disabled={busy || typed !== me.username} onClick={remove}>
        {t("settings.delete_yes")}
      </button>
      {error !== null && <ErrorNote text={t(errorKey(error))} />}
    </details>
  );
}
