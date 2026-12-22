const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const hm = t => { t = Math.floor(t) % 86400; return String(Math.floor(t/3600)).padStart(2,'0') + ':' + String(Math.floor(t%3600/60)).padStart(2,'0'); };
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : '';
const VIEW = {patrol:'Patrol 60 m', thermal:'Thermal IR 50 m', low:'Low & close 25 m', dock:'In dock', refused:'Blocked (safety)'};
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

async function load(seek) {
  stop(); $('#error').hidden = true; document.body.style.cursor = 'progress';
  try {
    run = await api('run', session);
    pos = Math.max(0, seek == null ? 0 : run.steps.findIndex(s => s.t >= seek));
    $('#scrubber').max = Math.max(0, run.steps.length - 1);
    drawRibbon(); draw(); drawIncidents(); drawFrames();
    $('#summary').textContent = run.summary;
    const active = run.incidents.filter(i => !i.withdrawn && i.verdict !== 'false_alarm').length;
    $('#n-inc').textContent = active ? `(${active})` : '';
  } catch (e) { fail(e); } finally { document.body.style.cursor = ''; }
}

/* ---- tactical radar site map with sweep, trail, and lock-on rings ---- */
const shade = m => {
  const k = Math.min(m, 30) / 30;
  const mix = (a, b) => Math.round(a + (b - a) * k);
  return `rgb(${mix(20,10)},${mix(96,17)},${mix(124,30)})`;
};
const X = x => 260 + x * 1.12, Y = y => 205 - y * 1.0;
function age(zone, t) { let last = run.start; for (const l of run.coverage[zone].looks) { if (l > t) break; last = l; } return (t - last) / 60; }
function drawMap(s) {
  const at = s.zone && site.zones[s.zone] ? site.zones[s.zone] : {x:0, y:0};
  const trail = run.steps.slice(Math.max(0, pos - 7), pos + 1).filter(p => p.zone && p.zone !== 'refused')
    .map(p => site.zones[p.zone] ? `${X(site.zones[p.zone].x)},${Y(site.zones[p.zone].y)}` : `${X(0)},${Y(0)}`);
  const zones = Object.entries(site.zones).map(([id, z]) => {
    const m = age(id, s.t), fresh = m < 8;
    const hot = run.alerts.filter(a => a.zone === id && a.t <= s.t && s.t - a.t < 1800 && !(a.withdrawn && s.t > a.t + 900)).at(-1);
    const pulse = hot ? `<circle cx="${X(z.x)}" cy="${Y(z.y)}" r="50" fill="none" stroke="#fb7185" class="pulse"/>` : '';
    const stroke = hot ? '#fb7185' : fresh ? '#22d3ee' : 'rgba(148,163,184,.38)';
    return `<g>${pulse}<circle cx="${X(z.x)}" cy="${Y(z.y)}" r="51" fill="${shade(m)}" stroke="${stroke}" stroke-width="${hot ? 3.5 : fresh ? 2 : 1.1}"/>
      <text x="${X(z.x)}" y="${Y(z.y)-2}" text-anchor="middle" font-size="${z.label.length > 12 ? 11.5 : 13}" fill="#f8fafc">${z.label}</text>
      <text x="${X(z.x)}" y="${Y(z.y)+16}" text-anchor="middle" font-size="11" font-family="JetBrains Mono,monospace" fill="${hot ? '#fecdd3' : fresh ? '#a5f3fc' : '#94a3b8'}">${m < 1 ? 'LIVE' : Math.round(m) + 'm gap'}</text></g>`;
  }).join('');
  const r = s.view === 'low' ? 14 : s.view === 'thermal' ? 20 : 26;
  $('#map').innerHTML = `<svg viewBox="0 0 520 415" role="img" aria-label="Tactical site radar, drone at ${esc(label(s.zone))}">
    <defs>
      <linearGradient id="sweepGrad" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="#22d3ee" stop-opacity=".22"/>
        <stop offset="100%" stop-color="#22d3ee" stop-opacity="0"/>
      </linearGradient>
    </defs>
    <g stroke="rgba(34,211,238,.11)" fill="none" stroke-width="1">
      <circle cx="260" cy="205" r="78"/><circle cx="260" cy="205" r="150"/><circle cx="260" cy="205" r="222"/>
      <line x1="260" y1="8" x2="260" y2="402"/><line x1="20" y1="205" x2="500" y2="205"/>
    </g>
    <path class="radar-sweep" d="M260,205 L260,18 A187,187 0 0,1 395,75 Z" fill="url(#sweepGrad)"/>
    <path d="M${X(-170)} ${Y(-172)}H${X(222)}V${Y(172)}H${X(-170)}Z" fill="none" stroke="rgba(148,163,184,.35)" stroke-width="1.3" stroke-dasharray="6 5"/>
    ${trail.length > 1 ? `<polyline points="${trail.join(' ')}" fill="none" stroke="#fbbf24" stroke-width="2.2" stroke-dasharray="5 5" stroke-opacity=".85"/>` : ''}
    <rect x="${X(0)-28}" y="${Y(0)-16}" width="56" height="32" rx="6" fill="#0f172a" stroke="#22d3ee" stroke-opacity=".65" stroke-width="1.5"/>
    <text x="${X(0)}" y="${Y(0)+5}" text-anchor="middle" font-size="11.5" font-family="JetBrains Mono,monospace" fill="#22d3ee">DOCK</text>
    ${zones}
    <g id="drone" style="transform:translate(${X(at.x)}px,${Y(at.y) + (s.zone && s.zone !== 'dock' ? 32 : -28)}px)">
      <circle r="${r}" fill="#22d3ee" fill-opacity=".16" stroke="#22d3ee" stroke-opacity=".65" stroke-width="1.2" stroke-dasharray="3 3"/>
      <path d="M-9 -9L9 9M9 -9L-9 9" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>
      <circle r="5" fill="#22d3ee" stroke="#080d16" stroke-width="2"/>
    </g></svg>`;
}

