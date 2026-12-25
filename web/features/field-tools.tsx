"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { ErrorNote } from "@/components/notices";
import { BoundaryEditor, isReady } from "@/features/boundary-editor";
import { CropQuestion } from "@/features/crop-question";
import { apiFetch, errorKey, type Field } from "@/lib/api";
import { type Corner, toBoundary, toCorners } from "@/lib/geo";
import { useText } from "@/lib/i18n";
import { useAction } from "@/lib/use-api";

type Props = { field: Field; onChanged: () => void };
const SHARE_WORDING = "share-v1"; // change this number whenever the text of share.* changes

export function FieldTools(props: Props) {
  const { t } = useText();
  return (
    <section>
      <h2>{t("tools.title")}</h2>
      <Sharing {...props} />
      <Editing {...props} key={props.field.version} />
      <Deleting field={props.field} />
    </section>
  );
}

function Sharing({ field, onChanged }: Props) {
  const { t, language } = useText();
  const { busy, error, run } = useAction();
  const change = async () => {
    const path = `/fields/${field.id}/share`;
    const wording = `${SHARE_WORDING}-${language}`;
    const done = await run(() =>
      field.shared
        ? apiFetch(path, { method: "DELETE" })
        : apiFetch(path, { method: "PUT", body: { wording } }),
    );
    if (done) onChanged();
  };
  return (
    <details>
      <summary>{t(field.shared ? "share.on" : "share.off")}</summary>
      <p>{t("share.text")}</p>
      <button disabled={busy} onClick={change}>
        {t(field.shared ? "share.stop" : "share.start")}
      </button>
      {error !== null && <ErrorNote text={t(errorKey(error))} />}
    </details>
  );
}

function Editing({ field, onChanged }: Props) {
  const { t } = useText();
  const { busy, error, run } = useAction();
  const old = toCorners(field.boundary);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(field.name);
  const [crop, setCrop] = useState(field.season?.crop_name ?? "");
  const [corners, setCorners] = useState<Corner[]>(old);
  const moved = JSON.stringify(corners) !== JSON.stringify(old);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    const body = {
      version: field.version,
      name,
      boundary: moved ? toBoundary(corners) : null,
      crop: crop.trim() === field.season?.crop_name ? null : crop,
    };
    if (await run(() => apiFetch(`/fields/${field.id}`, { method: "PATCH", body }))) onChanged();
  };
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>{t("edit.title")}</summary>
      {open && (
        <form className="stack" onSubmit={save}>
          <div className="question">
            <label htmlFor="edit-name">{t("field.name")}</label>
            <input
              id="edit-name"
              value={name}
              required
              maxLength={80}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
          <CropQuestion value={crop} onChange={setCrop} />
          <p className="hint">{t("edit.crop_hint")}</p>
          <BoundaryEditor corners={corners} onChange={setCorners} />
          <button disabled={busy || !isReady(corners)}>{t("app.save")}</button>
          {error !== null && <ErrorNote text={t(errorKey(error))} />}
        </form>
      )}
    </details>
  );
}

function Deleting({ field }: { field: Field }) {
  const { t } = useText();
  const router = useRouter();
  const { busy, error, run } = useAction();
  const remove = async () => {
    if (await run(() => apiFetch(`/fields/${field.id}`, { method: "DELETE" }))) {
      router.push("/fields");
    }
  };
  return (
    <details>
      <summary>{t("delete.title")}</summary>
      <p>{t("delete.text")}</p>
      <button className="danger" disabled={busy} onClick={remove}>
        {t("delete.yes")}
      </button>
      {error !== null && <ErrorNote text={t(errorKey(error))} />}
    </details>
  );
}
