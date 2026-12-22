const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const hm = t => { t = Math.floor(t) % 86400; return String(Math.floor(t/3600)).padStart(2,'0') + ':' + String(Math.floor(t%3600/60)).padStart(2,'0'); };
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : '';
const VIEW = {patrol:'PATROL 60M', thermal:'THERMAL IR 50M', low:'LOW 25M', dock:'DOCKED', refused:'SAFETY HOLD'};
const ZONE_CODE = {main_gate:'Z1', parking:'Z2', loading_bay:'Z3', east_fence:'Z4', north_fence:'Z5', chemical_store:'Z6', garage:'Z7'};
let site, run, pos = 0, timer = null;
let session = {watch:'night-17', second_look:true, gap_aware:true, inputs:[], decisions:{}, verdicts:{}};

async function api(path, body) {
  const r = await fetch('/api/' + path, body ? {method:'POST', headers:{'content-type':'application/json'}, body:JSON.stringify(body)} : {});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Request failed. Please check the form and try again.');
  return d;
}
const fail = e => { $('#error').hidden = false; $('#error').textContent = e.message; };
const label = z => site.zones[z]?.label || 'Dock';
const ref = id => `<button class="ref" data-frame="${id}">${id}</button>`;

async function load(seek) {
  stop(); $('#error').hidden = true; document.body.style.cursor = 'progress';
  try {
    run = await api('run', session);
    pos = Math.max(0, seek == null ? 0 : run.steps.findIndex(s => s.t >= seek));
    $('#scrubber').max = Math.max(0, run.steps.length - 1);
    drawRibbon(); draw(); drawIncidents(); drawFrames();
    $('#summary').textContent = run.summary;
    const active = run.incidents.filter(i => !i.withdrawn && i.verdict !== 'false_alarm').length;
    $('#n-inc').textContent = active ? `${active}` : '';
  } catch (e) { fail(e); } finally { document.body.style.cursor = ''; }
}

/* ---- architectural CAD blueprint site map with radial coverage arcs ---- */
const X = x => 260 + x * 1.12, Y = y => 205 - y * 1.0;
function age(zone, t) { let last = run.start; for (const l of run.coverage[zone].looks) { if (l > t) break; last = l; } return (t - last) / 60; }
function drawMap(s) {
  const at = s.zone && site.zones[s.zone] ? site.zones[s.zone] : {x:0, y:0};
  const trail = run.steps.slice(Math.max(0, pos - 7), pos + 1).filter(p => p.zone && p.zone !== 'refused')
    .map(p => site.zones[p.zone] ? `${X(site.zones[p.zone].x)},${Y(site.zones[p.zone].y)}` : `${X(0)},${Y(0)}`);
  const C = 2 * Math.PI * 52;
  const zones = Object.entries(site.zones).map(([id, z]) => {
    const m = age(id, s.t), k = Math.min(m, 30) / 30;
    const fill = m < 10 ? '#eff6ff' : m < 20 ? '#fffbeb' : '#e2e8f0';
    const arcCol = m < 10 ? '#1d4ed8' : m < 20 ? '#d97706' : '#334155';
    const hot = run.alerts.filter(a => a.zone === id && a.t <= s.t && s.t - a.t < 1800 && !(a.withdrawn && s.t > a.t + 900)).at(-1);
    const pulse = hot ? `<circle cx="${X(z.x)}" cy="${Y(z.y)}" r="54" fill="none" stroke="#d9381e" class="pulse"/>` : '';
    const dashOff = (C * (1 - k)).toFixed(1);
    const code = ZONE_CODE[id] || '';
    return `<g style="cursor:pointer" data-zone="${id}">
      ${pulse}
      <circle cx="${X(z.x)}" cy="${Y(z.y)}" r="48" fill="${fill}" stroke="${hot ? '#d9381e' : '#cbd5e1'}" stroke-width="${hot ? 3 : 1.2}"/>
      <circle cx="${X(z.x)}" cy="${Y(z.y)}" r="52" fill="none" stroke="${hot ? '#d9381e' : arcCol}" stroke-width="3"
        stroke-dasharray="${C.toFixed(1)}" stroke-dashoffset="${dashOff}" transform="rotate(-90 ${X(z.x)} ${Y(z.y)})" stroke-linecap="round" opacity="${hot ? 1 : .8}"/>
      <text x="${X(z.x)}" y="${Y(z.y)-16}" text-anchor="middle" font-size="9.5" font-family="IBM Plex Mono,monospace" fill="${hot ? '#d9381e' : '#64748b'}">${code}</text>
      <text x="${X(z.x)}" y="${Y(z.y)+1}" text-anchor="middle" font-size="${z.label.length > 12 ? 11.2 : 12.5}" fill="#12161c">${z.label}</text>
      <text x="${X(z.x)}" y="${Y(z.y)+17}" text-anchor="middle" font-size="10.5" font-family="IBM Plex Mono,monospace" fill="${hot ? '#d9381e' : m < 10 ? '#1d4ed8' : '#64748b'}">${m < 1 ? 'LIVE' : Math.round(m) + 'm ago'}</text>
    </g>`;
  }).join('');
  const r = s.view === 'low' ? 12 : s.view === 'thermal' ? 17 : 22;
  $('#map').innerHTML = `<svg viewBox="0 0 520 415" role="img" aria-label="Site blueprint, drone at ${esc(label(s.zone))}">
    <path d="M${X(-170)} ${Y(-172)}H${X(222)}V${Y(172)}H${X(-170)}Z" fill="none" stroke="#94a3b8" stroke-width="1.3" stroke-dasharray="6 4"/>
    <text x="${X(-164)}" y="${Y(162)}" font-size="9" font-family="IBM Plex Mono,monospace" fill="#94a3b8">PERIMETER FENCE</text>
    ${trail.length > 1 ? `<polyline points="${trail.join(' ')}" fill="none" stroke="#1d4ed8" stroke-width="2" stroke-dasharray="4 4" stroke-opacity=".7"/>` : ''}
    <rect x="${X(0)-28}" y="${Y(0)-16}" width="56" height="32" rx="5" fill="#12161c" stroke="#12161c"/>
    <text x="${X(0)}" y="${Y(0)+4}" text-anchor="middle" font-size="10" font-family="IBM Plex Mono,monospace" fill="#ffffff">DOCK</text>
    ${zones}
    <g id="drone" style="transform:translate(${X(at.x)}px,${Y(at.y) + (s.zone && s.zone !== 'dock' ? 32 : -28)}px)">
      <circle r="${r}" fill="#1d4ed8" fill-opacity=".11" stroke="#1d4ed8" stroke-width="1.2" stroke-dasharray="3 2"/>
      <path d="M-8 -8L8 8M8 -8L-8 8" stroke="#12161c" stroke-width="2.6" stroke-linecap="round"/>
      <circle r="4.5" fill="#1d4ed8" stroke="#ffffff" stroke-width="1.8"/>
    </g></svg>`;
}

