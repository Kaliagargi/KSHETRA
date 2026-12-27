export interface Quality { problems: ('blurry' | 'too_dark' | 'too_bright')[]; sharpness: number; brightness: number }

/** Same measurements and cut-offs as backend/app/providers/imagecheck.py. */
export function measure(rgba: Uint8ClampedArray, w: number, h: number): Quality {
  const grey = new Float32Array(w * h);
  let sum = 0;
  for (let i = 0; i < grey.length; i++) {
    grey[i] = 0.299 * rgba[i * 4] + 0.587 * rgba[i * 4 + 1] + 0.114 * rgba[i * 4 + 2];
    sum += grey[i];
  }
  let s = 0, s2 = 0, n = 0;
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const i = y * w + x;
      const v = grey[i - 1] + grey[i + 1] + grey[i - w] + grey[i + w] - 4 * grey[i];
      s += v; s2 += v * v; n++;
    }
  }
  const brightness = sum / grey.length;
  const sharpness = s2 / n - (s / n) ** 2;
  const problems: Quality['problems'] = [];
  if (brightness < 45) problems.push('too_dark');
  else if (brightness > 225) problems.push('too_bright');
  if (sharpness < 40) problems.push('blurry');
  return { problems, sharpness, brightness };
}

function draw(img: ImageBitmap, longest: number) {
  const k = Math.min(1, longest / Math.max(img.width, img.height));
  const c = document.createElement('canvas');
  c.width = Math.round(img.width * k);
  c.height = Math.round(img.height * k);
  const g = c.getContext('2d', { willReadFrequently: longest <= 800 })!;
  g.imageSmoothingQuality = 'high';
  g.drawImage(img, 0, 0, c.width, c.height);
  return { c, g };
}

/** Makes the photo small enough for a slow connection. Redrawing it also drops the GPS position. */
export async function preparePhoto(file: File): Promise<{ blob: Blob; quality: Quality; takenAt: string }> {
  const img = await createImageBitmap(file, { imageOrientation: 'from-image' });
  const small = draw(img, 800);
  const quality = measure(small.g.getImageData(0, 0, small.c.width, small.c.height).data, small.c.width, small.c.height);
  const { c } = draw(img, 2400);
  img.close();
  const blob = await new Promise<Blob>((ok, no) => c.toBlob((b) => (b ? ok(b) : no(new Error('photo'))), 'image/jpeg', 0.9));
  return { blob, quality, takenAt: new Date(Math.min(file.lastModified || Date.now(), Date.now())).toISOString() };
}