/* ---- coverage ribbon ---- */
const RW = 1380, RL = 126, RH = 25;
const rx = t => RL + (t - run.start) / (run.end - run.start) * (RW - RL);
function drawRibbon() {
  const ids = Object.keys(site.zones), h = ids.length * RH + 28;
  const col = {critical:'#fb7185', high:'#fb923c', medium:'#a3e635'};
  let g = '';
  ids.forEach((z, i) => {
    g += `<text x="0" y="${i*RH+17}" fill="#cbd5e1">${label(z)}</text>
          <rect x="${RL}" y="${i*RH+3}" width="${RW-RL}" height="${RH-6}" rx="3" fill="#0a1220" stroke="rgba(148,163,184,.12)"/>`;
    for (const t of run.coverage[z].looks) {
      g += `<rect x="${rx(t)}" y="${i*RH+3}" width="${Math.max(2.5, rx(t+120)-rx(t))}" height="${RH-6}" rx="1.5" fill="#22d3ee" fill-opacity=".85"/>`;
    }
  });
  for (const a of run.alerts) {
    const y = ids.indexOf(a.zone) * RH + RH/2;
    g += `<circle cx="${rx(a.t)}" cy="${y}" r="6.5" fill="${a.withdrawn ? '#64748b' : col[a.severity]}" stroke="#070b13" stroke-width="2"><title>${esc(a.title)}${a.withdrawn ? ' (withdrawn)' : ''}</title></circle>`;
  }
  for (let t = Math.ceil(run.start/3600)*3600; t <= run.end; t += 3600) {
    g += `<text x="${rx(t)}" y="${h-6}" text-anchor="${t === run.end ? 'end' : t === run.start ? 'start' : 'middle'}" fill="#8b9bb4">${hm(t)}</text>`;
  }
  $('#ribbon').innerHTML = `<svg viewBox="0 0 ${RW} ${h}" role="img" aria-label="Coverage timeline">${g}<rect id="head" y="0" width="3" height="${ids.length*RH}" rx="1.5" fill="#fbbf24" stroke="#070b13" stroke-width=".6"/></svg>`;
  $('#ribbon svg').onclick = e => {
    const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / b.width * RW;
    seek(run.start + Math.max(0, x - RL) / (RW - RL) * (run.end - run.start));
  };
}
function seek(t) { stop(); const i = run.steps.findIndex(s => s.t >= t); pos = i < 0 ? run.steps.length - 1 : i; draw(); }