/* ---- coverage Gantt swimlane ---- */
const RW = 1380, RL = 128, RH = 24;
const rx = t => RL + (t - run.start) / (run.end - run.start) * (RW - RL);
function drawRibbon() {
  const ids = Object.keys(site.zones), h = ids.length * RH + 26;
  const col = {critical:'#d9381e', high:'#d97706', medium:'#4d7c0f'};
  let g = '';
  ids.forEach((z, i) => {
    g += `<text x="0" y="${i*RH+16}" fill="#363e4a">${ZONE_CODE[z] || ''} ${label(z)}</text>
          <rect x="${RL}" y="${i*RH+3}" width="${RW-RL}" height="${RH-6}" rx="3" fill="#eceae4"/>`;
    for (const t of run.coverage[z].looks) {
      g += `<rect x="${rx(t)}" y="${i*RH+3}" width="${Math.max(2.5, rx(t+120)-rx(t))}" height="${RH-6}" rx="1.5" fill="#1d4ed8" fill-opacity=".86"/>`;
    }
  });
  for (const a of run.alerts) {
    const y = ids.indexOf(a.zone) * RH + RH/2;
    g += `<circle cx="${rx(a.t)}" cy="${y}" r="6" fill="${a.withdrawn ? '#94a3b8' : col[a.severity]}" stroke="#ffffff" stroke-width="2"><title>${esc(a.title)}${a.withdrawn ? ' (withdrawn)' : ''}</title></circle>`;
  }
  for (let t = Math.ceil(run.start/3600)*3600; t <= run.end; t += 3600) {
    g += `<text x="${rx(t)}" y="${h-5}" text-anchor="${t === run.end ? 'end' : t === run.start ? 'start' : 'middle'}" fill="#68707e">${hm(t)}</text>`;
  }
  $('#ribbon').innerHTML = `<svg viewBox="0 0 ${RW} ${h}" role="img" aria-label="Coverage Gantt timeline">${g}<rect id="head" y="0" width="2.5" height="${ids.length*RH}" rx="1" fill="#d9381e"/></svg>`;
  $('#ribbon svg').onclick = e => {
    const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / b.width * RW;
    seek(run.start + Math.max(0, x - RL) / (RW - RL) * (run.end - run.start));
  };
}
function seek(t) { stop(); const i = run.steps.findIndex(s => s.t >= t); pos = i < 0 ? run.steps.length - 1 : i; draw(); }

