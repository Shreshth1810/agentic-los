// Corporate Credit Origination — front end (Alpine.js) for the agentic LOS (API: /api/flow).
// Strings use typographic quotes (’): a straight apostrophe inside a single-quoted JS string breaks the page.

const ICONS = {
  pipeline: '<path d="M3 4h18M3 12h18M3 20h18"/><circle cx="7" cy="4" r="1.6"/><circle cx="14" cy="12" r="1.6"/><circle cx="10" cy="20" r="1.6"/>',
  queue: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9h10M7 13h10M7 17h6"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  bell: '<path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8"/><path d="M10 21h4"/>',
  logout: '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h11"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>',
  download: '<path d="M12 4v12M7 11l5 5 5-5M4 20h16"/>',
  doc: '<path d="M6 2h9l5 5v15H6z"/><path d="M14 2v6h6M9 13h7M9 17h7"/>',
  shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
  check: '<path d="m5 12 5 5 9-10"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  alert: '<path d="M12 3 2 21h20z"/><path d="M12 10v5M12 18h.01"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  spark: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.9-3.5M4 4v4h4M4 13a8 8 0 0 0 14.9 3.5M20 20v-4h-4"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  back: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  dot: '<circle cx="12" cy="12" r="4"/>',
  chat: '<path d="M4 5h16v11H9l-5 4z"/>',
  chev: '<path d="m9 6 6 6-6 6"/>',
  more: '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
  reset: '<path d="M4 12a8 8 0 1 0 3-6.2M4 4v4h4"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  network: '<circle cx="12" cy="12" r="2.5"/><circle cx="5" cy="5" r="2"/><circle cx="19" cy="5" r="2"/><circle cx="5" cy="19" r="2"/><circle cx="19" cy="19" r="2"/><path d="m6.5 6.5 3.6 3.6M17.5 6.5l-3.6 3.6M6.5 17.5l3.6-3.6M17.5 17.5l-3.6-3.6"/>',
};
// The Connections picture (knowledge graph around a borrower) as SVG markup: Alpine cannot loop inside <svg>.
function graphSvg(p) {
  // the relationship map (round 8): named boxes in columns, each line saying how two parties are connected
  if (!p || !(p.nodes || []).length) return '';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));
  const W = 170, H = 34, CW = 240;
  const half = n => (n && n.center ? CW : W) / 2;
  const at = {}; p.nodes.forEach(n => { at[n.x + ',' + n.y] = n; });
  const heads = (p.columns || []).map(c => '<text class="kg-col" x="' + c.x + '" y="20" text-anchor="middle">' + esc(c.title) + '</text>').join('');
  const lines = (p.lines || []).map(l => {
    const dir = l.x2 >= l.x1 ? 1 : -1;
    const x1 = l.x1 + dir * half(at[l.x1 + ',' + l.y1]), x2 = l.x2 - dir * half(at[l.x2 + ',' + l.y2]), mx = (x1 + x2) / 2;
    const d = 'M' + x1 + ',' + l.y1 + ' C' + mx + ',' + l.y1 + ' ' + mx + ',' + l.y2 + ' ' + x2 + ',' + l.y2;
    return '<g class="kg-e' + (l.stress ? ' kg-e-stress' : '') + (l.demo ? ' kg-demo' : '') + '"><title>' + esc(l.label) + '</title><path d="' + d + '"/></g>';
  }).join('');
  const nodes = p.nodes.map(n => {
    const w = n.center ? CW : W, h = n.center ? 40 : H;
    const cls = 'kg-b kg-' + esc(n.kind) + (n.stress ? ' kg-stress' : '') + (n.official ? ' kg-official' : '') + (n.center ? ' kg-center' : '') + (n.demo ? ' kg-demo' : '');
    const tip = n.full + (n.relation ? ' — ' + n.relation : '') + (n.status ? ' — ' + n.status : '') + (n.official ? ' — ' + n.official : '');
    const tag = n.stress ? n.status : n.official ? 'bank official' : '';
    const sub = n.center ? 'the borrower' : n.relation;
    return '<g class="' + cls + '"><title>' + esc(tip) + '</title><rect x="' + (n.x - w / 2) + '" y="' + (n.y - h / 2) + '" width="' + w + '" height="' + h + '" rx="6"/>' +
      '<text x="' + n.x + '" y="' + (n.y - (sub ? 2 : -4)) + '" text-anchor="middle">' + esc(n.label) + '</text>' +
      (sub ? '<text class="kg-sub" x="' + n.x + '" y="' + (n.y + 11) + '" text-anchor="middle">' + esc(sub) + '</text>' : '') +
      (tag ? '<text class="kg-flag" x="' + (n.x + w / 2 - 4) + '" y="' + (n.y - h / 2 - 3) + '" text-anchor="end">' + esc(tag) + '</text>' : '') + '</g>';
  }).join('');
  return '<svg class="kg-pic" viewBox="0 0 ' + (p.width || 900) + ' ' + (p.height || 300) + '" role="img" aria-label="Who the borrower is connected to">' + heads + lines + nodes + '</svg>' +
    (p.hidden ? '<div class="muted sm">' + p.hidden + ' more connection(s) not drawn — see the table below</div>' : '');
}

function icon(name, size) {
  const s = size || 16;
  return '<svg class="ic" width="' + s + '" height="' + s + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + (ICONS[name] || '') + '</svg>';
}

