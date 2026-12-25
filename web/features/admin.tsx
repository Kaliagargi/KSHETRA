"use client";

import { useState } from "react";
import { ErrorNote } from "@/components/notices";
import { apiFetch, errorKey, type NewUser, type System, type UserRow } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import { useText } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";
import { useAction, useApi } from "@/lib/use-api";

const START: NewUser = {
  username: "",
  display_name: "",
  role: "farmer",
  language: "hi",
  phone: null,
};

export function Users() {
  const { t } = useText();
  const { data, error, reload } = useApi<UserRow[]>("/admin/users");
  const action = useAction();
  const [sure, setSure] = useState<string | null>(null);
  const [form, setForm] = useState<NewUser>(START);
  const [password, setPassword] = useState<{ username: string; text: string } | null>(null);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    const saved = await action.run(async () => {
      const body = { ...form, phone: form.phone || null };
      const options = { method: "POST", body };
      const made = await apiFetch<{ first_password: string }>("/admin/users", options);
      setPassword({ username: form.username, text: made.first_password });
    });
    if (saved) {
      setForm(START);
      void reload();
    }
  };
  const reset = (user: UserRow) =>
    action.run(async () => {
      const path = `/admin/users/${user.id}/reset`;
      const made = await apiFetch<{ first_password: string }>(path, { method: "POST" });
      setPassword({ username: user.username, text: made.first_password });
    });
  const disable = async (user: UserRow) => {
    const path = `/admin/users/${user.id}/disable`;
    if (await action.run(() => apiFetch(path, { method: "POST" }))) void reload();
  };
  return (
    <section>
      <h2>{t("users.title")}</h2>
      {password && (
        <div className="notice" role="status">
          <p>{t("users.password", { username: password.username })}</p>
          <p>
            <code>{password.text}</code>
          </p>
          <button onClick={() => setPassword(null)}>{t("users.password_done")}</button>
        </div>
      )}
      {(error ?? action.error) ? (
        <ErrorNote text={t(errorKey(error ?? action.error))} />
      ) : null}
      <ul className="list">
        {data?.map((user) => (
          <li key={user.id}>
            <span>
              <strong>{user.display_name}</strong> {user.username} ·{" "}
              {t(`role.${user.role}` as MessageKey)}
            </span>
            {user.disabled ? (
              <span>{t("users.disabled")}</span>
            ) : (
              <span className="row">
                <button disabled={action.busy} onClick={() => reset(user)}>
                  {t("users.reset")}
                </button>
                <button
                  className="danger"
                  disabled={action.busy}
                  onClick={() => (sure === user.id ? disable(user) : setSure(user.id))}
                >
                  {t(sure === user.id ? "users.disable_sure" : "users.disable")}
                </button>
              </span>
            )}
          </li>
        ))}
      </ul>
      <form className="stack panel" onSubmit={create}>
        <h3>{t("users.new")}</h3>
        <label>
          {t("users.username")}
          <input
            required
            pattern="[a-z][a-z0-9_]{2,30}"
            title={t("users.username_hint")}
            autoCapitalize="none"
            value={form.username}
            onChange={(event) => setForm({ ...form, username: event.target.value })}
          />
        </label>
        <label>
          {t("users.name")}
          <input
            required
            maxLength={80}
            value={form.display_name}
            onChange={(event) => setForm({ ...form, display_name: event.target.value })}
          />
        </label>
        <label>
          {t("users.phone")}
          <input
            type="tel"
            pattern="\+?[0-9]{10,13}"
            value={form.phone ?? ""}
            onChange={(event) => setForm({ ...form, phone: event.target.value })}
          />
        </label>
        <div className="row">
          <label>
            {t("users.role")}
            <select
              value={form.role}
              onChange={(event) =>
                setForm({ ...form, role: event.target.value as NewUser["role"] })
              }
            >
              {(["farmer", "centre", "admin"] as const).map((role) => (
                <option key={role} value={role}>
                  {t(`role.${role}`)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("settings.language")}
            <select
              value={form.language}
              onChange={(event) =>
                setForm({ ...form, language: event.target.value as NewUser["language"] })
              }
            >
              <option value="hi">हिन्दी</option>
              <option value="en">English</option>
            </select>
          </label>
        </div>
        <button className="main" disabled={action.busy}>
          {t("users.create")}
        </button>
      </form>
    </section>
  );
}

export function SystemStatus() {
  const { t, language } = useText();
  const { data } = useApi<System>("/admin/system");
  if (!data) return null;
  const count = (status: string) => data.jobs.filter((job) => job.status === status).length;
  return (
    <section>
      <h2>{t("system.title")}</h2>
      <p>{t("system.jobs", { done: count("done"), failed: count("failed") })}</p>
      <ul className="list">
        {data.sources.map((source) => (
          <li key={source.name}>
            <strong>{source.name}</strong>
            <span>
              {source.last_success_at
                ? t("system.last", { time: formatMoment(source.last_success_at, language) })
                : t("system.never")}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