/* ---- KPIs & current camera frame ---- */
function drawKPIs(s) {
  const x = s.telemetry, bat = Math.round(x.battery);
  $('#kpi-bat').textContent = `${bat}%`;
  $('#kpi-bat-fill').style.width = `${bat}%`;
  $('#kpi-bat-fill').style.background = bat < 25 ? '#d9381e' : bat < 50 ? '#d97706' : '#0f766e';
  $('#kpi-wind').textContent = `${x.wind} m/s`;
  $('#kpi-wind-note').textContent = x.wind > 15 ? 'Grounded (>15 m/s)' : x.wind > 12 ? 'Low pass blocked' : 'Within envelope';
  const spanMin = (run.end - run.start) / 60, zs = Object.entries(run.coverage);
  const avgUnwatched = zs.reduce((sum, [, c]) => sum + c.unwatched_min, 0) / zs.length;
  const covPct = Math.max(0, Math.min(100, Math.round(100 - avgUnwatched / spanMin * 100)));
  $('#kpi-cov').textContent = `${covPct}%`;
  const ring = $('#kpi-cov-ring');
  if (ring) ring.style.strokeDashoffset = (119.4 * (1 - covPct / 100)).toFixed(1);
  const worst = zs.reduce((a, b) => b[1].longest_min > a[1].longest_min ? b : a);
  $('#kpi-gap').textContent = `${worst[1].longest_min} min`;
  $('#kpi-gap-zone').textContent = label(worst[0]);
  const activeAlerts = run.alerts.filter(a => a.t <= s.t && !a.withdrawn).length;
  const openQ = run.questions.filter(q => q.opened <= s.t && (!q.closed || q.closed > s.t)).length;
  $('#kpi-alerts').textContent = activeAlerts;
  $('#kpi-open-q').textContent = `${openQ} open check${openQ === 1 ? '' : 's'}`;
  const st = $('#flight-state');
  if (s.view === 'dock') { st.textContent = 'CHARGING'; st.className = 'state-chip dock'; }
  else if (s.view === 'refused') { st.textContent = 'SAFETY HOLD'; st.className = 'state-chip dock'; }
  else { st.textContent = 'AIRBORNE'; st.className = 'state-chip'; }
}

function lineClass(l) { return /^Withdrew|^Confirmed|^Question answered/.test(l) ? 'good' : ''; }
function draw() {
  const s = run.steps[pos]; if (!s) return;
  $('#clock').textContent = s.clock;
  $('#scrubber').value = pos;
  $('#scrub-lbl').textContent = `STEP ${pos + 1} / ${run.steps.length}`;
  $('#head')?.setAttribute('x', rx(s.t) - 1);
  drawMap(s); drawKPIs(s);
  const x = s.telemetry;
  const understood = s.readings.map(r => esc(r.says) + (r.vague ? ' (uncertain)' : '')).join('; ') || (s.id ? 'nothing detected' : '');
  const srcLabel = s.source === 'offline' ? 'Offline' : s.source === 'llm-cache' ? 'LLM cached' : 'LLM live';
  const modeCls = s.view === 'thermal' ? 'thermal' : s.view === 'low' ? 'low' : '';
  $('#camera').innerHTML = `<div class="cam-meta">
      <span class="cam-mode ${modeCls}">${VIEW[s.view]}</span>
      <span>${esc(label(s.zone))}</span>
      ${s.id ? `<span>${s.id}</span>` : ''}
      ${s.id ? '<span class="cam-rec"><i></i>REC</span>' : ''}
    </div>
    <div class="cam-view">
      <div class="cam-txt">${esc(s.text)}</div>
      <div class="cam-tele"><span>BAT ${Math.round(x.battery)}%</span><span>ALT ${Math.round(x.alt)}m</span><span>WIND ${x.wind}m/s</span><span>${x.lat.toFixed(5)}, ${x.lon.toFixed(5)}</span></div>
    </div>
    <div class="cam-foot">
      <span>${s.id ? 'Parsed: <b>' + understood + '</b>' : s.until ? 'Resumes patrol at <b>' + hm(s.until) + '</b> (site unwatched until then).' : 'Holding at dock.'}</span>
      ${s.id ? `<span class="src-chip ${s.source === 'offline' ? '' : 'llm'}">${srcLabel}</span>` : ''}
    </div>`;
  const o = s.options || [], maxScore = Math.max(1, ...o.map(c => c.score));
  $('#why').innerHTML = s.why
    ? `<div class="panel-head"><h2>Planner Scoring</h2><span class="mono-tag">SCORE / MIN</span></div>
       <p class="sub">${esc(s.why)}.</p>` + (o.length ? `<table><tr><th>Candidate</th><th>Gap</th><th>Check</th><th>Time</th><th>Score</th></tr>` +
      o.map(c => `<tr class="${c.zone === s.zone && c.view === s.view ? 'on' : ''}"><td>${esc(label(c.zone))}, ${VIEW[c.view].toLowerCase()}</td><td>${c.gap}</td><td>${c.answer}</td><td>${c.secs}s</td><td><span class="score-bar"><i style="width:${Math.round(c.score / maxScore * 100)}%"></i></span>${c.score}</td></tr>`).join('') + '</table>' : '')
    : '<h2>Docked &amp; Charging</h2><p class="sub">Recharging to the 50% short-cycle threshold before the next patrol leg.</p>';
  const lines = [];
  for (let i = Math.max(0, pos - 160); i <= pos; i++) for (const l of run.steps[i].log) {
    lines.push(`<li class="${/^Alert/.test(l) ? 'alert' : lineClass(l)}"><time>${run.steps[i].clock}</time><span>${esc(l)}</span></li>`);
  }
  $('#log').innerHTML = lines.reverse().slice(0, 60).join('') || '<li><time></time><span>No events yet.</span></li>';
  const wait = run.actions.filter(a => a.t <= s.t && s.t - a.t < 3600 && a.status === 'waiting');
  $('#approve').innerHTML = wait.length ? wait.slice(-2).map(a => `<div><p>${esc(a.does)}? — ${esc(run.incidents.find(i => i.id === a.incident).title)}</p><button class="btn-primary" data-act="${a.id}" data-do="approved">Approve</button><button data-act="${a.id}" data-do="declined">Decline</button></div>`).join('') : '';
}
function stop() { clearInterval(timer); timer = null; $('#play').textContent = 'Play'; }
function play() { if (timer) return stop(); if (pos >= run.steps.length - 1) pos = 0; $('#play').textContent = 'Pause';
  timer = setInterval(() => { if (pos >= run.steps.length - 1) return stop(); pos++; draw(); }, +$('#speed').value); }
