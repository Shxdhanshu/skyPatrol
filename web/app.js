const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const hm = t => { t = Math.floor(t) % 86400; return String(Math.floor(t/3600)).padStart(2,'0') + ':' + String(Math.floor(t%3600/60)).padStart(2,'0'); };
const cap = s => s[0].toUpperCase() + s.slice(1);
const VIEW = {patrol:'Normal height', thermal:'Thermal camera', low:'Low and close', dock:'In the dock', refused:'Not safe'};
let site, run, pos = 0, timer = null, session = {watch:'night-17', second_look:true, gap_aware:true, inputs:[], decisions:{}};

async function api(path, body) {
  const r = await fetch('/api/' + path, body ? {method:'POST', headers:{'content-type':'application/json'}, body:JSON.stringify(body)} : {});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'The server could not do that. Check the form and try again.');
  return d;
}
const fail = e => { $('#error').hidden = false; $('#error').textContent = e.message; };
const label = z => site.zones[z]?.label || 'Dock';

async function load(seek) {
  stop(); $('#error').hidden = true; document.body.style.cursor = 'progress';
  try {
    run = await api('run', session);
    pos = Math.max(0, seek == null ? 0 : run.steps.findIndex(s => s.t >= seek));
    drawRibbon(); draw(); drawIncidents(); drawFrames();
    $('#summary').textContent = run.summary;
    $('#n-inc').textContent = run.incidents.length ? `(${run.incidents.length})` : '';
  } catch (e) { fail(e); } finally { document.body.style.cursor = ''; }
}

/* ---- map: places darken the longer nobody has looked ---- */
const shade = m => { const k = Math.min(m, 30) / 30, mix = (a, b) => Math.round(a + (b - a) * k); return `rgb(${mix(255,27)},${mix(255,36)},${mix(255,80)})`; };
const X = x => 260 + x * 1.12, Y = y => 205 - y * 1.0;
function age(zone, t) { let last = run.start; for (const l of run.coverage[zone].looks) { if (l > t) break; last = l; } return (t - last) / 60; }
function drawMap(s) {
  const at = s.zone && site.zones[s.zone] ? site.zones[s.zone] : {x:0, y:0};
  const zones = Object.entries(site.zones).map(([id, z]) => {
    const m = age(id, s.t), dark = m > 11, hot = run.alerts.filter(a => a.zone === id && a.t <= s.t && s.t - a.t < 1800 && !(a.withdrawn && +a.withdrawn.slice(0,2) >= 0 && s.t > a.t + 900)).at(-1);
    return `<g><circle cx="${X(z.x)}" cy="${Y(z.y)}" r="49" fill="${shade(m)}" stroke="${hot ? '#b8173a' : '#1b2450'}" stroke-width="${hot ? 6 : 1.2}"/>
      <text x="${X(z.x)}" y="${Y(z.y)-2}" text-anchor="middle" font-size="15" fill="${dark ? '#fff' : '#1b2450'}">${z.label}</text>
      <text x="${X(z.x)}" y="${Y(z.y)+17}" text-anchor="middle" font-size="14" font-weight="500" fill="${dark ? '#fff' : '#1b2450'}">${m < 1 ? 'seen now' : Math.round(m) + ' min ago'}</text></g>`; }).join('');
  const r = s.view === 'low' ? 11 : s.view === 'thermal' ? 15 : 19;
  $('#map').innerHTML = `<svg viewBox="0 0 520 415" role="img" aria-label="Site map, drone at ${esc(label(s.zone))}">
    <path d="M${X(-170)} ${Y(-172)}H${X(222)}V${Y(172)}H${X(-170)}Z" fill="none" stroke="#1b2450" stroke-width="1.5" stroke-dasharray="7 4"/>
    <rect x="${X(0)-24}" y="${Y(0)-15}" width="48" height="30" fill="#dfe6ee" stroke="#1b2450"/><text x="${X(0)}" y="${Y(0)+5}" text-anchor="middle" font-size="14" fill="#1b2450">Dock</text>
    ${zones}<g id="drone" style="transform:translate(${X(at.x)}px,${Y(at.y) + (s.zone && s.zone !== 'dock' ? 33 : -26)}px)"><circle r="${r}" fill="#ffd400" fill-opacity=".45"/><path d="M-9 -9L9 9M9 -9L-9 9" stroke="#1b2450" stroke-width="3"/><circle r="5" fill="#ffd400" stroke="#1b2450" stroke-width="2"/></g></svg>`;
}

