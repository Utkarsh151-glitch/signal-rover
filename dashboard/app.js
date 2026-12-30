/* Signal Atlas dashboard.
   Live mode: records from bridge/server.py over WebSocket (/ws); click the map to measure there.
   Demo mode: the illustrative readings from the Review 1 presentation (P13 matches slide 15);
   they are not measurements. Heat map = inverse-distance weighting, paper eq. (13), power 2. */
const demoReadings = [
  [0.6,0.7,-84,16.2,68,2],[1.4,0.8,-79,12.6,61,2],[2.4,0.8,-73,9.8,50,1],
  [3.4,0.8,-68,5.2,38,0],[4.5,0.8,-65,3.1,31,0],[5.5,0.8,-61,1.8,26,0],
  [6.7,0.8,-56,0.9,21,0],[7.2,1.7,-54,0.5,20,0],[6.5,2.2,-58,1.2,25,0],
  [5.5,2.2,-62,2.1,29,0],[4.5,2.2,-67,3.8,33,0],[3.4,2.2,-70,6.4,41,1],
  [2.4,1.8,-72,11.5,48,3],[1.3,2.2,-77,10.1,55,1],[0.7,3.3,-74,7.3,43,0],
  [1.6,3.5,-70,4.8,35,0],[2.8,3.6,-67,3.0,31,0],[3.8,3.8,-63,2.4,29,0],
  [5.0,3.6,-59,1.3,24,0],[6.1,3.6,-53,0.7,20,0],[7.2,3.6,-49,0.4,18,0],
  [7.2,4.3,-47,0.2,17,0],[5.2,4.25,-51,0.3,20,0],[3.9,4.4,-57,1.2,23,0]
];

const $ = (selector) => document.querySelector(selector);
const ns = 'http://www.w3.org/2000/svg';
const svgEl = (tag, attributes = {}) => {
  const element = document.createElementNS(ns, tag);
  Object.entries(attributes).forEach(([key,value]) => element.setAttribute(key, String(value)));
  return element;
};
const store = {
  get(key, fallback) { try { const v = localStorage.getItem(`signalAtlas.${key}`); return v === null ? fallback : JSON.parse(v); } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(`signalAtlas.${key}`, JSON.stringify(value)); } catch { /* storage unavailable */ } }
};

let mode = 'demo';               // 'live' | 'demo'
let points = [];                 // {id,x,y,wifi,ble,loss,rtt,jitter,errors,record}
let activeLayer = 'wifi';
let selectedIndex = 0;
let scanIndex = -1;
let replayTimer = null;
let roomWidth = store.get('roomWidth', 8);
let roomHeight = store.get('roomHeight', 6);
let gammaR = store.get('gammaR', -73);
let gammaL = store.get('gammaL', 8);

const link = {ws:null, bridge:false, esp:false, stm:false, rssi:null, session:null, liveRecords:[], viewing:null, viewingRecords:[], progress:null, pending:null, simulated:false};

const px = x => 100 + x / roomWidth * 640;
const py = y => 540 - y / roomHeight * 480;
const pointName = id => `P${String(id).padStart(2,'0')}`;
const fmt = (value, digits = 0, unit = '') => value === null || value === undefined || Number.isNaN(value) ? '—' : `${Number(value).toFixed(digits).replace('-', '−')}${unit}`;
const isFlagged = point => (point.wifi !== null && point.wifi <= gammaR) || (point.loss !== null && point.loss > gammaL);
const qualityOf = point => isFlagged(point) ? 'poor' : point.wifi !== null && point.wifi <= -61 ? 'fair' : 'good';

const layerMeta = {
  wifi:{name:'WI-FI RSSI',unit:'dBm',better:'high',span:10,fallback:[-90,-40],digits:0},
  ble:{name:'BLE RSSI',unit:'dBm',better:'high',span:10,fallback:[-100,-50],digits:0},
  loss:{name:'PACKET LOSS',unit:'%',better:'low',span:5,fallback:[0,20],digits:1},
  rtt:{name:'LATENCY (MEDIAN RTT)',unit:'ms',better:'low',span:10,fallback:[5,80],digits:0},
  jitter:{name:'JITTER',unit:'ms',better:'low',span:5,fallback:[0,30],digits:1},
  errors:{name:'UART ERRORS',unit:'',better:'low',span:3,fallback:[0,3],digits:0}
};
const ramp = [[0xfd,0x76,0x6f],[0xef,0xb3,0x5e],[0xad,0xdd,0x77],[0x47,0xd6,0xd5]];   // bad -> good

function rampColor(goodness) {
  const g = Math.max(0, Math.min(1, goodness)) * (ramp.length - 1);
  const i = Math.min(ramp.length - 2, Math.floor(g));
  const t = g - i;
  return ramp[i].map((c, k) => Math.round(c + (ramp[i + 1][k] - c) * t));
}