function nextEvent() { stop(); const i = run.steps.findIndex((s, i) => i > pos && (s.alerts.length || s.log.some(l => /^Withdrew|^Not clear|^Handed/.test(l)))); pos = i > 0 ? i : 0; draw(); }

/* ---- incidents docket with operator playbook & safety floor ---- */
function drawIncidents() {
  const asks = run.questions.filter(q => q.status === 'unresolved');
  const total = run.incidents.length;
  const withdrawn = run.incidents.filter(i => i.withdrawn).length;
  const confirmed = run.incidents.filter(i => i.verdict === 'confirmed').length;
  const muted = run.incidents.filter(i => i.verdict === 'false_alarm').length;
  const active = total - withdrawn - muted;
  $('#incidents').innerHTML = `<div class="page-head"><h1>Incident Docket</h1><p class="sub">Human-in-the-loop approvals, recommended playbooks, and safety-floor protected verdicts.</p></div>
    <div class="stats-strip">
      <span class="stat-chip">Total: ${total}</span><span class="stat-chip">Active: ${active}</span>
      <span class="stat-chip">Confirmed: ${confirmed}</span><span class="stat-chip">Withdrawn: ${withdrawn}</span>
      <span class="stat-chip">Muted: ${muted}</span></div>` +
    (total ? '' : '<div class="panel"><p class="sub">No incidents recorded in this watch.</p></div>') +
    run.incidents.map(i => {
      const al = run.alerts.filter(a => a.incident === i.id), acts = run.actions.filter(a => a.incident === i.id);
      const vBadge = i.verdict === 'confirmed' ? '<span class="v-badge ok">Confirmed</span>'
        : i.verdict === 'false_alarm' ? '<span class="v-badge muted">Dismissed</span>'
        : i.verdict === 'false_alarm_kept_active' ? '<span class="v-badge floor">Safety Floor Active</span>' : '';
      return `<article class="inc sev-${esc(i.severity)} ${i.verdict === 'false_alarm' ? 'muted' : ''}">
        <div><div class="when">${hm(i.first)}</div><span class="sev ${i.withdrawn ? 'off' : i.severity}">${i.withdrawn ? 'Withdrawn' : cap(i.severity)}</span><br>${vBadge}</div>
        <div><h3>${esc(i.title)}</h3>
          <ul>${al.map(a => `<li><b>${esc(a.says)}</b> (rule <code>${esc(a.rule)}</code>). ${a.why.slice(1).map(w => esc(cap(w))).join('. ')}${a.why.length > 1 ? '.' : ''} ${a.withdrawn ? `<b>Withdrawn ${esc(a.withdrawn)}.</b>` : ''}<br>Evidence: ${a.frames.map(ref).join(' ')}</li>`).join('')}</ul>
          ${i.related.length ? `<p class="sub">Within 60 min of ${i.related.map(r => esc(run.incidents.find(x => x.id === r).title)).join(' and ')}.</p>` : ''}
          ${i.advice ? `<p class="advice"><b>Recommended:</b> ${i.withdrawn ? 'no action needed, the alert was withdrawn.' : i.verdict === 'false_alarm' ? 'no action needed, you marked this as a false alarm.' : esc(i.advice)}</p>` : ''}
          <div class="verdict-row">
            <span class="sub">Verdict:</span>
            <button data-verdict="${i.id}" data-v="confirmed" class="${i.verdict === 'confirmed' ? 'btn-primary' : ''}">Confirm</button>
            <button data-verdict="${i.id}" data-v="false_alarm">False alarm</button>
            ${i.can_mute === false ? '<span class="sub">Protected by safety floor (critical rule cannot be muted).</span>' : '<span class="sub">Suppressible (medium/high, non-urgent).</span>'}
          </div>
        </div>
        <div class="act"><span class="sub">${esc(i.done.join('. '))}${i.done.length ? '.' : ''}</span>${acts.map(a => `<div><b>${esc(a.does)}</b>${a.status === 'waiting' ? `<button class="btn-primary" data-act="${a.id}" data-do="approved">Approve</button><button data-act="${a.id}" data-do="declined">Decline</button>` : `<span class="sub">${cap(a.status)} by operator (simulated)</span>`}</div>`).join('')}</div>
      </article>`;
    }).join('') +
    `<div class="panel"><h2>Unclear Sightings Escalated to Operator</h2>` +
    (asks.length ? `<ul>${asks.map(q => `<li>${q.clock}, ${esc(label(q.zone).toLowerCase())}: "${esc(q.text)}" — ${cap(esc(q.answer))}. ${ref(q.frame)}</li>`).join('')}</ul>`
      : '<p class="sub">None — every unclear sighting was resolved by a follow-up look.</p>') + '</div>';
}

