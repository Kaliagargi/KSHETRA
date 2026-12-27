import { Marker, type GeoJSONSource, type Map } from 'maplibre-gl';
import { useEffect, useRef, useState } from 'react';
import { api, loadConfig, type Plot } from '../api';
import { go } from '../App';
import { Alert, useErrorText, useT } from '../ui';
import { makeMap } from './map';

type Point = [number, number];

export default function FieldMap({ plotId }: { plotId: string }) {
  const t = useT();
  const words = useErrorText();
  const box = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<Map | null>(null);
  const [plot, setPlot] = useState<Plot | null>(null);
  const [points, setPoints] = useState<Point[]>([]);
  const [allowed, setAllowed] = useState(false);
  const [failed, setFailed] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let gone = false;
    const m = makeMap(box.current!, () => setFailed(true));
    m?.on('load', () => {
      m.addSource('field', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
      m.addLayer({ id: 'fill', type: 'fill', source: 'field', paint: { 'fill-color': '#d6402b', 'fill-opacity': 0.25 } });
      m.addLayer({ id: 'line', type: 'line', source: 'field', paint: { 'line-color': '#d6402b', 'line-width': 3 } });
      if (!gone) setMap(m);
    });
    m?.on('click', (e) => setPoints((p) => (p.length < 60 ? [...p, [e.lngLat.lng, e.lngLat.lat]] : p)));
    Promise.all([api<Plot[]>('GET', '/plots'), loadConfig()]).then(([all, config]) => {
      const p = all.find((x) => x.id === plotId);
      if (gone || !p) return;
      setPlot(p);
      if (p.boundary) {
        const ring = p.boundary.coordinates[0].slice(0, -1) as Point[];
        setPoints(ring);
        m?.jumpTo({ center: ring[0], zoom: 16 });
      } else {
        const [lat, lon] = config.districts[p.district];
        m?.jumpTo({ center: [lon, lat], zoom: 10 });
      }
    }).catch((e) => !gone && setError(words(e)));
    return () => { gone = true; m?.remove(); };
  }, [plotId]);

  useEffect(() => {
    if (!map) return;
    const ring = points.length > 2 ? [...points, points[0]] : points;
    (map.getSource('field') as GeoJSONSource).setData({
      type: 'FeatureCollection',
      features: points.length > 1 ? [{ type: 'Feature', properties: {}, geometry: points.length > 2 ? { type: 'Polygon', coordinates: [ring] } : { type: 'LineString', coordinates: ring } }] : [],
    });
    const pins = points.map((p) => new Marker({ color: '#d6402b', scale: 0.6 }).setLngLat(p).addTo(map));
    return () => pins.forEach((p) => p.remove());
  }, [map, points]);

  const save = async () => {
    try {
      await api('PUT', `/plots/${plotId}/boundary`, { points, permission: true });
      go('/');
    } catch (e) { setError(words(e)); }
  };
  const remove = async () => {
    try {
      await api('DELETE', `/plots/${plotId}/boundary`);
      go('/');
    } catch (e) { setError(words(e)); }
  };
  const locate = () => navigator.geolocation?.getCurrentPosition(
    (p) => map?.flyTo({ center: [p.coords.longitude, p.coords.latitude], zoom: 17 }), () => setError(t('e.any')), { enableHighAccuracy: true, timeout: 15000 });

  if (failed) return <p className="pad">{t('mapOff')}</p>;
  return (
    <div className="field-map">
      <h1>{plot?.nickname || t('markField')}</h1>
      <p>{t('mapHow')}</p>
      <div className="map tall" ref={box} />
      <div className="row">
        <button type="button" className="second" onClick={locate}>{t('whereAmI')}</button>
        <button type="button" className="second" disabled={!points.length} onClick={() => setPoints((p) => p.slice(0, -1))}>{t('undo')}</button>
      </div>
      <label className="check"><input type="checkbox" checked={allowed} onChange={(e) => setAllowed(e.target.checked)} /><span>{t('mapPermission')}</span></label>
      {error && <Alert>{error}</Alert>}
      <button type="button" className="main" disabled={points.length < 3 || !allowed} onClick={save}>{t('save')}</button>
      {plot?.boundary && <button type="button" className="text-danger" onClick={remove}>{t('removeField')}</button>}
    </div>
  );
}