/* ---- KPI strip + active camera step ---- */
function drawKPIs(s) {
  const x = s.telemetry, bat = Math.round(x.battery);
  $('#kpi-bat').textContent = `${bat}%`;
  $('#kpi-bat-fill').style.width = `${bat}%`;
  $('#kpi-bat-fill').style.background = bat < 25 ? '#fb7185' : bat < 50 ? '#fbbf24' : '#34d399';
  $('#kpi-wind').textContent = `${x.wind} m/s`;
  $('#kpi-wind-note').textContent = x.wind > 15 ? 'Grounded (>15 m/s)' : x.wind > 12 ? 'Low flight blocked' : 'Safe envelope';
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
}

function lineClass(l) { return /^Withdrew|^Confirmed|^Question answered/.test(l) ? 'good' : ''; }
function draw() {
  const s = run.steps[pos]; if (!s) return;
  $('#clock').textContent = s.clock;
  $('#scrubber').value = pos;
  $('#head')?.setAttribute('x', rx(s.t) - 1);
  drawMap(s); drawKPIs(s);
  const x = s.telemetry;
  const understood = s.readings.map(r => esc(r.says) + (r.vague ? ' (uncertain)' : '')).join('; ') || (s.id ? 'nothing there' : '');
  const srcLabel = s.source === 'offline' ? 'OFFLINE' : s.source === 'llm-cache' ? 'LLM CACHED' : 'LLM LIVE';
  $('#camera').innerHTML = `<div class="top-meta">
      <span class="mode-tag">${VIEW[s.view]}</span>
      <span>${esc(label(s.zone))}</span>
      ${s.id ? `<span>${s.id}</span>` : ''}
      ${s.id ? '<span class="rec-dot"><i></i>REC</span>' : ''}
    </div>
    <div class="txt">${esc(s.text)}</div>
    <div class="meta"><span>BAT ${Math.round(x.battery)}%</span><span>ALT ${Math.round(x.alt)}m</span><span>WIND ${x.wind}m/s</span><span>${x.lat.toFixed(5)}, ${x.lon.toFixed(5)}</span></div>
    ${s.id ? `<div class="read"><span>Parsed: ${understood}</span><span class="src-tag ${s.source === 'offline' ? '' : 'llm'}">${srcLabel}</span></div>`
      : s.until ? `<div class="read"><span>Returning to patrol at ${hm(s.until)} — site unwatched until then.</span></div>` : ''}`;
  const o = s.options || [];
  $('#why').innerHTML = s.why
    ? `<h3>Decision Rationale</h3><p class="note">${esc(s.why)}.</p>` + (o.length ? `<table><tr><th>Candidate</th><th>Gap</th><th>Check</th><th>Flight</th><th>Score</th></tr>` +
      o.map(c => `<tr class="${c.zone === s.zone && c.view === s.view ? 'on' : ''}"><td>${esc(label(c.zone))}, ${VIEW[c.view].toLowerCase()}</td><td>${c.gap}</td><td>${c.answer}</td><td>${c.secs}s</td><td>${c.score}</td></tr>`).join('') + '</table>' : '')
    : '<h3>Charging in Dock</h3><p class="note">Drone is recharging before the next patrol leg.</p>';
  const lines = [];
  for (let i = Math.max(0, pos - 160); i <= pos; i++) for (const l of run.steps[i].log) {
    lines.push(`<li class="${/^Alert/.test(l) ? 'alert' : lineClass(l)}"><time>${run.steps[i].clock}</time><span>${esc(l)}</span></li>`);
  }
  $('#log').innerHTML = lines.reverse().slice(0, 60).join('') || '<li><time></time><span>Nothing logged yet.</span></li>';
  const wait = run.actions.filter(a => a.t <= s.t && s.t - a.t < 3600 && a.status === 'waiting');
  $('#approve').innerHTML = wait.length ? wait.slice(-2).map(a => `<div><p>${esc(a.does)}? — ${esc(run.incidents.find(i => i.id === a.incident).title)}</p><button class="main" data-act="${a.id}" data-do="approved">Approve</button><button data-act="${a.id}" data-do="declined">Decline</button></div>`).join('') : '';
}
function stop() { clearInterval(timer); timer = null; $('#play').textContent = 'Play'; }
function play() { if (timer) return stop(); if (pos >= run.steps.length - 1) pos = 0; $('#play').textContent = 'Pause';
  timer = setInterval(() => { if (pos >= run.steps.length - 1) return stop(); pos++; draw(); }, +$('#speed').value); }