/* ---- safe structured briefing renderer for AI answers ---- */
function renderBrief(raw) {
  const inline = s => esc(s)
    .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')
    .replace(/\[?\b([DNR]\d+-\d+)\b\]?/g, (_, id) => ref(id));
  const lines = String(raw || '').split(/\r?\n/);
  let html = '', inList = false;
  const closeList = () => { if (inList) { html += '</ul>'; inList = false; } };
  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) { closeList(); continue; }
    const hMatch = line.match(/^\*\*(.+?)\*\*:?$/);
    if (hMatch) {
      closeList();
      const title = hMatch[1].trim();
      const cls = /blind|gap|caveat|unwatch/i.test(title) ? 'blind' : /action|recommend|next/i.test(title) ? 'action' : '';
      html += `<div class="qa-h ${cls}">${esc(title)}</div>`;
      continue;
    }
    if (/^[-•*]\s+/.test(line)) {
      if (!inList) { html += '<ul>'; inList = true; }
      html += `<li>${inline(line.replace(/^[-•*]\s+/, ''))}</li>`;
      continue;
    }
    closeList();
    html += `<p>${inline(line)}</p>`;
  }
  closeList();
  return html;
}

const CHIPS = [
  'How many times did the blue Ford F150 come?',
  'What should I do about the break-in?',
  'Was anyone at the garage at 00:20?',
  'Compare Tuesday night vs Thursday night threats and coverage',
  'Tell me about battery usage, altitude, and wind limits',
  'Has the silver van been here on other nights?',
  'What did you not see?',
  'Show all truck events',
];

async function ask(q) {
  if (!q) return;
  const box = document.createElement('div');
  box.className = 'qa';
  box.innerHTML = `<div class="qa-head"><p class="qa-q">${esc(q)}</p><span class="badge off">Querying…</span></div><div class="qa-body"><p class="sub">Running grounded SQLite tool lookups…</p></div>`;
  $('#answers').prepend(box);
  try {
    const a = await api('ask', {question:q, session});
    const provLabel = a.by === 'llm' ? (a.provider ? `AI · ${a.provider.toUpperCase()}` : 'AI · VERIFIED') : 'OFFLINE ENGINE';
    const provCls = a.by === 'llm' ? 'on' : 'off';
    const toolsHtml = a.used.length
      ? a.used.map(u => `<span class="tool-chip">${esc(u.tool)}${Object.keys(u.args).length ? ' · ' + esc(Object.values(u.args).join(', ')) : ''}</span>`).join('')
      : '<span class="tool-chip">no tool needed</span>';
    box.innerHTML = `<div class="qa-head"><p class="qa-q">${esc(q)}</p><span class="badge ${provCls}">${esc(provLabel)}</span></div>
      <div class="qa-body">${renderBrief(a.answer)}</div>
      <div class="qa-foot"><span class="sub">Grounded via:</span>${toolsHtml}</div>`;
  } catch (e) {
    box.innerHTML = `<div class="qa-head"><p class="qa-q">${esc(q)}</p><span class="badge off">Error</span></div><div class="qa-body"><p>${esc(e.message)}</p></div>`;
  }
}

