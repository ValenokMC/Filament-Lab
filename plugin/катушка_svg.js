/* Filament Lab: рисунок катушки в SVG, без зависимостей и без картинок.

   drawSpool(opts)                 → строка <svg> с катушкой
   updateSpoolFill(svg, fill)      → плавно меняет намотку у уже вставленного рисунка
   lookFromName(name, material)    → {surface, sheen, material} по названию пластика
   surfaceFromName(name, material) → только поверхность: 'matte', 'glossy', …
   bobbinForMaker(maker)           → 'cardboard' | 'black' | 'clear'
   SPOOL_CSS                       → правила наведения и анимации, вставить один раз

   Файл — обычный скрипт без модулей ES: в панели его текст встраивается в <script>
   (build.py подставляет его по метке, как иконку), на странице-образце подключается
   через <script src>, в Node доступен через require для проверок.

   Вид: катушка стоит на ребре, ось горизонтальна и уходит вправо вглубь. Передняя щёчка
   слева, за ней намотка и задняя щёчка. Все размеры в миллиметрах настоящей катушки
   200 мм: щёчка R = 100, втулка 48, отверстие 22, полная намотка 94. */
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

  // Геометрия. K — сжатие круга щёчки в эллипс (вид под углом), W — ширина катушки
  // в проекции, T — толщина щёчки.
  const R = 100, K = 0.55, W = 74, T = 4, R_CORE = 48, R_BORE = 22, R_MAX = 94;
  // viewBox начинается с 0 0, чтобы CSS-трансформации и атрибуты считались от одной точки.
  const OX = 63, OY = 103, VB_W = 200, VB_H = 212;

  const SURFACES = ['matte', 'semigloss', 'glossy', 'silk', 'glitter', 'marble', 'wood',
    'carbon', 'transparent', 'translucent', 'dual', 'tri', 'rainbow'];
  const SHEENS = ['matte', 'semigloss', 'glossy', 'silk'];
  const BOBBINS = ['cardboard', 'black', 'clear'];
  const RAINBOW = ['#e53935', '#fb8c00', '#fdd835', '#43a047', '#1e88e5', '#8e24aa'];
  const MAKER_BOBBIN = { elegoo: 'cardboard', creality: 'cardboard', esun: 'cardboard' };
  const SIZES = { large: 176, small: 40 };
  // Чёрные пластиковые бобины с вырезами в нижней половине; верх занят наклейкой.
  const WINDOWS = [[-113, -67], [-53, -7], [-173, -127]];

  let counter = 0;

  /* ---------- числа, цвета, случайность ---------- */

  const f = (n) => Math.round(n * 100) / 100;
  const X = (x) => f(x + OX);
  const Y = (y) => f(y + OY);
  const clamp01 = (v) => Math.min(1, Math.max(0, Number.isFinite(+v) ? +v : 1));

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
    let [r, g, b] = rgb(c).map((v) => v / 255);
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

  /* ---------- контуры ---------- */

  // Полный эллипс сечения на глубине x радиуса r.
  const ellD = (x, r) => `M${X(x)} ${Y(-r)}a${f(K * r)} ${f(r)} 0 1 1 0 ${f(2 * r)}a${f(K * r)} ${f(r)} 0 1 1 0 ${f(-2 * r)}Z`;
  // Боковая поверхность цилиндра радиуса r от глубины x0 до x1.
  const bandD = (x0, x1, r) => `M${X(x0)} ${Y(-r)}H${X(x1)}a${f(K * r)} ${f(r)} 0 0 1 0 ${f(2 * r)}H${X(x0)}Z`;
  // Ребро щёчки: полумесяц между лицевой стороной xn и тыльной xf.
  const rimD = (xn, xf, r) => `M${X(xn)} ${Y(-r)}H${X(xf)}a${f(K * r)} ${f(r)} 0 0 1 0 ${f(2 * r)}H${X(xn)}a${f(K * r)} ${f(r)} 0 0 0 0 ${f(-2 * r)}Z`;
  // Силуэт всей катушки.
  const hullD = () => `M${X(-T)} ${Y(-R)}H${X(W + T)}a${f(K * R)} ${R} 0 0 1 0 ${2 * R}H${X(-T)}a${f(K * R)} ${R} 0 0 1 0 ${-2 * R}Z`;

  // Вырез в щёчке: кольцевой сектор со скруглёнными углами, углы в градусах.
  function windowD(xc, a, b, d1, d2, c) {
    const t1 = d1 * Math.PI / 180, t2 = d2 * Math.PI / 180;
    const P = (r, t) => `${X(xc + K * r * Math.cos(t))} ${Y(-r * Math.sin(t))}`;
    const arc = (r, from, to, n) => {
      let s = '';
      for (let i = 1; i <= n; i++) s += 'L' + P(r, from + (to - from) * i / n);
      return s;
    };
    const dO = c / b, dI = c / a;
    return 'M' + P(b, t1 + dO) + arc(b, t1 + dO, t2 - dO, 12)
      + 'Q' + P(b, t2) + ' ' + P(b - c, t2) + 'L' + P(a + c, t2)
      + 'Q' + P(a, t2) + ' ' + P(a, t2 - dI) + arc(a, t2 - dI, t1 + dI, 8)
      + 'Q' + P(a, t1) + ' ' + P(a + c, t1) + 'L' + P(b - c, t1)
      + 'Q' + P(b, t1) + ' ' + P(b, t1 + dO) + 'Z';
  }

  // Масштаб s вокруг точки оси на глубине cx: так намотка худеет к своей оси.
  const scaleAround = (cx, s) => `matrix(${f4(s)},0,0,${f4(s)},${f4(X(cx) * (1 - s))},${f4(Y(0) * (1 - s))})`;
  function f4(n) { return Math.round(n * 10000) / 10000; }

  const windingScale = (fill) => (R_CORE + (R_MAX - R_CORE) * fill) / R_MAX;

  /* ---------- оформление по типу ---------- */

  const BOBBIN_LOOK = {
    cardboard: { faceA: '#dcbf90', faceB: '#b58f5c', back: '#b48d5a', rim: '#94703f',
      core: '#b18a59', bore: '#4a3520', edge: 'rgba(70,45,15,.45)' },
    black: { faceA: '#3b3b41', faceB: '#151518', back: '#1c1c20', rim: '#0c0c0e',
      core: '#232326', bore: '#060607', edge: 'rgba(255,255,255,.2)' },
    clear: { faceA: '#ffffff', faceB: '#b9c3cc', back: '#c9d2da', rim: '#ffffff',
      core: '#dfe6ec', bore: '#5a646d', edge: 'rgba(40,50,60,.32)' },
  };

  // Светотень цилиндра намотки сверху вниз: [доля высоты, цвет, непрозрачность].
  const SHADE = {
    base: [[0, '#000', 0.55], [0.07, '#000', 0.28], [0.22, '#fff', 0.1], [0.4, '#000', 0], [0.62, '#000', 0.12], [0.86, '#000', 0.34], [1, '#000', 0.55]],
    matte: [[0, '#000', 0.42], [0.1, '#000', 0.18], [0.3, '#fff', 0.06], [0.5, '#000', 0.02], [0.75, '#000', 0.14], [0.92, '#000', 0.28], [1, '#000', 0.42]],
    silk: [[0, '#000', 0.62], [0.08, '#000', 0.36], [0.26, '#000', 0], [0.45, '#000', 0.08], [0.62, '#000', 0.3], [0.84, '#000', 0.5], [1, '#000', 0.66]],
  };

  // Блики по высоте: [центр в долях R, высота в долях R, непрозрачность, цвет].
  function speculars(kind, tintA, tintB) {
    switch (kind) {
      case 'glossy': return [[-0.45, 0.3, 0.3, '#fff'], [-0.45, 0.07, 0.95, '#fff'], [0.83, 0.1, 0.24, '#fff']];
      case 'semigloss': return [[-0.43, 0.36, 0.3, '#fff'], [-0.44, 0.07, 0.24, '#fff']];
      case 'matte': return [[-0.4, 0.5, 0.07, '#fff']];
      case 'silk': return [[-0.42, 0.62, 0.72, tintA], [-0.43, 0.12, 0.6, '#fff'], [0.3, 0.4, 0.34, tintB]];
      case 'transparent': return [[0, 0.7, 0.14, '#fff'], [-0.45, 0.3, 0.3, '#fff'], [-0.45, 0.06, 0.95, '#fff'], [0.8, 0.12, 0.3, '#fff']];
      case 'translucent': return [[-0.43, 0.4, 0.34, '#fff'], [-0.44, 0.08, 0.38, '#fff']];
      case 'carbon': return [[-0.42, 0.45, 0.1, '#fff']];
      default: return [];
    }
  }

  /* ---------- рисунок ---------- */

  /**
   * @param {object} o
   * @param {string|string[]} [o.colors]  цвет или список цветов нити ('#AE36C4')
   * @param {string} [o.surface]  'matte' | 'semigloss' | 'glossy' | 'silk' | 'glitter' | 'marble' |
   *   'wood' | 'carbon' | 'transparent' | 'translucent' | 'dual' | 'tri' | 'rainbow';
   *   без него берётся из o.name и o.label.material
   * @param {string} [o.sheen]  блеск нити у 'dual', 'tri', 'rainbow': 'semigloss' | 'silk' | …
   * @param {number} [o.fill=1]  остаток 0…1; 0 — голая втулка
   * @param {string} [o.bobbin]  'cardboard' | 'black' | 'clear'; по умолчанию по производителю
   * @param {{maker:string, material:string}|false} [o.label]  наклейка на щёчке
   * @param {string} [o.state='normal']  'normal' | 'finished' | 'untracked'
   * @param {'large'|'small'|number} [o.size='large']  ширина в пикселях: 176, 40 или своё число
   * @param {string} [o.name]  полное название пластика, для поверхности и подписи
   * @param {string} [o.title]  подпись для экранного диктора
   * @param {string|number} [o.seed]  зерно для блёсток и вкраплений, иначе из цвета и названия
   * @returns {string} разметка <svg>
   */
  function drawSpool(o) {
    o = o || {};
    const label = o.label && (o.label.maker || o.label.material) ? o.label : null;
    const look = lookFromName(o.name || '', o.material || (label && label.material) || '');
    const surface = SURFACES.includes(o.surface) ? o.surface : look.surface;
    const multi = surface === 'dual' || surface === 'tri' || surface === 'rainbow';
    const sheen = multi ? (SHEENS.includes(o.sheen) ? o.sheen : look.sheen) : null;
    let colors = [].concat(o.colors || o.color || []).filter(Boolean);
    if (!colors.length) colors = surface === 'rainbow' ? RAINBOW.slice() : ['#9e9e9e'];
    if (surface === 'dual' && colors.length < 2) colors.push(hueShift(colors[0], 150));
    if (surface === 'tri') while (colors.length < 3) colors.push(hueShift(colors[0], 120 * colors.length));
    if (surface === 'rainbow' && colors.length < 2) colors = RAINBOW.slice();
    const fill = o.fill == null ? 1 : clamp01(o.fill);
    const bobbin = BOBBINS.includes(o.bobbin) ? o.bobbin
      : bobbinForMaker((label && label.maker) || o.maker || o.name);
    const state = o.state === 'finished' || o.state === 'untracked' ? o.state : 'normal';
    const width = typeof o.size === 'number' ? o.size : SIZES[o.size] || SIZES.large;
    const height = f(width * VB_H / VB_W);
    const detail = width >= 100 ? 2 : width >= 60 ? 1 : 0;
    const id = o.id || 'fls' + (++counter).toString(36) + Math.floor(Math.random() * 1e6).toString(36);
    const rnd = rand(hash(o.seed != null ? o.seed : colors.join() + surface + (o.name || '')));
    const B = BOBBIN_LOOK[bobbin];
    const u = (s) => `${id}-${s}`;
    const url = (s) => `url(#${u(s)})`;
    const defs = [];
    const out = [];

    // Цвет нити и прозрачность.
    let base = colors[0];
    if (surface === 'carbon') base = mix(base, '#1b1b1d', 0.72);
    if (surface === 'wood') base = mix(base, '#9a6a3a', 0.3);
    if ((surface === 'transparent' || surface === 'translucent') && lum(base) > 0.75) base = mix(base, '#b8c7d3', 0.35);
    const alpha = surface === 'transparent' ? 0.4 : surface === 'translucent' ? 0.74 : 1;
    const light = lum(base) > 0.6;
    const finish = multi ? sheen : surface;
    const kind = ['matte', 'marble', 'wood'].includes(finish) ? 'matte'
      : finish === 'glitter' ? 'semigloss' : finish;

    // Заливка намотки сбоку и спереди.
    let bandFill = base, faceFill = base;
    if (multi) {
      const cs = surface === 'rainbow' ? colors : colors.slice(0, surface === 'dual' ? 2 : 3);
      const stops = (list, hard) => list.map((c, i) => {
        if (!hard) return `<stop offset="${f(i / (list.length - 1))}" stop-color="${c}"/>`;
        const a = i / list.length, b = (i + 1) / list.length, soft = 0.06;
        return `<stop offset="${f(i ? a + soft : 0)}" stop-color="${c}"/><stop offset="${f(i < list.length - 1 ? b - soft : 1)}" stop-color="${c}"/>`;
      }).join('');
      if (surface === 'rainbow') {
        defs.push(`<linearGradient id="${u('mb')}" gradientUnits="userSpaceOnUse" x1="${X(20)}" y1="0" x2="${X(W + K * R_MAX)}" y2="0">${stops(cs.concat(cs[0]))}</linearGradient>`);
        defs.push(`<radialGradient id="${u('mf')}" gradientUnits="userSpaceOnUse" cx="${X(0)}" cy="${Y(0)}" r="${R_MAX}" gradientTransform="translate(${X(0)} ${Y(0)}) scale(${K} 1) translate(${-X(0)} ${-Y(0)})">`
          + cs.map((c, i) => `<stop offset="${f(R_CORE / R_MAX + (1 - R_CORE / R_MAX) * i / (cs.length - 1))}" stop-color="${c}"/>`).join('') + '</radialGradient>');
      } else {
        defs.push(`<linearGradient id="${u('mb')}" gradientUnits="userSpaceOnUse" x1="${X(48)}" y1="${Y(-70)}" x2="${X(112)}" y2="${Y(70)}">${stops(cs, true)}</linearGradient>`);
        defs.push(`<linearGradient id="${u('mf')}" gradientUnits="userSpaceOnUse" x1="${X(-40)}" y1="${Y(-70)}" x2="${X(40)}" y2="${Y(70)}">${stops(cs, true)}</linearGradient>`);
      }
      bandFill = url('mb');
      faceFill = url('mf');
    }

    // Светотень и блики.
    const shade = SHADE[kind === 'matte' || kind === 'carbon' ? 'matte' : kind === 'silk' ? 'silk' : 'base'];
    const dim = light ? 0.78 : 1;
    defs.push(`<linearGradient id="${u('sh')}" x1="0" y1="0" x2="0" y2="1">`
      + shade.map(([o2, c, a]) => `<stop offset="${o2}" stop-color="${c}" stop-opacity="${f(c === '#000' ? a * dim : a)}"/>`).join('') + '</linearGradient>');
    defs.push(`<linearGradient id="${u('ao')}" gradientUnits="userSpaceOnUse" x1="${X(30)}" y1="0" x2="${X(W + K * R_MAX)}" y2="0">`
      + `<stop offset="0" stop-opacity=".34"/><stop offset=".28" stop-opacity="0"/><stop offset=".62" stop-opacity="0"/><stop offset="1" stop-opacity=".3"/></linearGradient>`);
    defs.push(`<radialGradient id="${u('fs')}" cx=".38" cy=".3" r=".8"><stop offset="0" stop-color="#fff" stop-opacity=".14"/><stop offset=".6" stop-opacity="0"/><stop offset="1" stop-opacity=".3"/></radialGradient>`);
    const tintA = mix(hueShift(base, 16), '#fff', 0.55), tintB = mix(hueShift(base, -20), '#fff', 0.3);
    const specs = speculars(kind, tintA, tintB).map(([yc, h, a, c], i) => {
      defs.push(`<linearGradient id="${u('sp' + i)}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c}" stop-opacity="0"/><stop offset=".5" stop-color="${c}" stop-opacity="${a}"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></linearGradient>`);
      return `<rect x="${X(-W)}" y="${Y((yc - h / 2) * R_MAX)}" width="${f(2 * W + K * R_MAX + 2)}" height="${f(h * R_MAX)}" fill="${url('sp' + i)}"/>`;
    }).join('');

    // Витки: правые половинки сечений через равный шаг.
    const step = [7, 3.4, 2.4][detail];
    let strands = '';
    for (let x = -W; x <= W + 0.01; x += step) strands += `M${X(x)} ${Y(-R_MAX)}a${f(K * R_MAX)} ${R_MAX} 0 0 1 0 ${2 * R_MAX}`;
    let rings = '';
    for (let r = R_CORE + step; r < R_MAX - 0.5; r += step) rings += ellD(0, r);
    const sw = [0.9, 0.7, 0.55][detail];
    const transparentLike = surface === 'transparent' || surface === 'translucent';
    const dark = { glossy: 0.26, semigloss: 0.22, matte: 0.13, silk: 0.12, carbon: 0.2, transparent: 0.16, translucent: 0.18 }[kind] || 0.18;
    const shine = { glossy: 0.16, semigloss: 0.08, silk: 0.1, transparent: 0.32, translucent: 0.14 }[kind] || 0;
    defs.push(`<path id="${u('st')}" d="${strands}" fill="none"/>`);
    const strandMarks = `<use href="#${u('st')}" stroke="#000" stroke-opacity="${f(dark * (detail ? 1 : 0.7))}" stroke-width="${sw}"/>`
      + (shine ? `<use href="#${u('st')}" x="${f(step * 0.38)}" stroke="#fff" stroke-opacity="${shine}" stroke-width="${f(sw * 0.8)}"/>` : '');

    // Фактура: зерно, блёстки, вкрапления, волокна.
    // Зерно — шум с мягкими светлыми и более заметными тёмными точками. Матовая нить
    // получает мелкое ровное зерно, а не искры: искры — признак блёсток.
    const grainOpacity = { matte: 0.24, marble: 0.22, wood: 0.3, carbon: 0.35, translucent: 0.14 }[surface] || 0;
    const grainFilter = (name, freq, wk, bk) => defs.push(`<filter id="${u(name)}" x="0" y="0" width="1" height="1"><feTurbulence type="fractalNoise" baseFrequency="${freq}" numOctaves="2" seed="${Math.floor(rnd() * 99)}" result="n"/>`
      + `<feColorMatrix in="n" type="matrix" values="0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 ${wk} 0 0 0 ${f(-wk * 0.54)}" result="w"/>`
      + `<feColorMatrix in="n" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 ${-bk} 0 0 0 ${f(bk * 0.5)}" result="b"/>`
      + `<feMerge><feMergeNode in="w"/><feMergeNode in="b"/></feMerge></filter>`);
    // Частота шума привязана к пикселям: около половины периода на пиксель, иначе зерно
    // мельче пикселя и мерцает искрами.
    const perPx = width / VB_W;
    if (detail && grainOpacity) grainFilter('gr', f(0.5 * perPx), 0.5, 2.2);
    if (detail && bobbin === 'cardboard') grainFilter('gc', f(0.32 * perPx), 1, 1.6);
    const grainRect = (x0, y0, w, h, op, name) => `<rect x="${X(x0)}" y="${Y(y0)}" width="${f(w)}" height="${f(h)}" filter="${url(name || 'gr')}" opacity="${op}"/>`;
    let texture = '';
    if (detail && grainOpacity) texture += grainRect(-W, -R_MAX, 2 * W + K * R_MAX, 2 * R_MAX, grainOpacity);
    const inBand = () => {
      const y = (rnd() * 2 - 1) * R_MAX;
      const x = 22 + rnd() * (W - 22 + K * R_MAX * Math.sqrt(1 - (y / R_MAX) ** 2));
      return [x, y];
    };
    const scaleDot = [2.4, 1.4, 1][detail];
    if (surface === 'glitter') {
      const n = [14, 60, 120][detail];
      for (let i = 0; i < n; i++) {
        const [x, y] = inBand();
        const c = rnd() < 0.72 ? '#fff' : mix(hueShift(base, rnd() * 80 - 40), '#fff', 0.55);
        texture += `<circle cx="${X(x)}" cy="${Y(y)}" r="${f((0.35 + rnd() * 0.95) * scaleDot)}" fill="${c}" opacity="${f(0.4 + rnd() * 0.6)}"/>`;
      }
      if (detail === 2) {
        for (let i = 0; i < 3; i++) {
          const x = 62 + rnd() * 50, y = (-0.5 + rnd() * 0.25) * R_MAX, s = 2.6 + rnd() * 2;
          texture += `<path d="M${X(x)} ${Y(y - s)}Q${X(x)} ${Y(y)} ${X(x + s * 0.55)} ${Y(y)}Q${X(x)} ${Y(y)} ${X(x)} ${Y(y + s)}Q${X(x)} ${Y(y)} ${X(x - s * 0.55)} ${Y(y)}Q${X(x)} ${Y(y)} ${X(x)} ${Y(y - s)}Z" fill="#fff" opacity=".9"/>`;
        }
      }
    }
    if (surface === 'marble') {
      const n = [10, 45, 90][detail];
      for (let i = 0; i < n; i++) {
        const [x, y] = inBand();
        const lightFleck = rnd() < 0.72;
        texture += `<ellipse cx="${X(x)}" cy="${Y(y)}" rx="${f((0.5 + rnd()) * scaleDot)}" ry="${f((1.2 + rnd() * 2.4) * scaleDot)}" transform="rotate(${f(rnd() * 60 - 30)} ${X(x)} ${Y(y)})" fill="${lightFleck ? mix(base, '#fff', 0.8) : mix(base, '#000', 0.55)}" opacity="${f(lightFleck ? 0.5 + rnd() * 0.4 : 0.3 + rnd() * 0.2)}"/>`;
      }
    }
    if (surface === 'wood' || surface === 'carbon') {
      const n = surface === 'wood' ? [8, 50, 100][detail] : [14, 90, 180][detail];
      const col = surface === 'wood' ? mix(base, '#3b2412', 0.6) : '#a4a4a8';
      let d = '';
      for (let i = 0; i < n; i++) {
        const [x, y] = inBand();
        const len = (surface === 'wood' ? 1.5 + rnd() * 4.5 : 1.5 + rnd() * 3) * scaleDot;
        const ang = surface === 'wood' ? Math.PI / 2 + (rnd() - 0.5) * 1.4 : rnd() * Math.PI;
        d += `M${X(x)} ${Y(y)}l${f(Math.cos(ang) * len)} ${f(Math.sin(ang) * len)}`;
      }
      texture += `<path d="${d}" stroke="${col}" stroke-width="${f((surface === 'wood' ? 0.7 : 0.45) * scaleDot)}" stroke-linecap="round" opacity="${surface === 'wood' ? 0.45 : 0.32}"/>`;
    }

    /* Сборка: сзади наперёд. */

    // Тень на столе.
    if (detail) {
      defs.push(`<radialGradient id="${u('gs')}"><stop offset="0" stop-opacity=".32"/><stop offset="1" stop-opacity="0"/></radialGradient>`);
      out.push(`<ellipse cx="${X(W / 2)}" cy="${Y(R + 2)}" rx="${100}" ry="6" fill="${url('gs')}"/>`);
    }

    // Задняя щёчка: видна её внутренняя сторона.
    const windows = bobbin === 'black' ? WINDOWS.map(([a, b]) => windowD(W, 56, 88, a, b, 6)).join('') : '';
    const clear = bobbin === 'clear';
    defs.push(`<linearGradient id="${u('fa')}" x1="0" y1="0" x2=".8" y2="1"><stop offset="0" stop-color="${B.faceA}"/><stop offset="1" stop-color="${B.faceB}"/></linearGradient>`);
    defs.push(`<radialGradient id="${u('bk')}" cx=".5" cy=".5" r=".55"><stop offset=".3" stop-opacity=".45"/><stop offset="1" stop-opacity="0"/></radialGradient>`);
    out.push(`<path d="${rimD(W, W + T, R)}" fill="${B.rim}" ${clear ? 'fill-opacity=".22"' : ''} stroke="${B.edge}" stroke-width=".7"/>`);
    out.push(`<path d="${ellD(W, R)}${windows}" fill-rule="evenodd" fill="${clear ? B.back : mix(B.back, '#000', 0.12)}" ${clear ? 'fill-opacity=".14"' : ''} stroke="${B.edge}" stroke-width=".7"/>`);
    if (!clear) out.push(`<path d="${ellD(W, R)}${windows}" fill-rule="evenodd" fill="${url('bk')}"/>`);

    // Втулка.
    const coreAlpha = clear ? ' fill-opacity=".3"' : '';
    out.push(`<path d="${bandD(0, W, R_CORE)}" fill="${B.core}"${coreAlpha}/>`);
    out.push(`<path d="${bandD(0, W, R_CORE)}" fill="${url('sh')}" opacity="${clear ? 0.4 : 0.8}" stroke="${B.edge}" stroke-width=".6"/>`);

    // Намотка сбоку. Обрезана плоскостью передней щёчки, масштаб — вокруг оси у задней.
    const s = windingScale(fill);
    const on = fill > 0.001 ? 1 : 0;
    const wind = (cx, inner) => `<g class="fl-wind" data-fl-axis="${cx}" transform="${scaleAround(cx, s)}" style="transform:${scaleAround(cx, s)};opacity:${on}">${inner}</g>`;
    defs.push(`<clipPath id="${u('cut')}"><rect x="${X(0)}" y="0" width="${VB_W}" height="${VB_H}"/></clipPath>`);
    defs.push(`<clipPath id="${u('bc')}"><path d="${bandD(-W, W, R_MAX)}"/></clipPath>`);
    const band = bandD(-W, W, R_MAX);
    out.push(`<g clip-path="${url('cut')}">` + wind(W,
      `<path d="${band}" fill="${bandFill}" fill-opacity="${alpha}"/>`
      + `<path d="${band}" fill="${url('sh')}"/>`
      + `<path d="${band}" fill="${url('ao')}"/>`
      + `<g clip-path="${url('bc')}">${texture}</g>`
      + strandMarks
      + `<g clip-path="${url('bc')}"><g class="fl-sheen">${specs}</g></g>`
      + `<path d="${band}" fill="none" stroke="#000" stroke-opacity="${transparentLike ? 0.22 : 0.3}" stroke-width=".8"/>`) + '</g>');

    // Торец намотки и втулки виден сквозь прозрачную щёчку и вырезы.
    if (bobbin !== 'cardboard') {
      out.push(wind(0,
        `<path d="${ellD(0, R_MAX)}" fill="${faceFill}" fill-opacity="${alpha}"/>`
        + `<path d="${ellD(0, R_MAX)}" fill="${url('fs')}"/>`
        + `<path d="${rings}" fill="none" stroke="#000" stroke-opacity="${f(dark * 0.8)}" stroke-width="${sw}"/>`
        + (shine ? `<path d="${rings}" fill="none" stroke="#fff" stroke-opacity="${f(shine * 0.8)}" stroke-width="${f(sw * 0.7)}" transform="translate(-.6 -.6)"/>` : '')
        + `<path d="${ellD(0, R_MAX)}" fill="none" stroke="#000" stroke-opacity=".28" stroke-width=".8"/>`));
      out.push(`<path d="${ellD(0, R_CORE)}${ellD(0, R_BORE)}" fill-rule="evenodd" fill="${B.core}"${coreAlpha} stroke="${B.edge}" stroke-width=".6"/>`);
    }

    // Отверстие втулки: видна дальняя стенка трубы.
    defs.push(`<linearGradient id="${u('bo')}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="${B.bore}"/><stop offset="1" stop-color="${mix(B.bore, B.core, 0.55)}"/></linearGradient>`);
    out.push(`<path d="${ellD(-T, R_BORE)}" fill="${url('bo')}" ${clear ? 'fill-opacity=".55"' : ''}/>`);

    // Передняя щёчка: ребро, лицевая сторона, фактура, наклейка.
    const frontWindows = bobbin === 'black' ? WINDOWS.map(([a, b]) => windowD(-T, 56, 88, a, b, 6)).join('') : '';
    const frontD = ellD(-T, R) + ellD(-T, R_BORE) + frontWindows;
    out.push(`<path d="${rimD(-T, 0, R)}" fill="${B.rim}" ${clear ? 'fill-opacity=".3"' : ''} stroke="${B.edge}" stroke-width=".7"/>`);
    out.push(`<path d="${frontD}" fill-rule="evenodd" fill="${url('fa')}" ${clear ? 'fill-opacity=".16"' : ''}/>`);
    defs.push(`<clipPath id="${u('fc')}"><path d="${frontD}" clip-rule="evenodd"/></clipPath>`);
    const flat = `translate(${X(-T)} ${Y(0)}) scale(${K} 1)`; // плоскость передней щёчки
    let face = '';
    if (bobbin === 'cardboard') {
      if (detail) face += grainRect(-T - K * R, -R, 2 * K * R, 2 * R, 0.24, 'gc');
      let d1 = '', d2 = '';
      const n = [0, 40, 80][detail];
      for (let i = 0; i < n; i++) {
        const r = 28 + rnd() * 68, t = rnd() * Math.PI * 2, len = 3 + rnd() * 6, a = rnd() * Math.PI;
        const x = r * Math.cos(t), y = r * Math.sin(t);
        const seg = `M${f(x)} ${f(y)}q${f(Math.cos(a) * len / 2 + rnd() * 1.5)} ${f(Math.sin(a) * len / 2 - rnd() * 1.5)} ${f(Math.cos(a) * len)} ${f(Math.sin(a) * len)}`;
        if (i % 2) d1 += seg; else d2 += seg;
      }
      if (n) face += `<g transform="${flat}" fill="none" stroke-width=".7" stroke-linecap="round"><path d="${d1}" stroke="#7a5428" stroke-opacity=".28"/><path d="${d2}" stroke="#f6e3bd" stroke-opacity=".35"/></g>`;
      face += `<g transform="${flat}" fill="none"><circle r="34" stroke="#6b4a22" stroke-opacity=".28" stroke-width="1.2"/><circle r="91" stroke="#6b4a22" stroke-opacity=".16" stroke-width="1"/></g>`;
    } else if (bobbin === 'black') {
      face += `<g transform="${flat}" fill="none"><circle r="34" stroke="#000" stroke-opacity=".5" stroke-width="1.4"/><circle r="35.4" stroke="#fff" stroke-opacity=".08" stroke-width="1"/>`
        + `<path d="M${f(97 * Math.cos(2.0))} ${f(-97 * Math.sin(2.0))}A97 97 0 0 0 ${f(97 * Math.cos(3.6))} ${f(-97 * Math.sin(3.6))}" stroke="#fff" stroke-opacity=".16" stroke-width="2" stroke-linecap="round"/></g>`;
    } else {
      face += `<g transform="${flat}" fill="none" stroke-linecap="round"><circle r="34" stroke="#fff" stroke-opacity=".5" stroke-width="1.2"/><circle r="34" stroke="#000" stroke-opacity=".12" stroke-width="2.6"/>`
        + `<path d="M${f(90 * Math.cos(1.85))} ${f(-90 * Math.sin(1.85))}A90 90 0 0 0 ${f(90 * Math.cos(2.9))} ${f(-90 * Math.sin(2.9))}" stroke="#fff" stroke-opacity=".7" stroke-width="3"/>`
        + `<path d="M${f(90 * Math.cos(-0.9))} ${f(-90 * Math.sin(-0.9))}A90 90 0 0 0 ${f(90 * Math.cos(-0.3))} ${f(-90 * Math.sin(-0.3))}" stroke="#fff" stroke-opacity=".35" stroke-width="2"/></g>`;
    }
    out.push(`<g clip-path="${url('fc')}">${face}</g>`);
    out.push(`<path d="${frontD}" fill="none" stroke="${B.edge}" stroke-width="${clear ? 0.9 : 0.8}"/>`);
    if (clear) out.push(`<path d="${ellD(-T, R - 1.2)}" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width=".8"/>`);
    if (bobbin === 'black') out.push(`<path d="${frontWindows}" fill="none" stroke="#fff" stroke-opacity=".14" stroke-width=".8"/>`);

    if (label && detail === 2) {
      const maker = esc(label.maker || ''), material = esc(label.material || '');
      const fit = (text, size, max) => (text.length * size * 0.6 > max ? ` textLength="${max}" lengthAdjust="spacingAndGlyphs"` : '');
      if (multi) defs.push(`<linearGradient id="${u('lb')}">` + colors.map((c, i) => `<stop offset="${f(i / (colors.length - 1))}" stop-color="${c}"/>`).join('') + '</linearGradient>');
      defs.push(`<clipPath id="${u('lc')}"><rect x="-44" y="-86" width="88" height="42" rx="5"/></clipPath>`);
      out.push(`<g transform="${flat}" font-family="'Segoe UI Variable Text','Segoe UI',system-ui,sans-serif" text-anchor="middle">`
        + `<g clip-path="${url('lc')}"><rect x="-44" y="-86" width="88" height="42" fill="#f7f6f2"/><rect x="-44" y="-49" width="88" height="5" fill="${multi ? url('lb') : colors[0]}"/></g>`
        + `<rect x="-44" y="-86" width="88" height="42" rx="5" fill="none" stroke="#000" stroke-opacity=".18" stroke-width=".8"/>`
        + (maker ? `<text x="0" y="${material ? -67 : -61}" font-size="18" font-weight="600" fill="#202124"${fit(label.maker || '', 18, 80)}>${maker}</text>` : '')
        + (material ? `<text x="0" y="${maker ? -53.5 : -61}" font-size="13.5" fill="#3c4043"${fit(label.material || '', 13.5, 80)}>${material}</text>` : '')
        + '</g>');
    }

    // Состояние.
    let body = out.join('');
    if (state === 'finished') {
      defs.push(`<filter id="${u('gy')}"><feColorMatrix type="saturate" values="0"/></filter>`);
      body = `<g filter="${url('gy')}" opacity=".42">${body}</g>`;
    } else if (state === 'untracked') {
      defs.push(`<filter id="${u('gy')}"><feColorMatrix type="saturate" values=".2"/></filter>`);
      defs.push(`<pattern id="${u('ht')}" width="${detail ? 9 : 14}" height="${detail ? 9 : 14}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="${detail ? 3 : 5}" height="${detail ? 9 : 14}" fill="#7d7d86" fill-opacity=".78"/></pattern>`);
      body = `<g filter="${url('gy')}" opacity=".85">${body}</g><path d="${hullD()}" fill="${url('ht')}"/>`;
    }

    const title = o.title || [o.name || [label && label.maker, label && label.material].filter(Boolean).join(' '),
      state === 'finished' ? 'закончилась' : state === 'untracked' ? 'не учитывается' : `осталось ${Math.round(fill * 100)} %`]
      .filter(Boolean).join(', ');
    return `<svg class="fl-spool" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${VB_W} ${VB_H}" width="${width}" height="${height}" role="img" aria-label="${esc(title)}" data-fill="${fill}" data-surface="${surface}" data-bobbin="${bobbin}">`
      + `<defs>${defs.join('')}</defs>${body}</svg>`;
  }

  /** Меняет остаток у вставленного рисунка. Анимируются только transform и opacity. */
  function updateSpoolFill(svg, fill) {
    fill = clamp01(fill);
    const s = windingScale(fill);
    svg.querySelectorAll('[data-fl-axis]').forEach((el) => {
      const m = scaleAround(+el.getAttribute('data-fl-axis'), s);
      el.setAttribute('transform', m);
      el.style.transform = m;
      el.style.opacity = fill > 0.001 ? '1' : '0';
    });
    svg.setAttribute('data-fill', String(fill));
  }

  const EASE = 'cubic-bezier(.22,1,.36,1)';
  const SPOOL_CSS = `
.fl-spool{display:block;overflow:visible;transform-origin:45% 55%;transition:transform 180ms ${EASE}}
.fl-hover:hover .fl-spool{transform:perspective(700px) rotateY(-16deg) rotate(-2deg)}
.fl-wind{transition:transform 600ms ${EASE},opacity 240ms ${EASE}}
.fl-sheen{transition:transform 240ms ${EASE}}
.fl-hover:hover .fl-sheen{transform:translateY(7px)}
@media (prefers-reduced-motion:reduce){
  .fl-spool,.fl-wind,.fl-sheen{transition:none}
  .fl-hover:hover .fl-spool,.fl-hover:hover .fl-sheen{transform:none}
}`;

  return { drawSpool, updateSpoolFill, lookFromName, surfaceFromName, bobbinForMaker,
    SPOOL_CSS, SURFACES, BOBBINS };
});
