"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useText } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages";
import { SessionProvider, useSession } from "@/lib/session";

/** The frame around every page that needs a login. */
export function Shell({ children }: { children: React.ReactNode }) {
  return (
    <SessionProvider>
      <Navigation />
      <main>{children}</main>
    </SessionProvider>
  );
}

function Navigation() {
  const { me } = useSession();
  const { t } = useText();
  const path = usePathname();
  const links: [string, MessageKey][] = [["/fields", "nav.fields"]];
  links.push(["/chilli", "nav.chilli"]);
  if (me.role !== "farmer") links.push(["/centre", "nav.centre"]);
  if (me.role === "admin") links.push(["/admin", "nav.admin"]);
  links.push(["/settings", "nav.settings"]);
  return (
    <header className="top">
      <Link href="/fields" className="brand">
        {t("app.name")}
      </Link>
      <nav aria-label={t("nav.label")}>
        {links.map(([href, key]) => (
          <Link key={href} href={href} aria-current={path.startsWith(href) ? "page" : undefined}>
            {t(key)}
          </Link>
        ))}
      </nav>
    </header>
  );
}