function drawFrames() {
  const f = new FormData($('#f-find')), q = f.get('q').toLowerCase().trim(), z = f.get('zone');
  const rows = run.steps.filter(s => s.id && (!z || s.zone === z) && (!q || `${s.clock} ${s.text} ${label(s.zone)} ${VIEW[s.view]} ${s.readings.map(r => r.says).join(' ')}`.toLowerCase().includes(q)));
  $('#n-frames').textContent = `${rows.length} frame${rows.length === 1 ? '' : 's'} shown`;
  $('#frames').innerHTML = rows.slice(0, 250).map(s => `<tr data-frame="${s.id}"><td>${s.clock}</td><td>${esc(label(s.zone))}</td><td>${esc(s.text)}</td><td>${VIEW[s.view]}</td></tr>`).join('');
}
async function openFrame(id) {
  if (!run.steps.some(s => s.id === id)) {
    const code = id.split('-')[0], w = site.watches.find(w => w.id[0].toUpperCase() + w.id.split('-')[1] === code);
    if (!w) return;
    session = {...session, watch:w.id, inputs:[], decisions:{}, verdicts:{}}; $('#pick').value = w.id; await load(0);
  }
  stop(); pos = Math.max(0, run.steps.findIndex(s => s.id === id)); tab('watch'); draw(); scrollTo(0, 0);
}

/* ---- benchmarks & system ---- */
async function drawResults() {
  let d; try { d = await api('results'); } catch (e) { return fail(e); }
  const both = Object.keys(d.dev).find(k => k.startsWith('Both')) || 'Both (Gapwatch)', A = d.dev['Fixed loop'], B = d.dev[both];
  const table = t => `<table class="data"><tr><th>Policy</th><th>Threats caught</th><th>False alarms / night</th><th>Escalated / night</th><th>Max blind gap</th><th>Wait (same ${t[both].same_threats})</th></tr>` +
    Object.entries(t).map(([k, v]) => `<tr class="${k === both ? 'on' : ''}"><td>${k}</td><td><span class="meter"><i style="width:${v.recall}%"></i></span>${v.recall}%</td><td>${v.false_per_night}</td><td>${v.asks_per_night}</td><td>${v.longest_gap_min} min</td><td>${v.same_threats_wait} min</td></tr>`).join('') + '</table>';
  const h = d.reader.heldout, miss = h.rows.filter(r => !r.ok);
  $('#results').innerHTML = `<div class="page-head"><h1>200-Night Benchmark &amp; Ablations</h1><p class="lead">SkyPatrol caught ${B.recall}% of threats (vs. ${A.recall}% fixed loop) with ${B.false_per_night} false alarms/night (vs. ${A.false_per_night}).</p><p class="sub">${B.threats} planted threats across 200 unseen seeds mixed with guards, dogs, tarps, steam, and deliveries. Same drone, same battery.</p></div>
    ${table(d.dev)}
    <h2>Held-out wording — Offline parser only</h2><p class="sub">Understood ${h.right} / ${h.total} unseen sentences (${h.unsafe} unsafe misses read as empty).</p>${table(d.heldout)}
    <h2>Held-out wording — With LLM Fallback (cached)</h2>${d.llm ? `<p class="sub">Accuracy rose to <b>${d.llm.reader.right} / ${d.llm.reader.total}</b> (${d.llm.reader.unsafe} unsafe), recall jumped <b>63.4% → ${d.llm.nights[both].recall}%</b>, and escalations fell nearly in half.</p>${table(d.llm.nights)}` : '<p class="sub">Not measured yet.</p>'}
    <h2>Battery Recharge Threshold Sweep</h2><p class="sub">Short-cycle recharging at 50% halves the longest blind gap compared to waiting for 95%.</p>
    <table class="data"><tr><th>Take off at</th><th>Threats caught</th><th>Max blind gap</th></tr>${Object.entries(d.charge_sweep).map(([k, v]) => `<tr class="${k === '50' ? 'on' : ''}"><td>${k}%</td><td><span class="meter"><i style="width:${v.recall}%"></i></span>${v.recall}%</td><td>${v.longest_gap_min} min</td></tr>`).join('')}</table>
    <h2>Offline Sentences Escalated to LLM</h2><table class="data"><tr><th>Text</th><th>Expected</th><th>Offline read</th></tr>${miss.map(r => `<tr><td class="long">${esc(r.text)}</td><td>${esc(r.want)}</td><td>${esc(r.got)}</td></tr>`).join('')}</table>
    <h2>Speed &amp; Monthly Cost (1 Drone)</h2><table class="data"><tr><td>Offline parse latency</td><td>${d.scale.ms_per_frame} ms / frame</td></tr><tr><td>Estimated monthly looks</td><td>${d.scale.looks_per_month.toLocaleString('en')}</td></tr><tr><td>LLM fallback cost</td><td>~$${d.scale.text_dollars_month} / month</td></tr><tr><td>Vision on every frame</td><td>~$${d.scale.picture_dollars_month} / month</td></tr></table>`;
}