/* ---------------------------------------------------------------- data */

function fromRecord(record, index) {
  const num = v => (v === null || v === undefined || v === '' ? null : Number(v));
  return {id:index + 1, x:num(record.x), y:num(record.y), wifi:num(record.wifi_rssi), ble:num(record.ble_rssi), loss:num(record.loss_pct),
          rtt:num(record.rtt_median ?? record.rtt_ms), jitter:num(record.jitter_ms), errors:num(record.uart_errors), record};
}

function demoPoints() {
  return demoReadings.map(([x,y,rssi,loss,latency,errors], index) => ({
    id:index + 1, x:x * roomWidth / 8, y:y * roomHeight / 6, wifi:rssi, ble:null, loss, rtt:latency, jitter:null, errors, record:null
  }));
}

function layerValues(layer) {
  return points.slice(0, scanIndex + 1).map(p => p[layer]).filter(v => v !== null && Number.isFinite(v));
}

function layerRange(layer) {
  const meta = layerMeta[layer];
  const values = layerValues(layer);
  if (!values.length) return meta.fallback;
  let lo = Math.min(...values), hi = Math.max(...values);
  if (hi - lo < meta.span) {
    const mid = (hi + lo) / 2;
    lo = mid - meta.span / 2; hi = mid + meta.span / 2;
    if (meta.better === 'low' && lo < 0) { hi -= lo; lo = 0; }
  }
  return [lo, hi];
}

function goodnessOf(value, layer, range = layerRange(layer)) {
  const t = (value - range[0]) / (range[1] - range[0] || 1);
  return layerMeta[layer].better === 'high' ? t : 1 - t;
}

function colorFor(point, layer = activeLayer) {
  const value = point[layer];
  if (value === null || value === undefined) return '#4a6273';
  const [r,g,b] = rampColor(goodnessOf(value, layer));
  return `rgb(${r},${g},${b})`;
}

/* ---------------------------------------------------------------- heat map (IDW, eq. 13) */

const heatCanvas = document.createElement('canvas');

function renderHeatImage() {
  const image = $('#heatImage');
  const measured = points.slice(0, scanIndex + 1).filter(p => p[activeLayer] !== null && p[activeLayer] !== undefined);
  if (!$('#heatmapToggle').checked || !measured.length) { image.setAttribute('opacity', 0); return; }
  const cell = 0.1;                                   // metres
  const cols = Math.max(1, Math.round(roomWidth / cell));
  const rows = Math.max(1, Math.round(roomHeight / cell));
  heatCanvas.width = cols; heatCanvas.height = rows;
  const ctx = heatCanvas.getContext('2d');
  const img = ctx.createImageData(cols, rows);
  const range = layerRange(activeLayer);
  for (let r = 0; r < rows; r++) {
    const cy = roomHeight - (r + 0.5) * cell;         // canvas row 0 = top of the room
    for (let c = 0; c < cols; c++) {
      const cx = (c + 0.5) * cell;
      let wSum = 0, vSum = 0, dMin = Infinity, exact = null;
      for (const p of measured) {
        const d2 = (cx - p.x) ** 2 + (cy - p.y) ** 2;
        if (d2 < 1e-6) { exact = p[activeLayer]; dMin = 0; break; }
        const w = 1 / d2;                             // power p = 2
        wSum += w; vSum += w * p[activeLayer];
        dMin = Math.min(dMin, Math.sqrt(d2));
      }
      const value = exact !== null ? exact : vSum / wSum;
      const [R,G,B] = rampColor(goodnessOf(value, activeLayer, range));
      // Mask to the sampled area: full colour within 0.5 m of a point, fading to nothing at 1.5 m.
      // (Interpolating across the whole room would show values where nothing was measured.)
      const confidence = Math.max(0, Math.min(1, 1 - (dMin - 0.5) / 1.0));
      const k = (r * cols + c) * 4;
      img.data[k] = R; img.data[k + 1] = G; img.data[k + 2] = B; img.data[k + 3] = Math.round(190 * confidence);
    }
  }
  ctx.putImageData(img, 0, 0);
  image.setAttribute('href', heatCanvas.toDataURL());
  image.setAttribute('opacity', 0.85);
}

/* ---------------------------------------------------------------- rendering */