function nextEvent() { stop(); const i = run.steps.findIndex((s, i) => i > pos && (s.alerts.length || s.log.some(l => /^Withdrew|^Not clear|^Handed/.test(l)))); pos = i > 0 ? i : 0; draw(); }

/* ---- incidents + recommendations + safety floor ---- */
const ref = id => `<button class="ref" data-frame="${id}">${id}</button>`;
function drawIncidents() {
  const asks = run.questions.filter(q => q.status === 'unresolved');
  const total = run.incidents.length;
  const withdrawn = run.incidents.filter(i => i.withdrawn).length;
  const confirmed = run.incidents.filter(i => i.verdict === 'confirmed').length;
  const muted = run.incidents.filter(i => i.verdict === 'false_alarm').length;
  const active = total - withdrawn - muted;
  $('#incidents').innerHTML = `<div class="stats-strip">
    <span class="stat-chip">Total ${total}</span><span class="stat-chip">Active ${active}</span>
    <span class="stat-chip">Confirmed ${confirmed}</span><span class="stat-chip">Withdrawn ${withdrawn}</span>
    <span class="stat-chip">Muted ${muted}</span></div>` +
    (total ? '' : '<div class="card"><p>No incidents in this watch.</p></div>') +
    run.incidents.map(i => {
      const al = run.alerts.filter(a => a.incident === i.id), acts = run.actions.filter(a => a.incident === i.id);
      const vBadge = i.verdict === 'confirmed' ? '<span class="v-badge ok">Confirmed</span>'
        : i.verdict === 'false_alarm' ? '<span class="v-badge muted">Dismissed</span>'
        : i.verdict === 'false_alarm_kept_active' ? '<span class="v-badge floor">Safety Floor Active</span>' : '';
      return `<article class="inc sev-${esc(i.severity)} ${i.verdict === 'false_alarm' ? 'muted' : ''}">
        <div><div class="when">${hm(i.first)}</div><span class="sev ${i.withdrawn ? 'off' : i.severity}">${i.withdrawn ? 'Withdrawn' : cap(i.severity)}</span><br>${vBadge}</div>
        <div><h3>${esc(i.title)}</h3>
          <ul>${al.map(a => `<li><b>${esc(a.says)}</b> (rule <code>${esc(a.rule)}</code>). ${a.why.slice(1).map(w => esc(cap(w))).join('. ')}${a.why.length > 1 ? '.' : ''} ${a.withdrawn ? `<b>Withdrawn ${esc(a.withdrawn)}.</b>` : ''}<br>Evidence: ${a.frames.map(ref).join(' ')}</li>`).join('')}</ul>
          ${i.related.length ? `<p class="note">Within 60 min of ${i.related.map(r => esc(run.incidents.find(x => x.id === r).title)).join(' and ')}.</p>` : ''}
          ${i.advice ? `<p class="advice"><b>Recommended:</b> ${i.withdrawn ? 'no action needed, the alert was withdrawn.' : i.verdict === 'false_alarm' ? 'no action needed, you marked this as a false alarm.' : esc(i.advice)}</p>` : ''}
          <div class="verdict-row">
            <span class="note">Operator verdict:</span>
            <button data-verdict="${i.id}" data-v="confirmed" class="${i.verdict === 'confirmed' ? 'main' : ''}">Confirm</button>
            <button data-verdict="${i.id}" data-v="false_alarm">False alarm</button>
            ${i.can_mute === false ? '<span class="note">Protected by safety floor (critical rule cannot be muted).</span>' : '<span class="note">Suppressible (medium/high, non-urgent).</span>'}
          </div>
        </div>
        <div class="act"><span class="note">${esc(i.done.join('. '))}${i.done.length ? '.' : ''}</span>${acts.map(a => `<div><b>${esc(a.does)}</b>${a.status === 'waiting' ? `<button class="main" data-act="${a.id}" data-do="approved">Approve</button><button data-act="${a.id}" data-do="declined">Decline</button>` : `<span class="note">${cap(a.status)} by operator (simulated)</span>`}</div>`).join('')}</div>
      </article>`;
    }).join('') +
    `<div class="card"><h2>Unclear Sightings Handed to Operator</h2>` +
    (asks.length ? `<ul>${asks.map(q => `<li>${q.clock}, ${esc(label(q.zone).toLowerCase())}: "${esc(q.text)}" — ${cap(esc(q.answer))}. ${ref(q.frame)}</li>`).join('')}</ul>`
      : '<p class="note">None. Every unclear sighting was resolved by a follow-up look.</p>') + '</div>';
}

