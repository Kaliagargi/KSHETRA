"use client";

import { createContext, useContext } from "react";
import { LanguageProvider } from "@/lib/i18n";
import type { Language } from "@/lib/messages";

const MapStyle = createContext("");
export const useMapStyle = () => useContext(MapStyle);

export function Providers(props: {
  language: Language;
  mapStyle: string;
  children: React.ReactNode;
}) {
  return (
    <MapStyle.Provider value={props.mapStyle}>
      <LanguageProvider start={props.language}>{props.children}</LanguageProvider>
    </MapStyle.Provider>
  );
}
