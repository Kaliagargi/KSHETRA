import { Map, NavigationControl, setWorkerUrl } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';

setWorkerUrl(workerUrl);
export const GUJARAT: [number, number, number, number] = [68.1, 20.1, 74.5, 24.7];

export function makeMap(box: HTMLElement, onFail: () => void): Map | null {
  try {
    const map = new Map({
      container: box, style: 'https://tiles.openfreemap.org/styles/liberty', bounds: GUJARAT, attributionControl: { compact: true },
      dragRotate: false, pitchWithRotate: false,
    });
    map.touchZoomRotate.disableRotation();
    map.addControl(new NavigationControl({ showCompass: false }));
    let ready = false;
    map.on('style.load', () => { ready = true; });
    map.on('error', () => { if (!ready) onFail(); });
    return map;
  } catch { // no WebGL on this phone
    onFail();
    return null;
  }
}