function flowApp() {
  return {
    icon,
    dir: { users: [], stages: [], product_name: 'Corporate Credit Origination', environment: '' },
    session: null,
    page: 'pipeline',            // pipeline | case | analytics
    queueTab: 'mine',
    sel: {},                  // proposals ticked on the queue for deletion
    dataGroup: '',            // Borrower data: the section shown ('' = all)
    q: { mine: [], all: [], kpis: null },
    filter: { stage: '', sla: '', text: '', archived: false },
    qf: { text: '', to: '' },
    qa: {},
    search: '',
    borrowers: [],
    nc: { open: false, mode: 'borrower', entity_id: '', bsector: '', search: '', listOpen: false, hi: 0, product: 'working_capital', amount_cr: '',
          tenor_months: 12, purpose: '', name: '', cin: '', pan: '', sector: 'manufacturing' },
    c: null,
    tab: 'overview',
    loading: false,
    searchOpen: false,
    listScroll: 0,
    timeline: [],
    showTimeline: false,
    report: null,
    bt: null,
    btPoll: null,
    busy: false,
    msg: '',
    chatOpen: false,          // the Copilot panel: closed until opened, or until Copilot needs an answer
    askSeen: {},              // Copilot questions already opened for (so a closed panel is not reopened for them)
    help: { intro: '', msgs: [], text: '', busy: false, sugg: [] },   // Copilot as the help guide off a proposal
    clearedAt: {},            // Clear chat: per proposal, how many messages this officer has cleared from view
    tour: { on: false, steps: [], i: 0, spot: '', cardPos: '' },   // the one-minute tour
    tourOffer: false,         // the first-time "Take a tour?" note (shown once per officer)
    navOpen: { sections: true, actions: false },   // the side menu's groups for an open proposal (remembered)
    chatText: '',
    chatBusy: false,
    expandedMsg: {},
    edit: null,
    evidence: null,
    dlg: { open: false, title: '', text: '', value: '', required: false, ok: 'OK', resolve: null, input: true },
    toast: null,
    blkAll: false,            // the action bar: all blockers shown (otherwise the first three)
    askMore: false,           // Copilot's request box: the full text (otherwise two lines)
    srcShowAll: false,        // Data Sources: every source (otherwise only those that need the officer)
    dropOn: false,            // Data Sources: documents being dragged over the card
    poll: null,
    srcPoll: null,
    anaPoll: null,
    offline: false,           // a poll could not reach the server: "Reconnecting…" is shown while it retries
    netFails: 0,
    camWatch: {},             // proposals whose CAM is being written (case id → borrower), watched after you leave them
    camWatchPoll: null,
    camSeen: {},              // proposals whose "CAM ready" this officer already saw on screen (not new in the bell)
    timelineState: '',        // the activity log: '' | 'loading' | 'error'
    srcView: null,
    fsRows: [['revenue_operating', 'Revenue from operations'], ['other_income', 'Other income'], ['ebitda', 'EBITDA (incl. other income)'],
             ['finance_cost', 'Finance cost'], ['depreciation', 'Depreciation'], ['pbt', 'Profit before tax'], ['pat', 'Profit after tax'],
             ['total_assets', 'Total assets'], ['total_equity', 'Net worth'], ['total_debt', 'Borrowings'], ['current_assets', 'Current assets'],
             ['current_liabilities', 'Current liabilities'], ['inventory', 'Inventories'], ['trade_receivables', 'Trade receivables'],
             ['trade_payables', 'Trade payables'], ['ocf', 'Cash from operations'], ['capex', 'Capital expenditure']],
    expanded: {},
    menuOpen: false,
    bellOpen: false,
    cursor: { missing: -1, skipped: -1 },
    sectors: ['manufacturing', 'infrastructure', 'pharma', 'logistics', 'it_services', 'real_estate', 'nbfc',
              'trading', 'hospitality', 'healthcare', 'energy'],

    async init() {
      try { const qs = JSON.parse(localStorage.getItem('flow.queue') || 'null'); if (qs) { this.queueTab = qs.queueTab || 'mine'; Object.assign(this.filter, qs.filter || {}); } } catch (e) {}
      const saveQ = () => { try { localStorage.setItem('flow.queue', JSON.stringify({ queueTab: this.queueTab, filter: this.filter })); } catch (e) {} };
      this.$watch('filter', saveQ); this.$watch('queueTab', saveQ);
      this.$watch('tab', () => this.rememberTab());
      try { this.navOpen = Object.assign(this.navOpen, JSON.parse(localStorage.getItem('flow.nav') || '{}')); } catch (e) {}
      this.dir = await this.get('/api/flow/directory');
      document.title = this.dir.product_name;
      try {
        const saved = JSON.parse(localStorage.getItem('flow.session') || 'null');
        if (saved && saved.token) { this.session = saved; await this.loadQueue(); }
      } catch (e) { this.session = null; }
      if (this.session) await this.route();
      window.addEventListener('hashchange', () => this.route());
      window.addEventListener('resize', () => this.tour.on && this.tourPlace());
      this.maybeOfferTour();
    },

    async route() {
      if (!this.session) return;
      this.searchOpen = false; this.bellOpen = false; this.menuOpen = false;
      const m = location.hash.match(/^#case\/(.+)$/);
      if (m) { if (!this.c || this.c.case_id !== m[1] || this.page !== 'case') await this.open(m[1]); }
      else if (location.hash === '#analytics') await this.openReport();
      else if (location.hash === '#backtest' && this.dir.features?.backtest) await this.openBacktest();
      else { this.page = 'pipeline'; this.c = null; this.stopPoll(); await this.loadQueue(); }
    },

    // ── http ───────────────────────────────────────────────────────────────
    headers() { return this.session ? { 'X-Flow-Session': this.session.token } : {}; },
    async req(method, url, body, isForm, quiet) {
      const opts = { method, headers: this.headers() };
      if (body !== undefined) {
        if (isForm) opts.body = body;
        else { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
      }
      let r;
      try { r = await fetch(url, opts); }
      catch (err) {
        // the server could not be reached at all (network down, server restarting): no status
        const e = new Error('Can’t reach the server — check your connection and try again');
        if (!quiet) this.notify(e.message, 'error');
        throw e;
      }
      const data = await r.json().catch(() => ({}));
      if (r.status === 403 && /Sign in/.test(data.detail || '')) { this.signOut(); }
      if (!r.ok) {
        const e = new Error(data.detail || ('Request failed (' + r.status + ')')); e.status = r.status;
        if (!quiet) this.notify(e.message, 'error');
        throw e;
      }
      return data;
    },
    get(url) { return this.req('GET', url); },
    getQuiet(url) { return this.req('GET', url, undefined, false, true); },   // for polling: failures are handled by pollSafe
    // one poll tick: a blip (network, server restart, 5xx) keeps the poll going and shows "reconnecting";
    // a real refusal (4xx, e.g. the proposal was deleted) stops it with the reason
    async pollSafe(fn, stop) {
      try { await fn(); this.netOk(); }
      catch (e) {
        if (e.status && e.status < 500 && ![408, 429].includes(e.status)) { stop(); this.notify(e.message, 'error'); }
        else this.netFail();
      }
    },
    netFail() { this.netFails++; if (this.netFails >= 2) this.offline = true; },   // one missed tick is not shown
    netOk() {
      if (this.offline) this.notify('Reconnected — progress is up to date', 'ok');
      this.offline = false; this.netFails = 0;
    },
    post(url, body) { return this.req('POST', url, body === undefined ? {} : body); },
    put(url, body) { return this.req('PUT', url, body); },
    cp(path) { return '/api/flow/cases/' + this.c.case_id + path; },
    link(path) { return this.cp(path) + (path.includes('?') ? '&' : '?') + 'session=' + encodeURIComponent(this.session.token); },
    notify(text, kind, action) {
      this.toast = { text, kind: kind || 'ok', action: action || null };
      clearTimeout(this._t); this._t = setTimeout(() => { this.toast = null; }, action ? 9000 : kind === 'error' ? 7000 : 3500);
    },

    // ── sign-in ────────────────────────────────────────────────────────────
    async signIn(u) {
      this.session = await this.post('/api/flow/session', { user_id: u.id });
      try { localStorage.setItem('flow.session', JSON.stringify(this.session)); } catch (e) {}
      await this.loadQueue();
      await this.route();
      this.maybeOfferTour();
    },
    signOut() {
      this.help = { intro: '', msgs: [], text: '', busy: false, sugg: [] }; this.chatOpen = false; this.askSeen = {}; this.clearedAt = {};
      this.session = null; this.c = null; this.stopPoll(); this.menuOpen = false; this.tourOffer = false; this.tour.on = false; this._seen = undefined;
      this.camWatch = {}; this.camSeen = {}; this.offline = false; this.netFails = 0;
      try { localStorage.removeItem('flow.session'); } catch (e) {}
    },
    role() { return this.session ? this.session.user.role : ''; },
    myStage() { return this.session ? this.session.user.stage : ''; },
    initials(name) { return (name || '').split(' ').map(w => w[0]).join('').slice(0, 2); },

    // ── formatting ─────────────────────────────────────────────────────────
    cr(v) {
      if (v === null || v === undefined || v === '' || isNaN(Number(v))) return '—';
      const n = Number(v);
      const d = Math.abs(n) >= 1000 || Number.isInteger(n) ? 0 : 2;
      return '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: d }) + ' Cr';
    },
    fmt(type, v) {
      if (v === null || v === undefined || v === '') return '—';
      if (type === 'amount') return this.cr(v);
      if (type === 'ratio' && !isNaN(Number(v))) return Number(v).toFixed(2) + 'x';
      return String(v);
    },
    product(p) { return { working_capital: 'Working Capital', term_loan: 'Term Loan', project_finance: 'Project Finance' }[p] || String(p || '').replace('_', ' '); },
    dur(s) {
      if (s === null || s === undefined) return '—';
      if (s < 60) return Math.round(s) + 's';
      if (s < 3600) return Math.floor(s / 60) + 'm ' + String(Math.round(s % 60)).padStart(2, '0') + 's';
      if (s < 86400) return Math.floor(s / 3600) + 'h ' + String(Math.floor((s % 3600) / 60)).padStart(2, '0') + 'm';
      return Math.floor(s / 86400) + 'd ' + Math.floor((s % 86400) / 3600) + 'h';
    },
    hours(h) { return this.dur((h || 0) * 3600); },
    eta(s) {
      if (s === null || s === undefined) return 'Estimating time remaining';
      return s < 60 ? 'About ' + Math.max(5, Math.round(s / 5) * 5) + 's remaining' : 'About ' + Math.round(s / 60) + ' min remaining';
    },
    date(s) { return s ? String(s).replace('T', ' ').slice(0, 16) : '—'; },
    grade(r) {
      const g = String(r || '').split(' ')[0].toUpperCase();
      if (!g) return '';
      return /^(AAA|AA|A)/.test(g) ? 'g-high' : /^(BBB|BB)/.test(g) ? 'g-mid' : 'g-low';
    },
    slaLabel(s) { return { ok: 'Within SLA', amber: 'Approaching SLA', breach: 'SLA breached', closed: 'Closed' }[s] || s; },

    // ── pipeline ───────────────────────────────────────────────────────────
    async loadQueue() {
      this.q = await this.get('/api/flow/queue');
      if (this.role() === 'rm' && !this.borrowers.length) this.borrowers = await this.get('/api/flow/borrowers');
    },
    goPipeline() {
      location.hash = ''; this.page = 'pipeline'; this.c = null; this.stopPoll();
      this.loadQueue().then(() => this.$nextTick(() => window.scrollTo({ top: this.listScroll || 0 })));
    },
    searchHits() {
      const t = this.search.trim().toLowerCase();
      if (t.length < 2) return [];
      return (this.q.all || []).filter(r => (r.borrower_name + ' ' + (r.cin || '') + ' ' + r.case_id).toLowerCase().includes(t)).slice(0, 7);
    },
    closedAt(r) {
      const st = r.stage_short || r.stage_label || '';
      return { disbursed: 'Disbursed', rejected: 'Declined at ' + st, withdrawn: 'Withdrawn at ' + st }[r.status] || st;
    },
    shortDate(s) {
      if (!s) return '';
      const d = new Date(s); if (isNaN(d)) return String(s).slice(0, 10);
      return d.getDate() + ' ' + ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getMonth()];
    },
    rows() {
      const src = this.queueTab === 'mine' ? this.q.mine : this.q.all;
      const t = (this.filter.text || this.search || '').toLowerCase();
      return (src || []).filter(r => (!this.filter.stage || r.stage === this.filter.stage)
        && (!this.filter.sla || r.sla_state === this.filter.sla)
        && (this.filter.archived || !r.archived)
        && (!t || (r.borrower_name + ' ' + (r.cin || '') + ' ' + r.case_id).toLowerCase().includes(t)));
    },
    // ── queue housekeeping: delete several proposals at once ──
    picked() { const ids = new Set(this.rows().filter(r => r.deletable).map(r => r.case_id)); return Object.keys(this.sel).filter(id => this.sel[id] && ids.has(id)); },
    allPicked() { const d = this.rows().filter(r => r.deletable); return d.length > 0 && d.every(r => this.sel[r.case_id]); },
    pickAll(on) { const s = {}; if (on) this.rows().filter(r => r.deletable).forEach(r => { s[r.case_id] = true; }); this.sel = s; },
    async deleteSelected() {
      const ids = this.picked();
      if (!ids.length) return;
      const names = this.rows().filter(r => ids.includes(r.case_id)).map(r => r.case_id + ' · ' + r.borrower_name);
      const ok = await this.confirm('Delete ' + ids.length + ' proposal' + (ids.length > 1 ? 's' : '') + '?',
        names.slice(0, 8).join('\n') + (names.length > 8 ? '\n… and ' + (names.length - 8) + ' more' : '') +
        '\n\nEach proposal and its audit trail are removed permanently (demo housekeeping). This cannot be undone.', 'Delete');
      if (!ok) return;
      this.busy = true;
      try {
        const r = await this.post('/api/flow/cases/delete', { case_ids: ids });
        this.sel = {}; this.borrowers = [];
        this.notify(r.deleted.length + ' deleted' + (r.kept.length ? ' · kept ' + r.kept.map(k => k.case_id + ' (' + k.reason + ')').join('; ') : ''), r.kept.length ? 'error' : 'ok');
        await this.loadQueue();
      } finally { this.busy = false; }
    },
    stageMax() { return Math.max(1, ...((this.q.kpis && this.q.kpis.by_stage) || []).map(s => s.exposure_cr)); },
    filteredBorrowers() {
      const q = this.nc.search.toLowerCase();
      return this.borrowers.filter(b => !q || (b.company_name + ' ' + b.entity_id + ' ' + (b.cin || '')).toLowerCase().includes(q)).slice(0, 40);
    },
    borrowerSectors() { return [...new Set(this.borrowers.map(b => b.sector))].sort(); },
    sectorBorrowers() { return this.borrowers.filter(b => !this.nc.bsector || b.sector === this.nc.bsector).slice().sort((x, y) => x.company_name.localeCompare(y.company_name)); },
    sectorLabel(s) { const t = String(s || '').replace(/_/g, ' '); return ({ nbfc: 'NBFC', it_services: 'IT services' })[s] || t.charAt(0).toUpperCase() + t.slice(1); },
    pickedBorrower() { return this.borrowers.find(b => b.entity_id === this.nc.entity_id) || null; },
    pickById(id) { const b = this.borrowers.find(x => x.entity_id === id); if (b) this.pickBorrower(b); },
    // the borrower search (name or CIN, as you type): within the chosen sector, best matches first
    bsHits() {
      const q = this.nc.search.trim().toLowerCase();
      const all = this.sectorBorrowers();
      if (!q) return all.slice(0, 50);
      const hay = b => (b.company_name + ' ' + (b.cin || '') + ' ' + (b.pan || '') + ' ' + b.entity_id).toLowerCase();
      const starts = b => b.company_name.toLowerCase().startsWith(q) || (b.cin || '').toLowerCase().startsWith(q);
      const hits = all.filter(b => hay(b).includes(q));
      return hits.filter(starts).concat(hits.filter(b => !starts(b))).slice(0, 50);
    },
    bsTyped() {
      this.nc.listOpen = true; this.nc.hi = 0;
      const p = this.pickedBorrower();
      if (p && this.nc.search !== p.company_name) this.nc.entity_id = '';   // typing again drops the earlier choice
    },
    bsMove(d) {
      const n = this.bsHits().length; if (!n) return;
      this.nc.listOpen = true; this.nc.hi = (this.nc.hi + d + n) % n;
      this.$nextTick(() => { const el = document.querySelector('.bs-list li.hi'); if (el) el.scrollIntoView({ block: 'nearest' }); });
    },
    bsEnter() { const b = this.bsHits()[this.nc.hi]; if (this.nc.listOpen && b) this.bsPick(b); },
    bsPick(b) {
      this.nc.listOpen = false;
      if (b.open_case) {                                   // already has a proposal in progress: open that instead
        this.nc.open = false; location.hash = 'case/' + b.open_case; return;
      }
      this.nc.search = b.company_name; this.pickBorrower(b);
    },
    pickBorrower(b) {
      this.nc.entity_id = b.entity_id;
      this.nc.product = b.facility.product || 'working_capital';
      this.nc.amount_cr = b.facility.amount_cr || '';
      this.nc.tenor_months = b.facility.tenor_months || 12;
      this.nc.purpose = b.facility.purpose || '';
    },
    async createCase() {
      const facility = { product: this.nc.product, amount_cr: Number(this.nc.amount_cr), tenor_months: Number(this.nc.tenor_months), purpose: this.nc.purpose };
      const body = this.nc.mode === 'borrower' ? { entity_id: this.nc.entity_id, facility }
        : { prospect: { company_name: this.nc.name, cin: this.nc.cin, pan: this.nc.pan, sector: this.nc.sector }, facility };
      this.busy = true;
      try {
        const v = await this.post('/api/flow/cases', body);
        this.nc.open = false; this.borrowers = []; this.nc.search = ''; this.nc.entity_id = '';
        this.setCase(v); location.hash = 'case/' + v.case_id;
        this.notify('Proposal ' + v.case_id + ' created — next: ' + (v.acquisition ? 'add the documents in Data Sources' : 'Generate CAM on Documents & CAM'), 'ok');
      } finally { this.busy = false; }
    },
    // ── one proposal's lifecycle (the borrower's other proposals are never touched) ──
    async withdrawCase() {
      this.menuOpen = false;
      const why = await this.ask('Withdraw ' + this.c.case_id + '?', 'The proposal is closed and kept for the record; the borrower can then have a new proposal. Other proposals of ' + this.c.borrower_name + ' are not affected.', 'Reason (mandatory), e.g. borrower no longer needs the facility', true, 'Withdraw');
      if (why === null) return;
      this.busy = true;
      try { this.setCase(await this.post(this.cp('/withdraw'), { text: why })); this.borrowers = []; this.notify('Proposal withdrawn', 'ok'); }
      finally { this.busy = false; }
    },
    async archiveCase(flag) {
      this.menuOpen = false;
      this.setCase(await this.post(this.cp('/archive'), { archived: flag }));
      this.notify(flag ? 'Archived — hidden from the pipeline (tick “Show archived” to see it)' : 'Restored to the pipeline', 'ok');
    },
    async deleteCase() {
      this.menuOpen = false;
      const ok = await this.confirm('Delete ' + this.c.case_id + '?', 'This proposal and its audit trail are removed permanently (demo housekeeping). Other proposals of ' + this.c.borrower_name + ' stay. This cannot be undone.', 'Delete');
      if (!ok) return;
      await this.req('DELETE', this.cp(''));
      this.notify(this.c.case_id + ' deleted', 'ok');
      this.borrowers = [];
      this.goPipeline();
    },

    // ── clarifications inside the stage ───────────────────────────────────
    openQueries() { return ((this.c && this.c.queries) || []).filter(q => q.status === 'open'); },
    myQueries() { const r = this.role(); return this.openQueries().filter(q => q.to_role === r); },
    async raiseQuery() {
      if (!this.qf.text.trim()) { this.notify('Type the question', 'error'); return; }
      this.busy = true;
      try {
        this.setCase(await this.post(this.cp('/queries'), { question: this.qf.text, to_stage: this.qf.to || null }));
        this.qf = { text: '', to: '' };
        this.notify('Clarification sent — the proposal stays with you and its SLA clock pauses', 'ok');
      } finally { this.busy = false; }
    },
    async answerQuery(q) {
      const text = (this.qa[q.id] || '').trim();
      if (!text) { this.notify('Type the answer', 'error'); return; }
      this.busy = true;
      try { this.setCase(await this.post(this.cp('/queries/' + q.id + '/answer'), { text })); delete this.qa[q.id]; this.notify('Answer sent to ' + q.from_name, 'ok'); this.loadQueue(); }
      finally { this.busy = false; }
    },
    async withdrawQuery(q) {
      this.setCase(await this.post(this.cp('/queries/' + q.id + '/withdraw'), {}));
      this.notify('Clarification withdrawn', 'ok');
    },

    // ── a proposal ─────────────────────────────────────────────────────────
    async open(caseId) {
      if (this.page === 'pipeline') this.listScroll = window.scrollY;
      if (!this.c || this.c.case_id !== caseId) { this.c = null; this.page = 'case'; }
      this.busy = true; this.loading = true;
      window.scrollTo({ top: 0 });
      try { this.setCase(await this.get('/api/flow/cases/' + caseId)); this.page = 'case'; }
      catch (e) { this.goPipeline(); }
      finally { this.busy = false; this.loading = false; }
    },
    setCase(v) {
      const first = !this.c || this.c.case_id !== v.case_id;
      this.c = v; this.page = 'case';
      if (first) {
        this.dataGroup = ''; this.showTimeline = false; this.timeline = []; this.edit = null; this.cursor = { missing: -1, skipped: -1 }; this.expandedMsg = {};
        this.tab = this.savedTab(v) || this.defaultTab(v); window.scrollTo({ top: 0 });
        if (this.tab === 'activity') this.loadTimeline();
      }
      // Copilot opens by itself only for a new question it needs this officer to answer
      const ak = v.ask && v.is_mine && v.status === 'open' ? v.case_id + ':' + (v.ask.msg || v.ask.text) : '';
      if (ak && !this.askSeen[ak]) { this.askSeen[ak] = true; this.chatOpen = true; }
      if (v.cam && v.cam.state === 'running') this.startPoll(); else { this.stopPoll(); delete this.camWatch[v.case_id]; }
      if (this.acquiring()) this.startSrcPoll(); else this.stopSrcPoll();
      this.$nextTick(() => this.scrollChat());
      // an ingested CAM being analysed by the engine: refresh until the risk view is in
      const analysing = v.cam && v.cam.mode === 'upload' && (v.cam.analysis || {}).state === 'running';
      if (analysing && !this.anaPoll) this.anaPoll = setInterval(() => {
        if (!this.c || this.page !== 'case') { clearInterval(this.anaPoll); this.anaPoll = null; return; }
        this.pollSafe(async () => this.setCase(await this.getQuiet('/api/flow/cases/' + this.c.case_id)),
                      () => { clearInterval(this.anaPoll); this.anaPoll = null; });
      }, 3000);
      if (!analysing && this.anaPoll) { clearInterval(this.anaPoll); this.anaPoll = null; }
    },

    // ── proposal tabs (U1) and what needs the signed-in officer (U15) ─────────
    tabs() {
      const c = this.c; if (!c) return [];
      const t = [{ id: 'overview', label: 'Overview', n: this.todo().filter(x => x.tone !== 'info').length },
                 { id: 'data', label: 'Borrower data', n: c.editable ? (c.counts.missing || 0) : 0 },
                 { id: 'risk', label: 'Risk & decision', n: this.riskOpen() },
                 { id: 'docs', label: 'Documents & CAM', n: c.can_sources ? ((c.acquisition && c.acquisition.counts.needed) || 0) : 0 }];
      if (c.sanction) t.push({ id: 'post', label: 'Post-sanction', n: c.can_conditions && c.status === 'open' ? this.cpCount() - this.cpMet() : 0 });
      t.push({ id: 'activity', label: 'Activity', n: 0 });
      return t;
    },
    riskOpen() {
      const c = this.c; if (!c || !c.is_mine) return 0;
      return (c.sanction ? 0 : this.openChallenges().length) + this.devTodo().length + (c.stage === 'sanction' ? (c.pending_changes || 0) : 0);
    },
    riskAny() {
      const c = this.c;
      return (c.risk && (c.risk.limit || c.risk.notes) && c.cam.state === 'ready') || ((c.against || []).length && c.cam.state === 'ready' && !c.sanction) || ((c.register || []).length && c.cam.state === 'ready')
        || (c.changes || []).some(x => x.status !== 'superseded');
    },
    defaultTab(v) {
      if (v.status === 'open' && v.is_mine && ['cad', 'disbursement'].includes(v.stage)) return 'post';
      if (v.status === 'open' && v.can_cam && v.cam.state !== 'ready') return 'docs';
      return 'overview';
    },
    // the section last viewed on a proposal, kept while the proposal is at the same stage (a new stage opens on its
    // own default section)
    tabKey(v) { return this.session && v ? 'flow.tab.' + this.session.user.id + '.' + v.case_id : ''; },
    savedTab(v) {
      try {
        const x = JSON.parse(localStorage.getItem(this.tabKey(v)) || 'null');
        if (x && x.stage === v.stage && x.status === v.status && this.tabs().some(t => t.id === x.tab)) return x.tab;
      } catch (e) {}
      return '';
    },
    rememberTab() { try { if (this.c) localStorage.setItem(this.tabKey(this.c), JSON.stringify({ tab: this.tab, stage: this.c.stage, status: this.c.status })); } catch (e) {} },
    showTab(t) {
      this.tab = t;
      if (t === 'activity') this.loadTimeline();
      const head = document.querySelector('.head-card');
      if (head) { const top = head.getBoundingClientRect().bottom + window.scrollY - 58; if (window.scrollY > top) window.scrollTo({ top }); }
    },
    tabOf(id) {
      return { 'sec-checks': 'overview', 'sec-queries': 'overview', 'sec-todo': 'overview', 'sec-src': 'docs', 'sec-cam': 'docs',
               'sec-ovr': 'risk', 'sec-dev': 'risk', 'sec-chal': 'risk', 'sec-limit': 'risk', 'sec-notes': 'risk', 'sec-cp': 'post' }[id] || this.tab;
    },
    reveal(id) { this.tab = this.tabOf(id); this.$nextTick(() => this.flash(document.getElementById(id))); },
    todo() {
      const c = this.c; const out = [];
      if (!c || c.status !== 'open') return out;
      const add = (tone, text, label, act) => out.push({ tone, text, label, act });
      this.myQueries().forEach(q => add('warn', q.from_name + ' (' + q.stage_label + ') asks: “' + q.question + '”', 'Answer', () => this.reveal('sec-queries')));
      if (!c.is_mine) return out;
      if (c.ask) add('warn', 'Credit Copilot is waiting for your answer', 'Open Copilot', () => { this.chatOpen = true; this.$nextTick(() => this.scrollChat()); });
      if (c.can_cam && c.cam.state === 'none' && c.cam.pending && c.cam_prep) add(c.cam_prep.state === 'needs_data' ? 'warn' : 'info', c.cam_prep.state === 'needs_data' ? 'The CAM is waiting for documents' + (c.test_pack && !c.test_pack.loaded ? ' — load the test pack or upload them' : '') : 'Generating the CAM · step 1, gathering the borrower’s data · ' + c.cam_prep.percent + '%', 'View', () => this.reveal('sec-cam'));
      else if (c.can_cam && c.cam.state === 'none')
        add('warn', c.can_generate ? 'Generate the CAM, or ingest the bank’s CAM' : (c.generate_blocker || 'Complete the data sources first'), 'Go', () => this.reveal(c.can_generate ? 'sec-cam' : 'sec-src'));
      if (c.cam.state === 'running') add('info', 'The CAM is being generated · ' + ((c.progress && c.progress.percent) || 0) + '%', 'View progress', () => this.reveal('sec-cam'));
      if (c.cam.state === 'failed' && (c.can_cam || c.can_rerun)) add('bad', 'CAM generation stopped — resume it', 'Go', () => this.reveal('sec-cam'));
      if (c.cam.stale && c.can_rerun) add('warn', 'The CAM is out of date: ' + (c.cam.stale_reason || 'figures changed'), 'Re-run', () => this.reveal('sec-cam'));
      if (c.editable && c.counts.missing) add('warn', c.counts.missing + (c.counts.missing === 1 ? ' credit data field' : ' credit data fields') + ' pending', 'Go to field', () => this.goTo('missing'));
      if (c.checks && c.checks.open && c.checks.can_note) add('warn', c.checks.open + ' mandatory check(s) open', 'Review', () => this.reveal('sec-checks'));
      const oc = c.sanction ? [] : this.openChallenges();
      if (oc.length && ['credit_risk', 'sanction'].includes(c.stage)) add('warn', oc.length + ' key risk challenge(s) to answer', 'Answer', () => this.reveal('sec-chal'));
      const dv = this.devTodo().length;
      if (dv) add('warn', dv + ' deviation(s) ' + (c.stage === 'sanction' ? 'awaiting your approval' : 'need a mitigant'), 'Review', () => this.reveal('sec-dev'));
      if (c.stage === 'sanction' && c.pending_changes) add('warn', c.pending_changes + ' underwriting override(s) need your concurrence', 'Review', () => this.reveal('sec-ovr'));
      if (c.stage === 'cad' && c.sanction && this.cpCount() > this.cpMet()) add('warn', (this.cpCount() - this.cpMet()) + ' condition(s) precedent outstanding', 'Go', () => this.reveal('sec-cp'));
      this.openQueries().filter(q => q.stage === c.stage).forEach(q => add('info', 'Waiting for ' + q.to_name + ' to answer ' + q.id + ' · SLA clock paused', 'View', () => this.reveal('sec-queries')));
      return out;
    },
    groupSummary(g) {
      const n = k => g.points.filter(p => p.status === 'filled' && ((p.source || {}).kind === 'person') === k).length;
      const a = n(false), b = n(true);
      return [a ? a + ' by agents' : '', b ? b + ' by people' : ''].filter(Boolean).join(' · ');
    },

    // ── data sources (acquisition agents) ─────────────────────────────────
    acquiring() {
      const a = this.c && this.c.acquisition;
      return !!a && (a.state === 'running' || a.groups.some(g => g.sources.some(s => s.status === 'reading')));
    },
    startSrcPoll() {
      if (this.srcPoll) return;
      this.srcPoll = setInterval(async () => {
        if (!this.c || this.page !== 'case') return this.stopSrcPoll();
        const id = this.c.case_id;
        await this.pollSafe(async () => {
          const v = await this.getQuiet('/api/flow/cases/' + id);
          if (!this.c || this.c.case_id !== id) return;          // the officer moved on while the request was out
          const was = this.acquiring();
          this.c = v;
          if (!this.acquiring()) { this.stopSrcPoll(); this.setCase(v); if (was) this.notify(v.cam && v.cam.state === 'running' ? 'Data gathered — the CAM engine has started' : 'Data sources updated', 'ok'); }
        }, () => this.stopSrcPoll());
      }, 1500);
    },
    stopSrcPoll() { if (this.srcPoll) { clearInterval(this.srcPoll); this.srcPoll = null; } },
    srcTag() {
      const a = this.c && this.c.acquisition;
      if (!a) return { text: '', cls: '' };
      if (this.acquiring()) return { text: 'Agents working', cls: 'tg-blue' };
      if (a.state === 'failed') return { text: 'Stopped', cls: 'tg-red' };
      if (a.counts.needed) return { text: a.counts.needed + ' required pending', cls: 'tg-amber' };
      return { text: 'Complete', cls: 'tg-green' };
    },
    srcStatus(s) {
      return ({ fetched: { text: 'Fetched via API', cls: 'tg-green' }, read: { text: 'Read from document', cls: 'tg-green' },
        awaiting_upload: { text: 'Awaiting document', cls: s.requirement === 'required' ? 'tg-amber' : 'tg-grey' },
        reading: { text: 'Reading…', cls: 'tg-blue' }, rejected: { text: 'Rejected', cls: 'tg-red' },
        failed: { text: s.mode === 'api' ? 'API unavailable' : 'Failed', cls: 'tg-red' }, match: { text: 'Potential match', cls: 'tg-red' },
        not_found: { text: 'Not found', cls: 'tg-amber' }, pending: { text: 'Pending', cls: 'tg-grey' } })[s.status] || { text: s.status, cls: 'tg-grey' };
    },
    // the bell: updates since this officer last opened it
    seenKey() { return this.session ? 'flow.seen.' + this.session.user.id : ''; },
    seenAt() { if (this._seen === undefined) { try { this._seen = localStorage.getItem(this.seenKey()) || ''; } catch (e) { this._seen = ''; } } return this._seen; },
    isNewUpdate(u) { return (u.at || '') > this.seenAt() && !(u.kind === 'cam_ready' && this.camSeen[u.case_id]); },
    newUpdates() { return ((this.q && this.q.updates) || []).filter(u => this.isNewUpdate(u)); },
    markSeen() {
      const latest = ((this.q && this.q.updates) || []).reduce((a, u) => (u.at || '') > a ? u.at : a, this.seenAt());
      setTimeout(() => { this._seen = latest; try { localStorage.setItem(this.seenKey(), latest); } catch (e) {} }, 2500);
    },
    // the next proposal waiting for this officer (the queue is sorted most urgent first)
    nextMine() { return ((this.q && this.q.mine) || []).find(r => !this.c || r.case_id !== this.c.case_id) || null; },
    openNext() { const n = this.nextMine(); if (n) location.hash = 'case/' + n.case_id; },
    // Data Sources: only what needs the officer by default
    srcAll() { return ((this.c && this.c.acquisition && this.c.acquisition.groups) || []).flatMap(g => g.sources); },
    srcNeedsMe(x) { return !['fetched', 'read', 'match'].includes(x.status) && (x.requirement === 'required' || x.status === 'failed' || x.status === 'reading'); },
    srcNeeds() { return this.srcAll().filter(x => this.srcNeedsMe(x)); },
    // several documents at once: each sorted to its source by the server
    async autoUpload(fileList) {
      const files = Array.from(fileList || []).filter(f => f && f.name);
      if (!files.length || this.busy) return;
      const fd = new FormData(); files.forEach(f => fd.append('files', f));
      this.busy = true;
      try {
        const r = await this.req('POST', this.cp('/sources/auto'), fd, true);
        this.setCase(r.view);
        const placed = r.placed || [], unsure = r.unsure || [];
        if (placed.length) this.notify(placed.length + ' document(s) sorted: ' + placed.map(p => p.label.split(':')[0].split(' (')[0]).join(', ')
          + (unsure.length ? ' · ' + unsure.length + ' not recognised (' + unsure.map(u => u.file).join(', ') + ') — use Upload on its source' : ''), unsure.length ? 'error' : 'ok');
        else this.notify('Could not tell which source ' + (unsure.length === 1 ? unsure[0].file + ' belongs to' : 'these documents belong to') + ' — use Upload on the right source', 'error');
        if (unsure.length) this.srcShowAll = false;
      } finally { this.busy = false; }
    },
    async uploadSource(sid, ev) {
      const files = Array.from(ev.target.files || []); ev.target.value = '';
      if (!files.length) return;
      this.busy = true;
      try {
        for (const f of files) {
          const fd = new FormData(); fd.append('file', f);
          this.setCase(await this.req('POST', this.cp('/sources/' + sid + '/document'), fd, true));
        }
        this.notify(files.length + ' document(s) received — the agent is reading', 'ok');
      } finally { this.busy = false; }
    },
    async explainCheck(v) {
      const note = await this.ask('Explain: ' + v.label, v.detail + ' — say why this is acceptable (e.g. exempt supplies, a timing difference). Underwriting and the Sanctioning Authority see your note.', 'Explanation (mandatory)', true, 'Record');
      if (note === null) return;
      this.setCase(await this.post(this.cp('/verification/' + encodeURIComponent(v.id) + '/explain'), { text: note }));
      this.notify('Explanation recorded', 'ok');
    },
    async refreshSources() { this.setCase(await this.post(this.cp('/sources/refresh'))); this.notify('The agents are checking the sources again', 'ok'); },
    async loadTestPack() {
      this.busy = true;
      try { this.setCase(await this.post(this.cp('/sources/test-pack'))); this.notify('Test pack loaded — the agents are reading the documents', 'ok'); }
      finally { this.busy = false; }
    },
    async openSource(s) { this.srcView = await this.get(this.cp('/sources/' + s.id)); },
    fmtNum(v) { return (v === null || v === undefined) ? '—' : Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); },
    async refresh() { if (this.c) this.setCase(await this.get('/api/flow/cases/' + this.c.case_id)); },
    startPoll() {
      if (this.c) this.watchCam(this.c);
      if (this.poll) return;
      this.poll = setInterval(async () => {
        if (!this.c) return this.stopPoll();
        const id = this.c.case_id;
        await this.pollSafe(async () => {
          const p = await this.getQuiet(this.cp('/cam/progress'));
          if (!this.c || this.c.case_id !== id) return;          // the officer moved on while the request was out
          this.c.progress = p.job; this.c.cam = Object.assign({}, this.c.cam, { state: p.cam.state });
          if (p.cam.state !== 'running') {
            this.stopPoll(); delete this.camWatch[id];
            if (p.cam.state === 'ready') this.camSeen[id] = true;
            await this.refresh();
            this.notify(p.cam.state === 'ready' ? 'CAM ready' : 'CAM generation stopped', p.cam.state === 'ready' ? 'ok' : 'error');
          }
        }, () => this.stopPoll());
      }, 1500);
    },
    stopPoll() { if (this.poll) { clearInterval(this.poll); this.poll = null; } },
    // a CAM keeps being written after the officer leaves the proposal: watch it, and say so when it is done
    watchCam(c) {
      this.camWatch[c.case_id] = c.borrower_name;
      if (this.camWatchPoll) return;
      this.camWatchPoll = setInterval(async () => {
        const ids = Object.keys(this.camWatch);
        if (!ids.length || !this.session) { clearInterval(this.camWatchPoll); this.camWatchPoll = null; return; }
        for (const id of ids) {
          if (this.page === 'case' && this.c && this.c.case_id === id) continue;   // on screen: its own poll reports it
          await this.pollSafe(async () => {
            const p = await this.getQuiet('/api/flow/cases/' + id + '/cam/progress');
            if (p.cam.state === 'running') return;
            const name = this.camWatch[id]; delete this.camWatch[id];
            const open = { label: 'Open', fn: () => { location.hash = 'case/' + id; } };
            if (p.cam.state === 'ready') this.notify('CAM ready for ' + name, 'ok', open);
            else this.notify('CAM generation stopped for ' + name + ' — open it to resume', 'error', open);
            if (this.page === 'pipeline') this.loadQueue();      // the bell and What’s next pick it up
          }, () => { delete this.camWatch[id]; });
        }
      }, 5000);
    },
    async generate() {
      this.busy = true;
      try { const p = await this.post(this.cp('/cam/generate')); if (p.cam.state === 'running') { this.c.cam = p.cam; this.c.progress = p.job; this.startPoll(); this.notify('CAM generation started — you can keep working; this takes a minute or two', 'ok'); } else await this.refresh(); }
      finally { this.busy = false; }
    },
    async uploadCam(ev) {
      const f = ev.target.files[0]; ev.target.value = '';
      if (!f) return;
      const fd = new FormData(); fd.append('file', f);
      this.busy = true; this.msg = 'Ingesting ' + f.name + ' — the CAM intake agent is mapping sections, labels and figures';
      try { this.setCase(await this.req('POST', this.cp('/cam/upload'), fd, true)); this.notify('CAM ingested', 'ok'); }
      finally { this.busy = false; this.msg = ''; }
    },
    phase(id) { return ((this.c && this.c.progress && this.c.progress.phases) || []).find(p => p.id === id) || { items: [], status: 'waiting' }; },
    stepClass(s) { return { done: 'st-done', reused: 'st-reused', writing: 'st-run', running: 'st-run', failed: 'st-fail', not_applicable: 'st-na' }[s] || 'st-wait'; },

    // credit data fields
    tag(p) {
      if (p.status === 'missing') return { t: p.required ? 'Pending · mandatory' : 'Pending', c: 'tg-red' };
      if (p.status === 'skipped') return { t: 'Not provided', c: 'tg-amber' };
      if (p.flag) return { t: 'Verify', c: 'tg-amber' };
      const s = p.source || {};
      if (s.kind === 'person') return s.override ? { t: 'Overridden', c: 'tg-violet' } : { t: 'Provided', c: 'tg-blue' };
      return null;                                       // filled by an agent: the normal case, not marked
    },
    provenance(p) {
      const s = p.source || {};
      if (!s.kind) return '';
      if (s.kind === 'engine') return 'AI · CAM' + (s.section ? ' §' + String(s.section).split(' ')[0] : '');
      if (s.kind === 'upload') return 'Bank CAM' + (s.page ? ' p.' + s.page : '');
      if (s.kind === 'record') return 'Borrower master';
      const r = { rm: 'RM', credit_risk: 'Underwriting', sanctioning_authority: 'Sanction', cad: 'CAD' }[s.role] || '';
      return (s.label || '').split(' · ')[0] + (r ? ' · ' + r : '');
    },
    startEdit(p, value, reason, challenge) {
      this.edit = { id: p.id, label: p.label, type: p.type, value: value != null ? value : (p.value === null ? '' : p.value),
                    reason: reason || '', needsReason: this.c.stage === 'credit_risk' || !!p.needs_reason, computed: !!p.needs_reason, challenge: challenge || '' };
    },
    editField(id, value, reason, challenge) {
      // open a credit data field for editing and bring it into view
      const p = (this.c.groups || []).flatMap(g => g.points).find(x => x.id === id);
      this.tab = 'data';
      if (!p) { this.$nextTick(() => document.querySelector('.fields')?.scrollIntoView({ behavior: 'smooth' })); this.notify('Choose the figure to override, then state the rationale'); return; }
      this.startEdit(p, value, reason, challenge);
      this.$nextTick(() => { const el = document.querySelector('.fld[data-id="' + id + '"]'); if (el) { el.scrollIntoView({ behavior: 'smooth', block: 'center' }); el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); } });
    },
    async saveEdit() {
      if (this.edit.needsReason && !this.edit.reason.trim()) { this.notify(this.edit.computed ? 'Say how you arrived at the figure — it is normally calculated' : 'State the rationale — the Sanctioning Authority sees it', 'error'); return; }
      this.busy = true;
      try { const label = this.edit.label; this.setCase(await this.put(this.cp('/datapoints/' + this.edit.id), { value: this.edit.value, reason: this.edit.reason, challenge: this.edit.challenge || '' })); this.edit = null; this.notify((label ? label + ' saved' : 'Saved'), 'ok'); }
      finally { this.busy = false; }
    },
    async skip(p) { this.setCase(await this.post(this.cp('/datapoints/' + p.id + '/skip'))); this.notify((p.label || 'Field') + ' marked not provided', 'ok'); },
    toggle(id) { this.expanded[id] = !this.expanded[id]; },
    goTo(status) {
      if (this.tab !== 'data' || this.dataGroup) { this.tab = 'data'; this.dataGroup = ''; return this.$nextTick(() => this.goTo(status)); }
      // jump to the next field with this status (pending / not provided), cycling
      const els = Array.from(document.querySelectorAll('.fld[data-status="' + status + '"]'));
      if (!els.length) { this.notify(status === 'missing' ? 'No pending fields' : 'No fields marked not provided'); return; }
      this.cursor[status] = (this.cursor[status] + 1) % els.length;
      const el = els[this.cursor[status]];
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash');
    },

    // overrides (Sanctioning Authority)
    async decide(ch, decision) {
      let comment = '';
      if (decision === 'dispute') {
        comment = await this.ask('Return with remarks', 'Underwriting sees your remarks when the proposal is returned.', 'Remarks', true, 'Return override');
        if (comment === null) return;
      }
      this.setCase(await this.post(this.cp('/changes/' + ch.id), { decision, comment }));
      this.notify(decision === 'dispute' ? 'Override returned with your remarks' : 'Override concurred', 'ok');
    },

    // actions
    approveAct() { return ((this.c && this.c.actions) || []).find(a => a.id === 'approve') || {}; },
    // the action bar's blockers: a short text, the full text (on hover) and where each is cleared (data only: a
    // function here would be run by Alpine when the template reads it)
    blockerList() {
      const list = this.approveAct().blockers || [];
      const pc = (this.c && this.c.pending_counts) || {};
      const to = (target, goLabel) => ({ target, goLabel });
      return list.map(b => {
        let o = { text: b, full: b, target: '', goLabel: '' };
        if (b.startsWith('Required data sources pending: ')) {
          const n = pc.sources || 1;
          o = { ...o, text: n > 1 ? n + ' required documents still needed' : b.split(' — ')[0].replace('Required data sources pending: ', 'Document still needed: '), ...to('sec-src', 'Upload') };
        } else if (b.startsWith('Data verification failed')) o = { ...o, text: b.split(' — ')[0], ...to('sec-src', 'Review') };
        else if (b.startsWith('Generate or ingest the CAM')) o = { ...o, text: 'The CAM has not been generated yet', ...to('sec-cam', 'Generate') };
        else if (b.startsWith('CAM generation in progress')) o = { ...o, text: 'The CAM is being generated', ...to('sec-cam', 'View') };
        else if (b.startsWith('CAM out of date')) o = { ...o, text: 'The CAM is out of date', ...to('sec-cam', 'Re-run') };
        else if (b.startsWith('Mandatory fields pending: ')) {
          const n = pc.fields || 1;
          o = { ...o, text: n > 1 ? n + ' mandatory fields still missing' : b, ...to('missing', 'Fill in') };
        }
        else if (b.startsWith('Clarification')) o = { ...o, ...to('sec-queries', 'View') };
        else if (/override\(s\)/.test(b)) o = { ...o, ...to('sec-ovr', 'Review') };
        else if (/key risk challenge\(s\)/.test(b)) o = { ...o, text: b.split(': ')[0], ...to('sec-chal', 'Answer') };
        else if (/deviation\(s\)|Hard rule failed/.test(b)) o = { ...o, text: b.split(': ')[0].split('. ')[0], ...to('sec-dev', 'Review') };
        else if (/condition\(s\) precedent/.test(b)) o = { ...o, text: b.split(': ')[0], ...to('sec-cp', 'Review') };
        else if (/disbursement request/i.test(b)) o = { ...o, ...to('sec-dd', 'Open') };
        else if (b.startsWith('Compliance checks failing')) o = { ...o, text: b.split(': ')[0], ...to('sec-dd', 'Review') };
        return o;
      });
    },
    // ── the one-minute tour: offered once per officer, never forced; restart it from Copilot ("Take the tour") ──
    tourKey() { return this.session ? 'flow.tour.' + this.session.user.id : ''; },
    maybeOfferTour() {
      if (!this.session) return;
      let seen = false; try { seen = !!localStorage.getItem(this.tourKey()); } catch (e) {}
      if (!seen) setTimeout(() => { if (this.session && !this.tour.on) this.tourOffer = true; }, 1200);
    },
    dismissTourOffer() { this.tourOffer = false; try { localStorage.setItem(this.tourKey(), 'dismissed'); } catch (e) {} },
    isTourRequest(t) { return /^\s*(please\s+)?((take|start|show|give)( me)?( the| a)?\s+)?((1|one)[- ]minute\s+)?tour( again)?\s*[.!?]?\s*$/i.test(t); },
    tourRoleText() {
      return {
        rm: 'As the **Relationship Manager** you start proposals, get the CAM written and the gaps filled, then submit them to Underwriting.',
        credit_risk: 'As the **Credit Underwriter** you test each proposal: answer the key risk challenges, record mitigants for deviations, override figures with a rationale, then recommend it for sanction.',
        sanctioning_authority: 'As the **Sanctioning Authority** you review the underwriting, concur with or return each override, approve or reject each deviation, then sanction.',
        cad: 'In **Credit Administration** you collect and verify the conditions precedent and prepare the disbursement request.',
        disbursement_authoriser: 'In **Disbursement Operations** you run the final compliance checklist and authorise the release.'
      }[this.role()] || 'You work the proposals at your stage and move them on.';
    },
    listTourSteps() {
      const firstCase = (this.q.mine[0] || this.q.all[0] || {}).case_id;
      const st = [
        { sel: 'queue', title: 'Your work queue', text: this.tourRoleText() + ' Proposals waiting for you are listed here; the yellow number counts them, and the bell at the top shows the same.' },
        { sel: 'initiate', title: 'Start a proposal', text: 'Click **Initiate Proposal**, choose an existing borrower or type a new-to-bank prospect, and enter the facility. That is all — the agents and Copilot guide you from there.' },
        { sel: 'stagebar', title: 'Every stage at a glance', text: 'The five stages of a loan, with how many proposals are at each. Click a stage to list only those.' },
        { sel: 'search', title: 'Find any proposal', text: 'Type a borrower’s name, CIN or proposal ID.' },
        { sel: 'copilot', title: 'Stuck? Ask Copilot', text: 'Ask in plain words — “How do I…?”, “Why can’t I submit?”, “What does DSCR mean?”. You can restart this tour from Copilot at any time.' }
      ];
      if (firstCase) st.push({ sel: 'header', title: 'Next: inside a proposal', text: 'Let’s open a proposal and see how working one looks.', next: 'Open a proposal →', go: firstCase });
      return st;
    },
    caseTourSteps() {
      const a = this.approveAct();
      return [
        { sel: 'header', title: 'The proposal at a glance', text: 'The borrower, the proposed limit, ratings and time against the SLA. The tracker shows which stage it is at and who holds it.' },
        { sel: 'getstarted', title: 'Your steps, ticked for you', text: 'These steps tick themselves as you work. Click any step to jump straight to it.' },
        { sel: 'todo', title: 'What needs you', text: 'Everything you must still do on this proposal, each with a button that takes you there.' },
        { sel: 'proposal-menu', title: 'Sections and reports', text: 'Move between the parts of the proposal here. The yellow number counts the sections that need you. **Reports & Governance** has the audit trail and the other reports.' },
        { sel: 'actionbar', title: 'Moving it on', text: (a.label ? '**' + a.label + '**' : 'The main button') + ' becomes active when nothing is holding the proposal. Anything holding it is listed on the left — click it to go there, or **Ask Copilot** what it means.' },
        { sel: 'copilot', title: 'Copilot, on every proposal', text: 'Here Copilot answers from this proposal’s record and asks you for anything missing. That’s the tour — you are ready to go.' }
      ];
    },
    tourEl(sel) {
      // visible on screen (fixed elements such as the action bar have no offsetParent, so test the box itself)
      return Array.from(document.querySelectorAll('[data-tour="' + sel + '"]')).find(e => {
        const r = e.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden';
      }) || null;
    },
    startTour(steps) {
      this.tourOffer = false; this.chatOpen = false;
      try { localStorage.setItem(this.tourKey(), 'taken'); } catch (e) {}
      const all = steps || (this.page === 'case' ? this.caseTourSteps() : this.listTourSteps());
      this.tour.steps = all.filter(x => x.go || this.tourEl(x.sel));
      if (!this.tour.steps.length) return;
      this.tour.i = 0; this.tour.on = true; this.tourPlace();
    },
    tourStep() { return this.tour.steps[this.tour.i] || {}; },
    async tourMove(d) {
      const cur = this.tourStep();
      if (d > 0 && cur.go) {                       // the hand-over from the queue to a proposal
        this.tour.on = false;
        location.hash = 'case/' + cur.go;
        await this.open(cur.go);
        if (this.chatOpen) this.chatOpen = false;
        return setTimeout(() => this.startTour(this.caseTourSteps()), 600);
      }
      const i = this.tour.i + d;
      if (i >= this.tour.steps.length) return this.endTour();
      if (i < 0) return;
      this.tour.i = i; this.tourPlace();
    },
    endTour() { this.tour.on = false; },
    tourPlace() {
      const step = this.tourStep();
      const el = this.tourEl(step.sel);
      if (!el) { this.tour.spot = 'display:none'; this.tour.cardPos = 'top:50%;left:50%;transform:translate(-50%,-50%)'; return; }
      el.scrollIntoView({ block: 'nearest', behavior: 'instant' });
      const r = el.getBoundingClientRect(), pad = 6, W = window.innerWidth, H = window.innerHeight, cw = 340;
      this.tour.spot = `top:${r.top - pad}px;left:${r.left - pad}px;width:${r.width + 2 * pad}px;height:${r.height + 2 * pad}px`;
      const below = r.bottom + 14 + 190 < H;
      const top = below ? r.bottom + 14 : Math.max(12, r.top - 14 - 190);
      const left = Math.min(Math.max(12, r.left), W - cw - 12);
      this.tour.cardPos = `top:${top}px;left:${left}px;width:${cw}px`;
    },

    // Get started: the RM's steps at Origination, each ticked from the proposal's own state (nothing to tick by hand)
    startSteps() {
      const c = this.c;
      if (!c || c.status !== 'open' || !c.is_mine || c.stage !== ((c.chain || [])[0] || {}).id) return [];
      const pc = c.pending_counts || {};
      const camReady = c.cam && c.cam.state === 'ready';
      const steps = [];
      if (c.acquisition) steps.push({ id: 'docs', label: 'Add documents', go: 'sec-src', done: !pc.sources && c.acquisition.state !== 'running' && !!(c.acquisition.counts || {}).total,
        hint: pc.sources ? pc.sources + ' required document(s) still needed' : 'All required documents are in' });
      steps.push({ id: 'cam', label: c.cam && c.cam.state === 'running' ? 'Generating CAM…' : 'Generate CAM', go: 'sec-cam', done: camReady,
        hint: camReady ? 'The CAM is ready' : 'Documents & CAM → Generate CAM (AI)' });
      steps.push({ id: 'fields', label: 'Fill missing fields', go: 'missing', done: camReady && !pc.fields,
        hint: camReady ? (pc.fields ? pc.fields + ' mandatory field(s) still missing' : 'All mandatory fields are filled') : 'After the CAM is generated' });
      const a = this.approveAct();
      steps.push({ id: 'submit', label: a.label || 'Submit', go: 'submit', done: false,
        hint: a.enabled ? 'Ready — click to submit' : 'Enabled when the steps before it are done' });
      let now = false;
      return steps.map(x => {
        const state = x.done ? 'done' : (!now ? (now = true, 'now') : 'todo');
        return { ...x, state };
      });
    },
    startGo(st) {
      if (st.go === 'submit') { const a = this.approveAct(); if (a.enabled) this.act(a); else this.notify('Not yet — ' + ((a.blockers || [])[0] || 'finish the steps before it'), 'error'); return; }
      if (st.go === 'missing') { if (this.c.cam.state !== 'ready') { this.notify('Generate the CAM first — the fields are filled from it'); return this.reveal('sec-cam'); } return this.goTo('missing'); }
      this.reveal(st.go);
    },
    // "Ask Copilot" on a blocker: one click opens the panel and asks how to clear it
    askBlocker(b) {
      this.chatOpen = true;
      this.send('How do I clear this: ' + b.text);
    },
    blkGo(b) {
      if (!b.target) return;
      if (b.target === 'missing') this.goTo('missing');
      else if (b.target === 'sec-dd') { this.tab = 'post'; this.$nextTick(() => this.flash(document.getElementById('sec-dd'))); }
      else this.reveal(b.target);
    },
    async act(a, prefill, challenge) {
      const just = a.id === 'approve' && (a.justify || []).length;
      const needs = a.id === 'reject' || a.id === 'send_back' || just;
      const text = just ? 'Proceeding despite ' + a.justify.join('; ') + '. State why and the mitigants — this is recorded as a deviation and shown to the next approver.'
        : needs ? 'Remarks are recorded in the audit trail and shown to the next officer.' : 'Optional remarks for the audit trail.';
      const comment = await this.ask(just ? a.label + ' — justification required' : a.label, text,
        just ? 'Justification and mitigants (mandatory)' : needs ? 'Remarks (mandatory)' : 'Remarks (optional)', needs, a.label, prefill);
      if (comment === null) return;
      this.busy = true;
      try {
        const v = await this.post(this.cp('/action'), { action: a.id, comment, challenge: challenge || '' });
        this.setCase(v);
        // say where the proposal went, not just that the button worked
        const who = ((v.chain || []).find(x => x.id === v.stage) || {}).who;
        const where = v.status === 'open' ? ' — now at ' + v.stage_label + (!v.is_mine && who ? ', with ' + who : '')
          : v.status === 'disbursed' ? ' — loan released' : v.status === 'rejected' ? ' — proposal declined' : '';
        await this.loadQueue();
        const nx = !v.is_mine || v.status !== 'open' ? this.nextMine() : null;
        this.notify(a.label + where, 'ok', nx ? { label: 'Open next: ' + nx.borrower_name, fn: () => this.openNext() } : null);
      }
      finally { this.busy = false; }
    },

    // key risk challenges: suggested actions (also offered by Credit Copilot)
    structureAct() {
      const h = this.c && this.c.risk && this.c.risk.headroom;
      if (!h || h.fits || !h.max_amount_cr || h.max_amount_cr <= 0) return null;
      const tenor = h.source === 'capacity' && h.tenor_months !== h.current_tenor ? h.tenor_months : null;
      if (h.source === 'capacity' && tenor && h.max_amount_cr >= h.requested_cr) return { kind: 'reduce_amount', label: 'Extend tenor to ' + tenor + ' months', field: 'tenor_months', value: tenor, reason: h.text };
      return { kind: 'reduce_amount', label: 'Set limit to ' + this.cr(h.max_amount_cr) + (tenor ? ' over ' + tenor + ' months' : ''), field: 'recommended_cr', value: h.max_amount_cr, tenor, reason: h.text };
    },
    devTodo() {
      const r = (this.c && this.c.register) || [];
      if (['rm', 'credit_risk'].includes(this.c.stage)) return r.filter(d => d.deviable && ['open', 'rejected'].includes(d.status));
      if (this.c.stage === 'sanction') return r.filter(d => d.deviable && d.status === 'proposed');
      return [];
    },
    async devPropose(d) {
      const mitigant = await this.ask('Mitigant: ' + d.label, 'What offsets this breach — e.g. security, a covenant, a DSRA, equity infusion, pricing. ' + d.policy, 'Mitigant', true, 'Next', d.mitigant || '');
      if (mitigant === null) return;
      const justification = await this.ask('Justification: ' + d.label, 'Why the proposal can proceed with this deviation. The ' + d.authority + ' sees it.', 'Justification', true, 'Record', d.justification || '');
      if (justification === null) return;
      this.busy = true;
      try { this.setCase(await this.post(this.cp('/deviations/' + encodeURIComponent(d.id)), { action: 'propose', mitigant, justification })); this.notify('Mitigant recorded', 'ok'); }
      finally { this.busy = false; }
    },
    async devDecide(d, action) {
      let comment = '';
      if (action === 'reject') {
        comment = await this.ask('Reject deviation: ' + d.label, 'Underwriting sees your remarks when the proposal is returned.', 'Remarks', true, 'Reject');
        if (comment === null) return;
      }
      this.busy = true;
      try { this.setCase(await this.post(this.cp('/deviations/' + encodeURIComponent(d.id)), { action, comment })); this.notify(action === 'reject' ? 'Deviation rejected — remarks recorded' : 'Deviation approved', 'ok'); }
      finally { this.busy = false; }
    },
    openChallenges() { return (this.c.against || []).filter(a => !(this.c.responses || {})[a.id]); },
    sevClass(s) { return { CRITICAL: 'tg-red', HIGH: 'tg-red', MEDIUM: 'tg-amber', LOW: 'tg-grey' }[s] || 'tg-grey'; },
    sevLabel(s) { s = String(s || ''); return s ? s.charAt(0) + s.slice(1).toLowerCase() + ' severity' : ''; },
    respText(r) {
      if (!r) return '';
      const how = { justify: 'Risk accepted with justification', override: 'Figure corrected', send_back: 'Evidence requested from the RM', reject: 'Proposal declined', reduce_amount: 'Limit reduced' }[r.kind] || r.kind;
      return how + ' by ' + r.by + (r.note ? ': “' + r.note + '”' : '');
    },
    allowed(x) {
      const has = id => (this.c.actions || []).some(a => a.id === id);
      return { reduce_amount: this.c.editable, override: this.c.editable, send_back: has('send_back'), reject: has('reject'),
               justify: this.c.is_mine && (this.c.against || []).length > 0, goto: true, withdraw: !!this.c.can_withdraw, approve: has('approve') && this.approveAct().enabled }[x.kind] || false;
    },
    async doAction(x, a) {
      const cid = a ? a.id : (x.challenge || '');
      if (x.kind === 'goto') return this.reveal(x.target);
      if (x.kind === 'withdraw') return this.withdrawCase();
      if (x.kind === 'reduce_amount' && x.tenor) {
        // a structure: limit and tenor together
        const ok = await this.confirm(x.label + '?', (x.reason || '') + ' Both figures are changed; the CAM is re-run for the new tenor.', 'Apply');
        if (!ok) return;
        const why = 'Structure within policy: ' + (x.reason || x.label);
        this.busy = true;
        try {
          await this.put(this.cp('/datapoints/recommended_cr'), { value: x.value, reason: why, challenge: cid });
          this.setCase(await this.put(this.cp('/datapoints/tenor_months'), { value: x.tenor, reason: why, challenge: cid }));
          this.notify('Structure applied', 'ok');
        } finally { this.busy = false; }
        return;
      }
      if (x.kind === 'reduce_amount') return this.editField(x.field || 'recommended_cr', x.value, x.reason || (a ? 'In answer to: ' + a.title : ''), cid);
      if (x.kind === 'override') return this.editField(x.field, null, a ? 'In answer to: ' + a.title : '', cid);
      if (x.kind === 'send_back' || x.kind === 'reject' || x.kind === 'approve') {
        const act = (this.c.actions || []).find(y => y.id === x.kind);
        if (act) return this.act(act, x.prefill || '', cid);
        return;
      }
      if (x.kind === 'justify') {
        if (!a) { this.notify('Choose the challenge to answer on screen'); this.reveal('sec-chal'); return; }
        const note = await this.ask('Accept the risk: ' + a.title, 'You are accepting this: ' + (a.what || a.challenge || '') + '\n\nSay why the proposal can go ahead despite it, and the mitigants (security, covenant, pricing, a condition). The next approver and the audit trail see it.', 'Why it is acceptable, and the mitigants', true, 'Accept the risk');
        if (note === null) return;
        this.busy = true;
        try { this.setCase(await this.post(this.cp('/challenges/' + encodeURIComponent(a.id)), { kind: 'justify', note })); this.notify('Risk accepted — justification recorded', 'ok'); }
        finally { this.busy = false; }
      }
    },

    // CAD
    async uploadDoc(condId, ev) {
      const f = ev.target.files[0]; ev.target.value = '';
      if (!f) return;
      const fd = new FormData(); fd.append('file', f);
      this.busy = true;
      try { this.setCase(await this.req('POST', this.cp('/conditions/' + condId + '/document'), fd, true)); this.notify(f.name + ' uploaded — the agent is checking it', 'ok'); }
      finally { this.busy = false; }
    },
    async confirmCond(cond) {
      const note = await this.ask('Confirm: ' + cond.label, cond.documents.length ? 'Confirm you have verified the original.' : 'No document is uploaded — record why the condition is met.', 'Verification note', !cond.documents.length, 'Confirm');
      if (note === null) return;
      this.setCase(await this.post(this.cp('/conditions/' + cond.id + '/confirm'), { note }));
      this.notify(cond.label + ' — confirmed', 'ok');
    },
    async reopenCond(cond) { this.setCase(await this.post(this.cp('/conditions/' + cond.id + '/confirm'), { reopen: true })); this.notify(cond.label + ' — re-opened', 'ok'); },
    async demoDocs() {
      this.busy = true;
      try {
        this.setCase(await this.post(this.cp('/demo-documents')));
        this.notify('Demo executed documents attached in Conditions Precedent', 'ok');
        this.reveal('sec-cp');
      }
      finally { this.busy = false; }
    },
    async saveDrawdown() {
      const d = this.c.drawdown;
      this.setCase(await this.put(this.cp('/drawdown'), { amount_cr: Number(d.amount_cr), account: d.account, value_date: d.value_date }));
      this.notify('Disbursement request saved', 'ok');
    },
    cps() { return (this.c.conditions || []).filter(x => x.when === 'precedent'); },
    css() { return (this.c.conditions || []).filter(x => x.when === 'subsequent'); },
    condTag(k) {
      return { verified: { t: 'Verified · agent', c: 'tg-green' }, confirmed: { t: 'Confirmed · ' + (k.confirmed_by || 'CAD'), c: 'tg-green' },
               auto: { t: 'Met · record', c: 'tg-green' }, review: { t: 'Verification required', c: 'tg-amber' },
               open: { t: 'Awaiting document', c: 'tg-grey' }, not_applicable: { t: 'Not applicable', c: 'tg-na' } }[k.status] || { t: k.status, c: 'tg-grey' };
    },
    cpMet() { return this.cps().filter(k => ['verified', 'confirmed', 'auto'].includes(k.status)).length; },
    cpCount() { return this.cps().filter(k => k.status !== 'not_applicable').length; },
    async loadTimeline() {
      this.showTimeline = true; this.timelineState = 'loading';
      try { this.timeline = await this.get(this.cp('/timeline')); this.timelineState = ''; }
      catch (e) { this.timelineState = 'error'; }
    },

    // ── E2 / E5 mandatory checks, E7 incomplete fields, E8 go-to links ─────
    async checkNote(k, kind) {
      const verified = kind === 'verified';
      const note = await this.ask(verified ? 'Record verification: ' + k.label : 'Proceed with justification: ' + k.label,
        verified ? 'Say what evidence you saw that clears this check (' + k.evidence + '), e.g. the report, its date and reference.'
                 : 'Say why the proposal can proceed without this check, and the mitigant. The Sanctioning Authority and the audit trail see it.',
        verified ? 'Evidence seen (mandatory)' : 'Justification and mitigant (mandatory)', true, 'Record');
      if (note === null) return;
      this.busy = true;
      try { this.setCase(await this.post(this.cp('/checks/' + encodeURIComponent(k.code)), { kind, note })); this.notify('Recorded', 'ok'); }
      finally { this.busy = false; }
    },
    incompleteSplit() {
      const n = s => (this.c.incomplete || []).filter(f => f.status === s).length;
      return [[n('pending'), 'pending'], [n('not_provided'), 'not provided'], [n('not_available'), 'not available']]
        .filter(([k]) => k).map(([k, t]) => k + ' ' + t).join(' · ');
    },
    flash(el) { if (!el) return; el.scrollIntoView({ behavior: 'smooth', block: 'center' }); el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); },
    goToField(id) { this.tab = 'data'; this.dataGroup = ''; this.$nextTick(() => this.flash(document.querySelector('.fld[data-id="' + id + '"]'))); },
    goToTarget(g) {
      if (!g) return;
      if (g.target === 'missing') return this.goTo('missing');
      if (g.target === 'sec-dd') { this.tab = 'post'; return this.$nextTick(() => this.flash(document.getElementById('sec-dd'))); }
      this.tab = g.row ? 'post' : this.tabOf(g.target);
      this.$nextTick(() => {
        const row = g.row ? document.querySelector('[data-cond="' + g.row + '"]') : null;
        this.flash(row || document.getElementById(g.target));
      });
    },
    // a long Copilot answer: what and why first; the step-by-step ("How to clear it", "To clear it") on request
    stepsSplit(t) {
      const text = String(t || '');
      const m = text.match(/\n\n(\*\*How to clear it:\*\*[\s\S]*)$/);
      return m && text.length > 320 ? [text.slice(0, m.index), m[1]] : [text, ''];
    },
    md(t) {
      // Copilot text: escaped, with **bold** for the names of buttons and sections; the Credit Copilot agent's
      // headings, bullets and `codes` shown plainly (bold heading, a bullet, the code as text)
      const esc = String(t || '').replace(/[&<>"]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));
      return esc.replace(/^#{1,6}\s+(.+)$/gm, '<b>$1</b>')
        .replace(/^(\s*)[*-]\s+/gm, '$1• ')
        .replace(/`([^`\n]+)`/g, '$1')
        .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
    },

    // ── Credit Copilot ─────────────────────────────────────────────────────
    mineMsg(m) { return m.from === 'user' || m.stage === this.myStage(); },
    chatItems() {
      // the signed-in officer's messages in full; others' grouped by stage, one header per group (U10); messages
      // before this officer's "Clear chat" are hidden on this screen only (the audit trail keeps them)
      const out = [];
      const from = this.chatCleared();
      for (const [i, m] of ((this.c && this.c.chat) || []).entries()) {
        if (i < from) continue;
        if (this.mineMsg(m)) { if (!(this.c.ask && this.c.ask.msg === m.id)) out.push({ key: 'm' + m.id + m.from, m }); continue; }
        const last = out[out.length - 1];
        if (last && last.group && last.stage === m.stage) last.msgs.push(m);
        else out.push({ key: 'g' + m.id, group: true, stage: m.stage, msgs: [m] });
      }
      return out;
    },
    // ── Clear chat: the panel starts afresh for this officer; nothing is deleted from the proposal's record ──
    clearKey() { return this.c && this.session ? 'flow.cleared.' + this.session.user.id + '.' + this.c.case_id : ''; },
    chatCleared() {
      const k = this.clearKey(); if (!k) return 0;
      if (!(k in this.clearedAt)) { let v = 0; try { v = Number(localStorage.getItem(k) || 0); } catch (e) {} this.clearedAt[k] = v; }
      return this.clearedAt[k];
    },
    clearChat() {
      if (this.page === 'case' && this.c) {
        const k = this.clearKey(); const n = (this.c.chat || []).length;
        this.clearedAt[k] = n; try { localStorage.setItem(k, String(n)); } catch (e) {}
        this.notify('Chat cleared — the full conversation stays in the proposal’s audit trail', 'ok');
      } else {
        this.help.msgs = []; this.saveHelp(); this.help.sugg = this.help.sugg0 || this.help.sugg;
        this.notify('Chat cleared', 'ok');
      }
    },
    showEarlier() {
      const k = this.clearKey(); this.clearedAt[k] = 0; try { localStorage.removeItem(k); } catch (e) {}
    },
    saveHelp() { try { sessionStorage.setItem('flow.help.' + this.session.user.id, JSON.stringify(this.help.msgs.slice(-60))); } catch (e) {} },
    loadHelp() {
      if (this.help.loaded || !this.session) return;
      this.help.loaded = true;
      try { this.help.msgs = JSON.parse(sessionStorage.getItem('flow.help.' + this.session.user.id) || '[]'); } catch (e) { this.help.msgs = []; }
    },
    stageName(id) { const s = (this.c && this.c.chain || []).find(x => x.id === id); return s ? s.short : ''; },
    officerOf(id) { const s = (this.c && this.c.chain || []).find(x => x.id === id); return s ? s.who : ''; },
    async send(text) {
      const t = (text === undefined ? this.chatText : text).trim();
      if (!t) return;
      if (this.isTourRequest(t)) { this.chatText = ''; return this.startTour(); }
      this.chatText = '';
      this.c.chat.push({ id: 'tmp' + Date.now(), from: 'user', name: this.session.user.name, stage: this.myStage(), text: t, quick: [] });
      this.$nextTick(() => this.scrollChat());
      this.chatBusy = true;
      try { this.setCase(await this.post(this.cp('/chat'), { message: t })); this.showLatestAnswer('chat-log'); }
      finally { this.chatBusy = false; }
    },
    async chatUpload(ev) {
      if (!this.c.ask) return;
      if (this.c.ask.kind === 'source_doc') return this.uploadSource(this.c.ask.ref, ev);
      await this.uploadDoc(this.c.ask.ref, ev);
    },
    scrollChat() { ['chat-log', 'help-log'].forEach(id => { const el = document.getElementById(id); if (el) el.scrollTop = el.scrollHeight; }); },
    // after an answer: show the question just asked at the top, so the answer reads from its first line (scrolling
    // to the bottom showed only the end of a long answer, which looked as if nothing had happened); the answer flashes
    showLatestAnswer(id) {
      setTimeout(() => {
        const log = document.getElementById(id); if (!log) return;
        const qs = log.querySelectorAll('.msg.user'); const q = qs[qs.length - 1];
        if (q) log.scrollTop += q.getBoundingClientRect().top - log.getBoundingClientRect().top - 8;
        const as = log.querySelectorAll('.msg.agent .bubble'); const a = as[as.length - 1];
        if (a) { a.classList.remove('flash'); void a.offsetWidth; a.classList.add('flash'); }
      }, 60);
    },
    toggleNav(k) {
      this.navOpen[k] = !this.navOpen[k];
      try { localStorage.setItem('flow.nav', JSON.stringify(this.navOpen)); } catch (e) {}
    },
    async openCopilot() {
      this.chatOpen = true;
      this.loadHelp();
      if (this.page !== 'case' && !this.help.intro) {
        try { const h = await this.get('/api/flow/help?page=' + this.page); this.help.intro = h.intro; this.help.sugg0 = h.suggestions || []; this.help.sugg = this.help.sugg0.filter(q => !this.help.msgs.some(m => m.from === 'user' && m.text === q)); } catch (e) {}
      }
      this.$nextTick(() => this.scrollChat());
    },
    async sendHelp(text) {
      const t = (text === undefined ? this.help.text : text).trim();
      if (!t || this.help.busy) return;
      if (this.isTourRequest(t)) { this.help.text = ''; return this.startTour(); }
      this.help.text = '';
      this.loadHelp();
      this.help.msgs.push({ from: 'user', text: t });
      this.saveHelp();
      this.help.busy = true;
      this.$nextTick(() => this.scrollChat());
      try {
        const r = await this.post('/api/flow/help', { message: t, page: this.page });
        this.help.msgs.push({ from: 'agent', text: r.answer });
        this.saveHelp();
        this.help.sugg = (r.suggestions || []).filter(s => !this.help.msgs.some(m => m.from === 'user' && m.text === s));
      } catch (e) { this.help.msgs.push({ from: 'agent', text: 'I could not answer just now — try again.' }); }
      finally { this.help.busy = false; this.showLatestAnswer('help-log'); }
    },

    // ── analytics ──────────────────────────────────────────────────────────
    an() { return (this.report && this.report.analytics) || {}; },
    pctOf(v, of) { return of ? Math.round(100 * (v || 0) / of) : 0; },
    maxOf(rows, k) { return Math.max(0, ...(rows || []).map(r => r[k] || 0)); },
    out() { return this.an().outcomes || {}; },
    qual() { return this.an().quality || {}; },
    actTotal() { return (this.an().activity || []).reduce((a, d) => a + d.events, 0); },
    // ── back-test (roadmap P1) ─────────────────────────────────────────────
    async openBacktest() {
      this.stopPoll(); this.page = 'backtest'; if (location.hash !== '#backtest') location.hash = 'backtest';
      this.bt = await this.get('/api/flow/backtest');
      if (this.bt.running) this.pollBacktest();
    },
    async runBacktest() {
      this.bt = await this.post('/api/flow/backtest/run');
      this.notify('Back-test started — the engine runs on each past proposal', 'ok');
      this.pollBacktest();
    },
    pollBacktest() {
      if (this.btPoll) return;
      this.btPoll = setInterval(async () => {
        if (this.page !== 'backtest') { clearInterval(this.btPoll); this.btPoll = null; return; }
        this.bt = await this.get('/api/flow/backtest');
        if (!this.bt.running) { clearInterval(this.btPoll); this.btPoll = null; this.notify('Back-test complete', 'ok'); }
      }, 1500);
    },
    async openReport() { this.stopPoll(); this.report = await this.get('/api/flow/report'); this.page = 'analytics'; if (location.hash !== '#analytics') location.hash = 'analytics'; },

    // ── dialogs ────────────────────────────────────────────────────────────
    ask(title, text, placeholder, required, ok, value) {
      return new Promise(resolve => { this.dlg = { open: true, input: true, title, text, placeholder, value: value || '', required, ok: ok || 'OK', resolve }; });
    },
    confirm(title, text, ok) {
      return new Promise(resolve => { this.dlg = { open: true, input: false, title, text, value: '', required: false, ok: ok || 'OK', resolve }; });
    },
    closeDlg(result) {
      const r = this.dlg.resolve; const v = this.dlg.value; const input = this.dlg.input;
      if (result && this.dlg.required && !v.trim()) { this.notify('Remarks are mandatory', 'error'); return; }
      this.dlg = { ...this.dlg, open: false, resolve: null };
      if (r) r(result ? (input ? v.trim() : true) : (input ? null : false));
    },
  };
}
