/* Filament Lab: рисунок катушки в SVG, без зависимостей, без картинок и без текста.

   drawSpool(opts)                 → строка <svg> с катушкой
   updateSpoolFill(svg, fill)      → плавно меняет остаток у уже вставленного рисунка
   lookFromName(name, material)    → {surface, sheen, material} по названию пластика
   surfaceFromName(name, material) → только поверхность: 'matte', 'glossy', …
   bobbinForMaker(maker)           → 'cardboard' | 'black' | 'clear'
   SPOOL_CSS                       → правила наведения и анимации, вставить один раз

   Вид — мягкие три четверти с объёмом «как из глины»: передняя щёчка слева, за ней
   намотка и задняя щёчка. Отделка нити видна по сдержанным признакам, тип бобины —
   только по нейтральному оттенку щёчек. Мельче 48 px рисунок упрощается: катушка
   шире, щёчки контрастнее, мелких деталей нет.

   Файл — обычный скрипт без модулей ES: в панели его текст встраивается в <script>
   (build.py подставляет его по метке), на странице-образце подключается через
   <script src>, в Node доступен через require для проверок.

   Анимируются только transform и opacity: намотка масштабируется к своей оси,
   кольцо остатка — две половинки, которые поворачиваются по очереди. */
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
  const RAINBOW = ['#e53935', '#fb8c00', '#fdd835', '#43a047', '#1e88e5', '#8e24aa'];
  const MAKER_BOBBIN = { elegoo: 'cardboard', creality: 'cardboard', esun: 'cardboard' };
  const SIZES = { large: 160, small: 32 };
  const SMALL = 48; // мельче — упрощённый рисунок для списка
  const ACC = 'var(--acc,#009688)';
  const TRACK = 'var(--fl-track,rgba(128,128,136,.22))';
  const EASE = 'cubic-bezier(.22,1,.36,1)';
  const DURATION = 600;

  // Геометрия в единицах viewBox 0 0 100 100. RH — втулка, RM — полная намотка.
  const CY = 48, RF = 39, RM = 35, RH = 16.5, RB = 7, T = 2.6;
  const SHAPE = {
    full: { K: 0.5, XF: 31, XB: 66 },
    small: { K: 0.4, XF: 27, XB: 71 }, // уже щёчки и длиннее намотка: цвет нити крупнее
  };

  // Бобина — только мягкий нейтральный оттенок щёчек и втулки, без фактуры.
  // В маленьком размере оттенки контрастнее, чтобы катушка не тонула в фоне.
  const BOBBIN = {
    cardboard: { a: '#ecdcbf', b: '#d2b994', hub: '#c6aa80', hubB: '#ab8f66', bore: '#7d6647', alpha: 1 },
    black: { a: '#5f5f68', b: '#3d3d44', hub: '#4c4c54', hubB: '#323238', bore: '#1c1c20', alpha: 1,
      small: { a: '#7a7a84', b: '#55555e' } },
    clear: { a: '#f6f9fc', b: '#bfccd8', hub: '#e2e9ef', hubB: '#b2c0ce', bore: '#7f8e9b', alpha: 0.5,
      small: { a: '#eef3f7', b: '#a9b8c6', alpha: 0.75 } },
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
  const circleD = (cx, cy, r) => `M${f(cx - r)} ${f(cy)}a${f(r)} ${f(r)} 0 1 0 ${f(2 * r)} 0a${f(r)} ${f(r)} 0 1 0 ${f(-2 * r)} 0Z`;
  // Полукольцо r0…r1 от угла a0 на 180°.
  const halfRingD = (cx, cy, r0, r1, a0) => {
    const p = (r, a) => xy(cx, cy, r, a).map(f).join(' ');
    return `M${p(r1, a0)}A${f(r1)} ${f(r1)} 0 0 1 ${p(r1, a0 + 180)}L${p(r0, a0 + 180)}A${f(r0)} ${f(r0)} 0 0 0 ${p(r0, a0)}Z`;
  };
  const ellipseD = (cx, cy, rx, ry) => `M${f(cx)} ${f(cy - ry)}a${f(rx)} ${f(ry)} 0 1 1 0 ${f(2 * ry)}a${f(rx)} ${f(ry)} 0 1 1 0 ${f(-2 * ry)}Z`;

  // CSS-трансформации с точкой опоры. viewBox начинается с 0 0, поэтому точка опоры
  // в px совпадает с координатами рисунка.
  const scaleCss = (cx, cy, s) => `transform-origin:${cx}px ${cy}px;transform:scale(${f4(s)})`;
  const scaleAttr = (cx, cy, s) => `matrix(${f4(s)},0,0,${f4(s)},${f4(cx * (1 - s))},${f4(cy * (1 - s))})`;
  const rotCss = (cx, cy, a) => `transform-origin:${cx}px ${cy}px;transform:rotate(${f(a)}deg)`;
  const windScale = (fill) => (RH + (RM - RH) * fill) / RM;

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
      + `<path d="${halfRingD(cx, cy, r0, r1, from)}" ${paint}/>`
      + capAt(from + 180, n === 2 ? ` class="fl-cap" style="opacity:${fill > 0.5 ? 1 : 0}"` : '') + '</g></g>';
    return {
      defs: `<clipPath id="${u('hr')}"><rect x="${cx}" y="-10" width="${cx * 2}" height="${cy * 4}"/></clipPath>`
        + `<clipPath id="${u('hl')}"><rect x="${-cx}" y="-10" width="${cx * 2}" height="${cy * 4}"/></clipPath>`,
      body: `<g class="fl-on" style="opacity:${fill > 0.001 ? 1 : 0}">${capAt(-90)}`
        + half(1, a1, -90, 'hr') + half(2, a2, 90, 'hl') + '</g>',
    };
  }

  /* ---------- отделка нити ---------- */

  function finishOf(o, small) {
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
    // Карбон тёмный, но не чёрный: иначе пропадает на тёмной теме.
    if (surface === 'carbon') base = mix(base, small ? '#4a4a51' : '#38383e', 0.7);
    if (surface === 'wood') base = mix(base, '#a8743f', 0.35);
    if ((surface === 'transparent' || surface === 'translucent') && lum(base) > 0.7) base = mix(base, '#9fb6c8', 0.4);
    const kind = multi ? sheen
      : ['matte', 'marble', 'wood', 'carbon'].includes(surface) ? 'matte'
      : surface === 'transparent' ? 'glossy'
      : surface === 'glitter' || surface === 'translucent' ? 'semigloss'
      : surface;
    const alpha = surface === 'transparent' ? (small ? 0.55 : 0.45) : surface === 'translucent' ? 0.72 : 1;
    const shine = { glossy: 0.5, semigloss: 0.24, silk: 0.22 }[kind] || 0;
    return { surface, multi, colors, base, kind, alpha, shine };
  }

  /* ---------- рисунок ---------- */

  function body(F, B, ctx, fill, gauge) {
    const { u, rnd, px, small } = ctx;
    const { K, XF, XB } = small ? SHAPE.small : SHAPE.full;
    const s = windScale(fill);
    const bandD = (x0, x1, r) => `M${f(x0)} ${f(CY - r)}H${f(x1)}a${f(K * r)} ${f(r)} 0 0 1 0 ${f(2 * r)}H${f(x0)}Z`;
    const ell = (x, r) => ellipseD(x, CY, K * r, r);
    const unit = 100 / px; // единиц viewBox в одном пикселе
    const band = bandD(XF - (XB - XF), XB, RM);
    let defs = '';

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
    defs += `<linearGradient id="${u('cl')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".16"/><stop offset=".32" stop-color="#fff" stop-opacity="0"/><stop offset=".6" stop-opacity="0"/><stop offset="1" stop-opacity=".32"/></linearGradient>`
      + `<linearGradient id="${u('ao')}" gradientUnits="userSpaceOnUse" x1="${f(XF + K * RF - 4)}" y1="0" x2="${f(XF + K * RF + 10)}" y2="0"><stop offset="0" stop-opacity=".2"/><stop offset="1" stop-opacity="0"/></linearGradient>`
      + `<linearGradient id="${u('fl')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${B.a}"/><stop offset="1" stop-color="${B.b}"/></linearGradient>`
      + `<linearGradient id="${u('bk')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${mix(B.a, '#000', 0.12)}"/><stop offset="1" stop-color="${mix(B.b, '#000', 0.18)}"/></linearGradient>`
      + `<linearGradient id="${u('hb')}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${B.hub}"/><stop offset="1" stop-color="${B.hubB}"/></linearGradient>`
      + `<clipPath id="${u('cut')}"><rect x="${XF}" y="0" width="100" height="100"/></clipPath>`
      + `<clipPath id="${u('bc')}"><path d="${band}"/></clipPath>`;

    // Признаки отделки на боковой поверхности. В маленьком размере остаются только
    // блёстки: зерно, прожилки и волокна там сливаются в грязь.
    let tex = '';
    const inBand = () => [XF + 14 + rnd() * (XB - XF - 14 + K * RM * 0.8), CY + (rnd() * 2 - 1) * RM * 0.92];
    if (F.surface === 'matte' && !small) {
      defs += `<filter id="${u('gr')}" x="0" y="0" width="1" height="1"><feTurbulence type="fractalNoise" baseFrequency="${f(0.6 * px / 100)}" numOctaves="1" seed="${Math.floor(rnd() * 99)}"/>`
        + '<feColorMatrix type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -2 0 0 0 1.15"/></filter>';
      tex += `<rect x="${XF - 40}" y="${CY - RM}" width="110" height="${2 * RM}" filter="url(#${u('gr')})" opacity=".16"/>`;
    }
    if (F.surface === 'glitter') {
      for (let i = 0, n = small ? 3 : 16; i < n; i++) {
        const [x, y] = inBand();
        tex += `<circle cx="${f(x)}" cy="${f(y)}" r="${f((small ? 0.8 : 0.55 + rnd() * 0.5) * unit)}" fill="#fff" opacity="${f(small ? 0.9 : 0.6 + rnd() * 0.4)}"/>`;
      }
    }
    if (F.surface === 'marble' && !small) {
      const w = Math.max(unit, 0.6);
      for (let i = 0; i < 3; i++) {
        const y0 = CY + (rnd() * 1.6 - 0.8) * RM, y1 = y0 + (rnd() - 0.5) * RM;
        const d = `M${XF + 8} ${f(y0)}Q${f(XF + 26 + rnd() * 10)} ${f((y0 + y1) / 2 + (rnd() - 0.5) * 20)} ${XB + 14} ${f(y1)}`;
        tex += `<path d="${d}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity=".22" stroke-width="${f(3.2 * w)}"/><path d="${d}" fill="none" stroke="#fff" stroke-linecap="round" stroke-opacity=".55" stroke-width="${f(1.1 * w)}"/>`;
      }
    }
    if (F.surface === 'wood' && !small) {
      let d = '';
      for (let i = 0; i < 5; i++) {
        const y = CY - RM + 2 * RM * (0.12 + 0.18 * i + rnd() * 0.05);
        d += `M${XF + 4} ${f(y)}C${XF + 22} ${f(y - 2)} ${XF + 36} ${f(y + 2)} ${XB + 18} ${f(y)}`;
      }
      tex += `<path d="${d}" fill="none" stroke="${mix(F.base, '#2d1a0a', 0.55)}" stroke-opacity=".24" stroke-width="${f(0.8 * unit)}"/>`;
    }
    if (F.surface === 'carbon' && !small) {
      const p = f(Math.max(2, 3.2 * unit));
      defs += `<pattern id="${u('wv')}" width="${p}" height="${p}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">`
        + `<rect width="${f(p / 2)}" height="${f(p / 2)}" fill="#fff" fill-opacity=".12"/><rect x="${f(p / 2)}" y="${f(p / 2)}" width="${f(p / 2)}" height="${f(p / 2)}" fill="#fff" fill-opacity=".12"/></pattern>`;
      tex += `<path d="${band}" fill="url(#${u('wv')})"/>`;
    }
    // Блик: мягкая полоса и, в большом размере, узкая яркая линия в ней.
    const hl = !F.shine ? '' : `<rect x="${XF - 40}" y="${f(CY - RM * 0.62)}" width="110" height="${f(RM * 0.3)}" rx="${f(RM * 0.15)}" fill="#fff" opacity="${f(F.shine * (small ? 0.6 : 0.35))}"/>`
      + (small ? '' : `<rect x="${XF - 40}" y="${f(CY - RM * 0.52)}" width="110" height="${f(RM * 0.1)}" rx="${f(RM * 0.05)}" fill="#fff" opacity="${F.shine}"/>`);

    const on = fill > 0.001 ? 1 : 0;
    let b = '';
    if (!small) {
      defs += `<radialGradient id="${u('sd')}"><stop offset="0" stop-opacity=".26"/><stop offset="1" stop-opacity="0"/></radialGradient>`;
      b += `<ellipse cx="${(XF + XB) / 2 + 2}" cy="${CY + RF + 3}" rx="44" ry="4.2" fill="url(#${u('sd')})"/>`;
    }
    // Задняя щёчка с мягким ребром.
    b += `<g style="opacity:${B.alpha}"><path d="${ell(XB + T, RF)}" fill="${mix(B.b, '#000', 0.25)}"/><path d="${ell(XB, RF)}" fill="url(#${u('bk')})"/></g>`;
    // Втулка между щёчками.
    b += `<path d="${bandD(XF, XB, RH)}" fill="url(#${u('hb')})"${B.alpha < 1 ? ' fill-opacity=".85"' : ''}/>`;
    // Намотка: масштаб к оси у задней щёчки, обрезка по плоскости передней.
    b += `<g clip-path="url(#${u('cut')})"><g class="fl-wind" data-fl-scale="${XB} ${CY}" transform="${scaleAttr(XB, CY, s)}" style="${scaleCss(XB, CY, s)};opacity:${on}">`
      + `<g style="opacity:${F.alpha}"><path d="${band}" fill="${bandFill}"/>${tex ? `<g clip-path="url(#${u('bc')})">${tex}</g>` : ''}</g>`
      + `<path d="${band}" fill="url(#${u('cl')})"/><path d="${band}" fill="url(#${u('ao')})"/>`
      + (hl ? `<g clip-path="url(#${u('bc')})"><g class="fl-sheen">${hl}</g></g>` : '') + '</g></g>';
    // Торец намотки виден сквозь прозрачную щёчку.
    if (B.alpha < 1) {
      b += `<g class="fl-wind" data-fl-scale="${XF} ${CY}" transform="${scaleAttr(XF, CY, s)}" style="${scaleCss(XF, CY, s)};opacity:${on}">`
        + `<g style="opacity:${F.alpha}"><path d="${ell(XF, RM)}" fill="${F.kind === 'silk' && !F.multi ? bandFill : F.base}"/></g><path d="${ell(XF, RM)}" fill="url(#${u('cl')})"/></g>`;
      b += `<path d="${ell(XF, RH)}" fill="${B.hub}" fill-opacity=".85"/>`;
    }
    // Передняя щёчка: мягкое ребро, лицо, втулка, отверстие. В маленьком размере
    // от втулки остаётся только отверстие.
    b += `<g style="opacity:${B.alpha}"><path d="${ell(XF + T, RF)}" fill="${mix(B.b, '#000', 0.2)}"/><path d="${ell(XF, RF)}" fill="url(#${u('fl')})"/></g>`;
    if (!small) b += `<path d="${ell(XF, RH)}" fill="url(#${u('hb')})"/>`;
    b += `<path d="${ell(XF, small ? RB * 1.3 : RB)}" fill="${B.bore}" fill-opacity=".85"/>`;
    const hull = `M${XF} ${CY - RF}H${XB + T}a${K * RF} ${RF} 0 0 1 0 ${2 * RF}H${XF}a${K * RF} ${RF} 0 0 1 0 ${-2 * RF}Z`;
    if (gauge) {
      const g = gaugeRing(u, 50, 50, 46, 48, fill, `style="fill:${ACC}"`);
      defs += g.defs;
      b += `<path d="${circleD(50, 50, 48)}${circleD(50, 50, 46)}" fill-rule="evenodd" style="fill:${TRACK}"/>` + g.body;
    }
    return { defs, body: b, hull };
  }

  /* ---------- сборка ---------- */

  /**
   * @param {object} o
   * @param {string} [o.name]  название пластика: по нему угадывается поверхность и
   *   строится подпись для экранного диктора
   * @param {string} [o.material]  материал, если его нет в названии: 'PETG', 'PLA', …
   * @param {string|string[]} [o.colors]  цвет или список цветов нити ('#AE36C4')
   * @param {string} [o.surface]  'matte' | 'semigloss' | 'glossy' | 'silk' | 'glitter' | 'marble' |
   *   'wood' | 'carbon' | 'transparent' | 'translucent' | 'dual' | 'tri' | 'rainbow';
   *   без него берётся из name и material
   * @param {string} [o.sheen]  блеск нити у 'dual', 'tri', 'rainbow': 'semigloss' | 'silk' | …
   * @param {number} [o.fill=1]  остаток 0…1; 0 — голая втулка
   * @param {string} [o.bobbin]  'cardboard' | 'black' | 'clear'; по умолчанию по o.maker
   * @param {string} [o.maker]  производитель, для бобины по умолчанию
   * @param {boolean} [o.gauge=false]  тонкое кольцо остатка цветом --acc вокруг катушки
   * @param {string} [o.state='normal']  'normal' | 'finished' | 'untracked'
   * @param {'large'|'small'|number} [o.size='large']  ширина в пикселях: 160, 32 или своё
   *   число; меньше 48 — упрощённый рисунок для списка
   * @param {string} [o.title]  подпись для экранного диктора вместо собранной
   * @param {string|number} [o.seed]  зерно для блёсток и прожилок, иначе из цвета и названия
   * @param {string} [o.id]  префикс id внутри SVG, иначе уникальный
   * @returns {string} разметка <svg>
   */
  function drawSpool(o) {
    o = o || {};
    const px = typeof o.size === 'number' ? o.size : SIZES[o.size] || SIZES.large;
    const small = px < SMALL;
    const F = finishOf(o, small);
    const fill = o.fill == null ? 1 : clamp01(o.fill);
    const bobbin = BOBBINS.includes(o.bobbin) ? o.bobbin : bobbinForMaker(o.maker || o.name);
    const B = Object.assign({}, BOBBIN[bobbin], small ? BOBBIN[bobbin].small : null);
    const state = o.state === 'finished' || o.state === 'untracked' ? o.state : 'normal';
    const id = o.id || 'fls' + (++counter).toString(36) + Math.floor(Math.random() * 1e6).toString(36);
    const u = (s) => `${id}-${s}`;
    const rnd = rand(hash(o.seed != null ? o.seed : F.colors.join() + F.surface + (o.name || '')));
    const part = body(F, B, { u, rnd, px, small }, fill, !!o.gauge);
    let defs = part.defs, out = part.body;
    if (state === 'finished') {
      defs += `<filter id="${u('gy')}"><feColorMatrix type="saturate" values="0"/></filter>`;
      out = `<g filter="url(#${u('gy')})" opacity=".42">${out}</g>`;
    } else if (state === 'untracked') {
      const p = small ? 12 : 6;
      defs += `<filter id="${u('gy')}"><feColorMatrix type="saturate" values=".25"/></filter>`
        + `<pattern id="${u('ht')}" width="${p}" height="${p}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="${p / 2}" height="${p}" fill="#8a8a94" fill-opacity=".42"/></pattern>`;
      out = `<g filter="url(#${u('gy')})" opacity=".8">${out}</g><path d="${part.hull}" fill="url(#${u('ht')})"/>`;
    }
    const title = o.title || [o.name, state === 'finished' ? 'закончилась' : state === 'untracked'
      ? 'не учитывается' : `осталось ${Math.round(fill * 100)} %`].filter(Boolean).join(', ');
    return `<svg class="fl-spool" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="${px}" height="${px}" role="img" aria-label="${esc(title)}" data-fill="${fill}" data-surface="${F.surface}" data-bobbin="${bobbin}">`
      + `<defs>${defs}</defs>${out}</svg>`;
  }

  /** Меняет остаток у вставленного рисунка. Анимируются только transform и opacity.
      Половинки кольца едут по очереди, чтобы дуга не рвалась посередине. */
  function updateSpoolFill(svg, fill) {
    fill = clamp01(fill);
    const old = clamp01(svg.getAttribute('data-fill'));
    const on = fill > 0.001 ? '1' : '0';
    const s = windScale(fill);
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
    const handoff = Math.round(DURATION * (both ? (first === 1 ? d1 : d2) / (d1 + d2) : 1));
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
.fl-spool{display:block;overflow:visible;--fl-track:rgba(128,128,136,.22);transform-origin:50% 55%;transition:transform 180ms ${EASE}}
.fl-spool *{transform-box:view-box}
.fl-hover:hover .fl-spool{transform:perspective(500px) rotateY(-14deg) rotate(-1.5deg)}
.fl-wind{transition:transform ${DURATION}ms ${EASE},opacity 240ms ${EASE}}
.fl-on{transition:opacity 240ms ${EASE}}
.fl-half{transition:transform var(--fl-dur,${DURATION}ms) var(--fl-ease,${EASE}) var(--fl-delay,0ms)}
.fl-cap{transition:opacity 0ms linear var(--fl-cap,0ms)}
.fl-sheen{transition:transform 240ms ${EASE}}
.fl-hover:hover .fl-sheen{transform:translateY(4px)}
@media (prefers-reduced-motion:reduce){
  .fl-spool,.fl-wind,.fl-on,.fl-half,.fl-cap,.fl-sheen{transition:none}
  .fl-hover:hover .fl-spool,.fl-hover:hover .fl-sheen{transform:none}
}`;

  return { drawSpool, updateSpoolFill, lookFromName, surfaceFromName, bobbinForMaker,
    SPOOL_CSS, SURFACES, BOBBINS };
});
