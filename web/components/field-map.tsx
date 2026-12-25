"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { FeatureCollection } from "geojson";
import type { GeoJSONSource, Map as MapLibre, Marker, StyleSpecification } from "maplibre-gl";
import { useEffect, useRef, useState } from "react";
import { useMapStyle } from "@/components/providers";
import type { Prediction } from "@/lib/api";
import type { Corner } from "@/lib/geo";
import { useText } from "@/lib/i18n";

const INDIA: Corner = [79, 22.5];
const BLANK: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "background", type: "background", paint: { "background-color": "#e3e7df" } }],
};
const PATCH_COLOURS = { drier: "#c2571a", similar: "#8b9196", wetter: "#1f6fb2" };

type Props = {
  corners: Corner[];
  patches?: Prediction["patches"];
  /** When given, tapping adds a corner and corners can be dragged. */
  onChange?: (corners: Corner[]) => void;
  /** Move the map here, for example to the phone's position. */
  centre?: Corner | null;
};

export function FieldMap({ corners, patches, onChange, centre }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<MapLibre | null>(null);
  const [plain, setPlain] = useState(false);
  const styleUrl = useMapStyle();
  const { t } = useText();
  const latest = useRef({ corners, onChange });
  useEffect(() => {
    latest.current = { corners, onChange };
  }, [corners, onChange]);

  // Make the map once. Without the background picture, the field itself is still drawn.
  useEffect(() => {
    let made: MapLibre | null = null;
    let left = false;
    (async () => {
      const library = await import("maplibre-gl");
      library.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");
      const style = await loadStyle(styleUrl);
      if (left || !box.current) return;
      setPlain(style === BLANK);
      const start = latest.current.corners;
      made = new library.Map({
        container: box.current,
        style,
        center: start[0] ?? INDIA,
        zoom: start.length ? 16 : 4,
        maxZoom: 20,
        dragRotate: false,
        pitchWithRotate: false,
      });
      made.touchZoomRotate.disableRotation();
      made.addControl(new library.NavigationControl({ showCompass: false }), "top-right");
      if (start.length > 1) made.fitBounds(bounds(start), { padding: 40, animate: false });
      made.on("load", () => made && addLayers(made) && setMap(made));
      made.on("click", (event) => {
        const { corners: old, onChange: change } = latest.current;
        change?.([...old, [event.lngLat.lng, event.lngLat.lat]]);
      });
    })();
    return () => {
      left = true;
      made?.remove();
    };
  }, [styleUrl]);

  useEffect(() => {
    if (!map) return;
    map.getSource<GeoJSONSource>("field")?.setData(shapeOf(corners));
    map.getSource<GeoJSONSource>("patches")?.setData(patchShapes(patches ?? []));
  }, [map, corners, patches]);

  useEffect(() => {
    if (map && centre) map.jumpTo({ center: centre, zoom: 17 });
  }, [map, centre]);

  // One handle per corner while editing.
  useEffect(() => {
    if (!map || !onChange) return;
    let markers: Marker[] = [];
    let left = false;
    void import("maplibre-gl").then((library) => {
      if (left) return;
      markers = corners.map((corner, i) => {
        const element = document.createElement("div");
        element.className = "corner";
        const marker = new library.Marker({ element, draggable: true });
        marker.on("dragend", () => {
          const { lng, lat } = marker.getLngLat();
          onChange(corners.map((old, j): Corner => (j === i ? [lng, lat] : old)));
        });
        return marker.setLngLat(corner).addTo(map);
      });
    });
    return () => {
      left = true;
      for (const marker of markers) marker.remove();
    };
  }, [map, corners, onChange]);

  return (
    <div className="map-box">
      <div ref={box} className="map" role="application" aria-label={t("map.title")} />
      {plain && <p className="hint">{t("map.plain")}</p>}
    </div>
  );
}

async function loadStyle(url: string): Promise<StyleSpecification> {
  if (!url) return BLANK;
  try {
    const reply = await fetch(url, { signal: AbortSignal.timeout(8000) });
    return reply.ok ? ((await reply.json()) as StyleSpecification) : BLANK;
  } catch {
    return BLANK;
  }
}

function addLayers(map: MapLibre): true {
  const empty: FeatureCollection = { type: "FeatureCollection", features: [] };
  map.addSource("patches", { type: "geojson", data: empty });
  map.addSource("field", { type: "geojson", data: empty });
  map.addLayer({
    id: "patches",
    type: "fill",
    source: "patches",
    paint: { "fill-color": ["get", "colour"], "fill-opacity": 0.6 },
  });
  map.addLayer({
    id: "field-inside",
    type: "fill",
    source: "field",
    paint: { "fill-color": "#ffffff", "fill-opacity": 0.12 },
  });
  map.addLayer({
    id: "field-halo",
    type: "line",
    source: "field",
    paint: { "line-color": "#ffffff", "line-width": 6 },
  });
  map.addLayer({
    id: "field-edge",
    type: "line",
    source: "field",
    paint: { "line-color": "#10262f", "line-width": 3 },
  });
  return true;
}

function shapeOf(corners: Corner[]): FeatureCollection {
  if (corners.length < 2) return { type: "FeatureCollection", features: [] };
  const geometry =
    corners.length === 2
      ? { type: "LineString" as const, coordinates: corners }
      : { type: "Polygon" as const, coordinates: [[...corners, corners[0]!]] };
  return { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry }] };
}

function patchShapes(patches: Prediction["patches"]): FeatureCollection {
  return {
    type: "FeatureCollection",
    features: patches.map((patch) => ({
      type: "Feature",
      properties: { colour: PATCH_COLOURS[patch.label] },
      geometry: patch.shape as unknown as GeoJSON.Polygon,
    })),
  };
}

function bounds(corners: Corner[]): [Corner, Corner] {
  const lons = corners.map((c) => c[0]);
  const lats = corners.map((c) => c[1]);
  return [
    [Math.min(...lons), Math.min(...lats)],
    [Math.max(...lons), Math.max(...lats)],
  ];
}
