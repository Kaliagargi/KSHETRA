import type { GeoJSONSource, Map } from 'maplibre-gl';
import { useEffect, useRef, useState } from 'react';
import type { Plot } from '../api';
import { useT } from '../ui';
import { makeMap } from './map';

/** Shows only fields the grower has marked. Nothing is guessed from the district. */
export default function PlotsMap({ plots }: { plots: Plot[] }) {
  const t = useT();
  const box = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<Map | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const m = makeMap(box.current!, () => setFailed(true));
    m?.on('load', () => {
      m.addSource('plots', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
      m.addLayer({ id: 'fill', type: 'fill', source: 'plots', paint: { 'fill-color': '#d6402b', 'fill-opacity': 0.3 } });
      m.addLayer({ id: 'line', type: 'line', source: 'plots', paint: { 'line-color': '#d6402b', 'line-width': 3 } });
      setMap(m);
    });
    return () => m?.remove();
  }, []);

  useEffect(() => {
    const marked = plots.filter((p) => p.boundary);
    if (!map || !marked.length) return;
    (map.getSource('plots') as GeoJSONSource).setData({
      type: 'FeatureCollection', features: marked.map((p) => ({ type: 'Feature', properties: {}, geometry: p.boundary! })),
    });
    const all = marked.flatMap((p) => p.boundary!.coordinates[0]);
    const xs = all.map((c) => c[0]), ys = all.map((c) => c[1]);
    map.fitBounds([Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], { padding: 40, maxZoom: 16, animate: false });
  }, [map, plots]);

  if (failed) return <p className="muted">{t('mapOff')}</p>;
  return <div className="map" ref={box} />;
}
