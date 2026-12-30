/* ==========================================================================
   WEB INTELLIGENCE — dashboard application
   Vanilla JS, zero dependencies. Talks to the local FastAPI-style REST API.
   ========================================================================== */
(() => {
'use strict';

const $  = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const API = '/api/v1';

const esc = s => String(s ?? '').replace(/[&<>"']/g,
  c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const state = {
  view: 'home', jobId: null, company: null, pollTimer: null,
  tab: 'overview', contactFilter: 'all', contactQuery: '',
  logShown: 0, bulkGroupId: null, bulkTimer: null,
};

/* ---------------------------------------------------------------- helpers */
async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json' }, ...opts,
  });
  let data = {};
  try { data = await res.json(); } catch (_) {}
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

const ic = (name, cls = 'ic') => `<svg class="${cls}"><use href="#i-${name}"/></svg>`;

function toast(msg, kind = '') {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'toast ' + kind;
  t.hidden = false;
  clearTimeout(t._h);
  t._h = setTimeout(() => { t.hidden = true; }, 2800);
}

function initials(name) {
  const parts = String(name || '?').trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] || '?') + (parts[1]?.[0] || '')).toUpperCase();
}
function gradClass(name) {
  let h = 0;
  for (const ch of String(name || '')) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return 'mg-' + (h % 6);
}
const pct = v => Math.round((Number(v) || 0) * 100);

function fmtDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}
function timeAgo(iso) {
  if (!iso) return '';
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (isNaN(s)) return '';
  if (s < 60) return 'just now';
  if (s < 3600) return Math.floor(s / 60) + 'm ago';
  if (s < 86400) return Math.floor(s / 3600) + 'h ago';
  return Math.floor(s / 86400) + 'd ago';
}
function shortUrl(u) {
  try {
    const p = new URL(u, location.origin);
    return (p.hostname + p.pathname).replace(/\/$/, '') || p.hostname;
  } catch (_) { return u; }
}
/* demo reports point at nexoratech.io — map to the locally served snapshot */
function sourceHref(c, u) {
  if (c && c.is_demo) {
    try {
      const p = new URL(u, location.origin).pathname;
      return p === '/' ? '/demo-site/' : '/demo-site' + p.replace(/\/$/, '');
    } catch (_) { return u; }
  }
  return u;
}
const statusLabel = s => ({ high: 'High confidence', likely: 'Likely', review: 'Needs review' }[s] || s);
const gradeClass = g => ({ high: 'grade-high', good: 'grade-good', moderate: 'grade-moderate', low: 'grade-low' }[g] || 'grade-low');
const gradeColor = g => ({ high: '#34d399', good: '#22d3ee', moderate: '#fbbf24', low: '#98a2b8' }[g] || '#98a2b8');