function renderMap() {
  const measured = points.slice(0, scanIndex + 1);
  renderHeatImage();
  $('#heatmapGroup').replaceChildren();

  const route = $('#scanRoute');
  route.replaceChildren();
  const pathOf = list => list.map((point,index) => `${index ? 'L' : 'M'}${px(point.x)} ${py(point.y)}`).join(' ');
  if (points.length > 1) route.append(svgEl('path',{d:pathOf(points),class:'scan-route-plan'}));
  if (measured.length > 1) route.append(svgEl('path',{d:pathOf(measured),class:'scan-route-done'}));

  const markerGroup = $('#scanPoints');
  markerGroup.replaceChildren();
  const labelEvery = Math.max(1, Math.ceil(points.length / 6));
  points.forEach((point,index) => {
    const group = svgEl('g',{class:`scan-point${index === selectedIndex ? ' selected' : ''}${isFlagged(point) ? ' weak' : ''}${index > scanIndex ? ' future' : ''}`,tabindex:index <= scanIndex ? 0 : -1,role:'button','aria-label':`${pointName(point.id)}, ${fmt(point.wifi,0,' dBm')}, ${fmt(point.loss,1,'%')} packet loss`});
    group.append(svgEl('circle',{cx:px(point.x),cy:py(point.y),r:15,class:'point-hit'}));
    group.append(svgEl('circle',{cx:px(point.x),cy:py(point.y),r:9,class:'point-ring'}));
    group.append(svgEl('circle',{cx:px(point.x),cy:py(point.y),r:4.5,class:'point-core'}));
    if (index % labelEvery === 0 || index === points.length - 1 || index === selectedIndex) {
      const label = svgEl('text',{x:px(point.x)+11,y:py(point.y)-11});
      label.textContent = pointName(point.id);
      group.append(label);
    }
    group.addEventListener('click',event => {event.stopPropagation();selectPoint(index)});
    group.addEventListener('keydown',event => {if(event.key === 'Enter' || event.key === ' '){event.preventDefault();selectPoint(index)}});
    markerGroup.append(group);
  });

  const rover = $('#roverMarker');
  rover.replaceChildren();
  if (scanIndex >= 0 && points[scanIndex]) {
    const point = points[scanIndex];
    const x = px(point.x), y = py(point.y);
    rover.append(svgEl('circle',{cx:x,cy:y,r:16,class:'rover-ring'}));
    rover.append(svgEl('circle',{cx:x,cy:y,r:10,class:'rover-body'}));
    rover.append(svgEl('path',{d:`M${x-5} ${y+2}L${x} ${y-5}L${x+5} ${y+2}M${x-4} ${y+4}h8`,class:'rover-icon'}));
    const tagX = x > 650 ? x - 60 : x + 21;
    rover.append(svgEl('rect',{x:tagX,y:y+12,width:48,height:20,rx:5,class:'rover-tag'}));
    const tag = svgEl('text',{x:tagX+24,y:y+25,'text-anchor':'middle',class:'rover-text'});
    tag.textContent = mode === 'live' ? 'NODE' : 'ROVER';
    rover.append(tag);
  }

  const pending = $('#pendingMarker');
  pending.replaceChildren();
  if (link.pending) {
    const x = px(link.pending.x), y = py(link.pending.y);
    pending.append(svgEl('circle',{cx:x,cy:y,r:14,class:'pending-ring'}));
    pending.append(svgEl('circle',{cx:x,cy:y,r:3,fill:'#43e2df'}));
  }
}

function setText(selector, text) { $(selector).textContent = text; }

function renderInspector() {
  const point = points[selectedIndex];
  const fieldsBox = $('#recordFieldsBox');
  if (!point) {
    setText('#selectedPointTitle', 'No points yet'); setText('#inspectorNo', '–');
    $('#selectedCoordinates').textContent = mode === 'live' ? 'Click the room map to measure at that spot.' : '—';
    ['#selectedRssi','#selectedLoss','#selectedLatency','#selectedErrors','#selectedPosition'].forEach(s => setText(s,'—'));
    const badge = $('#qualityBadge'); badge.className = 'quality-badge fair'; badge.textContent = 'WAITING';
    setText('#selectedSignalHint', 'Each stop measures Wi-Fi RSSI, a 50-packet link test and the BLE beacon.');
    fieldsBox.hidden = true;
    return;
  }
  setText('#selectedPointTitle', `Point ${String(point.id).padStart(2,'0')}`);
  setText('#inspectorNo', `P${String(point.id).padStart(2,'0')}`);   // header shows the selected point (it was a fixed section number)
  $('#selectedCoordinates').innerHTML = `X ${point.x.toFixed(2)} m <span>·</span> Y ${point.y.toFixed(2)} m`;
  setText('#selectedRssi', fmt(point.wifi, mode === 'live' ? 1 : 0));
  setText('#selectedLoss', fmt(point.loss, 1, '%'));
  setText('#selectedLatency', fmt(point.rtt, mode === 'live' ? 1 : 0, ' ms'));
  const showUart = mode === 'demo';
  setText('#selectedThirdLabel', showUart ? 'UART ERRORS' : 'BLE RSSI');
  setText('#selectedErrors', showUart ? fmt(point.errors) : fmt(point.ble, 1, ' dBm'));
  setText('#selectedPosition', `${pointName(point.id)} / ${points.length}`);
  $('#selectedSignalBar').style.left = `${point.wifi === null ? 2 : Math.max(2,Math.min(96,(point.wifi + 90) / 50 * 100))}%`;
  const quality = qualityOf(point);
  const badge = $('#qualityBadge');
  badge.className = `quality-badge ${quality}`;
  badge.textContent = quality === 'poor' ? 'POOR SIGNAL' : quality === 'fair' ? 'FAIR SIGNAL' : 'GOOD SIGNAL';
  setText('#selectedSignalHint', quality === 'poor' ? 'Inspect this location for interference or obstruction.' : quality === 'fair' ? 'Signal is usable, with some room for improvement.' : 'Healthy wireless link at this measurement point.');
  $('#uartBox').hidden = !showUart;
  if (showUart) setText('#uartOutput', point.id === 13 ? 'HELLO PROFESSOR' : point.errors ? `FRAME ERROR × ${point.errors}` : 'NO FRAMING ERRORS');

  fieldsBox.hidden = !point.record;
  if (point.record) {
    const dl = $('#recordFields');
    dl.replaceChildren();
    Object.entries(point.record).filter(([key]) => key !== 'type').forEach(([key, value]) => {
      const dt = document.createElement('dt'); dt.textContent = key;
      const dd = document.createElement('dd');
      dd.textContent = key === 'ts' && value ? new Date(value * 1000).toLocaleString() : value === null ? '—' : String(value);
      dl.append(dt, dd);
    });
  }
}

