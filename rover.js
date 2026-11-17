// Signal Rover - phone remote control (served by bridge/server.py at /rover).
// Joystick -> {"cmd":"drive","l","r"} every 100 ms while held (the STM32 stops after 500 ms without one).
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const DRIVE_MS = 100;

  const state = {
    ws: null, connected: false, status: {}, pose: null, poseAt: 0,
    records: [], session: '–', trail: [], layer: 'wifi', heat: true,
    tapMode: true, pending: null,   // tapMode: the user taps the rover's spot (no encoder/MPU yet)
    room: { w: 8, h: 6 },           // metres; start (0, 0) = bottom-left corner, as on the heat map page
    auto: { on: false, thr: 3, min: 0.3, max: 1.5 }, progress: null, selected: null,
  };

  // ---------------------------------------------------------------- storage (per-device conveniences)
  // the heat map page (app.js) keeps its room size under "signalAtlas.*" on the same origin
  const shared = {
    get(k, d) { try { const v = localStorage.getItem('signalAtlas.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem('signalAtlas.' + k, JSON.stringify(v)); } catch { /* private mode */ } },
  };
  const store = {
    get(k, d) { try { const v = localStorage.getItem('rover.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem('rover.' + k, JSON.stringify(v)); } catch { /* private mode */ } },
  };

  // ---------------------------------------------------------------- websocket
  let retry = 500;
  function connect() {
    const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
    state.ws = ws;
    ws.onopen = () => { state.connected = true; retry = 500; render(); };
    ws.onclose = () => {
      state.connected = false; state.status = {}; release(false); render();
      setTimeout(connect, retry); retry = Math.min(retry * 2, 5000);
    };
    ws.onmessage = (e) => { try { onMessage(JSON.parse(e.data)); } catch (err) { console.warn(err); } };
  }
  function send(obj) {
    if (state.ws && state.ws.readyState === 1) { state.ws.send(JSON.stringify(obj)); return true; }
    return false;
  }

  function onMessage(m) {
    switch (m.type) {
      case 'status': state.status = m; break;
      case 'session':
        state.records = (m.records || []).filter((r) => r.x != null);
        state.session = m.name; state.selected = null; heatCache = null; break;
      case 'record':
        state.records.push(m); heatCache = null;
        if (!m.auto) state.pending = null;
        if (m.auto) toast(`Point ${m.seq} marked (${m.trigger === 'rssi' ? 'signal changed' : m.trigger === 'distance' ? 'distance' : 'start'}) · ${fmt(m.wifi_rssi, 1)} dBm`);
        else toast(`Full measurement ${m.seq} saved · ${fmt(m.wifi_rssi, 1)} dBm`);
        break;
      case 'pose': {
        state.pose = m; state.poseAt = performance.now();
        const t = state.trail, last = t[t.length - 1];
        if (!last || Math.hypot(m.x - last[0], m.y - last[1]) > 0.03) { t.push([m.x, m.y]); if (t.length > 4000) t.shift(); }
        break;
      }
      case 'auto': state.auto = { on: !!m.on, thr: m.thr, min: m.min, max: m.max }; syncAutoUi(); break;
      case 'progress':
        state.progress = m.stage === 'done' ? null : m; break;
      case 'error': toast(m.msg, true); state.progress = null; break;
      default: return;
    }
    render();
  }

  // ---------------------------------------------------------------- joystick
  const joy = $('joy'), knob = $('knob');
  let active = null, out = { l: 0, r: 0 }, keyVec = { t: 0, s: 0 }, wakeLock = null;

  function mix(t, s) {
    const speed = +$('speed').value;
    let l = t + s, r = t - s;
    const m = Math.max(1, Math.abs(l), Math.abs(r));
    return { l: Math.round((l / m) * speed), r: Math.round((r / m) * speed) };
  }
  function setVec(t, s) {
    const dz = (v) => (Math.abs(v) < 0.12 ? 0 : v);
    out = mix(dz(t), dz(s));
    $('driveOut').textContent = `L ${out.l} · R ${out.r}`;
  }
  function moveKnob(dx, dy) { knob.style.transform = `translate(${dx * 100}%, ${dy * 100}%)`; }

  function fromPointer(e) {
    const r = joy.getBoundingClientRect(), R = r.width / 2;
    let dx = (e.clientX - r.left - R) / R, dy = (e.clientY - r.top - R) / R;
    const len = Math.hypot(dx, dy);
    if (len > 1) { dx /= len; dy /= len; }
    moveKnob(dx * 1.45, dy * 1.45);
    setVec(-dy, dx);
  }
  joy.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    if (state.progress) { toast('Measuring: keep the rover still until the point appears', true); return; }
    joy.setPointerCapture(e.pointerId);
    active = e.pointerId; joy.classList.add('active');
    fromPointer(e); pushDrive(); requestWake();
  });
  joy.addEventListener('pointermove', (e) => { if (e.pointerId === active) fromPointer(e); });
  for (const ev of ['pointerup', 'pointercancel', 'lostpointercapture'])
    joy.addEventListener(ev, (e) => { if (e.pointerId === active) release(true); });

  function release(sendStop) {
    active = null; keyVec = { t: 0, s: 0 };
    joy.classList.remove('active'); moveKnob(0, 0); setVec(0, 0);
    if (sendStop) { send({ cmd: 'drive', l: 0, r: 0 }); setTimeout(() => send({ cmd: 'drive', l: 0, r: 0 }), 120); }
  }
  function driving() { return active !== null || keyVec.t || keyVec.s; }
  function pushDrive() { if (driving() && !state.progress) send({ cmd: 'drive', l: out.l, r: out.r }); }
  setInterval(pushDrive, DRIVE_MS);

  $('stopBtn').addEventListener('click', () => { release(true); toast('Stopped'); });
  $('speed').addEventListener('input', () => { $('speedOut').textContent = `${$('speed').value} %`; store.set('speed', +$('speed').value); });

  // keyboard (laptop): arrows / WASD, space = stop
  const keys = new Set();
  const keyMap = { ArrowUp: 'f', KeyW: 'f', ArrowDown: 'b', KeyS: 'b', ArrowLeft: 'l', KeyA: 'l', ArrowRight: 'r', KeyD: 'r' };
  function keyUpdate() {
    keyVec = { t: (keys.has('f') ? 1 : 0) - (keys.has('b') ? 1 : 0), s: (keys.has('r') ? 1 : 0) - (keys.has('l') ? 1 : 0) };
    if (active === null) { setVec(keyVec.t, keyVec.s * 0.8); moveKnob(keyVec.s * 1.2, -keyVec.t * 1.2); }
    if (!driving()) release(true); else pushDrive();
  }
  addEventListener('keydown', (e) => {
    if (e.target.tagName === 'INPUT') return;
    if (e.code === 'Space') { e.preventDefault(); keys.clear(); release(true); return; }
    const k = keyMap[e.code]; if (!k || keys.has(k)) return;
    e.preventDefault(); keys.add(k); keyUpdate();
  });
  addEventListener('keyup', (e) => { const k = keyMap[e.code]; if (k) { keys.delete(k); keyUpdate(); } });
  addEventListener('blur', () => { keys.clear(); if (driving()) release(true); });
  document.addEventListener('visibilitychange', () => { if (document.hidden && driving()) release(true); });

  async function requestWake() {
    try { if ('wakeLock' in navigator && !wakeLock) { wakeLock = await navigator.wakeLock.request('screen'); wakeLock.addEventListener('release', () => { wakeLock = null; }); } } catch { /* not allowed */ }
  }

  // ---------------------------------------------------------------- auto-mark settings
  const autoEls = { on: $('autoOn'), thr: $('thr'), min: $('minD'), max: $('maxD') };
  function syncAutoUi() {
    const a = state.auto;
    autoEls.on.checked = a.on; autoEls.thr.value = a.thr; autoEls.min.value = a.min; autoEls.max.value = a.max;
    labelAuto();
  }
  function labelAuto() {
    $('thrOut').textContent = `${(+autoEls.thr.value).toFixed(1)} dB`;
    $('minOut').textContent = `${(+autoEls.min.value).toFixed(2)} m`;
    $('maxOut').textContent = `${(+autoEls.max.value).toFixed(2).replace(/0$/, '')} m`;
  }
  let autoTimer = 0;
  function pushAuto() {
    labelAuto();
    let min = +autoEls.min.value, max = +autoEls.max.value;
    if (max < min) { max = min; autoEls.max.value = max; }
    state.auto = { on: autoEls.on.checked, thr: +autoEls.thr.value, min, max };
    clearTimeout(autoTimer);
    autoTimer = setTimeout(() => send({ cmd: 'auto', ...state.auto }), 250);
    render();
  }
  for (const el of Object.values(autoEls)) el.addEventListener(el.type === 'checkbox' ? 'change' : 'input', pushAuto);

  // ---------------------------------------------------------------- actions
  $('measureBtn').addEventListener('click', () => {
    const spot = state.tapMode ? state.pending : state.pose;
    if (!spot) { toast(state.tapMode ? 'First tap the rover’s spot on the map' : 'No rover position yet', true); return; }
    release(true);
    if (send({ cmd: 'measure', x: +spot.x.toFixed(2), y: +spot.y.toFixed(2) })) {
      state.progress = { pct: 2, stage: 'start' }; render(); toast('Measuring: keep the rover still (~20 s)');
    }
  });
  $('zeroBtn').addEventListener('click', () => {
    if (!confirm('Make the rover\'s current spot the start (0, 0)? Use this before you begin; points already on the map keep their old positions.')) return;
    send({ cmd: 'zero' }); state.trail = []; render();
  });
  $('newBtn').addEventListener('click', () => {
    if (!confirm('Start a new session? The current one stays saved on the laptop.')) return;
    send({ cmd: 'new_session' }); state.trail = [];
  });
  document.querySelectorAll('[data-layer]').forEach((b) => b.addEventListener('click', () => {
    state.layer = b.dataset.layer; heatCache = null; store.set('layer', state.layer);
    document.querySelectorAll('[data-layer]').forEach((x) => x.setAttribute('aria-pressed', x === b));
    render();
  }));
  $('heatBtn').addEventListener('click', () => { state.heat = !state.heat; $('heatBtn').setAttribute('aria-pressed', state.heat); render(); });
  $('tapBtn').addEventListener('click', () => {
    state.tapMode = !state.tapMode; state.pending = null; store.set('tapMode', state.tapMode);
    $('tapBtn').setAttribute('aria-pressed', state.tapMode); render();
  });

  // ---------------------------------------------------------------- metrics + colour
  // Same colour scale as the heat map page (app.js layerMeta / layerRange): stretched over the measured
  // values, at least `span` wide. lo = worst end of the ramp, hi = best end.
  const LAYERS = {
    wifi: { key: 'wifi_rssi', better: 'high', span: 10, fallback: [-90, -40], unit: 'dBm', d: 0 },
    ble: { key: 'ble_rssi', better: 'high', span: 10, fallback: [-100, -50], unit: 'dBm', d: 0 },
    loss: { key: 'loss_pct', better: 'low', span: 5, fallback: [0, 20], unit: '%', d: 1 },
    rtt: { key: 'rtt_median', alt: 'rtt_ms', better: 'low', span: 10, fallback: [5, 80], unit: 'ms', d: 0 },
  };
  function applyRange(L) {
    const vals = state.records.map((r) => value(r, L)).filter((v) => v != null);
    let [lo, hi] = L.fallback;
    if (vals.length) {
      lo = Math.min(...vals); hi = Math.max(...vals);
      if (hi - lo < L.span) {
        const mid = (hi + lo) / 2; lo = mid - L.span / 2; hi = mid + L.span / 2;
        if (L.better === 'low' && lo < 0) { hi -= lo; lo = 0; }
      }
    }
    if (L.better === 'high') { L.lo = lo; L.hi = hi; } else { L.lo = hi; L.hi = lo; }
    L.loLbl = `${L.better === 'high' ? 'weak' : 'worst'} ${(+L.lo).toFixed(L.d)} ${L.unit}`;
    L.hiLbl = `${(+L.hi).toFixed(L.d)} ${L.unit} ${L.better === 'high' ? 'strong' : 'best'}`;
  }
  const RAMP = [[253, 118, 111], [239, 179, 94], [173, 221, 119], [71, 214, 213]];
  function value(r, L) { const v = r[L.key] ?? (L.alt ? r[L.alt] : null); return v == null || Number.isNaN(+v) ? null : +v; }
  function color(v, L, a = 1) {
    let t = (v - L.lo) / (L.hi - L.lo); t = Math.max(0, Math.min(1, t));
    const x = t * (RAMP.length - 1), i = Math.min(RAMP.length - 2, Math.floor(x)), f = x - i;
    const c = RAMP[i].map((c0, k) => Math.round(c0 + (RAMP[i + 1][k] - c0) * f));
    return `rgba(${c[0]},${c[1]},${c[2]},${a})`;
  }
  const fmt = (v, d = 0) => (v == null || Number.isNaN(+v) ? '–' : (+v).toFixed(d));

  // ---------------------------------------------------------------- map
  const cv = $('map'), ctx = cv.getContext('2d');
  let view = null, heatCache = null;

  function bounds() {
    const xs = [], ys = [];
    const add = (x, y) => { xs.push(x); ys.push(y); };
    add(0, 0);
    state.records.forEach((r) => add(r.x, r.y));
    if (state.tapMode) {   // a room-sized area to tap in, growing with the points
      add(-0.3, -0.3); add(state.room.w + 0.3, state.room.h + 0.3);
      if (state.pending) add(state.pending.x, state.pending.y);
    } else {
      state.trail.forEach(([x, y]) => add(x, y));
      if (state.pose) add(state.pose.x, state.pose.y);
    }
    let x0 = Math.min(...xs) - 1, x1 = Math.max(...xs) + 1, y0 = Math.min(...ys) - 1, y1 = Math.max(...ys) + 1;
    const span = Math.max(4, x1 - x0, y1 - y0);
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    return { x0: cx - span / 2, x1: cx + span / 2, y0: cy - span / 2, y1: cy + span / 2, span };
  }

  function draw() {
    const dpr = Math.min(2, devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); heatCache = null; }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const b = bounds();
    const scale = Math.min(w, h) / b.span, ox = (w - b.span * scale) / 2, oy = (h - b.span * scale) / 2;
    const X = (x) => ox + (x - b.x0) * scale, Y = (y) => h - oy - (y - b.y0) * scale;
    applyRange(LAYERS[state.layer]);
    view = { X, Y, scale, step: b.span > 12 ? 2 : b.span > 6 ? 1 : 0.5, invX: (px) => b.x0 + (px - ox) / scale, invY: (py) => b.y0 + (h - oy - py) / scale };
    const L = LAYERS[state.layer];

    // grid over the whole canvas (a wide laptop canvas shows more than the square bounds)
    const vx0 = b.x0 - ox / scale, vx1 = b.x1 + ox / scale, vy0 = b.y0 - oy / scale, vy1 = b.y1 + oy / scale;
    const step = b.span > 12 ? 2 : b.span > 6 ? 1 : 0.5;
    ctx.lineWidth = 1; ctx.font = '600 10px "Space Grotesk", system-ui'; ctx.fillStyle = '#5d7b90';
    for (let gx = Math.ceil(vx0 / step) * step; gx <= vx1; gx += step) {
      ctx.strokeStyle = Math.abs(gx) < 1e-6 ? '#2f5a70' : '#18324a';
      ctx.beginPath(); ctx.moveTo(X(gx), 0); ctx.lineTo(X(gx), h); ctx.stroke();
      ctx.fillText(`${+gx.toFixed(1)} m`, X(gx) + 3, h - 5);
    }
    for (let gy = Math.ceil(vy0 / step) * step; gy <= vy1; gy += step) {
      ctx.strokeStyle = Math.abs(gy) < 1e-6 ? '#2f5a70' : '#18324a';
      ctx.beginPath(); ctx.moveTo(0, Y(gy)); ctx.lineTo(w, Y(gy)); ctx.stroke();
      ctx.fillText(`${+gy.toFixed(1)}`, 4, Y(gy) - 3);
    }

    // heat (inverse-distance weighting, only near measured points)
    const pts = state.records.map((r) => ({ x: r.x, y: r.y, v: value(r, L) })).filter((p) => p.v != null);
    if (state.heat && pts.length >= 2) {
      const room = state.tapMode ? state.room : null;
      const key = `${state.layer}|${pts.length}|${b.x0.toFixed(2)}|${b.y0.toFixed(2)}|${b.span.toFixed(2)}|${w}x${h}|${room ? room.w + 'x' + room.h : '-'}`;
      if (!heatCache || heatCache.key !== key) heatCache = { key, img: heatImage(pts, b, L, w, h, X, Y, scale, room) };
      ctx.drawImage(heatCache.img, 0, 0, w, h);
    }

    // room outline (tap mode): same room as the heat map page, start at its bottom-left corner
    if (state.tapMode) {
      ctx.strokeStyle = '#5ba7ba'; ctx.lineWidth = 2; ctx.setLineDash([]);
      ctx.strokeRect(X(0), Y(state.room.h), state.room.w * scale, state.room.h * scale);
    }

    // start marker
    ctx.strokeStyle = '#8ba6b8'; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(X(0) - 6, Y(0)); ctx.lineTo(X(0) + 6, Y(0)); ctx.moveTo(X(0), Y(0) - 6); ctx.lineTo(X(0), Y(0) + 6); ctx.stroke();
    ctx.fillStyle = '#8ba6b8'; ctx.fillText('start', X(0) + 7, Y(0) + 13);

    // trail
    if (!state.tapMode && state.trail.length > 1) {
      ctx.strokeStyle = 'rgba(67,226,223,.55)'; ctx.lineWidth = 2; ctx.setLineDash([5, 5]);
      ctx.beginPath(); state.trail.forEach(([x, y], i) => (i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y)))); ctx.stroke();
      ctx.setLineDash([]);
    }

    // points
    for (const r of state.records) {
      const v = value(r, L), px = X(r.x), py = Y(r.y), sel = state.selected === r;
      ctx.fillStyle = v == null ? '#4d6475' : color(v, L);
      ctx.strokeStyle = sel ? '#fff' : '#0b2130'; ctx.lineWidth = sel ? 3 : 2;
      ctx.beginPath();
      if (r.auto) ctx.arc(px, py, sel ? 8 : 6, 0, Math.PI * 2); else ctx.rect(px - 7, py - 7, 14, 14);
      ctx.fill(); ctx.stroke();
    }

    // tapped measurement spot
    if (state.tapMode && state.pending) {
      const px = X(state.pending.x), py = Y(state.pending.y), pulse = 14 + 4 * Math.sin(performance.now() / 180);
      ctx.strokeStyle = '#f4bb69'; ctx.lineWidth = 2.5;
      ctx.beginPath(); ctx.arc(px, py, pulse, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(px - 9, py); ctx.lineTo(px + 9, py); ctx.moveTo(px, py - 9); ctx.lineTo(px, py + 9); ctx.stroke();
    }

    // rover + front ray (only when the rover tracks its own position)
    const p = state.tapMode ? null : state.pose;
    if (p) {
      const th = (p.theta * Math.PI) / 180, px = X(p.x), py = Y(p.y);
      if (p.front != null) {
        ctx.strokeStyle = p.blocked ? '#ff827b' : 'rgba(244,187,105,.7)'; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(X(p.x + p.front * Math.cos(th)), Y(p.y + p.front * Math.sin(th))); ctx.stroke();
      }
      ctx.save(); ctx.translate(px, py); ctx.rotate(-th);
      ctx.fillStyle = 'rgba(67,226,223,.18)'; ctx.beginPath(); ctx.arc(0, 0, 20, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#45e6e1'; ctx.strokeStyle = '#06222b'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(15, 0); ctx.lineTo(-10, 10); ctx.lineTo(-5, 0); ctx.lineTo(-10, -10); ctx.closePath(); ctx.fill(); ctx.stroke();
      ctx.restore();
    }
  }

  // room = {w, h}: fill the whole room like the heat map page (IDW p = 2, fading far from data);
  // no room (rover tracking mode): only patches within 1.2 m of a point.
  function heatImage(pts, b, L, w, h, X, Y, scale, room) {
    const off = document.createElement('canvas'), N = 96;
    off.width = N; off.height = N;
    const g = off.getContext('2d'), img = g.createImageData(N, N), cell = b.span / N, reach = 1.2;
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const x = b.x0 + (i + 0.5) * cell, y = b.y1 - (j + 0.5) * cell;
      if (room && (x < 0 || y < 0 || x > room.w || y > room.h)) continue;
      let num = 0, den = 0, near = Infinity;
      for (const p of pts) {
        const d2 = (x - p.x) ** 2 + (y - p.y) ** 2; near = Math.min(near, d2);
        const wgt = 1 / (d2 + 0.01); num += wgt * p.v; den += wgt;
      }
      let alpha;
      if (room) {
        alpha = 175 * Math.max(0, Math.min(1, 1 - (Math.sqrt(near) - 0.5) / 1.0));   // same mask as the heat map page
      } else {
        if (near > reach * reach) continue;
        alpha = 150 * Math.min(1, (1 - Math.sqrt(near) / reach) * 1.6);
      }
      const m = color(num / den, L).match(/\d+/g).map(Number);
      const k = (j * N + i) * 4;
      img.data[k] = m[0]; img.data[k + 1] = m[1]; img.data[k + 2] = m[2]; img.data[k + 3] = Math.round(alpha);
    }
    g.putImageData(img, 0, 0);
    // the image covers the square bounds; place it where draw() puts them
    const out = document.createElement('canvas'), dpr = Math.min(2, devicePixelRatio || 1);
    out.width = Math.round(w * dpr); out.height = Math.round(h * dpr);
    const o = out.getContext('2d'); o.imageSmoothingEnabled = true; o.scale(dpr, dpr);
    o.drawImage(off, X(b.x0), Y(b.y1), b.span * scale, b.span * scale);
    return out;
  }

  cv.addEventListener('click', (e) => {
    if (!view) return;
    const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    let best = null, bd = state.tapMode ? 16 : 26;
    for (const rec of state.records) { const d = Math.hypot(view.X(rec.x) - mx, view.Y(rec.y) - my); if (d < bd) { bd = d; best = rec; } }
    state.selected = best;
    if (!best && state.tapMode && !state.progress) {
      const snap = (v) => Math.round(v / 0.05) * 0.05;
      const clamp = (v, hi) => Math.max(0, Math.min(hi, v));   // inside the room, like the heat map page
      state.pending = { x: snap(clamp(view.invX(mx), state.room.w)), y: snap(clamp(view.invY(my), state.room.h)) };
    }
    render();
  });

  // ---------------------------------------------------------------- render
  let toastTimer = 0;
  function toast(msg, err = false) {
    const t = $('toast'); t.textContent = msg; t.classList.toggle('err', err); t.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2600);
  }
  function dot(id, on, bad) { const d = $(id); d.className = 'dot' + (on ? ' ok' : bad ? ' bad' : ''); }

  function render() {
    const s = state.status, p = state.pose, fresh = p && performance.now() - state.poseAt < 1500;
    dot('dBridge', state.connected, !state.connected);
    dot('dEsp', !!s.esp, state.connected && !s.esp);
    dot('dStm', fresh, state.connected && s.esp && !fresh);

    $('rRssi').innerHTML = p && p.rssi != null ? `${Math.round(p.rssi)}<small> dBm</small>` : '–';
    $('rFront').innerHTML = !fresh ? '–' : p.front == null ? '&gt;4<small> m</small>' : `${p.front.toFixed(2)}<small> m</small>`;
    $('rFrontBox').classList.toggle('warn', !!(fresh && p.blocked));
    $('rPoints').textContent = state.records.length;
    $('rAuto').textContent = state.auto.on ? `${state.auto.thr} dB` : 'OFF';

    const banner = $('banner');
    let msg = '', red = true;
    if (!state.connected) msg = 'Not connected to the laptop. Is the bridge running and the phone on the same hotspot?';
    else if (!s.esp) msg = 'ESP32 offline: power the rover and check the hotspot.';
    else if (!fresh) { msg = 'Rover (STM32) not answering: check its power and the A9/A10 link.'; red = false; }
    else if (p.blocked) msg = 'Obstacle ahead (< 20 cm): forward is blocked. Reverse or turn.';
    else if (p.busy && !state.progress) { msg = 'Marking a point…'; red = false; }
    banner.textContent = msg; banner.className = 'banner' + (msg ? ' show' : '') + (red ? ' red' : ' amber');

    const L = LAYERS[state.layer];
    applyRange(L);
    $('legLo').textContent = L.loLbl; $('legHi').textContent = L.hiLbl;
    const r = state.selected;
    $('info').innerHTML = r
      ? `<b>${r.auto ? 'Auto' : 'Full'} point ${r.seq}</b> at (${fmt(r.x, 2)}, ${fmt(r.y, 2)}) m · Wi-Fi <b>${fmt(r.wifi_rssi, 1)}</b> dBm · BLE ${fmt(r.ble_rssi, 1)} · loss ${fmt(r.loss_pct)} % · ${fmt(r.rtt_median ?? r.rtt_ms, 0)} ms`
      : state.tapMode
        ? (state.pending ? `Spot <b>(${fmt(state.pending.x, 2)}, ${fmt(state.pending.y, 2)}) m</b>: stop the rover there and press <b>Measure</b>.`
                         : 'Drive, stop, then <b>tap the rover’s spot</b> on the map and press <b>Measure</b>. Grid lines are ' + (view ? view.step : 1) + ' m apart; the cross is the start.')
        : p ? `Rover at (${fmt(p.x, 2)}, ${fmt(p.y, 2)}) m, heading ${fmt(p.theta)}°${p.imu_ok === false ? ' · <b>no MPU: turns are not tracked</b>' : ''}` : 'Tap a point to see its readings.';

    const pr = state.progress;
    $('progress').classList.toggle('show', !!pr);
    $('progressBar').style.width = pr ? `${pr.pct}%` : '0';
    $('measureBtn').disabled = !s.esp || !!pr || (state.tapMode ? !state.pending : !fresh);
    $('measureBtn').textContent = pr ? `Measuring… ${pr.pct}%` : state.tapMode && !state.pending ? 'Tap the spot first' : 'Measure';
    $('autoCard').classList.toggle('off', state.tapMode);
    $('roomRow').classList.toggle('hide', !state.tapMode);
    joy.classList.toggle('locked', !!pr);
    $('session').textContent = `Session ${state.session} · ${s.ssid ? 'Wi-Fi ' + s.ssid : 'no ESP32'}`;
    draw();
  }

  // ---------------------------------------------------------------- start
  $('speed').value = store.get('speed', 55); $('speedOut').textContent = `${$('speed').value} %`;
  state.layer = store.get('layer', 'wifi');
  state.tapMode = store.get('tapMode', true); $('tapBtn').setAttribute('aria-pressed', state.tapMode);
  state.room = { w: shared.get('roomWidth', 8), h: shared.get('roomHeight', 6) };
  $('roomW').value = state.room.w; $('roomH').value = state.room.h;
  for (const [id, key] of [['roomW', 'w'], ['roomH', 'h']]) $(id).addEventListener('change', (e) => {
    const v = +e.target.value;
    if (!Number.isFinite(v) || v < 2 || v > 30) { e.target.value = state.room[key]; return; }
    state.room[key] = v; shared.set('roomWidth', state.room.w); shared.set('roomHeight', state.room.h);
    if (state.pending) state.pending = { x: Math.min(state.pending.x, state.room.w), y: Math.min(state.pending.y, state.room.h) };
    heatCache = null; render();
  });
  if (state.tapMode && state.auto.on) { /* auto-mark is meaningless without odometry */ }
  document.querySelectorAll('[data-layer]').forEach((x) => x.setAttribute('aria-pressed', x.dataset.layer === state.layer));
  syncAutoUi();
  addEventListener('resize', () => { heatCache = null; render(); });
  setInterval(render, 500);   // pose freshness + banner even when nothing arrives
  setInterval(() => { if (state.tapMode && state.pending) draw(); }, 60);   // pulse the tapped spot
  connect();
  render();
})();
