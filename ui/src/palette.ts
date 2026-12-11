// Порт api_gateway/static/js/palette.js (chat-app): из одного акцента строим
// --accent/-hover/-muted, --text-on-accent и тонированные нейтрали.
// Пользовательский акцент Павла: #90CAD0 (как palette-hex в профиле).
export const USER_ACCENT = '#90CAD0';
export type Theme = 'light' | 'dark';

const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));

function hexToRgb(hex: string) {
  let h = String(hex || '').trim().replace('#', '');
  if (h.length === 3) h = h.split('').map((c) => c + c).join('');
  const n = parseInt(h, 16);
  if (isNaN(n) || h.length !== 6) return null;
  return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
}
function rgbToHex(r: number, g: number, b: number) {
  const to = (x: number) => clamp(Math.round(x), 0, 255).toString(16).padStart(2, '0');
  return '#' + to(r) + to(g) + to(b);
}
function rgbToHsl(r: number, g: number, b: number) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  let h = 0, s = 0;
  const l = (max + min) / 2;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    if (max === r) h = (g - b) / d + (g < b ? 6 : 0);
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h /= 6;
  }
  return { h: h * 360, s: s * 100, l: l * 100 };
}
function hslToHex(h: number, s: number, l: number) {
  h /= 360; s /= 100; l /= 100;
  let r: number, g: number, b: number;
  if (s === 0) { r = g = b = l; } else {
    const f = (p: number, q: number, t: number) => {
      if (t < 0) t += 1; if (t > 1) t -= 1;
      if (t < 1 / 6) return p + (q - p) * 6 * t;
      if (t < 1 / 2) return q;
      if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
      return p;
    };
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
    r = f(p, q, h + 1 / 3); g = f(p, q, h); b = f(p, q, h - 1 / 3);
  }
  return rgbToHex(r * 255, g * 255, b * 255);
}
function textOn(hex: string) {
  const c = hexToRgb(hex);
  if (!c) return '#ffffff';
  return (0.299 * c.r + 0.587 * c.g + 0.114 * c.b) / 255 > 0.6 ? '#0d0d0d' : '#ffffff';
}

// key, dH, s, lL, lD — те же числа, что в palette.js
const NEUTRALS: [string, number, number, number, number][] = [
  ['--bg', 15.0, 23.1, 97.5, 5.1],
  ['--surface2', 11.0, 17.2, 94.3, 10.2],
  ['--sidebar-bg', 11.0, 17.2, 94.3, 6.7],
  ['--sidebar-hover', 10.0, 20.7, 88.6, 11.8],
  ['--sidebar-active', 13.6, 17.1, 83.9, 14.5],
  ['--input-border', 11.9, 14.3, 82.2, 18.0],
  ['--surface', 11.0, 12.0, 99.0, 7.8],
];

// literal=true: акцент берётся как есть (#90CAD0 и в тёмной теме), без
// инверсии светлоты из palette.js. Нейтрали всё равно тонируются по тону.
export function buildTokens(accentHex: string, theme: Theme, literal = false): Record<string, string> {
  const c = hexToRgb(accentHex) || { r: 139, g: 69, b: 19 };
  let { h, s, l } = rgbToHsl(c.r, c.g, c.b);
  const hue = h;
  if (literal) { /* как есть */ }
  else if (theme === 'dark') { l = clamp(100 - l, 45, 78); s = clamp(s, 25, 90); }
  else l = clamp(l, 22, 55);
  const base = literal ? '#' + String(accentHex).replace('#', '').toLowerCase() : hslToHex(h, s, l);
  const out: Record<string, string> = {
    '--accent': base,
    '--accent-hover': hslToHex(h, s, clamp(theme === 'dark' ? l - 8 : l - 6, 5, 92)),
    '--accent-muted': hslToHex(h, clamp(s - 12, 0, 100), clamp(theme === 'dark' ? l - 4 : l + 18, 5, 92)),
    '--text-on-accent': textOn(base),
    '--input-focus': base,
  };
  const dark = theme === 'dark';
  for (const [key, dH, sN, lL, lD] of NEUTRALS) {
    out[key] = hslToHex(((hue + dH) % 360 + 360) % 360, dark ? clamp(sN * 0.5, 0, 100) : sN, dark ? lD : lL);
  }
  return out;
}

export function applyPalette(accent = USER_ACCENT, theme: Theme = 'dark', literal = true) {
  const root = document.documentElement;
  root.setAttribute('data-theme', theme);
  const t = buildTokens(accent, theme, literal);
  for (const k in t) root.style.setProperty(k, t[k]);
}