function coveragePercent(measured) {
  if (!measured.length) return 0;
  let covered = 0, total = 0;
  for (let x = 0.25; x < roomWidth; x += 0.5) for (let y = 0.25; y < roomHeight; y += 0.5) {
    total++;
    if (measured.some(p => (p.x - x) ** 2 + (p.y - y) ** 2 <= 1)) covered++;   // within 1 m
  }
  return Math.round(covered / total * 100);
}

function renderStats() {
  const measured = points.slice(0,scanIndex+1);
  const count = measured.length;
  const avg = key => { const v = measured.map(p => p[key]).filter(x => x !== null); return v.length ? v.reduce((a,b) => a + b, 0) / v.length : null; };
  const avgWifi = avg('wifi'), avgLoss = avg('loss');
  setText('#avgRssi', avgWifi === null ? '—' : fmt(Math.round(avgWifi)));
  setText('#avgLoss', avgLoss === null ? '—' : avgLoss.toFixed(1));
  setText('#pointsScanned', count);
  const flagged = measured.filter(isFlagged).length;
  setText('#weakZoneCount', `${flagged} location${flagged === 1 ? '' : 's'} flagged`);
  if (mode === 'demo') {
    setText('#totalPoints', `/ ${points.length} points`);
    setText('#coveragePercent', `${Math.round(count / points.length * 100)}%`);
    setText('#batteryUnit', '%');
    setText('#batteryCaption', 'Illustrative operating status');
    setText('#batteryValue', 100 - Math.round(count * 22 / points.length));
    $('#batteryFill').style.width = `${100 - Math.round(count * 22 / points.length)}%`;
    setText('#scanState', replayTimer ? `SCANNING · ${count}/${points.length}` : count === points.length ? 'SCAN COMPLETE · DEMO' : `SCAN PAUSED · ${count}/${points.length}`);
  } else {
    setText('#totalPoints', 'points');
    setText('#coveragePercent', `${coveragePercent(measured)}% area`);
    const last = measured.length ? measured[measured.length - 1].record : null;
    const volts = last && last.battery_v !== null && last.battery_v !== undefined ? Number(last.battery_v) : null;
    setText('#batteryValue', volts === null ? '—' : volts.toFixed(2));
    setText('#batteryUnit', volts === null ? '' : 'V');
    setText('#batteryCaption', volts === null ? 'Battery sense arrives in the rover phase' : '2S pack voltage (GPIO34 divider)');
    $('#batteryFill').style.width = volts === null ? '0%' : `${Math.max(0, Math.min(100, (volts - 6.4) / 2.0 * 100))}%`;
    const state = link.viewing ? `VIEWING ${link.viewing}` : link.progress ? `MEASURING · ${link.progress.stage.toUpperCase()}` : !link.bridge ? 'BRIDGE OFFLINE' : !link.esp ? 'WAITING FOR ESP32' : 'READY · CLICK THE MAP TO MEASURE';
    setText('#scanState', replayTimer ? `REPLAY · ${count}/${points.length}` : state);
  }
}

