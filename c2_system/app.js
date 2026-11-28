/* Lineguard C2 mock-up: plays back data/timeline.json produced by sim/simulate.py */
(async function () {
  const load = (p) => fetch(p).then((r) => r.json());
  const Q = new URLSearchParams(location.search);
  const LAYOUT = Q.get('layout') === 'dual' ? 'dual' : 'single';
  const MODE = ['servo', 'ring', 'power'].includes(Q.get('mode')) ? Q.get('mode') : 'ring';
  const [border, posts, grid, t1, TL, LAY] = await Promise.all([
    load('data/border.geojson'), load(`data/posts_${LAYOUT}.geojson`), load('data/grid.geojson'),
    load('data/t1.geojson'), load(`data/timeline_${LAYOUT}_${MODE}.json`), load('data/layouts.json'),
  ]);
  const [bordersAll, aoi] = await Promise.all([load('data/borders_all.geojson'), load('data/aoi.geojson')]);

  // layout switch + comparison table
  const laySel = document.getElementById('layout');
  const modeSel = document.getElementById('mode');
  laySel.value = LAYOUT; modeSel.value = MODE;
  const reload = () => { const u = new URL(location.href); u.searchParams.set('layout', laySel.value); u.searchParams.set('mode', modeSel.value); location.href = u.toString(); };
  laySel.onchange = reload; modeSel.onchange = reload;
  const DF = TL.meta.direction_finding;
  const fmt = (v, u) => (v == null ? '–' : `${v} ${u}`);
  document.getElementById('cmp').innerHTML = `<table><thead><tr><th>Setup</th><th>Posts</th><th>Median error</th><th>Median area</th><th>First cue</th></tr></thead><tbody>${
    LAY.layouts.map((l) => `<tr class="${l.layout === LAYOUT && l.mode === MODE ? 'cur' : ''}"><td>${l.label}</td><td>${l.n_posts}</td><td>${fmt(l.A1.median_err_km, 'km')}</td><td>${fmt(l.A1.median_area_km2, 'km²')}</td><td>${l.first_cue ?? '–'}</td></tr>`).join('')
  }</tbody></table><p>Simulated. Main event, every fix while the jammer is on. Error is the distance from the estimate to the true position; area is the uncertainty ellipse.${DF ? ` DF assumed: ${DF.label}, bearing error 1σ = hypot(${DF.system_error_deg}°, ${DF.beamwidth_deg}° / (2·√SNR)).` : ''}</p><p>Contrast event: ${LAY.layouts.map((l) => `${l.layout}/${l.mode} ${fmt(l.A2.median_err_km, 'km')}, ${fmt(l.A2.median_area_km2, 'km²')}`).join('; ')}.</p>`;

  const STATE_COLOR = { WATCH: '#f2c14e', CUE: '#f0564a', CONFIRMED: '#b48cff', CLEARED: '#49c47e' };
  const frames = TL.frames;
  const t0 = Date.parse(frames[0].t);
  const stepMs = TL.meta.step_s * 1000;
  const hhmm = (iso) => iso.slice(11, 16);
  const frameAt = (hm) => Math.max(0, frames.findIndex((f) => hhmm(f.t) >= hm));

  // ---------------------------------------------------------------- map ---
  const map = L.map('map', { preferCanvas: true, zoomControl: true }).setView([42.0, 27.5], 10);
  const bases = {
    'Satellite (Esri)': L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', { attribution: 'Esri World Imagery', maxZoom: 18 }),
    'Sentinel-2 10 m (EOX cloudless)': L.tileLayer('https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2021_3857/default/g/{z}/{y}/{x}.jpg', { attribution: 'Sentinel-2 cloudless 2021 by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2021)', maxZoom: 19, maxNativeZoom: 15 }),
    'OpenStreetMap': L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { attribution: '© OpenStreetMap contributors', maxZoom: 19 }),
    'Topo': L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', { attribution: '© OpenStreetMap, SRTM, © OpenTopoMap', maxZoom: 17 }),
  };
  bases['Satellite (Esri)'].addTo(map);

  const allBordersLayer = L.geoJSON(bordersAll, { interactive: false, style: { color: '#ffffff', weight: 1, opacity: 0.35 } });
  const aoiLayer = L.geoJSON(aoi, { interactive: false, style: { color: '#c8d3dc', weight: 1, dashArray: '4 6', opacity: 0.6, fill: false } });
  const borderLayer = L.layerGroup([
    L.geoJSON(border, { style: { color: '#ffffff', weight: 2.5, opacity: 0.9 } }).bindTooltip('BG–TR border, operating segment (Natural Earth 10 m, real)'),
  ]);

  const priorLayer = L.geoJSON(grid, {
    style: (f) => ({ stroke: false, fillColor: '#5aa9e6', fillOpacity: Math.max(0, (f.properties.prior - 0.1)) * 0.45 }),
  });

  const cellById = {};
  const cellLayer = L.geoJSON(grid, {
    style: () => ({ weight: 0, fillOpacity: 0 }),
    onEachFeature: (f, l) => { cellById[f.properties.id] = l; l.feature = f; },
  });

  const t1Layer = L.layerGroup();
  t1.features.forEach((f) => {
    const ll = f.geometry.coordinates.map(([x, y]) => [y, x]);
        L.polyline(ll, { color: '#5aa9e6', weight: 3, dashArray: '6 4' }).addTo(t1Layer)
      .bindTooltip(`<b>T1 change ${f.properties.time.slice(0, 10)} (Day −10)</b><br>${f.properties.details.label}<br>${f.properties.source}<br><span style="color:#4fb3ff">PLACEHOLDER geometry: real CDSE export pending</span>`);
  });

  const postMarkers = posts.features.map((f) => {
    const [x, y] = f.geometry.coordinates;
    const m = L.circleMarker([y, x], { radius: 7, color: '#0b1015', weight: 2, fillColor: '#49c47e', fillOpacity: 1 });
    m.bindTooltip('', { className: 'post-tip' });
    if (f.properties.id.startsWith('R')) m.setStyle({ radius: 6 });
    m.rf = L.circleMarker([y, x], { radius: 13, color: '#f0a23a', weight: 1.5, fill: false, dashArray: '3 3' });
    return m;
  });
  const postLayer = L.layerGroup(postMarkers);
  const rfLayer = L.layerGroup();

  const locLayer = L.layerGroup();
  const locPoly = L.polygon([], { color: '#f0a23a', weight: 2, dashArray: '5 4', fillOpacity: 0.08 });
  const locDot = L.circleMarker([0, 0], { radius: 4, color: '#f0a23a', fillOpacity: 1 });
  locPoly.bindTooltip('');

  const rayLayer = L.layerGroup();
  const dest = (ll, brg, km) => { const t = brg * Math.PI / 180; return L.latLng(ll.lat + km * Math.cos(t) / 111.32, ll.lng + km * Math.sin(t) / (111.32 * Math.cos(ll.lat * Math.PI / 180))); };
  const rayColor = (ji) => { const f = Math.min(1, ji / 255); return `rgb(255,${Math.round(220 - 170 * f)},${Math.round(60 - 40 * f)})`; };
  const taskLayer = L.layerGroup();
  const truthLayer = L.layerGroup();
  TL.meta.actors.forEach((a) => {
    L.polyline(a.route.map(([x, y]) => [y, x]), { color: '#ff4fd8', weight: 1.5, dashArray: '2 6', opacity: 0.7 })
      .bindTooltip(`Ground truth (simulated): ${a.label}`).addTo(truthLayer);
  });
  const actorMarkers = {};

  [allBordersLayer, aoiLayer, cellLayer, priorLayer, borderLayer, t1Layer, rfLayer, rayLayer, postLayer].forEach((l) => l.addTo(map));
  const layerCtl = L.control.layers(bases, {
    'Other borders': allBordersLayer,
    'Operating area': aoiLayer,
    'BG–TR border': borderLayer,
    'T1 changes': t1Layer,
    'T1 prior': priorLayer,
    'Fusion cells': cellLayer,
    'T2 posts': postLayer,
    'T2 RF activity': rfLayer,
    'Signal lines': rayLayer,
    'Uncertainty ellipse': locLayer,
    'T3 tasking area': taskLayer,
    'Ground truth (sim)': truthLayer,
  }, { collapsed: true }).addTo(map);

  const legend = L.control({ position: 'bottomleft' });
  legend.onAdd = () => {
    const d = L.DomUtil.create('div', 'legend');
    d.innerHTML = `
      <div class="grp"><span><i class="c" style="background:#49c47e"></i>Post OK</span><span><i class="c" style="background:#f0a23a"></i>Jammed</span><span><i class="c" style="background:#f0564a"></i>No lock</span><span><i class="c" style="background:#ff5fcf"></i>Spoofed</span></div>
      <div class="grp"><span><i style="background:#f2c14e"></i>Watch</span><span><i style="background:#f0564a"></i>Cue</span><span><i style="background:#b48cff"></i>Confirmed</span><span><i style="background:#5aa9e6;opacity:.6"></i>T1 prior</span></div>
      <div><i class="c" style="border:2px solid #fff;background:none"></i>Estimated jammer, ${MODE === 'power' ? 'lines from the posts that hear it' : 'measured bearings ±1σ'}</div>`;
    return d;
  };
  legend.addTo(map);
  map.fitBounds(aoiLayer.getBounds(), { padding: [10, 10] });

  // ------------------------------------------------------------ panels ---
  const ladder = document.getElementById('ladder');
  const ladderSpans = [...ladder.children];
  const tbody = document.querySelector('#posts tbody');
  tbody.innerHTML = TL.posts.map((p, i) => `<tr data-i="${i}"><td></td><td></td><td></td><td></td><td></td><td class="brg"></td></tr>`).join('');
  const postSec = document.getElementById('postsec');
  if (!DF) document.getElementById('posts').classList.add('nodf');
  const allBtn = document.getElementById('allposts');
  allBtn.onclick = () => { const on = postSec.classList.toggle('all'); allBtn.textContent = on ? 'Show active only' : 'Show all'; allBtn.setAttribute('aria-pressed', on); };
  const rows = [...tbody.querySelectorAll('tr')];
  rows.forEach((r, i) => r.addEventListener('click', () => map.setView(postMarkers[i].getLatLng(), 12)));

  const feed = document.getElementById('feed');
  const cardsEl = document.getElementById('cards');
  const events = TL.events.map((e) => ({ ...e, ms: Date.parse(e.properties.time) }));

  function describe(p) {
    const d = p.details || {};
    switch (p.type) {
      case 'change': return `T1 change: ${d.label}${d.placeholder ? ' (placeholder)' : ''}`;
      case 'jamming': return `${d.post} jammed, jamInd ${d.jamInd}`;
      case 'spoofing': return `${d.post} spoofed, drift ${d.position_drift_m ?? '?'} m`;
      case 'osnma_fail': return `${d.post} OSNMA authentication failed`;
      case 'rf_activity': return `${d.post} hears ${d.label}`;
      case 'localisation': return `Rough fix from ${d.n_posts} posts, ${d.a_km} × ${d.b_km} km`;
      case 'tasking': return `Cue: tasking ${d.asset}`;
      case 'confirmation': return `T3 ${d.result.toLowerCase()}: ${d.finding}`;
      default: return p.type;
    }
  }

  function geomCenter(g) {
    if (g.type === 'Point') return [g.coordinates[1], g.coordinates[0]];
    const ring = g.type === 'Polygon' ? g.coordinates[0] : g.coordinates;
    const n = ring.length;
    return [ring.reduce((s, c) => s + c[1], 0) / n, ring.reduce((s, c) => s + c[0], 0) / n];
  }

  let shownEvents = -1;
  function renderFeed(nowMs, flash) {
    const visible = events.filter((e) => e.ms <= nowMs);
    if (visible.length === shownEvents) return;
    if (!visible.length) { feed.innerHTML = '<li class="empty">Nothing yet. Press play.</li>'; shownEvents = 0; return; }
    const added = visible.length - Math.max(shownEvents, 0);
    shownEvents = visible.length;
    feed.innerHTML = visible.slice().reverse().map((e, i) => {
      const p = e.properties;
      const day = p.tier === 1 ? p.time.slice(5, 10) : p.time.slice(11, 16);
      const key = p.type === 'tasking' || p.type === 'confirmation' ? ' key' : '';
      return `<li class="tier${p.tier}${key}${flash && i < added ? ' new' : ''}" data-id="${p.id}" title="T${p.tier}, ${p.simulated ? 'simulated' : 'real'}"><span class="t">${day}</span><span>${describe(p)}</span></li>`;
    }).join('');
    feed.querySelectorAll('li').forEach((li) => li.addEventListener('click', () => {
      const e = events.find((x) => x.properties.id === li.dataset.id);
      map.setView(geomCenter(e.geometry), 12);
    }));
  }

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
  const uavIcon = (cls) => L.divIcon({ className: '', html: `<div class="uav ${cls}">UAV</div>`, iconSize: [40, 18], iconAnchor: [20, 9] });
  const baseIcon = L.divIcon({ className: '', html: '<div class="base">BASE</div>', iconSize: [44, 18], iconAnchor: [22, 9] });

  const fixedLayer = L.layerGroup().addTo(map);
  const predLayer = L.layerGroup().addTo(map);
  layerCtl.addOverlay(predLayer, 'Track and predicted path');
  layerCtl.addOverlay(droneLayer, 'T3 UAV');
  layerCtl.addOverlay(fixedLayer, 'Fixed-point UAV (comparison)');
  const ST = TL.meta.stats;

  let cardKey = '';
  function renderCards(nowMs, f) {
    const tasks = events.filter((e) => e.properties.type === 'tasking' && e.ms <= nowMs);
    const u = f.uav, nf = f.uav_fixed_point;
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
        L.polygon(d.aoi.map(([x, y]) => [y, x]), { color: conf ? '#3ccf7a' : '#ff5a4f', weight: 2, fillOpacity: 0.05 }).bindTooltip(`Tasking AOI ${d.id}`).addTo(taskLayer);
        const [clon, clat] = conf ? conf.geometry.coordinates : d.aoi_center;
        const thumb = conf ? `<div class="thumb ${d.chosen === 'drone' ? 'dronecam' : ''}"><img src="${tileUrl(clat, clon, 17)}" alt=""><span class="cross"></span><span class="lbl">Example image (Esri basemap), not a capture</span></div>` : '';
        const cmp = d.chosen === 'drone' ? `<p class="cmpline">Predicted-path UAV: ${ST.uav_acquired ? `finds the vehicle at ${ST.uav_acquired}` : `misses (closest ${ST.uav_min_miss_km} km)`}. UAV sent to the fixed cue point: ${ST.fixed_point_acquired ? `finds it at ${ST.fixed_point_acquired}` : `never finds it (closest ${ST.fixed_point_min_miss_km} km)`}.</p>` : '';
        return `<div class="card${conf ? ' done' : ''}">
          <div class="row"><b>${d.id}: ${d.chosen === 'drone' ? 'UAV' : 'VHR satellite'}</b><span class="status ${conf ? 'confirmed' : 'pending'}" id="tkstatus"></span></div>
          <p>${conf ? conf.properties.details.finding : d.reason}</p>
          ${cmp}
          ${thumb}
          <details><summary>Details</summary>
            <p>Why this asset: ${d.choice_reason}</p>
            <p>Created ${hhmm(d.created)}. ${d.drone.base_name}, ${d.drone.launch_min} min launch, ${d.drone.cruise_kmh} km/h, ~1 km night detection radius (all assumed).</p>
            <p>Sequence: the UAV flies to the intercept, its onboard thermal detector finds the vehicle and auto-tracks it (no manual flying; the operator can take over), the operator confirms from the feed, and from then on the UAV track is the position source. Near the jammer the UAV has no GNSS and navigates visual-inertially.</p>
            <p>Path prediction: Kalman filter on the fixes, path follows the T1 track when the vehicle is on it, corridor is 2σ. The UAV flies to the earliest point on that path it can reach and retargets on every new fix.</p>
            ${conf ? `<p>Why tasked: ${d.reason}</p>` : ''}
            <p>Alternative: ${d.satellite.label}. ${d.satellite.note}</p>
          </details>
          <div class="btns"><button data-act="t3" data-id="${d.id}">Compare imagery</button><button data-act="sat" data-id="${d.id}">Show satellite option</button></div>
        </div>`;
      }).join('');
      cardsEl.querySelectorAll('button[data-act]').forEach((b) => b.addEventListener('click', () => {
        const d = state.find((x) => x.d.id === b.dataset.id).d;
        if (b.dataset.act === 't3') openT3(d); else satPass(d);
      }));
    }
    const stEl = document.getElementById('tkstatus');
    if (stEl && u) {
      stEl.textContent = u.acquired ? (u.lock ? (u.confirmed ? 'Confirmed, auto-tracking' : 'Auto-tracking, operator to confirm') : 'Lock lost, reacquiring')
        : u.phase === 'launching' ? 'Launching'
        : u.phase.startsWith('searching') ? 'Searching corridor'
        : u.intercept_eta ? `Intercept in ${mmss(Date.parse(u.intercept_eta) - nowMs)}` : 'Searching';
    }

    // UAVs (positions come from the simulator)
    droneLayer.clearLayers();
    fixedLayer.clearLayers();
    const tk = state.find((x) => x.d.chosen === 'drone');
    if (tk && u) {
      const d = tk.d;
      const base = L.latLng(d.drone.base[1], d.drone.base[0]);
      const pos = L.latLng(u.pos[1], u.pos[0]);
      L.marker(base, { icon: baseIcon }).bindTooltip(`UAV base: ${d.drone.base_name} (assumed)`).addTo(droneLayer);
      if (u.intercept && !u.acquired) {
        const ip = L.latLng(u.intercept[1], u.intercept[0]);
        L.polyline([pos, ip], { color: '#ffffff', weight: 2, dashArray: '2 7', opacity: 0.9 }).addTo(droneLayer);
        L.marker(ip, { icon: L.divIcon({ className: '', html: `<div class="ipt">✕ Intercept ${u.intercept_eta ? hhmm(u.intercept_eta) : ''}</div>`, iconSize: [110, 16], iconAnchor: [8, 8] }) })
          .bindTooltip(`Intercept point on the predicted path<br>±${u.intercept_r_km} km (2σ), retargeted ${u.retargets}×`).addTo(droneLayer);
      }
      const col = u.acquired ? '#49c47e' : '#f0a23a';
      L.circle(pos, { radius: 1000, color: col, weight: 1, dashArray: '3 4', fillOpacity: 0.05 }).bindTooltip('Assumed night detection radius ~1 km (EO/IR)').addTo(droneLayer);
      L.marker(pos, { icon: uavIcon(u.acquired ? 'ok' : '') }).bindTooltip(`UAV ${u.phase}${u.miss_km != null ? `, ${u.miss_km} km from the vehicle (sim truth)` : ''}<br>GNSS ${u.gnss === 'DENIED' ? 'denied by the jammer: navigating visual-inertial' : 'OK'}`).addTo(droneLayer);
      if (u.gnss === 'DENIED') L.marker(pos, { icon: L.divIcon({ className: '', html: '<div class="gnssflag">GNSS denied · visual-inertial nav</div>', iconSize: [170, 14], iconAnchor: [-24, 7] }), interactive: false }).addTo(droneLayer);
      if (nf) {
        L.marker(L.latLng(nf.pos[1], nf.pos[0]), { icon: uavIcon('ghost') }).bindTooltip(`Comparison: UAV sent to the fixed cue point${nf.miss_km != null ? `, ${nf.miss_km} km from the vehicle` : ''}`).addTo(fixedLayer);
      }
    }
  }

  // track + prediction: estimated position, predicted path with widening 2σ corridor, +5/+10/+15 min marks
  function renderTrack(f) {
    predLayer.clearLayers();
    const tr = f.track;
    if (!tr) return;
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
    L.polygon([...left, ...right.reverse()], { stroke: false, fillColor: '#ff5fcf', fillOpacity: 0.12, interactive: false }).addTo(predLayer);
    L.polyline(path, { color: '#ff5fcf', weight: 3, dashArray: '8 6' }).bindTooltip(`Predicted path (${tr.pred[0].how === 'track' ? 'follows the T1 track' : 'straight line'}), ${tr.speed_kmh} km/h, heading ${tr.heading_deg}°`).addTo(predLayer);
    tr.pred.forEach((q) => {
      const ll = L.latLng(q.pos[1], q.pos[0]);
      L.circle(ll, { radius: q.r_km * 1000, color: '#ff5fcf', weight: 1, fill: false, opacity: 0.6, interactive: false }).addTo(predLayer);
      L.marker(ll, { icon: L.divIcon({ className: '', html: `<div class="pmark">+${q.t_min}′</div>`, iconSize: [30, 14], iconAnchor: [15, 7] }) })
        .bindTooltip(`Predicted position +${q.t_min} min, ±${q.r_km} km (2σ)`).addTo(predLayer);
    });
    const uavSrc = tr.source === 'uav';
    L.circleMarker(path[0], { radius: uavSrc ? 8 : 6, color: uavSrc ? '#49c47e' : '#ff5fcf', weight: 3, fillColor: '#111', fillOpacity: 1 })
      .bindTooltip(`Tracked vehicle, source: ${uavSrc ? 'UAV auto-track' : tr.source === 'posts' ? 'ground posts' : 'none (coasting)'}<br>Kalman filter, ${tr.fixes} fixes, ±${(tr.sigma_km * 2).toFixed(2)} km`).addTo(predLayer);
  }

  // satellite option: pass + high-res tile drop
  let satTimer;
  function satPass(d) {
    clearInterval(satTimer); satLayer.clearLayers();
    // show the drop over the 10 m Sentinel-2 view so the resolution jump is visible
    Object.values(bases).forEach((l) => map.removeLayer(l));
    bases['Sentinel-2 10 m (EOX cloudless)'].addTo(map);
    const c = L.latLng(d.aoi_center[1], d.aoi_center[0]);
    const from = L.latLng(c.lat + 0.6, c.lng + 0.12), to = L.latLng(c.lat - 0.6, c.lng - 0.12); // descending sun-synchronous-like track
    map.fitBounds(L.latLngBounds([L.latLng(c.lat + 0.25, c.lng - 0.3), L.latLng(c.lat - 0.25, c.lng + 0.3)]), { animate: false });
    L.polyline([from, to], { color: '#c77dff', weight: 1.5, dashArray: '4 6' }).bindTooltip('Satellite ground track (illustrative)').addTo(satLayer);
    const sat = L.marker(from, { icon: L.divIcon({ className: '', html: '<div class="sat">SAT</div>', iconSize: [40, 18], iconAnchor: [20, 9] }) }).addTo(satLayer);
    const t0 = performance.now(), dur = 3000;
    satTimer = setInterval(() => {
      const f = Math.min(1, (performance.now() - t0) / dur);
      sat.setLatLng(lerp(from, to, f));
      if (f >= 0.5 && !satLayer.tile) {
        const b = L.latLngBounds([L.latLng(c.lat - 0.011, c.lng - 0.015), L.latLng(c.lat + 0.011, c.lng + 0.015)]);
        satLayer.tile = b;
        L.rectangle(b, { color: '#c77dff', weight: 2, fill: false }).bindTooltip('VHR tile: EXAMPLE (Esri World Imagery), not a tasked capture').addTo(satLayer);
      }
      if (f >= 1) {
        clearInterval(satTimer); satLayer.removeLayer(sat); satLayer.tile = null;
        const vb = L.latLngBounds([L.latLng(c.lat - 0.011, c.lng - 0.015), L.latLng(c.lat + 0.011, c.lng + 0.015)]);
        if (!map.getPane('vhr')) map.createPane('vhr').style.zIndex = 350;
        map.setView(c, 14, { animate: false });
        L.tileLayer(ESRI, { bounds: vb, maxZoom: 19, maxNativeZoom: 18, pane: 'vhr' }).addTo(satLayer);
        L.popup({ autoPan: false }).setLatLng(L.latLng(c.lat + 0.011, c.lng)).setContent(`<b>VHR satellite option</b><br>${d.satellite.note}<br><button id="cmpbtn">Compare with Sentinel-2 10 m</button>`).openOn(map);
        setTimeout(() => { const btn = document.getElementById('cmpbtn'); if (btn) btn.onclick = () => openT3(d); }, 0);
      }
    }, 40);
  }

  // T3 modal: before/after slider, Sentinel-2 (10 m) under, high-res on top
  let mA, mB;
  function openT3(d) {
    document.getElementById('modal').hidden = false;
    const c = L.latLng(d.aoi_center[1], d.aoi_center[0]);
    if (!mA) {
      mA = L.map('t3a', { zoomControl: false, attributionControl: true });
      L.tileLayer(S2, { attribution: S2_ATTR, maxZoom: 19, maxNativeZoom: 15 }).addTo(mA);
      mB = L.map('t3b', { zoomControl: true, attributionControl: true });
      L.tileLayer(ESRI, { attribution: 'Esri World Imagery (example stand-in for T3)', maxZoom: 19, maxNativeZoom: 18 }).addTo(mB);
      mB.on('move zoom', () => mA.setView(mB.getCenter(), mB.getZoom(), { animate: false }));
      const slider = document.getElementById('swipe');
      const clip = () => { document.getElementById('t3b').style.clipPath = `inset(0 0 0 ${slider.value}%)`; document.getElementById('swipeline').style.left = `${slider.value}%`; };
      slider.oninput = clip; clip();
    }
    setTimeout(() => {
      mA.invalidateSize(); mB.invalidateSize();
      mB.setView(c, 16);
      [mA, mB].forEach((m) => {
        if (m.aoiPoly) m.removeLayer(m.aoiPoly);
        m.aoiPoly = L.polygon(d.aoi.map(([x, y]) => [y, x]), { color: '#c77dff', weight: 2, fill: false }).addTo(m);
      });
    }, 50);
  }
  document.getElementById('modal-close').onclick = () => { document.getElementById('modal').hidden = true; };

  // --------------------------------------------------------- render ---
  let lastCells = {};
  function render(i, flash) {
    const f = frames[i];
    const nowMs = Date.parse(f.t);
    document.getElementById('clock').textContent = `Day 0, ${hhmm(f.t)}`;
    document.getElementById('clock').title = `UTC${f.t.slice(19)}`;
    const RANK = { NONE: 0, WATCH: 1, CUE: 2, CONFIRMED: 3, CLEARED: 0 };
    let top = 'NONE', topScore = 0;
    Object.values(f.cells).forEach(([sc, st]) => { if (RANK[st] > RANK[top]) top = st; if (sc > topScore) topScore = sc; });
    ladder.dataset.s = top;
    ladderSpans.forEach((el, k) => { el.classList.toggle('on', k <= RANK[top]); el.classList.toggle('cur', k === RANK[top]); });
    document.getElementById('statusline').textContent = `Highest cell score ${topScore.toFixed(2)}${top === 'NONE' ? '' : top === 'CONFIRMED' ? ', confirmed by T3' : `, ${top === 'CUE' ? 'cue at 0.5' : 'watch at 0.2'}`}`;

    // posts
    rfLayer.clearLayers();
    let hot = 0;
    f.posts.forEach((r, k) => {
      const [ji, cn0, spoof, osnma, drift, rf] = r;
      const m = postMarkers[k];
      let col = '#49c47e';
      if (ji >= 40) col = '#f0a23a';
      if (osnma === 'NO_DATA') col = '#f0564a';
      if (spoof === 2) col = '#ff5fcf';
      m.setStyle({ fillColor: col, radius: ji >= 40 ? 9 : 7 });
      m.setTooltipContent(`<b>${TL.posts[k].id}</b> <span style="color:#ffb020">SIMULATED</span><br>jamInd ${ji}/255 · C/N0 ${cn0} dB-Hz<br>OSNMA ${osnma} · spoofDetState ${spoof}<br>drift ${drift ?? 'no fix'} m · RF ${rf ? 'yes' : 'no'}${r[6] != null ? `<br>bearing ${Math.round(r[6])}° ±${r[7]}°` : ''}`);
      if (rf) m.rf.addTo(rfLayer);
      const tds = rows[k].children;
      tds[0].innerHTML = `${TL.posts[k].id}${spoof === 2 ? '<span class="flag">spoofed</span>' : ''}${rf ? '<span class="flag" style="color:var(--t2)">RF</span>' : ''}`;
      tds[1].innerHTML = `<span class="bar" style="width:${Math.round(ji / 255 * 40)}px"></span>${ji}`;
      tds[2].textContent = cn0.toFixed(1);
      tds[3].innerHTML = `<span class="osnma-${osnma}">${osnma === 'NO_DATA' ? 'no data' : osnma}</span>`;
      tds[4].textContent = drift == null ? 'no fix' : drift;
      tds[5].textContent = r[6] != null ? `${String(Math.round(r[6])).padStart(3, '0')}° ±${Math.round(r[7])}°` : '';
      rows[k].classList.toggle('hot', ji >= 40 || spoof === 2 || osnma !== 'OK');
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
        l.setStyle({ fillColor: '#f2c14e', fillOpacity: s * 0.5, weight: 0 });
      } else {
        l.setStyle({ fillColor: STATE_COLOR[c[1]], fillOpacity: c[1] === 'WATCH' ? 0.35 : 0.55, weight: 1, color: STATE_COLOR[c[1]] });
      }
      const pr = l.feature.properties.prior;
      l.bindTooltip(`cell ${id} · prior ${pr}<br>score ${c ? c[0] : 0} · ${c ? c[1] : 'NONE'}`);
    });
    lastCells = f.cells;

    // signal lines from each hearing post to the estimated source
    rayLayer.clearLayers();
    const SRC = f.track ? f.track.source : 'posts';
    const dim = SRC === 'uav' ? 0.25 : 1; // posts become secondary once the UAV is auto-tracking
    if (f.loc) {
      const src = [f.loc.lat, f.loc.lon];
      f.posts.map((r, k) => [r, k]).filter(([r]) => r[0] >= 8 || r[6] != null).sort((a, b) => a[0][0] - b[0][0]).forEach(([r, k]) => {
        const ji = r[0];
        const f01 = Math.min(1, ji / 255);
        const from = postMarkers[k].getLatLng();
        const style = { color: rayColor(ji), weight: (1.5 + 7 * f01) * (dim < 1 ? 0.5 : 1), opacity: (0.45 + 0.5 * f01) * dim, lineCap: 'round' };
        if (r[6] != null) {
          // bearing line along the measured direction, plus a ±1σ wedge
          const len = Math.max(3, from.distanceTo(src) / 1000 + 3);
          const end = dest(from, r[6], len);
          L.polygon([from, dest(from, r[6] - r[7], len), dest(from, r[6] + r[7], len)], { stroke: false, fillColor: rayColor(ji), fillOpacity: 0.12 * dim }).addTo(rayLayer);
          L.polyline([from, end], style).bindTooltip(`${TL.posts[k].id} bearing ${Math.round(r[6])}° ±${r[7]}° (1σ)<br>jamInd ${ji}/255 (simulated)`).addTo(rayLayer);
        } else {
          L.polyline([from, src], style).bindTooltip(`${TL.posts[k].id} → estimated source<br>jamInd ${ji}/255 (simulated)`).addTo(rayLayer);
        }
      });
      L.circleMarker(src, { radius: 7, color: '#ffffff', weight: 2.5, opacity: dim, fill: false }).addTo(rayLayer)
        .bindTooltip(`Estimated jammer position (rough, simulated)<br>${f.loc.n_posts} posts · uncertainty ${f.loc.a_km}×${f.loc.b_km} km<br>est. EIRP ${f.loc.eirp_est_dbm} dBm`);
      L.circleMarker(src, { radius: 2, color: '#ffffff', fillOpacity: 1 }).addTo(rayLayer);
    }
    const srcTxt = { uav: 'Position source: UAV auto-track (thermal, ~25 m, assumed). Ground posts are secondary.', posts: 'Position source: ground posts.', coasting: 'Position source: none right now, track coasting on prediction.' }[SRC];
    document.getElementById('fix').innerHTML = `<b class="src src-${SRC}">${srcTxt}</b> ` + (f.loc
      ? `Post fix from ${f.loc.n_posts} posts: ${f.loc.area_km2 ?? '–'} km² area, ${f.loc.err_km ?? '–'} km from truth (simulated).`
      : 'No post fix: fewer than 2 posts hear a jammer.');

    // localisation
    if (f.loc) {
      locPoly.setLatLngs(f.loc_poly.map(([x, y]) => [y, x]));
      locPoly.setTooltipContent(`Rough localisation (simulated)<br>${f.loc.n_posts} posts · ${f.loc.a_km}×${f.loc.b_km} km (2σ)<br>est. EIRP ${f.loc.eirp_est_dbm} dBm`);
      locDot.setLatLng([f.loc.lat, f.loc.lon]);
      if (!locLayer.hasLayer(locPoly)) { locPoly.addTo(locLayer); locDot.addTo(locLayer); }
    } else {
      locLayer.clearLayers();
    }

    // actors (ground truth)
    const seen = new Set();
    f.actors.forEach((a) => {
      seen.add(a.id);
      if (!actorMarkers[a.id]) actorMarkers[a.id] = L.circleMarker([a.lat, a.lon], { radius: 5, color: '#ff4fd8', weight: 2, fillColor: '#111', fillOpacity: 1 }).addTo(truthLayer);
      actorMarkers[a.id].setLatLng([a.lat, a.lon]).bindTooltip(`${a.id} ground truth (simulated)${a.jam ? ' · jammer ON' : ''}${a.spoof ? ' · spoofer ON' : ''}${a.rf ? ' · drone link' : ''}`);
      actorMarkers[a.id].setStyle({ fillColor: a.jam ? '#ff4fd8' : '#111' });
    });
    Object.keys(actorMarkers).forEach((id) => { if (!seen.has(id)) { truthLayer.removeLayer(actorMarkers[id]); delete actorMarkers[id]; } });

    renderFeed(nowMs, flash);
    renderTrack(f);
    renderCards(nowMs, f);
    scrub.value = i;
  }

  // -------------------------------------------------------- playback ---
  const scrub = document.getElementById('scrub');
  const playBtn = document.getElementById('play');
  const speedSel = document.getElementById('speed');
  scrub.max = frames.length - 1;
  let simMs = t0, playing = false, lastTs = null, cur = -1;

  function show(i, flash) { if (i !== cur) { cur = i; render(i, flash); } }
  function tick(ts) {
    if (!playing) return;
    if (lastTs != null) simMs += (ts - lastTs) * Number(speedSel.value);
    lastTs = ts;
    let i = Math.floor((simMs - t0) / stepMs);
    if (i >= frames.length - 1) { i = frames.length - 1; setPlaying(false); }
    show(i, true);
    requestAnimationFrame(tick);
  }
  function setPlaying(p) {
    playing = p; playBtn.textContent = p ? '❚❚' : '▶'; playBtn.setAttribute('aria-label', p ? 'Pause' : 'Play'); lastTs = null;
    if (p) requestAnimationFrame(tick);
  }
  playBtn.onclick = () => setPlaying(!playing);
  scrub.oninput = () => { const i = Number(scrub.value); simMs = t0 + i * stepMs; show(i, false); };
  document.querySelectorAll('[data-jump]').forEach((b) => b.addEventListener('click', () => {
    const i = frameAt(b.dataset.jump); simMs = t0 + i * stepMs; show(i, false);
    const a = TL.meta.actors[b.dataset.jump < '22:30' ? 0 : 1];
    map.fitBounds(L.polyline(a.route.map(([x, y]) => [y, x])).getBounds().pad(0.8));
    setPlaying(true);
  }));
  document.addEventListener('keydown', (e) => { if (e.code === 'Space' && e.target.tagName !== 'INPUT') { e.preventDefault(); setPlaying(!playing); } });

  show(0, false);
})();