/* ---- ribbon ---- */
const RW = 1380, RL = 120, RH = 24;
const rx = t => RL + (t - run.start) / (run.end - run.start) * (RW - RL);
function drawRibbon() {
  const ids = Object.keys(site.zones), h = ids.length * RH + 26, col = {critical:'#ff3b62', high:'#ff9a3d', medium:'#d8e05a'};
  let g = '';
  ids.forEach((z, i) => {
    g += `<text x="0" y="${i*RH+17}" fill="#1b2450">${label(z)}</text><rect x="${RL}" y="${i*RH+2}" width="${RW-RL}" height="${RH-4}" fill="#1b2450"/>`;
    for (const t of run.coverage[z].looks) g += `<rect x="${rx(t)}" y="${i*RH+2}" width="${Math.max(2, rx(t+120)-rx(t))}" height="${RH-4}" fill="#f3f6fb"/>`;
  });
  for (const a of run.alerts) { const y = ids.indexOf(a.zone) * RH + RH/2; g += `<circle cx="${rx(a.t)}" cy="${y}" r="7" fill="${a.withdrawn ? '#9aa6bd' : col[a.severity]}" stroke="#1b2450" stroke-width="2"><title>${esc(a.title)}${a.withdrawn ? ' (withdrawn)' : ''}</title></circle>`; }
  for (let t = Math.ceil(run.start/3600)*3600; t <= run.end; t += 3600) g += `<text x="${rx(t)}" y="${h-6}" text-anchor="${t === run.end ? 'end' : t === run.start ? 'start' : 'middle'}" fill="#50607e">${hm(t)}</text>`;
  $('#ribbon').innerHTML = `<svg viewBox="0 0 ${RW} ${h}" role="img" aria-label="When each place was watched">${g}<rect id="head" y="0" width="3" height="${ids.length*RH}" fill="#ffd400" stroke="#1b2450" stroke-width=".7"/></svg>`;
  $('#ribbon svg').onclick = e => { const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / b.width * RW;
    seek(run.start + Math.max(0, x - RL) / (RW - RL) * (run.end - run.start)); };
}
function seek(t) { stop(); const i = run.steps.findIndex(s => s.t >= t); pos = i < 0 ? run.steps.length - 1 : i; draw(); }

/* ---- the current moment ---- */
function lineClass(l) { return /^Withdrew|^Confirmed|^Question answered/.test(l) ? 'good' : ''; }
function draw() {
  const s = run.steps[pos]; if (!s) return;
  $('#clock').textContent = s.clock; $('#head')?.setAttribute('x', rx(s.t) - 1); drawMap(s);
  const x = s.telemetry, understood = s.readings.map(r => esc(r.says) + (r.vague ? ', not sure' : '')).join('; ') || (s.id ? 'nothing there' : '');
  $('#camera').innerHTML = `<div class="meta"><span>${esc(label(s.zone))}</span><span>${VIEW[s.view]}</span>${s.id ? `<span>Frame ${s.id}</span>` : ''}</div>
    <div class="txt">${esc(s.text)}</div>
    <div class="meta"><span>Battery ${Math.round(x.battery)}%</span><span>Height ${Math.round(x.alt)} m</span><span>Wind ${x.wind} m/s</span><span>${x.lat.toFixed(5)}, ${x.lon.toFixed(5)}</span></div>
    ${s.id ? `<div class="read">Understood as: ${understood}${s.source === 'offline' ? '' : ' (read by the language model)'}</div>` : s.until ? `<div class="read">Back in the air at ${hm(s.until)}. Nobody is watching until then.</div>` : ''}`;
  const o = s.options || [];
  $('#why').innerHTML = s.why ? `<h3>Why it looked here</h3>${esc(s.why)}.` + (o.length ? `<table><tr><th>Choices</th><th>Unwatched time</th><th>Open question</th><th>Flight</th><th>Score</th></tr>` +
    o.map(c => `<tr class="${c.zone === s.zone && c.view === s.view ? 'on' : ''}"><td>${esc(label(c.zone))}, ${VIEW[c.view].toLowerCase()}</td><td>${c.gap}</td><td>${c.answer}</td><td>${c.secs} s</td><td>${c.score}</td></tr>`).join('') + '</table>' : '') : '<h3>Not flying</h3>The drone is charging.';
  const lines = [];
  for (let i = Math.max(0, pos - 160); i <= pos; i++) for (const l of run.steps[i].log) {
    lines.push(`<li class="${/^Alert/.test(l) ? 'alert' : lineClass(l)}"><time>${run.steps[i].clock}</time><span>${esc(l)}</span></li>`);
  }
  $('#log').innerHTML = lines.reverse().slice(0, 60).join('') || '<li><time></time><span>Nothing to report yet.</span></li>';
  const wait = run.actions.filter(a => a.t <= s.t && s.t - a.t < 3600 && a.status === 'waiting');
  $('#approve').innerHTML = wait.length ? wait.slice(-2).map(a => `<div><p>${esc(a.does)}? ${esc(run.incidents.find(i => i.id === a.incident).title)}</p><button class="main" data-act="${a.id}" data-do="approved">Approve</button><button data-act="${a.id}" data-do="declined">Decline</button></div>`).join('') : '';
}
function stop() { clearInterval(timer); timer = null; $('#play').textContent = 'Play'; }
function play() { if (timer) return stop(); if (pos >= run.steps.length - 1) pos = 0; $('#play').textContent = 'Pause';
  timer = setInterval(() => { if (pos >= run.steps.length - 1) return stop(); pos++; draw(); }, +$('#speed').value); }
