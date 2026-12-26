// runs inside each test iframe and posts its findings to the harness page
addEventListener('load', async () => {
  await document.fonts.ready;
  const W = innerWidth, H = innerHeight, mayScroll = W <= 1050 || H <= 600;
  const pages = [...document.querySelectorAll('.page')];
  const deck = pages.length > 1 && typeof go === 'function';
  const problems = [];
  let band = 0;

  const rgba = c => {
    const m = (c.match(/[\d.]+/g) || []).map(Number);
    return m.length < 3 || !c.startsWith('rgb') ? null : [m[0], m[1], m[2], m[3] ?? 1];
  };
  const lum = c => c.slice(0, 3).map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
    .reduce((s, v, i) => s + v * [.2126, .7152, .0722][i], 0);
  const over = (a, b) => [0, 1, 2].map(i => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  // null when a gradient or image is behind the text: its color can't be computed here
  const contrast = el => {
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.backgroundImage !== 'none') return null;
      const c = rgba(s.backgroundColor);
      if (!c) return null;
      if (c[3] > 0) layers.push(c);
      if (c[3] === 1) break;
    }
    const bg = layers.reduceRight((b, l) => over(l, b), [255, 255, 255, 1]);
    const fg = rgba(getComputedStyle(el).color);
    if (!fg) return null;
    const [x, y] = [lum(over(fg, bg)), lum(bg)].sort((a, b) => b - a);
    return (x + .05) / (y + .05);
  };
  const painted = e => {
    if (e.tagName === 'svg') return true;
    const s = getComputedStyle(e), c = rgba(s.backgroundColor);
    return (c && c[3] > .02) || ['Top', 'Right', 'Bottom', 'Left'].filter(d => parseFloat(s[`border${d}Width`]) > 0).length > 1;
  };
  const block = e => {
    while (e.parentElement && getComputedStyle(e).display === 'inline' && !e.closest('svg')) e = e.parentElement;
    return e;
  };

  for (let p = 0; p < (deck ? pages.length : 1); p++) {
    if (deck) { go(p); await new Promise(r => setTimeout(r, 50)); }
    const seen = new Set();
    const bad = (el, what) => {
      const text = el.textContent.trim().replace(/\s+/g, ' ').slice(0, 32);
      if (!seen.has(text + what)) { seen.add(text + what); problems.push((deck ? `page ${p + 1}: ` : '') + `"${text}" ${what}`); }
    };
    const root = document.documentElement;
    if (root.scrollWidth > W + 1) problems.push(`page is ${root.scrollWidth - W}px too wide`);
    if (!mayScroll && root.scrollHeight > H + 1) problems.push(`page is ${root.scrollHeight - H}px too tall`);

    const lines = [];
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) {
      const node = walk.currentNode, el = node.parentElement;
      if (!node.data.trim() || el.closest('script,style') || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const svg = el.closest('svg');
      const px = parseFloat(getComputedStyle(el).fontSize) * (svg && el.getScreenCTM ? Math.hypot(el.getScreenCTM().a, el.getScreenCTM().b) : 1);
      for (const r of range.getClientRects()) {
        if (r.width < 2 || r.height < 2) continue;
        // line boxes are taller than the letters, so trim them before comparing
        lines.push({ el, block: block(el), l: r.left, r: r.right, t: r.top + r.height * .2, b: r.bottom - r.height * .15 });
      }
      if (px < 9) bad(el, `is only ${px.toFixed(1)}px`);
      const c = svg ? null : contrast(el);
      if (c !== null && c < 3) bad(el, `has contrast ${c.toFixed(1)}`);
    }

    const boxes = [...document.body.querySelectorAll('*')].filter(e => !e.closest('[data-fit-skip]') && (e.tagName === 'svg' || !e.closest('svg'))
      && getComputedStyle(e).display !== 'inline' && e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && painted(e))
      .map(e => ({ e, q: e.getBoundingClientRect() })).filter(({ q }) => q.width > 8 && q.height > 8);
    // a border on one side is a divider line, not a box
    const rules = [...document.body.querySelectorAll('*')].filter(e => !e.closest('svg,[data-fit-skip]')
      && e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !painted(e)).flatMap(e => {
      const s = getComputedStyle(e), q = e.getBoundingClientRect();
      const line = { Top: [q.left, q.right, q.top, q.top], Bottom: [q.left, q.right, q.bottom, q.bottom],
        Left: [q.left, q.left, q.top, q.bottom], Right: [q.right, q.right, q.top, q.bottom] };
      return Object.keys(line).filter(d => parseFloat(s[`border${d}Width`]) > 0).map(d => line[d]);
    });
    for (const a of lines) {
      if (a.r > W + 1 || a.l < -1 || (!mayScroll && (a.b > H || a.t < 0))) bad(a.el, 'is past the screen edge');
      if (a.el.closest('[data-fit-skip]')) continue;
      if (rules.some(([l, r, t, b]) => a.l < r - 1 && a.r > l + 1 && a.t < b - 1 && a.b > t + 1)) bad(a.el, 'crosses a divider line');
      for (const { e, q } of boxes) {
        if (e.contains(a.el)) {
          const out = Math.max(a.b - q.bottom, q.top - a.t, a.r - q.right, q.left - a.l);
          if (out > 1) bad(a.el, `sticks ${Math.round(out)}px out of its box`);
        } else if (Math.min(a.r, q.right) - Math.max(a.l, q.left) > 2 && Math.min(a.b, q.bottom) - Math.max(a.t, q.top) > 1) {
          bad(a.el, 'runs into another box');
        }
      }
    }
    lines.sort((a, b) => a.t - b.t);
    lines.forEach((a, i) => {
      for (let j = i + 1; j < lines.length && lines[j].t < a.b - 1; j++) {
        const b = lines[j];
        if (a.block !== b.block && !a.el.closest('[data-fit-skip]') && !b.el.closest('[data-fit-skip]')
          && Math.min(a.r, b.r) - Math.max(a.l, b.l) > 1) bad(a.el, `overlaps "${b.el.textContent.trim().slice(0, 24)}"`);
      }
    });
    let end = 0;
    for (const a of lines) { band = Math.max(band, a.t - end); end = Math.max(end, a.b); }
    if (!mayScroll) band = Math.max(band, H - end);
    if (!lines.length) problems.push('no visible text');
  }
  parent.postMessage({ fit: `${W}x${H}`, problems, band: Math.round(band / H * 100) }, '*');
});
