/* Filament Lab: рисунок катушки в SVG, без зависимостей, без картинок и без текста.

   drawSpool(opts)                 → строка <svg> с катушкой
   updateSpoolFill(svg, fill)      → плавно меняет остаток у уже вставленного рисунка
   lookFromName(name, material)    → {surface, sheen, material} по названию пластика
   surfaceFromName(name, material) → только поверхность: 'matte', 'glossy', …
   bobbinForMaker(maker)           → 'cardboard' | 'black' | 'clear'
   SPOOL_CSS                       → правила наведения и анимации, вставить один раз

   Три стиля, мягкие и плоские, чтобы сидеть в интерфейсе Orca:
   A — вид спереди: щёчка, кольцо намотки, втулка концентрическими кругами;
   B — мягкий вид в три четверти с объёмом «как из глины»;
   C — минимальный бублик: само кольцо нити показывает остаток.

   Файл — обычный скрипт без модулей ES: в панели его текст встраивается в <script>
   (build.py подставляет его по метке), на странице-образце подключается через
   <script src>, в Node доступен через require для проверок.

   Анимируются только transform и opacity. Остаток в A и B — масштаб намотки к оси,
   в C и в кольце остатка — поворот двух половинок кольца. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) {
    root.FilamentSpool = api;
    root.drawSpool = api.drawSpool;
    root.surfaceFromName = api.surfaceFromName;
  }
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  const SURFACES = ['matte', 'semigloss', 'glossy', 'silk', 'glitter', 'marble', 'wood',
    'carbon', 'transparent', 'translucent', 'dual', 'tri', 'rainbow'];
  const SHEENS = ['matte', 'semigloss', 'glossy', 'silk'];
  const BOBBINS = ['cardboard', 'black', 'clear'];
  const STYLES = ['A', 'B', 'C'];
  const RAINBOW = ['#e53935', '#fb8c00', '#fdd835', '#43a047', '#1e88e5', '#8e24aa'];
  const MAKER_BOBBIN = { elegoo: 'cardboard', creality: 'cardboard', esun: 'cardboard' };
  const SIZES = { large: 160, small: 32 };
  const ACC = 'var(--acc,#009688)';
  const TRACK = 'var(--fl-track,rgba(128,128,136,.22))';
  const EASE = 'cubic-bezier(.22,1,.36,1)';
  const DURATION = 600;
  // Радиусы намотки: втулка и полная катушка, у A и C свои, у B свои.
  const WIND = { A: [16.5, 37], B: [16.5, 35] };

  // Бобина — только мягкий нейтральный оттенок щёчек и втулки, без фактуры.
  const BOBBIN = {
    cardboard: { a: '#ecdcbf', b: '#d2b994', hub: '#c6aa80', hubB: '#ab8f66', bore: '#7d6647', alpha: 1, track: '#d8c3a0' },
    black: { a: '#5f5f68', b: '#3d3d44', hub: '#4c4c54', hubB: '#323238', bore: '#1c1c20', alpha: 1, track: '#5a5a63' },
    clear: { a: '#f6f9fc', b: '#bfccd8', hub: '#e2e9ef', hubB: '#b2c0ce', bore: '#7f8e9b', alpha: 0.5, track: '#c4d0da' },
  };

  let counter = 0;

  /* ---------- числа, цвета, случайность ---------- */

  const f = (n) => Math.round(n * 100) / 100;
  const f4 = (n) => Math.round(n * 10000) / 10000;
  const clamp01 = (v) => Math.min(1, Math.max(0, Number.isFinite(+v) ? +v : 1));
  const rad = (d) => d * Math.PI / 180;

  function rand(seed) {
    let a = seed >>> 0;
    return function () {
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function hash(s) {
    let h = 2166136261;
    for (const ch of String(s)) { h ^= ch.codePointAt(0); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }

  function rgb(c) {
    const s = String(c || '').trim();
    let m = /^#?([0-9a-f])([0-9a-f])([0-9a-f])$/i.exec(s);
    if (m) return [m[1], m[2], m[3]].map((h) => parseInt(h + h, 16));
    m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})(?:[0-9a-f]{2})?$/i.exec(s);
    if (m) return [m[1], m[2], m[3]].map((h) => parseInt(h, 16));
    m = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)/i.exec(s);
    if (m) return [+m[1], +m[2], +m[3]];
    return [158, 158, 158];
  }

  const hex = (a) => '#' + a.map((v) => Math.max(0, Math.min(255, Math.round(v)))
    .toString(16).padStart(2, '0')).join('');

  function mix(a, b, t) {
    const p = rgb(a), q = rgb(b);
    return hex(p.map((v, i) => v + (q[i] - v) * t));
  }

  function lum(c) {
    const [r, g, b] = rgb(c).map((v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  function hueShift(c, deg) {
    const [r, g, b] = rgb(c).map((v) => v / 255);
    const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2;
    let h = 0, s = 0;
    if (max !== min) {
      const d = max - min;
      s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
      h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
      h *= 60;
    }
    h = (h + deg + 360) % 360;
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
    const ch = (t) => {
      t = (t + 1) % 1;
      if (t < 1 / 6) return p + (q - p) * 6 * t;
      if (t < 1 / 2) return q;
      if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
      return p;
    };
    return hex([ch(h / 360 + 1 / 3), ch(h / 360), ch(h / 360 - 1 / 3)].map((v) => v * 255));
  }

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

  /* ---------- названия ---------- */

  function materialOf(text) {
    const s = ' ' + String(text || '').toLowerCase() + ' ';
    if (/\bpctg\b/.test(s)) return 'PCTG';
    if (/petg|пэтг/.test(s)) return 'PETG';
    if (/\bpet\b/.test(s)) return 'PET';
    if (/\basa\b/.test(s)) return 'ASA';
    if (/\babs\b/.test(s)) return 'ABS';
    if (/\btpu\b|flex/.test(s)) return 'TPU';
    if (/\bpc\b/.test(s)) return 'PC';
    if (/\bpa\d*\b|nylon|нейлон/.test(s)) return 'PA';
    if (/pla|пла/.test(s)) return 'PLA';
    return '';
  }

  const MATERIAL_SHEEN = { PETG: 'glossy', PCTG: 'glossy', PET: 'glossy', PC: 'glossy',
    ASA: 'matte', PA: 'matte', PLA: 'semigloss', ABS: 'semigloss', TPU: 'semigloss' };

  /** Внешний вид по названию пластика и материалу. sheen — блеск самой нити, он нужен
      многоцветным поверхностям: «Dual Silk PLA» → {surface:'dual', sheen:'silk'}. */
  function lookFromName(name, material) {
    const s = (' ' + [name, material].filter(Boolean).join(' ') + ' ').toLowerCase().replace(/ё/g, 'е');
    const has = (re) => re.test(s);
    const mat = materialOf(material) || materialOf(name);
    const sheen = has(/silk|шелк/) ? 'silk'
      : has(/\bmatte?\b|\bmatt\b|матов/) ? 'matte'
      : MATERIAL_SHEEN[mat] || 'semigloss';
    const surface =
      has(/rainbow|радуж|gradient|градиент|multicolou?r|многоцвет/) ? 'rainbow'
      : has(/\btri\b|tri-?colou?r|трехцвет|трицвет|триколор/) ? 'tri'
      : has(/\bdual\b|bi-?colou?r|\bduo\b|двухцвет|двуцвет/) ? 'dual'
      : has(/glitter|galaxy|sparkl|блест|галакт|искр/) ? 'glitter'
      : has(/marble|мрамор/) ? 'marble'
      : has(/wood|дерев/) ? 'wood'
      : has(/\bcf\b|carbon|карбон|углевол|углерод/) ? 'carbon'
      : has(/translucent|semi-?transparent|полупрозрачн/) ? 'translucent'
      : has(/transparent|\bclear\b|прозрачн/) ? 'transparent'
      : sheen;
    return { surface, sheen, material: mat };
  }

  const surfaceFromName = (name, material) => lookFromName(name, material).surface;

  function bobbinForMaker(maker) {
    const s = String(maker || '').toLowerCase();
    for (const key in MAKER_BOBBIN) if (s.includes(key)) return MAKER_BOBBIN[key];
    return 'black';
  }

  /* ---------- геометрия ---------- */

  // Угол в градусах по часовой стрелке от «трёх часов», как в SVG.
  const xy = (cx, cy, r, a) => [cx + r * Math.cos(rad(a)), cy + r * Math.sin(rad(a))];
  const pt = (cx, cy, r, a) => xy(cx, cy, r, a).map(f).join(' ');
  const circleD = (cx, cy, r) => `M${f(cx - r)} ${f(cy)}a${f(r)} ${f(r)} 0 1 0 ${f(2 * r)} 0a${f(r)} ${f(r)} 0 1 0 ${f(-2 * r)} 0Z`;
  const arcD = (cx, cy, r, a0, a1) => `M${pt(cx, cy, r, a0)}A${f(r)} ${f(r)} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${pt(cx, cy, r, a1)}`;
  // Сектор кольца r0…r1 от угла a0 до a1 (a1 > a0); r0 = 0 даёт клин.
  const sectorD = (cx, cy, r0, r1, a0, a1) => {
    const big = a1 - a0 > 180 ? 1 : 0;
    return `M${pt(cx, cy, r1, a0)}A${f(r1)} ${f(r1)} 0 ${big} 1 ${pt(cx, cy, r1, a1)}`
      + (r0 > 0 ? `L${pt(cx, cy, r0, a1)}A${f(r0)} ${f(r0)} 0 ${big} 0 ${pt(cx, cy, r0, a0)}Z` : `L${f(cx)} ${f(cy)}Z`);
  };
  const ellipseD = (cx, cy, rx, ry) => `M${f(cx)} ${f(cy - ry)}a${f(rx)} ${f(ry)} 0 1 1 0 ${f(2 * ry)}a${f(rx)} ${f(ry)} 0 1 1 0 ${f(-2 * ry)}Z`;

  // CSS-трансформации с точкой опоры. viewBox всегда начинается с 0 0, поэтому
  // точка опоры в px совпадает с координатами рисунка.
  const scaleCss = (cx, cy, s) => `transform-origin:${cx}px ${cy}px;transform:scale(${f4(s)})`;
  const scaleAttr = (cx, cy, s) => `matrix(${f4(s)},0,0,${f4(s)},${f4(cx * (1 - s))},${f4(cy * (1 - s))})`;
  const rotCss = (cx, cy, a) => `transform-origin:${cx}px ${cy}px;transform:rotate(${f(a)}deg)`;
  const windScale = (style, fill) => {
    const [rh, rm] = WIND[style] || WIND.A;
    return (rh + (rm - rh) * fill) / rm;
  };

  // Кольцо остатка из двух половинок. Правая заполняет 0…50 %, левая 50…100 %: каждая —
  // полукольцо со скруглённым концом, обрезанное своей половиной и повёрнутое на угол.
  const halfAngles = (fill) => [-180 + 360 * Math.min(fill, 0.5), -180 + 360 * Math.max(fill - 0.5, 0)];

  function gaugeRing(u, cx, cy, r0, r1, fill, paint) {
    const [a1, a2] = halfAngles(fill);
    const rm = (r0 + r1) / 2, cap = f((r1 - r0) / 2);
    const capAt = (a, extra) => {
      const [x, y] = xy(cx, cy, rm, a);
      return `<circle cx="${f(x)}" cy="${f(y)}" r="${cap}" ${paint}${extra || ''}/>`;
    };
    const half = (n, a, from, clip) => `<g clip-path="url(#${u(clip)})"><g class="fl-half" data-fl-half="${n}" data-fl-c="${cx} ${cy}" transform="rotate(${f(a)} ${cx} ${cy})" style="${rotCss(cx, cy, a)}">`
      + `<path d="${sectorD(cx, cy, r0, r1, from, from + 180)}" ${paint}/>`
      + capAt(from + 180, n === 2 ? ` class="fl-cap" style="opacity:${fill > 0.5 ? 1 : 0}"` : '') + '</g></g>';
    return {
      defs: `<clipPath id="${u('hr')}"><rect x="${cx}" y="-10" width="${cx * 2}" height="${cy * 4}"/></clipPath>`
        + `<clipPath id="${u('hl')}"><rect x="${-cx}" y="-10" width="${cx * 2}" height="${cy * 4}"/></clipPath>`,
      body: `<g class="fl-on" style="opacity:${fill > 0.001 ? 1 : 0}">${capAt(-90)}`
        + half(1, a1, -90, 'hr') + half(2, a2, 90, 'hl') + '</g>',
    };
  }

  /* ---------- отделка нити ---------- */

  function finishOf(o) {
    const look = lookFromName(o.name || '', o.material || '');
    const surface = SURFACES.includes(o.surface) ? o.surface : look.surface;
    const multi = surface === 'dual' || surface === 'tri' || surface === 'rainbow';
    let colors = [].concat(o.colors || o.color || []).filter(Boolean);
    if (!colors.length) colors = surface === 'rainbow' ? RAINBOW.slice() : ['#9e9e9e'];
    if (surface === 'dual' && colors.length < 2) colors.push(hueShift(colors[0], 150));
    if (surface === 'tri') while (colors.length < 3) colors.push(hueShift(colors[0], 120 * colors.length));
    if (surface === 'rainbow' && colors.length < 2) colors = RAINBOW.slice();
    if (surface === 'dual') colors = colors.slice(0, 2);
    if (surface === 'tri') colors = colors.slice(0, 3);
    const sheen = multi ? (SHEENS.includes(o.sheen) ? o.sheen : look.sheen) : null;
    let base = colors[0];
    if (surface === 'carbon') base = mix(base, '#38383e', 0.7);
    if (surface === 'wood') base = mix(base, '#a8743f', 0.35);
    if ((surface === 'transparent' || surface === 'translucent') && lum(base) > 0.7) base = mix(base, '#9fb6c8', 0.4);
    const kind = multi ? sheen
      : ['matte', 'marble', 'wood', 'carbon'].includes(surface) ? 'matte'
      : surface === 'transparent' ? 'glossy'
      : surface === 'glitter' || surface === 'translucent' ? 'semigloss'
      : surface;
    const alpha = surface === 'transparent' ? 0.45 : surface === 'translucent' ? 0.72 : 1;
    const shine = { glossy: 0.5, semigloss: 0.24, silk: 0.22 }[kind] || 0;
    // Светлая нить на светлом фоне держится за счёт более тёмных мягких краёв.
    const edge = !multi && lum(base) > 0.6 ? 0.3 : 0.15;
    return { surface, multi, colors, base, kind, alpha, shine, edge };
  }

  // Цвет нити по доле окружности (0 — «12 часов») для многоцветных и шёлка.
  function angularColor(F) {
    const cs = F.colors;
    if (F.surface === 'rainbow') {
      return (t) => {
        const x = t * cs.length, i = Math.floor(x) % cs.length;
        return mix(cs[i], cs[(i + 1) % cs.length], x - Math.floor(x));
      };
    }
    if (F.surface === 'dual' || F.surface === 'tri') return (t) => cs[Math.min(cs.length - 1, Math.floor(t * cs.length))];
    if (F.kind === 'silk') {
      // Два тона: светлый отлив сверху слева, глубокий тон снизу справа.
      const lightTone = mix(hueShift(F.base, 14), '#fff', 0.42), deep = mix(F.base, '#000', 0.22);
      return (t) => mix(deep, lightTone, Math.pow(0.5 + 0.5 * Math.cos(rad(t * 360 - 90 - 225)), 1.4));
    }
    return null;
  }

  // Общие определения: зерно матовой нити и плетение карбона.
  function finishDefs(F, ctx) {
    const { u, px, rnd } = ctx;
    let d = '';
    if (F.surface === 'matte' && px >= 64) {
      d += `<filter id="${u('gr')}" x="0" y="0" width="1" height="1"><feTurbulence type="fractalNoise" baseFrequency="${f(0.6 * px / 100)}" numOctaves="1" seed="${Math.floor(rnd() * 99)}"/>`
        + '<feColorMatrix type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -2 0 0 0 1.15"/></filter>';
    }
    if (F.surface === 'carbon') {
      const p = f(Math.max(2, 3.2 * 100 / px));
      d += `<pattern id="${u('wv')}" width="${p}" height="${p}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">`
        + `<rect width="${f(p / 2)}" height="${f(p / 2)}" fill="#fff" fill-opacity=".12"/><rect x="${f(p / 2)}" y="${f(p / 2)}" width="${f(p / 2)}" height="${f(p / 2)}" fill="#fff" fill-opacity=".12"/></pattern>`;
    }
    return d;
  }

  // Заливка кольца r0…r1 (r0 = 0 — диск): секторы или ровный цвет, затем фактура.
  function ringPaint(F, ctx, cx, cy, r0, r1) {
    const { u, rnd, px } = ctx;
    const ring = circleD(cx, cy, r1) + (r0 > 0 ? circleD(cx, cy, r0) : '');
    let s = '';
    const colorAt = angularColor(F);
    if (colorAt) {
      const smooth = !(F.surface === 'dual' || F.surface === 'tri');
      const n = smooth ? 48 : F.colors.length;
      for (let i = 0; i < n; i++) {
        // Сектор чуть заходит на следующий, чтобы между ними не светились швы.
        const a0 = -90 + 360 * i / n, a1 = -90 + 360 * (i + 1) / n + (i < n - 1 ? 0.8 : 0);
        s += `<path d="${sectorD(cx, cy, r0, r1, a0, a1)}" fill="${colorAt((i + (smooth ? 0.5 : 0)) / n)}"/>`;
      }
    } else {
      s += `<path d="${ring}" fill-rule="evenodd" fill="${F.base}"/>`;
    }
    const unit = 100 / px; // единиц viewBox в одном пикселе
    const inRing = () => {
      const a = rnd() * 360, r = Math.sqrt(r0 * r0 + rnd() * (r1 * r1 - r0 * r0) * 0.9);
      return xy(cx, cy, Math.max(r, r0 + 1), a);
    };
    let t = '';
    if (F.surface === 'matte' && px >= 64) {
      t += `<rect x="${f(cx - r1)}" y="${f(cy - r1)}" width="${f(2 * r1)}" height="${f(2 * r1)}" filter="url(#${u('gr')})" opacity=".16"/>`;
    }
    if (F.surface === 'glitter') {
      for (let i = 0, n = px >= 64 ? 16 : 5; i < n; i++) {
        const [x, y] = inRing();
        t += `<circle cx="${f(x)}" cy="${f(y)}" r="${f((0.55 + rnd() * 0.5) * unit)}" fill="#fff" opacity="${f(0.6 + rnd() * 0.4)}"/>`;
      }
    }
    if (F.surface === 'marble') {
      const w = Math.max(unit, 0.6);
      for (let i = 0, n = px >= 64 ? 3 : 2; i < n; i++) {
        const a = rnd() * 360, b = a + 60 + rnd() * 70;
        const p0 = xy(cx, cy, r0 + (r1 - r0) * (0.3 + rnd() * 0.5), a);
        const p1 = xy(cx, cy, r0 + (r1 - r0) * (0.2 + rnd() * 0.6), b);
        const c = xy(cx, cy, r1 * 0.95, (a + b) / 2);
        const d = `M${f(p0[0])} ${f(p0[1])}Q${f(c[0])} ${f(c[1])} ${f(p1[0])} ${f(p1[1])}`;
        t += `<path d="${d}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity=".22" stroke-width="${f(3.2 * w)}"/>`
          + `<path d="${d}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity=".55" stroke-width="${f(1.1 * w)}"/>`;
      }
    }
    if (F.surface === 'wood' && px >= 40) {
      let d = '';
      const from = r0 > 0 ? r0 : WIND.A[0];
      for (let i = 0; i < 5; i++) d += circleD(cx, cy, from + (r1 - from) * (0.12 + 0.18 * i + rnd() * 0.06));
      t += `<path d="${d}" fill="none" stroke="${mix(F.base, '#2d1a0a', 0.55)}" stroke-opacity=".24" stroke-width="${f(0.8 * unit)}"/>`;
    }
    if (F.surface === 'carbon') t += `<path d="${ring}" fill-rule="evenodd" fill="url(#${u('wv')})"/>`;
    if (t) {
      ctx.defs.push(`<clipPath id="${u('rc')}"><path d="${ring}" clip-rule="evenodd"/></clipPath>`);
      s += `<g clip-path="url(#${u('rc')})">${t}</g>`;
    }
    return s;
  }

  /* ---------- стиль A: вид спереди ---------- */

  function styleA(F, B, ctx, fill, gauge) {
    const { u } = ctx;
    const cx = 50, cy = 48, RF = 43, RB = 6;
    const [RH, RM] = WIND.A;
    const s = windScale('A', fill);
    let defs = finishDefs(F, ctx);
    defs += `<linearGradient id="${u('fl')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${B.a}"/><stop offset="1" stop-color="${B.b}"/></linearGradient>`
      + `<radialGradient id="${u('fe')}"><stop offset=".8" stop-opacity="0"/><stop offset="1" stop-opacity=".14"/></radialGradient>`
      + `<linearGradient id="${u('hb')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${B.hub}"/><stop offset="1" stop-color="${B.hubB}"/></linearGradient>`
      + `<radialGradient id="${u('ao')}"><stop offset="${f(RH / (RH + 5))}" stop-opacity=".26"/><stop offset="1" stop-opacity="0"/></radialGradient>`
      + `<radialGradient id="${u('rt')}"><stop offset="${f(RH / RM)}" stop-opacity="${f(F.edge + 0.04)}"/><stop offset=".72" stop-opacity="0"/><stop offset=".88" stop-opacity="0"/><stop offset="1" stop-opacity="${F.edge}"/></radialGradient>`
      + `<linearGradient id="${u('dl')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".16"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-opacity=".16"/></linearGradient>`
      + `<radialGradient id="${u('sd')}"><stop offset="0" stop-opacity=".26"/><stop offset="1" stop-opacity="0"/></radialGradient>`;
    const hl = F.shine ? `<path d="${arcD(cx, cy, RM * 0.86, 195, 265)}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity="${f(F.shine * 0.4)}" stroke-width="${f(RM * 0.16)}"/>`
      + `<path d="${arcD(cx, cy, RM * 0.86, 205, 255)}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity="${F.shine}" stroke-width="${f(RM * 0.055)}"/>` : '';
    let b = '';
    b += `<ellipse cx="${cx}" cy="94" rx="31" ry="3.6" fill="url(#${u('sd')})"/>`;
    b += `<g style="opacity:${B.alpha}"><circle cx="${cx}" cy="${cy}" r="${RF}" fill="url(#${u('fl')})"/><circle cx="${cx}" cy="${cy}" r="${RF}" fill="url(#${u('fe')})"/></g>`;
    b += `<g class="fl-wind" data-fl-scale="${cx} ${cy}" transform="${scaleAttr(cx, cy, s)}" style="${scaleCss(cx, cy, s)};opacity:${fill > 0.001 ? 1 : 0}">`
      + `<g class="fl-spin" style="transform-origin:${cx}px ${cy}px"><g style="opacity:${F.alpha}">${ringPaint(F, ctx, cx, cy, 0, RM)}</g></g>`
      + `<circle cx="${cx}" cy="${cy}" r="${RM}" fill="url(#${u('rt')})"/><circle cx="${cx}" cy="${cy}" r="${RM}" fill="url(#${u('dl')})"/>${hl}</g>`;
    b += `<circle cx="${cx}" cy="${cy}" r="${RH + 5}" fill="url(#${u('ao')})"/>`;
    b += `<circle cx="${cx}" cy="${cy}" r="${RH}" fill="url(#${u('hb')})"${B.alpha < 1 ? ' fill-opacity=".8"' : ''}/>`;
    b += `<circle cx="${cx}" cy="${cy}" r="${RB}" fill="${B.bore}" fill-opacity=".85"/>`;
    if (gauge) {
      const g = gaugeRing(u, cx, cy, RF + 2.4, RF + 4.4, fill, `style="fill:${ACC}"`);
      defs += g.defs;
      b += `<path d="${circleD(cx, cy, RF + 4.4)}${circleD(cx, cy, RF + 2.4)}" fill-rule="evenodd" style="fill:${TRACK}"/>` + g.body;
    }
    return { defs, body: b, hull: circleD(cx, cy, RF) };
  }

  /* ---------- стиль B: три четверти, «глина» ---------- */

  function styleB(F, B, ctx, fill, gauge) {
    const { u, rnd, px } = ctx;
    const cy = 48, K = 0.5, RF = 39, RB = 7, XF = 31, XB = 66, T = 2.6;
    const [RH, RM] = WIND.B;
    const s = windScale('B', fill);
    const bandD = (x0, x1, r) => `M${f(x0)} ${f(cy - r)}H${f(x1)}a${f(K * r)} ${f(r)} 0 0 1 0 ${f(2 * r)}H${f(x0)}Z`;
    const ell = (x, r) => ellipseD(x, cy, K * r, r);
    const unit = 100 / px;
    let defs = finishDefs(F, ctx);
    // Заливка боковой поверхности намотки.
    let bandFill = F.base;
    if (F.surface === 'rainbow') {
      defs += `<linearGradient id="${u('mb')}" gradientUnits="userSpaceOnUse" x1="${XF + 12}" y1="0" x2="${f(XB + K * RM)}" y2="0">`
        + F.colors.concat(F.colors[0]).map((c, i, a) => `<stop offset="${f(i / (a.length - 1))}" stop-color="${c}"/>`).join('') + '</linearGradient>';
      bandFill = `url(#${u('mb')})`;
    } else if (F.multi) {
      const n = F.colors.length;
      defs += `<linearGradient id="${u('mb')}" x1="0" y1="0" x2="0" y2="1">`
        + F.colors.map((c, i) => `<stop offset="${f(i / n + (i ? 0.03 : 0))}" stop-color="${c}"/><stop offset="${f((i + 1) / n - (i < n - 1 ? 0.03 : 0))}" stop-color="${c}"/>`).join('') + '</linearGradient>';
      bandFill = `url(#${u('mb')})`;
    } else if (F.kind === 'silk') {
      const lightTone = mix(hueShift(F.base, 14), '#fff', 0.45), deep = mix(F.base, '#000', 0.25);
      defs += `<linearGradient id="${u('mb')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${deep}"/><stop offset=".3" stop-color="${lightTone}"/><stop offset=".58" stop-color="${F.base}"/><stop offset="1" stop-color="${deep}"/></linearGradient>`;
      bandFill = `url(#${u('mb')})`;
    }
    const band = bandD(XF - (XB - XF), XB, RM);
    defs += `<linearGradient id="${u('cl')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".16"/><stop offset=".32" stop-color="#fff" stop-opacity="0"/><stop offset=".6" stop-opacity="0"/><stop offset="1" stop-opacity=".32"/></linearGradient>`
      + `<linearGradient id="${u('ao')}" gradientUnits="userSpaceOnUse" x1="${f(XF + K * RF - 4)}" y1="0" x2="${f(XF + K * RF + 10)}" y2="0"><stop offset="0" stop-opacity=".2"/><stop offset="1" stop-opacity="0"/></linearGradient>`
      + `<linearGradient id="${u('fl')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${B.a}"/><stop offset="1" stop-color="${B.b}"/></linearGradient>`
      + `<linearGradient id="${u('bk')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${mix(B.a, '#000', 0.12)}"/><stop offset="1" stop-color="${mix(B.b, '#000', 0.18)}"/></linearGradient>`
      + `<linearGradient id="${u('hb')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${B.hub}"/><stop offset="1" stop-color="${B.hubB}"/></linearGradient>`
      + `<radialGradient id="${u('sd')}"><stop offset="0" stop-opacity=".26"/><stop offset="1" stop-opacity="0"/></radialGradient>`
      + `<clipPath id="${u('cut')}"><rect x="${XF}" y="0" width="100" height="100"/></clipPath>`
      + `<clipPath id="${u('bc')}"><path d="${band}"/></clipPath>`;
    // Фактура на боковой поверхности.
    let tex = '';
    const inBand = () => [XF + 14 + rnd() * (XB - XF - 14 + K * RM * 0.8), cy + (rnd() * 2 - 1) * RM * 0.92];
    if (F.surface === 'matte' && px >= 64) tex += `<rect x="${XF - 40}" y="${cy - RM}" width="110" height="${2 * RM}" filter="url(#${u('gr')})" opacity=".16"/>`;
    if (F.surface === 'glitter') {
      for (let i = 0, n = px >= 64 ? 16 : 5; i < n; i++) {
        const [x, y] = inBand();
        tex += `<circle cx="${f(x)}" cy="${f(y)}" r="${f((0.55 + rnd() * 0.5) * unit)}" fill="#fff" opacity="${f(0.6 + rnd() * 0.4)}"/>`;
      }
    }
    if (F.surface === 'marble') {
      const w = Math.max(unit, 0.6);
      for (let i = 0, n = px >= 64 ? 3 : 2; i < n; i++) {
        const y0 = cy + (rnd() * 1.6 - 0.8) * RM, y1 = y0 + (rnd() - 0.5) * RM;
        const d = `M${XF + 8} ${f(y0)}Q${f(XF + 26 + rnd() * 10)} ${f((y0 + y1) / 2 + (rnd() - 0.5) * 20)} ${XB + 14} ${f(y1)}`;
        tex += `<path d="${d}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity=".22" stroke-width="${f(3.2 * w)}"/><path d="${d}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity=".55" stroke-width="${f(1.1 * w)}"/>`;
      }
    }
    if (F.surface === 'wood' && px >= 40) {
      let d = '';
      for (let i = 0; i < 5; i++) {
        const y = cy - RM + 2 * RM * (0.12 + 0.18 * i + rnd() * 0.05);
        d += `M${XF + 4} ${f(y)}C${XF + 22} ${f(y - 2)} ${XF + 36} ${f(y + 2)} ${XB + 18} ${f(y)}`;
      }
      tex += `<path d="${d}" fill="none" stroke="${mix(F.base, '#2d1a0a', 0.55)}" stroke-opacity=".24" stroke-width="${f(0.8 * unit)}"/>`;
    }
    if (F.surface === 'carbon') tex += `<path d="${band}" fill="url(#${u('wv')})"/>`;
    const hl = F.shine ? `<rect x="${XF - 40}" y="${f(cy - RM * 0.62)}" width="110" height="${f(RM * 0.3)}" rx="${f(RM * 0.15)}" fill="#fff" opacity="${f(F.shine * 0.35)}"/>`
      + `<rect x="${XF - 40}" y="${f(cy - RM * 0.52)}" width="110" height="${f(RM * 0.1)}" rx="${f(RM * 0.05)}" fill="#fff" opacity="${F.shine}"/>` : '';

    const on = fill > 0.001 ? 1 : 0;
    let b = '';
    b += `<ellipse cx="${(XF + XB) / 2 + 2}" cy="${cy + RF + 3}" rx="44" ry="4.2" fill="url(#${u('sd')})"/>`;
    // Задняя щёчка с мягким ребром.
    b += `<g style="opacity:${B.alpha}"><path d="${ell(XB + T, RF)}" fill="${mix(B.b, '#000', 0.25)}"/><path d="${ell(XB, RF)}" fill="url(#${u('bk')})"/></g>`;
    // Втулка между щёчками.
    b += `<path d="${bandD(XF, XB, RH)}" fill="url(#${u('hb')})"${B.alpha < 1 ? ' fill-opacity=".85"' : ''}/>`;
    // Намотка: масштаб к оси у задней щёчки, обрезка по плоскости передней.
    b += `<g clip-path="url(#${u('cut')})"><g class="fl-wind" data-fl-scale="${XB} ${cy}" transform="${scaleAttr(XB, cy, s)}" style="${scaleCss(XB, cy, s)};opacity:${on}">`
      + `<g style="opacity:${F.alpha}"><path d="${band}" fill="${bandFill}"/><g clip-path="url(#${u('bc')})">${tex}</g></g>`
      + `<path d="${band}" fill="url(#${u('cl')})"/><path d="${band}" fill="url(#${u('ao')})"/><g clip-path="url(#${u('bc')})"><g class="fl-sheen">${hl}</g></g></g></g>`;
    // Торец намотки виден сквозь прозрачную щёчку.
    if (B.alpha < 1) {
      b += `<g class="fl-wind" data-fl-scale="${XF} ${cy}" transform="${scaleAttr(XF, cy, s)}" style="${scaleCss(XF, cy, s)};opacity:${on}">`
        + `<g style="opacity:${F.alpha}"><path d="${ell(XF, RM)}" fill="${F.kind === 'silk' && !F.multi ? bandFill : F.base}"/></g><path d="${ell(XF, RM)}" fill="url(#${u('cl')})"/></g>`;
      b += `<path d="${ell(XF, RH)}" fill="${B.hub}" fill-opacity=".85"/>`;
    }
    // Передняя щёчка: мягкое ребро, лицо, втулка, отверстие.
    b += `<g style="opacity:${B.alpha}"><path d="${ell(XF + T, RF)}" fill="${mix(B.b, '#000', 0.2)}"/><path d="${ell(XF, RF)}" fill="url(#${u('fl')})"/></g>`;
    b += `<path d="${ell(XF, RH)}" fill="url(#${u('hb')})"/><path d="${ell(XF, RB)}" fill="${B.bore}" fill-opacity=".85"/>`;
    const hull = `M${XF} ${cy - RF}H${XB + T}a${K * RF} ${RF} 0 0 1 0 ${2 * RF}H${XF}a${K * RF} ${RF} 0 0 1 0 ${-2 * RF}Z`;
    if (gauge) {
      const g = gaugeRing(u, 50, 50, 46, 48, fill, `style="fill:${ACC}"`);
      defs += g.defs;
      b += `<path d="${circleD(50, 50, 48)}${circleD(50, 50, 46)}" fill-rule="evenodd" style="fill:${TRACK}"/>` + g.body;
    }
    return { defs, body: b, hull };
  }

  /* ---------- стиль C: бублик ---------- */

  function styleC(F, B, ctx, fill) {
    const { u } = ctx;
    const cx = 50, cy = 48, R0 = 28, R1 = 44, RMID = 36;
    let defs = finishDefs(F, ctx);
    defs += `<radialGradient id="${u('rt')}" gradientUnits="userSpaceOnUse" cx="${cx}" cy="${cy}" r="${R1}"><stop offset="${f(R0 / R1)}" stop-opacity="${f(F.edge + 0.04)}"/><stop offset="${f((R0 + 5) / R1)}" stop-opacity="0"/><stop offset=".88" stop-opacity="0"/><stop offset="1" stop-opacity="${f(F.edge + 0.02)}"/></radialGradient>`
      + `<linearGradient id="${u('dl')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".16"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-opacity=".16"/></linearGradient>`
      + `<radialGradient id="${u('sd')}"><stop offset="0" stop-opacity=".22"/><stop offset="1" stop-opacity="0"/></radialGradient>`;
    const g = gaugeRing(u, cx, cy, R0, R1, fill, 'fill="#fff"');
    defs += g.defs + `<mask id="${u('m')}" maskUnits="userSpaceOnUse" x="0" y="0" width="100" height="100">${g.body}</mask>`;
    const ring = circleD(cx, cy, R1) + circleD(cx, cy, R0);
    const hl = F.shine ? `<path d="${arcD(cx, cy, RMID, 195, 262)}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity="${f(F.shine * 0.4)}" stroke-width="9"/>`
      + `<path d="${arcD(cx, cy, RMID + 1, 205, 252)}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity="${F.shine}" stroke-width="3"/>` : '';
    let b = '';
    b += `<ellipse cx="${cx}" cy="95" rx="30" ry="3.4" fill="url(#${u('sd')})"/>`;
    b += `<path d="${ring}" fill-rule="evenodd" fill="${B.track}" fill-opacity="${B.alpha < 1 ? 0.45 : 0.5}"/>`;
    b += `<g mask="url(#${u('m')})"><g class="fl-spin" style="transform-origin:${cx}px ${cy}px"><g style="opacity:${F.alpha}">${ringPaint(F, ctx, cx, cy, R0, R1)}</g></g>`
      + `<path d="${ring}" fill-rule="evenodd" fill="url(#${u('rt')})"/><path d="${ring}" fill-rule="evenodd" fill="url(#${u('dl')})"/>${hl}</g>`;
    return { defs, body: b, hull: ring };
  }

  /* ---------- сборка ---------- */

  /**
   * @param {object} o
   * @param {'A'|'B'|'C'} [o.style='A']  A — спереди, B — три четверти, C — бублик
   * @param {string|string[]} [o.colors]  цвет или список цветов нити ('#AE36C4')
   * @param {string} [o.surface]  'matte' | 'semigloss' | 'glossy' | 'silk' | 'glitter' | 'marble' |
   *   'wood' | 'carbon' | 'transparent' | 'translucent' | 'dual' | 'tri' | 'rainbow';
   *   без него берётся из o.name и o.material
   * @param {string} [o.sheen]  блеск нити у 'dual', 'tri', 'rainbow': 'semigloss' | 'silk' | …
   * @param {number} [o.fill=1]  остаток 0…1; 0 — голая втулка
   * @param {string} [o.bobbin]  'cardboard' | 'black' | 'clear'; по умолчанию по o.maker
   * @param {boolean} [o.gauge=false]  тонкое кольцо остатка цветом акцента (A и B)
   * @param {string} [o.state='normal']  'normal' | 'finished' | 'untracked'
   * @param {'large'|'small'|number} [o.size='large']  ширина в пикселях: 160, 32 или своё число
   * @param {string} [o.name]  название пластика, для поверхности и подписи диктора
   * @param {string} [o.title]  подпись для экранного диктора
   * @param {string|number} [o.seed]  зерно для блёсток и прожилок, иначе из цвета и названия
   * @returns {string} разметка <svg>
   */
  function drawSpool(o) {
    o = o || {};
    const style = STYLES.includes(o.style) ? o.style : 'A';
    const F = finishOf(o);
    const fill = o.fill == null ? 1 : clamp01(o.fill);
    const bobbin = BOBBINS.includes(o.bobbin) ? o.bobbin : bobbinForMaker(o.maker || o.name);
    const B = BOBBIN[bobbin];
    const state = o.state === 'finished' || o.state === 'untracked' ? o.state : 'normal';
    const px = typeof o.size === 'number' ? o.size : SIZES[o.size] || SIZES.large;
    const id = o.id || 'fls' + (++counter).toString(36) + Math.floor(Math.random() * 1e6).toString(36);
    const u = (s) => `${id}-${s}`;
    const rnd = rand(hash(o.seed != null ? o.seed : F.colors.join() + F.surface + (o.name || '')));
    const ctx = { u, rnd, px, defs: [] };
    const part = style === 'B' ? styleB(F, B, ctx, fill, !!o.gauge)
      : style === 'C' ? styleC(F, B, ctx, fill)
      : styleA(F, B, ctx, fill, !!o.gauge);
    let defs = part.defs + ctx.defs.join(''), body = part.body;
    if (state === 'finished') {
      defs += `<filter id="${u('gy')}"><feColorMatrix type="saturate" values="0"/></filter>`;
      body = `<g filter="url(#${u('gy')})" opacity=".42">${body}</g>`;
    } else if (state === 'untracked') {
      const p = px >= 64 ? 6 : 10;
      defs += `<filter id="${u('gy')}"><feColorMatrix type="saturate" values=".25"/></filter>`
        + `<pattern id="${u('ht')}" width="${p}" height="${p}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="${p / 2}" height="${p}" fill="#8a8a94" fill-opacity=".42"/></pattern>`;
      body = `<g filter="url(#${u('gy')})" opacity=".8">${body}</g><path d="${part.hull}" fill-rule="evenodd" fill="url(#${u('ht')})"/>`;
    }
    const title = o.title || [o.name, state === 'finished' ? 'закончилась' : state === 'untracked'
      ? 'не учитывается' : `осталось ${Math.round(fill * 100)} %`].filter(Boolean).join(', ');
    return `<svg class="fl-spool fl-${style}" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="${px}" height="${px}" role="img" aria-label="${esc(title)}" data-fill="${fill}" data-style="${style}" data-surface="${F.surface}" data-bobbin="${bobbin}">`
      + `<defs>${defs}</defs>${body}</svg>`;
  }

  /** Меняет остаток у вставленного рисунка. Анимируются только transform и opacity.
      Половинки кольца едут по очереди, чтобы дуга не рвалась посередине. */
  function updateSpoolFill(svg, fill) {
    fill = clamp01(fill);
    const old = clamp01(svg.getAttribute('data-fill'));
    const style = svg.getAttribute('data-style') || 'A';
    const on = fill > 0.001 ? '1' : '0';
    const s = windScale(style, fill);
    svg.querySelectorAll('[data-fl-scale]').forEach((el) => {
      const [cx, cy] = el.getAttribute('data-fl-scale').split(' ').map(Number);
      el.setAttribute('transform', scaleAttr(cx, cy, s));
      el.style.transform = `scale(${f4(s)})`;
      el.style.opacity = on;
    });
    svg.querySelectorAll('.fl-on').forEach((el) => { el.style.opacity = on; });
    const [o1, o2] = halfAngles(old), [n1, n2] = halfAngles(fill);
    const d1 = Math.abs(n1 - o1), d2 = Math.abs(n2 - o2);
    const both = d1 > 0 && d2 > 0;
    const first = fill >= old ? 1 : 2;
    const firstPart = both ? (first === 1 ? d1 : d2) / (d1 + d2) : 1;
    const handoff = Math.round(DURATION * firstPart);
    svg.querySelectorAll('[data-fl-half]').forEach((el) => {
      const n = +el.getAttribute('data-fl-half');
      const [cx, cy] = el.getAttribute('data-fl-c').split(' ').map(Number);
      const a = n === 1 ? n1 : n2;
      const isFirst = n === first;
      el.style.setProperty('--fl-dur', `${both ? (isFirst ? handoff : DURATION - handoff) : DURATION}ms`);
      el.style.setProperty('--fl-delay', `${both && !isFirst ? handoff : 0}ms`);
      el.style.setProperty('--fl-ease', !both ? EASE : isFirst ? 'cubic-bezier(.45,0,1,1)' : 'cubic-bezier(0,0,.36,1)');
      el.setAttribute('transform', `rotate(${f(a)} ${cx} ${cy})`);
      el.style.transform = `rotate(${f(a)}deg)`;
    });
    // Конец левой половинки виден только после середины; переключается в момент
    // передачи, когда он совпадает с концом правой.
    svg.querySelectorAll('.fl-cap').forEach((el) => {
      el.style.setProperty('--fl-cap', `${both ? handoff : 0}ms`);
      el.style.opacity = fill > 0.5 ? '1' : '0';
    });
    svg.setAttribute('data-fill', String(fill));
  }

  const SPOOL_CSS = `
.fl-spool{display:block;overflow:visible;--fl-track:rgba(128,128,136,.22)}
.fl-spool *{transform-box:view-box}
.fl-B{transform-origin:50% 55%;transition:transform 180ms ${EASE}}
.fl-hover:hover .fl-B{transform:perspective(500px) rotateY(-14deg) rotate(-1.5deg)}
.fl-spin{transition:transform 240ms ${EASE}}
.fl-hover:hover .fl-spin{transform:rotate(28deg)}
.fl-wind{transition:transform ${DURATION}ms ${EASE},opacity 240ms ${EASE}}
.fl-on{transition:opacity 240ms ${EASE}}
.fl-half{transition:transform var(--fl-dur,${DURATION}ms) var(--fl-ease,${EASE}) var(--fl-delay,0ms)}
.fl-cap{transition:opacity 0ms linear var(--fl-cap,0ms)}
.fl-sheen{transition:transform 240ms ${EASE}}
.fl-hover:hover .fl-sheen{transform:translateY(4px)}
@media (prefers-reduced-motion:reduce){
  .fl-B,.fl-spin,.fl-wind,.fl-on,.fl-half,.fl-cap,.fl-sheen{transition:none}
  .fl-hover:hover .fl-B,.fl-hover:hover .fl-spin,.fl-hover:hover .fl-sheen{transform:none}
}`;

  return { drawSpool, updateSpoolFill, lookFromName, surfaceFromName, bobbinForMaker,
    SPOOL_CSS, SURFACES, BOBBINS, STYLES };
});
