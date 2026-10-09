/* Prototype readings. P13 matches the example on slide 15; all other readings
   illustrate the proposed dashboard and are not measurements from a rover. */
const points = [
  [0.6,0.7,-84,16.2,68,2],[1.4,0.8,-79,12.6,61,2],[2.4,0.8,-73,9.8,50,1],
  [3.4,0.8,-68,5.2,38,0],[4.5,0.8,-65,3.1,31,0],[5.5,0.8,-61,1.8,26,0],
  [6.7,0.8,-56,0.9,21,0],[7.2,1.7,-54,0.5,20,0],[6.5,2.2,-58,1.2,25,0],
  [5.5,2.2,-62,2.1,29,0],[4.5,2.2,-67,3.8,33,0],[3.4,2.2,-70,6.4,41,1],
  [2.4,1.8,-72,11.5,48,3],[1.3,2.2,-77,10.1,55,1],[0.7,3.3,-74,7.3,43,0],
  [1.6,3.5,-70,4.8,35,0],[2.8,3.6,-67,3.0,31,0],[3.8,3.8,-63,2.4,29,0],
  [5.0,3.6,-59,1.3,24,0],[6.1,3.6,-53,0.7,20,0],[7.2,3.6,-49,0.4,18,0],
  [7.2,4.3,-47,0.2,17,0],[5.2,4.25,-51,0.3,20,0],[3.9,4.4,-57,1.2,23,0]
].map(([x,y,rssi,loss,latency,errors], index) => ({id:index+1,x,y,rssi,loss,latency,errors}));

const $ = (selector) => document.querySelector(selector);
const ns = 'http://www.w3.org/2000/svg';
const svgEl = (tag, attributes = {}) => {
  const element = document.createElementNS(ns, tag);
  Object.entries(attributes).forEach(([key,value]) => element.setAttribute(key, String(value)));
  return element;
};
const px = x => 100 + x * 80;
const py = y => 540 - y * 80;
const pointName = id => `P${String(id).padStart(2,'0')}`;
const negative = value => `−${Math.abs(value)}`;
const isFlagged = point => point.rssi <= -73 || point.loss > 8;
const qualityOf = point => point.rssi <= -70 || point.loss > 8 ? 'poor' : point.rssi <= -61 ? 'fair' : 'good';

let activeLayer = 'rssi';
let selectedIndex = 12;
let scanIndex = points.length - 1;
let replayTimer = null;
let roomWidth = 8;
let roomHeight = 6;

const layerMeta = {
  rssi:{name:'SIGNAL STRENGTH',low:'WEAK · −90 dBm',high:'STRONG · −40 dBm',gradient:'linear-gradient(90deg,#fd766f,#efb35e,#addd77,#47d6d5)'},
  loss:{name:'PACKET LOSS',low:'LOW · 0%',high:'HIGH · 18%',gradient:'linear-gradient(90deg,#47d6d5,#bddf82,#efb35e,#fd766f)'},
  latency:{name:'LATENCY',low:'FAST · 15 ms',high:'SLOW · 70 ms',gradient:'linear-gradient(90deg,#47d6d5,#bddf82,#efb35e,#fd766f)'},
  errors:{name:'UART ERRORS',low:'CLEAR · 0',high:'FAULTS · 3+',gradient:'linear-gradient(90deg,#47d6d5,#bddf82,#efb35e,#fd766f)'}
};

function colorFor(point, layer = activeLayer) {
  const value = layer === 'rssi' ? (point.rssi + 90) / 45 : layer === 'loss' ? 1 - point.loss / 18 : layer === 'latency' ? 1 - (point.latency - 15) / 55 : 1 - point.errors / 3;
  if (value < .26) return '#ff756e';
  if (value < .48) return '#f3af60';
  if (value < .7) return '#b7df7c';
  return '#45d7d5';
}

