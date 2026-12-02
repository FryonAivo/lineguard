/* Lineguard C2 mock-up: plays back data/timeline.json produced by sim/simulate.py */
(async function () {
  // --- boot screen: steps tick off as the real data arrives; skippable; leaves when map + data are ready
  const BOOT_T0 = performance.now();
  // The boot screen only plays on a fresh open, not when switching fields of operation.
  let skipBoot = false; try { skipBoot = sessionStorage.getItem('lg-skipboot') === '1'; sessionStorage.removeItem('lg-skipboot'); } catch (e) { /* ignore */ }
  if (skipBoot) document.getElementById('boot')?.remove();
  const bootEl = document.getElementById('boot');
  let bootN = 0;
  const bootStep = (k, v) => {
    const li = bootEl && bootEl.querySelector(`li[data-k="${k}"]`); if (!li || li.classList.contains('ok')) return;
    li.classList.add('ok'); li.querySelector('.v').textContent = v;
    bootN += 1; bootEl.querySelector('.b-bar span').style.width = `${Math.round((bootN / 6) * 100)}%`;
  };
  const bootHold = new URLSearchParams(location.search).get('boot') === 'hold'; // ?boot=hold keeps it up until clicked
  const bootDone = () => {
    if (!bootEl || bootEl.classList.contains('out') || bootHold) return;
    const wait = Math.max(0, 1400 - (performance.now() - BOOT_T0), typedAt - performance.now());
    setTimeout(() => { bootEl.classList.add('out'); setTimeout(() => bootEl.remove(), 850); }, wait);
  };
  // Typed wordmark: LINEGUARD typed like a shell command, with the odd mistyped key that gets
  // backspaced and letters that glitch for a frame. Seeded, ~1.3 s, so it never slows startup.
  let typedAt = performance.now() + 1500;
  if (bootEl) {
    const out = bootEl.querySelector('.b-typed');
    const WORD = 'LINEGUARD', GLY = '#%&$@!?/\\<>[]{}=+*01';
    let seed = Date.now() % 2147483647 || 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const ops = [];
    [...WORD].forEach((ch, i) => {
      if (i > 0 && rnd() < 0.28) { ops.push(['type', GLY[Math.floor(rnd() * GLY.length)], 70]); ops.push(['wait', '', 90]); ops.push(['back', '', 60]); }
      ops.push(['type', ch, 55 + rnd() * 60]);
      if (i > 1 && rnd() < 0.3) ops.push(['glitch', '', 70]);
    });
    ops.push(['done', '', 0]);
    let text = '', k = 0;
    const render_ = (g) => { out.textContent = g || text; };
    const step = () => {
      if (!document.getElementById('boot') || k >= ops.length) return;
      const [op, ch, dt] = ops[k++];
      if (op === 'type') text += ch;
      if (op === 'back') text = text.slice(0, -1);
      if (op === 'glitch' && text.length > 1) {
        const j = Math.floor(rnd() * text.length), g = text.slice(0, j) + GLY[Math.floor(rnd() * GLY.length)] + text.slice(j + 1);
        render_(g); out.classList.add('glitch'); setTimeout(() => { out.classList.remove('glitch'); render_(); }, 55);
      } else render_();
      if (op === 'done') { bootEl.querySelector('.b-mark').classList.add('typed'); typedAt = performance.now() + 250; return; }
      setTimeout(step, dt);
    };
    typedAt = performance.now() + ops.reduce((a, o) => a + o[2], 0) + 400;
    setTimeout(step, 250);
  }

  // Black-and-white globe behind the boot screen: tilted wireframe sphere, rotating, with satellites on inclined orbits.
  if (bootEl) {
    const cv = document.getElementById('b-globe');
    const g = cv.getContext('2d');
    const TILT = 23.5 * Math.PI / 180;
    const SATS = [
      { inc: 63, raan: 20, r: 1.32, period: 7.5, ph: 0.0, name: 'S1' },
      { inc: 98, raan: 110, r: 1.22, period: 6.0, ph: 2.1, name: 'S2' },
      { inc: 56, raan: 230, r: 1.55, period: 11.0, ph: 4.0, name: 'GAL' },
      { inc: 56, raan: 350, r: 1.55, period: 11.0, ph: 1.0, name: 'GAL' },
      { inc: 98, raan: 300, r: 1.27, period: 6.6, ph: 5.2, name: 'S3' },
    ];
    let seed = 3; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const dots = Array.from({ length: 420 }, () => [Math.asin(2 * rnd() - 1), rnd() * 2 * Math.PI]);
    const t0g = performance.now();
    const draw = (now) => {
      if (!document.getElementById('boot')) return;
      const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
      if (cv.width !== Math.round(W * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
      g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
      const R = Math.min(W, H) * 0.3, cx = W / 2, cy = H / 2, t = (now - t0g) / 1000, rot = t * 0.25;
      // project a point (lat, lon) or 3D vector into screen space with spin + axial tilt; z > 0 faces the viewer
      const proj = (x, y, z) => {
        const x1 = x * Math.cos(rot) + z * Math.sin(rot), z1 = -x * Math.sin(rot) + z * Math.cos(rot);
        const y2 = y * Math.cos(TILT) - z1 * Math.sin(TILT), z2 = y * Math.sin(TILT) + z1 * Math.cos(TILT);
        const x3 = x1 * Math.cos(TILT * 0.6) - y2 * Math.sin(TILT * 0.6), y3 = x1 * Math.sin(TILT * 0.6) + y2 * Math.cos(TILT * 0.6);
        return [cx + x3 * R, cy - y3 * R, z2];
      };
      const ll = (la, lo, r = 1) => proj(r * Math.cos(la) * Math.sin(lo), r * Math.sin(la), r * Math.cos(la) * Math.cos(lo));
      // halo
      const hg = g.createRadialGradient(cx, cy, R * 0.85, cx, cy, R * 1.35);
      hg.addColorStop(0, 'rgba(255,255,255,0.10)'); hg.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = hg; g.beginPath(); g.arc(cx, cy, R * 1.35, 0, 7); g.fill();
      g.fillStyle = 'rgba(0,0,0,0.7)'; g.beginPath(); g.arc(cx, cy, R, 0, 7); g.fill();
      // graticule: back side faint, front side brighter
      // batch every segment into one front path and one back path: two strokes per pass instead of ~1500
      let front, back;
      const line = (pts) => {
        for (let i = 1; i < pts.length; i++) {
          const [x0, y0, z0] = pts[i - 1], [x1, y1, z1] = pts[i];
          const p = (z0 + z1) / 2 > 0 ? front : back;
          p.moveTo(x0, y0); p.lineTo(x1, y1);
        }
      };
      const flush = (w) => { g.lineWidth = w; g.strokeStyle = 'rgba(255,255,255,0.08)'; g.stroke(back); g.strokeStyle = 'rgba(255,255,255,0.45)'; g.stroke(front); };
      front = new Path2D(); back = new Path2D();
      for (let la = -75; la <= 75; la += 15) line(Array.from({ length: 73 }, (_, i) => ll(la * Math.PI / 180, (i * 5) * Math.PI / 180)));
      for (let lo = 0; lo < 360; lo += 20) line(Array.from({ length: 37 }, (_, i) => ll((-90 + i * 5) * Math.PI / 180, lo * Math.PI / 180)));
      flush(0.8);
      front = new Path2D(); back = new Path2D();
      line(Array.from({ length: 73 }, (_, i) => ll(0, (i * 5) * Math.PI / 180)));
      flush(1.4);
      // surface points
      dots.forEach(([la, lo]) => { const [x, y, z] = ll(la, lo); if (z > 0) { g.fillStyle = `rgba(255,255,255,${0.25 + 0.5 * z})`; g.fillRect(x, y, 1.4, 1.4); } });
      // satellites: inclined circular orbits, trail + body; hidden behind the globe when z < 0 and inside the disc
      SATS.forEach((s0) => {
        const inc = s0.inc * Math.PI / 180, raan = s0.raan * Math.PI / 180;
        const pos = (a) => {
          const x = s0.r * Math.cos(a), y0 = s0.r * Math.sin(a);
          const y = y0 * Math.cos(inc), z = y0 * Math.sin(inc);
          return proj(x * Math.cos(raan) - z * Math.sin(raan), y, x * Math.sin(raan) + z * Math.cos(raan));
        };
        const a = s0.ph + (t * 2 * Math.PI) / s0.period;
        const orbit = Array.from({ length: 91 }, (_, i) => pos((i / 90) * 2 * Math.PI));
        g.lineWidth = 0.6;
        const of = new Path2D(), ob = new Path2D();
        for (let i = 1; i < orbit.length; i++) { const p0 = orbit[i - 1], p1 = orbit[i], q = p1[2] > 0 ? of : ob; q.moveTo(p0[0], p0[1]); q.lineTo(p1[0], p1[1]); }
        g.strokeStyle = 'rgba(255,255,255,0.05)'; g.stroke(ob); g.strokeStyle = 'rgba(255,255,255,0.16)'; g.stroke(of);
        g.lineWidth = 1.6;
        for (let k = 1; k <= 18; k++) { const p0 = pos(a - (k - 1) * 0.035), p1 = pos(a - k * 0.035); g.strokeStyle = `rgba(255,255,255,${0.6 * (1 - k / 18)})`; g.beginPath(); g.moveTo(p0[0], p0[1]); g.lineTo(p1[0], p1[1]); g.stroke(); }
        const [x, y, z] = pos(a);
        const hidden = z < 0 && Math.hypot(x - cx, y - cy) < R;
        if (!hidden) {
          g.fillStyle = '#ffffff'; g.shadowColor = '#ffffff'; g.shadowBlur = 10;
          g.fillRect(x - 2.5, y - 2.5, 5, 5); g.fillRect(x - 9, y - 1, 5, 2); g.fillRect(x + 4, y - 1, 5, 2);
          g.shadowBlur = 0;
          g.font = '9px "IBM Plex Mono", monospace'; g.fillStyle = 'rgba(255,255,255,0.7)'; g.fillText(s0.name, x + 11, y - 4);
        }
      });
      requestAnimationFrame(draw);
    };
    if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) requestAnimationFrame(draw); else draw(performance.now());
  }
  if (bootEl) {
    const skip = () => { bootEl.classList.add('out'); setTimeout(() => bootEl.remove(), 850); };
    bootEl.addEventListener('click', skip);
    window.addEventListener('keydown', skip, { once: true });
    setTimeout(bootDone, 20000); // never block the app for good, even if a tile server hangs
  }
  const load = (p) => fetch(p).then((r) => r.json());
  const css = getComputedStyle(document.documentElement);
  const C = Object.fromEntries(['friend', 'hostile', 'unknown', 'neutral', 't1', 't2', 't3', 'spoof', 'ink', 'muted']
    .map((k) => [k, css.getPropertyValue(`--${k}`).trim()]));
  // Padding that keeps fitted views clear of the floating header, panel stack and timeline.
  const wide = () => window.innerWidth > 900;
  const PAD = () => (wide() ? { paddingTopLeft: [324, 64], paddingBottomRight: [384, 92] } : { padding: [10, 10] });

  // 2525-style symbols as inline SVG. Rectangle = friendly ground, dome = friendly air, diamond = hostile.
  const SYM = {
    ground: (stroke, fill, w = 16, h = 11) => `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><rect x="1" y="1" width="${w - 2}" height="${h - 2}" fill="${fill}" stroke="${stroke}" stroke-width="1.5"/></svg>`,
    air: (stroke, fill) => `<svg width="20" height="14" viewBox="0 0 20 14"><path d="M1 13 V8 A9 7 0 0 1 19 8 V13 Z" fill="${fill}" stroke="${stroke}" stroke-width="1.5"/></svg>`,
    hostile: (stroke, fill, s = 16) => `<svg width="${s}" height="${s}" viewBox="0 0 16 16"><path d="M8 1 L15 8 L8 15 L1 8 Z" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/></svg>`,
    // Frames carry the affiliation, the glyph inside carries the type (APP-6 / 2525 style, simplified).
    post: (stroke, fill, w = 16, h = 11) => `<svg width="${w}" height="${h}" viewBox="0 0 16 11"><rect x="1" y="1" width="14" height="9" fill="${fill}" stroke="${stroke}" stroke-width="1.5"/><path d="M5.5 7.5 L8 3.5 L10.5 7.5" fill="none" stroke="${stroke}" stroke-width="1.2"/><circle cx="8" cy="3.4" r="0.9" fill="${stroke}"/></svg>`,
    patrol: (stroke, fill, dashed) => `<svg width="20" height="16" viewBox="0 0 20 16"><rect x="1" y="1" width="18" height="10" fill="${fill}" stroke="${stroke}" stroke-width="1.5"${dashed ? ' stroke-dasharray="3 2"' : ''}/><circle cx="6" cy="13.5" r="1.8" fill="none" stroke="${stroke}" stroke-width="1.2"/><circle cx="14" cy="13.5" r="1.8" fill="none" stroke="${stroke}" stroke-width="1.2"/><path d="M5 6 H15" stroke="${stroke}" stroke-width="1.2"/></svg>`,
    uav: (stroke, fill) => `<svg width="20" height="14" viewBox="0 0 20 14"><path d="M1 13 V8 A9 7 0 0 1 19 8 V13 Z" fill="${fill}" stroke="${stroke}" stroke-width="1.5"/><path d="M6 6.5 L10 10.5 L14 6.5" fill="none" stroke="${fill === stroke ? '#000' : stroke}" stroke-width="1.4"/></svg>`,
    base: (stroke, fill) => `<svg width="20" height="14" viewBox="0 0 20 14"><rect x="1" y="1" width="18" height="12" fill="${fill}" stroke="${stroke}" stroke-width="1.5"/><path d="M6 10 V8 A4 3.5 0 0 1 14 8 V10 Z" fill="none" stroke="${stroke}" stroke-width="1.2"/></svg>`,
    hvehicle: (stroke, fill, s = 18) => `<svg width="${s}" height="${s * 22 / 18}" viewBox="0 0 18 22"><path d="M9 1 L17 9 L9 17 L1 9 Z" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/><circle cx="5.5" cy="19.5" r="1.6" fill="none" stroke="${stroke}" stroke-width="1.2"/><circle cx="12.5" cy="19.5" r="1.6" fill="none" stroke="${stroke}" stroke-width="1.2"/></svg>`,
    hboat: (stroke, fill, s = 18) => `<svg width="${s}" height="${s}" viewBox="0 0 18 18"><path d="M9 1 L17 9 L9 17 L1 9 Z" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/><path d="M5 8.5 H13 L11.5 11.5 H6.5 Z" fill="none" stroke="${fill === stroke ? '#000' : stroke}" stroke-width="1.2"/></svg>`,
    unknown: (stroke, fill, s = 18) => `<svg width="${s}" height="${s}" viewBox="0 0 18 18"><path d="M9 1.5 A3.6 3.6 0 0 1 16.5 9 A3.6 3.6 0 0 1 9 16.5 A3.6 3.6 0 0 1 1.5 9 A3.6 3.6 0 0 1 9 1.5 Z" fill="${fill}" stroke="${stroke}" stroke-width="1.5"/><path d="M10 4.5 L7 9.5 H10 L8 13.5" fill="none" stroke="${stroke}" stroke-width="1.3"/></svg>`,
    femitter: (stroke) => `<svg width="20" height="20" viewBox="0 0 20 20"><circle cx="10" cy="10" r="8" fill="rgba(0,0,0,.55)" stroke="${stroke}" stroke-width="1.5"/><path d="M11 5 L8 10.5 H11 L9 15" fill="none" stroke="${stroke}" stroke-width="1.3"/><path d="M4 16 L16 4" stroke="${stroke}" stroke-width="1.3"/></svg>`,
    intercept: (stroke) => `<svg width="18" height="18" viewBox="0 0 18 18"><circle cx="9" cy="9" r="5.5" fill="none" stroke="${stroke}" stroke-width="1.5"/><path d="M9 0.5 V5 M9 13 V17.5 M0.5 9 H5 M13 9 H17.5" stroke="${stroke}" stroke-width="1.5"/></svg>`,
    sat: (stroke) => `<svg width="22" height="14" viewBox="0 0 22 14"><rect x="8" y="4" width="6" height="6" fill="none" stroke="${stroke}" stroke-width="1.4"/><rect x="1" y="5" width="6" height="4" fill="${stroke}"/><rect x="15" y="5" width="6" height="4" fill="${stroke}"/></svg>`,
    pred: (stroke) => `<svg width="10" height="10" viewBox="0 0 10 10"><path d="M5 1 L9 9 H1 Z" fill="none" stroke="${stroke}" stroke-width="1.3"/></svg>`,
  };
  // Black-and-white topographic base: dark hillshade with inverted OpenTopoMap linework screened over it.
  const topoBase = () => {
    const shade = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade_Dark/MapServer/tile/{z}/{y}/{x}', { attribution: 'Esri World Hillshade', maxZoom: 18, maxNativeZoom: 16, className: 'base-shade' });
    const lines = L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', { attribution: '© OpenStreetMap, SRTM, © OpenTopoMap', maxZoom: 18, maxNativeZoom: 17, className: 'base-lines' });
    return L.layerGroup([shade, lines]);
  };
  // Line icons (the only set): the icon stroke carries affiliation and state (blue own, red hostile,
  // yellow unknown; posts: amber jammed, red no lock, violet spoofed); a thin dark outline keeps it readable.
  const APP6 = false, APP6_K = 1.3, SQUARE = true;
  {
    const P = {
      antenna: '<path d="M12 21V11"/><circle cx="12" cy="9" r="2"/><path d="M8.5 5.5a5 5 0 0 0 0 7M15.5 5.5a5 5 0 0 1 0 7M6 3a8.5 8.5 0 0 0 0 12M18 3a8.5 8.5 0 0 1 0 12"/>',
      shield: '<path d="M12 3l7 3v5c0 4.5-3 8-7 10c-4-2-7-5.5-7-10V6z"/><path d="M9 12l2 2l4-4"/>',
      drone: '<circle cx="5.5" cy="5.5" r="2.5"/><circle cx="18.5" cy="5.5" r="2.5"/><circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="18.5" r="2.5"/><path d="M7.5 7.5l3 3M16.5 7.5l-3 3M7.5 16.5l3-3M16.5 16.5l-3-3"/><rect x="10" y="10" width="4" height="4" rx="1"/>',
      hangar: '<path d="M3 20V10l9-6l9 6v10"/><path d="M7 20v-6h10v6"/><path d="M3 20h18"/>',
      car: '<path d="M5 16V11l2-5h10l2 5v5"/><path d="M4 16h16v2H4z"/><circle cx="8" cy="18" r="1.6"/><circle cx="16" cy="18" r="1.6"/><path d="M5 11h14"/>',
      boat: '<path d="M3 15l2 5h14l2-5z"/><path d="M12 15V4l6 9H12"/>',
      radio: '<circle cx="12" cy="12" r="2"/><path d="M8 8a5.5 5.5 0 0 0 0 8M16 8a5.5 5.5 0 0 1 0 8M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14"/>',
      sat: '<path d="M9 15l-4 4M13 7l4-4"/><rect x="9" y="9" width="6" height="6" rx="1" transform="rotate(45 12 12)"/><path d="M3 11l4 4M17 3l4 4"/>',
    };
    // the icon itself carries the colour (affiliation / state); a thin dark outline underneath keeps it readable
    const chip = (ic, col, w, h, dash) => `<svg width="${Math.max(w, h) * 1.3}" height="${Math.max(w, h) * 1.3}" viewBox="0 0 24 24"><g fill="none" stroke-linecap="round" stroke-linejoin="round"><g stroke="#05080b" stroke-width="4">${P[ic]}</g><g stroke="${col}" stroke-width="2"${dash ? ' stroke-dasharray="3 2.5"' : ''}>${P[ic]}</g></g></svg>`;
    const st = (f) => (!f || f === 'none' || /^rgba\(0, ?0, ?0/.test(f) ? '#5cb6ff' : f);
    Object.assign(SYM, {
      post: (s_, fill, w = 16) => chip('antenna', st(fill), w, w), patrol: (s_, f, d) => chip('shield', d ? '#6b747c' : '#4aa3ff', 20, 20, d),
      uav: () => chip('drone', '#4aa3ff', 20, 20), base: () => chip('hangar', '#4aa3ff', 20, 20),
      hvehicle: (s_, f, s = 18) => chip('car', '#ff4d40', s, s), hboat: (s_, f, s = 18) => chip('boat', '#ff4d40', s, s),
      unknown: (s_, f, s = 18) => chip('radio', '#e0b400', s, s), sat: () => chip('sat', '#4aa3ff', 22, 22),
    });
  }
  const symIcon = (svg, w, h, label, below) => { if (SQUARE) w = h = Math.max(w, h); return L.divIcon({ className: '', html: `<div class="sym${APP6 ? ' app6' : ''}">${svg}${label ? `<span class="lbl${below ? ' below' : ''}">${label}</span>` : ''}</div>`, iconSize: [w * APP6_K, h * APP6_K], iconAnchor: [w * APP6_K / 2, h * APP6_K / 2] }); };

  // ------------------------------------------------- fields of operation ---
  // Each field has its own sensor network and scenario under data/<id>/. A field with live: false
  // shows a planning view only (kept for future contracts).
  const FIELDS = [
    { id: 'strandzha', name: 'Strandzha · Bulgaria–Turkey', live: true },
    { id: 'blacksea', name: 'Black Sea coast · Burgas–Varna', live: true },
    { id: 'evros', name: 'Evros · Greece–Turkey', live: true },
    { id: 'podlasie', name: 'Podlasie · Poland–Belarus', live: true },
    { id: 'strandzha-map', name: 'Strandzha · border map only', live: true, quiet: true },
  ];
  const FIELD = FIELDS.find((x) => x.id === new URLSearchParams(location.search).get('field')) || FIELDS[0];
  const fieldSel = document.getElementById('field');
  fieldSel.innerHTML = FIELDS.map((x) => `<option value="${x.id}">${x.name}${x.live ? '' : ' (not deployed)'}</option>`).join('');
  fieldSel.value = FIELD.id;
  fieldSel.onchange = () => { try { sessionStorage.setItem('lg-skipboot', '1'); } catch (e) { /* ignore */ } const u = new URL(location.href); u.searchParams.set('field', fieldSel.value); location.href = u.toString(); };
  const lockTo = (m, b) => {
    m.fitBounds(b, { ...PAD(), animate: false });
    m.setMaxBounds(b.pad(0.15));
    m.options.maxBoundsViscosity = 1.0;
    m.setMinZoom(m.getZoom());
  };
  if (!FIELD.live) {
    document.body.classList.add('placeholder');
    const m = L.map('map', { zoomControl: false }).setView(L.latLngBounds(FIELD.bounds).getCenter(), 9);
    L.control.zoom({ position: 'topright' }).addTo(m);
    topoBase().addTo(m);
    L.geoJSON(await load('data/borders_all.geojson'), { interactive: false, style: { color: '#ffffff', weight: 1.5, opacity: 0.6 } }).addTo(m);
    const b = L.latLngBounds(FIELD.bounds);
    L.rectangle(b, { color: '#ffffff', weight: 1, dashArray: '2 6', opacity: 0.7, fill: false, interactive: false }).addTo(m);
    lockTo(m, b);
    document.querySelector('aside').innerHTML = `<section class="panel"><h2>${FIELD.name}</h2><p>No live deployment in this field of operations.</p><p class="muted">Contract placeholder: the area is shown for planning only. Posts, T1 analysis and tasking appear here once a deployment is live.</p></section>`;
    document.querySelector('footer').hidden = true;
    bootStep('field', FIELD.name.toUpperCase()); ['t1', 't2', 'fusion', 't3', 'map'].forEach((k) => bootStep(k, 'NOT DEPLOYED'));
    bootDone();
    return;
  }
  bootStep('field', FIELD.name.toUpperCase());
  if (FIELD.quiet) {  // border map only: no scenario, so no event jumps and no T1 prior in the tier key
    document.body.classList.add('quietfield');
    document.querySelector('footer .jumps')?.remove();
    const t1k = document.querySelector('header .tier.t1');
    if (t1k) t1k.innerHTML = '<b>T1</b> Sentinel-2 real · no changes shown';
  }
  // Fixed sensor configuration: two staggered post lines, servo-swept directional antenna on every post.
  const MODE = 'servo';
  const [border, posts, grid, t1, TL] = await Promise.all([
    load(`data/${FIELD.id}/border.geojson`), load(`data/${FIELD.id}/posts.geojson`), load(`data/${FIELD.id}/grid.geojson`),
    load(`data/${FIELD.id}/t1.geojson`), load(`data/${FIELD.id}/timeline.json`),
  ]);
  const breathe = () => new Promise((r) => setTimeout(r, 0)); // let the boot animation draw between heavy steps
  await breathe();
  bootStep('t1', `SENTINEL-2 REAL · PRIOR ${t1.features.some((f) => f.properties.details?.placeholder) ? 'SYNTHETIC' : 'OK'}`);
  bootStep('t2', `${posts.features.length} POSTS ONLINE`);
  bootStep('fusion', `${grid.features.length} CELLS READY`);
  bootStep('t3', 'UAV STANDBY');
  const [bordersAll, aoi] = await Promise.all([load('data/borders_all.geojson'), load(`data/${FIELD.id}/aoi.geojson`)]);
  const DF = TL.meta.direction_finding;
  // Recording date replaces "Day 0": the date the recording was captured (the live date while live).
  const REC_OFF = (() => { const m = /([+-])(\d\d):(\d\d)$/.exec(TL.meta.start); return m ? (m[1] === '-' ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3])) * 6e4 : 0; })();
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const locD = (ms) => new Date(ms + REC_OFF);
  const fmtDay = (ms) => { const d = locD(ms); return `${WD[d.getUTCDay()]} ${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
  const fmtHM = (ms) => locD(ms).toISOString().slice(11, 16);
  // Clock, date box and timeline playhead always show the same instant (in the recording's local time).
  function setClock(ms) {
    if (typeof archiveRec !== 'undefined' && archiveRec) ms = archPlay ? archPlay.ms : archMs(archiveRec);
    document.getElementById('clock').textContent = `${fmtDay(ms)} · ${fmtHM(ms)}`;
    const gt = document.getElementById('gotime'); if (gt && document.activeElement !== gt) gt.value = locD(ms).toISOString().slice(0, 16);
  }
  const archMs = (f) => { const d = f.properties.date; const tz = /[zZ]|[+-]\d\d:\d\d$/.test(d); return Date.parse(d + (d.length <= 16 ? ':00' : '') + (tz ? '' : 'Z')) - (tz ? 0 : REC_OFF); };
  const DAY0_LABEL = (() => { const d = locD(Date.parse(TL.meta.start)); return `${d.getUTCDate()} ${MON[d.getUTCMonth()]}`; })();
  const aoiRing = aoi.features[0].geometry.coordinates[0];
  const inAoi = ([x, y]) => { let c = false; for (let i = 0, j = aoiRing.length - 1; i < aoiRing.length; j = i++) { const [xi, yi] = aoiRing[i], [xj, yj] = aoiRing[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; };

  const STATE_COLOR = { WATCH: C.unknown, CUE: C.hostile, CONFIRMED: C.hostile, CLEARED: C.neutral };
  const frames = TL.frames;
  const t0 = Date.parse(frames[0].t);
  const stepMs = TL.meta.step_s * 1000;
  const hhmm = (iso) => iso.slice(11, 16);
  const frameAt = (hm) => Math.max(0, frames.findIndex((f) => hhmm(f.t) >= hm));

  // ---------------------------------------------------------------- map ---
  const map = L.map('map', { preferCanvas: true, zoomControl: false }).setView([TL.meta.site.center[1], TL.meta.site.center[0]], 10);
  L.control.zoom({ position: 'topright' }).addTo(map);
  // Scale bar pinned to the exact bottom-right corner of the screen. It measures the ground distance
  // across the middle of the screen, so it is right in 2D at any zoom and latitude, and in tilted 3D.
  const scaleEl = document.createElement('div');
  scaleEl.id = 'scalebar';
  scaleEl.innerHTML = '<span class="sb-bar"></span><span class="sb-lbl"></span>';
  document.body.appendChild(scaleEl);
  const hav = (a, b) => { const R = 6371008.8, r = Math.PI / 180, dLat = (b[1] - a[1]) * r, dLon = (b[0] - a[0]) * r; const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * r) * Math.cos(b[1] * r) * Math.sin(dLon / 2) ** 2; return 2 * R * Math.asin(Math.sqrt(h)); };
  function updateScale() {
    const W = window.innerWidth, H = window.innerHeight, x0 = W / 2 - 50, x1 = W / 2 + 50, y = H / 2;
    let mpp;
    if (document.body.classList.contains('is3d') && m3) {
      const a = m3.unproject([x0, y]), b = m3.unproject([x1, y]);
      mpp = hav([a.lng, a.lat], [b.lng, b.lat]) / 100;
    } else {
      const r = map.getContainer().getBoundingClientRect();
      const a = map.containerPointToLatLng([x0 - r.left, y - r.top]), b = map.containerPointToLatLng([x1 - r.left, y - r.top]);
      mpp = map.distance(a, b) / 100;
    }
    if (!isFinite(mpp) || mpp <= 0) return;
    const maxM = mpp * 120;
    const p10 = 10 ** Math.floor(Math.log10(maxM));
    const nice = [5, 2, 1].map((k) => k * p10).find((v) => v <= maxM) || p10;
    scaleEl.querySelector('.sb-bar').style.width = `${Math.round(nice / mpp)}px`;
    scaleEl.querySelector('.sb-lbl').textContent = nice >= 1000 ? `${nice / 1000} km` : `${nice} m`;
  }
  map.on('move zoom resize', updateScale);
  window.addEventListener('resize', updateScale);
  const view3d = L.control({ position: 'topright' });
  view3d.onAdd = () => { const b = L.DomUtil.create('button', 'btn3d'); b.textContent = '3D'; b.title = 'Toggle 3D terrain view'; L.DomEvent.disableClickPropagation(b); b.onclick = () => toggle3d(); return b; };
  view3d.addTo(map);
  // Focus mode (on by default for the demo): quiet posts fade (hidden when zoomed out), the target is
  // enlarged and brightened, the line is drawn thicker. Off = the full sensor mesh.
  let FOCUS = true;
  try { FOCUS = localStorage.getItem('lg-focus') !== 'off'; } catch (e) { /* storage blocked */ }
  const applyFocus = () => {
    document.body.classList.toggle('focus', FOCUS);
    document.body.classList.toggle('lowzoom', map.getZoom() < 10);
    const fb = document.querySelector('.btnfocus'); if (fb) fb.classList.toggle('on', FOCUS);
    if (typeof borderLayer !== 'undefined') borderLayer.eachLayer((l) => l.setStyle && l.setStyle({ weight: FOCUS ? 4 : 2.5 }));
  };
  const focusCtl = L.control({ position: 'topright' });
  focusCtl.onAdd = () => { const b = L.DomUtil.create('button', 'btn3d btnfocus'); b.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/></svg>'; b.title = 'Focus mode: target first, quiet posts faded (click for the full sensor mesh)'; L.DomEvent.disableClickPropagation(b);
    b.onclick = () => { FOCUS = !FOCUS; try { localStorage.setItem('lg-focus', FOCUS ? 'on' : 'off'); } catch (e) { /* ignore */ } applyFocus(); }; return b; };
  focusCtl.addTo(map);
  map.on('zoomend', applyFocus);
  const zoomCls = () => document.body.classList.toggle('z11', map.getZoom() >= 11);  // dense labels only when zoomed in
  map.on('zoomend', zoomCls); setTimeout(zoomCls, 0);
  let FOLLOW = false;
  const followCtl = L.control({ position: 'topright' });
  followCtl.onAdd = () => { const b = L.DomUtil.create('button', 'btnfollow'); b.textContent = 'FOLLOW'; b.title = 'Camera follows the UAV (3D)'; L.DomEvent.disableClickPropagation(b); b.onclick = () => { FOLLOW = !FOLLOW; b.classList.toggle('on', FOLLOW); if (FOLLOW && m3) m3.easeTo({ zoom: Math.max(m3.getZoom(), 13.2), pitch: 72, duration: 600 }); }; return b; };
  followCtl.addTo(map);
  // The 3D canvas lives inside the Leaflet container, above the panes and below the controls,
  // so the same buttons work in both views; its events must not reach Leaflet.
  const map3dEl = document.getElementById('map3d');
  document.getElementById('map').appendChild(map3dEl);
  L.DomEvent.disableClickPropagation(map3dEl);
  L.DomEvent.disableScrollPropagation(map3dEl);
  ['mousedown', 'touchstart', 'pointerdown', 'contextmenu'].forEach((ev) => map3dEl.addEventListener(ev, (e) => e.stopPropagation()));
  const bases = {
    'Topographic outline': topoBase(),
    'No base map': L.layerGroup(),
  };
  bases['Topographic outline'].addTo(map);

  const allBordersLayer = L.geoJSON(bordersAll, { interactive: false, style: { color: '#ffffff', weight: 1, opacity: 0.35 } });
  const aoiLayer = L.geoJSON(aoi, { interactive: false, style: { color: '#ffffff', weight: 1, dashArray: '2 6', opacity: 0.55, fill: false } });
  const borderLayer = L.layerGroup([
    L.geoJSON(border, { style: { color: '#ffffff', weight: 2.5, opacity: 0.9 } }).bindTooltip(`${TL.meta.site.line_label}, operating segment`),
  ]);
  setTimeout(applyFocus, 0);
  if (TL.meta.geofence && TL.meta.geofence.length > 1)  // the UAV's do-not-cross line, 1 km inside the national border
    L.polyline(TL.meta.geofence.map(([x, y]) => [y, x]), { color: '#ffb000', weight: 1.4, dashArray: '10 4 2 4', opacity: 0.85 })
      .bindTooltip('UAV geofence: 1 km inside the border. The drone holds here and never follows a target across.').addTo(borderLayer);

  const priorLayer = L.geoJSON(grid, {
    style: (f) => ({ stroke: false, fillColor: C.t1, fillOpacity: Math.max(0, (f.properties.prior - 0.1)) * 0.45 }),
  });

  const cellById = {};
  const cellLayer = L.geoJSON(grid, {
    style: () => ({ weight: 0, fillOpacity: 0 }),
    onEachFeature: (f, l) => { cellById[f.properties.id] = l; l.feature = f; },
  });

  const t1Layer = L.layerGroup();

  // History database (data/known_paths.geojson, built by sim/known_paths.py): past jamming tracks and
  // approximate migration corridors, all simulated. Entries with valid_from join the history during playback.
  const knownPaths = await load(`data/${FIELD.id}/known_paths.geojson`).catch(() => ({ features: [] }));
  const kpFeats = knownPaths.features.filter((f) => !f.properties.field || f.properties.field === FIELD.id);
  const kpDay0 = Date.parse(frames[0].t);
  const KP = { opacity: 1, kinds: { jamming: true, migration: true }, sinceDays: 0, shown: '' };
  const OUT_COL = { confirmed: C.hostile, cleared: C.neutral, unresolved: C.unknown };
  const kpStyle = (f) => {
    const p = f.properties;
    if (p.kind === 'migration') return { color: '#ffffff', weight: 1, dashArray: '4 5', opacity: 0.45 * KP.opacity, fillColor: '#ffffff', fillOpacity: 0.09 * KP.opacity };
    const age = Math.max(0, (kpDay0 - Date.parse(p.date)) / 864e5);
    const fade = KP.focus ? (f === KP.focus ? 1 : 0.15) : p.valid_from ? 1 : (1 - 0.6 * Math.min(1, age / 365)) * (KP.live ? 0.3 : 1); // past tracks recede while a live event runs
    return { color: OUT_COL[p.outcome] || C.muted, weight: p.valid_from ? 3 : 2, opacity: fade * KP.opacity, dashArray: p.outcome === 'cleared' ? '3 4' : null };
  };
  const kpPopup = (p) => {
    const row = (k, v) => (v == null || v === '' ? '' : `<tr><th>${k}</th><td>${v}</td></tr>`);
    const tag = `<span class="itag stand">${p.provenance}</span>`;
    if (p.kind === 'migration') return `<div class="kp"><b>${p.name}</b> ${tag}<table>${row('Type', 'Illustrative route (invented)')}${row('Width', `about ${p.width_km} km`)}${row('Direction', p.note)}</table><p>${p.source}</p></div>`;
    const ago = Math.round((kpDay0 - Date.parse(p.date)) / 864e5);
    return `<div class="kp"><b>${p.name}</b> ${tag}<table>${row('Date', `${p.date.replace('T', ' ').slice(0, 16)}${ago > 0 ? `, ${ago} days before ${DAY0_LABEL}` : ''}`)}${row('Outcome', `<span style="color:${OUT_COL[p.outcome]}">${p.outcome}</span>`)}${row('Peak jamInd', p.peak_jamInd)}${row('Posts heard', p.posts_heard)}${row('Duration', p.duration_min && `${p.duration_min} min`)}${row('On T1 corridor', p.on_t1_corridor ? 'yes' : 'no')}</table><p>${p.note}</p></div>`;
  };
  const kpLayer = L.geoJSON(null, { renderer: L.canvas({ tolerance: 6 }), style: kpStyle, onEachFeature: (f, l) => l.bindPopup(kpPopup(f.properties), { maxWidth: 320 }) });
  let kpNow = kpDay0;
  function updateKnownPaths(nowMs = kpNow, force = false) {
    kpNow = nowMs;
    const vis = kpFeats.filter((f) => {
      const p = f.properties;
      if (!KP.kinds[p.kind]) return false;
      if (p.valid_from && Date.parse(p.valid_from) > nowMs) return false;
      if (KP.sinceDays && p.date && !p.valid_from && kpDay0 - Date.parse(p.date) > KP.sinceDays * 864e5) return false;
      return true;
    });
    const key = vis.map((f) => f.properties.id).join();
    if (key === KP.shown && !force) return;
    KP.shown = key;
    kpLayer.clearLayers(); kpLayer.addData(vis);
    const n = (k) => vis.filter((f) => f.properties.kind === k).length;
    const el = document.querySelector('[data-live="kpcount"]');
    if (el) el.textContent = `${n('jamming')} jamming tracks, ${n('migration')} illustrative routes (invented) shown`;
  }
  t1.features.forEach((f) => {
    const ll = f.geometry.coordinates.map(([x, y]) => [y, x]);
    // the scenario prior: synthetic, drawn hatched (dashed outline over a thin solid core) so it never reads as real data
    L.polyline(ll, { color: C.t1, weight: 7, opacity: 0.25, dashArray: '2 5', interactive: false }).addTo(t1Layer);
    L.polyline(ll, { color: C.t1, weight: 1.5, dashArray: '8 6' }).addTo(t1Layer)
      .bindTooltip(`<b>Scenario prior (synthetic)</b> <span style="color:var(--t1)">SIMULATED</span><br>${f.properties.details.label}<br>The corridor the scenario's T1 prior is built on: the stretch of a documented channel (simulated history). Not a satellite detection.`);
  });

  // Real T1: Sentinel-2 NDVI-difference forest loss (sim/t1_ndvi.py). Linear clearings are possible new tracks.
  const t1Real = await load(`data/${FIELD.id}/t1_real.geojson`).catch(() => ({ features: [] }));
  const t1RealLayer = L.layerGroup();
  t1Real.features.forEach((f) => {
    const d = f.properties.details, lin = d.linear;
    L.polygon(f.geometry.coordinates[0].map(([x, y]) => [y, x]), { color: lin ? '#ffe14d' : '#9dff6a', weight: lin ? 2 : 1.4, fillOpacity: 0.25, fillColor: lin ? '#ffe14d' : '#9dff6a' })
      .bindTooltip(`<b>Real Sentinel-2 change</b> ${f.properties.id} <span style="color:#7dffb0">REAL</span><br>${f.properties.source.replace(/^.*difference /, 'Scenes ').replace(/ \(tile.*$/, '')}, 20 m analysis of 10 m bands, cloud-free pixels only (SCL 4/5)<br>Not ground-truthed.<br>${d.label}<br>${d.area_ha} ha${d.length_m ? `, ~${d.length_m} m long` : ''}, NDVI drop ${d.d_ndvi}, forest ${d.forest_pct}%<br>${f.properties.source}<br><span class="muted">20 m analysis, contains modified Copernicus Sentinel data 2025–2026</span>`)
      .addTo(t1RealLayer);
  });

  const POST_FILL = { ok: 'rgba(0,0,0,.65)', jam: C.t2, nolock: C.hostile, spoof: C.spoof };
  const postIcon = (st, big) => symIcon(SYM.post(C.friend, POST_FILL[st], big ? 20 : 16, big ? 14 : 11), big ? 20 : 16, big ? 14 : 11);
  const postMarkers = posts.features.map((f) => {
    const [x, y] = f.geometry.coordinates;
    const m = L.marker([y, x], { icon: postIcon('ok', false), keyboard: false });
    m.bindTooltip('', { className: 'post-tip', direction: 'top', offset: [0, -8] });
    m.state = 'ok';
    m.rf = L.circleMarker([y, x], { radius: 14, color: C.t2, weight: 1.2, fill: false, dashArray: '2 3' });
    return m;
  });
  const postLayer = L.layerGroup(postMarkers);
  const rfLayer = L.layerGroup();

  const locLayer = L.layerGroup();
  const locPoly = L.polygon([], { color: C.t2, weight: 1.5, dashArray: '5 4', fillOpacity: 0.08 });
  const locDot = L.circleMarker([0, 0], { radius: 3, color: C.t2, fillOpacity: 1 });
  locPoly.bindTooltip('');

  const rayLayer = L.layerGroup();
  const dest = (ll, brg, km) => { const t = brg * Math.PI / 180; return L.latLng(ll.lat + km * Math.cos(t) / 111.32, ll.lng + km * Math.sin(t) / (111.32 * Math.cos(ll.lat * Math.PI / 180))); };
  const rayColor = (ji) => { const f = Math.min(1, ji / 255); return `rgb(255,${Math.round(214 - 120 * f)},${Math.round(110 - 60 * f)})`; };
  const taskLayer = L.layerGroup();

  [allBordersLayer, aoiLayer, cellLayer, priorLayer, borderLayer, t1Layer, t1RealLayer, rfLayer, rayLayer].forEach((l) => l.addTo(map));
  postLayer.addTo(map); // sea field: the RF add-on posts are on, dimmed beside Blue Border until they hear something
  if (TL.meta.site.id === 'blacksea') document.body.classList.add('seafield');
  // Existing system on a sea field: Blue Border (notional post positions; fed by scenario events through a demo connector)
  const BB = TL.meta.site.id === 'blacksea' ? await load(`data/${FIELD.id}/blueborder.json`).catch(() => null) : null;  // sea field only (MOCK)
  const bbLayer = L.layerGroup();
  if (BB) {
    const bbIcon = (lbl) => L.divIcon({ className: '', html: `<div class="bbpost"><svg width="18" height="18" viewBox="0 0 24 24"><g fill="none" stroke-linecap="round" stroke-linejoin="round"><g stroke="#05080b" stroke-width="4"><path d="M4 20h16M12 20V9"/><path d="M5 6a10 10 0 0 1 14 0M8 9a6 6 0 0 1 8 0"/></g><g stroke="#5fd3ff" stroke-width="2"><path d="M4 20h16M12 20V9"/><path d="M5 6a10 10 0 0 1 14 0M8 9a6 6 0 0 1 8 0"/></g></g></svg>${lbl ? `<span class="lbl">${lbl}</span>` : ''}</div>`, iconSize: [18, 18], iconAnchor: [9, 9] });
    BB.posts.forEach((p) => L.marker([p.pos[1], p.pos[0]], { icon: bbIcon(`${p.id} ${p.name.toUpperCase()}`) })
      .bindTooltip(`<b>${p.id} ${p.name}</b> · ${BB.label}<br>Coastal radar (24 nm large vessels / 12 nm small craft), FLIR EO/IR, AIS<br><span class="muted">MOCK: approximate position at the town, not the real site.</span>`).addTo(bbLayer));
    { // range rings around the post nearest the incident (very faint)
      const tk = TL.events.find((e) => e.properties.type === 'bb_radar');
      const ref = tk ? BB.posts.find((p) => p.id === tk.properties.details.post) : BB.posts[0];
      [[BB.radar_small_km, '12 nm (small craft); 24 nm for large vessels']].forEach(([km, lbl]) => L.circle([ref.pos[1], ref.pos[0]], { radius: km * 1000, color: '#5fd3ff', weight: 0.8, opacity: 0.2, dashArray: '2 8', fill: false }).bindTooltip(`${ref.id} ${ref.name} radar range ${lbl}, from the system spec in the team's research (MOCK)`).addTo(bbLayer));
    }
    { // boats grouped at their ports: one icon per port, the list on hover
      const ports = new Map();
      (BB.boats || []).forEach((b) => { const k = b.name.replace(/ \d+$/, ''); if (!ports.has(k)) ports.set(k, []); ports.get(k).push(b); });
      ports.forEach((bs, name) => L.marker([bs[0].lat - 0.012, bs[0].lon + 0.015], { icon: L.divIcon({ className: '', html: `<div class="bbboat">${SYM.hboat('#5fd3ff', 'none', 12)}<span class="lbl">×${bs.length}</span></div>`, iconSize: [12, 12], iconAnchor: [6, 6] }) })
        .bindTooltip(`${name}: ${bs.map((b) => b.id).join(', ')} · Blue Border boats (MOCK, at port)`).addTo(bbLayer));
    }
    BB.ops_centres.forEach((o) => L.marker([o.pos[1], o.pos[0]], { icon: L.divIcon({ className: '', html: `<div class="bbops">⚑<span class="lbl">${o.name.toUpperCase()} OPS</span></div>`, iconSize: [14, 14], iconAnchor: [7, 7] }) }).bindTooltip(`${o.name} ops centre (Blue Border, MOCK, approximate)`).addTo(bbLayer));
    { // the radar track as the connector delivers it: dashed from sea towards the shore
      const trkPts = frames.filter((f) => f.loc && f.loc.kind === 'bb').map((f) => [f.loc.lat, f.loc.lon]);
      if (trkPts.length > 1) L.polyline(trkPts, { color: '#5fd3ff', weight: 1.6, dashArray: '5 5', opacity: 0.8 }).bindTooltip('Blue Border radar track: small craft, AIS dark (MOCK connector feed)').addTo(bbLayer);
    }
    bbLayer.addTo(map);
  }
  { // Connected systems (all fields): the existing system first, then Lineguard's add-ons. All demo connectors.
    const sec = document.createElement('section');
    sec.className = 'panel'; sec.id = 'connectors';
    const rows = BB ? [['Blue Border', 'Radar track', 'ASTERIX / NMEA (mock)', 'MOCK'], ['Blue Border', 'AIS', 'NMEA 0183 / 2000 (mock)', 'MOCK'], ['Blue Border', 'EO/IR', 'ONVIF / RTSP (mock)', 'MOCK'],
      ['Blue Border', 'Boat AVL', 'NMEA (mock)', 'MOCK'], ['Blue Border', 'Ops centres', 'Sozopol / Galata / Burgas', 'MOCK'], ['Lineguard', 'RF add-on', 'proprietary', 'SIMULATED'], ['EUROSUR', 'Export', 'national format', 'MOCK']]
      : [['–', 'No connector mapped for this field', '–', 'PRESET'], ['Lineguard', 'Posts (RF + GNSS integrity)', 'proprietary', 'SIMULATED'], ['UAV ground station', 'Tasking and video', 'STANAG 4609 (roadmap)', 'SIMULATED']];
    sec.innerHTML = `<details><summary><h2 style="display:inline">Connected systems</h2> <span class="muted">Demo connectors — not a live integration</span></summary>
      <table class="conntab"><thead><tr><th>System</th><th>Feed</th><th>Format</th><th>Status</th></tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c, k) => `<td${k === 3 ? ` class="cst"` : ''}>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>
      ${BB ? `<p class="muted">${BB.source_note}</p>` : ''}</details>`;
    document.getElementById('tasking').after(sec);  // below the T3 card, so it never pushes the card off-screen
  }
  const layerCtl = L.control.layers(bases, {
    'Other borders': allBordersLayer,
    'Operating area': aoiLayer,
    [TL.meta.site.id === 'blacksea' ? 'Coastline' : 'Border']: borderLayer,
    'Fusion cells': cellLayer,
    ...(BB ? { [BB.label]: bbLayer } : {}),
    [BB ? 'Lineguard RF add-on (SIMULATED)' : 'T2 posts']: postLayer,
    'T2 RF activity': rfLayer,
    'Signal lines': rayLayer,
    'Uncertainty ellipse': locLayer,
    'T3 tasking area': taskLayer,
  }, { collapsed: true }).addTo(map);
  // The Leaflet layers control is hidden; its base maps and overlays live in the left Layers panel instead.
  function mountOverlayPanel() {
    // Separate compact pop-out, opened from a button in the top-right control stack (under 3D)
    if (document.querySelector('.ovlpop')) return;
    const btnCtl = L.control({ position: 'topright' });
    let btn;
    btnCtl.onAdd = () => { btn = L.DomUtil.create('button', 'btnovl'); btn.title = 'Map overlays and base map'; btn.setAttribute('aria-expanded', 'false');
      btn.innerHTML = '<svg width="16" height="16" viewBox="0 0 16 16"><path d="M8 2 L15 5.5 L8 9 L1 5.5 Z" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M1 8.5 L8 12 L15 8.5" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M1 11.2 L8 14.7 L15 11.2" fill="none" stroke="currentColor" stroke-width="1.3" opacity=".6"/></svg>';
      L.DomEvent.disableClickPropagation(btn); return btn; };
    btnCtl.addTo(map);
    const sec = document.createElement('div');
    sec.className = 'ovl ovlpop';
    sec.hidden = true;
    document.body.appendChild(sec);
    L.DomEvent.disableClickPropagation(sec); L.DomEvent.disableScrollPropagation(sec);
    const place = () => { const r = btn.getBoundingClientRect(); sec.style.top = `${r.top}px`; sec.style.right = `${window.innerWidth - r.left + 8}px`; };
    const setOpen = (o) => { sec.hidden = !o; btn.classList.toggle('on', o); btn.setAttribute('aria-expanded', String(o)); if (o) place(); };
    btn.addEventListener('click', () => setOpen(sec.hidden));
    document.addEventListener('click', (e) => { if (!sec.hidden && !sec.contains(e.target) && !btn.contains(e.target)) setOpen(false); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') setOpen(false); });
    window.addEventListener('resize', () => { if (!sec.hidden) place(); });
    const draw = () => {
      const L_ = layerCtl._layers;
      const bases_ = L_.filter((x) => !x.overlay), ovs = L_.filter((x) => x.overlay);
      sec.innerHTML = `<div class="ovhead">Map overlays <button class="ovx" aria-label="Close">✕</button></div><ul class="ovlist">${ovs.map((x, i) => `<li><label><input type="checkbox" data-o="${i}" ${map.hasLayer(x.layer) ? 'checked' : ''}> ${x.name}</label></li>`).join('')}</ul>
        <div class="grp">Base map</div><ul class="ovlist">${bases_.map((x, i) => `<li><label><input type="radio" name="basemap" data-b="${i}" ${map.hasLayer(x.layer) ? 'checked' : ''}> ${x.name}</label></li>`).join('')}</ul>`;
      sec.querySelector('.ovx').onclick = () => setOpen(false);
      sec.querySelectorAll('[data-o]').forEach((inp) => inp.onchange = () => {
        const x = ovs[Number(inp.dataset.o)];
        if (inp.checked) { map.addLayer(x.layer); map.fire('overlayadd', { layer: x.layer, name: x.name }); } else { map.removeLayer(x.layer); map.fire('overlayremove', { layer: x.layer, name: x.name }); }
      });
      sec.querySelectorAll('[data-b]').forEach((inp) => inp.onchange = () => {
        const x = bases_[Number(inp.dataset.b)];
        bases_.forEach((y) => { if (y !== x && map.hasLayer(y.layer)) map.removeLayer(y.layer); });
        map.addLayer(x.layer); map.fire('baselayerchange', { layer: x.layer, name: x.name });
      });
    };
    draw();
    layerCtl._mountedRedraw = draw;
  }
  await breathe();
  const IMG = imagerySources(map, { t1, t1Layer, t1Real, t1RealLayer, priorLayer, day0: Date.parse(frames[0].t), kp: { layer: kpLayer, feats: kpFeats, routeNote: knownPaths.meta?.route_note, state: KP, update: () => updateKnownPaths(undefined, true), setOpacity: (o) => { KP.opacity = o; kpLayer.setStyle(kpStyle); } } });

  const legend = L.control({ position: 'bottomleft' });
  legend.onAdd = () => {
    const d = L.DomUtil.create('div', 'legend');
    L.DomEvent.disableClickPropagation(d);
    L.DomEvent.disableScrollPropagation(d);  // the wheel scrolls the legend instead of zooming the map
    let open = true; try { open = localStorage.getItem('lg-legend') !== 'closed'; } catch (e) { /* storage blocked */ }
    d.innerHTML = `<details ${open ? 'open' : ''}><summary>Legend</summary><div class="grp muted">Icon colour = affiliation / state</div>
      <details class="grp assume"><summary>Assumed signal model</summary><div class="muted" style="font-size:10.5px;line-height:1.35"> handheld radio / phone at ground level in forest, path loss n = 3.5, 10 dB body loss, −117 dBm detector floor (5 W radio heard ~2.4 km, phone ~0.65 km); GNSS jammer at 1575 MHz, n = 2.7 (1 W heard ~7 km). Galileo OSNMA failing is a warning sign, not proof.</div></details>
      <div class="grp"><span>${SYM.post(C.friend, POST_FILL.ok)}Post OK</span><span>${SYM.post(C.friend, POST_FILL.jam)}Jammed</span><span>${SYM.post(C.friend, POST_FILL.nolock)}No lock</span><span>${SYM.post(C.friend, POST_FILL.spoof)}Spoofed</span></div>
      <div class="grp"><span>${SYM.patrol(C.friend, 'none')}Friendly patrol</span><span>${SYM.patrol(C.muted, 'none', true)}Silent friendly</span><span>${SYM.femitter(C.friend)}Own emitter</span></div>
      <div class="grp"><span>${SYM.uav(C.friend, 'none')}UAV</span><span>${SYM.base(C.friend, 'none')}UAV base</span><span>${SYM.intercept('#fff')}Intercept</span><span>${SYM.sat(C.friend)}VHR satellite</span></div>
      <div class="grp"><span><i style="background:${C.unknown}"></i>Watch</span><span><i style="background:${C.hostile}40;border:1px dashed ${C.hostile}"></i>Cue</span><span><i style="background:${C.hostile}"></i>Confirmed</span><span><i style="background:${C.t1};opacity:.6"></i>T1 prior</span></div>
      ${BB ? `<div class="grp"><span><svg width="14" height="14" viewBox="0 0 24 24"><g fill="none" stroke="#5fd3ff" stroke-width="2"><path d="M4 20h16M12 20V9"/><path d="M5 6a10 10 0 0 1 14 0M8 9a6 6 0 0 1 8 0"/></g></svg>Blue Border post (MOCK)</span><span><i style="border:1px dashed #5fd3ff;background:none"></i>Radar range 24 / 12 nm</span><span>${SYM.hboat('#5fd3ff', 'none', 12)}Blue Border boat (MOCK)</span><span>${SYM.post(C.friend, POST_FILL.ok)}Lineguard RF add-on post</span></div>` : ''}
      <div class="grp"><span>${SYM.unknown(C.unknown, 'none', 14)}Radio / jammer fix (posts)</span><span>${SYM.hvehicle(C.hostile, 'none', 14)}Hostile vehicle</span><span>${SYM.hboat(C.hostile, 'none', 14)}Hostile boat</span><span>${SYM.pred(C.hostile)}Predicted +5/10/15′</span><span><i style="background:#ffe14d"></i>Real S2 change: new track</span><span><i style="background:#9dff6a"></i>Real S2 change: forest loss</span><span><i style="background:none;border-top:2px dashed var(--t1);height:0;margin-top:5px"></i>Scenario prior (synthetic)</span></div>` + '</details>';
    d.querySelector('details').addEventListener('toggle', (e) => { try { localStorage.setItem('lg-legend', e.target.open ? 'open' : 'closed'); } catch (err) { /* ignore */ } });
    return d;
  };
  legend.addTo(map);
  {
    // sea field: the operating picture reaches well out to sea (Blue Border radar range and the inbound boat),
    // so the coastline is not pinned to the edge of the map
    const fb = aoiLayer.getBounds();
    if (TL.meta.site.id === 'blacksea') {
      TL.meta.actors.forEach((x) => (x.route || []).forEach(([lon, lat]) => fb.extend([lat, lon])));
      fb.extend([fb.getCenter().lat, fb.getEast() + (BB ? BB.radar_small_km / 80 : 0.3)]);
    }
    lockTo(map, fb);
    map._demBounds = aoiLayer.getBounds().pad(0.15); // terrain tiles exist for the land field only
  }

  // ------------------------------------------------------------ panels ---
  const ladder = document.getElementById('ladder');
  const ladderSpans = [...ladder.children];
  const ladstate = document.getElementById('ladstate');
  const tbody = document.querySelector('#posts tbody');
  const DFUP = new Set(posts.features.filter((p) => p.properties.df_upgrade).map((p) => p.properties.id));  // ROADMAP steered array
  tbody.innerHTML = TL.posts.map((p, i) => `<tr data-i="${i}"><td></td><td></td><td></td><td></td><td></td><td></td><td class="brg"></td></tr>`).join('');
  const postSec = document.getElementById('postsec');
  if (!DF) document.getElementById('posts').classList.add('nodf');
  const allBtn = document.getElementById('allposts');
  allBtn.onclick = () => { const on = postSec.classList.toggle('all'); allBtn.textContent = on ? 'Show active only' : 'Show all'; allBtn.setAttribute('aria-pressed', on); };
  const rows = [...tbody.querySelectorAll('tr')];
  rows.forEach((r, i) => r.addEventListener('click', () => map.setView(postMarkers[i].getLatLng(), 12)));

  const feed = document.getElementById('feed');
  const cardsEl = document.getElementById('cards');
  const events = TL.events.map((e) => ({ ...e, ms: Date.parse(e.properties.time) }));

  const d0 = (p) => p.details || {};
  // Feed lines in operator language: what, where, how sure. Raw values (dBm, jamInd, method, provenance)
  // are in the detail line, shown when an entry is clicked.
  const km1 = (v) => String(parseFloat(v >= 1 ? v.toFixed(1) : v.toFixed(2)));
  function describe(p) {
    const d = p.details || {};
    switch (p.type) {
      case 'change': return d.placeholder ? `Scenario prior (synthetic): ${d.label}` : `Satellite change: ${d.label}`;
      case 'jamming': return d.random ? `GNSS interference at ${d.post} (single post, unscripted)` : `GNSS jamming at ${d.post}`;
      case 'spoofing': return `GNSS spoofing at ${d.post}`;
      case 'osnma_fail': return `Galileo authentication failed at ${d.post} (a warning sign, not proof)`;
      case 'rf_activity': if (d.random) return `Radio burst, ${d.post} (single post, unscripted)`; return `Radio burst, ${d.post}${d.band ? ` (${/phone|cell/i.test(d.band) ? 'phone' : /drone/i.test(d.band) ? 'drone link' : 'handheld radio'})` : ''}`;
      case 'localisation':
        if (d.kind === 'bb') return `Radar fix (${(d.method || '').replace(/^Blue Border radar \((BB\d+) (.*)\)$/, 'Blue Border $2')}), ±${km1(d.a_km)} km`;
        if (d.kind === 'rf') return /crossed/.test(d.method || '') ? `Two-post fix, ±${km1(d.a_km)} km` : /one array/.test(d.method || '') ? `Single-post bearing, ±${km1(d.a_km)} km` : `Rough radio fix, ${d.n_posts} post${d.n_posts > 1 ? 's' : ''}, ±${km1(d.a_km)} km`;
        if (d.kind === 'uas') return `Drone link fix, ${d.n_posts} post${d.n_posts > 1 ? 's' : ''}, ±${km1(d.a_km)} km`;
        return `Jammer fix, ${d.n_posts} post${d.n_posts > 1 ? 's' : ''}, ±${km1(Math.max(d.a_km, d.b_km))} km`;
      case 'bb_radar': return `Radar: small craft${d.speed_kt ? `, ${Math.round(d.speed_kt)} kt` : ''}, no AIS`;
      case 'bb_ais_gap': return `No AIS identity for ${d.minutes} min`;
      case 'bb_eoir': return `Camera ${d.post_name || d.post}: boat with people aboard`;
      case 'bb_landing': return d.label;
      case 'bb_fusion': return 'CUE: radar, AIS gap and camera agree inside a known corridor';
      case 'bb_task': return d.label.replace('; UAV to verify', ', UAV to verify');
      case 'patrol': return d.label;
      case 'geofence': return d.label;
      case 'uas': return `Drone control link heard, ${d.n_posts} post${d.n_posts > 1 ? 's' : ''}`;
      case 'learning': return `Result logged for learning (${d.label.toLowerCase()})`;
      case 'tasking': return `UAV tasked, ETA ${d.time_to_eyes_min} min`;
      case 'confirmation': return d.result === 'AUTO-TRACK' ? 'UAV has the target, auto-tracking' : d.result === 'CONFIRMED' ? 'Operator confirmed the target' : d.result === 'RELEASED' ? 'UAV released, returning to base' : `T3 ${d.result.toLowerCase()}`;
      case 'bft': return d.kind === 'friendly_emitter' ? `Own jammer of ${d.label || d.friendly}: suppressed` : d.kind === 'friendly_silent' ? `${d.label || d.friendly} silent` : `Unknown jammer next to ${d.label || d.friendly}`;
      case 'mitigation': return d.kind === 'baseline' ? `Normal for this hour at ${d.post}: no alert` : 'Filtered by settlement context: no alert';
      default: return p.type;
    }
  }
  function describeDetail(p) {
    const d = p.details || {};
    const prov = p.simulated === false ? 'real data' : 'simulated';
    const bits = {
      jamming: `jamInd ${d.jamInd}/255, C/N0 ${d.cn0} dB-Hz, OSNMA ${d.osnma}`,
      rf_activity: `${d.band}, ${d.rx_dbm} dBm. ${d.label || ''}`,
      localisation: `${(d.method || 'RSSI least squares').replace(/^Blue Border radar \(([^)]*)\)$/, 'radar post $1')}${d.bands && d.bands.length ? `; ${d.bands.join(', ')}` : ''}${d.eirp_est_dbm != null ? `; est. EIRP ${d.eirp_est_dbm} dBm` : ''}`,
      bb_radar: `${d.post} ${d.post_name || ''}, range ${d.range_km} km. ${d.note || ''}`,
      uas: `${d.band}. ${d.note || ''}`,
      learning: `${d.applied}. ROADMAP: ${d.roadmap} ${d.note || ''}`,
      tasking: d.reason,
      confirmation: d.finding,
      bft: d.note, mitigation: d.note, change: `${p.source}`,
    }[p.type];
    return `${bits ? `${bits} · ` : ''}${p.source || ''} · ${prov}`;
  }

  function geomCenter(g) {
    if (g.type === 'Point') return [g.coordinates[1], g.coordinates[0]];
    const ring = g.type === 'Polygon' ? g.coordinates[0] : g.coordinates;
    const n = ring.length;
    return [ring.reduce((s, c) => s + c[1], 0) / n, ring.reduce((s, c) => s + c[0], 0) / n];
  }

  let shownEvents = -1;
  const openIds = new Set();  // feed entries the operator expanded
  function renderFeed(nowMs, flash) {
    const visible = events.filter((e) => e.ms <= nowMs);
    if (visible.length === shownEvents) return;
    if (!visible.length) { feed.innerHTML = `<li class="empty">${FIELD.quiet ? 'Border map only: no scenario, no events.' : 'Nothing yet. Press play.'}</li>`; shownEvents = 0; return; }
    const added = visible.length - Math.max(shownEvents, 0);
    shownEvents = visible.length;
    feed.innerHTML = visible.slice().reverse().map((e, i) => {
      const p = e.properties;
      const day = p.tier === 1 ? p.time.slice(5, 10) : p.time.slice(11, 16);
      const key = p.type === 'tasking' || p.type === 'confirmation' || (p.type === 'bft' && d0(p).kind !== 'friendly_emitter') ? ' key' : '';
      return `<li class="tier${p.tier}${key}${flash && i < added ? ' new' : ''}${openIds.has(p.id) ? ' open' : ''}" data-id="${p.id}" title="Click for details"><span class="t">${day}</span><span>${describe(p)}${openIds.has(p.id) ? `<small class="fdet"> — ${describeDetail(p)}</small>` : ''}</span></li>`;
    }).join('');
    feed.querySelectorAll('li').forEach((li) => li.addEventListener('click', () => {
      const e = events.find((x) => x.properties.id === li.dataset.id);
      if (openIds.has(li.dataset.id)) openIds.delete(li.dataset.id); else openIds.add(li.dataset.id);
      li.classList.toggle('open');
      { const sp = li.querySelector('span:last-child'), sm = sp.querySelector('small.fdet'); if (sm) sm.remove(); else sp.insertAdjacentHTML('beforeend', `<small class="fdet"> — ${describeDetail(e.properties)}</small>`); }
      map.setView(geomCenter(e.geometry), 12);
    }));
  }

  // ------------------------------------------------------------- alerts ---
  // Alerts are derived from the event stream: jamming events close in time and space form one alert,
  // spoofing/OSNMA failures, cues, blue-force issues raise their own. Alerts the settlement filters
  // damped are marked "filtered", ones matched to a friendly emitter "friendly"; neither makes noise.
  const kmBetween = (a, b) => Math.hypot((b[0] - a[0]) * 111.32 * Math.cos(a[1] * Math.PI / 180), (b[1] - a[1]) * 111.32);
  const ept = (e) => { const c = geomCenter(e.geometry); return [c[1], c[0]]; };
  // build the alert list for one field's event stream (this field, or another field running in the background)
  function buildAlerts(events, field) {
    const ALERTS = [];
    const evs = events.slice().sort((a, b) => a.ms - b.ms);
    for (const e of evs) {
      const p = e.properties, d = p.details || {}, at = ept(e);
      if (p.type === 'jamming') {
        const open = ALERTS.find((x) => x.kind === 'jam' && x.status === 'active' && e.ms - x.last <= 10 * 60e3 && kmBetween(x.at, at) <= 12);
        if (open) { open.last = e.ms; if (!open.posts.includes(d.post)) open.posts.push(d.post); continue; }
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'jam', ms: e.ms, last: e.ms, at, sev: 'medium', status: 'active', posts: [d.post], title: 'GNSS jamming detected', note: '' });
      } else if (p.type === 'rf_activity') {
        const open = ALERTS.find((x) => x.kind === 'rf' && x.status === 'active' && e.ms - x.last <= 15 * 60e3 && kmBetween(x.at, at) <= 8);
        if (open) { open.last = e.ms; if (!open.posts.includes(d.post)) open.posts.push(d.post); continue; }
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'rf', ms: e.ms, last: e.ms, at, sev: 'medium', status: 'active', posts: [d.post], title: 'Radio activity where nobody should be', note: `${d.band || ''} burst at night, simulated` });
      } else if (p.type === 'bb_radar') {
        const open = ALERTS.find((x) => x.kind === 'bb' && x.status === 'active' && e.ms - x.last <= 20 * 60e3);
        if (open) { open.last = e.ms; continue; }
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'bb', ms: e.ms, last: e.ms, at, sev: 'medium', status: 'active', posts: [d.post], title: 'Blue Border: dark small craft inbound', note: d.label });
      } else if (p.type === 'bb_eoir' || p.type === 'bb_ais_gap') {
        const open = ALERTS.find((x) => x.kind === 'bb' && x.status === 'active');
        if (open) { open.last = e.ms; open.sev = p.type === 'bb_eoir' ? 'high' : open.sev; open.note = d.label; }
      } else if (p.type === 'patrol' && d.stage === 'resolved') {
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'resolved', ms: e.ms, last: e.ms, at, sev: 'high', status: 'active', posts: [], title: 'Resolved: target stopped by the patrol', note: 'Incident closed; the UAV returns to base (simulated)' });
      } else if (p.type === 'patrol' && d.stage !== 'dispatched') {
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'patrol', ms: e.ms, last: e.ms, at, sev: 'info', status: 'active', posts: [], title: d.label, note: 'Interception (simulated)' });
      } else if (p.type === 'bb_landing') {
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'landing', ms: e.ms, last: e.ms, at, sev: 'high', status: 'active', posts: [], title: d.label, note: 'Target phase: boat → beach → on foot' });
      } else if (p.type === 'uas') {
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'uas', ms: e.ms, last: e.ms, at, sev: 'medium', status: 'active', posts: [], title: 'Drone control link detected', note: `ROADMAP feature (simulated). ${d.note || ''}` });
      } else if (p.type === 'spoofing' || p.type === 'osnma_fail') {
        const open = ALERTS.find((x) => x.kind === 'spoof' && e.ms - x.last <= 3 * 60e3 && kmBetween(x.at, at) <= 10);
        if (open) { open.last = e.ms; if (!open.posts.includes(d.post)) open.posts.push(d.post); continue; }
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'spoof', ms: e.ms, last: e.ms, at, sev: 'high', status: 'active', posts: [d.post], title: 'GNSS spoofing / OSNMA authentication failure', note: 'Galileo OSNMA failing is a warning sign, not proof of spoofing' });
      } else if (p.type === 'tasking') {
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'cue', ms: e.ms, last: e.ms, at, sev: 'critical', status: 'active', posts: [], title: `CUE: ${d.asset} tasked`, note: d.reason || '' });
        const j = ALERTS.filter((x) => (x.kind === 'jam' || x.kind === 'rf') && e.ms - x.ms <= 30 * 60e3 && kmBetween(x.at, at) <= 15).pop();
        if (j) j.escMs = e.ms; // shown as "Escalated to CUE" only once the playhead has reached the cue
      } else if (p.type === 'confirmation' && d.result === 'RELEASED') {
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'clear', ms: e.ms, last: e.ms, at, sev: 'info', status: 'active', posts: [], title: 'Situation cleared: UAV returning to base', note: d.finding || '' });
      } else if (p.type === 'confirmation' && d.result === 'CONFIRMED') {
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'confirm', ms: e.ms, last: e.ms, at, sev: 'high', status: 'active', posts: [], title: 'T3 confirmed: group and pickup vehicle', note: d.finding || '' });
      } else if (p.type === 'bft' && d.kind === 'unknown_near_friendly') {
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'bft', ms: e.ms, last: e.ms, at, sev: 'critical', status: 'active', posts: [], title: `Escalation (extrapolation): unknown jammer next to ${d.label || d.friendly}`, note: d.note });
      } else if (p.type === 'bft' && d.kind === 'friendly_silent') {
        ALERTS.push({ id: `a${ALERTS.length}`, kind: 'bft', ms: e.ms, last: e.ms, at, sev: 'high', status: 'active', posts: [], title: `${d.label || d.friendly} silent`, note: d.note });
      } else if (p.type === 'bft' && d.kind === 'friendly_emitter') {
        ALERTS.filter((x) => x.kind === 'jam' && e.ms >= x.ms - 2 * 60e3 && e.ms <= x.last + 3 * 60e3 && kmBetween(x.at, at) <= 8).forEach((x) => { x.status = 'friendly'; x.sev = 'info'; x.note = d.note; });
      } else if (p.type === 'mitigation' && d.kind === 'context') {
        ALERTS.filter((x) => x.kind === 'jam' && x.status === 'active' && e.ms >= x.ms - 2 * 60e3 && e.ms <= x.last + 4 * 60e3 && kmBetween(x.at, at) <= 15).forEach((x) => { x.status = 'filtered'; x.sev = 'low'; x.note = d.note; });
      }
    }
    // settlement/road filters: any active jamming alert whose fixes the filters damped is marked filtered
    evs.filter((e) => e.properties.type === 'mitigation' && (e.properties.details || {}).kind === 'context').forEach((c) => {
      ALERTS.filter((x) => x.kind === 'jam' && x.status === 'active' && c.ms >= x.ms - 5 * 60e3 && c.ms <= x.last + 5 * 60e3 && kmBetween(x.at, ept(c)) <= 15)
        .forEach((x) => { x.status = 'filtered'; x.sev = 'low'; x.note = c.properties.details.note; });
    });
    // a jamming alert that no fix ever corroborated (single post, no localisation) is low priority
    const locs = evs.filter((e) => e.properties.type === 'localisation');
    ALERTS.filter((x) => x.kind === 'jam' && x.status === 'active').forEach((x) => {
      const fixed = locs.some((l) => l.ms >= x.ms - 60e3 && l.ms <= x.last + 3 * 60e3 && kmBetween(ept(l), x.at) <= 15);
      if (!fixed && x.posts.length < 2) { x.status = 'uncorroborated'; x.sev = 'low'; x.note = 'Single post, no fix from other posts: logged, no alarm.'; }
    });
    if (field) ALERTS.forEach((a) => { a.field = field; a.id = `${field.id}-${a.id}`; });
    return ALERTS;
  }
  const ALERTS = buildAlerts(events, null);
  // The other fields of operations keep running in the background: their alerts arrive here too, tagged
  // with the field, and a click switches to that field at that moment.
  const loadOtherAlerts = () => FIELDS.filter((x) => x.id !== FIELD.id && x.live && !x.quiet).forEach((fd, k) => setTimeout(() => {
    load(`data/${fd.id}/timeline.json`).then((tl) => {
      const evs = tl.events.map((e) => ({ ...e, ms: Date.parse(e.properties.time) }));
      ALERTS.push(...buildAlerts(evs, fd));
      ALERTS.sort((a, b) => a.ms - b.ms);
      alertKey = '';
      if (typeof liveMs !== 'undefined') renderAlerts();
    }).catch(() => {});
  }, 1500 + k * 700));
  // scenario-local clock (the scenario's UTC offset, not the viewer's time zone)
  const OFF_MIN = (() => { const m = /([+-])(\d\d):(\d\d)$/.exec(TL.meta.start); return m ? (m[1] === '-' ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3])) : 0; })();
  const tLocal = (ms) => new Date(ms + OFF_MIN * 60e3).toISOString().slice(11, 16);
  const SEV_RANK = { critical: 4, high: 3, medium: 2, low: 1, info: 0 };
  const acked = new Set();
  const alertList = document.getElementById('alerts');
  const alertCount = document.getElementById('alertcount');
  let lastAlertMs = -Infinity, alertKey = '';
  let audioCtx = null;
  // Alert sound. Browsers only allow audio after a user gesture, so the audio context is created and
  // resumed on the first click/key; after that every live alert chimes (two tones; three for critical).
  const unlockAudio = () => { try { audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)(); if (audioCtx.state === 'suspended') audioCtx.resume(); } catch (e) { /* no audio */ } };
  ['pointerdown', 'keydown'].forEach((ev) => window.addEventListener(ev, unlockAudio, { capture: true }));
  function beep(sev) {
    if (!document.getElementById('alertsound').checked) return;
    try {
      unlockAudio();
      const f = sev === 'critical' ? [988, 1319, 988] : sev === 'high' ? [880, 1175] : [660, 880];
      f.forEach((hz, k) => {
        const t = audioCtx.currentTime + k * 0.16, o = audioCtx.createOscillator(), g = audioCtx.createGain();
        o.type = 'square'; o.frequency.value = hz;
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.09, t + 0.01); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.14);
        o.connect(g).connect(audioCtx.destination); o.start(t); o.stop(t + 0.15);
      });
    } catch (e) { /* audio blocked: silent */ }
  }
  const alertLine = (a) => `${a.field ? `<span class="afield">${a.field.name.split(' · ')[0].toUpperCase()}</span> ` : ''}${a.title}${a.posts.length ? ` · ${a.posts.slice(0, 3).join(', ')}${a.posts.length > 3 ? ` +${a.posts.length - 3}` : ''}` : ''}`;
  function toast(a) {
    const box = document.getElementById('toasts');
    const el = document.createElement('div');
    el.className = `toast sev-${a.sev}`;
    el.innerHTML = `<b>${a.sev.toUpperCase()}</b><span>${tLocal(a.ms)} · ${alertLine(a)}</span><button aria-label="Dismiss">✕</button>`;
    el.querySelector('button').onclick = () => el.remove();
    const behind = typeof liveOn !== 'undefined' && liveOn && (archiveRec || !atLive());
    if (behind) el.querySelector('span').insertAdjacentHTML('afterbegin', '<em class="tlive">LIVE</em> ');
    el.onclick = (ev) => { if (ev.target.tagName !== 'BUTTON') jumpTo(a); };
    box.prepend(el);
    while (box.children.length > 3) box.lastChild.remove();
    setTimeout(() => el.classList.add('out'), 6000);
    setTimeout(() => el.remove(), 6600);
  }
  function jumpTo(a) {
    if (a.field) { // alert from another field: open that field at the alert's time, keeping the live edge
      try { sessionStorage.setItem('lg-skipboot', '1'); } catch (e) { /* ignore */ }
      const u = new URL(location.href); u.searchParams.set('field', a.field.id); u.searchParams.set('t', String(a.ms)); u.searchParams.set('live', String(Math.round(liveMs)));
      location.href = u.toString(); return;
    }
    leaveArchive();
    const i = Math.max(0, Math.min(frames.length - 1, Math.floor((a.ms - t0) / stepMs)));
    simMs = t0 + i * stepMs; show(i, false);
    map.setView([a.at[1], a.at[0]], Math.max(map.getZoom(), 12));
    if (document.body.classList.contains('is3d') && m3) m3.jumpTo({ center: a.at });
  }
  // The alert list follows the PLAYHEAD: scrubbed back, it shows only what had happened by then, with a
  // button for what arrived since. Pop-ups and sound follow the live edge, so nothing new is missed.
  // This field's alerts come first; other fields are opt-in ("other theaters") and grouped below.
  let playheadMs = null;
  const otherBox = document.getElementById('othertheaters');
  otherBox.addEventListener('change', () => { alertKey = ''; renderAlerts(); });
  const alertItem = (a, viewMs) => {
    const st = a.status !== 'active' ? a.status : acked.has(a.id) ? 'acknowledged' : 'new';
    const esc = a.escMs != null && viewMs >= a.escMs && a.status === 'active';
    const sev = esc ? 'high' : a.sev, note = esc ? 'Escalated to CUE' : a.note;
    return `<li class="alert sev-${sev} st-${st}" data-id="${a.id}">
        <div class="arow"><span class="t">${tLocal(a.ms)}</span><b class="sev">${sev}</b><span class="ast">${st}</span>
        ${st === 'new' ? `<button class="ack" data-id="${a.id}">Ack</button>` : ''}</div>
        <div class="atitle">${alertLine(a)}</div>${note ? `<div class="anote">${note}</div>` : ''}
        ${a.field ? `<div class="afield">${a.field.name}</div>` : ''}</li>`;
  };
  function renderAlerts() {
    const liveNow = typeof liveMs === 'number' && liveOn ? liveMs : (playheadMs ?? -Infinity);
    const behind = typeof liveOn !== 'undefined' && liveOn && playheadMs != null && (archiveRec || !atLive());
    const viewMs = behind && !archiveRec ? playheadMs : liveNow;
    const others = otherBox.checked;
    if (liveOn) ALERTS.filter((a) => a.ms > lastAlertMs && a.ms <= liveNow && a.status === 'active' && (others || !a.field)).forEach((a) => { toast(a); beep(a.sev); });
    lastAlertMs = Math.max(lastAlertMs, liveNow);
    const own = ALERTS.filter((a) => !a.field && a.ms <= viewMs);
    const oth = others ? ALERTS.filter((a) => a.field && a.ms <= viewMs) : [];
    const newer = behind ? ALERTS.filter((a) => !a.field && a.ms > viewMs && a.ms <= liveNow).length : 0;
    const unacked = own.filter((a) => a.status === 'active' && !acked.has(a.id));
    alertCount.textContent = unacked.length ? unacked.length : '';
    alertCount.className = `acount${unacked.some((a) => SEV_RANK[a.sev] >= 3) ? ' hot' : ''}`;
    const key = [...own, ...oth].map((a) => a.id + (acked.has(a.id) ? 'k' : '') + (a.escMs != null && viewMs >= a.escMs ? 'e' : '')).join() + `|${newer}|${others}`;
    if (key === alertKey) return;
    alertKey = key;
    const newerBtn = newer ? `<li class="anewer"><button id="alertslive">${newer} newer since this moment · GO LIVE</button></li>` : '';
    const ownHtml = own.length ? own.slice().reverse().map((a) => alertItem(a, viewMs)).join('') : '<li class="empty">No alerts in this field yet.</li>';
    const othHtml = oth.length ? `<li class="others"><details><summary>Other theaters (${oth.length})</summary><ul>${oth.slice().reverse().map((a) => alertItem(a, viewMs)).join('')}</ul></details></li>` : '';
    alertList.innerHTML = newerBtn + ownHtml + othHtml;
    const lb = document.getElementById('alertslive');
    if (lb) lb.onclick = () => badge.click();
    alertList.querySelectorAll('li.alert').forEach((li) => li.addEventListener('click', (ev) => {
      const a = ALERTS.find((x) => x.id === li.dataset.id);
      if (ev.target.classList.contains('ack')) { acked.add(a.id); alertKey = ''; renderAlerts(); return; }
      jumpTo(a);
    }));
  }
  // force protection: blue-force / escalation alerts active at the playhead (shown next to the threat state)
  function fpAlert(ms) {
    return ALERTS.filter((a) => !a.field && a.kind === 'bft' && a.status === 'active' && a.ms <= ms && ms - a.ms <= 15 * 60e3).pop() || null;
  }
  document.querySelectorAll('#feedsec .tabs [data-tab]').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('#feedsec .tabs [data-tab]').forEach((x) => { x.classList.toggle('on', x === b); x.setAttribute('aria-selected', x === b); });
    document.getElementById('feed').hidden = b.dataset.tab !== 'feed';
    alertList.hidden = b.dataset.tab !== 'alerts';
  }));

  // ---------------------------------------------------------- T3 visuals ---
  const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
  const S2 = 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2021_3857/default/g/{z}/{y}/{x}.jpg';
  const S2_ATTR = 'Sentinel-2 cloudless 2021 by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2021)';
  const droneLayer = L.layerGroup().addTo(map);
  const satLayer = L.layerGroup().addTo(map);
  const tileUrl = (lat, lon, z) => {
    const n = 2 ** z, x = Math.floor((lon + 180) / 360 * n);
    const r = lat * Math.PI / 180, y = Math.floor((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2 * n);
    return ESRI.replace('{z}', z).replace('{x}', x).replace('{y}', y);
  };
  const lerp = (a, b, f) => L.latLng(a.lat + (b.lat - a.lat) * f, a.lng + (b.lng - a.lng) * f);
  const mmss = (ms) => { const s = Math.max(0, Math.round(ms / 1000)); return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; };
  const uavIcon = (cls) => symIcon(SYM.uav(C.friend, cls === 'ok' ? C.friend : 'rgba(0,0,0,.65)'), 20, 14, 'UAV');
  const baseIcon = symIcon(SYM.base(C.friend, 'rgba(0,0,0,.65)'), 20, 14, 'UAV BASE', true);

  const predLayer = L.layerGroup().addTo(map);
  layerCtl.addOverlay(predLayer, 'Track and predicted path');
  layerCtl.addOverlay(droneLayer, 'T3 UAV');

  // ----- Real land cover around the posts (ESA WorldCover 2021, from Copernicus Sentinel-1/2; sim/landcover.py)
  const LC = await load(`data/${FIELD.id}/landcover.json`).catch(() => ({}));
  // ----- Real Galileo satellites over the field on Day 0 (IGS broadcast ephemeris, sim/galileo_sky.py)
  const GAL = await load(`data/${FIELD.id}/galileo.json`).catch(() => null);
  const galAt = (ms) => { if (!GAL) return null; const k = Math.round((ms - Date.parse(GAL.steps[0].t)) / (GAL.step_min * 6e4)); return GAL.steps[Math.max(0, Math.min(GAL.steps.length - 1, k))]; };
  // per-satellite C/N0 at a post: elevation-dependent nominal (assumed 36 + 12 sin el dB-Hz) minus the post's simulated jamming drop
  const galTrack = (sats, cn0) => sats.map(([prn, az, el, ok]) => { const c = 36 + 12 * Math.sin(el * Math.PI / 180) - Math.max(0, 45 - cn0); return { prn, az, el, ok, c, tracked: ok && c >= 28 }; });
  let skyKey = '';
  function renderSky(f) {
    const el = document.getElementById('skybody'); if (!GAL || !el) return;
    document.getElementById('gnsssky').hidden = false;
    const st = galAt(Date.parse(f.t));
    // show the post hit hardest (lowest C/N0); with no jamming, the field centre at nominal C/N0
    let k = -1, cn0 = 45; f.posts.forEach((r, i) => { if (r[1] < cn0) { cn0 = r[1]; k = i; } });
    const who = k >= 0 && cn0 < 40 ? TL.posts[k].id : 'field centre';
    if (who === 'field centre') cn0 = 45;
    const sats = galTrack(st.sats, cn0), n = sats.filter((x) => x.tracked).length;
    const key = `${st.t}|${who}|${sats.map((x) => +x.tracked).join('')}`; if (key === skyKey) return; skyKey = key;
    const R = 70, P = (az, e) => { const r = R * (90 - e) / 90, a = az * Math.PI / 180; return [R + 10 + r * Math.sin(a), R + 10 - r * Math.cos(a)]; };
    const svg = `<svg viewBox="0 0 160 160" class="skyplot">
      ${[0, 30, 60].map((e) => `<circle cx="80" cy="80" r="${R * (90 - e) / 90}" class="ring"/>`).join('')}
      <line x1="80" y1="10" x2="80" y2="150" class="ring"/><line x1="10" y1="80" x2="150" y2="80" class="ring"/>
      <text x="80" y="8" class="card">N</text><text x="155" y="83" class="card">E</text><text x="80" y="159" class="card">S</text><text x="3" y="83" class="card">W</text>
      ${sats.map((x) => { const [px, py] = P(x.az, x.el); return `<g class="sat ${!x.ok ? 'bad' : x.tracked ? 'trk' : 'lost'}"><circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="5"/><text x="${(px + 7).toFixed(1)}" y="${(py + 3).toFixed(1)}">${x.prn.slice(1)}</text><title>${x.prn} az ${x.az}° el ${x.el}° · ${!x.ok ? 'unhealthy (as broadcast)' : x.tracked ? `tracked, ~${x.c.toFixed(0)} dB-Hz` : `lost, ~${Math.max(0, x.c).toFixed(0)} dB-Hz`}</title></g>`; }).join('')}
    </svg>`;
    el.innerHTML = `<div class="skywrap">${svg}<div class="skyinfo">
        <div class="skybig ${n < 4 ? 'bad' : n < sats.length - 1 ? 'warn' : ''}">${n}<span>/${sats.length}</span></div>
        <div>Galileo tracked at <b>${who}</b>${n < 4 ? '<br><span class="bad">no position fix (needs 4)</span>' : ''}</div>
        <div class="skyleg"><span><i class="trk"></i>tracked</span><span><i class="lost"></i>lost to jamming</span><span><i class="bad"></i>unhealthy</span></div>
      </div></div>
      <p class="muted passnote">Satellite positions and health are real: Galileo broadcast ephemeris for this night (IGS). Per-satellite C/N0 is modelled from elevation minus the post's simulated jamming drop (assumed).</p>`;
  }
  // ----- Real Sentinel-1/2 acquisitions over this field (CDSE catalogue, fetched by sim/cdse_passes.py)
  load(`data/${FIELD.id}/passes.json`).then((P) => {
    const el = document.getElementById('passbody'); if (!el || !P.passes) return;
    const day0 = Date.parse(frames[0].t), ps = P.passes.map((p) => ({ ...p, ms: Date.parse(p.time) }));
    const before = (m) => ps.filter((p) => p.mission === m && p.ms <= day0).sort((a, b) => b.ms - a.ms);
    const fmt = (ms) => new Date(ms + OFF_MIN * 60e3).toISOString().slice(0, 16).replace('T', ' ');
    const ago = (ms) => { const h = (day0 - ms) / 36e5; return h < 48 ? `${Math.round(h)} h before` : `${(h / 24).toFixed(1)} days before`; };
    const gap = (m) => { const t = ps.filter((p) => p.mission === m).map((p) => p.ms).sort((a, b) => a - b); const d = t.slice(1).map((x, k) => (x - t[k]) / 864e5).filter((x) => x > 0.2).sort((a, b) => a - b); return d.length ? d[Math.floor(d.length / 2)] : null; };
    const s1 = before('S1')[0], s2 = before('S2')[0], s2c = before('S2').find((p) => (p.cloud_pct ?? 100) <= 20);
    const g1 = gap('S1'), g2 = gap('S2');
    const span = 30 * 864e5, a0 = day0 - span + 3 * 864e5, a1 = day0 + 3 * 864e5;
    const tick = (p) => `<i class="pt ${p.mission.toLowerCase()}${p.mission === 'S2' && (p.cloud_pct ?? 0) > 60 ? ' cloudy' : ''}" style="left:${((p.ms - a0) / (a1 - a0) * 100).toFixed(1)}%" title="${p.platform} ${fmt(p.ms)}${p.cloud_pct != null ? `, cloud ${p.cloud_pct}%` : ''}${p.orbit_dir ? `, ${p.orbit_dir.toLowerCase()}` : ''}"></i>`;
    // compact: what the operator is looking at and how old it is; the rest folds away
    const t1d = t1Real.features.length ? t1Real.features[0].properties.time.slice(0, 10) : null;
    const t1age = t1d ? Math.round((day0 - Date.parse(t1d)) / 864e5) : null;
    el.innerHTML = `<dl class="passkv brief">
        <dt>Backdrop taken</dt><dd>Summer 2021 (Sentinel-2 cloudless mosaic, 10 m)</dd>
        <dt>You are seeing</dt><dd>Terrain as of 2021${t1d ? `; yellow/green marks = forest change detected in S2 of ${t1d} (${t1age} d old)` : ''}. Tonight is in no image yet.</dd>
      </dl>
      <details class="why"><summary>All passes</summary>
      <dl class="passkv">
        <dt>Last S1 radar pass</dt><dd>${s1 ? `${s1.platform} ${fmt(s1.ms)} · ${ago(s1.ms)} ${DAY0_LABEL}` : '—'}</dd>
        <dt>Last S2 optical pass</dt><dd>${s2 ? `${s2.platform} ${fmt(s2.ms)} · cloud ${s2.cloud_pct ?? '?'}%` : '—'}</dd>
        <dt>Last clear S2 (≤20% cloud)</dt><dd>${s2c ? `${fmt(s2c.ms)} · ${ago(s2c.ms)}` : 'none in window'}</dd>
        <dt>Typical revisit here</dt><dd>S1 ~${g1 ? g1.toFixed(1) : '?'} d · S2 ~${g2 ? g2.toFixed(1) : '?'} d</dd>
      </dl>
      <div class="passstrip">${ps.filter((p) => p.ms >= a0 && p.ms <= a1).map(tick).join('')}<b class="d0" style="left:${((day0 - a0) / (a1 - a0) * 100).toFixed(1)}%"></b></div>
      <div class="passleg"><span><i class="pt s1"></i>S1 radar</span><span><i class="pt s2"></i>S2 optical</span><span><i class="pt s2 cloudy"></i>S2 cloudy</span><span><b class="d0"></b>${DAY0_LABEL}</span></div>
      ${LC.posts ? `<dl class="passkv lc"><dt>Tree cover around posts</dt><dd>median ${Math.round(LC.posts_tree_median)}% within 1 km</dd>${LC.lock_loss ? `<dt>Where the UAV lost the vehicle</dt><dd>tree ${Math.round(LC.lock_loss.shares.tree || 0)}% within 300 m</dd>` : ''}</dl>
      <p class="muted passnote">Land cover: ESA WorldCover 10 m 2021 (from Sentinel-1/2), real. It backs the forest path-loss exponent (n = 2.7, assumed) and the canopy lock-loss in the scenario.</p>` : ''}
      <p class="muted passnote">Real acquisitions over this area from the Copernicus Data Space Ecosystem catalogue, fetched ${P.fetched.slice(0, 10)}. Why T1 is a lagging indicator: the newest 10 m view of a night crossing is the next pass, hours to days later, and optical needs a clear sky.</p></details>`;
    document.getElementById('passes').hidden = false;
  }).catch(() => {});

  // ----- Fleet: every drone base in the field, its drones, their stats and charging state (notional, assumed)
  const FLEET = await load('data/fleet.json').catch(() => null);
  const FSITE = FLEET && FLEET.sites[FIELD.id];
  const fleetLayer = L.layerGroup();
  const fleetMarkers = {};
  if (FSITE) {
    FSITE.bases.forEach((b) => {
      fleetMarkers[b.id] = L.marker([b.pos[1], b.pos[0]], { icon: symIcon(SYM.base(C.friend, 'rgba(0,0,0,.65)'), 20, 14, `${b.id} ${b.name.toUpperCase()}`, true) })
        .bindTooltip('').on('click', () => openFleet(b.id)).addTo(fleetLayer);
    });
    fleetLayer.addTo(map);
    layerCtl.addOverlay(fleetLayer, 'UAV bases (fleet, notional)');
  }
  const FSTATE = { ready: ['READY', 'ok'], charging: ['CHARGING', 'chg'], maintenance: ['MAINTENANCE', 'mnt'], launching: ['LAUNCHING', 'fly'], flight: ['IN FLIGHT', 'fly'], tracking: ['TRACKING', 'fly'], rtb: ['RETURNING', 'fly'] };
  function droneStatus(dr, nowMs, f) {
    const ty = FLEET.types[dr.type];
    const charge = (b0, fromMs) => { const b = Math.min(100, b0 + ty.charge_pct_per_min * Math.max(0, nowMs - fromMs) / 6e4); return b >= 100 ? { st: 'ready', batt: 100 } : { st: 'charging', batt: b, full: (100 - b) / ty.charge_pct_per_min }; };
    if (dr.tasked && f && f.uav && droneTask && nowMs >= Date.parse(droneTask.created)) {
      const u = f.uav;
      if (u.landed) return { ...charge(u.battery_pct, Date.parse(u.landed)), task: droneTask.id };
      const st = u.rtb ? 'rtb' : u.phase === 'launching' ? 'launching' : u.acquired && u.lock ? 'tracking' : 'flight';
      return { st, batt: u.battery_pct ?? 100, task: droneTask.id, pos: u.pos };
    }
    if (dr.state === 'maintenance') return { st: 'maintenance', batt: dr.batt };
    if (dr.state === 'charging') return charge(dr.batt, t0);
    return { st: 'ready', batt: 100 };
  }
  const fleetEl = document.createElement('div');
  fleetEl.id = 'fleetview'; fleetEl.hidden = true;
  document.body.appendChild(fleetEl);
  let fleetNow = { ms: t0, f: null }, fleetSel = null;
  function openFleet(baseId) { if (!FSITE) return; fleetSel = baseId || null; fleetEl.hidden = false; fleetEl.dataset.key = ''; renderFleet(); holoKick(); }
  function closeFleet() { fleetEl.hidden = true; }
  document.getElementById('fleetbtn').onclick = () => (fleetEl.hidden ? openFleet() : closeFleet());
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !fleetEl.hidden) closeFleet(); });
  fleetEl.addEventListener('click', (e) => {
    if (e.target === fleetEl || e.target.closest('.fl-close')) return closeFleet();
    const loc = e.target.closest('[data-locate]');
    if (loc) { const b = FSITE.bases.find((x) => x.id === loc.dataset.locate); closeFleet(); map.setView([b.pos[1], b.pos[0]], Math.max(map.getZoom(), 11)); if (m3 && document.body.classList.contains('is3d')) m3.jumpTo({ center: b.pos }); }
  });
  function renderFleet() {
    if (!FSITE) { document.getElementById('fleetbtn').hidden = true; return; }
    const { ms, f } = fleetNow;
    const rows = FSITE.bases.map((b) => ({ b, ds: b.drones.map((dr) => ({ dr, ty: FLEET.types[dr.type], s: droneStatus(dr, ms, f) })) }));
    const all = rows.flatMap((r) => r.ds);
    const n = (st) => all.filter((x) => x.s.st === st).length;
    const airborne = all.filter((x) => ['launching', 'flight', 'tracking', 'rtb'].includes(x.s.st)).length;
    document.getElementById('fleetsum').textContent = ` ${n('ready')}/${all.length} ready${airborne ? ` · ${airborne} up` : ''}`;
    rows.forEach(({ b, ds }) => fleetMarkers[b.id]?.setTooltipContent(`<b>${b.name}</b> drone base (notional)<br>${ds.map(({ dr, s }) => `${dr.id}: ${FSTATE[s.st][0].toLowerCase()} ${Math.round(s.batt)}%`).join('<br>')}<br><i>click for the fleet view</i>`));
    if (fleetEl.hidden) return;
    const key = `${fleetSel}|${all.map((x) => `${x.s.st}${Math.round(x.s.batt)}`).join()}`;
    if (fleetEl.dataset.key === key) return;
    const fresh = !fleetEl.dataset.key; fleetEl.dataset.key = key;
    const rng = (ty, batt) => ty.cruise_kmh * ty.endurance_min * Math.max(0, batt - ty.reserve_pct) / 100 / 60 / 2;
    const html = `<div class="fl-box">
      <div class="fl-head"><b>Fleet</b><span class="fl-sub">${FIELD.name || FIELD.id} · ${tLocal(ms)} · ${all.length} drones at ${rows.length} bases</span>
        <span class="fl-counts"><i class="ok">${n('ready')} ready</i><i class="chg">${n('charging')} charging</i><i class="fly">${airborne} airborne</i><i class="mnt">${n('maintenance')} maintenance</i></span>
        <button class="fl-close" aria-label="Close fleet view">✕</button></div>
      <div class="fl-grid">${rows.map(({ b, ds }) => `<section class="fl-base${fleetSel === b.id ? ' sel' : ''}">
        <div class="fl-bhead"><b>${b.id} · ${b.name}</b>${b.main ? '<span class="tag">tasking base</span>' : ''}<button data-locate="${b.id}">Show on map</button></div>
        <div class="fl-bsub">${b.pos[1].toFixed(3)}°N ${b.pos[0].toFixed(3)}°E · ${ds.filter((x) => x.s.st === 'ready').length}/${ds.length} ready · charging pads ${ds.length} (assumed)</div>
        ${ds.map(({ dr, ty, s }) => { const [lbl, cls] = FSTATE[s.st]; const bc = s.batt <= 20 ? 'bad' : s.batt <= 40 ? 'warn' : '';
          return `<div class="fl-drone">
          <canvas class="holocv" width="220" height="140" data-type="${dr.type}" data-spin="${cls === 'fly' ? 'fast' : s.st === 'maintenance' ? 'off' : 'slow'}"></canvas>
          <div class="fl-dinfo">
            <div class="fl-drow"><b>${dr.id}</b><span class="chip ${cls}">${lbl}${s.st === 'charging' ? ' ⚡' : ''}</span></div>
            <div class="fl-type">${ty.label}${s.task ? ` · on ${s.task}` : ''}</div>
            <div class="fl-batt ${bc}"><span class="batt"><i style="width:${s.batt}%"></i></span>${Math.round(s.batt)}%${s.st === 'charging' ? ` · full in ${Math.ceil(s.full)} min` : ''}${s.st === 'maintenance' && dr.note ? ` · ${dr.note}` : ''}</div>
            <dl><dt>Range now</dt><dd>${Math.round(rng(ty, s.batt))} km radius</dd><dt>Full range</dt><dd>${Math.round(rng(ty, 100))} km</dd>
              <dt>Endurance</dt><dd>${ty.endurance_min} min</dd><dt>Cruise</dt><dd>${ty.cruise_kmh} km/h</dd>
              <dt>Control</dt><dd>AUTO · manual takeover</dd><dt>Sensors</dt><dd>${ty.sensors.join(', ')}</dd></dl>
          </div></div>`; }).join('')}
      </section>`).join('')}</div>
      <p class="fl-note">${FLEET.comment}</p></div>`;
    const sc = fleetEl.querySelector('.fl-grid')?.scrollTop || 0;
    fleetEl.innerHTML = html;
    if (!fresh) fleetEl.querySelector('.fl-grid').scrollTop = sc;
    if (fresh && fleetSel) fleetEl.querySelector('.fl-base.sel')?.scrollIntoView({ block: 'nearest' });
    holoKick();
  }
  const friendLayer = L.layerGroup().addTo(map);
  layerCtl.addOverlay(friendLayer, 'Friendly forces (blue force tracking)');
  // Settlement masks and public roads from OpenStreetMap, used by the interference filters
  const ctxLayer = L.layerGroup().addTo(map);
  layerCtl.addOverlay(ctxLayer, 'Settlement masks and roads (OSM)');
  load(`data/${FIELD.id}/context.geojson`).then((cg) => {
    cg.features.forEach((ft) => {
      const p = ft.properties;
      if (p.kind === 'road') L.polyline(ft.geometry.coordinates.map(([x, y]) => [y, x]), { color: '#9aa5ae', weight: 1, opacity: 0.45, interactive: false }).addTo(ctxLayer);
      if (p.kind === 'settlement') L.circle([ft.geometry.coordinates[1], ft.geometry.coordinates[0]], { radius: p.r_km * 1000, color: '#c8d3dc', weight: 1, dashArray: '2 3', fillColor: '#c8d3dc', fillOpacity: 0.06 })
        .bindTooltip(`${p.name} (${p.place}): settlement mask, fixes inside need more evidence<br>© OpenStreetMap contributors`).addTo(ctxLayer);
    });
  }).catch(() => {});

  // Blue force tracking: friendlies from their signed, OSNMA-authenticated position reports (simulated).
  // Only a friendly's own declared emitter is ignored; anything else near it is still tracked.
  // patrol markers are kept and moved; they are rebuilt only when their look changes (no flicker)
  const friendMk = new Map();
  function renderFriendlies(f) {
    const seen = new Set();
    (f.friendlies || []).forEach((x) => {
      const ll = L.latLng(x.pos[1], x.pos[0]);
      const col = x.silent ? C.muted : C.friend;
      const tag = x.silent ? `SILENT since ${x.since}` : x.auth === 'UNAUTH' ? 'GNSS jammed: position unauthenticated' : x.cuas ? 'C-UAS on (declared)' : 'OSNMA OK';
      seen.add(x.id);
      const fkey = `${x.silent}|${x.auth}|${tag}`, old = friendMk.get(x.id);
      if (old && old.key === fkey) { old.m.setLatLng(ll); if (old.ring) old.ring.setLatLng(ll); return; }
      if (old) { friendLayer.removeLayer(old.m); if (old.ring) friendLayer.removeLayer(old.ring); }
      const mk = L.marker(ll, { icon: L.divIcon({ className: '', html: `<div class="bft${x.silent ? ' silent' : ''}${x.auth === 'UNAUTH' ? ' unauth' : ''}">${SYM.patrol(col, 'rgba(0,0,0,.55)', x.silent)}<span>${x.short || x.id} · ${tag}</span></div>`, iconSize: [230, (SQUARE ? 20 : 16) * APP6_K], iconAnchor: [10 * APP6_K, (SQUARE ? 10 : 8) * APP6_K] }) })
        .bindTooltip(`${x.label}<br>${x.silent ? `No report since ${x.since}; last known position` : `Signed position report, ${x.auth}`}${x.cuas ? '<br>Declared emitter: counter-UAS jammer ON' : ''}<br>(simulated)`).addTo(friendLayer);
      const ring = x.cuas && !x.silent ? L.circle(ll, { radius: 400, color: C.friend, weight: 1, dashArray: '4 4', fill: false, interactive: false }).addTo(friendLayer) : null;
      friendMk.set(x.id, { m: mk, key: fkey, ring });
    });
    for (const [id, o] of friendMk) if (!seen.has(id)) { friendLayer.removeLayer(o.m); if (o.ring) friendLayer.removeLayer(o.ring); friendMk.delete(id); }
    const b = f.bft;
    const fr0 = b && (f.friendlies || []).find((x) => x.id === b.friendly);
    const bKey = b && f.loc ? `${b.class}|${b.friendly}|${f.loc.lat},${f.loc.lon}|${fr0 ? fr0.pos : ''}` : '';
    if (bKey === renderFriendlies.bKey) return;
    renderFriendlies.bKey = bKey;
    (renderFriendlies.bft || []).forEach((l) => friendLayer.removeLayer(l));
    const keep = new Set(friendLayer.getLayers());
    if (b && f.loc) {
      const fl = L.latLng(f.loc.lat, f.loc.lon);
      const fr = (f.friendlies || []).find((x) => x.id === b.friendly);
      if (b.class === 'friendly_emitter') {
        L.marker(fl, { icon: symIcon(SYM.femitter(C.friend), 20, 20) }).bindTooltip(`Jamming matched to ${b.friendly}'s declared C-UAS: alert suppressed for this emitter only`).addTo(friendLayer);
        L.marker(fl, { icon: L.divIcon({ className: '', html: `<div class="bftnote friend">FRIENDLY EMITTER · ${b.friendly} · suppressed</div>`, iconSize: [200, 14], iconAnchor: [-14, 20] }), interactive: false }).addTo(friendLayer);
      } else if (b.class === 'unknown_near_friendly') {
        L.marker(fl, { icon: symIcon(SYM.hvehicle(C.hostile, 'rgba(0,0,0,.55)'), 18, 22) })
          .bindTooltip(`Unknown jammer next to ${b.friendly}: not a declared friendly emitter, tracked as hostile`).addTo(friendLayer);
        if (fr) L.polyline([fl, L.latLng(fr.pos[1], fr.pos[0])], { color: C.hostile, weight: 1.5, dashArray: '3 4', interactive: false }).addTo(friendLayer);
        L.marker(fl, { icon: L.divIcon({ className: '', html: `<div class="bftnote hostile">UNKNOWN JAMMER NEAR ${b.friendly} · crew alerted</div>`, iconSize: [240, 14], iconAnchor: [-14, 20] }), interactive: false }).addTo(friendLayer);
      }
    }
    renderFriendlies.bft = friendLayer.getLayers().filter((l) => !keep.has(l));
  }

  let cardKey = '';
  function renderCards(nowMs, f) {
    const tasks = events.filter((e) => e.properties.type === 'tasking' && e.ms <= nowMs);
    const u = f.uav;
    const state = tasks.map((e) => {
      const d = e.properties.details;
      const conf = events.find((c) => c.properties.type === 'confirmation' && c.properties.details.result === 'CONFIRMED' && c.properties.details.task === d.id && c.ms <= nowMs);
      return { e, d, conf };
    });
    const key = state.map((x) => `${x.d.id}:${!!x.conf}`).join('|');
    if (key !== cardKey) {
      cardKey = key;
      taskLayer.clearLayers();
      document.getElementById('tasking').hidden = !tasks.length;
      if (!tasks.length) cardsEl.innerHTML = '';
      else cardsEl.innerHTML = state.map(({ d, conf }) => {
        L.polygon(d.aoi.map(([x, y]) => [y, x]), { color: C.hostile, weight: conf ? 2.5 : 1.5, dashArray: conf ? null : '5 4', fillOpacity: conf ? 0.12 : 0.05 }).bindTooltip(`Tasking AOI ${d.id}`).addTo(taskLayer);
        const [clon, clat] = conf ? conf.geometry.coordinates : d.aoi_center;
        const thumb = d.chosen === 'drone' ? '<div id="uavfeed"></div>' : (conf ? `<div class="thumb"><img src="${tileUrl(clat, clon, 17)}" alt=""><span class="lbl">Example image (Esri basemap), not a capture</span></div>` : '');
        const pl = d.drone.payload;
        const payload = pl ? `<ul class="payload">${['eo', 'thermal', 'lidar', 'rf'].filter((k) => pl[k]).map((k) => `<li data-s="${k}"><b>${pl[k].label}</b> ${pl[k].use}${pl[k].detect_km ? `, ~${pl[k].detect_km} km` : ''}${pl[k].range_km ? `, ~${pl[k].range_km} km range` : ''}</li>`).join('')}</ul>` : '';
        return `<div class="card${conf ? ' done' : ''}">
          <div class="row"><b>${d.id}: ${d.responders ? 'Patrol + UAV' : d.chosen === 'drone' ? 'UAV' : 'VHR satellite'}</b><span class="status ${conf ? 'confirmed' : 'pending'}" id="tkstatus"></span></div>
          ${d.responders ? `<ul class="resp">${d.responders.slice().sort((a, b) => a.eta_min - b.eta_min).map((r, k) => `<li><b>${k ? 'Also' : 'Primary'}:</b> ${r.label}, ETA ~${r.eta_min} min</li>`).join('')}<li><b>Verification:</b> UAV (below)</li></ul>` : ''}
          <p class="tti" id="tti"></p>
          <p>${conf ? conf.properties.details.finding : d.reason}</p>
          ${d.responders ? `<p class="muted">${d.responder_note}</p>` : ''}
          ${d.chosen === 'drone' ? UAV_CARD() : ''}
          ${thumb}
          ${payload}
          <details><summary>Details</summary>
            <p>Why this asset: ${d.choice_reason}</p>
            <p>Created ${hhmm(d.created)}. ${d.drone.base_name}, ${d.drone.launch_min} min launch, ${d.drone.cruise_kmh} km/h, ~1 km night detection for vehicles, ~0.4 km for a person radius (all assumed).</p>
            <p>Sequence: the UAV flies to the intercept, its onboard thermal detector finds the vehicle and auto-tracks it (no manual flying; the operator can take over), the operator confirms from the feed, and from then on the UAV track is the position source. Near the jammer the UAV has no GNSS and navigates visual-inertially.</p>
            <p>Path prediction: Kalman filter on the fixes, path follows the T1 track when the vehicle is on it, corridor is 2σ. The UAV flies to the earliest point on that path it can reach and retargets on every new fix.</p>
            ${conf ? `<p>Why tasked: ${d.reason}</p>` : ''}
            <p>Alternative: ${d.satellite.label}. ${d.satellite.note}</p>
          </details>
          <div class="hitl"><b>Operator control</b> <span class="muted">(human in the loop)</span>
            <div class="hrow">Launch: approved by the operator at ${hhmm(d.created)} <span class="muted">(the system proposes, a person decides; simulated)</span></div>
            <div class="hrow" id="hitl-state">${OP.recall ? `<b class="warn">UAV recalled by the operator at ${OP.recall}</b>` : OP.verdict ? `Operator verdict: <b>${OP.verdict}</b>` : ''}</div>
            <div class="btns"><button data-act="recall" data-id="${d.id}" class="danger">Abort / Recall UAV</button>
              <button data-act="v-confirm" data-id="${d.id}">Confirm</button><button data-act="v-notperson" data-id="${d.id}">Not a person</button><button data-act="v-unsure" data-id="${d.id}">Unsure</button></div></div>
          <div class="btns"><button data-act="t3" data-id="${d.id}">UAV sensor view</button><button data-act="sat" data-id="${d.id}">Show satellite option</button></div>
        </div>`;
      }).join('');
      cardsEl.querySelectorAll('button[data-act]').forEach((b) => b.addEventListener('click', () => {
        const d = state.find((x) => x.d.id === b.dataset.id).d;
        const act = b.dataset.act, now = hhmm(frames[cur].t);
        if (act === 'recall') { OP.recall = now; OP.recallMs = Date.parse(frames[cur].t); setTimeout(() => { const c = cur; cur = -1; show(c, false); }, 0); }
        else if (act.startsWith('v-')) OP.verdict = { 'v-confirm': `confirmed at ${now}`, 'v-notperson': `not a person (cleared) at ${now}: the tasking is closed and logged as a CLEARED label`, 'v-unsure': `unsure at ${now}: the UAV keeps watching, no action` }[act];
        if (act === 'recall' || act.startsWith('v-')) { const el = document.getElementById('hitl-state'); if (el) el.innerHTML = OP.recall ? `<b class="warn">UAV recalled by the operator at ${OP.recall}</b>: flying back to base` : `Operator verdict: <b>${OP.verdict}</b>`; return; }
        if (act === 't3') openT3(); else satPass(d);
      }));
    }
    const stEl = document.getElementById('tkstatus');
    if (stEl && u) {
      stEl.textContent = u.landed ? 'Released, UAV landed' : u.rtb ? 'Released, UAV returning to base' : u.acquired ? (u.lock ? (u.confirmed ? 'Confirmed, auto-tracking' : 'Auto-tracking, operator to confirm') : 'Lock lost, reacquiring')
        : u.phase === 'launching' ? 'Launching'
        : u.phase.startsWith('searching') ? 'Searching corridor'
        : u.intercept_eta ? `Intercept in ${mmss(Date.parse(u.intercept_eta) - nowMs)}` : 'Searching';
      if (u.gnss === 'DENIED' && u.phase !== 'launching' && !u.landed) stEl.textContent += ' · GNSS denied';
    }

    const tkd = state.find((x) => x.d.chosen === 'drone');
    renderUavStat(u, f, tkd && tkd.d, nowMs);
    renderFeed2(u);
    updateSens(f);

    droneTask = tkd ? tkd.d : null;
    renderDrone(u, nowMs);
  }
  let droneTask = null;
  // Flight model for display. The simulator gives the UAV's track position every 30 s; this adds how a real
  // multirotor flies it: vertical take-off and climb to the assumed 300 m, transit, a slow ~300 m orbit
  // around the target while auto-tracking (cameras stare at the target from a circle), and a descent and
  // landing on return. Deterministic in time, so replay and the trail match. Orbit and climb are assumptions.
  const ORBIT_M = 300, ORBIT_S = 90, CLIMB_S = 45, LAND_KM = 1.5;
  const offM = ([lon, lat], dx, dy) => [lon + dx / (111320 * Math.cos(lat * Math.PI / 180)), lat + dy / 111320];
  function flightPos(u, ms) {
    const d = droneTask; if (!u || !d) return null;
    const ready = Date.parse(d.created) + d.drone.launch_min * 6e4;
    let pos = u.pos, alt = 1, mode = 'transit';
    if (u.landed) { alt = 0; mode = 'landed'; }
    else if (u.rtb) {
      const k = kmBetween(d.drone.base, u.pos) / LAND_KM;
      alt = Math.max(0, Math.min(1, k)); mode = k < 1 ? 'landing' : 'return';
    } else if (u.phase === 'launching' || ms < ready + CLIMB_S * 1e3) {
      alt = Math.max(0, Math.min(1, (ms - (ready - 15e3)) / (CLIMB_S * 1e3)));
      mode = alt <= 0 ? 'on pad' : 'climb';
    } else if (u.acquired && u.lock) {
      const a = (ms / 1000) * 2 * Math.PI / ORBIT_S;
      pos = offM(u.pos, ORBIT_M * Math.sin(a), ORBIT_M * Math.cos(a)); mode = 'orbit';
    } else if ((u.phase || '').startsWith('search')) mode = 'search';
    else if (u.acquired) mode = 'reacquire';
    return { pos, alt, mode };
  }
  // attitude from motion: heading follows the velocity, nose pitches down with speed, banks into turns
  const FLT = { pos: null, ms: 0, hdg: 0, pitch: 0, bank: 0 };
  function flightState(u, ms) {
    const fp = flightPos(u, ms); if (!fp) return null;
    if (FLT.pos && ms > FLT.ms) {
      const dt = (ms - FLT.ms) / 1000, lat = fp.pos[1];
      const dx = (fp.pos[0] - FLT.pos[0]) * 111320 * Math.cos(lat * Math.PI / 180), dy = (fp.pos[1] - FLT.pos[1]) * 111320;
      const v = Math.hypot(dx, dy) / dt;
      if (v > 0.5) {
        const want = Math.atan2(dx, dy), dh = Math.atan2(Math.sin(want - FLT.hdg), Math.cos(want - FLT.hdg));
        const step = Math.max(-1, Math.min(1, dh)) * Math.min(1, dt * 1.5);
        FLT.hdg += step;
        FLT.bank += (Math.max(-1, Math.min(1, (step / Math.max(dt, 1e-3)) * 2.5)) - FLT.bank) * Math.min(1, dt * 2);
      } else FLT.bank *= 0.9;
      FLT.pitch += (Math.min(1, v / 25) - FLT.pitch) * Math.min(1, dt * 2);
    } else if (FLT.pos && ms < FLT.ms) { FLT.bank = 0; } // seeked backwards
    FLT.pos = fp.pos; FLT.ms = ms;
    return { ...fp, hdg: FLT.hdg, pitch: fp.alt > 0 ? FLT.pitch : 0, bank: fp.alt > 0 ? FLT.bank : 0 };
  }
  // trail: where the UAV has been, sampled from the recorded steps (and the same flight model)
  function flightTrail(ms) {
    if (!droneTask) return [];
    const i = Math.max(0, Math.min(frames.length - 1, Math.floor((ms - t0) / stepMs))), out = [];
    for (let k = Math.max(0, i - 90); k <= i; k++) {
      const u = withRecall(frames[k]).uav; if (!u) continue;
      const m = Date.parse(frames[k].t); const fp = flightPos(u, m); if (fp) out.push(fp);
      if (k < i) for (const q of [0.33, 0.66]) { const u2 = withRecall(frames[k + 1]).uav; if (u2 && fp) { const m2 = m + q * stepMs, f2 = flightPos({ ...u, pos: [u.pos[0] + (u2.pos[0] - u.pos[0]) * q, u.pos[1] + (u2.pos[1] - u.pos[1]) * q] }, m2); if (f2) out.push(f2); } }
    }
    return out;
  }
  const OP = { recall: null, recallMs: null, verdict: null };  // operator decisions in this session (human in the loop)
  // Abort / Recall: from the recall moment the UAV flies straight back to its base at cruise speed and lands
  // (computed here, on top of the recorded flight); the target is then held by the ground posts only.
  function withRecall(f) {
    if (f && !f.track) {  // a track that drops out for a step or two stays on the map (coasting) instead of vanishing
      const k = Math.floor(((f.ms ?? Date.parse(f.t)) - t0) / stepMs);
      for (let b = 1; b <= 3; b++) { const p = frames[k - b]; if (p && p.track) { f = { ...f, track: { ...p.track, source: 'coasting', via: undefined } }; break; } }
    }
    if (!OP.recallMs || !f || !f.uav || !droneTask) return f;
    const ms = f.ms ?? Date.parse(f.t);
    if (ms < OP.recallMs) return f;
    const k = Math.max(0, Math.min(frames.length - 1, Math.floor((OP.recallMs - t0) / stepMs)));
    const u0 = frames[k].uav || f.uav, base = droneTask.drone.base;
    const dist = kmBetween(u0.pos, base), flown = droneTask.drone.cruise_kmh * (ms - OP.recallMs) / 3.6e6;
    const q = dist > 0 ? Math.min(1, flown / dist) : 1;
    const pos = [u0.pos[0] + (base[0] - u0.pos[0]) * q, u0.pos[1] + (base[1] - u0.pos[1]) * q];
    const landed = q >= 1 ? new Date(OP.recallMs + dist / droneTask.drone.cruise_kmh * 3.6e6).toISOString() : null;
    const uav = { ...f.uav, pos, rtb: f.uav.rtb || new Date(OP.recallMs).toISOString(), landed, lock: false, acquired: f.uav.acquired, intercept_eta: null,
      phase: landed ? 'landed (recalled by the operator)' : 'returning to base (recalled by the operator)' };
    const track = f.track && f.track.source === 'uav' ? { ...f.track, source: 'coasting' } : f.track;
    return { ...f, uav, track };
  }
  // UAV layers are kept and moved in place (no clear-and-recreate at 10 Hz: fewer DOM nodes and 3D markers rebuilt)
  const DR = { stat: '', trail: null, det: null, mk: null, mkKey: '', tip: '', ix: '', ixLine: null, ixMk: null };
  function renderDrone(u, ms) {
    // UAVs (positions come from the simulator)
    if (!(droneTask && u)) { if (DR.stat) { droneLayer.clearLayers(); Object.assign(DR, { stat: '', trail: null, det: null, mk: null, mkKey: '', tip: '', ix: '', ixLine: null, ixMk: null }); } return; }
    const d = droneTask;
    const base = L.latLng(d.drone.base[1], d.drone.base[0]);
    const statKey = `${d.drone.base}|${d.drone.cruise_kmh}|${FSITE ? 1 : 0}`;
    if (statKey !== DR.stat) {
      droneLayer.clearLayers(); Object.assign(DR, { trail: null, det: null, mk: null, mkKey: '', tip: '', ix: '', ixLine: null, ixMk: null });
      DR.stat = statKey;
      if (!FSITE) L.marker(base, { icon: baseIcon }).bindTooltip(`UAV base: ${d.drone.base_name} (assumed)`).addTo(droneLayer);
      const R = uavRange(d.drone);
      L.circle(base, { radius: R.radius * 1000, color: '#ffffff', weight: 1.2, opacity: 0.45, dashArray: '2 6', fill: false }).bindTooltip(`UAV operating radius ~${Math.round(R.radius)} km (assumed: ${R.e} min endurance at ${d.drone.cruise_kmh} km/h, out and back, ${R.r}% reserve)`, { sticky: true }).addTo(droneLayer);
    }
    const t = ms ?? Date.parse(frames[cur]?.t || frames[0].t);
    const fp = flightPos(u, t) || { pos: u.pos, mode: 'transit' };
    const pos = L.latLng(fp.pos[1], fp.pos[0]);
    const trail = flightTrail(t).filter((q) => q.alt > 0).map((q) => [q.pos[1], q.pos[0]]);
    if (trail.length > 1) {
      if (!DR.trail) DR.trail = L.polyline([], { color: '#ffffff', weight: 1.6, opacity: 0.55, interactive: false }).addTo(droneLayer);
      DR.trail.setLatLngs([...trail, pos]);
    } else if (DR.trail) { droneLayer.removeLayer(DR.trail); DR.trail = null; }
    // intercept leg: rebuilt only when the intercept point or its label changes; the line follows the UAV
    const ixKey = u.intercept && !u.acquired ? `${u.intercept}|${u.intercept_eta}|${u.intercept_r_km}|${u.retargets}` : '';
    if (ixKey !== DR.ix) {
      if (DR.ixLine) droneLayer.removeLayer(DR.ixLine);
      if (DR.ixMk) droneLayer.removeLayer(DR.ixMk);
      DR.ixLine = DR.ixMk = null; DR.ix = ixKey;
      if (ixKey) {
        const ip = L.latLng(u.intercept[1], u.intercept[0]);
        DR.ixLine = L.polyline([pos, ip], { color: '#ffffff', weight: 2, dashArray: '2 7', opacity: 0.9 }).addTo(droneLayer);
        DR.ixMk = L.marker(ip, { icon: symIcon(SYM.intercept('#ffffff'), 18, 18, `INTERCEPT ${u.intercept_eta ? hhmm(u.intercept_eta) : ''}`) })
          .bindTooltip(`Intercept point on the predicted path<br>±${u.intercept_r_km} km (2σ), retargeted ${u.retargets}×`).addTo(droneLayer);
      }
    } else if (DR.ixLine) DR.ixLine.setLatLngs([pos, DR.ixMk.getLatLng()]);
    const col = C.friend;
    if (!u.rtb) {
      if (!DR.det) DR.det = L.circle(pos, { radius: 1000, color: col, weight: 1, dashArray: '3 4', fillOpacity: 0.05 }).bindTooltip('Assumed night detection radius ~1 km (EO/IR)').addTo(droneLayer);
      else DR.det.setLatLng(pos);
    } else if (DR.det) { droneLayer.removeLayer(DR.det); DR.det = null; }
    const mkKey = u.acquired ? 'ok' : '';
    const tip = `UAV ${u.phase} · flight: ${fp.mode}${u.sensor ? `<br>Sensor: ${u.sensor_why}` : ''}<br>GNSS ${u.gnss === 'DENIED' ? 'denied by the jammer: navigating visual-inertial' : 'OK'}`;
    if (!DR.mk) { DR.mk = L.marker(pos, { icon: uavIcon(mkKey) }).bindTooltip(tip).addTo(droneLayer); DR.mkKey = mkKey; DR.tip = tip; }
    else {
      DR.mk.setLatLng(pos);
      if (DR.mkKey !== mkKey) { DR.mkKey = mkKey; DR.mk.setIcon(uavIcon(mkKey)); }
      if (DR.tip !== tip) { DR.tip = tip; DR.mk.setTooltipContent(tip); }
    }
  }

  // UAV status block in the T3 card: wireframe model + live stats (all from the simulator; airframe and figures assumed)
  let uavInfoOpen = false;  // collapsed by default: the primary, verification and ETA lines come first
  try { uavInfoOpen = localStorage.getItem('lg-uavinfo') === '1'; } catch (e) { /* storage blocked */ }
  document.addEventListener('click', (e) => {
    const b = e.target.closest('.uavtoggle'); if (!b) return;
    uavInfoOpen = !uavInfoOpen;
    try { localStorage.setItem('lg-uavinfo', uavInfoOpen ? '1' : '0'); } catch (err) { /* ignore */ }
    document.querySelectorAll('.uavstat').forEach((el) => el.classList.toggle('closed', !uavInfoOpen));
    holoKick();
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) holoKick(); });
  const UAV_CARD = () => `<button class="uavtoggle" aria-label="Show or hide drone info"><span>Drone info</span><i></i></button><div class="uavstat${uavInfoOpen ? '' : ' closed'}">
    <div class="holo"><canvas class="uavmodel" width="480" height="220"></canvas><span class="hololbl">HOLO · LG-UAV</span></div>
    <div class="uavspec"><div class="uavname">LG-UAV · VTOL quadcopter <span class="sim">assumed airframe</span></div><dl id="uavkv"></dl><div class="uavfoot">Simulated. * assumed values, not a product spec.</div></div>
  </div>`;
  // Holographic black-and-white wireframe of the quadcopter, rotating on a canvas (no WebGL needed).
  const HOLO = { lock: false, idle: false, landed: false, raf: 0 };
  function holoLoop(ts) {
    HOLO.raf = 0;
    const cvs = [...document.querySelectorAll('canvas.uavmodel, canvas.holocv')].filter((c) => c.offsetParent);
    if (!cvs.length || document.hidden) return;  // nothing on screen: stop; holoKick restarts it
    HOLO.raf = requestAnimationFrame(holoLoop);
    cvs.forEach((cv, n) => drawHolo(cv, ts / 1000 + n * 1.7, cv.classList.contains('uavmodel') ? HOLO
      : { type: cv.dataset.type, lock: false, idle: cv.dataset.spin !== 'fast', landed: cv.dataset.spin === 'off' }));
  }
  const holoKick = () => { if (!HOLO.raf) HOLO.raf = requestAnimationFrame(holoLoop); };
  function drawHolo(cv, t, HOLO) {
    // crisp at any screen density, like the boot globe: draw in CSS pixels on a devicePixelRatio-sized canvas
    const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
    if (!W || !H) return;
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
    const g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
    // fixed three-quarter view (no turntable): the image holds still and only flickers slightly
    const fw = HOLO.type === 'fw', yaw = fw ? 0.55 : 0.62, pitch = 0.52, S = Math.min(H / 15, W / 24) * (fw ? 0.8 : 1), cx = W / 2, cy = H / 2 + H / 7;
    const P = ([x, y, z]) => {
      const x1 = x * Math.cos(yaw) - z * Math.sin(yaw), z1 = x * Math.sin(yaw) + z * Math.cos(yaw);
      const y2 = y * Math.cos(pitch) + z1 * Math.sin(pitch), z2 = -y * Math.sin(pitch) + z1 * Math.cos(pitch); // camera above, looking down
      const k = 1 / (1 + z2 * 0.03);
      return [cx + x1 * S * k, cy - y2 * S * k, z2];
    };
    // subtle flicker: a faint shimmer plus a short dip every few seconds
    const glitch = (t % 4.3) < 0.07 ? 0.55 : 1;
    const flick = (0.94 + 0.06 * Math.sin(t * 31) * Math.sin(t * 9.7)) * glitch;
    const base = HOLO.lock ? 1 : 0.88;
    const jit = glitch < 1 ? 1.2 : 0; // tiny horizontal tear during the dip
    // halo behind the model
    const hg = g.createRadialGradient(cx, cy, 0, cx, cy, Math.max(W, H) * 0.55);
    hg.addColorStop(0, 'rgba(255,255,255,0.07)'); hg.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = hg; g.fillRect(0, 0, W, H);
    g.lineCap = 'round'; g.lineJoin = 'round';
    const lw = Math.max(0.6, S / 9); // line weight scales with the model
    // segments shaded by depth: near side bright, far side faint (as on the globe)
    const seg = (pts, a = 1, w = 1.4, close = false) => {
      const q = pts.map(P); if (close) q.push(q[0]);
      for (let k = 1; k < q.length; k++) {
        const z = (q[k - 1][2] + q[k][2]) / 2, depth = Math.max(0.3, Math.min(1, 0.65 - z * 0.06));
        g.beginPath(); g.moveTo(q[k - 1][0] + jit, q[k - 1][1]); g.lineTo(q[k][0] + jit, q[k][1]);
        g.strokeStyle = `rgba(255,255,255,${(a * base * flick * depth).toFixed(3)})`; g.lineWidth = w * lw * 0.62; g.stroke();
      }
    };
    const ring = (c, r, y, n = 28) => Array.from({ length: n + 1 }, (_, k) => [c[0] + r * Math.cos(k / n * 2 * Math.PI), y, c[1] + r * Math.sin(k / n * 2 * Math.PI)]);
    const spinning = !(HOLO.idle || HOLO.landed);
    g.shadowColor = 'rgba(255,255,255,0.6)'; g.shadowBlur = 2.5;
    // shared modelling helpers (units ~ dm; x right, y up, z forward)
    const K = {
      seg, ring, t, o: HOLO, spinning,
      // loft: closed cross-sections along z, joined by longitudinal lines
      loft(st, n = 12, a = 1) {
        const secs = st.map(([z, rx, ry, yc, sq = 2.2]) => Array.from({ length: n }, (_, k) => {
          const th = (k / n) * 2 * Math.PI, c = Math.cos(th), s_ = Math.sin(th);
          return [rx * Math.sign(c) * Math.abs(c) ** (2 / sq), yc + ry * Math.sign(s_) * Math.abs(s_) ** (2 / sq), z];
        }));
        secs.forEach((q, k) => seg(q, a * (k === 0 || k === secs.length - 1 ? 0.9 : 0.55), 0.9, true));
        for (let k = 0; k < n; k++) seg(secs.map((q) => q[k]), a * 0.7, 1);
      },
      box(x0, x1, y0, y1, z0, z1, a = 0.8) {
        const c = [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]], d = c.map(([x, , z]) => [x, y1, z]);
        seg(c, a, 1, true); seg(d, a, 1, true); c.forEach((p, k) => seg([p, d[k]], a * 0.8, 1));
      },
      // tube between two points: 4 longitudinal lines + rings
      tube(p0, p1, r, a = 1, rings = [0, 0.5, 1]) {
        const v = [p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]], L = Math.hypot(...v), u = v.map((x) => x / L);
        let n1 = Math.abs(u[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0];
        const cr = (a_, b_) => [a_[1] * b_[2] - a_[2] * b_[1], a_[2] * b_[0] - a_[0] * b_[2], a_[0] * b_[1] - a_[1] * b_[0]];
        const e1 = cr(u, n1), m1 = Math.hypot(...e1), E1 = e1.map((x) => x / m1), E2 = cr(u, E1);
        const at = (f, th) => p0.map((x, k) => x + v[k] * f + r * (Math.cos(th) * E1[k] + Math.sin(th) * E2[k]));
        [0, 1, 2, 3].forEach((q) => seg([at(0, q * Math.PI / 2), at(1, q * Math.PI / 2)], a * (q % 2 ? 0.6 : 1), 1));
        rings.forEach((f) => seg(Array.from({ length: 13 }, (_, k) => at(f, (k / 12) * 2 * Math.PI)), a * 0.7, 0.8));
      },
      cyl(cx_, cz, r, y0, y1, n = 10, a = 1) {
        seg(ring([cx_, cz], r, y0, 20), a, 1); seg(ring([cx_, cz], r, y1, 20), a, 1);
        for (let k = 0; k < n; k++) { const th = (k / n) * 2 * Math.PI; seg([[cx_ + r * Math.cos(th), y0, cz + r * Math.sin(th)], [cx_ + r * Math.cos(th), y1, cz + r * Math.sin(th)]], a * 0.5, 0.8); }
      },
      sphere(c, r, a = 1) {
        const n = 18;
        seg(Array.from({ length: n + 1 }, (_, k) => [c[0] + r * Math.cos(k / n * 2 * Math.PI), c[1] + r * Math.sin(k / n * 2 * Math.PI), c[2]]), a, 1);
        seg(Array.from({ length: n + 1 }, (_, k) => [c[0], c[1] + r * Math.sin(k / n * 2 * Math.PI), c[2] + r * Math.cos(k / n * 2 * Math.PI)]), a * 0.7, 1);
        seg(Array.from({ length: n + 1 }, (_, k) => [c[0] + r * Math.cos(k / n * 2 * Math.PI), c[1], c[2] + r * Math.sin(k / n * 2 * Math.PI)]), a * 0.7, 1);
      },
      // two-blade propeller: tapered, slightly twisted blades; a faint blur disc while spinning
      prop(c, y, R, ang, a = 1) {
        if (spinning) seg(ring([c[0], c[1]], R, y, 40), 0.22 * a, 0.8);
        [0, Math.PI].forEach((off) => {
          const th = ang + off, ch = [0.18, 0.34, 0.38, 0.3, 0.16];
          const lead = [], trail = [];
          ch.forEach((w, k) => {
            const r = 0.35 + (R - 0.35) * (k / (ch.length - 1)), cx_ = c[0] + r * Math.cos(th), cz = c[1] + r * Math.sin(th);
            const tx = -Math.sin(th), tz = Math.cos(th), tw = 0.12 * (1 - k / ch.length);
            lead.push([cx_ + tx * w, y + tw, cz + tz * w]); trail.push([cx_ - tx * w * 0.8, y - tw, cz - tz * w * 0.8]);
          });
          seg([...lead, ...trail.reverse()], a, 1.1, true);
        });
        seg(ring([c[0], c[1]], 0.22, y + 0.05, 10), a, 1);
      },
    };
    // faint ground grid with the drone's shadow footprint below
    const gy = HOLO.type === 'fw' ? -3.2 : -3.4;
    for (let k = -4; k <= 4; k++) { seg([[k * 2.5, gy, -10], [k * 2.5, gy, 10]], 0.08, 0.8); seg([[-10, gy, k * 2.5], [10, gy, k * 2.5]], 0.08, 0.8); }
    seg(ring([0, 0], 6.8, gy, 48), 0.18, 0.8);
    (HOLO.type === 'fw' ? drawFW : drawQuad)(K, gy);
    finishHolo(g, W, H, t);
  }
  // detailed quadcopter: lofted body, battery, GPS mast, carbon arms with hinges, motor bells, tapered props,
  // skid landing gear, 2-axis camera gimbal under the nose
  function drawQuad(K, gy) {
    const { seg, ring, t, o, spinning } = K;
    K.loft([[-2.6, 0.9, 0.45, 0.2], [-1.8, 1.45, 0.7, 0.25], [0, 1.6, 0.8, 0.3], [1.8, 1.4, 0.72, 0.28], [2.7, 0.85, 0.5, 0.2], [3.1, 0.35, 0.28, 0.15]], 14);
    K.box(-0.9, 0.9, 1.05, 1.55, -1.9, 0.9, 0.75); // battery pack
    for (let z = -1.5; z <= 0.6; z += 0.7) seg([[-0.9, 1.55, z], [0.9, 1.55, z]], 0.35, 0.8); // pack ribs
    seg([[0, 1.55, -2.1], [0, 2.9, -2.1]], 0.9, 1); K.cyl(0, -2.1, 0.45, 2.9, 3.15, 8, 0.9); // GPS mast + puck
    seg([[0.7, 0.9, -2.4], [1.1, 2.3, -3.0]], 0.6, 0.8); seg([[-0.7, 0.9, -2.4], [-1.1, 2.3, -3.0]], 0.6, 0.8); // radio antennas
    seg([[-0.5, 0.45, 3.05], [0.5, 0.45, 3.05], [0.5, 0.05, 3.1], [-0.5, 0.05, 3.1]], 0.9, 0.9, true); // forward sensor window
    const arms = [[4.9, 4.4], [-4.9, 4.4], [-4.9, -4.4], [4.9, -4.4]];
    arms.forEach(([x, z], k) => {
      const root = [Math.sign(x) * 1.3, 0.35, Math.sign(z) * 1.2], tip = [x, 0.55, z];
      K.tube(root, tip, 0.2, 1, [0, 0.32, 0.36, 1]); // hinge at a third
      K.cyl(x, z, 0.52, 0.55, 1.15, 10, 1); // motor stator can
      seg(ring([x, z], 0.42, 1.3, 16), 0.9, 1); seg([[x, 1.15, z], [x, 1.45, z]], 0.9, 1); // bell + shaft
      seg([[x, 0.55, z], [x, 0.1, z]], 0.5, 0.8); seg(ring([x, z], 0.16, 0.1, 8), 0.6, 0.8); // LED pod under the motor
      const sp = (spinning ? t * 24 : 0.5) * (k % 2 ? -1 : 1) + k * 0.9;
      K.prop([x, z], 1.45, 2.7, sp);
    });
    // skid landing gear
    [-1.7, 1.7].forEach((x) => {
      seg([[x, -2.5, -2.3], [x, -2.5, 2.2], [x, -2.2, 2.7]], 0.85, 1.1);
      seg([[Math.sign(x) * 0.9, -0.2, -1.2], [x, -2.5, -1.4]], 0.7, 1); seg([[Math.sign(x) * 0.9, -0.2, 1.2], [x, -2.5, 1.4]], 0.7, 1);
    });
    seg([[-1.7, -2.5, -1.4], [1.7, -2.5, -1.4]], 0.35, 0.8); seg([[-1.7, -2.5, 1.4], [1.7, -2.5, 1.4]], 0.35, 0.8);
    // 2-axis gimbal + camera ball
    seg([[0, -0.15, 1.9], [0, -0.55, 1.9]], 0.8, 1); seg([[-0.75, -0.55, 1.9], [0.75, -0.55, 1.9], [0.75, -1.15, 1.9]], 0.8, 1); seg([[-0.75, -0.55, 1.9], [-0.75, -1.15, 1.9]], 0.8, 1);
    K.sphere([0, -1.15, 1.9], 0.62, 1); seg(ring([0, 2.5], 0.26, -1.15, 12).map(([x, y, z]) => [x, y + (z - 2.5), 2.5]), 1, 1); // lens
    if (!o.landed) { const a = o.lock ? 0.5 : 0.18; [[-2.4, -1.4], [2.4, -1.4], [2.4, 3.6], [-2.4, 3.6]].forEach(([x, z]) => seg([[0, -1.3, 2.3], [x, gy, z + 2]], a, 0.8)); seg([[-2.4, gy, 0.6], [2.4, gy, 0.6], [2.4, gy, 5.6], [-2.4, gy, 5.6]], a, 0.8, true); }
  }
  // detailed fixed-wing VTOL: lofted fuselage, tapered wing with ribs, ailerons and winglets, twin booms with
  // four lift motors, twin-fin tail with stabiliser, pusher motor, nose gimbal
  function drawFW(K, gy) {
    const { seg, ring, t, o, spinning } = K;
    K.loft([[7.0, 0.12, 0.12, 0.3], [6.2, 0.6, 0.55, 0.35], [4.8, 0.9, 0.85, 0.45], [2.5, 1.0, 0.95, 0.5], [0, 0.95, 0.9, 0.45], [-2.5, 0.7, 0.7, 0.4], [-4.6, 0.42, 0.45, 0.4], [-5.6, 0.3, 0.3, 0.4]], 12);
    seg([[-0.45, 1.25, 4.6], [0.45, 1.25, 4.6], [0.4, 1.3, 2.6], [-0.4, 1.3, 2.6]], 0.8, 0.9, true); // payload hatch
    // wing: root chord 2.4, tip chord 1.2, slight sweep and dihedral
    const W_ = (sx) => { const tipY = 1.65; return { le: [[0, 1.35, 1.7], [sx * 9.5, tipY, 0.9]], te: [[0, 1.35, -0.7], [sx * 9.5, tipY, -0.3]] }; };
    [-1, 1].forEach((sx) => {
      const w = W_(sx);
      seg([w.le[0], w.le[1], w.te[1], w.te[0]], 1, 1.3);
      for (let k = 1; k < 8; k++) { const f = k / 8; seg([[sx * 9.5 * f, 1.35 + 0.3 * f, 1.7 - 0.8 * f], [sx * 9.5 * f, 1.35 + 0.3 * f, -0.7 + 0.4 * f]], 0.35, 0.8); } // ribs
      seg([[0, 1.45, 0.9], [sx * 9.5, 1.7, 0.45]], 0.45, 0.8); // spar
      seg([[sx * 5.2, 1.55, -0.48], [sx * 9.2, 1.64, -0.08]], 0.75, 0.9); // aileron hinge
      seg([[sx * 9.5, 1.65, 0.9], [sx * 9.9, 2.6, 0.3], [sx * 9.9, 2.6, -0.1], [sx * 9.5, 1.65, -0.3]], 0.85, 1); // winglet
    });
    // twin booms with lift motors fore and aft
    [-3.4, 3.4].forEach((x, i) => {
      K.tube([x, 1.3, 4.8], [x, 1.3, -6.2], 0.18, 1, [0, 0.2, 0.75, 1]);
      [[x, 4.8], [x, -4.2]].forEach(([mx, mz], k) => {
        K.cyl(mx, mz, 0.45, 1.3, 1.85, 8, 1); seg([[mx, 1.85, mz], [mx, 2.05, mz]], 0.9, 1);
        K.prop([mx, mz], 2.05, 2.1, (spinning ? t * 24 : 0.4) * ((i + k) % 2 ? -1 : 1) + i + k);
      });
      seg([[x, 1.3, -5.2], [x, 3.4, -6.3], [x, 3.4, -6.9], [x, 1.3, -6.4]], 0.95, 1.1); // vertical fin
      seg([[x, 2.0, -6.4], [x, 3.2, -6.95]], 0.4, 0.8); // rudder hinge
    });
    seg([[-3.4, 3.2, -6.2], [3.4, 3.2, -6.2], [3.4, 3.2, -6.9], [-3.4, 3.2, -6.9]], 0.95, 1.1, true); // stabiliser
    seg([[-3.4, 3.2, -6.55], [3.4, 3.2, -6.55]], 0.4, 0.8); // elevator hinge
    // pusher motor and prop at the tail
    K.cyl(0, -5.9, 0.32, 0.25, 0.65, 8, 0.9);
    const pp = spinning ? t * 30 : 0.4;
    seg(Array.from({ length: 5 }, (_, k) => [1.5 * Math.cos(pp) * (k / 4 * 2 - 1), 0.45 + 1.5 * Math.sin(pp) * (k / 4 * 2 - 1), -6.2]), 1, 1.2);
    if (spinning) seg(Array.from({ length: 41 }, (_, k) => [1.5 * Math.cos(k / 40 * 2 * Math.PI), 0.45 + 1.5 * Math.sin(k / 40 * 2 * Math.PI), -6.2]), 0.2, 0.8);
    // nose gimbal + skids
    K.sphere([0, -0.5, 5.4], 0.5, 1);
    [-0.9, 0.9].forEach((x) => { seg([[x, -2.4, -1.5], [x, -2.4, 3.2]], 0.7, 1); seg([[x * 0.6, -0.3, 2.2], [x, -2.4, 2.2]], 0.6, 0.9); seg([[x * 0.6, -0.3, -0.8], [x, -2.4, -0.8]], 0.6, 0.9); });
  }
  function finishHolo(g, W, H, t) {
    g.shadowBlur = 0;
    // scanlines + sweep
    g.fillStyle = 'rgba(0,0,0,0.16)'; for (let y = 0; y < H; y += 2) g.fillRect(0, y, W, 0.5); // fine scanlines
  }
  // operating range from the assumed endurance: out-and-back radius keeping the reserve
  const uavRange = (dr) => { const e = dr.endurance_min || 90, r = dr.reserve_pct ?? 20; return { e, r, radius: dr.cruise_kmh * e * (1 - r / 100) / 60 / 2 }; };
  function renderUavStat(u, f, d, nowMs) {
    const el = document.getElementById('uavkv'); if (!el || !u || !d) return;
    holoKick();
    const i = frames.indexOf(f), pf = i > 0 ? frames[i - 1].uav : null;
    const gs = pf && pf.pos ? kmBetween(pf.pos, u.pos) / (stepMs / 3.6e6) : 0;
    const air = u.air_min != null ? u.air_min * 6e4 : nowMs - Date.parse(d.created) - d.drone.launch_min * 6e4;
    const phase = u.landed ? 'Landed at base' : u.rtb ? 'Returning to base' : u.phase === 'launching' ? 'Launching' : u.acquired ? (u.lock ? 'Tracking target' : 'Reacquiring') : (u.phase || '').startsWith('search') ? 'Searching' : 'Transit to intercept';
    const ctrl = u.landed ? 'AUTO · on ground' : u.rtb ? 'AUTO · return-to-base' : u.phase === 'launching' ? 'AUTO · launch sequence' : u.acquired ? 'AUTO · onboard auto-track' : 'AUTO · autopilot to intercept';
    const bp = u.battery_pct ?? 100, bcls = bp <= 20 ? 'bad' : bp <= 40 ? 'warn' : '';
    const batt = `<span class="batt ${bcls}"><i style="width:${bp}%"></i></span>${bp}%*`;
    const ground = u.phase === 'launching' || u.landed;
    const row = (k, v, cls = '') => `<dt>${k}</dt><dd class="${cls}">${v}</dd>`;
    el.innerHTML = [
      row('Status', phase, u.acquired && u.lock && !u.rtb ? 'ok' : ''),
      row('Control', `${ctrl} <span class="sub">· manual takeover available</span>`),
      row('Battery', batt, bcls),
      (() => { const R = uavRange(d.drone), left = Math.max(0, (bp - R.r) / 100 * R.e * d.drone.cruise_kmh / 60), home = kmBetween(d.drone.base, u.pos), spare = left - home;
        return row('Range', `${Math.round(R.radius)} km radius* <span class="sub">${Math.round(left)} km flight left · ${spare >= 0 ? `${Math.round(spare)} km spare after return` : 'must return now'}</span>`, spare < 5 ? 'warn' : ''); })(),
      row('Ground speed', ground ? '—' : `${Math.round(gs)} km/h`),
      row('Altitude', ground ? '—' : '~300 m AGL*'),
      row('Flight time', air > 0 ? mmss(air) : '—'),
      row('From base', `${kmBetween(d.drone.base, u.pos).toFixed(1)} km`),
      u.rtb ? row('ETA base', u.landed ? 'landed' : `${Math.max(1, Math.round(kmBetween(d.drone.base, u.pos) / d.drone.cruise_kmh * 60))} min`)
        : row(u.acquired ? 'Geolocation' : 'To intercept', u.acquired ? `±${d.drone.geolocation_sigma_m || 25} m (1σ)*` : u.intercept ? `${kmBetween(u.pos, u.intercept).toFixed(1)} km` : '—'),
      row('Sensor', u.sensor && !ground && !u.rtb ? SENSOR_NAME[u.sensor] || u.sensor.toUpperCase() : 'EO/IR standby'),
      row('Navigation', ground ? 'Pre-flight / on ground' : u.gnss === 'DENIED' ? 'GNSS denied · VIO' : 'GNSS + OSNMA', u.gnss === 'DENIED' && !ground ? 'warn' : ''),
    ].join('');
    Object.assign(HOLO, { lock: !!(u.acquired && u.lock && !u.rtb), idle: u.phase === 'launching', landed: !!u.landed });
  }

  // live UAV feed: stand-in imagery styled by the active sensor (thermal / EO / LiDAR), clearly labelled
  let feedKey = '';
  const SENSOR_NAME = { thermal: 'THERMAL IR', eo: 'EO DAY CAMERA', lidar: 'LIDAR' };
  function renderFeed2(u) {
    const el = document.getElementById('uavfeed');
    document.querySelectorAll('.payload li').forEach((li) => li.classList.toggle('on', !!u && li.dataset.s === u.sensor));
    if (!el) return;
    const show = u && !u.rtb && (u.acquired || (u.phase || '').startsWith('search'));
    const key = show ? `${u.sensor}:${u.lock}:${u.acquired ? 1 : 0}` : '';
    if (key === feedKey) return;
    feedKey = key;
    if (!show) { el.innerHTML = ''; return; }
    const [lon, lat] = u.pos;
    const why = u.sensor_why || '';
    const status = u.lock ? 'TARGET LOCKED · AUTO-TRACK' : u.acquired ? 'NO TARGET · REACQUIRING' : 'SCANNING';
    if (u.sensor === 'lidar' && u.lock) {
      el.innerHTML = `<div class="thumb feed lidar"><canvas width="320" height="120"></canvas><span class="mode">${SENSOR_NAME.lidar} · ${status}</span><span class="lbl">Synthetic point cloud, stand-in, not a capture</span></div>`;
      const cv = el.querySelector('canvas'), g = cv.getContext('2d');
      g.fillStyle = '#05080b'; g.fillRect(0, 0, 320, 120);
      let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
      const col = (h) => `hsl(${220 - 200 * h}, 90%, ${35 + 30 * h}%)`;
      for (let i = 0; i < 2600; i++) { // ground returns + canopy returns
        const x = rnd() * 320, y = rnd() * 120, canopy = rnd() < 0.45;
        g.fillStyle = col(canopy ? 0.6 + 0.4 * rnd() : 0.1 * rnd()); g.fillRect(x, y, 1.4, 1.4);
      }
      for (let i = 0; i < 260; i++) { // vehicle-shaped cluster under the canopy
        const x = 140 + rnd() * 40, y = 50 + rnd() * 18;
        g.fillStyle = col(0.3 + 0.08 * rnd()); g.fillRect(x, y, 1.6, 1.6);
      }
      g.strokeStyle = '#49c47e'; g.strokeRect(134, 44, 52, 30);
    } else {
      const cls = u.sensor === 'eo' ? 'eo' : 'thermal';
      el.innerHTML = `<div class="thumb feed ${cls}${u.lock ? '' : ' lost'}"><img src="${tileUrl(lat, lon, 17)}" alt=""><span class="${u.lock ? 'box' : 'cross'}"></span>${u.lock && cls === 'thermal' ? '<span class="hot"></span>' : ''}<span class="mode">${SENSOR_NAME[u.sensor] || 'SENSOR'} · ${status}</span><span class="lbl">Stand-in: Esri basemap ${cls === 'thermal' ? 'filtered to look thermal' : ''}, not a capture</span></div>`;
    }
    if (why) el.insertAdjacentHTML('beforeend', `<p class="feedwhy">Sensor: ${why}</p>`);
  }

  // track + prediction: estimated position, predicted path with widening 2σ corridor, +5/+10/+15 min marks
  let trkMk = null, trkKey = '';
  function renderTrack(f, slow = true) {
    const tr = f.track;
    if (!tr) { predLayer.clearLayers(); trkMk = null; trkKey = ''; return; }
    const uavSrc0 = tr.source === 'uav', atSea0 = TL.meta.site.id === 'blacksea' && !inAoi(tr.pos);
    const key = `${uavSrc0}|${atSea0}|${tr.source}|${tr.phase || ''}`;
    if (trkMk && key === trkKey) trkMk.setLatLng([tr.pos[1], tr.pos[0]]);
    if (!slow && trkMk && key === trkKey) return;
    // rebuild the prediction cone, but keep the target marker itself: recreating it every tick made it flicker
    predLayer.eachLayer((l) => { if (l !== trkMk) predLayer.removeLayer(l); });
    const radarOnly = f.loc && f.loc.kind === 'bb';  // only the existing radar holds it: no Lineguard cone yet
    const path = tr.path.map(([x, y]) => L.latLng(y, x));
    const rAt = (i) => { const p = [{ t: 0, r: tr.sigma_km * 2 }, ...tr.pred.map((q) => ({ t: q.t_min, r: q.r_km }))]; for (let k = 1; k < p.length; k++) if (i <= p[k].t) { const a = p[k - 1], b = p[k]; return a.r + (b.r - a.r) * (i - a.t) / (b.t - a.t); } return p[p.length - 1].r; };
    const left = [], right = [];
    path.forEach((p, i) => {
      const a = path[Math.max(0, i - 1)], b = path[Math.min(path.length - 1, i + 1)];
      let dx = (b.lng - a.lng) * Math.cos(p.lat * Math.PI / 180), dy = b.lat - a.lat;
      const n = Math.hypot(dx, dy) || 1; dx /= n; dy /= n;
      const r = rAt(i) / 111.32;
      left.push(L.latLng(p.lat + dx * r, p.lng - dy * r / Math.cos(p.lat * Math.PI / 180)));
      right.push(L.latLng(p.lat - dx * r, p.lng + dy * r / Math.cos(p.lat * Math.PI / 180)));
    });
    if (!radarOnly) L.polygon([...left, ...right.reverse()], { stroke: false, fillColor: C.hostile, fillOpacity: 0.10, interactive: false }).addTo(predLayer);
    L.polyline(path, { color: C.hostile, weight: 2, dashArray: '6 6' }).bindTooltip(`Predicted path (${tr.pred[0].how === 'road' ? 'follows the roads and known channels' : tr.pred[0].how === 'track' ? 'follows the T1 track' : 'straight line'}), ${tr.speed_kmh} km/h, heading ${tr.heading_deg}°`).addTo(predLayer);
    if (tr.source !== 'uav' && !radarOnly) tr.pred.forEach((q, qi) => {
      const ll = L.latLng(q.pos[1], q.pos[0]);
      L.circle(ll, { radius: q.r_km * 1000, color: C.hostile, weight: 1, fill: false, opacity: 0.5, interactive: false }).addTo(predLayer);
      L.marker(ll, { icon: L.divIcon({ className: '', html: `<div class="sym">${SYM.pred(C.hostile)}${qi === tr.pred.length - 1 ? `<span class="lbl pm">+${q.t_min}′</span>` : ''}</div>`, iconSize: [10, 10], iconAnchor: [5, 5] }) })
        .bindTooltip(`Predicted position +${q.t_min} min, ±${q.r_km} km (2σ)`).addTo(predLayer);
    });
    const uavSrc = tr.source === 'uav';
    const atSea = tr.phase ? tr.phase === 'Boat inbound' : TL.meta.site.id === 'blacksea' && !inAoi(tr.pos);
    const tfill = uavSrc ? C.hostile : 'rgba(0,0,0,.7)';
    const tsym = atSea ? SYM.hboat(C.hostile, tfill) : SYM.hvehicle(C.hostile, tfill);
    if (trkMk && key === trkKey) return;  // same look: the marker stays as it is
    if (trkMk) predLayer.removeLayer(trkMk);
    trkKey = key;
    const ticon = symIcon(tsym, 18, atSea ? 18 : 22, tr.phase ? tr.phase.toUpperCase() : atSea ? 'BOAT' : (uavSrc ? '' : 'TRK'));
    ticon.options.className = 'trkmk';
    trkMk = L.marker([tr.pos[1], tr.pos[0]], { icon: ticon })
      .bindTooltip(`Tracked vehicle, source: ${uavSrc ? 'UAV auto-track' : tr.source === 'posts' ? 'ground posts' : 'none (coasting)'}<br>Kalman filter, ${tr.fixes} fixes, ±${(tr.sigma_km * 2).toFixed(2)} km`).addTo(predLayer);
  }

  // satellite option: pass + high-res tile drop
  let satTimer;
  function satPass(d) {
    clearInterval(satTimer); satLayer.clearLayers();
    // show the drop over the 10 m Sentinel-2 view so the resolution jump is visible
    IMG.show('s2', 1);
    const c = L.latLng(d.aoi_center[1], d.aoi_center[0]);
    const from = L.latLng(c.lat + 0.6, c.lng + 0.12), to = L.latLng(c.lat - 0.6, c.lng - 0.12); // descending sun-synchronous-like track
    map.fitBounds(L.latLngBounds([L.latLng(c.lat + 0.25, c.lng - 0.3), L.latLng(c.lat - 0.25, c.lng + 0.3)]), { ...PAD(), animate: false });
    L.polyline([from, to], { color: C.t3, weight: 1.5, dashArray: '4 6' }).bindTooltip('Satellite ground track (illustrative)').addTo(satLayer);
    const sat = L.marker(from, { icon: L.divIcon({ className: '', html: `<div class="sym">${SYM.sat(C.friend)}<span class="lbl">VHR SAT</span></div>`, iconSize: [22 * APP6_K, (SQUARE ? 22 : 14) * APP6_K], iconAnchor: [11 * APP6_K, (SQUARE ? 11 : 7) * APP6_K] }) }).addTo(satLayer);
    const t0 = performance.now(), dur = 3000;
    satTimer = setInterval(() => {
      const f = Math.min(1, (performance.now() - t0) / dur);
      sat.setLatLng(lerp(from, to, f));
      if (f >= 0.5 && !satLayer.tile) {
        const b = L.latLngBounds([L.latLng(c.lat - 0.011, c.lng - 0.015), L.latLng(c.lat + 0.011, c.lng + 0.015)]);
        satLayer.tile = b;
        L.rectangle(b, { color: C.t3, weight: 2, fill: false }).bindTooltip('VHR tile: EXAMPLE (Esri World Imagery), not a tasked capture').addTo(satLayer);
      }
      if (f >= 1) {
        clearInterval(satTimer); satLayer.removeLayer(sat); satLayer.tile = null;
        const vb = L.latLngBounds([L.latLng(c.lat - 0.011, c.lng - 0.015), L.latLng(c.lat + 0.011, c.lng + 0.015)]);
        if (!map.getPane('vhr')) map.createPane('vhr').style.zIndex = 350;
        map.setView(c, 14, { animate: false });
        L.tileLayer(ESRI, { bounds: vb, maxZoom: 19, maxNativeZoom: 18, pane: 'vhr' }).addTo(satLayer);
        L.popup({ autoPan: false }).setLatLng(L.latLng(c.lat + 0.011, c.lng)).setContent(`<b>VHR satellite option</b><br>${d.satellite.note}`).openOn(map);
      }
    }, 40);
  }

  // UAV sensor view: live view from the UAV, by sensor (auto = what the system picked)
  // The 2D sensor view opens at once; the 3D camera starts in parallel and its tab is offered only if it
  // draws a frame within 2 s (no WebGL, a headless browser or a projector laptop must never hang the modal)
  let sm, sensSel = 'auto', sensOpen = false, sensFrame = null, lidarKey = '';
  let cam3dState = 'idle'; // idle | starting | ready | failed
  const tab3d = document.querySelector('#senstabs button[data-s="cam3d"]');
  const hasWebGL = (() => { try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch (e) { return false; } })();
  const fail3d = (why) => {
    cam3dState = 'failed'; tab3d.hidden = true;
    if (sensSel === 'cam3d') sensSel = 'auto';
    document.getElementById('sensauto').textContent = `3D unavailable (${why}): showing the 2D sensor view.`;
    if (sensFrame) updateSens(sensFrame, true);
  };
  function start3d() {
    if (cam3dState !== 'idle') return;
    if (!hasWebGL) { fail3d('no WebGL'); return; }
    cam3dState = 'starting'; tab3d.disabled = true; tab3d.textContent = 'Live 3D camera (starting…)';
    const timer = setTimeout(() => { if (cam3dState === 'starting') fail3d('no frame within 2 s'); }, 2000);
    loadML().then(() => {
      try { initCam(); } catch (e) { clearTimeout(timer); fail3d('camera could not start'); return; }
      if (!cam) { clearTimeout(timer); fail3d('camera could not start'); return; }
      cam.once('render', () => {
        if (cam3dState !== 'starting') return;
        clearTimeout(timer); cam3dState = 'ready'; tab3d.disabled = false; tab3d.textContent = 'Live 3D camera';
      });
      cam.on('error', () => { if (cam3dState === 'starting') { clearTimeout(timer); fail3d('camera error'); } });
    }).catch(() => { clearTimeout(timer); fail3d('3D library did not load'); });
  }
  const SENS_LABEL = { eo: 'EO DAY CAMERA', thermal: 'THERMAL IR', lidar: 'LIDAR' };
  document.querySelectorAll('#senstabs button').forEach((b) => b.addEventListener('click', () => { sensSel = b.dataset.s; lidarKey = ''; if (sensFrame) updateSens(sensFrame); }));
  function openT3() {
    document.getElementById('modal').hidden = false;
    sensOpen = true;
    if (!sm) {
      sm = L.map('sensmap', { zoomControl: true, attributionControl: true, minZoom: 14, maxZoom: 19 });
      sm.on('zoomend', () => { sizeMarks(); lidarKey = ''; if (sensFrame) updateSens(sensFrame); });
      const tl = L.tileLayer(ESRI, { attribution: 'Esri World Imagery (stand-in for the UAV camera)', maxZoom: 19, maxNativeZoom: 18 }).addTo(sm);
      document.getElementById('sensmap').dataset.loading = '1'; // placeholder text until the first imagery tile arrives
      tl.on('load tileload', () => { delete document.getElementById('sensmap').dataset.loading; });
    }
    start3d();
    setTimeout(() => { sm.invalidateSize(); if (cam) cam.resize(); if (sensFrame) updateSens(sensFrame, true); }, 50);
  }
  // Everything in the sensor view is sized in metres on the ground, so the target, lock box and
  // imagery scale together at every zoom level and in every mode.
  const VEH_M = [5, 2.5], BOX_M = [14, 9];   // vehicle footprint, lock box (metres)
  const mPerPx = () => 156543.03392 * Math.cos(sm.getCenter().lat * Math.PI / 180) / 2 ** sm.getZoom();
  function sizeMarks() {
    const k = 1 / mPerPx();
    const set = (id, w, h) => { const e = document.getElementById(id); e.style.width = `${Math.max(6, w * k)}px`; e.style.height = `${Math.max(4, h * k)}px`; e.style.margin = `${-Math.max(4, h * k) / 2}px 0 0 ${-Math.max(6, w * k) / 2}px`; };
    set('sensbox', BOX_M[0], BOX_M[1]);
    set('senshot', VEH_M[0], VEH_M[1]);
  }
  function drawLidar(cv, withTarget) {
    const dpr = window.devicePixelRatio || 1;
    const W = cv.clientWidth, H = cv.clientHeight;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.fillStyle = '#05080b'; g.fillRect(0, 0, W, H);
    const mpp = mPerPx(), k = 1 / mpp;
    // returns are generated in ground metres around the view centre, then projected with the map scale
    let seed = 11; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const col = (z) => `hsl(${220 - 200 * z}, 90%, ${32 + 32 * z}%)`;
    const halfW = (W / 2) * mpp, halfH = (H / 2) * mpp;
    const dens = 0.9; // returns per m² shown (capped for speed)
    const n = Math.min(26000, Math.round(4 * halfW * halfH * dens));
    const dot = Math.max(1.2, Math.min(3, 0.35 * k));
    for (let i = 0; i < n; i++) {
      const x = (rnd() * 2 - 1) * halfW, y = (rnd() * 2 - 1) * halfH, canopy = rnd() < 0.5;
      g.fillStyle = col(canopy ? 0.6 + 0.4 * rnd() : 0.12 * rnd()); g.fillRect(W / 2 + x * k, H / 2 + y * k, dot, dot);
    }
    const track = Math.round(Math.min(6000, 2 * Math.max(halfW, halfH) * 4 * dens * 1.5));
    for (let i = 0; i < track; i++) { // 4 m wide track under the canopy, running through the centre
      const along = (rnd() * 2 - 1) * Math.max(halfW, halfH), across = (rnd() * 2 - 1) * 2;
      g.fillStyle = col(0.22 + 0.08 * rnd()); g.fillRect(W / 2 + (along * 0.8 + across * 0.6) * k, H / 2 + (-along * 0.6 + across * 0.8) * k, dot, dot);
    }
    if (withTarget) {
      for (let i = 0; i < 700; i++) {
        const x = (rnd() - 0.5) * VEH_M[0], y = (rnd() - 0.5) * VEH_M[1];
        g.fillStyle = col(0.36 + 0.06 * rnd()); g.fillRect(W / 2 + x * k, H / 2 + y * k, dot, dot);
      }
      g.strokeStyle = '#49c47e'; g.lineWidth = 1.5;
      g.strokeRect(W / 2 - BOX_M[0] * k / 2, H / 2 - BOX_M[1] * k / 2, BOX_M[0] * k, BOX_M[1] * k);
    }
  }
  // ---- Live 3D camera: the gimbal camera's view, rendered on Copernicus DEM terrain from the UAV's
  // simulated position and altitude. Where it looks depends on the flight phase: ahead while climbing and in
  // transit, panning while searching, locked on the vehicle while orbiting it, down at the pad when landing.
  let cam = null, camReady = false, camMk = null, camHdg = null;
  function initCam() {
    if (cam || !window.maplibregl) return;
    const b = map._demBounds || map.options.maxBounds;
    cam = new maplibregl.Map({
      container: 'senscam', interactive: false, attributionControl: { compact: true }, fadeDuration: 0, maxPitch: 85,
      pixelRatio: Math.min(window.devicePixelRatio || 1, 1.5), center: map.getCenter(), zoom: 14, pitch: 60,
      style: { version: 8, sources: {
        img: { type: 'raster', tiles: [ESRI], tileSize: 256, maxzoom: 18, attribution: 'Esri World Imagery (stand-in for the camera)' },
        dem: { type: 'raster-dem', tiles: [new URL('data/dem/{z}/{x}/{y}.png', location.href).href.replace(/%7B/g, '{').replace(/%7D/g, '}')], encoding: 'terrarium', tileSize: 256, minzoom: 8, maxzoom: 11, bounds: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], attribution: 'Copernicus DEM GLO-30' },
      }, layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#0b0f12' } }, { id: 'img', type: 'raster', source: 'img' }], terrain: { source: 'dem', exaggeration: 1 }, sky: {} },
    });
    cam.on('load', () => { camReady = true; if (sensFrame) updateCam(sensFrame); });
    cam.once('idle', () => document.querySelector('#senscam .maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show'));
    const el = document.createElement('div'); el.className = 'camhot';
    camMk = new maplibregl.Marker({ element: el }).setLngLat(map.getCenter()).addTo(cam);
  }
  const fwd = ([lon, lat], hdg, m) => offM([lon, lat], m * Math.sin(hdg), m * Math.cos(hdg));
  function updateCam(f) {
    if (!cam || !camReady || sensSel !== 'cam3d') return;
    const u = f.uav, ms = f.ms ?? Date.parse(f.t), fp = u && flightPos(u, ms), d = droneTask;
    const hud = document.getElementById('senshud');
    if (!fp || !d) { hud.textContent = 'No UAV tasked yet'; return; }
    const tgt = f.track ? f.track.pos : u.intercept || u.pos;
    // heading: toward where the UAV is going (eased), so the view turns like the airframe
    const aim = fp.mode === 'orbit' || fp.mode === 'reacquire' ? tgt : fp.mode === 'return' || fp.mode === 'landing' ? d.drone.base : (u.intercept || tgt);
    const want = Math.atan2((aim[0] - fp.pos[0]) * Math.cos(fp.pos[1] * Math.PI / 180), aim[1] - fp.pos[1]);
    camHdg = camHdg == null ? want : camHdg + Math.atan2(Math.sin(want - camHdg), Math.cos(want - camHdg)) * 0.12;
    const ground = (ll) => (cam.queryTerrainElevation ? cam.queryTerrainElevation(ll) || 0 : 0);
    let alt = UAV_AGL * fp.alt, look, lookAlt = 0, status;
    if (fp.mode === 'on pad' || fp.mode === 'landed') { alt = 25; look = fwd(fp.pos, camHdg, 400); status = fp.mode === 'landed' ? 'ON PAD · CHARGING' : 'ON PAD · PRE-FLIGHT'; }
    else if (fp.mode === 'climb') { look = fwd(fp.pos, camHdg, 2500); lookAlt = alt * 0.6; status = `CLIMBING · ${Math.round(alt)} m`; }
    else if (fp.mode === 'search') { const sw = Math.sin(ms / 4000) * 0.7; look = fwd(fp.pos, camHdg + sw, 900); status = 'SEARCHING · GIMBAL SWEEP'; }
    else if (fp.mode === 'orbit') { look = tgt; status = 'TARGET LOCKED · ORBIT ~300 m'; }
    else if (fp.mode === 'reacquire') { look = tgt; status = 'LOCK LOST · REACQUIRING'; }
    else if (fp.mode === 'landing') { look = d.drone.base; status = `LANDING · ${Math.round(alt)} m`; }
    else { look = fwd(fp.pos, camHdg, 1400); status = fp.mode === 'return' ? 'RETURNING TO BASE' : 'TRANSIT TO INTERCEPT'; }
    const g0 = ground({ lng: fp.pos[0], lat: fp.pos[1] }), g1 = ground({ lng: look[0], lat: look[1] });
    try {
      const o = cam.calculateCameraOptionsFromTo(new maplibregl.LngLat(fp.pos[0], fp.pos[1]), g0 + Math.max(15, alt), new maplibregl.LngLat(look[0], look[1]), g1 + lookAlt);
      cam.jumpTo(o);
    } catch (e) { cam.jumpTo({ center: look, bearing: camHdg * 180 / Math.PI, pitch: 65, zoom: 15 }); }
    const sees = fp.mode === 'orbit';
    // the thermal signature shows only when the camera could really see the vehicle: within the
    // detector's range, a clear line over the Copernicus DEM terrain, and not hidden under canopy
    let visible = false;
    if (f.track && fp.mode !== 'on pad' && fp.mode !== 'landed' && u.sensor !== 'lidar') {
      const pl = d.drone.payload || {}, rng = ((pl.thermal && pl.thermal.detect_km) || 1.5) * 1000;
      const dist = cam.getCenter ? new maplibregl.LngLat(fp.pos[0], fp.pos[1]).distanceTo(new maplibregl.LngLat(tgt[0], tgt[1])) : Infinity;
      if (dist <= rng) {
        const h0 = g0 + Math.max(15, alt), h1 = ground({ lng: tgt[0], lat: tgt[1] }) + 2;
        visible = true;
        for (let k = 1; k < 24 && visible; k++) {
          const q = k / 24, lng = fp.pos[0] + (tgt[0] - fp.pos[0]) * q, lat = fp.pos[1] + (tgt[1] - fp.pos[1]) * q;
          if (ground({ lng, lat }) > h0 + (h1 - h0) * q) visible = false;
        }
      }
    }
    camMk.setLngLat(tgt); camMk.getElement().style.display = visible ? '' : 'none';
    const night = u.sensor !== 'eo';
    const wrap = document.getElementById('senswrap');
    wrap.className = `cam3d ${night ? 'thermal' : 'eo'}${sees ? ' lock' : ''}`;
    const hdgDeg = Math.round(((camHdg * 180 / Math.PI) + 360) % 360);
    hud.innerHTML = `<b>LIVE 3D · ${night ? 'THERMAL IR' : 'EO'}</b> · ${status} · ALT ${Math.round(alt)} m AGL · HDG ${String(hdgDeg).padStart(3, '0')}° · GNSS ${u.gnss === 'DENIED' ? 'DENIED (VIO)' : 'OK'} · ${hhmm(f.t)}`;
    document.getElementById('sensauto').textContent = '';
    document.getElementById('sensnote').textContent = 'Simulated camera: the view is rendered from the UAV\'s simulated position and altitude over Copernicus DEM terrain with Esri imagery (filtered to look thermal at night). The orbit, climb and gimbal motion are assumptions, not a capture.';
  }
  function updateSens(f, recenter) {
    sensFrame = f;
    if (sensOpen && sensSel === 'cam3d' && cam3dState === 'ready') {
      document.querySelectorAll('#senstabs button').forEach((b) => b.classList.toggle('on', b.dataset.s === sensSel));
      document.getElementById('senswrap').className = 'cam3d';
      return updateCam(f);
    }
    if (sensSel === 'cam3d') sensSel = 'auto';  // 3D not ready: stay on the 2D view
    if (!sensOpen || !sm) return;
    const u = f.uav, tr = f.track;
    const wrap = document.getElementById('senswrap'), hud = document.getElementById('senshud'), note = document.getElementById('sensnote');
    document.querySelectorAll('#senstabs button').forEach((b) => b.classList.toggle('on', b.dataset.s === sensSel));
    if (!u || u.phase === 'launching') {
      wrap.className = 'off'; hud.textContent = u ? 'UAV launching' : 'No UAV tasked yet';
      document.getElementById('sensauto').textContent = ''; note.textContent = ''; return;
    }
    const mode = sensSel === 'auto' ? (u.sensor || 'thermal') : sensSel;
    const night = u.sensor !== 'eo';
    const occluded = u.sensor === 'lidar'; // the simulator switches to LiDAR when the canopy hides the vehicle
    const sees = u.acquired && u.lock && (mode === 'lidar' ? occluded || true : !occluded);
    const ctr = sees && tr ? L.latLng(tr.pos[1], tr.pos[0]) : L.latLng(u.pos[1], u.pos[0]);
    sm.setView(ctr, recenter ? 18 : sm.getZoom() || 18, { animate: false });
    wrap.className = mode + (mode === 'eo' && night ? ' dark' : '') + (sees ? ' lock' : '');
    document.getElementById('sensauto').textContent = `Auto pick now: ${SENS_LABEL[u.sensor] || '–'}${u.sensor_why ? ` (${u.sensor_why})` : ''}${cam3dState === 'failed' ? ' · 3D unavailable: showing the 2D sensor view' : ''}`;
    sizeMarks();
    if (mode === 'lidar') {
      const key = `${sees}:${sm.getZoom()}`;
      if (key !== lidarKey) { lidarKey = key; drawLidar(document.getElementById('senslidar'), sees); }
    }
    const status = sees ? 'TARGET LOCKED · AUTO-TRACK' : u.acquired ? 'NO TARGET IN VIEW' : 'SCANNING';
    hud.innerHTML = `<b>${SENS_LABEL[mode]}</b> · ${status} · GNSS ${u.gnss === 'DENIED' ? 'DENIED (visual-inertial nav)' : 'OK'} · ${hhmm(f.t)}`;
    const pl = (TL.events.find((e) => e.properties.type === 'tasking') || {}).properties?.details?.drone?.payload || {};
    const spec = pl[mode] ? `${pl[mode].label}: ${pl[mode].use}${pl[mode].detect_km ? `, ~${pl[mode].detect_km} km` : ''}${pl[mode].range_km ? `, ~${pl[mode].range_km} km range` : ''} (assumed).` : '';
    const why = mode === 'eo' && night ? ' At night the EO camera sees almost nothing, which is why the system uses thermal.'
      : mode === 'thermal' && occluded ? ' The vehicle is under tree cover, so thermal loses it; the system switches to LiDAR.' : '';
    note.textContent = `${spec}${why} Imagery is a stand-in (Esri basemap${mode === 'thermal' ? ' filtered to look thermal' : ''}${mode === 'lidar' ? '; LiDAR is a synthetic point cloud' : ''}), not a capture.`;
  }
  const closeSens = () => { document.getElementById('modal').hidden = true; document.getElementById('modal').classList.remove('fs'); sensOpen = false; };
  document.getElementById('modal-close').onclick = closeSens;
  document.getElementById('modal').addEventListener('click', (e) => { if (e.target.id === 'modal') closeSens(); }); // click outside the box
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !document.fullscreenElement && !document.getElementById('modal').classList.contains('fs') && !document.getElementById('modal').hidden) closeSens(); });
  // full-screen live view: the browser's Fullscreen API on the view itself, with a CSS fallback
  {
    const wrap = document.getElementById('senswrap'), modal = document.getElementById('modal'), btn = document.getElementById('sensfull');
    const refit = () => setTimeout(() => { if (sm) sm.invalidateSize(); if (cam) cam.resize(); lidarKey = ''; if (sensFrame) updateSens(sensFrame, true); }, 60);
    btn.onclick = () => {
      if (document.fullscreenElement || modal.classList.contains('fs')) { if (document.fullscreenElement) document.exitFullscreen(); modal.classList.remove('fs'); refit(); return; }
      modal.classList.add('fs'); refit();  // fills the window at once; real full screen on top where the browser allows it
      if (wrap.requestFullscreen) wrap.requestFullscreen().then(refit).catch(() => {});
    };
    document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement) modal.classList.remove('fs'); refit(); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && modal.classList.contains('fs')) { modal.classList.remove('fs'); refit(); } });
  }

  // --------------------------------------------------------- render ---
  let lastCells = {};
  // ------------------------------------------------------------- 3D view ---
  // MapLibre with terrain (AWS Terrain Tiles, Terrarium encoding) and Esri imagery draped on it.
  // Overlays mirror the 2D map and follow playback.
  let m3 = null, m3ready = false, last3 = null;
  const fc = (features) => ({ type: 'FeatureCollection', features });
  const pt = (lon, lat, props) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties: props || {} });
  function init3d() {
    const c = map.getCenter();
    m3 = new maplibregl.Map({
      container: 'map3d', center: focus3d(), zoom: Math.max(11, map.getZoom() + 1), pitch: 68, bearing: -20, maxPitch: 80,
      fadeDuration: 0, pixelRatio: Math.min(window.devicePixelRatio || 1, 1.5), // cap the render resolution on HiDPI screens
      maxBounds: [[map.options.maxBounds.getWest(), map.options.maxBounds.getSouth()], [map.options.maxBounds.getEast(), map.options.maxBounds.getNorth()]],
      attributionControl: { compact: true },
      style: {
        version: 8,
        glyphs: 'https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf',
        sources: {
          sat: { type: 'raster', tiles: [ESRI], tileSize: 256, maxzoom: 18, attribution: 'Esri World Imagery' },
          s2: { type: 'raster', tiles: ['https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2021_3857/default/g/{z}/{y}/{x}.jpg'], tileSize: 256, maxzoom: 15, attribution: 'Sentinel-2 cloudless 2021 by EOX (modified Copernicus Sentinel data)' },
          shade: { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade_Dark/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, maxzoom: 16, attribution: 'Esri World Hillshade' },
          topo: { type: 'raster', tiles: ['https://a.tile.opentopomap.org/{z}/{x}/{y}.png', 'https://b.tile.opentopomap.org/{z}/{x}/{y}.png', 'https://c.tile.opentopomap.org/{z}/{x}/{y}.png'], tileSize: 256, maxzoom: 17, attribution: '© OpenStreetMap, SRTM, © OpenTopoMap' },
          // Copernicus DEM GLO-30, cut into local terrain tiles by sim/copdem_tiles.py (served from data/dem)
          dem: { type: 'raster-dem', tiles: [new URL('data/dem/{z}/{x}/{y}.png', location.href).href.replace(/%7B/g, '{').replace(/%7D/g, '}')], encoding: 'terrarium', tileSize: 256, minzoom: 8, maxzoom: 11, bounds: [map._demBounds.getWest(), map._demBounds.getSouth(), map._demBounds.getEast(), map._demBounds.getNorth()], attribution: 'Terrain: Copernicus DEM GLO-30 © DLR, Airbus DS, provided under COPERNICUS by the EU and ESA' },
        },
        layers: [
          { id: 'bg', type: 'background', paint: { 'background-color': '#05080b' } },
          // Black-and-white topographic base, as in 2D: dark hillshade, topo linework inverted (white on black).
          { id: 'shade', type: 'raster', source: 'shade', paint: { 'raster-saturation': -1, 'raster-brightness-max': 0.55, 'raster-contrast': 0.2 } },
          { id: 'topo', type: 'raster', source: 'topo', paint: { 'raster-saturation': -1, 'raster-brightness-min': 0.85, 'raster-brightness-max': 0.0, 'raster-contrast': 0.6, 'raster-opacity': 0.55 } },
          // Imagery from the Layers panel, draped over the topo base with the same on/off and opacity.
          { id: 's2', type: 'raster', source: 's2', paint: { 'raster-opacity': 0.7 } },
          { id: 'sat', type: 'raster', source: 'sat', layout: { visibility: 'none' }, paint: { 'raster-opacity': 1 } },
        ],
        terrain: { source: 'dem', exaggeration: 1.8 },
        sky: { 'sky-color': '#05080b', 'horizon-color': '#1a2630', 'fog-color': '#05080b', 'sky-horizon-blend': 0.6, 'horizon-fog-blend': 0.6, 'fog-ground-blend': 0.4 },
      },
    });
    m3.on('move', updateScale);
    m3.once('idle', updateScale);
    // No separate 3D zoom buttons: the 2D zoom control drives the 3D view while it is open.
    const zc = document.querySelector('.leaflet-control-zoom');
    if (zc && !zc.dataset.m3) {
      zc.dataset.m3 = '1';
      zc.addEventListener('click', (e) => {
        if (!document.body.classList.contains('is3d') || !m3) return;
        e.stopPropagation(); e.preventDefault();
        if (e.target.closest('.leaflet-control-zoom-in')) m3.zoomIn(); else if (e.target.closest('.leaflet-control-zoom-out')) m3.zoomOut();
      }, true);
    }
    // 'style.load' instead of 'load': overlays appear at once, without waiting for every tile (OpenTopoMap is slow).
    m3.once('style.load', () => {
      const add = (id, data) => m3.addSource(id, { type: 'geojson', data });
      ['uavbody', 'uavmast', 'uavfoot'].forEach((id) => add(id, fc([])));
      ['s', 'c', 'v'].forEach((t) => {
        ['fill', 'line', 'dash', 'dot'].forEach((k) => add(t + k, fc([])));
        m3.addLayer({ id: t + 'fill', type: 'fill', source: t + 'fill', paint: { 'fill-color': ['get', 'fc'], 'fill-opacity': ['get', 'fo'] } });
        m3.addLayer({ id: t + 'line', type: 'line', source: t + 'line', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': ['get', 'c'], 'line-width': ['get', 'w'], 'line-opacity': ['get', 'o'] } });
        m3.addLayer({ id: t + 'dash', type: 'line', source: t + 'dash', paint: { 'line-color': ['get', 'c'], 'line-width': ['get', 'w'], 'line-opacity': ['get', 'o'], 'line-dasharray': [2, 2] } });
        m3.addLayer({ id: t + 'dot', type: 'circle', source: t + 'dot', paint: { 'circle-radius': ['get', 'r'], 'circle-color': ['get', 'fc'], 'circle-opacity': ['get', 'fo'], 'circle-stroke-color': ['get', 'c'], 'circle-stroke-width': ['get', 'w'], 'circle-stroke-opacity': ['get', 'o'] } });
      });
      // UAV: a mast up to the flight altitude and the airframe as a floating block
      m3.addLayer({ id: 'uavmast', type: 'fill-extrusion', source: 'uavmast', paint: { 'fill-extrusion-color': C.friend, 'fill-extrusion-base': 0, 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-opacity': 0.6 } });
      // sensor footprint on the ground under the drone, then the quadcopter itself (body, arms, rotors, nose)
      m3.addLayer({ id: 'uavfoot', type: 'fill', source: 'uavfoot', paint: { 'fill-color': ['get', 'c'], 'fill-opacity': ['get', 'o'] } });
      m3.once('idle', () => document.querySelector('#map3d .maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show')); // keep attribution collapsed
      m3.on('dragstart', () => { FOLLOW = false; document.querySelector('.btnfollow')?.classList.remove('on'); });
      m3.addLayer({ id: 'uavbody', type: 'fill-extrusion', source: 'uavbody', paint: { 'fill-extrusion-color': ['get', 'c'], 'fill-extrusion-base': ['get', 'b'], 'fill-extrusion-height': ['get', 'h'], 'fill-extrusion-opacity': 0.82 } });
      m3ready = true;
      sync3dImagery();
      IMG.onChange(sync3dImagery);
      if (last3) update3d(last3);
    });
  }
  function sync3dImagery() {
    if (!m3 || !m3ready) return;
    [['s2', 's2'], ['sat', 'esri']].forEach(([lid, sid]) => {
      const st = IMG.state(sid); if (!st) return;
      m3.setLayoutProperty(lid, 'visibility', st.on ? 'visible' : 'none');
      m3.setPaintProperty(lid, 'raster-opacity', st.opacity);
    });
    if (last3) update3d(last3);
  }
  // 3D quadcopter built from extrusions in local metres (drawn ~25x real size so it reads from altitude):
  // centre body, four arms in an X, four rotor discs with spinning blades, a nose pointing along the heading.
  let uavPrev = null, uavHdg = 0;
  const QC = 35; // visual scale factor (exaggerated, like the 1.8x altitude)
  function quadcopter(u, base, fs) {
    const [lon, lat] = fs ? fs.pos : u.pos;
    if (fs) uavHdg = fs.hdg;
    else { if (uavPrev) { const dx = (lon - uavPrev[0]) * Math.cos(lat * Math.PI / 180), dy = lat - uavPrev[1]; if (Math.hypot(dx, dy) > 1e-7) { const tgt = Math.atan2(dx, dy), d = Math.atan2(Math.sin(tgt - uavHdg), Math.cos(tgt - uavHdg)); uavHdg += d * 0.2; } } uavPrev = [lon, lat]; }
    // attitude: rotor tips rise and fall with pitch (nose down when fast) and bank (into the turn), in metres
    const pitch = fs ? fs.pitch : 0, bank = fs ? fs.bank : 0, spinning = !fs || fs.alt > 0;
    const tilt = (ex, ey) => (-pitch * ey + bank * ex) / 5.2 * 45;
    const mx = 1 / (111320 * Math.cos(lat * Math.PI / 180)), my = 1 / 111320;
    const P = (x, y) => { const c = Math.cos(uavHdg), s_ = Math.sin(uavHdg); return [lon + (x * c + y * s_) * QC * mx, lat + (-x * s_ + y * c) * QC * my]; }; // x right, y forward (metres before scale)
    const poly = (pts, props) => ({ type: 'Feature', properties: props, geometry: { type: 'Polygon', coordinates: [[...pts.map(([x, y]) => P(x, y)), P(pts[0][0], pts[0][1])]] } });
    const circ = (cx, cy, r, n = 18) => Array.from({ length: n }, (_, k) => [cx + r * Math.cos((k / n) * 2 * Math.PI), cy + r * Math.sin((k / n) * 2 * Math.PI)]);
    const lock = u.acquired && u.lock, col = lock ? '#ffffff' : '#d9dde0', dark = '#8c9296'; // black-and-white hologram look
    const out = [];
    const A = 5.2, w = 0.45; // arm length and half-width (m, before scale)
    [45, 135, 225, 315].forEach((deg) => {
      const r = (deg * Math.PI) / 180, ex = A * Math.sin(r), ey = A * Math.cos(r), nx = w * Math.cos(r), ny = -w * Math.sin(r);
      const tz = tilt(ex, ey), tm = tz / 2;
      out.push(poly([[-nx, -ny], [ex / 2 - nx, ey / 2 - ny], [ex / 2 + nx, ey / 2 + ny], [nx, ny]], { c: dark, b: base + 6 + tm / 2, h: base + 14 + tm / 2 }));
      out.push(poly([[ex / 2 - nx, ey / 2 - ny], [ex - nx, ey - ny], [ex + nx, ey + ny], [ex / 2 + nx, ey / 2 + ny]], { c: dark, b: base + 6 + tm * 1.5, h: base + 14 + tm * 1.5 }));
      out.push(poly(circ(ex, ey, 2.3), { c: col, b: base + 14 + tz, h: base + 16 + tz })); // rotor disc
      const spin = spinning ? (performance.now() / 60 + deg) % 360 * Math.PI / 180 : deg * Math.PI / 180; // blades
      const bz = tz;
      out.push(poly([[ex + 2.2 * Math.cos(spin) - .2 * Math.sin(spin), ey + 2.2 * Math.sin(spin) + .2 * Math.cos(spin)], [ex - 2.2 * Math.cos(spin) - .2 * Math.sin(spin), ey - 2.2 * Math.sin(spin) + .2 * Math.cos(spin)], [ex - 2.2 * Math.cos(spin) + .2 * Math.sin(spin), ey - 2.2 * Math.sin(spin) - .2 * Math.cos(spin)], [ex + 2.2 * Math.cos(spin) + .2 * Math.sin(spin), ey + 2.2 * Math.sin(spin) - .2 * Math.cos(spin)]], { c: '#ffffff', b: base + 16 + bz, h: base + 17 + bz }));
    });
    out.push(poly(circ(0, 0, 1.9, 8), { c: col, b: base, h: base + 18 })); // body
    out.push(poly([[-0.8, 1.6], [0, 3.6], [0.8, 1.6]], { c: '#ffffff', b: base + 8, h: base + 18 })); // nose / heading
    out.push(poly(circ(0, -0.2, 0.9, 10), { c: lock ? '#ffffff' : '#5a5f63', b: base - 6, h: base })); // gimbal camera under the body
    return out;
  }
  function uavFootprint(u) {
    const [lon, lat] = u.pos, r = (u.acquired && u.lock ? 300 : 1000), n = 48, mx = 1 / (111320 * Math.cos(lat * Math.PI / 180)), my = 1 / 111320;
    const ring = Array.from({ length: n + 1 }, (_, k) => [lon + r * Math.cos((k / n) * 2 * Math.PI) * mx, lat + r * Math.sin((k / n) * 2 * Math.PI) * my]);
    return [{ type: 'Feature', properties: { c: u.acquired && u.lock ? '#7dffb0' : C.friend, o: u.acquired && u.lock ? 0.22 : 0.08 }, geometry: { type: 'Polygon', coordinates: [ring] } }];
  }
  // Simulated flight altitude, drawn 1.8x like the terrain so the drone sits visibly above the hills.
  const UAV_AGL = 300, UAV_VIS = 1.8;

  // The 3D view mirrors the 2D overlays one to one: every vector layer currently on the 2D map (same
  // layer toggles, same styles) is converted to MapLibre lines, fills and dots, and every 2D symbol
  // marker becomes a DOM marker with the same SVG and label. So any feature added in 2D shows in 3D.
  // 3D mirroring in three tiers so each frame only re-sends what actually moves:
  // static (once, and when overlays are toggled), per simulation step, and per animation frame
  const MIRROR_TIERS = () => ({
    s: [allBordersLayer, aoiLayer, priorLayer, borderLayer, t1Layer, t1RealLayer, ctxLayer, fleetLayer],
    c: [cellLayer, kpLayer, taskLayer, rfLayer, postLayer, satLayer],
    v: [locLayer, rayLayer, predLayer, friendLayer, droneLayer],
  });
  const ringOf = (ll, r) => { const out = []; for (let i = 0; i <= 48; i++) { const t = (i / 48) * 2 * Math.PI; out.push([ll.lng + (r * Math.sin(t)) / (111320 * Math.cos(ll.lat * Math.PI / 180)), ll.lat + (r * Math.cos(t)) / 111320]); } return out; };
  const toC = (lls) => lls.map((p) => [p.lng, p.lat]);
  const tipText = (l) => { const t = l.getTooltip && l.getTooltip(); if (!t) return ''; const c = t.getContent(); const d = document.createElement('div'); d.innerHTML = typeof c === 'string' ? c.replace(/<br\s*\/?>/g, ' · ') : ''; return d.textContent; };
  const m3mk = { s: new Map(), c: new Map(), v: new Map() };
  function mirror3d(tier) {
    const fills = [], lines = [], dashes = [], dots = [], mks = new Map();
    const lineFeat = (coords, o) => {
      if (o.stroke === false || !coords.length || o.weight === 0 || o.opacity === 0) return;
      (o.dashArray ? dashes : lines).push({ type: 'Feature', geometry: { type: 'LineString', coordinates: coords }, properties: { c: o.color || '#3388ff', w: Math.max(0.5, o.weight ?? 3), o: o.opacity ?? 1 } });
    };
    const polyFeat = (rings, o) => {
      if (o.fill !== false && (o.fillOpacity ?? 0.2) > 0.005) fills.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: rings }, properties: { fc: o.fillColor || o.color || '#3388ff', fo: o.fillOpacity ?? 0.2 } });
      rings.forEach((r) => lineFeat(r, o));
    };
    const walk = (l) => {
      if (l instanceof L.LayerGroup) { l.eachLayer(walk); return; }
      const o = l.options || {};
      if (l instanceof L.Marker) {
        const io = l.options.icon && l.options.icon.options;
        if (!io || !io.html || /<span class="lbl[^"]*">UAV<\/span>/.test(io.html)) return; // the UAV is drawn in the air instead
        mks.set(L.stamp(l), { ll: l.getLatLng(), html: io.html, size: io.iconSize || [0, 0], anchor: io.iconAnchor || [0, 0], op: o.opacity ?? 1, title: tipText(l) });
      } else if (l instanceof L.Circle) {
        polyFeat([ringOf(l.getLatLng(), l.getRadius())], o);
      } else if (l instanceof L.CircleMarker) {
        const ll = l.getLatLng();
        dots.push({ type: 'Feature', geometry: { type: 'Point', coordinates: [ll.lng, ll.lat] }, properties: { r: o.radius ?? 10, c: o.color || '#3388ff', w: o.stroke === false ? 0 : (o.weight ?? 3), o: o.opacity ?? 1, fc: o.fillColor || o.color || '#3388ff', fo: o.fill === false ? 0 : (o.fillOpacity ?? 0.2) } });
      } else if (l instanceof L.Polygon) {
        let lls = l.getLatLngs();
        if (L.LineUtil.isFlat(lls)) lls = [lls];
        if (lls.length && !L.LineUtil.isFlat(lls[0])) lls.forEach((poly) => polyFeat(poly.map((r) => { const c = toC(r); c.push(c[0]); return c; }), o));
        else polyFeat(lls.map((r) => { const c = toC(r); c.push(c[0]); return c; }), o);
      } else if (l instanceof L.Polyline) {
        const lls = l.getLatLngs();
        if (L.LineUtil.isFlat(lls)) lineFeat(toC(lls), o); else lls.forEach((part) => lineFeat(toC(part), o));
      }
    };
    MIRROR_TIERS()[tier].forEach((g) => { if (g && map.hasLayer(g)) walk(g); });
    [['fill', fills], ['line', lines], ['dash', dashes], ['dot', dots]].forEach(([k, v]) => setData3(tier + k, v));
    // DOM markers with the same symbols as 2D
    const m3markers = m3mk[tier];
    for (const [id, x] of m3markers) if (!mks.has(id)) { x.marker.remove(); m3markers.delete(id); }
    for (const [id, x] of mks) {
      let cur = m3markers.get(id);
      if (!cur) {
        const el = document.createElement('div');
        el.className = 'm3mk';
        cur = { el, marker: new maplibregl.Marker({ element: el, anchor: 'top-left', offset: [-x.anchor[0], -x.anchor[1]] }).setLngLat([x.ll.lng, x.ll.lat]).addTo(m3), html: null };
        m3markers.set(id, cur);
      }
      if (cur.html !== x.html) { cur.el.innerHTML = x.html; cur.el.style.width = `${x.size[0]}px`; cur.el.style.height = `${x.size[1]}px`; cur.html = x.html; }
      if (cur.lng !== x.ll.lng || cur.lat !== x.ll.lat) { cur.marker.setLngLat([x.ll.lng, x.ll.lat]); cur.lng = x.ll.lng; cur.lat = x.ll.lat; }
      if (cur.op !== x.op) { cur.el.style.opacity = x.op; cur.op = x.op; }
      if (cur.title !== x.title) { cur.el.title = x.title; cur.title = x.title; }
    }
  }
  // tiers: 'all' (entering 3D, overlay toggles), 'step' (a new simulation step), 'motion' (animation frame)
  // MapLibre re-tiles a GeoJSON source on every setData: skip it when the features are the same as last time
  const m3sent = new Map();
  function setData3(id, feats) {
    const src = m3 && m3.getSource(id); if (!src) return;
    const j = JSON.stringify(feats);
    if (m3sent.get(id) === j && src._lgSent) return;
    m3sent.set(id, j); src._lgSent = true; src.setData(fc(feats));
  }
  function update3d(f, what = 'all') {
    last3 = f;
    if (!m3 || !m3ready || document.getElementById('map3d').hidden) return;
    if (what === 'all') mirror3d('s');
    if (what !== 'motion') mirror3d('c');
    // re-mirroring the 2D vector layers re-tiles four GeoJSON sources: at most ~10 times a second
    const nowP = performance.now();
    if (what !== 'motion' || nowP - (update3d.vTs || 0) > 100) { update3d.vTs = nowP; mirror3d('v'); }
    const ms = f.ms ?? Date.parse(f.t);
    const fs = f.uav && droneTask && map.hasLayer(droneLayer) ? flightState(f.uav, ms) : null;
    // square footprint of side m metres around a point, for the extrusions
    const sq = ([lon, lat], m, props) => { const dy = m / 2 / 111320, dx = dy / Math.cos(lat * Math.PI / 180); return { type: 'Feature', properties: props, geometry: { type: 'Polygon', coordinates: [[[lon - dx, lat - dy], [lon + dx, lat - dy], [lon + dx, lat + dy], [lon - dx, lat + dy], [lon - dx, lat - dy]]] } }; };
    const H = fs ? UAV_AGL * UAV_VIS * fs.alt : 0;
    // trail of floating markers at the altitude flown, fading with age
    const tr = fs ? flightTrail(ms).filter((q) => q.alt > 0) : [];
    const crumbs = tr.slice(-80).map((q, k, arr) => sq(q.pos, 26, { c: '#ffffff', b: UAV_AGL * UAV_VIS * q.alt - 4, h: UAV_AGL * UAV_VIS * q.alt + 4, o: 0.15 + 0.6 * (k / arr.length) }));
    setData3('uavmast', (fs && H > 20 ? [sq(fs.pos, 14, { h: H })] : []));
    setData3('uavbody', (fs ? [...crumbs.map((c) => ({ ...c, properties: { ...c.properties, c: (() => { const v = Math.round(70 + 185 * c.properties.o).toString(16).padStart(2, '0'); return `#${v}${v}${v}`; })() } })), ...quadcopter(f.uav, H + 8, fs)] : []));
    setData3('uavfoot', (fs && fs.alt > 0.3 && !f.uav.rtb ? uavFootprint({ ...f.uav, pos: fs.pos }) : []));
    // follow camera: behind the UAV, looking along its heading
    if (FOLLOW && fs) {
      const b = (fs.hdg * 180 / Math.PI + 360) % 360, cam = m3.getBearing(), db = ((b - cam + 540) % 360) - 180;
      m3.jumpTo({ center: fs.pos, bearing: cam + db * 0.08 });
    }
  }
  // Look at the action: the tracked vehicle if there is one, else the latest fix, else the 2D view centre.
  const focus3d = () => {
    const f = last3;
    if (f && f.track) return f.track.pos;
    if (f && f.loc) return [f.loc.lon, f.loc.lat];
    const c = map.getCenter(); return [c.lng, c.lat];
  };
  map.on('overlayadd overlayremove', () => { if (last3 && document.body.classList.contains('is3d')) { clearTimeout(map._m3t); map._m3t = setTimeout(() => update3d(last3), 50); } });
  // Only one view is live at a time. Entering 3D parks the 2D tile layers (no more tile traffic) and
  // hides the 2D panes; the vector layers stay in memory because the 3D view mirrors them. Leaving 3D
  // tears the MapLibre map down completely (WebGL context, sources, markers, listeners).
  let parked = [];
  function parkTiles() {
    map.eachLayer((l) => { if (l instanceof L.TileLayer && !parked.includes(l)) parked.push(l); });
    parked.forEach((l) => { if (map.hasLayer(l)) map.removeLayer(l); });
  }
  IMG.onChange(() => {
    if (!document.body.classList.contains('is3d')) return;
    IMG.tileLayers().forEach(({ layer, on }) => {
      if (map.hasLayer(layer)) map.removeLayer(layer);
      parked = parked.filter((l) => l !== layer);
      if (on) parked.push(layer);
    });
  });
  function teardown3d() {
    if (!m3) return;
    Object.values(m3mk).forEach((m) => { m.forEach((x) => x.marker.remove()); m.clear(); });
    m3.remove();
    m3 = null; m3ready = false;
  }
  // MapLibre (~800 kB) is only needed for 3D: fetch it the first time 3D is opened, not at startup
  let mlP = null;
  const loadML = () => mlP || (mlP = new Promise((res, rej) => {
    if (window.maplibregl) return res();
    const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = 'https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css'; document.head.appendChild(css);
    const sc = document.createElement('script'); sc.src = 'https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js'; sc.onload = res; sc.onerror = rej; document.head.appendChild(sc);
  }));
  function toggle3d() {
    if (!window.maplibregl) { const b = document.querySelector('.btn3d'); if (b) b.textContent = '…'; loadML().then(() => { if (b) b.textContent = '3D'; toggle3d(); }).catch(() => { mlP = null; if (b) b.textContent = '3D'; }); return; }
    const el = document.getElementById('map3d');
    const on = el.hidden;
    if (on) {
      el.hidden = false;
      document.body.classList.add('is3d');
      parkTiles();
      init3d();
    } else {
      const c = m3 ? m3.getCenter() : null, z = m3 ? m3.getZoom() : null;
      teardown3d();
      el.hidden = true;
      document.body.classList.remove('is3d');
      parked.forEach((l) => l.addTo(map));
      parked = [];
      if (c) map.setView([c.lat, c.lng], Math.max(map.getMinZoom(), Math.round(z - 1)), { animate: false });
      if (cur >= 0) render(cur, false);
      updateScale();
    }
  }

  const peakScore = [];
  const patrolLayer = L.layerGroup().addTo(map);
  let patrolMk = null, patrolKey = '', patrolLine = null;
  let stopMk = null;
  const RESOLVED = events.find((e) => e.properties.type === 'patrol' && (e.properties.details || {}).stage === 'resolved');
  function renderPatrol(f) {
    const p = f.patrol, el = document.getElementById('tti');
    { // after the resolution the stopped target stays marked where the patrol holds it
      const on = RESOLVED && (f.ms ?? Date.parse(f.t)) >= RESOLVED.ms;
      if (on && !stopMk) { const [x0, y0] = RESOLVED.geometry.coordinates; stopMk = L.marker([y0, x0], { icon: symIcon(SYM.hvehicle(C.hostile, 'rgba(0,0,0,.7)'), 18, 22, 'STOPPED · RESOLVED') }).bindTooltip('Target stopped and held by the patrol (simulated)').addTo(map); }
      else if (!on && stopMk) { map.removeLayer(stopMk); stopMk = null; }
    }
    const cue = events.find((e) => e.properties.type === 'tasking');
    if (el) {
      if (!p) el.textContent = '';
      else if (p.stage === 'en route') el.innerHTML = `<b>Interception:</b> ${p.label.replace(/ \(MOCK\)|, MOCK/, '')} en route, ETA ~${p.eta_min} min`;
      else { const m = cue ? Math.round((Date.parse(p.on_scene) - cue.ms) / 6e4) : null; el.innerHTML = `<b>Time to interdiction:</b> ${m != null ? `${m} min from CUE` : ''} (patrol ${p.stage})`; }
    }
    if (!p) { patrolLayer.clearLayers(); patrolMk = patrolLine = null; patrolKey = ''; return; }
    const ll = [[p.pos[1], p.pos[0]], ...(p.path || []).map(([x, y]) => [y, x])];
    if (ll.length > 1) { if (patrolLine) patrolLine.setLatLngs(ll); else patrolLine = L.polyline(ll, { color: C.friend, weight: 1.6, dashArray: '4 5', opacity: 0.8, interactive: false }).addTo(patrolLayer); }
    else if (patrolLine) { patrolLayer.removeLayer(patrolLine); patrolLine = null; }
    const lbl = p.stage === 'en route' ? `PATROL ETA ${p.eta_min}′` : 'PATROL ON SCENE', key = `${p.kind}|${lbl}`;
    if (patrolMk && key === patrolKey) { patrolMk.setLatLng([p.pos[1], p.pos[0]]); return; }
    if (patrolMk) patrolLayer.removeLayer(patrolMk);
    patrolKey = key;
    patrolMk = L.marker([p.pos[1], p.pos[0]], { icon: symIcon(p.kind === 'boat' ? SYM.hboat(C.friend, 'none') : SYM.patrol(C.friend, 'none'), 18, 18, lbl) })
      .bindTooltip(`${p.label}: ${p.stage} (interception, simulated)`).addTo(patrolLayer);
  }
  const trackedLayer = L.layerGroup().addTo(map);
  function renderTrackedBy(f) {
    trackedLayer.clearLayers();
    const el = document.getElementById('trackedby'), tr = f.track;
    let who = null, from = [];
    if (tr && tr.source === 'uav' && f.uav) { who = 'UAV, thermal camera (auto-track)'; from = [f.uav.pos]; }
    else if (f.loc && f.loc.kind === 'bb') { who = `${f.loc.sensor} ${f.loc.sensor_name} radar (Blue Border, MOCK)`; from = [f.loc.sensor_pos]; }
    else if (f.loc && (f.loc.kind === 'rf' || f.loc.kind === 'uas' || !f.loc.kind)) {
      const ids = f.posts.map((r, k) => [r, k]).filter(([r]) => (f.loc.kind ? r[5] : r[0] >= 40)).map(([, k]) => k);
      if (ids.length) { who = `Lineguard post${ids.length > 1 ? 's' : ''} ${ids.slice(0, 3).map((k) => TL.posts[k].id).join(', ')} (${f.loc.kind ? 'radio' : 'jamming'})`; from = ids.slice(0, 3).map((k) => TL.posts[k].pos); }
    }
    el.hidden = !who;
    if (!who) return;
    el.innerHTML = `<b>Tracked by</b> ${who}`;
    const tgt = tr ? [tr.pos[1], tr.pos[0]] : f.loc ? [f.loc.lat, f.loc.lon] : null;
    if (tgt) from.forEach((p) => L.polyline([[p[1], p[0]], tgt], { color: '#5fd3ff', weight: 1.4, opacity: 0.85, dashArray: '1 5', lineCap: 'round', interactive: false }).addTo(trackedLayer));
  }
  // "Watch live footage" chip: shown like an alert while the tasked UAV is off its base, gone once it has landed
  const liveChip = document.createElement('button');
  liveChip.id = 'livechip'; liveChip.hidden = true;
  liveChip.innerHTML = '<span class="dot"></span><b>UAV airborne</b><span>Watch live footage</span>';
  liveChip.onclick = () => openT3();
  document.getElementById('fleetbtn').before(liveChip);  // in the header, next to Fleet
  function renderLiveChip(f) {
    const u = f.uav, airborne = !!(u && u.phase !== 'launching' && !u.landed);
    liveChip.hidden = !airborne;
    if (airborne) liveChip.querySelector('b').textContent = u.rtb ? 'UAV returning' : u.acquired ? 'UAV on target' : 'UAV airborne';
  }
  // write innerHTML only when the string changed (saves layout and style work on every tick)
  const setHTML = (el, html) => { if (el && el._h !== html) { el._h = html; el.innerHTML = html; } };
  function render(i, flash) {
    const f = withRecall(frames[i]);
    renderLiveChip(f);
    renderPatrol(f);
    renderTrackedBy(f);
    const nowMs = Date.parse(f.t);
    setClock(Date.parse(f.t));
    document.getElementById('clock').title = `UTC${f.t.slice(19)}`;
    const RANK = { NONE: 0, WATCH: 1, CUE: 2, CONFIRMED: 3, CLEARED: 0 };
    let top = 'NONE', topScore = 0;
    Object.values(f.cells).forEach(([sc, st]) => { if (RANK[st] > RANK[top]) top = st; if (sc > topScore) topScore = sc; });
    ladder.dataset.s = top;
    ladstate.dataset.s = top; ladstate.textContent = top[0] + top.slice(1).toLowerCase();
    ladderSpans.forEach((el, k) => { el.classList.toggle('on', k <= RANK[top]); el.classList.toggle('cur', k === RANK[top]); });
    if (peakScore.length <= i) for (let k = peakScore.length; k <= i; k++) peakScore[k] = Math.max(peakScore[k - 1] || 0, ...Object.values(frames[k].cells).map((c) => c[0]), 0);
    document.getElementById('scoreline').textContent = top === 'CONFIRMED' ? `Cued at score ${peakScore[i].toFixed(2)}, confirmed by T3.`
      : `Highest cell score ${topScore.toFixed(2)}${top === 'NONE' ? '' : `, ${top === 'CUE' ? 'cue at 0.5' : 'watch at 0.2'}`}. Score = signal strength (jamming level, or radio persistence) × agreement (posts, or a two-way exchange) × (0.3 + 0.7 × T1 prior).`;
    threatTop = top;
    const live = top !== 'NONE';
    if (KP.live !== live) { KP.live = live; kpLayer.setStyle(kpStyle); }

    // posts
    rfLayer.clearLayers();
    let hot = 0;
    f.posts.forEach((r, k) => {
      const [ji, cn0, spoof, osnma, drift, rf] = r;
      const m = postMarkers[k];
      let st = 'ok';
      if (ji >= 40) st = 'jam';
      if (osnma === 'NO_DATA') st = 'nolock';
      if (spoof === 2) st = 'spoof';
      const key = st + (ji >= 40 ? '+' : '');
      if (m.state !== key) { m.state = key; m.setIcon(postIcon(st, ji >= 40)); }
      { const el = m.getElement(); if (el) { el.classList.toggle('pquiet', st === 'ok' && !rf); el.classList.toggle('prf', !!rf); } }
      const bl = TL.posts[k].baseline ? TL.posts[k].baseline[Number(f.t.slice(11, 13))] : 0;
      m.setTooltipContent(`<b>${TL.posts[k].id}</b>${BB ? ' · Lineguard RF add-on' : ''} <span style="color:var(--t2)">simulated</span><br>jamInd ${ji}/255 (learned normal for this hour: ${bl}${bl ? `, alert on +40 above it` : ''}), C/N0 ${cn0} dB-Hz<br>OSNMA ${osnma}, spoofDetState ${spoof}<br>drift ${drift ?? 'no fix'} m, RF ${rf ? 'yes' : 'no'}${r[6] != null ? `<br>bearing ${Math.round(r[6])}° ±${r[7]}°` : ''}${GAL ? (() => { const g = galTrack(galAt(Date.parse(f.t)).sats, cn0); return `<br><span style="color:#7dffb0">real</span> Galileo in view ${g.length}, tracking ${g.filter((x) => x.tracked).length} (orbits from the broadcast ephemeris)`; })() : ''}${LC.posts && LC.posts[TL.posts[k].id] ? `<br><span style="color:#7dffb0">real</span> land cover within 1 km: ${Object.entries(LC.posts[TL.posts[k].id]).slice(0, 3).map(([c, v]) => `${c} ${Math.round(v)}%`).join(', ')} <span class="muted">(ESA WorldCover, Sentinel-1/2)</span>` : ''}`);
      if (rf) m.rf.addTo(rfLayer);
      const tds = rows[k].children;
      setHTML(tds[0], `${TL.posts[k].id}${DFUP.has(TL.posts[k].id) ? '<span class="flag" title="ROADMAP: steered antenna array (simulated)">DF</span>' : ''}${spoof === 2 ? '<span class="flag">SPOOF</span>' : ''}`);
      setHTML(tds[1], rf ? `<span class="bar rfbar" style="width:${Math.round(Math.max(0, rf + 117) / 40 * 40)}px"></span>${rf}` : '<span class="muted">–</span>');
      setHTML(tds[2], `<span class="bar" style="width:${Math.round(ji / 255 * 40)}px"></span>${ji}`);
      tds[3].textContent = cn0.toFixed(1);
      setHTML(tds[4], `<span class="osnma-${osnma}">${osnma === 'NO_DATA' ? 'no data' : osnma}</span>`);
      tds[5].textContent = drift == null ? 'no fix' : drift;
      tds[6].textContent = r[6] != null ? `${String(Math.round(r[6])).padStart(3, '0')}° ±${Math.round(r[7])}°` : '';
      rows[k].classList.toggle('hot', ji >= 40 || spoof === 2 || osnma !== 'OK' || !!rf);
      hot += rows[k].classList.contains('hot');
    });

    postSec.classList.toggle('quiet', hot === 0);

    // cells (only restyle what changed)
    const touched = new Set([...Object.keys(lastCells), ...Object.keys(f.cells)]);
    touched.forEach((id) => {
      const l = cellById[id]; if (!l) return;
      const c = f.cells[id];
      if (!c || c[1] === 'NONE') {
        const s = c ? c[0] : 0;
        l.setStyle({ fillColor: C.unknown, fillOpacity: s * 0.5, weight: 0, dashArray: null });
      } else {
        const st = c[1], cue = st === 'CUE', conf = st === 'CONFIRMED';
        l.setStyle({ fillColor: STATE_COLOR[st], fillOpacity: conf ? 0.7 : cue ? 0.25 : 0.35, weight: conf ? 2 : cue ? 1.5 : 1, color: STATE_COLOR[st], dashArray: cue ? '4 3' : null });
      }
      const pr = l.feature.properties.prior;
      l.bindTooltip(`Cell ${id}, prior ${pr}<br>score ${c ? c[0] : 0}, ${c ? c[1] : 'NONE'}`);
    });
    lastCells = f.cells;

    renderMotion(f);
    // which post-fix filters applied (text, per frame)
    const SRC = f.track ? f.track.source : 'posts';
    const srcTxt = { uav: 'Position source: UAV auto-track (thermal, ~25 m, assumed). Ground posts are secondary.', posts: 'Position source: ground posts.', coasting: 'Position source: none right now, track coasting on prediction.' }[SRC];
    const cx = f.ctx;
    setHTML(document.getElementById('fix'), `<b class="src src-${SRC}">${srcTxt}</b> ` + (f.loc
      ? `Post fix from ${f.loc.n_posts} posts, uncertainty ${f.loc.area_km2 ?? '–'} km².`
      : 'No post fix: fewer than 2 posts hear a jammer.')
    // settlement-interference filters applied to this fix (simulated)
    + (cx ? `<span class="ctxline${cx.factor < 1 ? ' damped' : ''}">Filters: ${[
      cx.settlement ? `inside ${cx.settlement} settlement mask ×${cx.mask_f}` : 'outside settlements',
      `${cx.move}${cx.move_f < 1 ? ` ×${cx.move_f}` : ''}`,
      `${cx.border_km} km from the line`,
    ].join(' · ')}${cx.factor < 1 ? ` → score ×${cx.factor}` : ', no reduction'}</span>` : ''));

    renderFeed(nowMs, flash);
    playheadMs = nowMs;
    renderAlerts();
    { const fp = fpAlert(nowMs), el = document.getElementById('fpline');
      el.hidden = !fp; if (fp) setHTML(el, `<b>Force protection · ${fp.sev}</b> ${fp.title}`); }
    renderCards(nowMs, f);
    setHTML(document.getElementById('statusline'), threatNote(threatTop, f, nowMs));
    update3d(f, 'step');
    renderSky(f);
    fleetNow = { ms: nowMs, f }; renderFleet();
    updateKnownPaths(nowMs);
    scrub.value = i;
  }

  // One actionable line for the operator: what is happening and what happens next
  let threatTop = 'NONE';
  function threatNote(top, f, nowMs) {
    const jam = f.posts.map((r, k) => [r[0], TL.posts[k].id]).filter(([ji]) => ji >= 40).sort((a, b) => b[0] - a[0]).map(([, id]) => id);
    // RF activity: posts that heard a radio / phone burst in the last two minutes
    const rfh = []; for (let b = cur; b >= Math.max(0, cur - 4); b--) frames[b].posts.forEach((r, k) => { if (r[5] && !rfh.includes(TL.posts[k].id)) rfh.push(TL.posts[k].id); });
    const isRF = !jam.length && (rfh.length || (f.loc && f.loc.kind === 'rf'));
    const hot = jam.length ? jam : rfh;
    const near = hot.slice(0, 3).join(', ') + (hot.length > 3 ? ` +${hot.length - 3}` : '');
    const what = isRF ? 'radio activity' : 'jamming';
    const sea = f.track && f.track.phase === 'Boat inbound';  // Blue Border radar contact at sea
    const u = f.uav, d = droneTask;
    if (u && /recalled/.test(u.phase || '')) return `<b>UAV recalled by the operator.</b> ${u.landed ? 'Back at base.' : 'Returning to base.'} The ground posts keep the track${hot.length ? ` (${near})` : ''}.`;
    if (top === 'CONFIRMED' || (u && u.acquired)) {
      if (f.patrol && f.patrol.stage === 'handover') return `<b>Resolved.</b> Target stopped and held by the patrol; ${u && u.landed ? 'UAV back at base' : 'UAV returning to base'}.`;
      if (f.patrol && f.patrol.stage === 'on scene') return '<b>Patrol on scene.</b> Target stopped; handover in progress.';
      if (u && u.landed) return '<b>Cleared.</b> Incident handed to ground units; UAV back at base.';
      if (u && u.rtb) return '<b>Cleared.</b> Incident handed to ground units; UAV returning to base.';
      if (u && u.acquired && !u.lock) return '<b>Lock lost.</b> UAV reacquiring; posts keep the track meanwhile.';
      const pt = f.patrol ? (f.patrol.stage === 'en route' ? ` Patrol en route, ETA ~${f.patrol.eta_min} min.` : ` Patrol ${f.patrol.stage}.`) : ' Send ground patrol to intercept.';
      return `<b>Crossing confirmed.</b> UAV tracking${f.track && f.track.speed_kmh > 8 ? ` the target at ${Math.round(f.track.speed_kmh)} km/h` : ' the target (stopped)'}.${pt}`;
    }
    if (top === 'CUE' || u) {
      if (u && u.phase === 'launching' && sea) return `<b>Dark small craft on Blue Border radar.</b> Patrol tasked; UAV launching from ${d ? d.drone.base_name.replace(/ \(.*\)$/, '') : 'base'} to verify.`;
      if (u && u.phase === 'launching') return `<b>${isRF ? 'Radio source' : 'Jammer'} localised${f.loc ? ` ±${f.loc.a_km} km` : ''}.</b> UAV launching from ${d ? d.drone.base_name.replace(/ \(.*\)$/, '') : 'base'}.`;
      if (u && u.intercept_eta) return `<b>UAV en route.</b> Eyes on in ${mmss(Date.parse(u.intercept_eta) - nowMs)}${hot.length ? ` · ${what} at ${near}` : ''}.`;
      return `<b>Cue raised.</b> Tasking T3 asset${hot.length ? ` · ${what} at ${near}` : ''}.`;
    }
    if (sea) return `<b>Dark small craft inbound</b> on Blue Border radar, ${f.track.speed_kmh ? `${Math.round(f.track.speed_kmh / 1.852)} kt, ` : ''}no AIS. ${top === 'WATCH' ? 'Watching.' : 'Not yet corroborated.'}`;
    if (top === 'WATCH') return isRF ? `<b>Radio activity</b> near ${near || 'the line'} at night. Watching, no tasking yet.` : `<b>Possible jammer</b> near ${near || 'the line'}. Watching, no tasking yet.`;
    if (hot.length) return isRF ? `<b>Radio burst</b> at ${near}. One signal, not yet corroborated.` : `<b>Interference</b> at ${near}. Not yet corroborated.`;
    return `<b>All quiet.</b> ${f.posts.length} posts reporting normally.`;
  }
  // Everything that moves (rays, fix, track, friendlies, UAV, 3D) is redrawn from an interpolated frame
  // on every animation frame, so motion glides between the 30 s simulator steps instead of jumping.
  const ANG = (a, b, t) => { const d = ((b - a + 540) % 360) - 180; return (a + d * t + 360) % 360; };
  function lerpDeep(a, b, t, key) {
    if (typeof a === 'number' && typeof b === 'number') return /heading_deg|angle_deg/.test(key || '') ? ANG(a, b, t) : a + (b - a) * t;
    if (Array.isArray(a) && Array.isArray(b) && a.length === b.length) return a.map((v, k) => lerpDeep(v, b[k], t));
    if (a && b && typeof a === 'object' && !Array.isArray(a) && typeof b === 'object') { const o = {}; for (const k in a) o[k] = k in b ? lerpDeep(a[k], b[k], t, k) : a[k]; return o; }
    return a;
  }
  // Actors move along their road route between the 30 s samples: interpolating straight between two samples
  // cuts across the bends of a winding forest track (the car looked erratic and left the road).
  const ROUTES = {};
  (TL.meta.actors || []).forEach((a) => {
    if (!a.route || a.route.length < 2) return;
    const k = Math.cos(a.route[0][1] * Math.PI / 180), cum = [0];
    for (let j = 1; j < a.route.length; j++) cum.push(cum[j - 1] + Math.hypot((a.route[j][0] - a.route[j - 1][0]) * k, a.route[j][1] - a.route[j - 1][1]));
    ROUTES[a.id] = { r: a.route, cum, k };
  });
  function routeS(R, lon, lat, from = 0) { // arc position of the nearest point on the route, at or after `from`
    let best = Infinity, bs = null;
    for (let j = 0; j < R.r.length - 1; j++) {
      if (R.cum[j + 1] < from - 1e-6) continue;
      const [ax, ay] = R.r[j], [bx, by] = R.r[j + 1], dx = (bx - ax) * R.k, dy = by - ay, L2 = dx * dx + dy * dy;
      const u = L2 ? Math.max(0, Math.min(1, (((lon - ax) * R.k) * dx + (lat - ay) * dy) / L2)) : 0;
      const d = Math.hypot((lon - ax) * R.k - u * dx, lat - ay - u * dy);
      if (d < best) { best = d; bs = R.cum[j] + u * (R.cum[j + 1] - R.cum[j]); }
    }
    return best < 0.0004 ? Math.max(bs, from) : null; // only when the sample is on the route (~40 m)
  }
  function routeAt(R, s) {
    let j = 0; while (j < R.cum.length - 2 && R.cum[j + 1] < s) j++;
    const u = (s - R.cum[j]) / ((R.cum[j + 1] - R.cum[j]) || 1), [ax, ay] = R.r[j], [bx, by] = R.r[j + 1];
    return [ax + (bx - ax) * u, ay + (by - ay) * u];
  }
  function lerpActor(x, y, t) {
    const o = lerpDeep(x, y, t), R = ROUTES[x.id];
    if (!R || x.lon == null || y.lon == null) return o;
    const sa = routeS(R, x.lon, x.lat), sb = sa == null ? null : routeS(R, y.lon, y.lat, sa);
    if (sb == null || sb - sa > 0.02) return o; // not on the route (boat at sea, or a jump): keep the straight blend
    [o.lon, o.lat] = routeAt(R, sa + (sb - sa) * t);
    return o;
  }
  function lerpFrame(i, t) {
    const a = frames[i], b = frames[i + 1];
    if (!b || t <= 0) return a;
    const o = { ...a };
    ['actors', 'friendlies'].forEach((k) => { if (a[k] && b[k]) o[k] = a[k].map((x) => { const y = b[k].find((z) => z.id === x.id); return y ? (k === 'actors' ? lerpActor(x, y, t) : lerpDeep(x, y, t)) : x; }); });
    if (a.loc && b.loc) { o.loc = lerpDeep(a.loc, b.loc, t); o.loc_poly = lerpDeep(a.loc_poly, b.loc_poly, t); }
    if (a.track && b.track) {
      o.track = lerpDeep(a.track, b.track, t);
      // the simulator gives the way between the two samples (via): the vehicle moves along it, never across
      const v = b.track.via;
      if (v && v.length > 1) {
        const k = Math.cos(v[0][1] * Math.PI / 180), seg = [];
        let tot = 0; for (let j = 1; j < v.length; j++) { const d = Math.hypot((v[j][0] - v[j - 1][0]) * k, v[j][1] - v[j - 1][1]); seg.push(d); tot += d; }
        let s = tot * t, j = 0; while (j < seg.length - 1 && s > seg[j]) { s -= seg[j]; j++; }
        const u = seg[j] ? Math.min(1, s / seg[j]) : 0;
        o.track.pos = [v[j][0] + (v[j + 1][0] - v[j][0]) * u, v[j][1] + (v[j + 1][1] - v[j][1]) * u];
      } else if (a.track.matched && b.track.matched) {
        o.track.pos = t < 0.5 ? a.track.pos : b.track.pos; // a re-fix on another way: jump, never slide across forest
      }
    }
    if (a.uav && b.uav) o.uav = { ...a.uav, pos: lerpDeep(a.uav.pos, b.uav.pos, t) };
    // bearings: rotate smoothly towards the next measurement
    o.ms = Date.parse(a.t) + t * stepMs;
    o.posts = a.posts.map((r, k) => { const q = b.posts[k]; if (r[6] == null || q[6] == null) return r; const n = r.slice(); n[6] = ANG(r[6], q[6], t); n[7] = r[7] + (q[7] - r[7]) * t; return n; });
    return o;
  }
  let motionTs = 0;
  function smoothTo(ms, ts) {
    // throttle: ~30 fps in 2D, ~15 fps in 3D (the 3D mirror is heavier)
    const gap = document.body.classList.contains('is3d') ? 66 : 33; // the map itself still renders camera moves at full frame rate
    if (ts - motionTs < gap) return;
    motionTs = ts;
    const x = (ms - t0) / stepMs, i = Math.max(0, Math.min(frames.length - 1, Math.floor(x)));
    if (i !== cur) return; // the full render for this step runs first
    renderMotion(withRecall(lerpFrame(i, x - i)), true);
  }
  let slowTs = 0;
  function renderMotion(f, partial) {
    // rays, localisation and the prediction cone are rebuilt as new layers, so while playing they refresh
    // at ~4 Hz; the vehicle, UAV and friendlies still move at the full motion rate
    const now = performance.now(), slow = !partial || now - slowTs > 250;
    if (slow) slowTs = now;
    if (slow) {
    // signal lines from each hearing post to the estimated source (rebuilt only when the fix or the readings change)
    const SRC = f.track ? f.track.source : 'posts';
    const dim = SRC === 'uav' ? 0.25 : 1; // posts become secondary once the UAV is auto-tracking
    const rayKey = f.loc ? `${dim}|${f.loc.lat},${f.loc.lon},${f.loc.kind}|${f.posts.map((r) => `${r[0]},${r[5]},${r[6]},${r[7]}`).join(';')}` : '';
    if (rayKey !== renderMotion.rayKey) {
    renderMotion.rayKey = rayKey;
    rayLayer.clearLayers();
    if (f.loc) {
      const src = [f.loc.lat, f.loc.lon];
      const rfFix = f.loc.kind === 'rf' || f.loc.kind === 'uas';
      f.posts.map((r, k) => [r, k]).filter(([r]) => (rfFix ? r[5] : r[0] >= 8) || r[6] != null).sort((a, b) => a[0][0] - b[0][0]).forEach(([r, k]) => {
        const ji = rfFix ? Math.max(40, Math.min(255, (r[5] + 117) * 6)) : r[0];  // RF: line weight from the burst level
        const f01 = Math.min(1, ji / 255);
        const from = postMarkers[k].getLatLng();
        const style = { color: rayColor(ji), weight: (1.5 + 7 * f01) * (dim < 1 ? 0.5 : 1), opacity: (0.45 + 0.5 * f01) * dim, lineCap: 'round' };
        if (r[6] != null) {
          // bearing line along the measured direction, plus a ±1σ wedge
          const len = Math.max(3, from.distanceTo(src) / 1000 + 3);
          const end = dest(from, r[6], len);
          L.polygon([from, dest(from, r[6] - r[7], len), dest(from, r[6] + r[7], len)], { stroke: false, fillColor: rayColor(ji), fillOpacity: 0.12 * dim }).addTo(rayLayer);
          L.polyline([from, end], style).bindTooltip(rfFix ? `${TL.posts[k].id} RF bearing ${Math.round(r[6])}° ±${r[7]}° (1σ)<br>ROADMAP: steered antenna array on an upgraded post (simulated)` : `${TL.posts[k].id} bearing ${Math.round(r[6])}° ±${r[7]}° (1σ)<br>jamInd ${ji}/255 (simulated)`).addTo(rayLayer);
        } else {
          L.polyline([from, src], style).bindTooltip(rfFix ? `${TL.posts[k].id} heard a burst, ${r[5]} dBm (simulated)` : `${TL.posts[k].id} → estimated source<br>jamInd ${ji}/255 (simulated)`).addTo(rayLayer);
        }
      });
      L.marker(src, { icon: symIcon(SYM.unknown(C.unknown, 'rgba(0,0,0,.5)', 18), 18, 18), opacity: Math.max(dim, 0.4) }).addTo(rayLayer)
        .bindTooltip(f.loc.kind ? `Estimated ${f.loc.kind === 'uas' ? 'drone link (ROADMAP)' : 'radio / phone'} position (rough, simulated)<br>${f.loc.n_posts} post(s): ${f.loc.method}<br>${(f.loc.bands || []).join(', ')}, ±${f.loc.a_km} km` : `Estimated jammer position (rough, simulated)<br>${f.loc.n_posts} posts, uncertainty ${f.loc.a_km}×${f.loc.b_km} km<br>est. EIRP ${f.loc.eirp_est_dbm} dBm`);
    }
    }
    // localisation (not drawn for a Blue Border radar fix: that is a precise radar contact, shown by the tracked-by line)
    if (f.loc && f.loc.kind !== 'bb') {
      locPoly.setLatLngs(f.loc_poly.map(([x, y]) => [y, x]));
      locPoly.setTooltipContent(f.loc.kind ? `Rough RF fix (simulated)<br>${f.loc.method}<br>${f.loc.n_posts} post(s), ${f.loc.a_km}×${f.loc.b_km} km` : `Rough localisation (simulated)<br>${f.loc.n_posts} posts, ${f.loc.a_km}×${f.loc.b_km} km (2σ)<br>est. EIRP ${f.loc.eirp_est_dbm} dBm`);
      locDot.setLatLng([f.loc.lat, f.loc.lon]);
      if (!locLayer.hasLayer(locPoly)) { locPoly.addTo(locLayer); locDot.addTo(locLayer); }
    } else {
      locLayer.clearLayers();
    }
    }

    renderTrack(f, slow);
    // friendlies and the UAV layer are rebuilt from scratch: patrols at ~4 Hz, the UAV at ~10 Hz is plenty
    if (slow) renderFriendlies(f);
    if (partial && (slow || now - (renderMotion.dTs || 0) > 100)) { renderMotion.dTs = now; renderDrone(f.uav, f.ms); }
    if (partial && sensOpen && sensSel === 'cam3d') { sensFrame = f; updateCam(f); }
    if (partial) update3d(f, 'motion');
  }

  // -------------------------------------------------------- playback ---
  const scrub = document.getElementById('scrub');
  const playBtn = document.getElementById('play');
  const speedSel = document.getElementById('speed');
  speedSel.value = '1'; // every demo opens at 1× real time
  scrub.max = frames.length - 1;
  const tEnd = Date.parse(frames[frames.length - 1].t);
  document.getElementById('ticks').innerHTML = events
    .filter((e) => e.properties.tier > 1 && e.ms >= t0 && ['tasking', 'confirmation', 'jamming'].includes(e.properties.type))
    .map((e) => `<i class="${e.properties.type}" style="left:calc(${((e.ms - t0) / (tEnd - t0) * 100).toFixed(2)}% - ${((e.ms - t0) / (tEnd - t0) * 3 - 1.5).toFixed(1)}px)"></i>`).join('');
  { // hour labels under the scrubber
    const hrs = document.createElement('div'); hrs.id = 'hours';
    const H = 18e5, tz = frames[0].t.slice(19), off = tz.length === 6 ? (tz[0] === '-' ? -1 : 1) * (Number(tz.slice(1, 3)) * 60 + Number(tz.slice(4))) * 6e4 : 0;
    let out = '';
    for (let h = Math.ceil((t0 + off) / H) * H - off; h <= tEnd; h += H) out += `<b style="left:${((h - t0) / (tEnd - t0) * 100).toFixed(2)}%">${hhmm(new Date(h + off).toISOString())}</b>`;
    hrs.innerHTML = out; scrub.parentElement.appendChild(hrs);
  }
  const cursorEl = document.getElementById('cursor');
  const fmtLL = (v, p, n) => `${Math.abs(v).toFixed(4)}°${v >= 0 ? p : n}`;
  map.on('mousemove', (e) => { cursorEl.textContent = `${fmtLL(e.latlng.lat, 'N', 'S')}  ${fmtLL(e.latlng.lng, 'E', 'W')}`; });
  map.on('mouseout', () => { cursorEl.textContent = ''; });
  let simMs = t0, playing = false, lastTs = null, cur = -1;

  // DVR model: the system records continuously. The live edge (liveMs) moves forward at the playback
  // speed once the feed is started; you can watch at the live edge (LIVE) or scrub back into the
  // recording (REPLAY) and play forward until you catch up. Nothing past the live edge exists yet.
  let liveMs = t0, liveOn = false, liveTs = null, archiveRec = null;
  const badge = document.getElementById('golive');
  const goTime = document.getElementById('gotime');
  const archSel = document.getElementById('archive');
  const atLive = () => simMs >= liveMs - stepMs;
  function updateDvr() {
    drawTL();
    const frac = Math.min(1, (liveMs - t0) / (tEnd - t0));
    scrub.parentElement.style.setProperty('--live', `${(frac * 100).toFixed(2)}%`);
    if (archiveRec) { badge.textContent = `ARCHIVE · ${archiveRec.properties.date.slice(0, 10)}`; badge.className = 'livebadge arch'; return; }
    if (atLive()) { badge.textContent = '● LIVE'; badge.className = 'livebadge on'; }
    else { const m = Math.round((liveMs - simMs) / 6e4); badge.textContent = `REPLAY −${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')} · GO LIVE`; badge.className = 'livebadge replay'; }
  }
  // Unscripted live events: as the live edge moves on, single posts now and then report a radio burst or a
  // GNSS-interference spike that is not in the recorded scenario (random each run). One post, no corroboration:
  // they show in the feed and as low alerts and never escalate, which is what the fusion should do with them.
  let nextRandomMs = null;
  function randomEvents() {
    if (FIELD.quiet) return;  // border map only: no detections at all
    if (nextRandomMs == null) nextRandomMs = liveMs + (3 + Math.random() * 5) * 60e3;
    while (liveMs >= nextRandomMs && nextRandomMs <= tEnd) {
      const k = Math.floor(Math.random() * TL.posts.length), p = TL.posts[k], rf = Math.random() < 0.6;
      const t = new Date(nextRandomMs + OFF_MIN * 60e3).toISOString().slice(0, 19) + TL.meta.start.slice(19);
      const e = { type: 'Feature', geometry: { type: 'Point', coordinates: p.pos }, ms: nextRandomMs,
        properties: { id: `rnd-${Math.round(nextRandomMs)}`, tier: 2, type: rf ? 'rf_activity' : 'jamming', time: t, confidence: 0.3, simulated: true,
          source: 'live, unscripted (random this run)',
          details: rf ? { post: p.id, band: 'UHF radio', label: 'single burst, unscripted', rx_dbm: -110 - Math.round(Math.random() * 6), random: true }
            : { post: p.id, jamInd: 45 + Math.round(Math.random() * 30), cn0: 40, osnma: 'OK', random: true } } };
      events.push(e); events.sort((a, b) => a.ms - b.ms);
      ALERTS.push({ id: `a-rnd-${Math.round(nextRandomMs)}`, kind: 'noise', ms: e.ms, last: e.ms, at: [p.pos[0], p.pos[1]], sev: 'low', status: 'active', posts: [p.id],
        title: rf ? 'Single-post radio burst (unscripted)' : 'Single-post GNSS interference (unscripted)', note: 'One post only, not corroborated: logged, no escalation' });
      ALERTS.sort((a, b) => a.ms - b.ms);
      nextRandomMs += (3 + Math.random() * 5) * 60e3;
    }
  }
  function liveTick(ts) {
    const prev = liveMs;
    // the live edge is the present: it moves in real time, whatever speed a replay is watched at
    if (liveTs != null && liveMs < tEnd) liveMs = Math.min(tEnd, liveMs + (ts - liveTs));
    if (win && atLive() && prev <= win.b && liveMs > win.b - (win.b - win.a) * 0.05) { const d = liveMs - prev; win = { a: win.a + d, b: win.b + d }; }
    liveTs = ts;
    if (ts - (liveTick.ui || 0) > 250) { liveTick.ui = ts; randomEvents(); updateDvr(); renderAlerts(); }
    requestAnimationFrame(liveTick);
  }
  const startLive = () => { if (!liveOn) { liveOn = true; requestAnimationFrame(liveTick); } };
  function show(i, flash) { if (i !== cur) { cur = i; render(i, flash); } }
  function tick(ts) {
    if (!playing) return;
    if (lastTs != null) simMs += (ts - lastTs) * Number(speedSel.value);
    lastTs = ts;
    if (simMs >= liveMs) liveMs = Math.min(tEnd, simMs); // at the live edge, fast playback carries the live edge with it
    let i = Math.floor((simMs - t0) / stepMs);
    if (i >= frames.length - 1) { i = frames.length - 1; setPlaying(false); }
    show(i, true);
    smoothTo(simMs, ts);
    requestAnimationFrame(tick);
  }
  function setPlaying(p) {
    playing = p; playBtn.textContent = p ? '❚❚' : '▶'; playBtn.setAttribute('aria-label', p ? 'Pause' : 'Play'); lastTs = null;
    if (!p) return;
    if (archiveRec && archPlay) { if (archPlay.ms >= archPlay.start + archPlay.dur) archPlay.ms = archPlay.start; requestAnimationFrame(archTick); return; } // play the archived recording, not live
    startLive(); requestAnimationFrame(tick);
  }
  // ----- archived recordings: replay a stored incident from its track and readings
  const archLayer = L.layerGroup();
  const LIVE_ONLY = () => [rayLayer, predLayer, droneLayer, friendLayer, locLayer, taskLayer, rfLayer];
  let parkedLive = [], archPlay = null;
  function archEnter(f) {
    if (!parkedLive.length) { parkedLive = LIVE_ONLY().filter((l) => map.hasLayer(l)); parkedLive.forEach((l) => map.removeLayer(l)); }
    archLayer.addTo(map);
    const coords = f.geometry.type === 'LineString' ? f.geometry.coordinates : f.geometry.coordinates[0];
    const pts = coords.map(([x, y]) => L.latLng(y, x));
    const cum = [0]; for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + pts[i - 1].distanceTo(pts[i]));
    archPlay = { f, pts, cum, start: archMs(f), dur: (f.properties.duration_min || 20) * 6e4, ms: archMs(f) };
    renderArch();
  }
  function archExit() {
    archPlay = null; archLayer.clearLayers(); map.removeLayer(archLayer);
    parkedLive.forEach((l) => l.addTo(map)); parkedLive = [];
  }
  function archPos(frac) {
    const { pts, cum } = archPlay, L_ = cum[cum.length - 1] * Math.max(0, Math.min(1, frac));
    let i = 1; while (i < cum.length - 1 && cum[i] < L_) i++;
    const seg = cum[i] - cum[i - 1] || 1, t = (L_ - cum[i - 1]) / seg;
    return { ll: L.latLng(pts[i - 1].lat + (pts[i].lat - pts[i - 1].lat) * t, pts[i - 1].lng + (pts[i].lng - pts[i - 1].lng) * t), i };
  }
  function renderArch() {
    if (!archPlay) return;
    archLayer.clearLayers();
    const p = archPlay.f.properties, frac = (archPlay.ms - archPlay.start) / archPlay.dur, { ll, i } = archPos(frac);
    const trail = archPlay.pts.slice(0, i).concat([ll]);
    L.polyline(trail, { color: OUT_COL[p.outcome] || C.hostile, weight: 3, opacity: 0.9 }).addTo(archLayer);
    // posts that heard it: intensity from distance, scaled to the stored peak jamInd
    const peak = p.peak_jamInd || 120;
    TL.posts.forEach((q, k) => {
      const d = ll.distanceTo(L.latLng(q.pos[1], q.pos[0])) / 1000; if (d > 7) return;
      const ji = Math.round(peak * Math.max(0, 1 - d / 7) ** 1.5); if (ji < 8) return;
      const f01 = Math.min(1, ji / 255);
      L.polyline([L.latLng(q.pos[1], q.pos[0]), ll], { color: rayColor(ji), weight: 1.5 + 6 * f01, opacity: 0.4 + 0.5 * f01 }).addTo(archLayer);
    });
    L.marker(ll, { icon: symIcon(SYM.hvehicle(C.hostile, 'rgba(0,0,0,.7)'), 18, 22, 'ARCHIVED') }).bindTooltip(`${p.name}: reconstructed from the stored track and readings`).addTo(archLayer);
    setClock(archPlay.ms); drawTL();
  }
  let archLast = null;
  function archTick(ts) {
    if (!playing || !archPlay) { archLast = null; return; }
    if (archLast != null) archPlay.ms += (ts - archLast) * Number(speedSel.value);
    archLast = ts;
    if (archPlay.ms >= archPlay.start + archPlay.dur) { archPlay.ms = archPlay.start + archPlay.dur; renderArch(); archLast = null; setPlaying(false); return; }
    renderArch();
    requestAnimationFrame(archTick);
  }
  const seek = (ms, play) => {
    leaveArchive();
    simMs = Math.max(t0, Math.min(ms, liveMs));
    const i = Math.floor((simMs - t0) / stepMs); scrub.value = i; show(i, false); updateDvr();
    if (play != null) setPlaying(play);
  };
  playBtn.onclick = () => setPlaying(!playing);
  // Restart: back to where the demo opens (6 min before the first CUE) and play; the presenter pauses by hand.
  document.getElementById('restart').onclick = () => {
    OP.recall = OP.recallMs = OP.verdict = null;
    startLive(); liveMs = Math.max(liveMs, DEMO_START);
    seek(DEMO_START, true);
  };
  scrub.oninput = () => { seek(t0 + Number(scrub.value) * stepMs); };
  badge.onclick = () => { leaveArchive(); startLive(); seek(liveMs, true); };
  goTime.onchange = () => {
    if (!goTime.value) return;
    const ms = Date.parse(`${goTime.value}:00Z`) - REC_OFF; // typed in the recording's local time
    seekAny(ms, true);
  };
  // recordings: tonight (live) + archived incidents from the history database
  const arch = kpFeats.filter((f) => f.properties.kind === 'jamming' && !f.properties.valid_from).sort((a, b) => b.properties.date.localeCompare(a.properties.date));
  archSel.innerHTML = `<option value="">Recordings…</option><option value="live">${DAY0_LABEL} · current recording (live)</option>${arch.map((f, k) => `<option value="${k}">${f.properties.date.slice(0, 10)} · ${f.properties.outcome}${f.properties.peak_jamInd ? ` · jamInd ${f.properties.peak_jamInd}` : ''}</option>`).join('')}`;
  function leaveArchive() { if (archiveRec) { archExit(); archiveRec = null; setClock(simMs); if (win && (simMs < win.a || simMs > win.b)) resetWin(); archSel.value = ''; KP.focus = null; kpLayer.setStyle(kpStyle); document.body.classList.remove('archive'); } }
  archSel.onchange = () => {
    if (archSel.value === 'live') { archSel.value = ''; badge.onclick(); return; }
    if (archSel.value === '') return;
    const f = arch[Number(archSel.value)];
    setPlaying(false);
    archiveRec = f; archSel.value = archSel.value;
    document.body.classList.add('archive');
    // show the archived incident: its recorded track, outcome and readings (sensor frames are not kept for old nights)
    KP.focus = f;
    if (!IMG.state('paths').on) IMG.show('paths');
    kpLayer.setStyle(kpStyle);
    let hit = null; kpLayer.eachLayer((l) => { if (l.feature === f) hit = l; });
    if (hit) { map.fitBounds(hit.getBounds().pad(0.6), PAD()); hit.openPopup(); }
    archEnter(f);
    // move the timeline to the incident so the bar, clock and date box agree
    const ams = archMs(f), span = Math.min(Math.max(win ? win.b - win.a : H24, 6 * 36e5), H24);
    win = { a: ams - span / 2, b: ams + span / 2 };
    setClock(ams);
    updateDvr();
  };
  // ---------------------------------------------------------- recorder timeline ---
  // A zoomable time axis: default window is the last 24 h up to the live edge; scroll to zoom
  // (around the pointer), drag to pan, click to seek. Zooming out reaches back indefinitely: the
  // sensor recording shows as a band, archived incidents from the history database as ticks you can
  // open. Times outside the recording have no sensor frames.
  const tlc = document.getElementById('tlc'), tlhint = document.getElementById('tlhint');
  const tlg = tlc.getContext('2d');
  const H24 = 864e5, MIN_SPAN = 10 * 6e4, MAX_SPAN = 3 * 365 * H24;
  let win = null;
  const resetWin = () => { win = { a: liveMs - H24 + 30 * 6e4, b: liveMs + 30 * 6e4 }; };
  const archTimes = arch.map((f, k) => ({ ms: archMs(f), k, f }));
  const TICKCOL = { tasking: C.hostile, confirmation: C.confirmed || C.hostile, jamming: C.t2 };
  const STEPS = [[5 * 6e4, 'm'], [15 * 6e4, 'm'], [30 * 6e4, 'm'], [36e5, 'h'], [3 * 36e5, 'h'], [6 * 36e5, 'h'], [12 * 36e5, 'h'], [H24, 'd'], [2 * H24, 'd'], [7 * H24, 'd'], [30 * H24, 'M'], [91 * H24, 'M'], [365 * H24, 'Y']];
  const xOf = (ms, W) => ((ms - win.a) / (win.b - win.a)) * W;
  const msOf = (x, W) => win.a + (x / W) * (win.b - win.a);
  function drawTL() {
    if (!win) resetWin();
    const dpr = window.devicePixelRatio || 1, W = tlc.clientWidth, H = tlc.clientHeight;
    if (!W) return;
    if (tlc.width !== Math.round(W * dpr) || tlc.height !== Math.round(H * dpr)) { tlc.width = Math.round(W * dpr); tlc.height = Math.round(H * dpr); }
    const g = tlg; g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
    const yb = 9, hb = 8;
    g.fillStyle = 'rgba(255,255,255,.06)'; g.fillRect(0, yb, W, hb);
    // recorded sensor data: t0 .. live edge (solid), live edge .. recording end (not recorded yet, hatched)
    const xr0 = Math.max(0, xOf(t0, W)), xl = Math.min(W, xOf(liveMs, W)), xr1 = Math.min(W, xOf(tEnd, W));
    if (xl > xr0) { g.fillStyle = 'rgba(255,255,255,.28)'; g.fillRect(xr0, yb, xl - xr0, hb); }
    if (xr1 > xl) { g.save(); g.beginPath(); g.rect(Math.max(0, xl), yb, xr1 - Math.max(0, xl), hb); g.clip(); g.strokeStyle = 'rgba(255,255,255,.12)'; for (let x = xl - 20; x < xr1 + 20; x += 5) { g.beginPath(); g.moveTo(x, yb + hb); g.lineTo(x + hb, yb); g.stroke(); } g.restore(); }
    // events of the recording up to the live edge
    events.forEach((e) => {
      const t = e.properties.type; if (!TICKCOL[t] || e.ms > liveMs || e.properties.tier === 1) return;
      const x = xOf(e.ms, W); if (x < 0 || x > W) return;
      g.fillStyle = TICKCOL[t]; g.fillRect(Math.round(x), t === 'jamming' ? yb + 1 : yb - 2, 1, t === 'jamming' ? hb - 2 : hb + 4);
    });
    // archived incidents (history database)
    archTimes.forEach(({ ms, f }) => {
      const x = xOf(ms, W); if (x < -4 || x > W + 4) return;
      g.fillStyle = OUT_COL[f.properties.outcome] || C.muted; g.beginPath(); g.moveTo(x, yb - 3); g.lineTo(x + 3.5, yb + hb / 2); g.lineTo(x, yb + hb + 3); g.lineTo(x - 3.5, yb + hb / 2); g.closePath(); g.fill();
    });
    // labels
    const span = win.b - win.a, target = span / Math.max(2, W / 70);
    const [step, unit] = STEPS.find(([st]) => st >= target) || STEPS[STEPS.length - 1];
    g.font = '10px "IBM Plex Mono", monospace'; g.textAlign = 'center'; g.fillStyle = 'rgba(255,255,255,.55)'; g.strokeStyle = 'rgba(255,255,255,.22)';
    const startLoc = win.a + REC_OFF;
    let tt;
    if (unit === 'M' || unit === 'Y') { const d = new Date(startLoc); tt = Date.UTC(d.getUTCFullYear(), unit === 'Y' ? 0 : d.getUTCMonth(), 1) - REC_OFF; }
    else tt = Math.floor(startLoc / step) * step - REC_OFF;
    for (let n = 0; n < 200 && tt <= win.b; n++) {
      const x = xOf(tt, W);
      if (x >= -1 && x <= W + 1) {
        const d = locD(tt);
        const lab = unit === 'm' || unit === 'h' ? (d.getUTCHours() === 0 && d.getUTCMinutes() === 0 ? `${d.getUTCDate()} ${MON[d.getUTCMonth()]}` : fmtHM(tt))
          : unit === 'd' ? `${d.getUTCDate()} ${MON[d.getUTCMonth()]}` : unit === 'M' ? `${MON[d.getUTCMonth()]} ${String(d.getUTCFullYear()).slice(2)}` : `${d.getUTCFullYear()}`;
        g.beginPath(); g.moveTo(Math.round(x) + .5, yb + hb + 1); g.lineTo(Math.round(x) + .5, yb + hb + 4); g.stroke();
        g.fillText(lab, x, yb + hb + 14);
      }
      if (unit === 'M' || unit === 'Y') { const d = locD(tt); tt = Date.UTC(d.getUTCFullYear() + (unit === 'Y' ? 1 : 0), d.getUTCMonth() + (unit === 'M' ? Math.round(step / (30 * H24)) : 0), 1) - REC_OFF; }
      else tt += step;
    }
    // live edge and playhead
    const xL = xOf(liveMs, W);
    if (xL >= 0 && xL <= W) { g.fillStyle = '#ff4d40'; g.fillRect(Math.round(xL) - 1, 2, 2, yb + hb + 1); }
    const xp = archiveRec ? xOf(archPlay ? archPlay.ms : archMs(archiveRec), W) : xOf(simMs, W);
    if (archPlay) { // the archived recording's span
      const xa = xOf(archPlay.start, W), xb = xOf(archPlay.start + archPlay.dur, W);
      g.fillStyle = 'rgba(128,224,255,.35)'; g.fillRect(Math.max(0, xa), yb, Math.max(2, Math.min(W, xb) - Math.max(0, xa)), hb);
    }
    if (xp >= 0 && xp <= W) { g.fillStyle = '#fff'; g.fillRect(Math.round(xp) - 1, 0, 2, yb + hb + 4); g.beginPath(); g.moveTo(xp - 4, 0); g.lineTo(xp + 4, 0); g.lineTo(xp, 5); g.fill(); }
    // window caption
    tlhint.dataset.win = `${fmtDay(win.a)} ${fmtHM(win.a)} – ${fmtDay(win.b) === fmtDay(win.a) ? '' : fmtDay(win.b) + ' '}${fmtHM(win.b)}`;
  }
  let hintTimer;
  const hint = (t) => { tlhint.textContent = t; tlhint.classList.add('on'); clearTimeout(hintTimer); hintTimer = setTimeout(() => tlhint.classList.remove('on'), 2600); };
  function seekAny(ms, centre) {
    if (archPlay && ms >= archPlay.start && ms <= archPlay.start + archPlay.dur) { archPlay.ms = ms; renderArch(); return; }
    const near = archTimes.find((a) => Math.abs(a.ms - ms) < Math.max(6 * 36e5, (win.b - win.a) * 0.01));
    if (ms >= t0 && ms <= liveMs) { seek(ms, false); if (ms < win.a || ms > win.b) { const sp = win.b - win.a; win = { a: ms - sp / 2, b: ms + sp / 2 }; } }
    else if (near) { archSel.value = String(near.k); archSel.onchange(); }
    else if (ms > liveMs) { seek(liveMs, false); hint('That time has not happened yet: showing the live edge.'); }
    else hint(`No sensor recording on ${fmtDay(ms)} ${fmtHM(ms)}. Recorded: ${fmtDay(t0)} ${fmtHM(t0)}–${fmtHM(tEnd)}; archived incidents are the ◆ marks.`);
    if (centre) { const sp = win.b - win.a; win = { a: ms - sp / 2, b: ms + sp / 2 }; drawTL(); }
  }
  tlc.addEventListener('wheel', (e) => {
    e.preventDefault();
    const W = tlc.clientWidth, r = tlc.getBoundingClientRect(), x = e.clientX - r.left;
    if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) { const d = ((e.deltaX || e.deltaY) / W) * (win.b - win.a); win = { a: win.a + d, b: win.b + d }; }
    else {
      const at = msOf(x, W), k = Math.exp(e.deltaY * 0.0015);
      let span = Math.min(MAX_SPAN, Math.max(MIN_SPAN, (win.b - win.a) * k));
      const f = x / W; win = { a: at - f * span, b: at + (1 - f) * span };
    }
    drawTL(); hint(tlhint.dataset.win);
  }, { passive: false });
  let drag = null;
  tlc.addEventListener('pointerdown', (e) => { drag = { x: e.clientX, a: win.a, b: win.b, moved: false }; tlc.setPointerCapture(e.pointerId); });
  tlc.addEventListener('pointermove', (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x; if (Math.abs(dx) > 3) drag.moved = true;
    if (drag.moved) { const d = -(dx / tlc.clientWidth) * (drag.b - drag.a); win = { a: drag.a + d, b: drag.b + d }; drawTL(); }
  });
  tlc.addEventListener('pointerup', (e) => {
    if (drag && !drag.moved) { const r = tlc.getBoundingClientRect(); seekAny(msOf(e.clientX - r.left, tlc.clientWidth), false); }
    drag = null;
  });
  tlc.addEventListener('dblclick', () => { resetWin(); drawTL(); hint('Last 24 hours'); });
  window.addEventListener('resize', drawTL);

  // the main incident's key moments, from the data (they differ per field)
  const evMs = (type, pred = () => true) => { const e = events.find((x) => x.properties.type === type && x.ms >= t0 && pred(x.properties.details || {})); return e ? e.ms : null; };
  const CUE_MS = evMs('tasking'), CONF_MS = evMs('confirmation', (d) => d.result === 'CONFIRMED');
  const MAIN_MS = CUE_MS ? Math.max(t0, CUE_MS - 12 * 60e3) : t0 + 14 * 60e3;
  document.querySelectorAll('[data-jump]').forEach((b) => b.addEventListener('click', () => {
    const main = b.dataset.jump === 'main' || b.dataset.jump === 'cue';
    const cueJump = b.dataset.jump === 'cue' && CUE_MS;
    const target = cueJump ? CUE_MS - 3 * 60e3 : main ? MAIN_MS : t0 + frameAt(b.dataset.jump) * stepMs;
    // demo shortcut: the night is recorded, so the live edge moves to its end and the presenter can play on
    startLive(); liveMs = Math.max(liveMs, target);  // the live edge moves to the event and goes on from there (alerts keep coming)
    if (cueJump) speedSel.value = '30';
    const i = Math.floor((target - t0) / stepMs); simMs = t0 + i * stepMs; show(i, false);
    const a = TL.meta.actors.find((x) => x.id === (main ? 'A1' : 'A2')) || TL.meta.actors[0];
    map.fitBounds(L.polyline(a.route.map(([x, y]) => [y, x])).getBounds().pad(0.5), PAD());
    setPlaying(true);
  }));
  document.addEventListener('keydown', (e) => { if (e.code === 'Space' && e.target.tagName !== 'INPUT') { e.preventDefault(); setPlaying(!playing); } });

  mountOverlayPanel();
  // Right-hand panels can be hidden; a slim edge tab brings them back (state remembered)
  {
    const hideBtn = document.createElement('button');
    hideBtn.className = 'asidehide'; hideBtn.title = 'Hide panels'; hideBtn.setAttribute('aria-label', 'Hide right-hand panels'); hideBtn.textContent = '›';
    const tabR = document.createElement('button');
    tabR.className = 'asidetab'; tabR.title = 'Show panels'; tabR.innerHTML = '<span>PANELS</span>';
    document.body.append(hideBtn, tabR);
    const setAside = (show_) => {
      document.body.classList.toggle('noaside', !show_); tabR.hidden = show_; hideBtn.hidden = !show_;
      try { localStorage.setItem('lg-aside', show_ ? 'shown' : 'hidden'); } catch (e) { /* ignore */ }
      setTimeout(() => { map.invalidateSize(); drawTL(); }, 260);
    };
    hideBtn.onclick = () => setAside(false); tabR.onclick = () => setAside(true);
    let shown = true; try { shown = localStorage.getItem('lg-aside') !== 'hidden'; } catch (e) { /* ignore */ }
    setAside(shown);
  }
  await breathe();
  // Demo start: the recording opens live, 8 s before the first WATCH (or first alert), and plays in
  // real time, so the first threat appears straight away. Everything earlier is still in the recording.
  const firstThreat = ALERTS.filter((a) => !a.field && a.status === 'active' && SEV_RANK[a.sev] >= 2).reduce((m, a) => Math.min(m, a.ms), Infinity);
  // first moment the fusion itself raises a cell to WATCH (posts corroborate a jammer): the threat panel changes
  const firstWatch = frames.find((f) => f.cells && Object.values(f.cells).some((c) => c[1] !== 'NONE'));
  // RF story: the walk is long and quiet, so open 6 min before the first CUE (the radio exchange at the pickup
  // is under way and the cell is already on WATCH); everything earlier is in the recording
  const firstCue = frames.find((f) => f.cells && Object.values(f.cells).some((c) => c[1] === 'CUE'));
  const firstHot = firstCue ? Date.parse(firstCue.t) - 6 * 60e3 : firstWatch ? Date.parse(firstWatch.t) : firstThreat;
  const DEMO_START = Number.isFinite(firstHot) ? Math.max(t0, firstHot - 8e3) : t0;
  const i0 = Math.floor((DEMO_START - t0) / stepMs);
  simMs = t0 + i0 * stepMs; liveMs = simMs;
  show(i0, false);
  updateDvr();
  updateScale();
  if (!new URLSearchParams(location.search).get('t')) { lastAlertMs = liveMs - 1; startLive(); setPlaying(true); }
  {
    // keep the boot screen up until every visible tile layer has drawn its first screen, so the map never
    // appears black; show progress per layer, give up waiting after 15 s
    const tl = []; map.eachLayer((l) => { if (l instanceof L.TileLayer) tl.push(l); });
    let done = 0, finished = false;
    const li = document.querySelector('#boot li[data-k="map"] .v');
    const fin = () => { if (finished) return; finished = true; bootStep('map', 'READY'); bootDone(); };
    const tick = () => { done += 1; if (li) li.textContent = `TILES ${done}/${tl.length}`; if (done >= tl.length) fin(); };
    tl.forEach((l) => { if (!l.isLoading || !l.isLoading()) { if (l._tiles && Object.keys(l._tiles).length) return tick(); } l.once('load', tick); });
    if (!tl.length) fin();
    setTimeout(fin, 15000);
  }
  loadOtherAlerts();
  { // opened from another field's alert: continue the live feed and show the alert's moment
    const q = new URLSearchParams(location.search), T = Number(q.get('t')), LV = Number(q.get('live'));
    if (T) {
      startLive(); liveMs = Math.min(tEnd, Math.max(liveMs, LV || T, T)); lastAlertMs = liveMs;
      seek(Math.max(t0, Math.min(T, liveMs)), false);
      const u = new URL(location.href); u.searchParams.delete('t'); u.searchParams.delete('live'); history.replaceState(null, '', u);
    }
  }

  // ------------------------------------------------- imagery sources ---
  // Lattice-style source manager: each imagery or derived layer over the topo base, with its date,
  // resolution and provenance, a toggle and an opacity slider.
  function imagerySources(map, { t1, t1Layer, t1Real, t1RealLayer, priorLayer, day0, kp }) {
    if (!map.getPane('imagery')) map.createPane('imagery').style.zIndex = 250; // above base tiles, below vectors
    const S2_URL = 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2021_3857/default/g/{z}/{y}/{x}.jpg';
    const ESRI_URL = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
    const t1p = t1.features[0]?.properties;  // undefined in a quiet field with no T1 changes
    const day = (iso) => iso.slice(0, 10);
    const ageTxt = (ms) => { const d = Math.round((day0 - ms) / 864e5); return d < 1 ? 'same day' : d < 60 ? `${d} days before ${DAY0_LABEL}` : d < 730 ? `${Math.round(d / 30)} months before ${DAY0_LABEL}` : `${Math.round(d / 365)} years before ${DAY0_LABEL}`; };
    const SRC = [
      {
        id: 's2', name: 'Sentinel-2 cloudless mosaic', tag: 'real', on: true, opacity: 0.7, short: '10 m, 2021 composite',
        layer: L.tileLayer(S2_URL, { pane: 'imagery', className: 'img-s2', maxZoom: 19, maxNativeZoom: 15, attribution: 'Sentinel-2 cloudless 2021 by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2021)' }),
        rows: [['Date', `2021 composite, ${ageTxt(Date.parse('2021-07-01'))}`], ['Resolution', '10 m'], ['Source', 'Copernicus Sentinel-2, EOX mosaic'], ['Quality', 'Cloud-free composite of many passes, so no single acquisition date. Same 10 m class as T1.']],
      },
      {
        id: 'esri', name: 'High-res basemap imagery', tag: 'stand-in', on: false, opacity: 1, short: '<span data-live="short">0.3 to 1 m, date varies by area</span>',
        layer: L.tileLayer(ESRI_URL, { pane: 'imagery', className: 'img-esri', maxZoom: 19, maxNativeZoom: 18, attribution: 'Esri World Imagery (stand-in for T3)' }),
        rows: [['Date', '<span data-live="date">Varies by area. Turn on to look it up here.</span>'], ['Resolution', '<span data-live="res">About 0.3 to 1 m, varies by area</span>'], ['Source', '<span data-live="src">Esri World Imagery (commercial providers)</span>'], ['Quality', 'Stands in for a T3 UAV or VHR capture. Not tasked, not of this event.']],
      },
      ...(t1p ? [{
        id: 't1', name: 'Scenario prior (synthetic)', tag: t1p.details.placeholder ? 'simulated' : 'real', on: true, opacity: 1, vector: true, short: `${day(t1p.time)}, ${ageTxt(Date.parse(t1p.time))}`,
        layer: t1Layer, set: (o) => t1Layer.eachLayer((l) => l.setStyle({ opacity: o })),
        rows: [['Date', `${day(t1p.time)}, ${ageTxt(Date.parse(t1p.time))}`], ['Resolution', '10 m inputs'], ['Source', t1p.source], ['Quality', t1p.details.placeholder ? 'Synthetic: the stretch of a documented channel (simulated history) that sets the corridor prior. Not a satellite detection.' : `Confidence ${t1p.confidence}.`]],
      }] : []),
      ...(t1Real.features.length ? [{
        id: 't1real', name: 'Real Sentinel-2 change', tag: 'real', on: true, opacity: 1, vector: true,
        short: `${t1Real.features.length} forest-loss areas, ${t1Real.features.filter((f) => f.properties.details.linear).length} linear`,
        layer: t1RealLayer, set: (o) => t1RealLayer.eachLayer((l) => l.setStyle({ opacity: o, fillOpacity: 0.25 * o })),
        rows: [['Date', t1Real.features[0].properties.source.replace(/^.*difference /, '').replace(/ \(tile.*$/, '')], ['Resolution', '20 m analysis of 10 m bands'], ['Source', 'Copernicus Sentinel-2 L2A (public AWS archive), forest mask ESA WorldCover'], ['Quality', `Not ground-truthed. Cloud-free pixels only (SCL 4/5 on all dates). ${t1Real.meta.method}. Yellow = elongated (possible new track), green = other forest loss. Not ground-truthed.`]],
      }] : []),
      ...(t1p ? [{
        id: 'prior', name: 'T1 corridor prior', tag: 'derived', on: true, opacity: 1, vector: true, short: '1 km cells, from T1 changes',
        layer: priorLayer, set: (o) => priorLayer.eachLayer((l) => { l.options.fo0 ??= l.options.fillOpacity; l.setStyle({ fillOpacity: l.options.fo0 * o }); }),
        rows: [['Date', `From the ${day(t1p.time)} change product`], ['Resolution', '1 km grid cells'], ['Source', 'Computed from T1 changes'], ['Quality', 'Raises the score of cells on known tracks.']],
      }] : []),
      {
        id: 'paths', name: 'Incident and route history', tag: 'simulated', on: true, opacity: 1, vector: true, group: 'Databases',
        short: `<span data-live="kpcount">${kp.feats.length} entries</span>`,
        filters: `<div class="ifilt">
            <label><input type="checkbox" data-kind="jamming" checked> Jamming tracks</label>
            <label><input type="checkbox" data-kind="migration" checked> Illustrative routes (invented)</label>
            <label class="since">Since <select aria-label="Show incidents since"><option value="0">all (12 months)</option><option value="180">6 months</option><option value="90">3 months</option><option value="30">1 month</option></select></label>
            <p class="ikey"><i style="background:${C.hostile}"></i>Confirmed <i style="background:${C.neutral}"></i>Cleared <i style="background:${C.unknown}"></i>Unresolved. Older tracks are fainter.</p>
          </div>`,
        layer: kp.layer, set: kp.setOpacity,
        rows: [['Contents', `${kp.feats.filter((f) => f.properties.kind === 'jamming' && !f.properties.valid_from).length} past jamming incidents over the last year, ${kp.feats.filter((f) => f.properties.kind === 'migration').length} illustrative routes (invented geometry). Tonight's route joins once T3 confirms it.`],
          ['Source', 'Simulated by sim/known_paths.py (fixed seed). Not real incident records.'],
          ['Corridors', `Approximate. Direction follows public reporting (${kp.routeNote || 'no route note'}); the geometry is invented.`],
          ['Use', 'Click a track for date, outcome and readings. Not yet fed into the T1 prior.']],
      },
    ];
    const tagCls = { real: 'real', 'stand-in': 'stand', placeholder: 'stand', derived: 'derived', simulated: 'stand' };
    const box = L.DomUtil.create('div', 'imagery');
    document.body.appendChild(box);
    L.DomEvent.disableClickPropagation(box); L.DomEvent.disableScrollPropagation(box);
    box.innerHTML = `<details open><summary>Layers <span class="count"></span></summary><ul>${SRC.map((x, i) => `
      ${i === 0 ? '<li class="grp">Imagery</li>' : x.group && x.group !== SRC[i - 1].group ? `<li class="grp">${x.group}</li>` : ''}
      <li data-id="${x.id}">
        <div class="ihead"><label><input type="checkbox" ${x.on ? 'checked' : ''}> ${x.name}</label><span class="itag ${tagCls[x.tag]}">${x.tag}</span></div>
        <p class="imeta">${x.short}</p>${x.filters || ''}
        <label class="iop"><span>Opacity</span><input type="range" min="0" max="100" value="${Math.round(x.opacity * 100)}" aria-label="${x.name} opacity"><output>${Math.round(x.opacity * 100)}%</output></label>
        <details class="imore"><summary>Details</summary><dl>${x.rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl></details>
      </li>`).join('')}</ul></details>`;
    // Collapsed, the panel shrinks to a slim icon tab on the left edge (no bar across the map); open, it
    // slides out as before. The state is remembered.
    const det = box.querySelector('details');
    const tab = document.createElement('button');
    tab.className = 'imgtab'; tab.title = 'Layers: imagery and databases';
    tab.innerHTML = '<svg width="16" height="16" viewBox="0 0 16 16"><path d="M8 2 L15 5.5 L8 9 L1 5.5 Z" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M1 8.5 L8 12 L15 8.5" fill="none" stroke="currentColor" stroke-width="1.3"/></svg><span>LAYERS</span><b class="tabcount"></b>';
    document.body.appendChild(tab);
    const setImgOpen = (o) => {
      det.open = o; box.classList.toggle('closed', !o); tab.hidden = o;
      try { localStorage.setItem('lg-layers', o ? 'open' : 'closed'); } catch (e) { /* storage blocked */ }
    };
    det.querySelector('summary').addEventListener('click', (e) => { e.preventDefault(); setImgOpen(false); });
    // Opens on hover over the edge tab, closes when the pointer leaves (not while a control inside has focus)
    let closeT;
    const openSoon = () => { clearTimeout(closeT); setImgOpen(true); };
    const closeSoon = () => { clearTimeout(closeT); closeT = setTimeout(() => { const ae = document.activeElement; if (!(ae && ae !== document.body && box.contains(ae) && ae.tagName === 'SELECT')) setImgOpen(false); }, 350); };
    tab.addEventListener('mouseenter', openSoon);
    tab.addEventListener('click', openSoon);
    box.addEventListener('mouseenter', () => clearTimeout(closeT));
    box.addEventListener('mouseleave', closeSoon);
    box.addEventListener('change', () => { if (!box.matches(':hover')) closeSoon(); });
    // Fixed height: the panel always ends a gap above the legend (whatever the legend's state), and its
    // content scrolls inside, so opening Details never pushes it over the legend.
    const fitImg = () => {
      const lg = document.querySelector('.leaflet-control.legend') || document.querySelector('.legend');
      const top = box.getBoundingClientRect().top;
      const bottom = lg ? lg.getBoundingClientRect().top - 8 : window.innerHeight - 120;
      box.style.height = box.style.maxHeight = `${Math.max(160, bottom - top)}px`;
    };
    window.addEventListener('resize', fitImg);
    setTimeout(() => {
      fitImg();
      const lg = document.querySelector('.legend');
      if (lg) { lg.addEventListener('toggle', fitImg, true); if (window.ResizeObserver) new ResizeObserver(fitImg).observe(lg); }
    }, 0);
    setImgOpen(false);
    const count = box.querySelector('.count');
    const apply = (x) => {
      if (x.on) { if (!map.hasLayer(x.layer)) x.layer.addTo(map); } else map.removeLayer(x.layer);
      if (x.vector) x.set(x.opacity); else x.layer.setOpacity(x.opacity);
      const li = box.querySelector(`li[data-id="${x.id}"]`);
      li.classList.toggle('off', !x.on);
      li.querySelector('.ihead input[type=checkbox]').checked = x.on;
      const r = li.querySelector('input[type=range]'); r.value = Math.round(x.opacity * 100); li.querySelector('output').textContent = `${r.value}%`;
      count.textContent = `${SRC.filter((y) => y.on).length} of ${SRC.length} on`;
      const tc = document.querySelector('.imgtab .tabcount'); if (tc) tc.textContent = `${SRC.filter((y) => y.on).length}/${SRC.length}`;
      if (x.id === 'esri' && x.on) lookupEsri();
    };
    const hli = box.querySelector('li[data-id="paths"]');
    if (hli) {
      hli.querySelectorAll('[data-kind]').forEach((c) => { c.onchange = () => { kp.state.kinds[c.dataset.kind] = c.checked; kp.update(); }; });
      hli.querySelector('.since select').onchange = (e) => { kp.state.sinceDays = Number(e.target.value); kp.update(); };
    }
    SRC.forEach((x) => {
      const li = box.querySelector(`li[data-id="${x.id}"]`);
      li.querySelector('.ihead input[type=checkbox]').onchange = (e) => { x.on = e.target.checked; apply(x); };
      li.querySelector('input[type=range]').oninput = (e) => { x.opacity = e.target.value / 100; apply(x); };
      apply(x);
    });

    // Capture date and resolution of the high-res imagery at the map centre, from Esri's public imagery metadata service.
    // Untested from the build machine: if the lookup fails the panel keeps the generic text.
    const live = (k, v) => { const el = box.querySelector(`li[data-id="esri"] [data-live="${k}"]`); if (el && v) el.textContent = v; };
    let esriTimer;
    async function lookupEsri() {
      const x = SRC.find((y) => y.id === 'esri'); if (!x.on) return;
      const c = map.getCenter(), b = map.getBounds(), sz = map.getSize();
      const q = new URLSearchParams({ geometry: `${c.lng},${c.lat}`, geometryType: 'esriGeometryPoint', sr: '4326', layers: 'top', tolerance: '0',
        mapExtent: `${b.getWest()},${b.getSouth()},${b.getEast()},${b.getNorth()}`, imageDisplay: `${sz.x},${sz.y},96`, returnGeometry: 'false', f: 'json' });
      live('date', 'Looking up the capture date at the map centre…');
      try {
        const r = await fetch(`https://metadata.maptiles.arcgis.com/arcgis/rest/services/World_Imagery_Metadata/MapServer/identify?${q}`);
        const a = (await r.json()).results?.[0]?.attributes;
        if (!a) throw new Error('no result');
        const pick = (re) => { const k = Object.keys(a).find((n) => re.test(n)); return k ? a[k] : null; };
        let d = pick(/^SRC_DATE2$/i) ?? pick(/SRC_DATE/i);
        if (typeof d === 'number') d = new Date(d).toISOString().slice(0, 10);
        else if (/^\d{8}$/.test(String(d))) d = `${String(d).slice(0, 4)}-${String(d).slice(4, 6)}-${String(d).slice(6, 8)}`;
        const res = pick(/SRC_RES/i), acc = pick(/SRC_ACC/i);
        live('date', d ? `${d} at map centre, ${ageTxt(Date.parse(d))}` : 'Not reported for this area');
        live('res', res ? `${res} m at map centre${acc ? `, positional accuracy ±${acc} m` : ''}` : 'Not reported for this area');
        live('short', `${res ? `${res} m` : 'Resolution not reported'}, ${d || 'date not reported'} here`);
        live('src', pick(/NICE_DESC|SRC_DESC|NICE_NAME/i) || 'Esri World Imagery');
      } catch (e) {
        live('date', 'Varies by area. Lookup unavailable.');
      }
    }
    map.on('moveend', () => { clearTimeout(esriTimer); esriTimer = setTimeout(lookupEsri, 400); });

    return { show: (id, o) => { const x = SRC.find((y) => y.id === id); x.on = true; if (o != null) x.opacity = o; apply(x); },
      state: (id) => { const x = SRC.find((y) => y.id === id); return x ? { on: x.on, opacity: x.opacity } : null; },
      tileLayers: () => SRC.filter((y) => !y.vector).map((y) => ({ layer: y.layer, on: y.on })),
      onChange: (fn) => box.addEventListener('input', fn) || box.addEventListener('change', fn) };
  }
})();
