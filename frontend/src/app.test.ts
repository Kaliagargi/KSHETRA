import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { districtName, S } from './i18n';
import { measure } from './photo';
import { CONSENTS, OPTIONS, SKIP_REASONS } from './vocab';

describe('words', () => {
  it('have all three languages, with the same blanks', () => {
    for (const [key, words] of Object.entries(S)) {
      expect(words, key).toHaveLength(3);
      const blanks = words.map((w) => (w.match(/\{\w+\}/g) ?? []).sort().join());
      expect(new Set(blanks).size, key).toBe(1);
      expect(words.every((w) => w.trim()), key).toBe(true);
    }
  });
  it('name every district the server knows', () => {
    const python = readFileSync('../backend/app/vocab.py', 'utf8');
    const names = [...python.slice(python.indexOf('DISTRICTS')).matchAll(/"([\w -]+)": \(/g)].map((m) => m[1]);
    expect(names).toHaveLength(34);
    for (const n of names) for (const l of ['gu', 'hi'] as const) expect(districtName(l, n)).not.toBe(n);
  });
  it('cover every answer, reason and permission', () => {
    for (const [f, options] of Object.entries(OPTIONS)) {
      expect(S).toHaveProperty([`q.${f}`]);
      for (const o of options) expect(S).toHaveProperty([`v.${o}`]);
    }
    for (const r of SKIP_REASONS) expect(S).toHaveProperty([`k.${r}`]);
    for (const c of CONSENTS) { expect(S).toHaveProperty([`c.${c}`]); expect(S).toHaveProperty([`c.${c}.why`]); }
  });
});

describe('photo check', () => {
  const image = (at: (i: number) => number) => {
    const px = new Uint8ClampedArray(64 * 64 * 4);
    for (let i = 0; i < 64 * 64; i++) px.fill(at(i), i * 4, i * 4 + 3);
    return px;
  };
  it('notices blur and darkness', () => {
    expect(measure(image((i) => 128 + (i % 2 ? 30 : -30)), 64, 64).problems).toEqual([]);
    expect(measure(image(() => 128), 64, 64).problems).toEqual(['blurry']);
    expect(measure(image((i) => (i % 2 ? 30 : 0)), 64, 64).problems).toEqual(['too_dark']);
  });
});
