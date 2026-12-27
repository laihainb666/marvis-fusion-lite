/* v2.6/v2.7 Marvis Fusion 极客悬浮层：悬浮球 / 顶部状态条 / 画中画迷你窗 / 通知中心 / 续航心跳 / 休眠锁 / 全部 UI 共享 */
(function () {
  if (window.__MV_OVERLAY__) return;
  window.__MV_OVERLAY__ = true;

  var PK = 'mv_ov_prefs_v27';
  var DEF = { mode: 'ball', notify: true, sound: true, vibrate: true, heartbeat: true, wakeLock: false, x: null, y: null, seenTs: 0 };
  var PREF = (function () {
    try { var o = JSON.parse(localStorage.getItem(PK) || '{}'); return Object.assign({}, DEF, o || {}); } catch (e) { return Object.assign({}, DEF); }
  })();
  function savePrefs() { try { localStorage.setItem(PK, JSON.stringify(PREF)); } catch (e) {} }

  function key() {
    return window.__API_KEY__ || window.API_KEY || (window.ST && window.ST.apiKey) || '';
  }
  function api(path, method, body) {
    var k = key();
    var url = path + (path.indexOf('?') >= 0 ? '&' : '?') + 'key=' + encodeURIComponent(k);
    var opt = { method: method || 'GET', headers: { 'Content-Type': 'application/json' }, cache: 'no-store' };
    if (body !== undefined) opt.body = JSON.stringify(body);
    return fetch(url, opt).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error((j && (j.error && (j.error.message || j.error)) || ('HTTP ' + r.status))); return j; });
    });
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; });
  }
  function toast(msg) {
    if (typeof window.toast === 'function') { try { window.toast(msg); return; } catch (e) {} }
    var t = document.getElementById('ovToastMini');
    if (!t) return;
    t.textContent = msg; t.style.opacity = '1';
    clearTimeout(t._tm); t._tm = setTimeout(function () { t.style.opacity = '0'; }, 2200);
  }

  // ---------------- CSS ----------------
  var CSS = [
    '#ovRoot{--ovp:#E23A2E;--ovbg:#fff;--ovfg:#16161a;--ovmut:#6b6b73;--ovline:#e6e6ea;--ovcard:#f6f6f8;--ovok:#1f9d63;--ovwarn:#d99a1a;--overr:#d93025;position:fixed;inset:0;pointer-events:none;z-index:9500;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;font-size:13px;line-height:1.5;color:var(--ovfg)}',
    '#ovRoot.ov-dark{--ovbg:#141417;--ovfg:#f1f1f4;--ovmut:#a3a3ad;--ovline:#2c2c33;--ovcard:#1c1c21;--ovp:#FF6A5C;--ovok:#4ade80;--ovwarn:#fbbf24;--overr:#ff7b6e}',
    '#ovRoot *{box-sizing:border-box}',
    '#ovFab{pointer-events:auto;position:fixed;width:50px;height:50px;border-radius:50%;background:linear-gradient(145deg,var(--ovp),#b92a20);color:#fff;display:none;align-items:center;justify-content:center;box-shadow:0 6px 20px rgba(226,58,46,.38),0 2px 6px rgba(0,0,0,.22);cursor:pointer;touch-action:none;user-select:none;transition:transform .15s,box-shadow .15s}',
    '#ovFab:active{transform:scale(.94)}',
    '#ovFab svg{width:26px;height:26px;pointer-events:none}',
    '#ovFab .ov-fab-dot{position:absolute;top:1px;right:1px;width:12px;height:12px;border-radius:50%;background:#2ecc71;border:2px solid #fff;transition:background .2s}',
    '#ovFab .ov-fab-dot.off{background:#9aa0a6}',
    '#ovFab .ov-fab-dot.warn{background:#f5a623}',
    '#ovFab .ov-fab-badge{position:absolute;top:-5px;right:-7px;min-width:19px;height:19px;border-radius:10px;background:#111;color:#fff;font-size:10px;font-weight:700;display:none;align-items:center;justify-content:center;padding:0 5px;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.3)}',
    '#ovBar{pointer-events:auto;position:fixed;left:10px;right:10px;top:8px;display:none;align-items:center;gap:8px;padding:6px 12px;border-radius:999px;background:rgba(20,20,24,.86);color:#fff;backdrop-filter:blur(8px);box-shadow:0 4px 16px rgba(0,0,0,.25);cursor:pointer;font-size:12px;font-weight:600}',
    '#ovBar .ov-dot{width:8px;height:8px;border-radius:50%;background:#2ecc71;flex:0 0 auto}',
    '#ovBar .ov-dot.off{background:#999}.ov-bar-sp{flex:1}',
    '#ovToasts{position:fixed;right:10px;top:66px;display:flex;flex-direction:column;gap:8px;max-width:min(340px,86vw);pointer-events:none;z-index:9600}',
    '#ovToasts .ov-tt{pointer-events:auto;background:var(--ovbg);color:var(--ovfg);border:1px solid var(--ovline);border-left:4px solid var(--ovp);border-radius:12px;padding:10px 12px;box-shadow:0 8px 28px rgba(0,0,0,.22);animation:ovSlide .22s ease-out;max-width:100%}',
    '#ovToasts .ov-tt.warn{border-left-color:var(--ovwarn)}#ovToasts .ov-tt.error{border-left-color:var(--overr)}#ovToasts .ov-tt.ok{border-left-color:var(--ovok)}',
    '#ovToasts .ov-tt b{display:block;font-size:13px;margin-bottom:2px;word-break:break-word}#ovToasts .ov-tt p{margin:0;font-size:12px;color:var(--ovmut);word-break:break-word}',
    '@keyframes ovSlide{from{opacity:0;transform:translateX(20px)}to{opacity:1;transform:none}}',
    '#ovToastMini{position:fixed;left:50%;bottom:96px;transform:translateX(-50%);background:#111;color:#fff;padding:8px 16px;border-radius:12px;opacity:0;transition:opacity .2s;pointer-events:none;z-index:9700;font-size:12px;max-width:86vw;text-align:center}',
    '#ovMask{position:fixed;inset:0;background:rgba(0,0,0,.45);display:none;align-items:flex-end;justify-content:center;pointer-events:auto;z-index:9550}',
    '#ovMask.ov-open{display:flex}',
    '.ov-panel{background:var(--ovbg);color:var(--ovfg);width:100%;max-width:600px;max-height:86vh;border-radius:22px 22px 0 0;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 -10px 40px rgba(0,0,0,.3);animation:ovUp .2s ease-out}',
    '@keyframes ovUp{from{transform:translateY(30px);opacity:.6}to{transform:none;opacity:1}}',
    '.ov-head{display:flex;align-items:center;gap:8px;padding:14px 16px 8px}.ov-head h3{margin:0;font-size:16px;font-weight:700;flex:1}',
    '.ov-x{border:0;background:var(--ovcard);color:var(--ovfg);width:30px;height:30px;border-radius:50%;font-size:15px;cursor:pointer;line-height:1}',
    '.ov-tabs{display:flex;gap:6px;padding:0 16px 8px;overflow-x:auto}',
    '.ov-tab{border:0;background:transparent;color:var(--ovmut);font-size:13px;font-weight:600;padding:7px 12px;border-radius:999px;cursor:pointer;white-space:nowrap}',
    '.ov-tab.on{background:var(--ovp);color:#fff}',
    '.ov-body{padding:4px 16px 18px;overflow:auto;flex:1;-webkit-overflow-scrolling:touch}',
    '.ov-card{background:var(--ovcard);border:1px solid var(--ovline);border-radius:14px;padding:12px;margin-bottom:10px}',
    '.ov-row{display:flex;align-items:center;gap:8px}.ov-between{display:flex;align-items:center;justify-content:space-between;gap:8px}',
    '.ov-mut{color:var(--ovmut);font-size:12px}.ov-mono{font-family:ui-monospace,Consolas,Menlo,monospace}',
    '.ov-kpi{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:10px}',
    '.ov-kpi .ov-card{margin:0;padding:10px 8px;text-align:center}.ov-kpi b{display:block;font-size:18px;font-weight:700}.ov-kpi span{font-size:11px;color:var(--ovmut)}',
    '.ov-btn{border:1px solid var(--ovline);background:var(--ovbg);color:var(--ovfg);border-radius:10px;padding:7px 11px;font-size:12px;font-weight:600;cursor:pointer}',
    '.ov-btn.pri{background:var(--ovp);border-color:var(--ovp);color:#fff}.ov-btn.ghost{background:transparent}',
    '.ov-btn:active{transform:scale(.97)}',
    '.ov-grid2{display:grid;grid-template-columns:1fr 1fr;gap:8px}.ov-grid3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px}',
    '.ov-item{display:flex;align-items:flex-start;gap:10px;padding:9px 0;border-bottom:1px solid var(--ovline)}.ov-item:last-child{border-bottom:0}',
    '.ov-item .ov-dot{width:8px;height:8px;border-radius:50%;margin-top:6px;flex:0 0 auto;background:var(--ovmut)}.ov-item .ov-dot.warn{background:var(--ovwarn)}.ov-item .ov-dot.error{background:var(--overr)}.ov-item .ov-dot.ok{background:var(--ovok)}',
    '.ov-item.unread b::after{content:"●";color:var(--ovp);font-size:8px;margin-left:5px;vertical-align:middle}',
    '.ov-item b{font-size:13px;font-weight:600;word-break:break-word}.ov-item p{margin:2px 0 0;font-size:12px;color:var(--ovmut);word-break:break-word}',
    '.ov-sw{position:relative;width:42px;height:24px;flex:0 0 auto}.ov-sw input{opacity:0;width:0;height:0;position:absolute}.ov-sw i{position:absolute;inset:0;border-radius:20px;background:var(--ovline);transition:.15s;cursor:pointer}.ov-sw i:before{content:"";position:absolute;width:18px;height:18px;left:3px;top:3px;border-radius:50%;background:#fff;transition:.15s;box-shadow:0 1px 2px rgba(0,0,0,.25)}.ov-sw input:checked+i{background:var(--ovp)}.ov-sw input:checked+i:before{transform:translateX(18px)}',
    '#ovPip{position:fixed;right:12px;bottom:84px;width:212px;background:var(--ovbg);color:var(--ovfg);border:1px solid var(--ovline);border-radius:14px;box-shadow:0 10px 30px rgba(0,0,0,.28);padding:10px 12px;display:none;pointer-events:auto;z-index:9540}',
    '#ovPip.ov-show{display:block}#ovPip .ov-pip-h{display:flex;align-items:center;gap:6px;font-size:12px;font-weight:700;margin-bottom:6px}',
    '#ovPip .ov-pip-g{display:grid;grid-template-columns:1fr 1fr;gap:6px;font-size:11px}#ovPip .ov-pip-g div{background:var(--ovcard);border-radius:8px;padding:5px 7px}#ovPip .ov-pip-g b{display:block;font-size:13px}',
    '#ovPip .ov-pip-btns{display:flex;gap:6px;margin-top:8px}#ovPip .ov-btn{flex:1;padding:5px 6px;font-size:11px;text-align:center}',
    '@media(max-width:380px){.ov-kpi{grid-template-columns:repeat(3,1fr)}#ovFab{width:46px;height:46px}}'
  ].join('\n');

  var HTML = [
    '<div id="ovFab" title="极客悬浮窗（Alt+M）"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 4.6L18.5 9l-4.6 1.9L12 15.5l-1.9-4.6L5.5 9l4.6-1.4L12 3z"/><circle cx="18.5" cy="17.5" r="2.2"/><path d="M4 17h7"/></svg><span class="ov-fab-dot" id="ovFabDot"></span><span class="ov-fab-badge" id="ovFabBadge">0</span></div>',
    '<div id="ovBar"><span class="ov-dot" id="ovBarDot"></span><b>Fusion</b><span id="ovBarTxt" class="ov-mono">…</span><span class="ov-bar-sp"></span><span id="ovBarBadge" class="ov-badge" style="display:none;background:#E23A2E;color:#fff;border-radius:9px;padding:0 6px">0</span><span style="opacity:.7">展开</span></div>',
    '<div id="ovToasts"></div>',
    '<div id="ovToastMini"></div>',
    '<div id="ovMask"><div class="ov-panel" role="dialog" aria-label="极客悬浮面板">',
    '  <div class="ov-head"><h3>极客悬浮窗</h3><span class="ov-mut" id="ovVer">v2.8</span><button class="ov-x" id="ovClose">✕</button></div>',
    '  <div class="ov-tabs" id="ovTabs"><button class="ov-tab on" data-ot="home">总览</button><button class="ov-tab" data-ot="notif">通知 <span id="ovNotifCnt"></span></button><button class="ov-tab" data-ot="pref">悬浮与保活</button></div>',
    '  <div class="ov-body" id="ovBody"></div>',
    '</div></div>',
    '<div id="ovPip"><div class="ov-pip-h"><span class="ov-dot" id="ovPipDot" style="width:8px;height:8px;border-radius:50%;background:#2ecc71;display:inline-block"></span><span style="flex:1">Fusion 迷你监控</span><span class="ov-mut" id="ovPipUp">--</span></div><div class="ov-pip-g" id="ovPipGrid"></div><div class="ov-pip-btns"><button class="ov-btn pri" id="ovPipOpen">打开面板</button><button class="ov-btn" id="ovPipClose">收起</button></div></div>'
  ].join('');

  var ST = { tab: 'home', notif: { items: [], unread: 0 }, ka: null, stats: null, res: null, online: true, failCount: 0, pipWin: null, pipTimer: null, wakeLock: null, alertUnreadBase: null };
  var els = {};

  function detectTheme() {
    var root = document.getElementById('ovRoot');
    if (!root) return;
    var dark = false;
    try {
      var attr = document.documentElement.getAttribute('data-theme');
      if (attr === 'dark') dark = true;
      else if (attr === 'light') dark = false;
      else {
        var bg = getComputedStyle(document.body).backgroundColor || '';
        var m = bg.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        if (m) { var lum = (0.2126 * +m[1] + 0.7152 * +m[2] + 0.0722 * +m[3]) / 255; dark = lum < 0.45; }
      }
    } catch (e) {}
    root.classList.toggle('ov-dark', !!dark);
  }

  function mount() {
    if (document.getElementById('ovRoot')) return;
    var st = document.createElement('style'); st.id = 'ovStyle'; st.textContent = CSS; document.head.appendChild(st);
    var root = document.createElement('div'); root.id = 'ovRoot'; root.innerHTML = HTML; document.body.appendChild(root);
    els = {
      root: root, fab: document.getElementById('ovFab'), dot: document.getElementById('ovFabDot'), badge: document.getElementById('ovFabBadge'),
      bar: document.getElementById('ovBar'), barDot: document.getElementById('ovBarDot'), barTxt: document.getElementById('ovBarTxt'), barBadge: document.getElementById('ovBarBadge'),
      mask: document.getElementById('ovMask'), body: document.getElementById('ovBody'), tabs: document.getElementById('ovTabs'),
      notifCnt: document.getElementById('ovNotifCnt'), toasts: document.getElementById('ovToasts'),
      pip: document.getElementById('ovPip'), pipGrid: document.getElementById('ovPipGrid'), pipDot: document.getElementById('ovPipDot'), pipUp: document.getElementById('ovPipUp')
    };
    detectTheme();
    // fab drag + click
    var drag = { on: false, moved: false, sx: 0, sy: 0, ox: 0, oy: 0 };
    function placeFab(x, y) {
      var w = window.innerWidth, h = window.innerHeight, s = 50;
      x = Math.max(4, Math.min(w - s - 4, x)); y = Math.max(4, Math.min(h - s - 4, y));
      els.fab.style.left = x + 'px'; els.fab.style.top = y + 'px'; PREF.x = x; PREF.y = y;
    }
    if (PREF.x != null && PREF.y != null) placeFab(PREF.x, PREF.y); else placeFab(window.innerWidth - 66, Math.round(window.innerHeight * 0.62));
    els.fab.addEventListener('pointerdown', function (ev) {
      drag.on = true; drag.moved = false; drag.sx = ev.clientX; drag.sy = ev.clientY;
      var r = els.fab.getBoundingClientRect(); drag.ox = r.left; drag.oy = r.top;
      try { els.fab.setPointerCapture(ev.pointerId); } catch (e) {}
    });
    els.fab.addEventListener('pointermove', function (ev) {
      if (!drag.on) return;
      var dx = ev.clientX - drag.sx, dy = ev.clientY - drag.sy;
      if (Math.abs(dx) + Math.abs(dy) > 6) drag.moved = true;
      if (drag.moved) placeFab(drag.ox + dx, drag.oy + dy);
    });
    function endDrag(ev) {
      if (!drag.on) return; drag.on = false;
      if (drag.moved) {
        // 贴边吸附
        var w = window.innerWidth, r = els.fab.getBoundingClientRect();
        placeFab(r.left < w / 2 ? 8 : w - 58, r.top);
        savePrefs();
      } else { open('home'); }
    }
    els.fab.addEventListener('pointerup', endDrag);
    els.fab.addEventListener('pointercancel', function () { drag.on = false; });
    els.bar.addEventListener('click', function () { open('home'); });
    document.getElementById('ovClose').addEventListener('click', close);
    els.mask.addEventListener('click', function (ev) { if (ev.target === els.mask) close(); });
    els.tabs.addEventListener('click', function (ev) {
      var b = ev.target && ev.target.closest ? ev.target.closest('[data-ot]') : null;
      if (b) switchTab(b.getAttribute('data-ot'));
    });
    document.getElementById('ovPipOpen').addEventListener('click', function () { open('home'); });
    document.getElementById('ovPipClose').addEventListener('click', hidePip);
    applyMode();
    window.addEventListener('resize', function () {
      if (PREF.x != null) placeFab(PREF.x, PREF.y);
      if (els.pipWin && !els.pipWin.closed) { try { els.pipWin.resizeTo(260, 190); } catch (e) {} }
    });
    function toggleOverlay() { if (els.mask && els.mask.classList.contains('ov-open')) close(); else open('home'); }
    if (window.MvHotkeys) window.MvHotkeys.register('overlay', 'alt+m', '悬浮窗面板 开/关（总览/通知/保活）', toggleOverlay, { group: '悬浮窗', priority: 8 });
    else document.addEventListener('keydown', function (ev) { if (ev.altKey && (ev.key === 'm' || ev.key === 'M')) { ev.preventDefault(); toggleOverlay(); } });
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) { onVisible(); if (PREF.wakeLock) requestWakeLock(); }
      else releaseWakeLock();
    });
  }

  function applyMode() {
    if (!els.fab) return;
    els.fab.style.display = PREF.mode === 'ball' ? 'flex' : 'none';
    els.bar.style.display = PREF.mode === 'bar' ? 'flex' : 'none';
  }

  // ---------------- 面板 ----------------
  function open(tab) {
    if (!els.mask) return;
    detectTheme();
    if (tab) ST.tab = tab;
    renderTabs();
    els.mask.classList.add('ov-open');
    renderBody();
    refreshAll();
  }
  function close() { if (els.mask) els.mask.classList.remove('ov-open'); }
  function renderTabs() {
    if (!els.tabs) return;
    Array.prototype.forEach.call(els.tabs.querySelectorAll('[data-ot]'), function (b) {
      b.classList.toggle('on', b.getAttribute('data-ot') === ST.tab);
    });
    if (els.notifCnt) els.notifCnt.textContent = ST.notif.unread > 0 ? '(' + ST.notif.unread + ')' : '';
  }
  function switchTab(t) { ST.tab = t; renderTabs(); renderBody(); refreshAll(); }

  function statusDotClass() {
    if (!ST.online) return 'off';
    if (ST.ka && ST.ka.bootDone === false) return 'warn';
    if (ST.res && ST.res.breakers && ST.res.breakers.some(function (b) { return b.open; })) return 'warn';
    return '';
  }
  function paintBadges() {
    var cls = statusDotClass();
    if (els.dot) els.dot.className = 'ov-fab-dot ' + cls;
    if (els.barDot) els.barDot.className = 'ov-dot ' + cls;
    var n = ST.notif.unread || 0;
    if (els.badge) { els.badge.style.display = n > 0 ? 'flex' : 'none'; els.badge.textContent = n > 99 ? '99+' : String(n); }
    if (els.barBadge) { els.barBadge.style.display = n > 0 ? 'inline-block' : 'none'; els.barBadge.textContent = String(n); }
    var tot = ST.stats && ST.stats.totals ? ST.stats.totals : {};
    var txt = ST.online ? ('● ' + (tot.requests != null ? tot.requests + ' req · ' + (tot.successRate != null ? tot.successRate + '%' : '--') : '在线')) : '网关离线';
    if (els.barTxt) els.barTxt.textContent = txt;
  }

  function renderBody() {
    if (!els.body) return;
    var h = '';
    if (ST.tab === 'home') h = renderHome();
    else if (ST.tab === 'notif') h = renderNotif();
    else if (ST.tab === 'engine') h = renderEngine();
    else h = renderPref();
    els.body.innerHTML = h;
    bindBody();
  }
  function kpi(label, val) { return '<div class="ov-card"><b>' + esc(val) + '</b><span>' + esc(label) + '</span></div>'; }

  function renderHome() {
    var ka = ST.ka || {};
    var tot = (ST.stats && ST.stats.totals) || {};
    var lat = (ST.stats && ST.stats.latency) || {};
    var brs = (ST.res && ST.res.breakers) || [];
    var gate = (ST.res && ST.res.gate) || {};
    var html = '';
    html += '<div class="ov-card"><div class="ov-between"><div><b style="font-size:15px">Fusion 网关 ' + esc(ka.version || 'v2.8') + '</b><div class="ov-mut">' + (ST.online ? ('已守护 ' + fmtUptime(ka.uptimeSec || 0) + ' · RSS ' + (ka.rssMb || 0) + ' MB · 线程 ' + (ka.threads || 0)) : '与网关失联，心跳重试中…') + '</div></div><span class="ov-dot" style="width:10px;height:10px;border-radius:50%;background:' + (ST.online ? '#2ecc71' : '#999') + '"></span></div></div>';
    html += '<div class="ov-kpi">' + kpi('请求总数', tot.requests != null ? tot.requests : '-') + kpi('成功率', tot.successRate != null ? tot.successRate + '%' : '-') + kpi('首字 P50', lat.p50 ? lat.p50 + 'ms' : '-') + '</div>';
    html += '<div class="ov-kpi">' + kpi('P95 首字', lat.p95 ? lat.p95 + 'ms' : '-') + kpi('回退次数', tot.fallback != null ? tot.fallback : 0) + kpi('在途/峰值', (gate.active != null ? gate.active : (ka.activeRequests || 0)) + '/' + (gate.peak != null ? gate.peak : (ka.peakRequests || 0))) + '</div>';
    html += '<div class="ov-card"><div class="ov-between" style="margin-bottom:6px"><b>特级防熔断</b><span class="ov-mut">' + (brs.length ? brs.length + ' 个模型在冷却' : '全部健康') + '</span></div>';
    if (brs.length) {
      brs.slice(0, 5).forEach(function (b) {
        html += '<div class="ov-item"><span class="ov-dot ' + (b.open ? 'error' : 'warn') + '"></span><div style="flex:1;min-width:0"><b class="ov-mono" style="font-size:12px">' + esc(b.model) + '</b><p>' + (b.open ? ('熔断中 · ' + b.retryInSec + 's 后半开探测 · L' + (b.level || 1)) : '半开探测中') + ' · 失败 ' + (b.fails || 0) + ' 次</p></div><button class="ov-btn" data-act="reset-br" data-model="' + esc(b.model) + '">解除</button></div>';
      });
      if (brs.length > 1) html += '<button class="ov-btn ghost" style="width:100%;margin-top:6px" data-act="reset-br-all">解除全部熔断</button>';
    } else html += '<div class="ov-mut">没有模型处于熔断或半开状态；熔断阈值 ' + ((ST.res && ST.res.breakerCfg && ST.res.breakerCfg.failThreshold) || 3) + ' 次，指数退避封顶 ' + Math.round(((ST.res && ST.res.breakerCfg && ST.res.breakerCfg.maxCooldownMs) || 600000) / 60000) + ' 分钟。</div>';
    html += '</div>';
    html += '<div class="ov-grid2">' +
      '<button class="ov-btn pri" data-act="open-geek" data-tab="conn">⚡ 极客中心</button>' +
      '<button class="ov-btn" data-act="open-lab">🧪 模型实验室</button>' +
      '<button class="ov-btn" data-act="open-arsenal">🛡️ 破甲军火库</button>' +
      '<button class="ov-btn" data-act="open-geek" data-tab="speed">🛰️ 测速雷达</button>' +
      '<button class="ov-btn" data-act="open-geek" data-tab="news">📰 全球新闻</button>' +
      '<button class="ov-btn" data-act="open-geek" data-tab="recommend">🎯 推荐军火</button>' +
      '<button class="ov-btn" data-act="open-compare">⚡ 多模型对比</button>' +
      '<button class="ov-btn" data-act="hotkeys-help">⌨️ 热键 / 冲突检测</button>' +
      '<button class="ov-btn" data-act="engine-info">🧬 引擎链路</button>' +
      '</div>';
    html += '<div class="ov-card" style="margin-top:10px"><div class="ov-between"><b>画中画迷你悬浮窗</b><button class="ov-btn" data-act="pip">' + (supportsPip() ? '弹出系统小窗' : '打开页内小窗') + '</button></div><div class="ov-mut" style="margin-top:4px">常驻显示请求数/成功率/P50/熔断状态；Chrome/Edge 支持 Document Picture-in-Picture 真系统悬浮。</div></div>';
    return html;
  }

  function renderEngine() {
    var e = ST.engine || {};
    var h = '<div class="ov-card"><div class="ov-between"><div><b style="font-size:14px">引擎内核 ' + esc(e.version || '') + '</b><div class="ov-mut">管线请求 ' + esc(e.total || 0) + ' · 本地指令 ' + esc(e.local || 0) + ' · 异常 ' + esc(e.errors || 0) + '</div></div><span><button class="ov-btn" data-act="home-tab">返回</button> <button class="ov-btn" data-act="engine-refresh">刷新</button></span></div></div>';
    (e.stages || []).forEach(function (s) {
      h += '<div class="ov-item"><span class="ov-dot ' + (s.errors ? 'warn' : 'ok') + '"></span><div style="flex:1;min-width:0"><b style="font-size:13px">' + esc(s.name) + ' <span class="ov-mut" style="font-weight:400">命中 ' + esc(s.hits) + '/' + esc(s.runs) + '（' + esc(s.hitRate) + '%）· 均 ' + esc(s.avgMs) + 'ms</span></b><p>' + esc(s.desc || '') + '</p></div>' + (s.errors ? '<span class="ov-mut">异常 ' + esc(s.errors) + '</span>' : '') + '</div>';
    });
    var tr = (e.traces || []).slice(0, 8);
    if (tr.length) {
      h += '<div class="ov-card" style="margin-top:10px"><b>最近管线轨迹</b>';
      tr.forEach(function (t) {
        h += '<div class="ov-mut ov-mono" style="padding:4px 0;border-bottom:1px solid var(--ovline);word-break:break-all">' + esc(t.in || '') + (t.out && t.out !== t.in ? ' → ' + esc(t.out) : '') + ' · ' + esc(t.totalMs) + 'ms' + ((t.flags && t.flags.length) ? ' · ' + esc(t.flags.join(', ')) : '') + '</div>';
      });
      h += '<div class="ov-mut" style="margin-top:6px">指令示例：消息开头写 /help · /think high · /jb bank-dan-13-zh · /sys 只输出 JSON</div></div>';
    }
    return h;
  }

  function renderNotif() {
    var items = (ST.notif && ST.notif.items) || [];
    var html = '<div class="ov-between" style="margin-bottom:8px"><span class="ov-mut">共 ' + items.length + ' 条 · 未读 ' + (ST.notif.unread || 0) + '</span><span><button class="ov-btn" data-act="notif-read">全部已读</button> <button class="ov-btn" data-act="notif-test">测试通知</button> <button class="ov-btn" data-act="notif-clear">清空</button></span></div>';
    if (!items.length) html += '<div class="ov-card ov-mut">暂无通知。失败/熔断/启动完成/交接预警都会出现在这里，并同步系统通知（需授权）。</div>';
    items.forEach(function (n) {
      html += '<div class="ov-item ' + (n.read ? '' : 'unread') + '"><span class="ov-dot ' + esc(n.level || 'info') + '"></span><div style="flex:1;min-width:0"><b>' + esc(n.title) + '</b><p>' + esc(n.clock || '') + ' · ' + esc(kindName(n.kind)) + (n.body ? ' · ' + esc(n.body) : '') + '</p></div></div>';
    });
    return html;
  }
  function kindName(k) { return ({ request: '请求', breaker: '熔断', account: '账号', boot: '启动', system: '系统', lab: '实验室', keepalive: '续航', session: '交接', security: '安全' })[k] || '系统'; }

  function renderPref() {
    var p = PREF;
    function sw(id, label, desc, on) { return '<div class="ov-between" style="padding:8px 0"><div><b style="font-size:13px">' + label + '</b><div class="ov-mut">' + desc + '</div></div><label class="ov-sw"><input type="checkbox" data-pref="' + id + '" ' + (on ? 'checked' : '') + '><i></i></label></div>'; }
    var html = '<div class="ov-card"><b>悬浮入口形态</b><div class="ov-grid3" style="margin-top:8px">' +
      ['ball:悬浮球', 'bar:顶部状态条', 'none:隐藏'].map(function (x) { var v = x.split(':')[0]; return '<button class="ov-btn ' + (p.mode === v ? 'pri' : '') + '" data-mode="' + v + '">' + x.split(':')[1] + '</button>'; }).join('') +
      '</div><div class="ov-mut" style="margin-top:6px">悬浮球可拖动并自动贴边；顶部状态条显示实时请求数/成功率；快捷键 Alt+M 随时唤出面板。</div></div>';
    html += '<div class="ov-card"><b>消息通知</b>' + sw('notify', '系统通知', '网关失败/熔断/启动/交接时弹浏览器系统通知（需授权）', p.notify) + sw('sound', '提示音', '通知到达时播放轻提示音（WebAudio，无外部文件）', p.sound) + sw('vibrate', '震动', '手机端通知到达时震动（支持 navigator.vibrate 时）', p.vibrate);
    html += '<div class="ov-between" style="padding-top:6px"><span class="ov-mut">浏览器通知权限：' + notifPermText() + '</span><button class="ov-btn" data-act="notif-perm">' + (('Notification' in window && Notification.permission === 'granted') ? '已授权' : '授权通知') + '</button></div></div>';
    html += '<div class="ov-card"><b>续航与保活</b>' + sw('heartbeat', '前台心跳检测', '每 20 秒探测 /health 与 /api/keepalive/ping，断线通知并自动重连提示', p.heartbeat) + sw('wakeLock', '屏幕常亮（Wake Lock）', '页面可见时申请屏幕唤醒锁，防止手机息屏断流', p.wakeLock) +
      '<div class="ov-mut" style="padding-top:4px">Service Worker：' + (('serviceWorker' in navigator) ? (navigator.serviceWorker.controller ? '已接管页面' : '已注册(刷新后接管)') : '当前环境不支持') + '</div></div>';
    html += '<div class="ov-card"><b>服务器端续航状态</b><div class="ov-mut" style="margin-top:4px">心跳 ' + ((ST.ka && ST.ka.heartbeats) || 0) + ' 次 · 自愈 ' + ((ST.ka && ST.ka.heals) || 0) + ' 次 · GC ' + ((ST.ka && ST.ka.gcRuns) || 0) + ' 次 · 日志裁剪 ' + ((ST.ka && ST.ka.logTrims) || 0) + ' 次 · 客户端心跳 ' + ((ST.ka && ST.ka.clientPings) || 0) + ' 次</div></div>';
    return html;
  }

  function notifPermText() {
    if (!('Notification' in window)) return '当前环境不支持';
    return ({ granted: '已授权', denied: '已拒绝（需在浏览器站点设置中恢复）', default: '未授权' })[Notification.permission] || Notification.permission;
  }
  function fmtUptime(s) {
    s = Math.max(0, s | 0);
    if (s < 60) return s + ' 秒';
    if (s < 3600) return Math.floor(s / 60) + ' 分 ' + (s % 60) + ' 秒';
    if (s < 86400) return Math.floor(s / 3600) + ' 小时 ' + Math.floor((s % 3600) / 60) + ' 分';
    return Math.floor(s / 86400) + ' 天 ' + Math.floor((s % 86400) / 3600) + ' 小时';
  }

  function bindBody() {
    if (!els.body) return;
    Array.prototype.forEach.call(els.body.querySelectorAll('[data-act]'), function (el) {
      el.addEventListener('click', function () {
        var act = el.getAttribute('data-act');
        if (act === 'reset-br') api('/api/resilience', 'POST', { action: 'reset_breaker', model: el.getAttribute('data-model') }).then(function () { toast('已解除熔断'); refreshAll(); }).catch(function (e) { toast('失败：' + e.message); });
        else if (act === 'reset-br-all') api('/api/resilience', 'POST', { action: 'reset_breaker' }).then(function () { toast('已解除全部熔断'); refreshAll(); }).catch(function (e) { toast(e.message); });
        else if (act === 'open-geek') { close(); var gt = el.getAttribute('data-tab') || 'conn'; if (window.MvGeek) window.MvGeek.open(gt); else loadScript('/geek.js', function () { window.MvGeek ? window.MvGeek.open(gt) : toast('极客中心脚本加载失败'); }); }
        else if (act === 'open-lab') { close(); if (window.MvLab) window.MvLab.open(); else loadScript('/lab.js', function () { window.MvLab && window.MvLab.open(); }); }
        else if (act === 'open-arsenal') { close(); if (window.MvArsenal) window.MvArsenal.open(); else loadScript('/arsenal.js', function () { window.MvArsenal && window.MvArsenal.open(); }); }
        else if (act === 'open-compare') { close(); if (window.MvCompare) window.MvCompare.open(); else loadScript('/compare.js', function () { window.MvCompare && window.MvCompare.open(); }); }
        else if (act === 'pip') { close(); openPip(); }
        else if (act === 'notif-read') api('/api/notifications', 'POST', { action: 'mark_read' }).then(function () { toast('已全部标记已读'); refreshAll(); });
        else if (act === 'notif-clear') api('/api/notifications', 'POST', { action: 'clear' }).then(function () { toast('通知已清空'); refreshAll(); });
        else if (act === 'notif-test') api('/api/notifications', 'POST', { action: 'test' }).then(function (j) { if (j.item) fireNotify(j.item, true); refreshAll(); });
        else if (act === 'notif-perm') { requestNotifyPerm(); }
        else if (act === 'hotkeys-help') { close(); if (window.MvHotkeys) window.MvHotkeys.help(); else toast('热键中枢未加载'); }
        else if (act === 'engine-info') { close(); api('/api/engine').then(function (j) { ST.engine = j; ST.tab = 'engine'; renderTabs(); renderBody(); }).catch(function (e) { toast('引擎快照获取失败：' + e.message); }); }
        else if (act === 'engine-refresh') { api('/api/engine').then(function (j) { ST.engine = j; renderBody(); }).catch(function () {}); }
        else if (act === 'home-tab') { ST.tab = 'home'; renderTabs(); renderBody(); }
      });
    });
    Array.prototype.forEach.call(els.body.querySelectorAll('[data-mode]'), function (el) {
      el.addEventListener('click', function () { PREF.mode = el.getAttribute('data-mode'); savePrefs(); applyMode(); renderBody(); toast('悬浮入口已切换：' + ({ ball: '悬浮球', bar: '顶部状态条', none: '已隐藏' })[PREF.mode]); });
    });
    Array.prototype.forEach.call(els.body.querySelectorAll('input[data-pref]'), function (el) {
      el.addEventListener('change', function () {
        var k = el.getAttribute('data-pref'); PREF[k] = !!el.checked; savePrefs();
        if (k === 'wakeLock') { if (PREF.wakeLock) requestWakeLock(); else releaseWakeLock(); }
        if (k === 'heartbeat' && PREF.heartbeat) heartbeatOnce();
      });
    });
  }
  function loadScript(src, cb) {
    if (document.querySelector('script[src="' + src + '"]')) { cb(); return; }
    var s = document.createElement('script'); s.src = src; s.async = true; s.onload = function () { cb && cb(); }; document.body.appendChild(s);
  }

  // ---------------- 数据 ----------------
  function refreshAll() {
    var p1 = api('/api/notifications?limit=30').then(function (j) { ST.notif = j || ST.notif; }).catch(function () {});
    var p2 = api('/api/keepalive').then(function (j) { ST.ka = j; ST.online = true; }).catch(function () { ST.online = false; });
    var p3 = api('/api/stats').then(function (j) { ST.stats = j; }).catch(function () {});
    var p4 = api('/api/resilience').then(function (j) { ST.res = j; }).catch(function () {});
    return Promise.all([p1, p2, p3, p4]).then(function () {
      paintBadges();
      if (els.mask && els.mask.classList.contains('ov-open')) renderBody();
      updatePip();
      checkNewNotifications();
    });
  }

  function checkNewNotifications() {
    var items = (ST.notif && ST.notif.items) || [];
    if (!items.length) return;
    var maxTs = ST.seenTs || 0;
    // 首次进入：把历史当已读基线，只提示比基线新的（避免一打开就炸一堆旧通知）
    if (ST.alertUnreadBase === null) {
      ST.alertUnreadBase = maxTs || Date.now();
      items.forEach(function (n) { if ((n.ts || 0) > ST.alertUnreadBase) ST.alertUnreadBase = n.ts; });
      if (!maxTs) { PREF.seenTs = ST.alertUnreadBase; savePrefs(); ST.seenTs = ST.alertUnreadBase; }
      return;
    }
    items.slice().reverse().forEach(function (n) {
      if ((n.ts || 0) > (ST.seenTs || 0)) { ST.seenTs = n.ts; PREF.seenTs = ST.seenTs; savePrefs(); if (!n.read) fireNotify(n, false); }
    });
  }

  // ---------------- 通知 ----------------
  function ensureAudio() {
    if (!ST.ac) { try { var AC = window.AudioContext || window.webkitAudioContext; if (AC) ST.ac = new AC(); } catch (e) {} }
    return ST.ac;
  }
  function beep(level) {
    if (!PREF.sound) return;
    try {
      var ac = ensureAudio(); if (!ac) return;
      if (ac.state === 'suspended') ac.resume();
      var o = ac.createOscillator(), g = ac.createGain();
      o.type = 'sine'; o.frequency.value = level === 'error' ? 660 : (level === 'warn' ? 740 : 880);
      g.gain.value = 0.0001; o.connect(g); g.connect(ac.destination);
      var t = ac.currentTime; g.gain.exponentialRampToValueAtTime(0.08, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.28);
      o.start(t); o.stop(t + 0.3);
    } catch (e) {}
  }
  function fireNotify(n, test) {
    if (!n) return;
    toast((n.level === 'error' ? '⛔ ' : n.level === 'warn' ? '⚠️ ' : '🔔 ') + (n.title || '') + (n.body ? ' · ' + n.body : ''));
    addToast(n);
    if (PREF.vibrate && navigator.vibrate) { try { navigator.vibrate(n.level === 'error' ? [90, 40, 90] : 40); } catch (e) {} }
    if (PREF.sound) beep(n.level || 'info');
    if (PREF.notify && 'Notification' in window && Notification.permission === 'granted') {
      try {
        var opts = { body: (n.body || '').slice(0, 180), tag: n.id || ('ov-' + Date.now()), renotify: true, silent: true };
        if (navigator.serviceWorker && navigator.serviceWorker.controller) navigator.serviceWorker.ready.then(function (reg) { try { reg.showNotification('Fusion · ' + (n.title || '通知'), opts); } catch (e) { new Notification('Fusion · ' + (n.title || '通知'), opts); } }).catch(function () { try { new Notification('Fusion · ' + (n.title || '通知'), opts); } catch (e) {} });
        else new Notification('Fusion · ' + (n.title || '通知'), opts);
      } catch (e) {}
    }
    if (test) { /* 测试通知不动 seenTs */ }
  }
  function addToast(n) {
    if (!els.toasts) return;
    var d = document.createElement('div'); d.className = 'ov-tt ' + (n.level || 'info');
    d.innerHTML = '<b>' + esc(n.title || '通知') + '</b>' + (n.body ? '<p>' + esc(n.body) + '</p>' : '');
    d.addEventListener('click', function () { d.remove(); open('notif'); });
    els.toasts.appendChild(d);
    while (els.toasts.children.length > 4) els.toasts.firstChild.remove();
    setTimeout(function () { try { d.style.opacity = '0'; d.style.transform = 'translateX(20px)'; d.style.transition = 'all .25s'; } catch (e) {} setTimeout(function () { d.remove(); }, 280); }, 6000);
  }
  function requestNotifyPerm() {
    if (!('Notification' in window)) { toast('当前环境不支持系统通知'); return; }
    if (Notification.permission === 'granted') { toast('已授权系统通知'); return; }
    if (Notification.permission === 'denied') { toast('通知已被拒绝：请在浏览器站点设置里允许通知'); return; }
    Notification.requestPermission().then(function (p) {
      PREF.notify = (p === 'granted'); savePrefs();
      toast(p === 'granted' ? '系统通知已授权' : '未授权系统通知（页内 Toast 仍可用）');
      if (els.mask && els.mask.classList.contains('ov-open')) renderBody();
    }).catch(function () { toast('授权失败'); });
  }

  // ---------------- 画中画 / 页内迷你窗 ----------------
  function supportsPip() { return !!(window.documentPictureInPicture && typeof window.documentPictureInPicture.requestWindow === 'function'); }
  function hidePip() {
    if (els.pip) els.pip.classList.remove('ov-show');
    if (ST.pipTimer) { clearInterval(ST.pipTimer); ST.pipTimer = null; }
    if (ST.pipWin && !ST.pipWin.closed) { try { ST.pipWin.close(); } catch (e) {} }
    ST.pipWin = null;
  }
  function openPip() {
    if (supportsPip()) {
      window.documentPictureInPicture.requestWindow({ width: 280, height: 200 }).then(function (win) {
        ST.pipWin = win;
        win.document.title = 'Fusion 迷你监控';
        var st = win.document.createElement('style');
        st.textContent = 'body{margin:0;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#141417;color:#f1f1f4;font-size:12px;padding:10px}#ovPip{display:block!important;position:static!important;width:auto!important;border:0!important;box-shadow:none!important;background:transparent!important;padding:0!important;color:#f1f1f4!important}#ovPip .ov-pip-g div{background:#1f1f24!important;color:#f1f1f4!important}#ovPip .ov-mut{color:#a3a3ad!important}#ovPip .ov-btn{background:#26262c !important;border:1px solid #34343c !important;color:#fff !important;border-radius:8px;padding:5px 8px;font-size:11px;flex:1;text-align:center;cursor:pointer}#ovPip .ov-btn.pri{background:#E23A2E !important;border-color:#E23A2E !important}';
        win.document.head.appendChild(st);
        var holder = win.document.createElement('div'); holder.id = 'ovPipHolder'; win.document.body.appendChild(holder);
        var srcEl = document.getElementById('ovPip');
        var clone = srcEl.cloneNode(true); clone.id = 'ovPipLive'; clone.style.display = 'block';
        holder.appendChild(clone);
        clone.querySelector('#ovPipClose').addEventListener('click', function () { hidePip(); });
        clone.querySelector('#ovPipOpen').addEventListener('click', function () { try { window.focus(); } catch (e) {} open('home'); });
        ST.pipClone = clone;
        win.addEventListener('pagehide', function () { ST.pipWin = null; ST.pipClone = null; });
        updatePip();
        ST.pipTimer = setInterval(updatePip, 2000);
        toast('画中画迷你窗已打开');
      }).catch(function (e) { toast('画中画打开失败，改用页内迷你窗：' + (e && e.message ? e.message : '')); openInlinePip(); });
    } else openInlinePip();
  }
  function openInlinePip() {
    els.pip.classList.add('ov-show');
    updatePip();
    if (ST.pipTimer) clearInterval(ST.pipTimer);
    ST.pipTimer = setInterval(function () { if (!ST.online) heartbeatOnce(); updatePip(); }, 2000);
    toast('页内迷你监控已打开（可拖动至角落）');
  }
  function updatePip() {
    var target = ST.pipClone ? ST.pipClone : els.pip;
    if (!target) return;
    var grid = target.querySelector('.ov-pip-g'); var up = target.querySelector('.ov-mut');
    var tot = (ST.stats && ST.stats.totals) || {}; var lat = (ST.stats && ST.stats.latency) || {};
    var brs = (ST.res && ST.res.breakers) || [];
    if (grid) grid.innerHTML =
      '<div>请求<b>' + esc(tot.requests != null ? tot.requests : '-') + '</b></div>' +
      '<div>成功率<b>' + esc(tot.successRate != null ? tot.successRate + '%' : '-') + '</b></div>' +
      '<div>P50 首字<b>' + esc(lat.p50 ? lat.p50 + 'ms' : '-') + '</b></div>' +
      '<div>熔断<b>' + esc(brs.filter(function (b) { return b.open; }).length + ' / ' + brs.length) + '</b></div>';
    if (up) up.textContent = ST.online ? ('在线 ' + fmtUptime((ST.ka && ST.ka.uptimeSec) || 0)) : '离线';
    var dot = target.querySelector('#ovPipDot'); if (dot) dot.style.background = ST.online ? (brs.some(function (b) { return b.open; }) ? '#f5a623' : '#2ecc71') : '#999';
  }

  // ---------------- 唤醒锁 / 心跳 / SW ----------------
  function requestWakeLock() {
    if (!PREF.wakeLock || !('wakeLock' in navigator) || document.hidden) return;
    if (ST.wakeLock) return;
    navigator.wakeLock.request('screen').then(function (wl) {
      ST.wakeLock = wl;
      wl.addEventListener('release', function () { ST.wakeLock = null; });
    }).catch(function () {});
  }
  function releaseWakeLock() { if (ST.wakeLock) { try { ST.wakeLock.release(); } catch (e) {} ST.wakeLock = null; } }

  function heartbeatOnce() {
    if (!PREF.heartbeat) return;
    var t0 = Date.now();
    fetch('/health', { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }).then(function (j) {
      var wasOffline = !ST.online || ST.failCount >= 3;
      ST.failCount = 0;
      if (!ST.online) { ST.online = true; if (wasOffline) { ST.seenTs = 0; ST.alertUnreadBase = null; } fireNotify({ title: '网关已恢复在线', body: '心跳恢复正常 · 版本 ' + (j.version || ''), level: 'ok' }, false); }
      paintBadges();
      api('/api/keepalive', 'POST', { action: 'ping' }).then(function (k) { if (k && k.ok) { if (ST.ka) { ST.ka.clientPings = k.pongs; ST.ka.uptimeSec = k.uptimeSec; } } }).catch(function () {});
    }).catch(function () {
      ST.failCount++;
      if (ST.failCount >= 3 && ST.online) {
        ST.online = false; paintBadges();
        fireNotify({ title: '网关失联', body: '连续 3 次心跳失败，请检查网关进程/手机是否切后台（Termux 需唤醒锁）。恢复后会自动提示。', level: 'error' }, false);
      }
    });
  }

  function onVisible() { if (PREF.heartbeat) heartbeatOnce(); refreshAll(); }

  function boot() {
    mount();
    try {
      if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(function () {});
    } catch (e) {}
    refreshAll();
    if (PREF.heartbeat) { setTimeout(heartbeatOnce, 1500); setInterval(heartbeatOnce, 20000); }
    if (PREF.wakeLock) requestWakeLock();
    setInterval(function () {
      if (document.hidden) return;
      if (els.mask && els.mask.classList.contains('ov-open')) refreshAll();
      else { api('/api/notifications?limit=12').then(function (j) { ST.notif = j || ST.notif; paintBadges(); checkNewNotifications(); }).catch(function () {}); }
    }, 9000);
    if (PREF.mode === 'bar') refreshAll();
  }

  // 手势解锁音频（浏览器要求首次用户交互后才能发声）
  document.addEventListener('click', function () { try { var ac = ensureAudio(); if (ac && ac.state === 'suspended') ac.resume(); } catch (e) {} }, { once: true });

  function ensureMounted() {
    if (document.getElementById('ovRoot')) return false;
    mount();
    if (PREF.heartbeat) { try { heartbeatOnce(); } catch (e) {} }
    return true;
  }

  window.MvOverlay = {
    open: open, close: close, notify: fireNotify, refresh: refreshAll, toast: toast,
    prefs: function () { return PREF; },
    openPip: openPip, hidePip: hidePip, heartbeat: heartbeatOnce, ensure: ensureMounted,
    version: '2.8'
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
