/* v2.7 极客中心：连接模式 / 指纹伪装(20种) / 会话自动交接 + Codex WebSocket / 防熔断·闸门·续航·安全加固 / 测速雷达 / 全球新闻 / 推荐军火 / 新手·老手模式 */
(function () {
  if (window.MvGeek) return;
  function getKey() { return window.__API_KEY__ || window.API_KEY || (window.ST && window.ST.apiKey) || ''; }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function api(path, method, body) {
    var k = getKey();
    var url = path + (path.indexOf('?') >= 0 ? '&' : '?') + 'key=' + encodeURIComponent(k);
    var opt = { method: method || 'GET', headers: { 'Content-Type': 'application/json' }, cache: 'no-store' };
    if (body !== undefined) opt.body = JSON.stringify(body);
    return fetch(url, opt).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error((j && (j.error && (j.error.message || j.error) || j.error)) || ('HTTP ' + r.status)); return j; }); });
  }
  function toast(m) { if (window.MvOverlay && window.MvOverlay.toast) window.MvOverlay.toast(m); else if (typeof window.toast === 'function') window.toast(m); }
  function val(id) { var el = document.querySelector('#mvGeekMask #' + id); return el ? el.value : ''; }
  function chk(id) { var el = document.querySelector('#mvGeekMask #' + id); return !!(el && el.checked); }

  var LV_KEY = 'mv_geek_level_v27';
  var LEVEL = (function () { try { return localStorage.getItem(LV_KEY) || 'expert'; } catch (e) { return 'expert'; } })();

  var CSS = [
    '#mvGeekMask{position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:9640;display:none;align-items:flex-end;justify-content:center;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}',
    '#mvGeekMask.open{display:flex}',
    '.gk-panel{background:var(--surface,#fff);color:var(--on-surface,#16161a);width:100%;max-width:780px;height:94vh;border-radius:22px 22px 0 0;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 -10px 40px rgba(0,0,0,.35)}',
    'html[data-theme="dark"] .gk-panel{background:#131316;color:#f1f1f4}',
    '.gk-head{display:flex;align-items:center;gap:8px;padding:12px 16px 6px}.gk-head h2{margin:0;font-size:17px;font-weight:800;flex:1;color:var(--primary,#E23A2E)}',
    '.gk-x{border:0;background:rgba(128,128,128,.14);color:inherit;width:32px;height:32px;border-radius:50%;font-size:16px;cursor:pointer}',
    '.gk-lv{border:1px solid rgba(128,128,128,.3);background:transparent;color:inherit;border-radius:999px;font-size:11px;font-weight:700;padding:4px 10px;cursor:pointer;white-space:nowrap}',
    '.gk-lv.on{background:#1f9d63;border-color:#1f9d63;color:#fff}',
    '.gk-tabs{display:flex;gap:6px;padding:2px 16px 8px;overflow-x:auto;flex:0 0 auto}',
    '.gk-tab{border:0;background:rgba(128,128,128,.12);color:inherit;font-size:12.5px;font-weight:700;padding:7px 12px;border-radius:999px;cursor:pointer;white-space:nowrap}',
    '.gk-tab.on{background:var(--primary,#E23A2E);color:#fff}',
    '.gk-body{flex:1;overflow:auto;padding:4px 16px 24px;-webkit-overflow-scrolling:touch}',
    '.gk-card{background:rgba(128,128,128,.08);border:1px solid rgba(128,128,128,.16);border-radius:14px;padding:12px;margin-bottom:10px}',
    '.gk-card h3{margin:0 0 6px;font-size:14px;font-weight:800}',
    '.gk-mut{color:rgba(128,128,128,.95);font-size:12px;line-height:1.55}.gk-mono{font-family:ui-monospace,Consolas,Menlo,monospace}',
    '.gk-row{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:7px 0}',
    '.gk-grid2{display:grid;grid-template-columns:1fr 1fr;gap:8px}.gk-grid3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px}',
    '.gk-btn{border:0;border-radius:10px;padding:9px 13px;font-size:13px;font-weight:700;background:var(--primary,#E23A2E);color:#fff;cursor:pointer}',
    '.gk-btn.ghost{background:rgba(128,128,128,.14);color:inherit}.gk-btn.sm{padding:5px 9px;font-size:11.5px;border-radius:8px}.gk-btn:disabled{opacity:.5}',
    '.gk-inp{width:100%;border:1px solid rgba(128,128,128,.28);background:rgba(128,128,128,.07);color:inherit;border-radius:10px;padding:8px 10px;font-size:13px;outline:none;font-family:inherit}',
    '.gk-ta{width:100%;min-height:70px;border:1px solid rgba(128,128,128,.28);background:rgba(128,128,128,.07);color:inherit;border-radius:10px;padding:8px 10px;font-size:12px;outline:none;font-family:ui-monospace,Consolas,Menlo,monospace}',
    'html[data-theme="dark"] .gk-inp,html[data-theme="dark"] .gk-ta{background:#1c1c21;color:#f1f1f4}',
    '.gk-chip{display:inline-flex;align-items:center;height:28px;padding:0 10px;border-radius:8px;border:1px solid rgba(128,128,128,.28);background:transparent;color:inherit;font-size:12px;cursor:pointer;white-space:nowrap;margin:0 4px 4px 0}',
    '.gk-chip.on{background:var(--primary,#E23A2E);border-color:var(--primary,#E23A2E);color:#fff;font-weight:700}',
    '.gk-badge{display:inline-block;padding:1px 6px;border-radius:999px;font-size:10px;font-weight:700;margin-right:4px;background:rgba(128,128,128,.16)}',
    '.gk-badge.ok{background:rgba(31,157,99,.16);color:#1e9e57}.gk-badge.warn{background:rgba(217,154,26,.18);color:#b57e10}.gk-badge.no{background:rgba(217,48,37,.14);color:#d93025}',
    'html[data-theme="dark"] .gk-badge.ok{color:#5fdc95}html[data-theme="dark"] .gk-badge.warn{color:#f5c04a}html[data-theme="dark"] .gk-badge.no{color:#ff8a7d}',
    '.gk-mode{cursor:pointer;border-radius:12px;padding:10px;border:1.5px solid rgba(128,128,128,.2);margin-bottom:6px}',
    '.gk-mode.on{border-color:var(--primary,#E23A2E);background:rgba(226,58,46,.07)}',
    '.gk-mode b{font-size:13px}.gk-mode .gk-mut{margin-top:2px}',
    '.gk-kpi{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:10px}.gk-kpi .gk-card{margin:0;text-align:center;padding:9px 6px}.gk-kpi b{display:block;font-size:17px}.gk-kpi span{font-size:11px;color:rgba(128,128,128,.95)}',
    '.gk-news{display:block;text-decoration:none;color:inherit;padding:9px 0;border-bottom:1px solid rgba(128,128,128,.16)}.gk-news:last-child{border-bottom:0}',
    '.gk-news b{font-size:13.5px;line-height:1.45;display:block;font-weight:700}.gk-news .gk-mut{margin-top:2px}',
    '.gk-check{display:flex;gap:8px;padding:5px 0;font-size:12px;border-bottom:1px dashed rgba(128,128,128,.16)}.gk-check:last-child{border-bottom:0}',
    '.gk-ok{color:#1e9e57;font-weight:800}.gk-bad{color:#d93025;font-weight:800}',
    '.gk-list{max-height:320px;overflow:auto}',
    'body.gk-novice .gk-expert-only{display:none!important}',
    '.gk-note{background:rgba(226,58,46,.07);border-left:3px solid var(--primary,#E23A2E);padding:8px 10px;border-radius:8px;font-size:12px;margin-top:8px;line-height:1.55}',
    '@media(min-width:700px){.gk-grid2{grid-template-columns:1fr 1fr}}'
  ].join('\n');

  var TABS = [
    ['conn', '⚡ 连接模式', 'both'],
    ['fp', '🕶 指纹伪装', 'expert'],
    ['session', '🤝 自动交接 / Codex WS', 'both'],
    ['guard', '🛡 防熔断 · 续航 · 加固', 'expert'],
    ['speed', '🛰 测速雷达', 'both'],
    ['news', '📰 全球新闻', 'both'],
    ['recommend', '🎯 推荐军火', 'both']
  ];
  var ST = { tab: 'conn', data: {}, connPicked: null, fpCfg: null, newsCat: '全部', newsFresh: false, speedRes: null, speedSites: null, newsRes: null, newsSrc: null, guard: {}, session: null, codex: null, rec: null, geekLevel: LEVEL, busy: {} };

  function mount() {
    if (document.getElementById('mvGeekMask')) return;
    var st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
    var d = document.createElement('div'); d.id = 'mvGeekMask';
    d.innerHTML = '<div class="gk-panel" role="dialog" aria-label="极客中心"><div class="gk-head"><h2>⚡ 极客中心</h2><button class="gk-lv" id="gkLv"></button><button class="gk-x" id="gkClose">✕</button></div><div class="gk-tabs" id="gkTabs"></div><div class="gk-body" id="gkBody"></div></div>';
    document.body.appendChild(d);
    document.getElementById('gkClose').addEventListener('click', close);
    d.addEventListener('click', function (ev) { if (ev.target === d) close(); });
    document.getElementById('gkTabs').addEventListener('click', function (ev) {
      var b = ev.target.closest ? ev.target.closest('[data-gt]') : null;
      if (b) { ST.tab = b.getAttribute('data-gt'); render(); loadTab(ST.tab); }
    });
    document.getElementById('gkLv').addEventListener('click', function (ev) {
      ev.stopPropagation();
      ST.geekLevel = ST.geekLevel === 'expert' ? 'novice' : 'expert'; LEVEL = ST.geekLevel;
      try { localStorage.setItem(LV_KEY, LEVEL); } catch (e) {}
      if (ST.tab === 'fp' && LEVEL === 'novice') { ST.tab = 'conn'; }
      render(); loadTab(ST.tab);
      toast(LEVEL === 'novice' ? '已切换到新手模式：隐藏进阶配置，只留常用项' : '已切换到老手模式：全部极客功能可见');
    });
    d.addEventListener('click', onBodyClick);
    d.addEventListener('change', onBodyChange);
    document.body.classList.toggle('gk-novice', LEVEL === 'novice');
  }

  function open(tab) {
    mount();
    if (tab) ST.tab = tab;
    if (LEVEL === 'novice' && ST.tab === 'fp') ST.tab = 'conn';
    document.getElementById('mvGeekMask').classList.add('open');
    document.body.classList.toggle('gk-novice', LEVEL === 'novice');
    render();
    loadTab(ST.tab);
  }
  function close() { var m = document.getElementById('mvGeekMask'); if (m) m.classList.remove('open'); }

  function render() {
    var m = document.getElementById('mvGeekMask'); if (!m) return;
    var lv = document.getElementById('gkLv');
    lv.textContent = ST.geekLevel === 'expert' ? '老手模式 · ON' : '新手模式 · 简洁';
    lv.classList.toggle('on', ST.geekLevel === 'expert');
    var tabs = TABS.filter(function (t) { return t[2] === 'both' || ST.geekLevel === 'expert'; });
    document.getElementById('gkTabs').innerHTML = tabs.map(function (t) { return '<button class="gk-tab ' + (ST.tab === t[0] ? 'on' : '') + '" data-gt="' + t[0] + '">' + t[1] + '</button>'; }).join('');
    var body = document.getElementById('gkBody');
    body.innerHTML = renderTab(ST.tab);
  }
  function scrollTop() { var b = document.getElementById('gkBody'); if (b) b.scrollTop = 0; }

  function renderTab(t) {
    if (t === 'conn') return renderConn();
    if (t === 'fp') return renderFp();
    if (t === 'session') return renderSession();
    if (t === 'guard') return renderGuard();
    if (t === 'speed') return renderSpeed();
    if (t === 'news') return renderNews();
    if (t === 'recommend') return renderRecommend();
    return '';
  }

  // ================= 连接模式 =================
  function loadConn() {
    return api('/api/conn-mode').then(function (j) { ST.data.conn = j; if (ST.connPicked == null) ST.connPicked = j.mode; if (ST.tab === 'conn') render(); }).catch(function (e) { ST.data.connErr = e.message; if (ST.tab === 'conn') render(); });
  }
  function renderConn() {
    var j = ST.data.conn;
    if (!j) return '<div class="gk-card gk-mut">正在读取连接模式' + (ST.data.connErr ? '（失败：' + esc(ST.data.connErr) + '）' : '…') + '</div>';
    var picked = ST.connPicked || j.mode;
    var modes = j.modes || ST.data.conn.modes || [];
    if (!ST.data.conn.modes) { loadConn(); return '<div class="gk-card gk-mut">加载中…</div>'; }
    var html = '<div class="gk-card"><h3>连接方式（马维斯上游连接策略 · 热生效）</h3><div class="gk-mut">当前生效：<b>' + esc(j.applied && j.applied.name || j.mode) + '</b> · 连接池 ' + (j.mfCfg && j.mfCfg.usePool ? '开' : '关') + ' · 节流 ' + ((j.mfCfg && j.mfCfg.minGapMs) || 0) + 'ms · 抖动 ' + ((j.mfCfg && j.mfCfg.jitterMs) || 0) + 'ms · 空闲连接 ' + JSON.stringify(j.pool || {}) + '</div>';
    if (j.dynamicTune) html += '<div class="gk-note">动态直连当前自动调参：节流 ' + (j.dynamicTune.minGapMs || 0) + 'ms · 预热 ' + (j.dynamicTune.prewarm ? '开' : '关') + '（按最近请求错误率自动升降）</div>';
    html += '</div>';
    modes.forEach(function (m) {
      html += '<div class="gk-mode ' + (picked === m.id ? 'on' : '') + '" data-gact="pick-conn" data-mode="' + esc(m.id) + '"><b>' + esc(m.name) + ' <span class="gk-mono gk-mut">' + esc(m.id) + '</span></b>' + (j.mode === m.id ? ' <span class="gk-badge ok">当前</span>' : '') + '<div class="gk-mut">' + esc(m.desc || '') + '</div></div>';
    });
    html += '<div style="display:flex;gap:8px;margin-top:8px"><button class="gk-btn" style="flex:1" data-gact="apply-conn" data-mode="' + esc(picked) + '">应用连接模式</button>' + (j.mode === 'dynamic' ? '<button class="gk-btn ghost" data-gact="reset-dyn">重置动态调参</button>' : '') + '</div>';
    html += '<div class="gk-card" style="margin-top:10px"><h3>冷/热直连说明</h3><div class="gk-mut">· 冷直连：每次新建 TCP+TLS，最干净最慢；<br>· 快直连：连接池 + 预热 + 120ms 节流（旧默认）；<br>· 热直连：连接池常驻 + 零节流，首字最快；<br>· 动态直连：守护线程看最近 20 次错误率，健康时零节流、异常自动抬升节流并暂停预热；<br>· 涡轮直连：16 条空闲连接 + 300s TTL，适合并发；<br>· 隐身直连：冷连接 + 250ms 间隔 + 随机抖动，低频降特征；<br>· 保温直连：4 条连接 10 分钟 TTL + 每 45s 补暖，闲时不断链。<br>所有模式只影响马维斯原生车道，且绝不主动发送任何对话/探活请求（预热只做 TCP/TLS 握手）。</div></div>';
    return html;
  }

  // ================= 指纹伪装 =================
  function loadFp() {
    return api('/api/pipeline').then(function (j) { ST.fpCfg = j.pipeline && j.pipeline.features && j.pipeline.features.fingerprintSpoof; if (ST.tab === 'fp') render(); }).catch(function (e) { ST.data.fpErr = e.message; if (ST.tab === 'fp') render(); });
  }
  function renderFp() {
    var fp = ST.fpCfg;
    if (!fp) { loadFp(); return '<div class="gk-card gk-mut">正在读取指纹伪装配置…</div>'; }
    var html = '<div class="gk-card"><div class="gk-row"><div><h3 style="margin:0">请求头级指纹伪装（全部 20 种客户端）</h3><div class="gk-mut">开关打开后，命中车道的请求会附加所选客户端的 HTTP 头（不覆盖马维斯签名头）。</div></div><label class="gk-sw" style="position:relative;display:inline-block;width:42px;height:24px;flex:0 0 auto"><input type="checkbox" id="gkFpOn" ' + (fp.enabled ? 'checked' : '') + ' style="opacity:0;width:0;height:0;position:absolute"><span style="position:absolute;inset:0;border-radius:20px;background:' + (fp.enabled ? '#E23A2E' : 'rgba(128,128,128,.4)') + '"></span></label></div>';
    html += '<div class="gk-note" data-gk="xingchi"><b>星驰案例实锤（图）：星驰「检测」卡的不是提示词，而是请求头里的 <span class="gk-mono">User-Agent</span>。</b><br>之前能让星驰接受请求的，本质是在请求头层面伪装成 Codex 客户端；只改请求体提示词没用（隔离环境照样 403）。所以请开启「星驰专破 · Codex 头级伪装」（UA=codex_cli_rs + originator=codex_cli_rs + Codex 系统提示词）。</div></div>';
    var presets = fp.presets || [];
    html += '<div class="gk-mut" style="margin:4px 4px 6px">勾选即启用（可同时启用多个匹配不同模型）；当前已启用 ' + presets.filter(function (p) { return p.enabled; }).length + ' 个</div>';
    presets.forEach(function (p) {
      var isXc = String(p.id).indexOf('xingchi') >= 0;
      html += '<div class="gk-card" style="' + (isXc ? 'border-color:rgba(226,58,46,.55)' : '') + '"><div class="gk-row"><div style="flex:1;min-width:0"><b style="font-size:13px">' + esc(p.name) + '</b> ' + (isXc ? '<span class="gk-badge warn">星驰专破</span>' : '') + '<span class="gk-badge">' + esc(p.kind || '') + '</span><div class="gk-mut gk-mono" style="word-break:break-all;margin-top:3px">' + esc(JSON.stringify(p.headers || {}).slice(0, 220)) + (p.injectInstructions ? ' · +Codex提示词注入' : '') + '</div></div><label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;white-space:nowrap"><input type="checkbox" data-fp="' + esc(p.id) + '" ' + (p.enabled ? 'checked' : '') + ' style="width:18px;height:18px;accent-color:#E23A2E">启用</label></div></div>';
    });
    html += '<div style="display:flex;gap:8px;margin-top:8px"><button class="gk-btn" style="flex:1" data-gact="save-fp">保存并热生效</button><button class="gk-btn ghost" data-gact="save-fp-only-xc">仅启用星驰 Codex 伪装</button></div>';
    html += '<div class="gk-card" style="margin-top:10px"><h3>生效车道</h3><div class="gk-mut">普通（非马维斯）车道在配置里 lanes 允许的范围内生效；马维斯车道需在被勾选模型上勾选「伪装指纹头」增强项，或单独把该预设设为对所有生效。当前 lanes：' + esc(JSON.stringify(fp.lanes || {})) + '</div></div>';
    return html;
  }
  function saveFp() {
    var fp = ST.fpCfg; if (!fp) return;
    var mask = {};
    Array.prototype.forEach.call(document.querySelectorAll('#mvGeekMask input[data-fp]'), function (el) { mask[el.getAttribute('data-fp')] = el.checked; });
    fp.presets.forEach(function (p) { p.enabled = !!mask[p.id]; });
    var on = document.querySelector('#mvGeekMask #gkFpOn');
    fp.enabled = !!(on && on.checked) || fp.presets.some(function (p) { return p.enabled; });
    api('/api/pipeline', 'POST', { action: 'feature_save', id: 'fingerprintSpoof', config: fp }).then(function () {
      toast('指纹伪装已保存并热生效'); ST.fpCfg = null; loadFp();
    }).catch(function (e) { toast('保存失败：' + e.message); });
  }
  function enableXingchi() {
    var fp = ST.fpCfg; if (!fp) { loadFp(); return; }
    fp.enabled = true;
    fp.presets.forEach(function (p) { p.enabled = (String(p.id).indexOf('xingchi') >= 0); });
    api('/api/pipeline', 'POST', { action: 'feature_save', id: 'fingerprintSpoof', config: fp }).then(function () { toast('已仅启用星驰 Codex 头级伪装'); ST.fpCfg = null; loadFp(); }).catch(function (e) { toast(e.message); });
  }

  // ================= 自动交接 + Codex WS =================
  function loadSession() {
    return Promise.all([api('/api/session-guard'), api('/api/codex/ws-config')]).then(function (arr) { ST.session = arr[0]; ST.codex = arr[1]; if (ST.tab === 'session') render(); }).catch(function (e) { ST.data.sessErr = e.message; if (ST.tab === 'session') render(); });
  }
  function renderSession() {
    var sg = ST.session; var cx = ST.codex;
    if (!sg) { loadSession(); return '<div class="gk-card gk-mut">正在读取会话交接规则与 Codex 配置…</div>'; }
    var c = sg.config || {}; var stt = sg.state || {};
    var html = '<div class="gk-card"><h3>🤝 Pirten 会话自动交接规则（Codex CLI / AGENTS.md）</h3><div class="gk-mut">长任务防撞 100 次调用上限 / 250K 上下文上限（本站不启用上下文压缩）：当助手轮次达到 78~80 轮或估算上下文到 180K~200K tokens 时，网关自动在 system 里注入交接指令，要求模型收尾最小改动、写 5 节 HANDOFF.md 并提醒你新开会话说「阅读 HANDOFF.md 继续执行」。</div>';
    html += '<div class="gk-row"><b>启用自动交接守护</b><label><input type="checkbox" id="sgOn" ' + (c.enabled ? 'checked' : '') + ' style="width:18px;height:18px;accent-color:#E23A2E"></label></div>';
    html += '<div class="gk-grid3"><label class="gk-mut">预警轮次 warnAt<input class="gk-inp" id="sgWarn" type="number" min="2" max="500" value="' + (c.warnAt || 78) + '"></label><label class="gk-mut">硬上限 maxRounds<input class="gk-inp" id="sgMax" type="number" min="2" max="510" value="' + (c.maxRounds || 80) + '"></label><label class="gk-mut">Token 预算<input class="gk-inp" id="sgTok" type="number" min="1000" step="1000" value="' + (c.tokenBudget || 190000) + '"></label></div>';
    html += '<div class="gk-mut" style="margin-top:8px">实时观测：最近请求 ' + (stt.lastRounds || 0) + ' 轮 / 约 ' + (stt.lastTokens || 0) + ' tokens · 已触发 ' + (stt.triggers || 0) + ' 次 · 历史最高 ' + (stt.maxRoundsSeen || 0) + ' 轮 / ' + (stt.maxTokensSeen || 0) + ' tokens</div>';
    html += '<div style="display:flex;gap:8px;margin-top:8px"><button class="gk-btn" style="flex:1" data-gact="save-sg">保存交接规则</button></div>';
    html += '<div class="gk-note">新会话接手时首句发送：<b>阅读 HANDOFF.md 继续执行</b>。所有 UI 共用同一份规则；注入只发生在达到阈值的请求上，平时零开销。</div></div>';

    html += '<div class="gk-card"><h3>🚀 Codex WebSocket 提速（推荐开启）</h3><div class="gk-mut">长对话免重复上传上下文，首字响应更快、长任务断流更少；同时兼容旧版 HTTP /v1/responses。<br>配置写入 <span class="gk-mono">' + esc(cx.path || '~/.codex/config.toml') + '</span>，只改 <span class="gk-mono">[features].responses_websockets</span> 与 <span class="gk-mono">[model_providers.fusion_ws]</span> 两处，写入前自动备份。</div>';
    html += '<div class="gk-row"><span>当前状态：' + (cx.currentlyEnabled ? '<span class="gk-badge ok">已开启</span>' : '<span class="gk-badge">未开启</span>') + '</span><span><button class="gk-btn sm" data-gact="codex-on">一键开启</button> <button class="gk-btn ghost sm" data-gact="codex-off">关闭</button></span></div>';
    html += '<div class="gk-mut" style="margin-top:6px">配置片段预览：</div><textarea class="gk-ta" id="gkCodexSnip" readonly style="min-height:150px;margin-top:4px">' + esc(cx.snippet || '') + '</textarea>';
    html += '<div style="display:flex;gap:8px;margin-top:8px"><button class="gk-btn ghost" data-gact="codex-copy">复制片段</button><button class="gk-btn ghost" data-gact="codex-refresh">刷新状态</button></div>';
    html += '<div class="gk-note">说明：开启后 Codex CLI 会对支持 WebSocket 的 Responses 上游走 WS 长连接；本网关同时保留 HTTP /v1/responses 与 Anthropic /v1/messages，任意客户端都能接。若目标上游不支持 WS，会自动回退 HTTP。</div></div>';
    return html;
  }

  // ================= 守护：防熔断 / 续航 / 加固 =================
  function loadGuard() {
    return Promise.all([api('/api/resilience'), api('/api/keepalive'), api('/api/security')]).then(function (arr) {
      ST.guard = { res: arr[0], ka: arr[1], sec: arr[2] };
      if (ST.tab === 'guard') render();
    }).catch(function (e) { ST.data.guardErr = e.message; if (ST.tab === 'guard') render(); });
  }
  function renderGuard() {
    var g = ST.guard; if (!g || !g.res) { loadGuard(); return '<div class="gk-card gk-mut">正在读取守护与加固状态…</div>'; }
    var bc = g.res.breakerCfg || {}; var rs = g.res.resilience || {}; var gate = g.res.gate || {};
    var ka = g.ka || {}; var kac = ka.config || {}; var sec = g.sec || {}; var sc = sec.config || {}; var audit = sec.audit || {};
    var html = '<div class="gk-card"><h3>🛡 特级防熔断（指数退避 + 半开探测）</h3><div class="gk-row"><b>启用熔断器</b><input type="checkbox" id="brOn" ' + (bc.enabled !== false ? 'checked' : '') + ' style="width:18px;height:18px;accent-color:#E23A2E"></div><div class="gk-grid3"><label class="gk-mut">失败阈值<input class="gk-inp" id="brTh" type="number" min="1" value="' + (bc.failThreshold || 3) + '"></label><label class="gk-mut">基础冷却 ms<input class="gk-inp" id="brCd" type="number" min="50" value="' + (bc.cooldownMs || 45000) + '"></label><label class="gk-mut">封顶冷却 ms<input class="gk-inp" id="brMax" type="number" min="100" value="' + (bc.maxCooldownMs || 600000) + '"></label></div><label class="gk-mut" style="display:block;margin-top:6px">退避倍数（每次半开失败 ×倍数）<input class="gk-inp" id="brBk" type="number" step="0.1" min="1" max="5" value="' + (bc.backoff || 2) + '"></label>';
    html += '<div class="gk-row"><span class="gk-mut">当前熔断/半开：' + ((g.res.breakers || []).length) + ' 个</span><button class="gk-btn ghost sm" data-gact="reset-br-all">全部解除</button></div></div>';
    html += '<div class="gk-card"><h3>🚦 自适应并发闸门（防上游 429）</h3><div class="gk-grid2"><label class="gk-mut">最大并发（0=不限）<input class="gk-inp" id="rsConc" type="number" min="0" value="' + (rs.maxConcurrent || 64) + '"></label><label class="gk-mut">同模型 429/503 重试次数<input class="gk-inp" id="rsRetry" type="number" min="0" max="3" value="' + (rs.sameRetries != null ? rs.sameRetries : 1) + '"></label><label class="gk-mut">自适应间隔上限 ms<input class="gk-inp" id="rsGap" type="number" min="0" value="' + (rs.maxGapMs || 2000) + '"></label><label class="gk-mut">运行态</label><div class="gk-mut" style="padding-top:8px">在途 ' + (gate.active || 0) + ' · 峰值 ' + (gate.peak || 0) + ' · 累计 ' + (gate.total || 0) + ' · 拒绝 ' + (gate.rejected || 0) + ' · 当前节流 ' + (gate.minGapMs || 0) + 'ms</div></div><div style="display:flex;gap:8px;margin-top:8px"><button class="gk-btn" data-gact="save-res">保存熔断与闸门</button><button class="gk-btn ghost" data-gact="gate-reset">重置闸门统计</button></div></div>';
    html += '<div class="gk-card"><h3>🔋 无敌续航守护（服务端）</h3><div class="gk-kpi"><div class="gk-card"><b>' + fmtUptime(ka.uptimeSec || 0) + '</b><span>已运行</span></div><div class="gk-card"><b>' + (ka.rssMb || 0) + ' MB</b><span>内存占用</span></div><div class="gk-card"><b>' + (ka.threads || 0) + '</b><span>线程数</span></div></div><div class="gk-mut" style="margin-bottom:8px">心跳 ' + (ka.heartbeats || 0) + ' 次 · 上次 ' + (ka.beatAgeSec != null && ka.beatAgeSec >= 0 ? ka.beatAgeSec + 's 前' : '等待首次') + ' · 自愈 ' + (ka.heals || 0) + ' · GC ' + (ka.gcRuns || 0) + ' · 日志裁剪 ' + (ka.logTrims || 0) + ' · 日志 ' + (ka.logs || 0) + ' 条 · 数据目录 ' + (ka.dataDirMb || 0) + ' MB · 客户端心跳 ' + (ka.clientPings || 0) + ' 次</div><div class="gk-grid3"><label class="gk-mut">心跳秒<input class="gk-inp" id="kaHb" type="number" min="3" max="120" value="' + (kac.heartbeatSec || 15) + '"></label><label class="gk-mut">日志上限<input class="gk-inp" id="kaLog" type="number" min="200" value="' + (kac.logCap || 2500) + '"></label><label class="gk-mut">GC 周期秒<input class="gk-inp" id="kaGc" type="number" min="60" value="' + (kac.gcEverySec || 300) + '"></label></div><div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap"><button class="gk-btn" data-gact="save-ka">保存续航配置</button><button class="gk-btn ghost" data-gact="ka-heal">立即自愈</button><button class="gk-btn ghost" data-gact="ka-gc">立即 GC</button></div><div class="gk-note">进程外保活：用配套 <b>watchdog.py</b>（Windows/Termux）守护进程，配合 Startup VBS / 计划任务 / systemd / launchd / Termux:Boot，崩溃 2 秒内拉起；手机端由悬浮层的屏幕唤醒锁 + 心跳保活。</div></div>';
    html += '<div class="gk-card"><h3>🔒 超级后端加固</h3><div class="gk-kpi"><div class="gk-card"><b>' + (audit.score != null ? audit.score : '-') + '</b><span>加固评分</span></div><div class="gk-card"><b>' + (audit.passed != null ? audit.passed + '/' + audit.total : '-') + '</b><span>检查通过</span></div><div class="gk-card"><b>' + esc(audit.verdict || '-') + '</b><span>结论</span></div></div>';
    html += '<div class="gk-grid2"><label class="gk-mut">每 IP 每分限流（0=关）<input class="gk-inp" id="scRl" type="number" min="0" value="' + (sc.rateLimitPerMin || 0) + '"></label><label class="gk-mut">请求体上限 MB<input class="gk-inp" id="scBody" type="number" min="1" value="' + (sc.maxBodyMB || 48) + '"></label><label class="gk-mut">最大并发连接<input class="gk-inp" id="scConc" type="number" min="1" value="' + (sc.maxConcurrent || 256) + '"></label><label class="gk-mut">安全响应头<input type="checkbox" id="scHdr" ' + (sc.headers !== false ? 'checked' : '') + ' style="width:18px;height:18px;accent-color:#E23A2E;margin-top:6px"></label></div>';
    html += '<div style="display:flex;gap:8px;margin:8px 0"><button class="gk-btn" data-gact="save-sec">保存安全配置</button><button class="gk-btn ghost" data-gact="audit">重新审计</button></div>';
    (audit.checks || []).forEach(function (c) { html += '<div class="gk-check"><span class="' + (c.ok ? 'gk-ok' : 'gk-bad') + '">' + (c.ok ? '✓' : '✗') + '</span><div style="flex:1"><b>' + esc(c.name) + '</b> <span class="gk-badge ' + (c.level === 'high' ? 'warn' : '') + '">' + esc(c.level) + '</span><div class="gk-mut">' + esc(c.detail) + '</div></div></div>'; });
    html += '</div>';
    return html;
  }
  function fmtUptime(s) { s = Math.max(0, s | 0); if (s < 60) return s + 's'; if (s < 3600) return Math.floor(s / 60) + 'm' + (s % 60) + 's'; if (s < 86400) return Math.floor(s / 3600) + 'h' + Math.floor((s % 3600) / 60) + 'm'; return Math.floor(s / 86400) + 'd' + Math.floor((s % 86400) / 3600) + 'h'; }

  // ================= 测速雷达 =================
  function loadSpeed() {
    return api('/api/speedradar/sites').then(function (j) { ST.data.speedSites = j; if (ST.tab === 'speed') render(); }).catch(function (e) { ST.data.speedErr = e.message; if (ST.tab === 'speed') render(); });
  }
  function renderSpeed() {
    var ss = ST.data.speedSites;
    var html = '<div class="gk-card"><h3>🛰 测速雷达 · 任意链接 / API 接口</h3><div class="gk-mut">从本机服务器直接发请求，拆解 DNS / TCP / TLS / 首字节 TTFB / 总耗时（可多轮取 P50/P95）；并给出全国/全球多地区拨测站深链，点开即可看各地区节点结果。</div>';
    html += (ss && ss.presets ? '<div style="margin-top:8px">' + ss.presets.map(function (p) { return '<button class="gk-chip" data-gact="speed-preset" data-url="' + esc(p.url) + '" data-method="' + esc(p.method) + '" data-needkey="' + (p.needKey ? '1' : '') + '">' + esc(p.name) + '</button>'; }).join('') + '</div>' : '');
    html += '<div style="display:flex;gap:8px;margin-top:6px;flex-wrap:wrap"><input class="gk-inp" id="spUrl" style="flex:1;min-width:180px" placeholder="https://api.example.com/v1/models 或任意链接" value="' + esc(ST.data.speedUrl || '') + '"><select class="gk-inp" id="spMethod" style="width:96px"><option value="GET">GET</option><option value="POST">POST</option><option value="HEAD">HEAD</option></select><select class="gk-inp" id="spRounds" style="width:96px"><option value="1">1 轮</option><option value="3">3 轮</option><option value="5">5 轮</option></select></div>';
    html += '<input class="gk-inp" id="spKey" style="margin-top:6px" placeholder="可选：Authorization Bearer Key（测本网关 /v1 接口时自动填入本地 Key）" value="' + esc(ST.data.speedKey || '') + '">';
    html += '<div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap"><button class="gk-btn" data-gact="speed-run">▶ 开始测速</button><button class="gk-btn ghost" data-gact="speed-sites">生成多地区拨测深链</button></div></div>';
    if (ST.speedRes) {
      var r = ST.speedRes;
      html += '<div class="gk-card"><h3>本机测速结果 · HTTP ' + (r.status || '-') + ' · IP ' + esc(r.ip || '-') + '</h3>';
      if (!r.ok) html += '<div class="gk-bad">失败：' + esc(r.error || '') + '</div>';
      html += '<div class="gk-kpi"><div class="gk-card"><b>' + (r.ttfb ? r.ttfb.avg : 0) + 'ms</b><span>首字节 TTFB 均值</span></div><div class="gk-card"><b>' + (r.total ? r.total.avg : 0) + 'ms</b><span>总耗时均值</span></div><div class="gk-card"><b>' + (r.successCount || 0) + '/' + (r.rounds || 0) + '</b><span>成功轮次</span></div></div>';
      html += '<div class="gk-mut">DNS ' + (r.dns ? r.dns.avg : 0) + 'ms · TCP ' + (r.tcp ? r.tcp.avg : 0) + 'ms · TLS ' + (r.tls ? r.tls.avg : 0) + 'ms · TTFB P50 ' + (r.ttfb ? r.ttfb.p50 : 0) + 'ms / P95 ' + (r.ttfb ? r.ttfb.p95 : 0) + 'ms · 总耗时 P50 ' + (r.total ? r.total.p50 : 0) + 'ms / P95 ' + (r.total ? r.total.p95 : 0) + 'ms</div>';
      html += '<details style="margin-top:6px"><summary class="gk-mut" style="cursor:pointer">各轮明细</summary>' + (r.samples || []).map(function (s) { return '<div class="gk-mut gk-mono" style="font-size:11px">#' + s.round + ' ' + (s.ok ? 'HTTP ' + s.status : 'ERR ' + esc(s.err)) + ' · dns ' + s.dnsMs + ' / tcp ' + s.tcpMs + ' / tls ' + s.tlsMs + ' / ttfb ' + s.ttfbMs + ' / total ' + s.totalMs + 'ms</div>'; }).join('') + '</details></div>';
    }
    var sites = ST.speedSites || (ss && ss.sites) || null;
    if (sites) {
      html += '<div class="gk-card"><h3>全国 / 全球多地区拨测（点开即看各地区结果）</h3>';
      sites.forEach(function (s) {
        html += '<div class="gk-row" style="align-items:flex-start"><div style="flex:1;min-width:0"><b style="font-size:13px">' + esc(s.name) + '</b> <span class="gk-badge">' + esc(s.region) + '</span><div class="gk-mut">' + esc(s.note) + '</div><div class="gk-mut gk-mono" style="word-break:break-all;font-size:10.5px">' + esc(s.url) + '</div></div><a class="gk-btn sm" href="' + esc(s.url) + '" target="_blank" rel="noopener" style="text-decoration:none">打开</a></div>';
      });
      html += '<div class="gk-note">用法：先在上面填目标 URL → 点「生成多地区拨测深链」→ 打开 itdog / check-host / ping.pe 等；多地区结果由这些站点提供，本工具负责聚合入口与本机拆解。</div></div>';
    }
    return html;
  }
  function runSpeed() {
    var url = val('spUrl').trim(); var method = val('spMethod') || 'GET'; var rounds = parseInt(val('spRounds') || '1', 10); var key = val('spKey').trim();
    if (!url) { toast('请先填 URL'); return; }
    ST.data.speedUrl = url; ST.data.speedKey = key;
    var hdrs = {}; if (key) hdrs['Authorization'] = 'Bearer ' + key;
    toast('测速中…');
    api('/api/speedradar/test', 'POST', { url: url, method: method, rounds: rounds, headers: hdrs }).then(function (j) {
      ST.speedRes = j.result; ST.speedSites = j.sites; if (ST.tab === 'speed') render();
    }).catch(function (e) { toast('测速失败：' + e.message); });
  }
  function genSites() {
    var url = val('spUrl').trim(); ST.data.speedUrl = url;
    api('/api/speedradar/sites?url=' + encodeURIComponent(url)).then(function (j) { ST.speedSites = j.sites; if (ST.tab === 'speed') render(); }).catch(function (e) { toast(e.message); });
  }

  // ================= 全球新闻 =================
  function loadNews(fresh) {
    if (ST.data.newsLoading) return;
    ST.data.newsLoading = true;
    if (ST.tab === 'news') render();
    var q = '/api/news?limit=60' + (ST.newsCat && ST.newsCat !== '全部' ? '&category=' + encodeURIComponent(ST.newsCat) : '') + (fresh ? '&fresh=1' : '');
    api(q).then(function (j) { ST.newsRes = j; ST.data.newsLoading = false; if (ST.tab === 'news') render(); }).catch(function (e) { ST.newsErr = e.message; ST.data.newsLoading = false; if (ST.tab === 'news') render(); });
  }
  function loadNewsSources() {
    if (ST.newsSrc) return Promise.resolve();
    return api('/api/news/sources').then(function (j) { ST.newsSrc = j; if (ST.tab === 'news') render(); }).catch(function () {});
  }
  function renderNews() {
    if (!ST.newsSrc) loadNewsSources();
    if (!ST.newsRes && !ST.data.newsLoading && !ST.newsErr) { loadNews(false); }
    var html = '<div class="gk-card"><h3>📰 全球新闻脉冲（RSS 聚合 · 仅打开时拉取）</h3><div class="gk-mut">BBC / Guardian / Al Jazeera / NPR / NYT / DW / France24 · HN / Verge / Ars / TechCrunch / MIT TR · THN / Bleeping / Krebs · 少数派 / 36氪 / Solidot / V2EX / 机器之心 · CNBC / MarketWatch / 华尔街见闻</div>';
    var cats = ['全部'].concat(ST.newsSrc ? ST.newsSrc.categories : []);
    if (ST.newsSrc && ST.newsSrc.sources) html += '<div class="gk-mut" style="margin-top:4px">已接入 ' + ST.newsSrc.sources.length + ' 个源：' + ST.newsSrc.sources.slice(0, 10).map(function (s) { return esc(s.name); }).join(' · ') + ' …（含 BBC World / Hacker News / The Hacker News / 少数派 / V2EX / CNBC 等）</div>';
    html += '<div style="margin-top:8px">' + cats.map(function (c) { return '<button class="gk-chip ' + (ST.newsCat === c ? 'on' : '') + '" data-gact="news-cat" data-cat="' + esc(c) + '">' + esc(c) + '</button>'; }).join('') + '</div>';
    html += '<div style="display:flex;gap:8px;margin-top:4px"><button class="gk-btn sm" data-gact="news-refresh">' + (ST.data.newsLoading ? '拉取中…' : '刷新（强制）') + '</button>' + (ST.newsRes ? '<span class="gk-mut" style="align-self:center">' + (ST.newsRes.okSources || 0) + ' 源成功 · ' + (ST.newsRes.failedSources || 0) + ' 失败 · ' + ST.newsRes.elapsedMs + 'ms · ' + ST.newsRes.total + ' 条</span>' : '') + '</div></div>';
    if (ST.newsErr) html += '<div class="gk-card gk-bad">新闻加载失败：' + esc(ST.newsErr) + '</div>';
    if (ST.newsRes && ST.newsRes.items) {
      if (!ST.newsRes.items.length) html += '<div class="gk-card gk-mut">暂无内容（可能是当前网络无法直连该分类的 RSS 源；可换分类或点强制刷新重试）。</div>';
      html += '<div class="gk-card">' + ST.newsRes.items.map(function (it) {
        return '<a class="gk-news" href="' + esc(it.link || '#') + '" target="_blank" rel="noopener"><b>' + esc(it.title || '') + '</b><div class="gk-mut"><span class="gk-badge">' + esc(it.sourceName || it.source || '') + '</span>' + esc(it.time || '') + ' · ' + esc(it.category || '') + '</div>' + (it.summary ? '<div class="gk-mut" style="margin-top:2px">' + esc(it.summary.slice(0, 140)) + '</div>' : '') + '</a>';
      }).join('') + '</div>';
      var failed = (ST.newsRes.sources || []).filter(function (s) { return !s.ok; });
      if (failed.length) html += '<details class="gk-card"><summary class="gk-mut" style="cursor:pointer">' + failed.length + ' 个源拉取失败（可能被本地网络/代理拦截）</summary>' + failed.map(function (s) { return '<div class="gk-mut gk-mono" style="font-size:11px">' + esc(s.name) + '：' + esc(s.err || '') + '</div>'; }).join('') + '</details>';
    }
    return html;
  }

  // ================= 推荐军火 =================
  function loadRec() {
    if (ST.rec) return Promise.resolve();
    return api('/api/recommendations').then(function (j) { ST.rec = j; if (ST.tab === 'recommend') render(); }).catch(function (e) { ST.data.recErr = e.message; if (ST.tab === 'recommend') render(); });
  }
  function renderRecommend() {
    if (!ST.rec) { loadRec(); return '<div class="gk-card gk-mut">正在读取推荐军火清单…</div>'; }
    var html = '<div class="gk-card"><h3>🎯 为你推荐装的东西 · 来自本机记忆的完整武装清单</h3><div class="gk-mut">共 ' + (ST.rec.total || 0) + ' 项，含已部署路线与推荐补齐；所有路径与端口均来自本机实测记忆（更新：' + esc(ST.rec.updatedAt || '') + '）。</div></div>';
    (ST.rec.sections || []).forEach(function (sec) {
      html += '<div class="gk-card"><h3>' + esc(sec.icon || '') + ' ' + esc(sec.name) + '</h3>';
      (sec.items || []).forEach(function (it) {
        var cls = it.status === '已装' ? 'ok' : (it.status === '推荐' ? 'warn' : '');
        html += '<div class="gk-check"><div style="flex:1"><b>' + esc(it.name) + '</b> <span class="gk-badge ' + cls + '">' + esc(it.status || '') + '</span>' + (it.tags || []).map(function (t) { return '<span class="gk-badge">' + esc(t) + '</span>'; }).join('') + '<div class="gk-mut">' + esc(it.desc || '') + '</div><div class="gk-mut gk-mono" style="font-size:11px;word-break:break-all;margin-top:2px">' + esc(it.path || '') + (it.cmd ? ' · ' + esc(it.cmd) : '') + '</div></div></div>';
      });
      html += '</div>';
    });
    return html;
  }

  // ================= 加载与事件 =================
  function loadTab(t) {
    if (t === 'conn') return loadConn();
    if (t === 'fp') return loadFp();
    if (t === 'session') return loadSession();
    if (t === 'guard') return loadGuard();
    if (t === 'speed') return loadSpeed();
    if (t === 'news') return loadNewsSources().then(function () { if (!ST.newsRes) loadNews(false); else if (ST.tab === 'news') render(); });
    if (t === 'recommend') return loadRec();
  }

  function onBodyChange(ev) {
    var t = ev.target || {};
    if (t.id === 'gkFpOn' || (t.getAttribute && t.getAttribute('data-fp'))) { /* 等用户点保存 */ }
  }

  function onBodyClick(ev) {
    var el = ev.target.closest ? ev.target.closest('[data-gact]') : null;
    if (!el) return;
    var a = el.getAttribute('data-gact');
    if (a === 'pick-conn') { ST.connPicked = el.getAttribute('data-mode'); render(); scrollTop(); }
    else if (a === 'apply-conn') { var mode = el.getAttribute('data-mode') || ST.connPicked; toast('切换连接模式…'); api('/api/conn-mode', 'POST', { mode: mode }).then(function (j) { ST.data.conn = j; ST.connPicked = j.mode; toast('已切换：' + ((j.applied && j.applied.name) || mode)); render(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'reset-dyn') { api('/api/conn-mode', 'POST', { action: 'reset_dynamic', mode: 'dynamic' }).then(function (j) { ST.data.conn = j; toast('动态调参已重置'); render(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'save-fp') saveFp();
    else if (a === 'save-fp-only-xc') enableXingchi();
    else if (a === 'save-sg') { api('/api/session-guard', 'POST', { enabled: chk('sgOn'), warnAt: parseInt(val('sgWarn') || '78', 10), maxRounds: parseInt(val('sgMax') || '80', 10), tokenBudget: parseInt(val('sgTok') || '190000', 10) }).then(function (j) { ST.session = j; toast('交接规则已保存'); render(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'codex-on' || a === 'codex-off') { var en = a === 'codex-on'; api('/api/codex/ws-config', 'POST', { enable: en, apply: true }).then(function (j) { ST.codex = j; toast(j.applied ? ('Codex WebSocket 已' + (en ? '开启' : '关闭') + (j.backup ? '（已备份）' : '')) : ('未写入：' + (j.error || '未知'))); render(); }).catch(function (e) { toast('失败：' + e.message); }); }
    else if (a === 'codex-copy') { try { navigator.clipboard.writeText(val('gkCodexSnip')).then(function () { toast('已复制配置片段'); }).catch(function () { toast('复制失败，请手动长按选择'); }); } catch (e) { toast('复制失败'); } }
    else if (a === 'codex-refresh') { ST.codex = null; loadSession(); }
    else if (a === 'reset-br-all') { api('/api/resilience', 'POST', { action: 'reset_breaker' }).then(function () { toast('已解除全部熔断'); ST.guard = {}; loadGuard(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'save-res') { api('/api/resilience', 'POST', { action: 'save', breakerCfg: { enabled: chk('brOn'), failThreshold: parseInt(val('brTh') || '3', 10), cooldownMs: parseInt(val('brCd') || '45000', 10), maxCooldownMs: parseInt(val('brMax') || '600000', 10), backoff: parseFloat(val('brBk') || '2') }, resilience: { maxConcurrent: parseInt(val('rsConc') || '64', 10), sameRetries: parseInt(val('rsRetry') || '1', 10), maxGapMs: parseInt(val('rsGap') || '2000', 10) } }).then(function () { toast('熔断与闸门已保存'); ST.guard = {}; loadGuard(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'gate-reset') { api('/api/resilience', 'POST', { action: 'gate_reset' }).then(function () { toast('闸门统计已重置'); ST.guard = {}; loadGuard(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'save-ka') { api('/api/keepalive', 'POST', { action: 'save', heartbeatSec: parseInt(val('kaHb') || '15', 10), logCap: parseInt(val('kaLog') || '2500', 10), gcEverySec: parseInt(val('kaGc') || '300', 10) }).then(function () { toast('续航配置已保存'); ST.guard = {}; loadGuard(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'ka-heal') { api('/api/keepalive', 'POST', { action: 'heal' }).then(function (j) { toast('已执行自愈（' + (j.healed || 0) + ' 项动作）'); ST.guard = {}; loadGuard(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'ka-gc') { api('/api/keepalive', 'POST', { action: 'gc' }).then(function (j) { toast('GC 完成，回收 ' + (j.collected || 0) + ' 个对象'); ST.guard = {}; loadGuard(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'save-sec') { api('/api/security', 'POST', { action: 'save', rateLimitPerMin: parseInt(val('scRl') || '0', 10), maxBodyMB: parseInt(val('scBody') || '48', 10), maxConcurrent: parseInt(val('scConc') || '256', 10), headers: chk('scHdr') }).then(function () { toast('安全配置已保存'); ST.guard = {}; loadGuard(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'audit') { api('/api/security', 'POST', { action: 'audit' }).then(function (j) { ST.guard.sec = { config: (ST.guard.sec && ST.guard.sec.config) || {}, audit: j }; toast('审计完成：' + j.score + ' 分'); render(); }).catch(function (e) { toast(e.message); }); }
    else if (a === 'speed-preset') { var inp = document.querySelector('#mvGeekMask #spUrl'); if (inp) inp.value = el.getAttribute('data-url'); ST.data.speedUrl = el.getAttribute('data-url'); var ms = document.querySelector('#mvGeekMask #spMethod'); if (ms) ms.value = el.getAttribute('data-method') || 'GET'; if (el.getAttribute('data-needkey') === '1' && getKey()) { var ki = document.querySelector('#mvGeekMask #spKey'); if (ki && !ki.value) { ki.value = getKey(); ST.data.speedKey = getKey(); } } }
    else if (a === 'speed-run') runSpeed();
    else if (a === 'speed-sites') genSites();
    else if (a === 'news-cat') { ST.newsCat = el.getAttribute('data-cat') || '全部'; ST.newsRes = null; ST.newsErr = ''; var cached = ST.data['news_' + ST.newsCat]; render(); loadNews(false); }
    else if (a === 'news-refresh') { ST.newsRes = null; ST.newsErr = ''; render(); loadNews(true); }
  }

  window.MvGeek = { open: open, close: close, state: ST, setLevel: function (lv) { ST.geekLevel = lv === 'novice' ? 'novice' : 'expert'; LEVEL = ST.geekLevel; try { localStorage.setItem(LV_KEY, LEVEL); } catch (e) {} document.body.classList.toggle('gk-novice', LEVEL === 'novice'); } };
})();