function renderChart() {
  const host = $('#signalChart');
  const svg = svgEl('svg',{viewBox:'0 0 600 170',preserveAspectRatio:'none','aria-hidden':'true'});
  [0,1,2,3].forEach((row,index) => {
    const y = 18 + row * 45;
    svg.append(svgEl('line',{x1:46,y1:y,x2:598,y2:y,class:'chart-grid'}));
    const label = svgEl('text',{x:0,y:y+4,class:'chart-label'});
    label.textContent = `${-45 - index * 15}`;
    svg.append(label);
  });
  // Bars use the SAME scale as the gridlines: -45 dBm at y = 18, 3 px per dB, -90 dBm at y = 153.
  // (Before 2026-11-17 the bars used a different scale, so they did not line up with the labels.)
  const yOf = dbm => 18 + (-45 - Math.max(-95, Math.min(-40, dbm))) * 3;
  const base = 153;
  const slot = points.length ? Math.min(23, 549 / points.length) : 23;
  const barWidth = Math.max(2, slot * 0.62);
  points.forEach((point,index) => {
    const x = 49 + index * slot;
    const y = point.wifi === null ? base - 4 : Math.min(base - 4, yOf(point.wifi));
    const height = base - y;
    if (point.wifi !== null && points.length <= 12) {
      const value = svgEl('text',{x:x+barWidth/2,y:y-4,class:'chart-label','text-anchor':'middle'});
      value.textContent = point.wifi.toFixed(1);
      svg.append(value);
    }
    const bar = svgEl('rect',{x,y,width:barWidth,height,rx:Math.min(3, barWidth / 2),fill:colorFor(point,'wifi'),opacity:index > scanIndex ? .18 : 1,class:`chart-bar${index === selectedIndex ? ' selected' : ''}`});
    bar.addEventListener('click',() => selectPoint(index));
    svg.append(bar);
    if(index === selectedIndex){svg.append(svgEl('line',{x1:x+barWidth/2,y1:5,x2:x+barWidth/2,y2:157,stroke:'#edf8fb',opacity:.35,'stroke-dasharray':'3 4'}))}
  });
  host.replaceChildren(svg);
  setText('#chartLastLabel', points.length ? pointName(points.length) : 'P—');
}

function renderFaults() {
  const flagged = points.slice(0,scanIndex+1).filter(isFlagged).sort((a,b) => (b.loss ?? 0) - (a.loss ?? 0) || (a.wifi ?? 0) - (b.wifi ?? 0));
  setText('#faultCount', `${flagged.length} flagged`);
  const host = $('#faultList');
  host.replaceChildren();
  if(!flagged.length){const empty=document.createElement('div');empty.className='fault-empty';empty.textContent=points.length ? 'No problem locations in the current scan.' : 'No measurements yet.';host.append(empty);return}
  flagged.slice(0,4).forEach(point => {
    const row = document.createElement('button');
    row.type = 'button';
    row.className = `fault-row${selectedIndex === point.id-1 ? ' active' : ''}`;
    const number = document.createElement('span');number.className='fault-number';number.textContent=pointName(point.id);
    const info = document.createElement('span');info.className='fault-info';
    const title = document.createElement('strong');title.textContent=point.loss !== null && point.loss > gammaL ? 'High packet loss' : 'Weak signal';
    const secondary = document.createElement('small');secondary.textContent=`X ${point.x.toFixed(1)} m · Y ${point.y.toFixed(1)} m · ${fmt(point.wifi,0,' dBm')}`;
    info.append(title,secondary);
    const value = document.createElement('span');value.className='fault-value';value.textContent=fmt(point.loss,1,'%');
    row.append(number,info,value);
    row.addEventListener('click',() => {selectPoint(point.id-1);$('#room-map').scrollIntoView({behavior:'smooth',block:'start'})});
    host.append(row);
  });
}

function renderLegend() {
  const meta = layerMeta[activeLayer];
  const [lo, hi] = layerRange(activeLayer);
  setText('#legendTitle', meta.name);
  const label = v => `${fmt(v, meta.digits)}${meta.unit ? ' ' + meta.unit : ''}`;
  const words = meta.better === 'high' ? ['WEAK','STRONG'] : activeLayer === 'loss' || activeLayer === 'errors' ? ['LOW','HIGH'] : ['FAST','SLOW'];
  setText('#legendLow', `${words[0]} · ${label(lo)}`);
  setText('#legendHigh', `${words[1]} · ${label(hi)}`);
  const stops = ramp.map(([r,g,b]) => `rgb(${r},${g},${b})`);
  $('#legendGradient').style.background = `linear-gradient(90deg,${(meta.better === 'high' ? stops : [...stops].reverse()).join(',')})`;
}

function renderRoomDimensions() {
  setText('#roomSizeTag', `${roomWidth.toFixed(1)} × ${roomHeight.toFixed(1)} m`);
  const axis = document.querySelectorAll('.map-axis text');
  for(let i=0;i<=8;i++) axis[i].textContent = `${Number((i*roomWidth/8).toFixed(1))}${i===8?' m':''}`;
  for(let i=0;i<=6;i++) axis[9+i].textContent = `${Number((i*roomHeight/6).toFixed(1))}${i===6?' m':''}`;
}