function nextEvent() { stop(); const i = run.steps.findIndex((s, i) => i > pos && (s.alerts.length || s.log.some(l => /^Withdrew|^Not clear|^Handed/.test(l)))); if (i > 0) pos = i; else pos = 0; draw(); }

/* ---- incidents ---- */
const ref = id => `<button class="ref" data-frame="${id}">${id}</button>`;
function drawIncidents() {
  const asks = run.questions.filter(q => q.status === 'unresolved');
  $('#incidents').innerHTML = `<h2>${run.incidents.length ? 'Incidents, newest last' : 'No incidents in this watch'}</h2>` + run.incidents.map(i => {
    const al = run.alerts.filter(a => a.incident === i.id), acts = run.actions.filter(a => a.incident === i.id);
    return `<article class="inc"><div><div class="when">${hm(i.first)}</div><span class="sev ${i.withdrawn ? 'off' : i.severity}">${i.withdrawn ? 'Withdrawn' : cap(i.severity)}</span></div>
      <div><h3>${esc(i.title)}</h3><ul>${al.map(a => `<li><b>${esc(a.says)}</b> (rule ${esc(a.rule)}). ${a.why.slice(1).map(w => esc(cap(w))).join('. ')}${a.why.length > 1 ? '.' : ''} ${a.withdrawn ? `<b>Withdrawn ${esc(a.withdrawn)}.</b>` : ''}<br>Evidence: ${a.frames.map(ref).join(' ')}</li>`).join('')}</ul>
      ${i.related.length ? `<p class="note">Within an hour of ${i.related.map(r => esc(run.incidents.find(x => x.id === r).title)).join(' and ')}. These may be connected.</p>` : ''}</div>
      <div class="act"><span class="note">${esc(i.done.join('. '))}${i.done.length ? '.' : ''}</span>${acts.map(a => `<div><b>${esc(a.does)}</b>${a.status === 'waiting' ? `<button class="main" data-act="${a.id}" data-do="approved">Approve</button><button data-act="${a.id}" data-do="declined">Decline</button>` : `<span>${cap(a.status)} by you (simulated)</span>`}</div>`).join('')}</div></article>`; }).join('') +
    `<h2>Unclear sightings left for a person</h2>` + (asks.length ? `<ul>${asks.map(q => `<li>${q.clock}, ${esc(label(q.zone).toLowerCase())}: "${esc(q.text)}". ${cap(esc(q.answer))}. ${ref(q.frame)}</li>`).join('')}</ul>` : '<p>None. Every unclear sighting was resolved by a second look.</p>');
}

