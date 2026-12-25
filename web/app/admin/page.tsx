"use client";

import { SystemStatus, Users } from "@/features/admin";
import { useText } from "@/lib/i18n";
import { useRole } from "@/lib/session";

export default function Page() {
  const { t } = useText();
  if (!useRole("admin")) return null;
  return (
    <div className="stack">
      <h1>{t("nav.admin")}</h1>
      <Users />
      <SystemStatus />
    </div>
  );
}