async function drawHow() {
  const h = await api('health').catch(() => null), cond = w => Object.entries(w).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${Array.isArray(v) ? v.join(' or ') : v === true ? 'yes' : v}`).join('; ');
  const cards = h?.llm?.by_provider ? Object.entries(h.llm.by_provider).map(([name, info]) => `<div class="panel">
    <div class="panel-head"><h3>${cap(name)}</h3><span class="badge ${info.resting ? 'off' : 'on'}">${info.resting ? 'Cooling down' : 'Ready'}</span></div>
    <p class="sub">Model: <code>${esc(info.model)}</code></p>
    <p class="sub" style="margin-top:6px">Calls: <b>${info.calls}</b> (${info.errors} errors) · Avg: <b>${info.avg_ms ?? '—'} ms</b> · Tokens: ${info.tokens.toLocaleString('en')} · Est: $${info.dollars}</p>
  </div>`).join('') : '';
  $('#how').innerHTML = `<div class="page-head"><h1>System Architecture &amp; Rules</h1><p class="sub">Deterministic rules govern safety and alert severity; AI models handle unfamiliar language, vision, and grounded operator briefings.</p></div>
    <div class="panel"><h2>Live LLM Provider Health</h2>
      <p class="sub">Chain: <b>${h?.llm.on ? h.llm.providers.join(' → ') : 'Offline fallback'}</b> · Daily calls: ${h?.llm.calls_today ?? 0} / ${h?.llm.daily_cap ?? 0} · Est. cost: $${h?.llm.total_dollars ?? 0}</p>
      <div class="provider-grid">${cards}</div>
      ${h?.llm.recent?.length ? `<table class="data"><tr><th>Job</th><th>Provider</th><th>Latency</th><th>Tokens</th><th>Cost</th><th>Status</th></tr>${h.llm.recent.map(c => `<tr><td>${esc(c.job)}</td><td>${esc(c.provider)}</td><td>${c.ms} ms</td><td>${c.tokens}</td><td>$${c.dollars}</td><td class="long">${esc(c.error || 'ok')}</td></tr>`).join('')}</table>` : ''}
      ${h?.rejected?.length ? `<p class="sub">Guardrail rejected ${h.rejected.length} output(s) that failed evidence checks.</p>` : ''}
    </div>
    <div class="panel" style="margin-top:14px"><h2>Per-Look Autonomy Loop</h2><ol class="steps">
      <li><b>Localize.</b> Derive zone bay from GPS telemetry.</li>
      <li><b>Parse.</b> Run fast offline parsing first; call Gemini → Groq only for unfamiliar wording.</li>
      <li><b>Track.</b> Match entities, count actual visits, and log exact coverage gaps.</li>
      <li><b>Judge.</b> Deterministic TOML rules assign severity and operator playbook advice.</li>
      <li><b>Verify.</b> High-altitude night sightings trigger low/thermal second looks before alarming.</li>
      <li><b>Dispatch.</b> Score patrol stops, checks, and battery return per flight minute.</li>
    </ol></div>
    <h2 style="margin-top:18px">Deterministic Alert Rules</h2>
    <table class="data"><tr><th>Rule</th><th>Severity</th><th>Conditions</th><th>Approval Required</th></tr>${site.rules.map(r => `<tr><td class="long">${esc(r.says)}</td><td>${r.severity}</td><td class="long">${esc(cond(r.when))}</td><td class="long">${esc(r.approval.join(', ').replace(/_/g, ' ') || 'none')}</td></tr>`).join('')}</table>`;
}

/* ---- wiring & keyboard shortcuts ---- */
function tab(name) {
  $$('#tabs button').forEach(b => b.dataset.tab === name ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  $$('main>section').forEach(s => { if (s.id === 'kpis') return; s.hidden = s.id !== 'tab-' + name; });
  $('#bar').hidden = name === 'results' || name === 'how';
  $('#briefing-bar').hidden = name === 'results' || name === 'how';
  $('#kpis').hidden = name === 'results' || name === 'how';
  if (name !== 'watch') stop();
  if (name === 'results') drawResults();
  if (name === 'how') drawHow();
}
$('#tabs').onclick = e => { const b = e.target.closest('button'); if (b) tab(b.dataset.tab); };
$('#play').onclick = play;
$('#prev').onclick = () => { stop(); pos = Math.max(0, pos - 1); draw(); };
$('#step').onclick = () => { stop(); pos = Math.min(run.steps.length - 1, pos + 1); draw(); };
$('#next').onclick = nextEvent;
$('#scrubber').oninput = e => { stop(); pos = +e.target.value; draw(); };
$('#speed').onchange = () => { if (timer) { stop(); play(); } };
$('#pick').onchange = e => { session = {...session, watch:e.target.value, inputs:[], decisions:{}, verdicts:{}}; load(0); };
document.addEventListener('keydown', e => {
  if (['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName) || $('#tab-watch').hidden) return;
  if (e.code === 'Space') { e.preventDefault(); play(); }
  else if (e.key === 'ArrowLeft') { stop(); pos = Math.max(0, pos - 1); draw(); }
  else if (e.key === 'ArrowRight') { stop(); pos = Math.min(run.steps.length - 1, pos + 1); draw(); }
  else if (e.key.toLowerCase() === 'n') nextEvent();
});
document.body.addEventListener('click', async e => {
  const f = e.target.closest('[data-frame]'), a = e.target.closest('[data-act]'), v = e.target.closest('[data-verdict]'), z = e.target.closest('[data-zone]');
  if (f) openFrame(f.dataset.frame);
  if (a) { const t = run.steps[pos].t; session.decisions[a.dataset.act] = a.dataset.do; await load(t); }
  if (v) { const t = run.steps[pos].t; session.verdicts[v.dataset.verdict] = v.dataset.v; await load(t); }
  if (z) { const i = run.steps.findIndex((s, idx) => idx > pos && s.zone === z.dataset.zone); if (i >= 0) { stop(); pos = i; draw(); } }
});
const nowT = () => run.steps[pos].until || run.steps[pos].t;
$('#f-sight').onsubmit = async e => { e.preventDefault(); const f = new FormData(e.target), at = nowT() + 1;
  session.inputs = [...session.inputs.filter(i => i.at < at), {type:'sighting', at, zone:f.get('zone'), text:f.get('text').trim(), truth:f.get('truth')}].slice(-12); await load(at); scrollTo(0, 0); };
$('#f-cmd').onsubmit = async e => { e.preventDefault(); const f = new FormData(e.target), at = nowT() + 1;
  session.inputs = [...session.inputs.filter(i => i.at < at), {type:'command', at, zone:f.get('zone'), view:f.get('view')}].slice(-12); await load(at); scrollTo(0, 0); };
$('#f-flags').onchange = () => { const f = new FormData($('#f-flags')), t = run.steps[pos].t; session.second_look = !!f.get('second_look'); session.gap_aware = !!f.get('gap_aware'); session.decisions = {}; session.verdicts = {}; load(t); };
$('#reset').onclick = () => { session = {watch:session.watch, second_look:true, gap_aware:true, inputs:[], decisions:{}, verdicts:{}}; $('#f-flags').reset(); load(run.steps[pos].t); };
$('#photo').onchange = async e => { const file = e.target.files[0]; if (!file) return; $('#error').hidden = true;
  try {
    const bmp = await createImageBitmap(file), k = Math.min(1, 1024 / Math.max(bmp.width, bmp.height)), c = document.createElement('canvas');
    c.width = bmp.width * k; c.height = bmp.height * k; c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
    const d = await api('picture', {data:c.toDataURL('image/jpeg', .85).split(',')[1], mime:'image/jpeg'});
    $('#f-sight [name=text]').value = d.text; $('#f-sight [name=truth]').value = '';
  } catch (err) { fail(err); scrollTo(0, 0); } finally { e.target.value = ''; } };
$('#f-ask').onsubmit = e => { e.preventDefault(); const i = e.target.q; ask(i.value.trim()); i.value = ''; };
$('#chips').onclick = e => { if (e.target.tagName === 'BUTTON') ask(e.target.textContent); };
$('#f-find').oninput = drawFrames; $('#f-find').onsubmit = e => e.preventDefault();

(async () => {
  try {
    site = await api('site');
    const pill = $('#llm-pill');
    if (site.llm) {
      pill.className = 'badge on';
      pill.textContent = (site.llm_providers || []).join(' → ');
      $('#ask-ai-chip').textContent = (site.llm_providers || []).join(' → ').toUpperCase();
    } else {
      pill.className = 'badge off';
      pill.textContent = 'Offline';
    }
    const fts = await api('search?q=gate').catch(() => null);
    if (fts?.fts) {
      $('#fts-badge').className = 'badge on'; $('#fts-badge').textContent = 'SQLite FTS5';
      $('#side-fts').className = 'badge on'; $('#side-fts').textContent = 'FTS5';
    }
    $('#pick').innerHTML = site.watches.map(w => `<option value="${w.id}">${esc(w.title)}</option>`).join('');
    $('#pick').value = session.watch;
    const zs = Object.entries(site.zones).map(([k, z]) => `<option value="${k}">${z.label}</option>`).join('');
    $('#f-sight [name=zone]').innerHTML = zs; $('#f-sight [name=zone]').value = 'north_fence';
    $('#f-cmd [name=zone]').innerHTML = zs + '<option value="dock">Return to dock</option>';
    $('#f-find [name=zone]').innerHTML += zs;
    $('#chips').innerHTML = CHIPS.map(c => `<button type="button">${c}</button>`).join('');
    await load(86400 + 4200);
  } catch (e) { fail(e); }
})();