/* ---- ask and search ---- */
const CHIPS = ['Was anyone at the garage at 00:20?', 'Show all truck events', 'Has the silver van been here on other nights?', 'What did you not see?', 'What objects were in the video?', 'Why was the critical alert raised?'];
async function ask(q) {
  const box = document.createElement('div'); box.className = 'qa'; box.innerHTML = `<p class="q">${esc(q)}</p><p>Looking it up.</p>`; $('#answers').prepend(box);
  try { const a = await api('ask', {question:q, session});
    box.innerHTML = `<p class="q">${esc(q)}</p><p>${esc(a.answer).replace(/\[?\b([DNR]\d+-\d+)\b\]?/g, (_, id) => ref(id))}</p><p class="note">${a.by === 'llm' ? 'Written by the language model, checked against the records' : 'Answered without a language model'}. Looked up: ${a.used.map(u => esc(u.tool + ' ' + Object.values(u.args).join(', '))).join('; ') || 'nothing'}.</p>`;
  } catch (e) { box.innerHTML = `<p class="q">${esc(q)}</p><p>${esc(e.message)}</p>`; }
}
function drawFrames() {
  const f = new FormData($('#f-find')), q = f.get('q').toLowerCase().trim(), z = f.get('zone');
  const rows = run.steps.filter(s => s.id && (!z || s.zone === z) && (!q || `${s.clock} ${s.text} ${label(s.zone)} ${VIEW[s.view]} ${s.readings.map(r => r.says).join(' ')}`.toLowerCase().includes(q)));
  $('#n-frames').textContent = `${rows.length} frames`;
  $('#frames').innerHTML = rows.slice(0, 250).map(s => `<tr data-frame="${s.id}"><td>${s.clock}</td><td>${esc(label(s.zone))}</td><td>${esc(s.text)}</td><td>${VIEW[s.view]}</td></tr>`).join('');
}
async function openFrame(id) {
  if (!run.steps.some(s => s.id === id)) { const code = id.split('-')[0], w = site.watches.find(w => w.id[0].toUpperCase() + w.id.split('-')[1] === code); if (!w) return;
    session = {...session, watch:w.id, inputs:[], decisions:{}}; $('#pick').value = w.id; await load(0); }
  stop(); pos = Math.max(0, run.steps.findIndex(s => s.id === id)); tab('watch'); draw(); scrollTo(0, 0);
}

