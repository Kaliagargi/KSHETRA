import "@fontsource/mukta/400.css";
import "@fontsource/mukta/600.css";
import "@fontsource/mukta/700.css";
import "./globals.css";
import type { Metadata, Viewport } from "next";
import { cookies, headers } from "next/headers";
import { Providers } from "@/components/providers";
import type { Language } from "@/lib/messages";

export const metadata: Metadata = {
  title: "Kshetra",
  description: "How dry is my field, and when should I irrigate?",
  robots: { index: false },
};
export const viewport: Viewport = { themeColor: "#0d3b4a" };

export default async function Layout({ children }: { children: React.ReactNode }) {
  const chosen = (await cookies()).get("lang")?.value;
  const wanted = chosen ?? (await headers()).get("accept-language") ?? "";
  const language: Language = wanted.startsWith("hi") ? "hi" : "en";
  return (
    <html lang={language}>
      <body>
        <Providers language={language} mapStyle={process.env.MAP_STYLE_URL ?? ""}>
          {children}
        </Providers>
      </body>
    </html>
  );
}