/* ---- ask and search ---- */
const CHIPS = ['Was anyone at the garage at 00:20?', 'Show all truck events', 'Has the silver van been here on other nights?', 'What did you not see?', 'What objects were in the video?', 'How many times did the blue Ford F150 come?', 'What should I do about the break-in?', 'Why was the critical alert raised?'];
async function ask(q) {
  const box = document.createElement('div'); box.className = 'qa'; box.innerHTML = `<p class="q">${esc(q)}</p><p class="note">Querying records…</p>`; $('#answers').prepend(box);
  try {
    const a = await api('ask', {question:q, session});
    box.innerHTML = `<p class="q">${esc(q)}</p><p>${esc(a.answer).replace(/\[?\b([DNR]\d+-\d+)\b\]?/g, (_, id) => ref(id))}</p>
      <p class="note">${a.by === 'llm' ? 'LLM answer (evidence-checked)' : 'Deterministic offline answer'} · Tools: ${a.used.map(u => esc(u.tool + ' ' + Object.values(u.args).join(', '))).join('; ') || 'none'}.</p>`;
  } catch (e) { box.innerHTML = `<p class="q">${esc(q)}</p><p>${esc(e.message)}</p>`; }
}
function drawFrames() {
  const f = new FormData($('#f-find')), q = f.get('q').toLowerCase().trim(), z = f.get('zone');
  const rows = run.steps.filter(s => s.id && (!z || s.zone === z) && (!q || `${s.clock} ${s.text} ${label(s.zone)} ${VIEW[s.view]} ${s.readings.map(r => r.says).join(' ')}`.toLowerCase().includes(q)));
  $('#n-frames').textContent = `${rows.length} frame${rows.length === 1 ? '' : 's'} shown`;
  $('#frames').innerHTML = rows.slice(0, 250).map(s => `<tr data-frame="${s.id}"><td><b>${s.clock}</b></td><td>${esc(label(s.zone))}</td><td>${esc(s.text)}</td><td>${VIEW[s.view]}</td></tr>`).join('');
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
  const table = t => `<table class="data"><tr><th>Policy</th><th>Threats caught</th><th>False alarms / night</th><th>Handed to human</th><th>Max blind gap</th><th>Wait (same ${t[both].same_threats})</th></tr>` +
    Object.entries(t).map(([k, v]) => `<tr class="${k === both ? 'on' : ''}"><td>${k}</td><td><span class="meter"><i style="width:${v.recall}%"></i></span>${v.recall}%</td><td>${v.false_per_night}</td><td>${v.asks_per_night}/night</td><td>${v.longest_gap_min} min</td><td>${v.same_threats_wait} min</td></tr>`).join('') + '</table>';
  const h = d.reader.heldout, miss = h.rows.filter(r => !r.ok);
  $('#results').innerHTML = `<p class="lead">Across ${d.nights} unseen simulated nights, SkyPatrol caught ${B.recall}% of threats (vs. ${A.recall}%) with ${B.false_per_night} false alarms/night (vs. ${A.false_per_night}).</p>
    <p class="note">${B.threats} planted threats mixed with guards, dogs, tarps, steam, and deliveries on held-out seeds. Same drone, same battery — only the policy changes.</p>${table(d.dev)}
    <h2>Held-out wording — Offline only</h2><p class="note">Offline parser got ${h.right} of ${h.total} unseen sentences right (${h.unsafe} unsafe misses read as empty).</p>${table(d.heldout)}
    <h2>Held-out wording — With Language Model (cached)</h2>${d.llm ? `<p class="note">With LLM fallback enabled, reader accuracy rose to <b>${d.llm.reader.right} / ${d.llm.reader.total}</b> (${d.llm.reader.unsafe} unsafe).</p>${table(d.llm.nights)}` : '<p class="note">Not measured yet — run <code>scripts/warm_llm.py</code> then <code>scripts/build_results.py</code>.</p>'}
    <h2>Battery Recharge Threshold Sweep</h2><p class="note">Taking off at 50% gives shorter flights and cuts the longest blind gap roughly in half compared to waiting for 95%.</p>
    <table class="data"><tr><th>Take off at</th><th>Threats caught</th><th>Max blind gap</th></tr>${Object.entries(d.charge_sweep).map(([k, v]) => `<tr class="${k === '50' ? 'on' : ''}"><td>${k}%</td><td><span class="meter"><i style="width:${v.recall}%"></i></span>${v.recall}%</td><td>${v.longest_gap_min} min</td></tr>`).join('')}</table>
    <h2>Offline Sentences Passed to LLM</h2><table class="data"><tr><th>Text</th><th>Expected</th><th>Offline read</th></tr>${miss.map(r => `<tr><td class="long">${esc(r.text)}</td><td>${esc(r.want)}</td><td>${esc(r.got)}</td></tr>`).join('')}</table>
    <h2>Speed &amp; Monthly Cost Estimate (1 Drone)</h2><table class="data"><tr><td>Offline parse latency</td><td>${d.scale.ms_per_frame} ms / frame</td></tr><tr><td>Estimated monthly looks</td><td>${d.scale.looks_per_month.toLocaleString('en')}</td></tr>
    <tr><td>LLM text fallback cost</td><td>~$${d.scale.text_dollars_month} / month</td></tr><tr><td>Vision on every frame</td><td>~$${d.scale.picture_dollars_month} / month</td></tr></table>`;
}