function renderConnection() {
  const chip = (id, state) => { $(`${id} .status-dot`).className = `status-dot${state === true ? '' : state === 'bad' ? ' bad' : ' off'}`; };
  chip('#chipBridge', link.bridge || 'bad');
  chip('#chipEsp', link.bridge ? (link.esp || 'bad') : null);
  chip('#chipStm', link.esp ? (link.stm || 'bad') : null);
  chip('#chipRssi', link.esp && link.rssi !== null ? true : null);
  setText('#liveRssi', link.esp && link.rssi !== null ? `${fmt(link.rssi)}` : '—');
  const status = $('#connStatus');
  const live = mode === 'live';
  if (live) {
    setText('#connTitle', link.simulated ? 'Simulated node' : link.esp ? 'Measurement node online' : 'Live link');
    setText('#connText', !link.bridge ? 'Start bridge/server.py and open http://localhost:8000.' : !link.esp ? 'Bridge running. Waiting for the ESP32 to connect over Wi-Fi.' : `ESP32 ${link.espIp || ''} on ${link.ssid || 'Wi-Fi'}. Session ${link.session || ''}.`);
    status.className = `connection-status${link.esp ? ' live' : ''}`;
    status.innerHTML = `<span class="status-dot${link.esp ? '' : ' amber'}"></span> ${link.simulated ? 'SIMULATED DATA' : link.esp ? 'LIVE' : 'OFFLINE'}`;
  } else {
    setText('#connTitle', 'Prototype preview');
    setText('#connText', 'Sample scan data from the project presentation. Not measured by the rover.');
    status.className = 'connection-status';
    status.innerHTML = '<span class="status-dot amber"></span> DEMO MODE';
  }
  const badge = $('#modeBadge');
  badge.classList.toggle('live', live && !link.simulated);
  setText('#modeBadgeText', live ? (link.viewing ? 'SAVED SESSION' : link.simulated ? 'SIMULATED DATA' : 'LIVE DATA') : 'DEMO DATA');
  $('#modeLive').classList.toggle('active', live);
  $('#modeDemo').classList.toggle('active', !live);
  $('#modeLive').disabled = !link.bridge && !live;
}

function renderLayers() {
  const hasErrors = points.some(p => p.errors !== null && p.errors !== undefined);
  const errorsButton = document.querySelector('.layer-button[data-layer="errors"]');
  errorsButton.hidden = !hasErrors;
  if (!hasErrors && activeLayer === 'errors') setLayer('wifi');
}

function renderAll() {
  document.body.classList.toggle('live-mode', mode === 'live');
  setText('#mapFootnote', mode === 'live' ? 'Origin at lower left · click the map to measure there' : 'Illustrative room layout · origin at lower left');
  setText('#footerNote', mode === 'live' ? (link.simulated ? 'Simulated node · records tagged simulated' : 'Live measurements from the ESP32 + STM32 node') : 'Based on Review 1 presentation · data shown is illustrative');
  renderLayers();renderMap();renderInspector();renderStats();renderChart();renderFaults();renderLegend();renderRoomDimensions();renderConnection();
}
function selectPoint(index) {if(index > scanIndex) return;selectedIndex=index;renderMap();renderInspector();renderChart();renderFaults()}
function setLayer(layer) {
  activeLayer = layer;
  document.querySelectorAll('.layer-button[data-layer]').forEach(item => item.classList.toggle('active', item.dataset.layer === layer));
}

/* ---------------------------------------------------------------- mode + data loading */

function showPoints(list, keepSelection = false) {
  stopReplay(false);
  points = list;
  scanIndex = points.length - 1;
  if (!keepSelection || selectedIndex > scanIndex) selectedIndex = Math.max(0, scanIndex);
  renderAll();
}

function setMode(next, remember = false) {
  mode = next;
  if (remember) store.set('mode', next);
  if (mode === 'demo') { hidePopover(); selectedIndex = 12; showPoints(demoPoints(), true); }
  else showPoints((link.viewing ? link.viewingRecords : link.liveRecords).map(fromRecord));
  $('#replayButton').hidden = mode === 'live' && points.length < 2;
}

$('#modeLive').addEventListener('click', () => setMode('live', true));
$('#modeDemo').addEventListener('click', () => setMode('demo', true));

/* ---------------------------------------------------------------- bridge link */

function toast(message) {
  const el = document.createElement('div');
  el.className = 'toast'; el.setAttribute('role','status'); el.textContent = message;
  document.body.append(el);
  setTimeout(() => el.remove(), 4500);
}

function send(command) {
  if (link.ws && link.ws.readyState === WebSocket.OPEN) { link.ws.send(JSON.stringify(command)); return true; }
  toast('Bridge is not connected.');
  return false;
}

