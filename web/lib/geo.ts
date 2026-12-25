export type Corner = [longitude: number, latitude: number];

export const MIN_HA = 0.05;
export const MAX_HA = 100;
const EARTH_M = 6_371_008.8;
const radians = (degrees: number) => (degrees * Math.PI) / 180;

/** Area while drawing. The server measures again, more exactly. */
export function areaHectares(corners: Corner[]): number {
  let total = 0;
  corners.forEach(([lon1, lat1], i) => {
    const [lon2, lat2] = corners[(i + 1) % corners.length]!;
    total += radians(lon2 - lon1) * (2 + Math.sin(radians(lat1)) + Math.sin(radians(lat2)));
  });
  return Math.abs((total * EARTH_M * EARTH_M) / 2) / 10_000;
}

export function distanceM([lon1, lat1]: Corner, [lon2, lat2]: Corner): number {
  const x = radians(lon2 - lon1) * Math.cos(radians((lat1 + lat2) / 2));
  return Math.hypot(x, radians(lat2 - lat1)) * EARTH_M;
}

/** Whether two sides cross, which would make the shape impossible. */
export function crossesItself(corners: Corner[]): boolean {
  const n = corners.length;
  const side = (a: Corner, b: Corner, c: Corner) =>
    Math.sign((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
  for (let i = 0; i < n; i++) {
    for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue; // neighbours share a corner
      const [a, b] = [corners[i]!, corners[(i + 1) % n]!];
      const [c, d] = [corners[j]!, corners[(j + 1) % n]!];
      if (side(a, b, c) !== side(a, b, d) && side(c, d, a) !== side(c, d, b)) return true;
    }
  }
  return false;
}

export function toBoundary(corners: Corner[]) {
  const ring = corners.map(([x, y]): Corner => [round(x), round(y)]);
  return { type: "Polygon" as const, coordinates: [[...ring, ring[0]!]] };
}

export function toCorners(boundary: { coordinates?: unknown }): Corner[] {
  const rings = boundary.coordinates as Corner[][] | undefined;
  return (rings?.[0] ?? []).slice(0, -1).map(([x, y]) => [x, y]);
}

const round = (value: number) => Math.round(value * 1e7) / 1e7;