function animateCount(el, target, dur = 750) {
  const start = performance.now();
  const from = 0;
  function tick(now) {
    const k = Math.min(1, (now - start) / dur);
    const eased = 1 - Math.pow(1 - k, 3);
    el.textContent = Math.round(from + (target - from) * eased);
    if (k < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

/* ---------------------------------------------------------------- views */
function setView(name) {
  state.view = name;
  for (const v of ['home', 'running', 'bulk', 'report', 'history']) {
    const el = $('#view-' + v);
    if (el) el.hidden = v !== name;
  }
  $$('.navbtn[data-view]').forEach(b => b.classList.toggle('active', b.dataset.view === name));
  if (name !== 'running' && state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  if (name !== 'bulk' && state.bulkTimer) { clearInterval(state.bulkTimer); state.bulkTimer = null; }
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

/* ---------------------------------------------------------------- options */
function collectOptions() {
  const options = { max_pages: Number($('#depth-select').value) || 12 };
  $$('#options-row input[data-opt]').forEach(i => { options[i.dataset.opt] = i.checked; });
  const icp = $('#icp-select').value;
  if (icp) options.icp = icp;
  return options;
}

/* ---------------------------------------------------------------- analyze */
async function submitAnalyze(e) {
  e.preventDefault();
  const url = $('#url-input').value.trim();
  if (!url) { toast('Enter a website URL first', 'err'); $('#url-input').focus(); return; }
  const btn = $('#analyze-btn');
  btn.disabled = true;
  try {
    const r = await api('/scrape', { method: 'POST', body: JSON.stringify({ url, options: collectOptions() }) });
    startRunning(r.job_id, url);
  } catch (err) {
    toast(err.message, 'err');
  } finally { btn.disabled = false; }
}

async function runDemo() {
  try {
    const r = await api('/demo', { method: 'POST', body: JSON.stringify({ options: collectOptions() }) });
    startRunning(r.job_id, 'nexoratech.io (demo)');
  } catch (err) { toast(err.message, 'err'); }
}

/* ---------------------------------------------------------------- running */
function startRunning(jobId, url) {
  state.jobId = jobId;
  state.logShown = 0;
  $('#run-url').textContent = url;
  $('#run-error').hidden = true;
  $('#term-body').innerHTML = '';
  $('#steps-list').innerHTML = '';
  $('#progress-fill').style.width = '0%';
  $('#run-pct').textContent = '0';
  $('#radar-caption').textContent = 'Initialising…';
  setView('running');
  pollJob();
  state.pollTimer = setInterval(pollJob, 700);
}

async function pollJob() {
  if (!state.jobId) return;
  let job;
  try { job = await api('/jobs/' + state.jobId); }
  catch (_) { return; }
  renderJob(job);
  if (job.status === 'completed' && job.company_id) {
    clearInterval(state.pollTimer); state.pollTimer = null;
    await loadCompany(job.company_id);
  } else if (job.status === 'failed') {
    clearInterval(state.pollTimer); state.pollTimer = null;
    $('#run-error').hidden = false;
    $('#err-title').textContent = 'Analysis failed';
    $('#err-msg').textContent = job.error || 'The website could not be analysed.';
  }
}

function renderJob(job) {
  $('#run-pct').textContent = job.pct || 0;
  $('#progress-fill').style.width = (job.pct || 0) + '%';
  const active = (job.steps || []).find(s => s.status === 'active');
  $('#radar-caption').textContent = active ? active.detail || active.label : (job.status === 'completed' ? 'Analysis complete' : 'Working…');

  $('#steps-list').innerHTML = (job.steps || []).map((s, i) => {
    const dot = s.status === 'done' ? ic('check')
      : s.status === 'active' ? '<span class="spinner"></span>'
      : s.status === 'error' ? ic('x')
      : String(i + 1);
    return `<li class="step ${s.status}">
      <span class="step-dot">${dot}</span>
      <div class="step-body"><div class="step-label">${esc(s.label)}</div>
      ${s.detail ? `<div class="step-detail">${esc(s.detail)}</div>` : ''}</div></li>`;
  }).join('');

  const body = $('#term-body');
  const log = job.log || [];
  if (log.length > state.logShown) {
    const frag = log.slice(state.logShown).map(l =>
      `<div class="log-line"><span class="log-time">${esc(l.t)}</span>` +
      `<span class="log-tag k-${esc(l.k)}">${({info:'INFO',ok:' OK ',warn:'WARN',err:' ERR '}[l.k] || 'INFO')}</span>` +
      `<span class="log-msg">${esc(l.m)}</span></div>`).join('');
    body.insertAdjacentHTML('beforeend', frag);
    state.logShown = log.length;
    body.scrollTop = body.scrollHeight;
  }
}

/* ---------------------------------------------------------------- company */
async function loadCompany(id) {
  try {
    const c = await api('/companies/' + id);
    state.company = c;
    renderReport(c);
    setView('report');
    loadRecent();
  } catch (err) { toast(err.message, 'err'); }
}

function renderReport(c) {
  const score = c.score || {};
  $('#rh-monogram').textContent = initials(c.name);
  $('#rh-monogram').className = 'monogram ' + gradClass(c.name);
  $('#rh-name').textContent = c.name || 'Unknown company';
  $('#rh-demo').hidden = !c.is_demo;
  const dom = $('#rh-domain');
  dom.textContent = c.domain || shortUrl(c.url);
  dom.href = c.is_demo ? '/demo-site/' : (c.url || '#');
  $('#rh-industry').textContent = c.industry || 'Unclassified';
  $('#rh-generated').textContent = fmtDate((c.meta || {}).generated_at || c.created_at);
  $('#rh-score-num').textContent = score.total ?? 0;
  const gp = $('#rh-grade');
  gp.textContent = score.grade_label || '—';
  gp.className = 'grade-pill ' + gradeClass(score.grade);

  $('#tc-contacts').textContent = (c.contacts || []).length;
  $('#tc-people').textContent = (c.people || []).length;
  $('#tc-rel').textContent = (c.partners || []).length + (c.clients || []).length;

  renderOverview(c);
  renderContacts(c);
  renderPeople(c);
  renderRelations(c);
  renderScore(c);
  renderReportDoc(c);
  switchTab('overview');
}

function switchTab(tab) {
  state.tab = tab;
  $$('#tabs .tab').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
  for (const t of ['overview', 'contacts', 'people', 'relations', 'score', 'report']) {
    const el = $('#panel-' + t);
    if (el) el.hidden = t !== tab;
  }
  if (tab === 'overview') animateGauges();
}

/* ---------------------------------------------------------------- gauge */
let gaugeSeq = 0;
function gaugeSVG(value, size = 168) {
  const id = 'gg' + (++gaugeSeq);
  const r = size / 2 - 11;
  const c = 2 * Math.PI * r;
  const off = c * (1 - Math.min(100, Math.max(0, value)) / 100);
  return `<div class="gauge-wrap">
    <svg class="gauge" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
      <defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="#22d3ee"/><stop offset="55%" stop-color="#818cf8"/><stop offset="100%" stop-color="#e879f9"/>
      </linearGradient></defs>
      <circle cx="${size/2}" cy="${size/2}" r="${r}" class="gauge-track"/>
      <circle cx="${size/2}" cy="${size/2}" r="${r}" class="gauge-fill" stroke="url(#${id})"
        stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${c.toFixed(1)}" data-off="${off.toFixed(1)}"
        transform="rotate(-90 ${size/2} ${size/2})"/>
    </svg>
    <div class="gauge-center"><div class="gauge-num"><span data-count="${value}">0</span><small>/100</small></div>
    <div class="gauge-sub">lead score</div></div></div>`;
}
function animateGauges() {
  requestAnimationFrame(() => {
    $$('.gauge-fill[data-off]').forEach(el => { el.style.strokeDashoffset = el.dataset.off; });
    $$('[data-count]').forEach(el => animateCount(el, Number(el.dataset.count) || 0));
  });
}

/* ---------------------------------------------------------------- overview */
function renderOverview(c) {
  const s = c.stats || {};
  const score = c.score || {};
  const tiles = [
    ['Pages analysed', s.pages, 'file', 'of ' + (s.links_discovered ?? '?') + ' links discovered'],
    ['Contact records', s.contacts, 'mail', (s.emails || 0) + ' emails · ' + (s.phones || 0) + ' phones'],
    ['Decision makers', s.people, 'user', 'founders & executives'],
    ['Partner references', s.partners, 'handshake', 'evidence-backed'],
    ['Client references', s.clients, 'users', 'evidence-backed'],
    ['Services', s.services, 'briefcase', 'products & offerings'],
  ].map(([label, val, icon, sub]) => `
    <div class="tile">${ic(icon, 'ic tile-icon')}
      <div class="tile-label">${label}</div>
      <div class="tile-value" data-count="${val || 0}">0</div>
      <div class="tile-sub">${esc(sub)}</div></div>`).join('');

  const kv = (label, value) => value ? `
    <div class="kv"><div class="kv-label">${label}</div><div class="kv-value">${value}</div></div>` : '';

  const socials = (c.socials || []).map(x =>
    `<a class="chip" href="${esc(x.url)}" target="_blank" rel="noopener">${ic('external')}${esc(x.platform)}</a>`).join('');
  const tech = (c.tech || []).map(t => `<span class="chip tech">${esc(t)}</span>`).join('');
  const services = (c.services || []).map(x =>
    `<span class="chip service" title="${esc(x.evidence || '')} · ${pct(x.confidence)}% confidence">${esc(x.name)}</span>`).join('');

  const dims = (score.dimensions || []).map(d => `
    <div class="dim-row"><span class="dim-code">${esc(d.code)}</span>
      <span class="dim-name">${esc(d.name)}</span>
      <span class="dim-bar"><i class="dim-fill" style="width:${d.pct || 0}%"></i></span>
      <span class="dim-score">${d.score}/${d.max}</span></div>`).join('');

  const pages = (c.pages || []).map((p, i) => `
    <tr><td class="mono" style="color:var(--dim)">${i + 1}</td>
      <td>${esc(p.title || '—')}</td>
      <td><span class="ptype-badge t-${esc(p.page_type)}">${esc(p.page_type)}</span></td>
      <td class="mono">${p.words ?? 0}</td>
      <td><a class="src-link" href="${esc(sourceHref(c, p.url))}" target="_blank" rel="noopener">${esc(shortUrl(p.url))}${ic('external')}</a></td></tr>`).join('');

  $('#panel-overview').innerHTML = `
    <div class="stat-grid">${tiles}</div>
    <div class="ov-grid">
      <div class="card profile-card">
        <h3 class="card-title">${ic('building')}Company profile</h3>
        <p class="profile-desc">${esc(c.description || 'No description was found on the crawled pages.')}</p>
        <div class="kv-grid">
          ${kv('Industry', esc(c.industry || 'Unclassified') + ` <span class="sub">· ${pct(c.industry_confidence)}% confidence</span>`)}
          ${kv('Headquarters', esc(c.address || '—'))}
          ${kv('Founded', esc(c.founded || '—'))}
          ${kv('Team size', c.employees ? esc(c.employees) + ' people' : '—')}
          ${kv('Website', `<a href="${esc(c.is_demo ? '/demo-site/' : c.url)}" target="_blank" rel="noopener">${esc(c.domain || c.url)}</a>`)}
          ${kv('ICP match', c.icp ? esc(c.icp) + (c.icp_match ? ` <span class="sub">· ${esc(c.icp_match)} match</span>` : '') : 'Not set')}
        </div>
        ${socials ? `<div class="chips-label">Social profiles</div><div class="chips">${socials}</div>` : ''}
        ${tech ? `<div class="chips-label">Technology fingerprint</div><div class="chips">${tech}</div>` : ''}
      </div>
      <div class="card score-card">
        <h3 class="card-title">${ic('target')}Lead score</h3>
        ${gaugeSVG(score.total || 0, 170)}
        <div class="grade-line"><span class="grade-pill ${gradeClass(score.grade)}">${esc(score.grade_label || '—')}</span></div>
        ${dims}
        <button class="btn-ghost sm" data-goto-tab="score">Full breakdown ${ic('arrow-right')}</button>
      </div>
    </div>
    <div class="ov-grid2">
      <div class="card services-card">
        <h3 class="card-title">${ic('briefcase')}Services &amp; products<span class="count">${(c.services || []).length}</span></h3>
        ${services ? `<div class="chips">${services}</div>` : '<p style="color:var(--muted);font-size:13.5px">No services were clearly identified on the crawled pages.</p>'}
        ${(c.addresses || []).length > 1 ? `<div class="chips-label">Locations found</div><div class="chips">${c.addresses.map(a => `<span class="chip" title="${pct(a.confidence)}% confidence">${ic('pin')}${esc(a.value)}</span>`).join('')}</div>` : ''}
      </div>
      <div class="card pages-card">
        <h3 class="card-title">${ic('file')}Pages analysed<span class="count">${(c.pages || []).length}</span></h3>
        <div class="table-wrap"><table class="data-table">
          <thead><tr><th>#</th><th>Page</th><th>Type</th><th>Words</th><th>Source</th></tr></thead>
          <tbody>${pages}</tbody></table></div>
      </div>
    </div>`;
  animateGauges();
}

/* ---------------------------------------------------------------- contacts */
function renderContacts(c) {
  const all = c.contacts || [];
  const emails = all.filter(x => x.kind === 'email');
  const phones = all.filter(x => x.kind === 'phone');
  $('#panel-contacts').innerHTML = `
    <div class="contacts-toolbar">
      <div class="seg" id="contact-seg">
        <button data-filter="all" class="${state.contactFilter === 'all' ? 'active' : ''}">All · ${all.length}</button>
        <button data-filter="email" class="${state.contactFilter === 'email' ? 'active' : ''}">Emails · ${emails.length}</button>
        <button data-filter="phone" class="${state.contactFilter === 'phone' ? 'active' : ''}">Phones · ${phones.length}</button>
      </div>
      <div class="search-box">${ic('search')}<input id="contact-search" placeholder="Filter contacts…" value="${esc(state.contactQuery)}"></div>
      <button class="btn-ghost sm" id="copy-emails">${ic('copy')}Copy all emails</button>
    </div>
    <div class="table-wrap"><table class="data-table">
      <thead><tr><th>Contact</th><th>Category</th><th>Confidence</th><th>Status</th><th>Source</th></tr></thead>
      <tbody id="contacts-tbody"></tbody></table></div>
    <div id="contacts-empty"></div>`;
  fillContacts(c);
}

function fillContacts(c) {
  const q = state.contactQuery.toLowerCase();
  const rows = (c.contacts || []).filter(x =>
    (state.contactFilter === 'all' || x.kind === state.contactFilter) &&
    (!q || x.value.toLowerCase().includes(q) || (x.label || '').toLowerCase().includes(q)));
  const tbody = $('#contacts-tbody');
  if (!tbody) return;
  tbody.innerHTML = rows.map(r => `
    <tr>
      <td><div class="contact-value">${ic(r.kind === 'email' ? 'mail' : 'phone')}
        <span class="mono">${esc(r.value)}</span>
        <button class="copy-btn" data-copy="${esc(r.value)}" title="Copy">${ic('copy')}</button></div></td>
      <td><span class="chip">${esc(r.label || '—')}</span></td>
      <td><div class="conf"><span class="meter"><i style="width:${pct(r.confidence)}%"></i></span><span class="conf-num">${pct(r.confidence)}%</span></div></td>
      <td><span class="badge b-${esc(r.status)}">${statusLabel(r.status)}</span></td>
      <td><a class="src-link" href="${esc(sourceHref(c, r.source_url))}" target="_blank" rel="noopener">${esc(shortUrl(r.source_url))}${ic('external')}</a>
        <span class="src-sub">${esc((r.extracted_at || '').replace('T', ' ').replace('Z', ' UTC'))}${r.validation && r.validation.note ? ' · ' + esc(r.validation.note) : ''}</span></td>
    </tr>`).join('');
  $('#contacts-empty').innerHTML = rows.length ? '' : `
    <div class="empty-state">${ic('mail')}<b>No contacts match</b>
    <p>${(c.contacts || []).length ? 'Try a different filter or search term.' : 'No public email addresses or phone numbers were found on the crawled pages. The site may hide contacts behind forms or JavaScript.'}</p></div>`;
}

/* ---------------------------------------------------------------- people */
function renderPeople(c) {
  const people = c.people || [];
  $('#panel-people').innerHTML = people.length ? `
    <div class="people-grid">${people.map(p => `
      <div class="card person-card">
        <div class="person-top">
          <div class="avatar ${gradClass(p.name)}">${esc(initials(p.name))}</div>
          <div><div class="person-name">${esc(p.name)}</div><div class="person-role">${esc(p.designation)}</div></div>
        </div>
        ${p.evidence ? `<div class="person-evidence">“${esc(p.evidence)}”</div>` : ''}
        <div class="person-foot">
          <span class="badge b-${esc(p.status)}">${statusLabel(p.status)}</span>
          <span class="conf-num">${pct(p.confidence)}%</span>
          <a class="src-link" href="${esc(sourceHref(c, p.source_url))}" target="_blank" rel="noopener">${esc(shortUrl(p.source_url))}${ic('external')}</a>
        </div>
      </div>`).join('')}</div>` : `
    <div class="empty-state">${ic('user')}<b>No decision makers identified</b>
    <p>No named founders, executives or directors were publicly listed on the crawled pages. Check the team / leadership pages manually.</p></div>`;
}

/* ---------------------------------------------------------------- relations */
function relCards(c, items, kind) {
  return items.map(p => `
    <div class="card rel-card">
      <div class="rel-top">
        <div class="rel-mark ${gradClass(p.entity)}">${esc(initials(p.entity))}</div>
        <div><div class="rel-name">${esc(p.entity)}</div><div class="rel-type">${esc(p.relationship_type)}</div></div>
      </div>
      ${p.evidence ? `<div class="rel-evidence">“${esc(p.evidence)}”</div>` : ''}
      <div class="rel-foot">
        <span class="badge b-${esc(p.status)}">${statusLabel(p.status)}</span>
        <span class="conf-num">${pct(p.confidence)}%</span>
        <a class="src-link" href="${esc(sourceHref(c, p.source_url))}" target="_blank" rel="noopener">${esc(shortUrl(p.source_url))}${ic('external')}</a>
      </div>
    </div>`).join('');
}
function renderRelations(c) {
  const partners = c.partners || [], clients = c.clients || [];
  const section = (title, icon, items, kind, empty) => `
    <div class="rel-section">
      <div class="rel-section-head">${ic(icon)}<h3>${title}</h3><span class="count">${items.length}</span></div>
      ${items.length ? `<div class="rel-grid">${relCards(c, items, kind)}</div>`
        : `<div class="empty-state">${ic(icon)}<b>No ${title.toLowerCase()} found</b><p>${empty}</p></div>`}
    </div>`;
  $('#panel-relations').innerHTML =
    section('Partners', 'handshake', partners, 'partner',
      'No partnership evidence was found. Relationships are only reported when the surrounding context supports them — ordinary mentions are not counted.') +
    section('Clients', 'users', clients, 'client',
      'No client or customer references were identified from public evidence on the crawled pages.');
}

/* ---------------------------------------------------------------- score */
function renderScore(c) {
  const score = c.score || {};
  const dims = (score.dimensions || []).map(d => `
    <div class="card dim-card">
      <div class="dim-card-head"><span class="dim-code">${esc(d.code)}</span><h3>${esc(d.name)}</h3>
        <span class="dim-card-score">${d.score}<small>/${d.max}</small></span></div>
      <span class="dim-bar"><i class="dim-fill" style="width:${d.pct || 0}%"></i></span>
      ${(d.items || []).map(it => `
        <div class="crit-row ${it.ok ? 'ok' : ''}">
          <span class="crit-check ${it.ok ? 'ok' : 'miss'}">${ic(it.ok ? 'check' : 'x')}</span>
          <span class="crit-label">${esc(it.label)}${it.detail ? `<span class="crit-detail">${esc(it.detail)}</span>` : ''}</span>
          <span class="crit-points">+${it.earned}/${it.max}</span>
        </div>`).join('')}
    </div>`).join('');

  const gaps = (score.gaps || []).map(g => `
    <div class="action-item">${ic('arrow-right')}<span>${esc(g)}</span></div>`).join('');

  $('#panel-score').innerHTML = `
    <div class="score-grid">
      <div class="card big-score-card">
        ${gaugeSVG(score.total || 0, 210)}
        <div class="grade-line" style="margin-top:14px"><span class="grade-pill ${gradeClass(score.grade)}">${esc(score.grade_label || '—')}</span></div>
        <div class="formula">${esc(score.formula || '')}<br>C contact · R relevance · I business info · D decision makers</div>
        <div class="icp-note">${c.icp
          ? `Target industry (ICP): <b>${esc(c.icp)}</b> — ${esc(c.icp_match || 'no')} match.`
          : 'No target industry selected — relevance is scored from how clearly the business is defined. Set an ICP on the analyzer for sharper scoring.'}</div>
      </div>
      <div class="dims-col">${dims}</div>
    </div>
    ${gaps ? `<div class="card actions-card"><h3 class="card-title">${ic('bolt')}Next best actions</h3>${gaps}</div>` : ''}`;
}

/* ---------------------------------------------------------------- report doc */
async function renderReportDoc(c) {
  $('#panel-report').innerHTML = `
    <div class="report-actions">
      <button class="btn-primary" data-export="xlsx">${ic('download')}Download Excel workbook</button>
      <button class="btn-ghost" data-export="csv">${ic('download')}CSV</button>
      <button class="btn-ghost" data-export="json">${ic('download')}JSON</button>
      <button class="btn-ghost" data-export="md">${ic('download')}Markdown report</button>
      <button class="btn-ghost" id="copy-report">${ic('copy')}Copy report text</button>
    </div>
    <div class="card prose-card"><div class="prose" id="prose-body"><p style="color:var(--muted)">Generating report…</p></div></div>`;
  try {
    const r = await api('/reports/' + c.id);
    state.reportMarkdown = r.markdown || '';
    $('#prose-body').innerHTML = mdToHtml(r.markdown || '');
  } catch (err) {
    $('#prose-body').innerHTML = `<p style="color:var(--red)">${esc(err.message)}</p>`;
  }
}

/* tiny markdown renderer (headings, lists, checkboxes, tables, bold, code, links) */
function mdInline(s) {
  return esc(s)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}
function mdTable(rows) {
  const parse = r => r.split('|').slice(1, -1).map(c => c.trim());
  const head = parse(rows[0]);
  const body = rows.slice(2).map(parse);
  return `<div class="md-table-wrap"><table><thead><tr>${head.map(h => `<th>${mdInline(h)}</th>`).join('')}</tr></thead>
    <tbody>${body.map(r => `<tr>${r.map(c => `<td>${mdInline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function mdToHtml(md) {
  const lines = String(md).split('\n');
  let html = '', table = [], list = false;
  const closeList = () => { if (list) { html += '</ul>'; list = false; } };
  const flushTable = () => { if (table.length) { html += mdTable(table); table = []; } };
  for (const raw of lines) {
    const line = raw.trimEnd();
    if (/^\|/.test(line)) { closeList(); table.push(line); continue; }
    flushTable();
    if (/^### /.test(line)) { closeList(); html += `<h3>${mdInline(line.slice(4))}</h3>`; }
    else if (/^## /.test(line)) { closeList(); html += `<h2>${mdInline(line.slice(3))}</h2>`; }
    else if (/^# /.test(line)) { closeList(); html += `<h1>${mdInline(line.slice(2))}</h1>`; }
    else if (/^---+$/.test(line)) { closeList(); html += '<hr>'; }
    else if (/^- \[x\] /i.test(line)) { closeList(); html += `<ul><li class="md-check ok">${ic('check')}<span>${mdInline(line.slice(6))}</span></li></ul>`; }
    else if (/^- \[ \] /.test(line)) { closeList(); html += `<ul><li class="md-check miss">${ic('x')}<span>${mdInline(line.slice(6))}</span></li></ul>`; }
    else if (/^- /.test(line)) { if (!list) { html += '<ul>'; list = true; } html += `<li>${mdInline(line.slice(2))}</li>`; }
    else if (line.trim() === '') { closeList(); }
    else { closeList(); html += `<p>${mdInline(line)}</p>`; }
  }
  flushTable(); closeList();
  return html;
}

/* ---------------------------------------------------------------- history */
async function loadHistory() {
  try {
    const r = await api('/history');
    const items = r.companies || [];
    $('#history-list').innerHTML = items.length ? items.map(x => `
      <div class="card hist-row">
        <div class="hist-monogram ${gradClass(x.name)}">${esc(initials(x.name))}</div>
        <div class="hist-main">
          <div class="hist-name">${esc(x.name)}${x.is_demo ? '<span class="chip demo-chip">DEMO</span>' : ''}</div>
          <div class="hist-meta"><span>${esc(x.domain || '')}</span><span>·</span><span>${esc(x.industry || '')}</span><span>·</span><span>${timeAgo(x.created_at)}</span></div>
        </div>
        <div class="hist-stats">${(x.stats || {}).pages ?? 0}p · ${(x.stats || {}).contacts ?? 0}c · ${(x.stats || {}).people ?? 0}dm · ${(x.stats || {}).partners ?? 0}pt</div>
        <span class="score-pill ${gradeClass(x.grade)}" style="color:${gradeColor(x.grade)}">${x.score ?? 0}</span>
        <div class="hist-actions">
          <button class="btn-ghost sm" data-open="${x.id}">${ic('eye')}Open</button>
          <button class="iconbtn danger" data-delete="${x.id}" title="Delete">${ic('trash')}</button>
        </div>
      </div>`).join('') : `
      <div class="empty-state">${ic('history')}<b>No analyses yet</b>
      <p>Run your first website analysis — every report is stored here automatically.</p></div>`;
  } catch (err) { toast(err.message, 'err'); }
}

async function loadRecent() {
  try {
    const r = await api('/history');
    const items = (r.companies || []).slice(0, 4);
    $('#recent-chips').innerHTML = items.length
      ? '<span style="font-size:11px;color:var(--dim);font-weight:700;letter-spacing:.12em;align-self:center">RECENT</span>' +
        items.map(x => `<button class="recent-chip" data-open="${x.id}">
          <span class="score-dot" style="background:${gradeColor(x.grade)}"></span>${esc(x.name)} · ${x.score ?? 0}</button>`).join('')
      : '';
  } catch (_) {}
}

/* ---------------------------------------------------------------- bulk */
async function runBulk() {
  const raw = $('#bulk-urls').value;
  const urls = raw.split(/\n+/).map(s => s.trim()).filter(Boolean).slice(0, 8);
  if (!urls.length) { toast('Paste at least one URL (one per line)', 'err'); return; }
  try {
    const r = await api('/bulk', { method: 'POST', body: JSON.stringify({ urls, options: collectOptions() }) });
    state.bulkGroupId = r.group_id;
    $('#bulk-sub').textContent = `Analysing ${r.jobs.length} websites sequentially…`;
    $('#bulk-list').innerHTML = r.jobs.map(j => `
      <div class="card bulk-row" data-job="${j.job_id}">
        ${ic('globe')}<span class="mono">${esc(j.url)}</span>
        <span class="bulk-status queued">Queued</span></div>`).join('');
    setView('bulk');
    pollBulk();
    state.bulkTimer = setInterval(pollBulk, 1100);
  } catch (err) { toast(err.message, 'err'); }
}

async function pollBulk() {
  if (!state.bulkGroupId) return;
  let g;
  try { g = await api('/bulk/' + state.bulkGroupId); } catch (_) { return; }
  const done = g.jobs.filter(j => j.status === 'completed' || j.status === 'failed').length;
  $('#bulk-progress').style.width = Math.round(done / Math.max(1, g.jobs.length) * 100) + '%';
  $('#bulk-sub').textContent = g.status === 'completed'
    ? `Finished — ${g.jobs.filter(j => j.status === 'completed').length}/${g.jobs.length} succeeded.`
    : `Analysing ${g.jobs.length} websites sequentially… (${done}/${g.jobs.length} done)`;
  for (const j of g.jobs) {
    const row = $(`.bulk-row[data-job="${j.id}"]`);
    if (!row) continue;
    const st = row.querySelector('.bulk-status');
    st.className = 'bulk-status ' + j.status;
    st.textContent = j.status === 'processing' ? `Running ${j.pct || 0}%` : j.status[0].toUpperCase() + j.status.slice(1);
    let btn = row.querySelector('[data-open]');
    if (j.status === 'completed' && j.company_id && !btn) {
      row.insertAdjacentHTML('beforeend', `<button class="btn-ghost sm" data-open="${j.company_id}">${ic('eye')}Report</button>`);
    }
    if (j.status === 'failed' && !row.querySelector('.bulk-err')) {
      row.insertAdjacentHTML('beforeend', `<span class="bulk-err" style="color:var(--red);font-size:12px;max-width:260px">${esc(j.error || 'failed')}</span>`);
    }
  }
  if (g.status === 'completed') { clearInterval(state.bulkTimer); state.bulkTimer = null; loadRecent(); }
}

/* ---------------------------------------------------------------- exports */
async function doExport(fmt) {
  const c = state.company;
  if (!c || !c.id) { toast('Open a report first', 'err'); return; }
  const url = `${API}/export/${c.id}?format=${fmt}`;
  try {
    const res = await fetch(url);
    if (!res.ok) throw new Error('Export failed');
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    const ext = { csv: 'csv', xlsx: 'xlsx', json: 'json', md: 'md' }[fmt] || 'txt';
    a.download = `web-intelligence-${(c.domain || 'company').replace(/[^a-z0-9]+/gi, '-')}-report.${ext}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    toast('Export downloaded', 'ok');
  } catch (err) {
    window.open(url, '_blank');
    toast('Opened export in a new tab', 'ok');
  }
}

async function copyText(text, okMsg = 'Copied to clipboard') {
  try {
    await navigator.clipboard.writeText(text);
    toast(okMsg, 'ok');
  } catch (_) {
    const ta = document.createElement('textarea');
    ta.value = text; document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); toast(okMsg, 'ok'); }
    catch (e) { toast('Copy failed — select the text manually', 'err'); }
    ta.remove();
  }
}

/* ---------------------------------------------------------------- events */
function bind() {
  $('#analyze-form').addEventListener('submit', submitAnalyze);
  $('#demo-btn').addEventListener('click', runDemo);
  $('#retry-demo-btn').addEventListener('click', runDemo);
  $('#back-home-btn').addEventListener('click', () => setView('home'));
  $('#back-btn').addEventListener('click', () => setView('home'));
  $('#bulk-back-btn').addEventListener('click', () => setView('home'));
  $('#bulk-toggle').addEventListener('click', () => {
    const p = $('#bulk-panel');
    p.hidden = !p.hidden;
    if (!p.hidden) $('#bulk-urls').focus();
  });
  $('#bulk-run').addEventListener('click', runBulk);
  $('#bulk-file').addEventListener('change', async e => {
    const f = e.target.files[0];
    if (!f) return;
    const text = await f.text();
    const urls = text.split(/\r?\n/)
      .map(l => l.split(/[,;\t]/)[0].trim().replace(/^["']|["']$/g, ''))
      .filter(u => u && !/^url/i.test(u) && /[a-z]/i.test(u));
    $('#bulk-urls').value = urls.slice(0, 8).join('\n');
    toast(`Loaded ${Math.min(urls.length, 8)} URLs from ${f.name}`, 'ok');
    e.target.value = '';
  });
  $('#how-link').addEventListener('click', () => {
    setView('home');
    setTimeout(() => $('#how').scrollIntoView({ behavior: 'smooth' }), 60);
  });
  $$('.navbtn[data-view]').forEach(b => b.addEventListener('click', () => {
    if (b.dataset.view === 'history') loadHistory();
    setView(b.dataset.view);
  }));
  $('#tabs').addEventListener('click', e => {
    const t = e.target.closest('.tab');
    if (t) switchTab(t.dataset.tab);
  });

  document.addEventListener('click', async e => {
    const copy = e.target.closest('[data-copy]');
    if (copy) { copyText(copy.dataset.copy); return; }
    const open = e.target.closest('[data-open]');
    if (open) { loadCompany(Number(open.dataset.open)); return; }
    const del = e.target.closest('[data-delete]');
    if (del) {
      if (!confirm('Delete this analysis and all its records?')) return;
      try { await api('/companies/' + del.dataset.delete, { method: 'DELETE' }); toast('Deleted', 'ok'); loadHistory(); loadRecent(); }
      catch (err) { toast(err.message, 'err'); }
      return;
    }
    const exp = e.target.closest('[data-export]');
    if (exp) { doExport(exp.dataset.export); return; }
    const goto = e.target.closest('[data-goto-tab]');
    if (goto) { switchTab(goto.dataset.gotoTab); return; }
    const seg = e.target.closest('#contact-seg button');
    if (seg && state.company) {
      state.contactFilter = seg.dataset.filter;
      $$('#contact-seg button').forEach(b => b.classList.toggle('active', b === seg));
      fillContacts(state.company);
      return;
    }
    if (e.target.closest('#copy-emails') && state.company) {
      const emails = (state.company.contacts || []).filter(x => x.kind === 'email').map(x => x.value);
      if (emails.length) copyText(emails.join('\n'), `Copied ${emails.length} emails`);
      else toast('No emails to copy', 'err');
      return;
    }
    if (e.target.closest('#copy-report')) {
      if (state.reportMarkdown) copyText(state.reportMarkdown, 'Report copied as Markdown');
      return;
    }
  });

  document.addEventListener('input', e => {
    if (e.target.id === 'contact-search' && state.company) {
      state.contactQuery = e.target.value;
      fillContacts(state.company);
    }
  });

  document.addEventListener('keydown', e => {
    if (e.key === '/' && state.view === 'home' && document.activeElement !== $('#url-input')) {
      e.preventDefault(); $('#url-input').focus();
    }
    if (e.key === 'Escape' && state.view === 'report') setView('home');
  });
}

/* ---------------------------------------------------------------- init */
async function health() {
  const chip = $('#engine-chip');
  try {
    const h = await api('/health');
    $('#engine-status').textContent = 'Engine online';
    chip.classList.remove('offline');
    chip.title = `${h.stats.companies} companies · ${h.stats.contacts} contacts stored`;
  } catch (_) {
    $('#engine-status').textContent = 'Server offline';
    chip.classList.add('offline');
    chip.title = 'Start the server: python3 app.py';
  }
}

function init() {
  bind();
  health();
  loadRecent();
  if (location.protocol === 'file:') {
    toast('Open via the server: python3 app.py → http://localhost:8000', 'err');
  }
}
document.addEventListener('DOMContentLoaded', init);
})();