function renderMap() {
  const measured = points.slice(0, scanIndex + 1);
  const heatGroup = $('#heatmapGroup');
  heatGroup.replaceChildren();
  if ($('#heatmapToggle').checked) {
    measured.forEach(point => {
      heatGroup.append(svgEl('circle',{cx:px(point.x),cy:py(point.y),r:49,fill:colorFor(point),opacity:activeLayer === 'errors' && point.errors === 0 ? .20 : .56}));
    });
  }

  const route = $('#scanRoute');
  route.replaceChildren();
  const fullPath = points.map((point,index) => `${index ? 'L' : 'M'}${px(point.x)} ${py(point.y)}`).join(' ');
  const donePath = measured.map((point,index) => `${index ? 'L' : 'M'}${px(point.x)} ${py(point.y)}`).join(' ');
  route.append(svgEl('path',{d:fullPath,class:'scan-route-plan'}));
  route.append(svgEl('path',{d:donePath,class:'scan-route-done'}));

  const markerGroup = $('#scanPoints');
  markerGroup.replaceChildren();
  points.forEach((point,index) => {
    const group = svgEl('g',{class:`scan-point${index === selectedIndex ? ' selected' : ''}${isFlagged(point) ? ' weak' : ''}${index > scanIndex ? ' future' : ''}`,tabindex:index <= scanIndex ? 0 : -1,role:'button','aria-label':`${pointName(point.id)}, ${negative(point.rssi)} dBm, ${point.loss}% packet loss`});
    group.append(svgEl('circle',{cx:px(point.x),cy:py(point.y),r:15,class:'point-hit'}));
    group.append(svgEl('circle',{cx:px(point.x),cy:py(point.y),r:9,class:'point-ring'}));
    group.append(svgEl('circle',{cx:px(point.x),cy:py(point.y),r:4.5,class:'point-core'}));
    if ([1,8,13,20,24].includes(point.id) || index === selectedIndex) {
      const label = svgEl('text',{x:px(point.x)+11,y:py(point.y)-11});
      label.textContent = pointName(point.id);
      group.append(label);
    }
    group.addEventListener('click',() => selectPoint(index));
    group.addEventListener('keydown',event => {if(event.key === 'Enter' || event.key === ' '){event.preventDefault();selectPoint(index)}});
    markerGroup.append(group);
  });

  const rover = $('#roverMarker');
  rover.replaceChildren();
  if (scanIndex >= 0) {
    const point = points[scanIndex];
    const x = px(point.x), y = py(point.y);
    rover.append(svgEl('circle',{cx:x,cy:y,r:16,class:'rover-ring'}));
    rover.append(svgEl('circle',{cx:x,cy:y,r:10,class:'rover-body'}));
    rover.append(svgEl('path',{d:`M${x-5} ${y+2}L${x} ${y-5}L${x+5} ${y+2}M${x-4} ${y+4}h8`,class:'rover-icon'}));
    const tagX = x > 650 ? x - 60 : x + 21;
    rover.append(svgEl('rect',{x:tagX,y:y+12,width:48,height:20,rx:5,class:'rover-tag'}));
    const tag = svgEl('text',{x:tagX+24,y:y+25,'text-anchor':'middle',class:'rover-text'});
    tag.textContent = 'ROVER';
    rover.append(tag);
  }
}