async function drawHow() {
  const h = await api('health').catch(() => null), cond = w => Object.entries(w).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${Array.isArray(v) ? v.join(' or ') : v === true ? 'yes' : v}`).join('; ');
  const cards = h?.llm?.by_provider ? Object.entries(h.llm.by_provider).map(([name, info]) => `<div class="card">
    <div class="card-head"><h3>${cap(name)}</h3><span class="pill ${info.resting ? 'off' : 'on'}"><span class="dot"></span>${info.resting ? 'Cooling down' : 'Ready'}</span></div>
    <p class="note">Model: <code>${esc(info.model)}</code></p>
    <p class="note">Calls: ${info.calls} (${info.errors} errors) · Avg: ${info.avg_ms ?? '—'} ms · Tokens: ${info.tokens} · Est: $${info.dollars}</p>
  </div>`).join('') : '';
  $('#how').innerHTML = `<p class="lead">One drone, one battery. Every close-up look spends time another zone goes unwatched.</p>
    <div class="card"><h2>Live LLM Provider Health</h2>
      <p class="note">Status: <b>${h?.llm.on ? 'Online (' + h.llm.providers.join(' → ') + ')' : 'Offline fallback mode'}</b> · Daily calls: ${h?.llm.calls_today ?? 0} / ${h?.llm.daily_cap ?? 0} · Total cost: $${h?.llm.total_dollars ?? 0}</p>
      <div class="provider-grid">${cards}</div>
      ${h?.llm.recent?.length ? `<table class="data"><tr><th>Call</th><th>Provider</th><th>Latency</th><th>Tokens</th><th>Cost</th><th>Status</th></tr>${h.llm.recent.map(c => `<tr><td>${esc(c.job)}</td><td>${esc(c.provider)}</td><td>${c.ms} ms</td><td>${c.tokens}</td><td>$${c.dollars}</td><td class="long">${esc(c.error || 'ok')}</td></tr>`).join('')}</table>` : ''}
      ${h?.rejected?.length ? `<p class="note">Guardrail rejected ${h.rejected.length} recent output(s) that failed evidence or schema checks.</p>` : ''}
    </div>
    <div class="card" style="margin-top:16px"><h2>Per-Look Decision Loop</h2><ol class="steps">
      <li><b>Localize.</b> Map GPS coordinates to a site zone.</li>
      <li><b>Parse.</b> Run fast offline parsing first; call Gemini/Groq only on unfamiliar phrasing.</li>
      <li><b>Track.</b> Match entities across frames, count actual visits, and record exact coverage gaps.</li>
      <li><b>Judge.</b> Deterministic TOML rules raise alerts with recommended operator advice — LLMs never decide alert severity.</li>
      <li><b>Verify.</b> High-altitude night sightings trigger a close-up/thermal second look before alarming.</li>
      <li><b>Dispatch.</b> Score next patrol stop, follow-up check, and battery return per flight minute.</li>
    </ol></div>
    <h2>Deterministic Alert Rules</h2><table class="data"><tr><th>Rule</th><th>Severity</th><th>Trigger Conditions</th><th>Operator Approval</th></tr>${site.rules.map(r => `<tr><td class="long">${esc(r.says)}</td><td>${r.severity}</td><td class="long">${esc(cond(r.when))}</td><td class="long">${esc(r.approval.join(', ').replace(/_/g, ' ') || 'none')}</td></tr>`).join('')}</table>`;
}

/* ---- wiring & keyboard shortcuts ---- */
function tab(name) {
  $$('#tabs button').forEach(b => b.dataset.tab === name ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  $$('main>section').forEach(s => { if (s.id === 'kpis') return; s.hidden = s.id !== 'tab-' + name; });
  $('#bar').hidden = name === 'results' || name === 'how';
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
  const f = e.target.closest('[data-frame]'), a = e.target.closest('[data-act]'), v = e.target.closest('[data-verdict]');
  if (f) openFrame(f.dataset.frame);
  if (a) { const t = run.steps[pos].t; session.decisions[a.dataset.act] = a.dataset.do; await load(t); }
  if (v) { const t = run.steps[pos].t; session.verdicts[v.dataset.verdict] = v.dataset.v; await load(t); }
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
      pill.className = 'pill on';
      pill.innerHTML = `<span class="dot"></span>AI Online · ${(site.llm_providers || []).join(' / ')}`;
    } else {
      pill.className = 'pill off';
      pill.innerHTML = '<span class="dot"></span>Offline Mode';
    }
    const fts = await api('search?q=gate').catch(() => null);
    if (fts?.fts) { $('#fts-badge').className = 'pill on'; $('#fts-badge').innerHTML = '<span class="dot"></span>SQLite FTS5'; }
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