/* ---- results and explanation ---- */
async function drawResults() {
  let d; try { d = await api('results'); } catch (e) { return fail(e); }
  const both = 'Both (Gapwatch)', A = d.dev['Fixed loop'], B = d.dev[both];
  const table = t => `<table class="data"><tr><th>How the drone works</th><th>Threats caught</th><th>False alarms<br>a night</th><th>Unclear sightings<br>sent to a person</th><th>Longest time<br>a place is unseen</th><th>Wait for the alert,<br>same ${t[both].same_threats} threats</th></tr>` +
    Object.entries(t).map(([k, v]) => `<tr class="${k === both ? 'on' : ''}"><td>${k}</td><td><span class="meter"><i style="width:${v.recall}%"></i></span>${v.recall}%</td><td>${v.false_per_night}</td><td>${v.asks_per_night} a night</td><td>${v.longest_gap_min} min</td><td>${v.same_threats_wait} min</td></tr>`).join('') + '</table>';
  const h = d.reader.heldout, miss = h.rows.filter(r => !r.ok);
  $('#results').innerHTML = `<p class="lead">On ${d.nights} made-up nights, it caught ${B.recall}% of threats instead of ${A.recall}%, with ${B.false_per_night} false alarms a night instead of ${A.false_per_night}.</p>
    <p>${B.threats} hidden threats mixed with guards, dogs, tarps, steam and deliveries. These nights were never used while tuning. The drone and battery are the same in every row, only its choices differ.</p>${table(d.dev)}
    <p class="note">The site is simulated, and I chose how clear each camera view is. So this proves the decision-making, not camera accuracy.</p>
    <h2>Same nights, described in words it was never tuned on</h2><p>This is where it breaks without a language model. It understood ${h.right} of ${h.total} new sentences. The other ${h.total - h.right} came back incomplete or as "unclear", and ${h.unsafe} came back as "nothing there".</p>${table(d.heldout)}
    <h2>With the language model</h2>${d.llm ? `<p>It understood ${d.llm.reader.right} of ${d.llm.reader.total} new sentences.</p>${table(d.llm.nights)}` : '<p>Not measured yet. It needs an API key: run <code>scripts/warm_llm.py</code> once, then <code>scripts/build_results.py</code>.</p>'}
    <h2>Sentences the offline reader got wrong</h2><table class="data"><tr><th>Text</th><th>Should be</th><th>Understood as</th></tr>${miss.map(r => `<tr><td class="long">${esc(r.text)}</td><td>${esc(r.want)}</td><td>${esc(r.got)}</td></tr>`).join('')}</table>
    <h2>How full should the battery be before flying again?</h2><p>Leaving earlier means shorter flights and shorter blind spells. 40% to 60% score about the same here. I kept 50% to avoid extra take-offs and landings.</p>
    <table class="data"><tr><th>Take off at</th><th>Threats caught</th><th>Longest time unseen</th></tr>${Object.entries(d.charge_sweep).map(([k, v]) => `<tr class="${k === '50' ? 'on' : ''}"><td>${k}%</td><td>${v.recall}%</td><td>${v.longest_gap_min} min</td></tr>`).join('')}</table>
    <h2>Speed and cost for one drone</h2><table class="data"><tr><td>Understanding one frame, offline</td><td>${d.scale.ms_per_frame} ms</td></tr><tr><td>Looks in a month, flying day and night</td><td>${d.scale.looks_per_month.toLocaleString('en')}</td></tr>
    <tr><td>Language model for unfamiliar wording</td><td>about $${d.scale.text_dollars_month} a month</td></tr><tr><td>Vision model describing every look</td><td>about $${d.scale.picture_dollars_month} a month</td></tr></table>
    <p class="note">Costs are estimates from published prices for ${esc(d.scale.assumed.model)} and assumed request sizes, not a bill.</p>`;
}
async function drawHow() {
  const h = await api('health').catch(() => null), cond = w => Object.entries(w).map(([k, v]) => `${k.replace(/_/g, ' ')}: ${Array.isArray(v) ? v.join(' or ') : v === true ? 'yes' : v}`).join('; ');
  $('#how').innerHTML = `<p class="lead">One drone, one battery. Every second look at one place leaves another place unwatched, so the agent has to choose.</p>
  <h2>What happens on every look</h2><ol class="steps"><li><b>Look.</b> The place is worked out from GPS, not given.</li><li><b>Read.</b> The frame text becomes a structured record. Unknown wording goes to the language model if one is available.</li>
  <li><b>Remember.</b> Is this the same person or van as before? Did it leave, or did nobody look?</li><li><b>Judge.</b> Fixed rules decide alerts. A night view from high up must be checked up close first.</li>
  <li><b>Act.</b> Tracking and saving evidence are automatic. Sirens, guards and emergency calls wait for a person.</li><li><b>Choose.</b> The next stop, a second look and a check-back are scored by value per minute of flight.</li></ol>
  <h2>What the language model may do</h2><ol class="steps"><li>Read frame text with unfamiliar words. It must quote the words it used, and it cannot remove a danger the offline reader found.</li><li>Describe an uploaded photo.</li><li>Answer questions using the same lookups as the offline version. Every time and frame it mentions must exist in the records.</li><li>Reword the one-sentence summary without adding facts.</li></ol>
  <p>It never decides whether something is an alert. Right now it is <b>${h?.llm.on ? 'on (' + h.llm.providers.join(', then ') + ')' : 'off, so the offline versions answer'}</b>.</p>
  ${h?.llm.recent.length ? `<table class="data"><tr><th>Recent model calls</th><th>Time</th><th>Tokens</th><th>Cost</th><th>Problem</th></tr>${h.llm.recent.map(c => `<tr><td>${esc(c.job)} (${c.provider})</td><td>${c.ms} ms</td><td>${c.tokens}</td><td>$${c.dollars}</td><td>${esc(c.error || 'none')}</td></tr>`).join('')}</table>` : ''}
  <h2>The alert rules</h2><table class="data"><tr><th>Rule</th><th>Level</th><th>Fires when</th><th>Needs approval</th></tr>${site.rules.map(r => `<tr><td class="long">${esc(r.says)}</td><td>${r.severity}</td><td class="long">${esc(cond(r.when))}</td><td class="long">${esc(r.approval.join(', ').replace(/_/g, ' ') || 'nothing')}</td></tr>`).join('')}</table>
  <h2>Real and simulated</h2><p>Real: all reading, memory, rules, choices, search, answers and the scores. Simulated: the site, the drone, its battery and wind, the camera text, and the siren and guard.</p>`;
}