function connect() {
  if (!/^https?:$/.test(location.protocol)) { renderConnection(); return; }   // opened as a file: demo only
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
  link.ws = ws;
  ws.addEventListener('open', () => {
    link.bridge = true;
    if (store.get('mode', 'live') === 'live' && mode !== 'live') setMode('live');
    loadSessionList();
    renderConnection();
  });
  ws.addEventListener('close', () => {
    link.bridge = link.esp = link.stm = false; link.rssi = null; link.progress = null; link.pending = null;
    hideProgress(); renderConnection(); if (mode === 'live') renderStats();
    setTimeout(connect, 3000);
  });
  ws.addEventListener('message', event => {
    let msg; try { msg = JSON.parse(event.data); } catch { return; }
    handleMessage(msg);
  });
}

function handleMessage(msg) {
  switch (msg.type) {
    case 'status':
      Object.assign(link, {bridge:true, esp:msg.esp, stm:msg.stm, session:msg.session, simulated:msg.simulated, espIp:msg.esp_ip, ssid:msg.ssid});
      if (!msg.esp) link.rssi = null;
      renderConnection(); if (mode === 'live') renderStats();
      break;
    case 'live':
      link.rssi = msg.wifi_rssi; link.stm = !!msg.stm_ok;
      renderConnection();
      break;
    case 'session':
      link.session = msg.name; link.liveRecords = msg.records || []; link.viewing = null;
      if (mode === 'live') setMode('live');
      loadSessionList();
      break;
    case 'progress':
      link.progress = msg;
      showProgress(msg);
      if (msg.stage === 'done') setTimeout(() => { link.progress = null; link.pending = null; hideProgress(); if (mode === 'live') { renderMap(); renderStats(); } }, 900);
      if (mode === 'live') renderStats();
      break;
    case 'record':
      link.liveRecords.push(msg);
      if (mode === 'live' && !link.viewing) {
        showPoints(link.liveRecords.map(fromRecord));
        selectPoint(points.length - 1);
        $('#replayButton').hidden = points.length < 2;
      }
      loadSessionList();
      break;
    case 'error':
      toast(msg.msg || 'Error');
      link.progress = null; link.pending = null; hideProgress(); if (mode === 'live') renderMap();
      break;
  }
}

/* ---------------------------------------------------------------- click to measure */

const popover = $('#measurePopover');
let pendingClick = null;

function svgPoint(event) {
  const svg = $('#roomSvg');
  const pt = svg.createSVGPoint();
  pt.x = event.clientX; pt.y = event.clientY;
  return pt.matrixTransform(svg.getScreenCTM().inverse());
}

function hidePopover() { popover.hidden = true; pendingClick = null; }

$('#roomHit').addEventListener('click', event => {
  if (mode !== 'live') return;
  if (link.viewing) { toast('You are viewing a saved session. Pick the current session to measure.'); return; }
  const p = svgPoint(event);
  const x = Math.max(0, Math.min(roomWidth, (p.x - 100) / 640 * roomWidth));
  const y = Math.max(0, Math.min(roomHeight, (540 - p.y) / 480 * roomHeight));
  pendingClick = {x:Math.round(x * 100) / 100, y:Math.round(y * 100) / 100};
  setText('#measureCoords', `X ${pendingClick.x.toFixed(2)} m · Y ${pendingClick.y.toFixed(2)} m`);
  const busy = !!link.progress;
  $('#measureGo').disabled = busy || !link.esp;
  setText('#measureHint', busy ? 'A measurement is still running.' : !link.esp ? 'ESP32 is not connected to the bridge yet.' : 'Place the node on this spot and keep it still for ~8 s.');
  const stage = $('.map-stage').getBoundingClientRect();
  popover.hidden = false;
  const left = Math.min(stage.width - popover.offsetWidth - 8, Math.max(8, event.clientX - stage.left + 12));
  const top = Math.min(stage.height - popover.offsetHeight - 8, Math.max(8, event.clientY - stage.top + 12));
  popover.style.left = `${left}px`; popover.style.top = `${top}px`;
  $('#measureGo').focus({preventScroll:true});
});
$('#measureCancel').addEventListener('click', hidePopover);
$('#measureGo').addEventListener('click', () => {
  if (!pendingClick) return;
  if (send({cmd:'measure', x:pendingClick.x, y:pendingClick.y})) {
    link.pending = pendingClick;
    link.progress = {stage:'stm', pct:2};
    showProgress(link.progress);
    renderMap(); renderStats();
  }
  hidePopover();
});
document.addEventListener('keydown', event => { if (event.key === 'Escape') hidePopover(); });

const stageOrder = ['stm','wifi','link','ble','scan','done'];
function showProgress(msg) {
  $('#measureProgress').hidden = false;
  $('#progressFill').style.width = `${msg.pct || 0}%`;
  const at = stageOrder.indexOf(msg.stage);
  document.querySelectorAll('.progress-steps span').forEach(span => {
    const i = stageOrder.indexOf(span.dataset.stage);
    span.className = i < at || msg.stage === 'done' ? 'done' : i === at ? 'now' : '';
  });
}
function hideProgress() { $('#measureProgress').hidden = true; }