function renderInspector() {
  const point = points[selectedIndex];
  $('#selectedPointTitle').textContent = `Point ${String(point.id).padStart(2,'0')}`;
  $('#selectedCoordinates').innerHTML = `X ${(point.x * roomWidth / 8).toFixed(2)} m <span>·</span> Y ${(point.y * roomHeight / 6).toFixed(2)} m`;
  $('#selectedRssi').textContent = negative(point.rssi);
  $('#selectedLoss').textContent = `${point.loss.toFixed(1)}%`;
  $('#selectedLatency').textContent = `${point.latency} ms`;
  $('#selectedErrors').textContent = point.errors;
  $('#selectedPosition').textContent = `${pointName(point.id)} / 24`;
  $('#selectedSignalBar').style.left = `${Math.max(2,Math.min(96,(point.rssi + 90) / 50 * 100))}%`;
  const quality = qualityOf(point);
  const badge = $('#qualityBadge');
  badge.className = `quality-badge ${quality}`;
  badge.textContent = quality === 'poor' ? 'POOR SIGNAL' : quality === 'fair' ? 'FAIR SIGNAL' : 'GOOD SIGNAL';
  $('#selectedSignalHint').textContent = quality === 'poor' ? 'Inspect this location for interference or obstruction.' : quality === 'fair' ? 'Signal is usable, with some room for improvement.' : 'Healthy wireless link at this measurement point.';
  $('#uartOutput').textContent = point.id === 13 ? 'HELLO PROFESSOR' : point.errors ? `FRAME ERROR × ${point.errors}` : 'NO FRAMING ERRORS';
}

function renderStats() {
  const measured = points.slice(0,scanIndex+1);
  const count = measured.length;
  const avg = key => count ? measured.reduce((sum,point) => sum + point[key],0) / count : 0;
  $('#avgRssi').textContent = count ? negative(Math.round(avg('rssi'))) : '—';
  $('#avgLoss').textContent = count ? avg('loss').toFixed(1) : '—';
  $('#pointsScanned').textContent = count;
  $('#totalPoints').textContent = `/ ${points.length} points`;
  $('#coveragePercent').textContent = `${Math.round(count / points.length * 100)}%`;
  const flagged = measured.filter(isFlagged).length;
  $('#weakZoneCount').textContent = `${flagged} location${flagged === 1 ? '' : 's'} flagged`;
  $('#batteryValue').textContent = 100 - Math.round(count * 22 / points.length);
  $('#batteryFill').style.width = `${100 - Math.round(count * 22 / points.length)}%`;
  $('#scanState').textContent = replayTimer ? `SCANNING · ${count}/${points.length}` : count === points.length ? 'SCAN COMPLETE · DEMO' : `SCAN PAUSED · ${count}/${points.length}`;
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
  const barWidth = 14;
  points.forEach((point,index) => {
    const x = 49 + index * 23;
    const height = Math.max(7,(point.rssi + 90) / 50 * 122);
    const y = 155 - height;
    const bar = svgEl('rect',{x,y,width:barWidth,height,rx:3,fill:colorFor(point,'rssi'),opacity:index > scanIndex ? .18 : 1,class:`chart-bar${index === selectedIndex ? ' selected' : ''}`});
    bar.addEventListener('click',() => selectPoint(index));
    svg.append(bar);
    if(index === selectedIndex){svg.append(svgEl('line',{x1:x+7,y1:5,x2:x+7,y2:157,stroke:'#edf8fb',opacity:.35,'stroke-dasharray':'3 4'}))}
  });
  host.replaceChildren(svg);
}

function renderFaults() {
  const flagged = points.slice(0,scanIndex+1).filter(isFlagged).sort((a,b) => b.loss - a.loss);
  $('#faultCount').textContent = `${flagged.length} flagged`;
  const host = $('#faultList');
  host.replaceChildren();
  if(!flagged.length){const empty=document.createElement('div');empty.className='fault-empty';empty.textContent='No problem locations in the current scan.';host.append(empty);return}
  flagged.slice(0,4).forEach(point => {
    const row = document.createElement('button');
    row.type = 'button';
    row.className = `fault-row${selectedIndex === point.id-1 ? ' active' : ''}`;
    const number = document.createElement('span');number.className='fault-number';number.textContent=pointName(point.id);
    const info = document.createElement('span');info.className='fault-info';
    const title = document.createElement('strong');title.textContent=point.loss > 8 ? 'High packet loss' : 'Weak signal';
    const secondary = document.createElement('small');secondary.textContent=`X ${(point.x*roomWidth/8).toFixed(1)} m · Y ${(point.y*roomHeight/6).toFixed(1)} m · ${negative(point.rssi)} dBm`;
    info.append(title,secondary);
    const value = document.createElement('span');value.className='fault-value';value.textContent=`${point.loss.toFixed(1)}%`;
    row.append(number,info,value);
    row.addEventListener('click',() => {selectPoint(point.id-1);$('#room-map').scrollIntoView({behavior:'smooth',block:'start'})});
    host.append(row);
  });
}