/* ---- wiring ---- */
function tab(name) { $$('#tabs button').forEach(b => b.dataset.tab === name ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'));
  $$('main>section').forEach(s => s.hidden = s.id !== 'tab-' + name); $('#bar').hidden = name === 'results' || name === 'how'; if (name !== 'watch') stop(); if (name === 'results') drawResults(); if (name === 'how') drawHow(); }
$('#tabs').onclick = e => { const b = e.target.closest('button'); if (b) tab(b.dataset.tab); };
$('#play').onclick = play; $('#next').onclick = nextEvent; $('#speed').onchange = () => { if (timer) { stop(); play(); } };
$('#pick').onchange = e => { session = {...session, watch:e.target.value, inputs:[], decisions:{}}; load(0); };
document.body.addEventListener('click', async e => {
  const f = e.target.closest('[data-frame]'), a = e.target.closest('[data-act]');
  if (f) openFrame(f.dataset.frame);
  if (a) { const t = run.steps[pos].t; session.decisions[a.dataset.act] = a.dataset.do; await load(t); }
});
const nowT = () => run.steps[pos].until || run.steps[pos].t;
$('#f-sight').onsubmit = async e => { e.preventDefault(); const f = new FormData(e.target), at = nowT() + 1;
  session.inputs = [...session.inputs.filter(i => i.at < at), {type:'sighting', at, zone:f.get('zone'), text:f.get('text').trim(), truth:f.get('truth')}].slice(-12); await load(at); scrollTo(0, 0); };
$('#f-cmd').onsubmit = async e => { e.preventDefault(); const f = new FormData(e.target), at = nowT() + 1;
  session.inputs = [...session.inputs.filter(i => i.at < at), {type:'command', at, zone:f.get('zone'), view:f.get('view')}].slice(-12); await load(at); scrollTo(0, 0); };
$('#f-flags').onchange = () => { const f = new FormData($('#f-flags')), t = run.steps[pos].t; session.second_look = !!f.get('second_look'); session.gap_aware = !!f.get('gap_aware'); session.decisions = {}; load(t); };
$('#reset').onclick = () => { session = {watch:session.watch, second_look:true, gap_aware:true, inputs:[], decisions:{}}; $('#f-flags').reset(); load(run.steps[pos].t); };
$('#photo').onchange = async e => { const file = e.target.files[0]; if (!file) return; $('#error').hidden = true;
  try { const bmp = await createImageBitmap(file), k = Math.min(1, 1024 / Math.max(bmp.width, bmp.height)), c = document.createElement('canvas'); c.width = bmp.width * k; c.height = bmp.height * k; c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
    const d = await api('picture', {data:c.toDataURL('image/jpeg', .85).split(',')[1], mime:'image/jpeg'}); $('#f-sight [name=text]').value = d.text; $('#f-sight [name=truth]').value = ''; }
  catch (err) { fail(err); scrollTo(0, 0); } finally { e.target.value = ''; } };
$('#f-ask').onsubmit = e => { e.preventDefault(); const i = e.target.q; ask(i.value.trim()); i.value = ''; };
$('#chips').onclick = e => { if (e.target.tagName === 'BUTTON') ask(e.target.textContent); };
$('#f-find').oninput = drawFrames; $('#f-find').onsubmit = e => e.preventDefault();

(async () => { try {
  site = await api('site');
  $('#pick').innerHTML = site.watches.map(w => `<option value="${w.id}">${esc(w.title)}</option>`).join(''); $('#pick').value = session.watch;
  const zs = Object.entries(site.zones).map(([k, z]) => `<option value="${k}">${z.label}</option>`).join('');
  $('#f-sight [name=zone]').innerHTML = zs; $('#f-sight [name=zone]').value = 'north_fence'; $('#f-cmd [name=zone]').innerHTML = zs + '<option value="dock">Back to the dock</option>'; $('#f-find [name=zone]').innerHTML += zs;
  $('#chips').innerHTML = CHIPS.map(c => `<button type="button">${c}</button>`).join('');
  await load(86400 + 4200);
} catch (e) { fail(e); } })();