/* ---------------------------------------------------------------- sessions */

async function loadSessionList() {
  if (!link.bridge) return;
  try {
    const list = await (await fetch('/api/sessions')).json();
    const select = $('#sessionSelect');
    select.replaceChildren(...list.map(s => {
      const o = document.createElement('option');
      o.value = s.name; o.textContent = `${s.name}${s.current ? ' (current)' : ''} · ${s.records} pts`;
      o.selected = link.viewing ? s.name === link.viewing : s.current;
      return o;
    }));
  } catch { /* bridge restarting */ }
}

$('#sessionSelect').addEventListener('change', async event => {
  const name = event.target.value;
  if (name === link.session) { link.viewing = null; setMode('live'); return; }
  try {
    const data = await (await fetch(`/api/sessions/${encodeURIComponent(name)}`)).json();
    link.viewing = name; link.viewingRecords = data.records || [];
    setMode('live');
  } catch { toast('Could not load that session.'); }
});
$('#newSessionButton').addEventListener('click', () => {
  if (link.liveRecords.length && !confirm('Start a new session? The current one stays saved on disk.')) return;
  send({cmd:'new_session'});
});

/* ---------------------------------------------------------------- controls */

document.querySelectorAll('.layer-button[data-layer]').forEach(button => button.addEventListener('click',() => {
  setLayer(button.dataset.layer);renderMap();renderLegend();
}));
$('#heatmapToggle').addEventListener('change',renderMap);

function setReplayButton(label,icon){$('#replayButton span').textContent=label;$('#replayButton use').setAttribute('href',icon)}
function stopReplay(render = true){if(replayTimer){clearInterval(replayTimer);replayTimer=null}setReplayButton(scanIndex === points.length-1 ? 'Replay scan' : 'Resume scan','#i-play');if(render)renderStats()}
$('#replayButton').addEventListener('click',() => {
  if(replayTimer){stopReplay();return}
  if(!points.length) return;
  if(scanIndex === points.length-1){scanIndex=0;selectedIndex=0;renderAll()}
  setReplayButton('Pause scan','#i-pause');
  replayTimer=setInterval(() => {
    if(scanIndex < points.length-1){scanIndex++;selectedIndex=scanIndex;renderAll()}
    else stopReplay();
  },480);
  renderStats();
});

[['#roomWidth','width'],['#roomHeight','height']].forEach(([selector,dimension]) => {
  $(selector).value = dimension === 'width' ? roomWidth : roomHeight;
  $(selector).addEventListener('change',event => {
    const value=Number(event.target.value);
    if(!Number.isFinite(value) || value<2 || value>30){event.target.value=dimension==='width'?roomWidth:roomHeight;return}
    if(dimension==='width')roomWidth=value;else roomHeight=value;
    store.set('roomWidth', roomWidth); store.set('roomHeight', roomHeight);
    if (mode === 'demo') showPoints(demoPoints(), true); else renderAll();
  });
});

[['#gammaR', v => { gammaR = v; store.set('gammaR', v); }], ['#gammaL', v => { gammaL = v; store.set('gammaL', v); }]].forEach(([selector, apply]) => {
  $(selector).value = selector === '#gammaR' ? gammaR : gammaL;
  $(selector).addEventListener('change', event => {
    const value = Number(event.target.value);
    if (!Number.isFinite(value)) return;
    apply(value); renderAll();
  });
});

$('#exportButton').addEventListener('click',() => {
  const rows = [];
  let name;
  if (mode === 'demo') {
    rows.push(['point','x_m','y_m','rssi_dbm','packet_loss_percent','latency_ms','uart_errors','data_type'].join(','));
    points.slice(0,scanIndex+1).forEach(p => rows.push([pointName(p.id),p.x.toFixed(2),p.y.toFixed(2),p.wifi,p.loss.toFixed(1),p.rtt,p.errors,'illustrative_demo'].join(',')));
    name = 'signal-atlas-demo-scan.csv';
  } else {
    const records = points.map(p => p.record);
    if (!records.length) { toast('No measurements to export yet.'); return; }
    const keys = [...new Set(records.flatMap(r => Object.keys(r)))].filter(k => k !== 'type');
    const cell = v => v === null || v === undefined ? '' : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g,'""')}"` : String(v);
    rows.push(['point', ...keys].join(','));
    records.forEach((r, i) => rows.push([pointName(i + 1), ...keys.map(k => cell(r[k]))].join(',')));
    name = `signal-atlas-${link.viewing || link.session || 'live'}.csv`;
  }
  const blob=new Blob([rows.join('\r\n')],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
});

document.querySelectorAll('.nav-link').forEach(navLink=>navLink.addEventListener('click',()=>{
  document.querySelectorAll('.nav-link').forEach(item=>item.classList.remove('active'));
  navLink.classList.add('active');
}));

setMode('demo');
connect();