function renderLegend() {
  const meta = layerMeta[activeLayer];
  $('#legendTitle').textContent = meta.name;
  $('#legendLow').textContent = meta.low;
  $('#legendHigh').textContent = meta.high;
  $('#legendGradient').style.background = meta.gradient;
}

function renderRoomDimensions() {
  $('#roomSizeTag').textContent = `${roomWidth.toFixed(1)} × ${roomHeight.toFixed(1)} m`;
  const axis = document.querySelectorAll('.map-axis text');
  for(let i=0;i<=8;i++) axis[i].textContent = `${Number((i*roomWidth/8).toFixed(1))}${i===8?' m':''}`;
  for(let i=0;i<=6;i++) axis[9+i].textContent = `${Number((i*roomHeight/6).toFixed(1))}${i===6?' m':''}`;
}

function renderAll() {renderMap();renderInspector();renderStats();renderChart();renderFaults();renderLegend();renderRoomDimensions()}
function selectPoint(index) {if(index > scanIndex) return;selectedIndex=index;renderMap();renderInspector();renderChart();renderFaults()}

document.querySelectorAll('.layer-button').forEach(button => button.addEventListener('click',() => {
  document.querySelectorAll('.layer-button').forEach(item => item.classList.remove('active'));
  button.classList.add('active');activeLayer=button.dataset.layer;renderMap();renderLegend();
}));
$('#heatmapToggle').addEventListener('change',renderMap);

function setReplayButton(label,icon){$('#replayButton span').textContent=label;$('#replayButton use').setAttribute('href',icon)}
function stopReplay(){if(replayTimer){clearInterval(replayTimer);replayTimer=null}setReplayButton(scanIndex === points.length-1 ? 'Replay scan' : 'Resume scan','#i-play');renderStats()}
$('#replayButton').addEventListener('click',() => {
  if(replayTimer){stopReplay();return}
  if(scanIndex === points.length-1){scanIndex=0;selectedIndex=0;renderAll()}
  setReplayButton('Pause scan','#i-pause');
  replayTimer=setInterval(() => {
    if(scanIndex < points.length-1){scanIndex++;selectedIndex=scanIndex;renderAll()}
    else stopReplay();
  },480);
  renderStats();
});

[['#roomWidth','width'],['#roomHeight','height']].forEach(([selector,dimension]) => {
  $(selector).addEventListener('change',event => {
    const value=Number(event.target.value);
    if(!Number.isFinite(value) || value<2 || value>30){event.target.value=dimension==='width'?roomWidth:roomHeight;return}
    if(dimension==='width')roomWidth=value;else roomHeight=value;
    renderRoomDimensions();renderInspector();renderFaults();
  });
});

$('#exportButton').addEventListener('click',() => {
  const columns=['point','x_m','y_m','rssi_dbm','packet_loss_percent','latency_ms','uart_errors','data_type'];
  const rows=points.slice(0,scanIndex+1).map(point=>[pointName(point.id),(point.x*roomWidth/8).toFixed(2),(point.y*roomHeight/6).toFixed(2),point.rssi,point.loss.toFixed(1),point.latency,point.errors,'illustrative_demo'].join(','));
  const blob=new Blob([[columns.join(','),...rows].join('\r\n')],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob);
  const link=document.createElement('a');link.href=url;link.download='signal-atlas-demo-scan.csv';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
});

document.querySelectorAll('.nav-link').forEach(link=>link.addEventListener('click',()=>{
  document.querySelectorAll('.nav-link').forEach(item=>item.classList.remove('active'));
  link.classList.add('active');
}));

renderAll();
