/* v2.6 模型实验室：1 秒能力画像（离线启发式）+ 耐力/并发/工具联用/兼容矩阵/全套测试（模拟器零消耗 / 真实模型可选） */
(function () {
  if (window.MvLab) return;
  var KEY = '';
  function getKey() { return window.__API_KEY__ || window.API_KEY || (window.ST && window.ST.apiKey) || KEY || ''; }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function api(path, method, body) {
    var k = getKey();
    var url = path + (path.indexOf('?') >= 0 ? '&' : '?') + 'key=' + encodeURIComponent(k);
    var opt = { method: method || 'GET', headers: { 'Content-Type': 'application/json' }, cache: 'no-store' };
    if (body !== undefined) opt.body = JSON.stringify(body);
    return fetch(url, opt).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error((j && (j.error && (j.error.message || j.error) || j.error)) || ('HTTP ' + r.status)); return j; }); });
  }
  function toast(m) { if (window.MvOverlay && window.MvOverlay.toast) window.MvOverlay.toast(m); else if (typeof window.toast === 'function') window.toast(m); }

  var CSS = [
    '#mvLabMask{position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:9650;display:none;align-items:flex-end;justify-content:center;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}',
    '#mvLabMask.open{display:flex}',
    '.ml-panel{background:var(--surface,#fff);color:var(--on-surface,#16161a);width:100%;max-width:720px;height:92vh;border-radius:22px 22px 0 0;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 -10px 40px rgba(0,0,0,.3)}',
    'html[data-theme="dark"] .ml-panel{background:#141417;color:#f1f1f4}',
    '.ml-head{display:flex;align-items:center;gap:8px;padding:14px 16px 6px}.ml-head h2{margin:0;font-size:17px;font-weight:800;flex:1;color:var(--primary,#E23A2E)}',
    '.ml-x{border:0;background:rgba(128,128,128,.14);color:inherit;width:32px;height:32px;border-radius:50%;font-size:16px;cursor:pointer}',
    '.ml-tabs{display:flex;gap:6px;padding:4px 16px 8px;overflow-x:auto}',
    '.ml-tab{border:0;background:rgba(128,128,128,.12);color:inherit;font-size:13px;font-weight:700;padding:8px 14px;border-radius:999px;cursor:pointer;white-space:nowrap}',
    '.ml-tab.on{background:var(--primary,#E23A2E);color:#fff}',
    '.ml-body{flex:1;overflow:auto;padding:4px 16px 22px;-webkit-overflow-scrolling:touch}',
    '.ml-card{background:rgba(128,128,128,.09);border:1px solid rgba(128,128,128,.16);border-radius:14px;padding:12px;margin-bottom:10px}',
    '.ml-mut{color:rgba(128,128,128,.95);font-size:12px}.ml-mono{font-family:ui-monospace,Consolas,Menlo,monospace}',
    '.ml-chip{display:inline-flex;align-items:center;height:28px;padding:0 10px;border-radius:8px;border:1px solid rgba(128,128,128,.28);background:transparent;color:inherit;font-size:12px;cursor:pointer;white-space:nowrap;margin:0 4px 4px 0}',
    '.ml-chip.on{background:var(--primary,#E23A2E);border-color:var(--primary,#E23A2E);color:#fff;font-weight:700}',
    '.ml-btn{border:0;border-radius:10px;padding:9px 14px;font-size:13px;font-weight:700;background:var(--primary,#E23A2E);color:#fff;cursor:pointer}',
    '.ml-btn.ghost{background:rgba(128,128,128,.14);color:inherit}',
    '.ml-btn:disabled{opacity:.5}',
    '.ml-badge{display:inline-block;padding:1px 6px;border-radius:999px;font-size:10px;font-weight:700;margin-right:3px;background:rgba(128,128,128,.16)}',
    '.ml-badge.v{background:rgba(56,132,255,.16);color:#2f6fe4}.ml-badge.t{background:rgba(226,58,46,.14);color:#E23A2E}.ml-badge.k{background:rgba(155,89,182,.16);color:#8e44ad}.ml-badge.g{background:rgba(39,174,96,.15);color:#1e9e57}.ml-badge.d{background:rgba(128,128,128,.16);color:rgba(128,128,128,1)}',
    'html[data-theme="dark"] .ml-badge.v{color:#7fb2ff}html[data-theme="dark"] .ml-badge.t{color:#ff8a7d}html[data-theme="dark"] .ml-badge.k{color:#c69ae6}html[data-theme="dark"] .ml-badge.g{color:#5fdc95}',
    '.ml-row{display:flex;align-items:center;gap:10px;padding:9px 8px;border-bottom:1px solid rgba(128,128,128,.14);cursor:pointer;border-radius:8px}',
    '.ml-row:hover{background:rgba(128,128,128,.1)}.ml-row .ml-grow{flex:1;min-width:0}',
    '.ml-progress{height:8px;border-radius:6px;background:rgba(128,128,128,.2);overflow:hidden;margin:8px 0 4px}.ml-progress i{display:block;height:100%;background:linear-gradient(90deg,#E23A2E,#ff8a5c);border-radius:6px;transition:width .25s}',
    '.ml-score{display:flex;align-items:center;gap:14px}.ml-grade{width:58px;height:58px;border-radius:16px;display:flex;align-items:center;justify-content:center;font-size:28px;font-weight:900;color:#fff;flex:0 0 auto}',
    '.ml-grade.S{background:#1f9d63}.ml-grade.A{background:#2f80ed}.ml-grade.B{background:#d99a1a}.ml-grade.C{background:#e07b39}.ml-grade.D{background:#c0392b}',
    '.ml-model-list{max-height:220px;overflow:auto;border:1px solid rgba(128,128,128,.2);border-radius:10px;margin-top:6px;padding:4px}',
    '.ml-check{display:flex;gap:8px;padding:5px 0;font-size:12px;border-bottom:1px dashed rgba(128,128,128,.18)}.ml-check:last-child{border-bottom:0}',
    '.ml-ok{color:#1f9d63;font-weight:800}.ml-bad{color:#d93025;font-weight:800}',
    '.ml-inp{width:100%;border:1px solid rgba(128,128,128,.28);background:rgba(128,128,128,.08);color:inherit;border-radius:10px;padding:8px 10px;font-size:13px;outline:none}',
    'html[data-theme="dark"] .ml-inp{background:#1c1c21;color:#f1f1f4}'
  ].join('\n');

  var ST = { caps: null, capsMs: 0, tab: 'cap', filter: 'all', q: '', model: '', suite: 'durability', target: 'mock', job: null, poll: null, results: [], params: { rounds: 12, concurrency: 8, total: 24, steps: 6, stream: true }, last: null, pickerOpen: false };

  function mount() {
    if (document.getElementById('mvLabMask')) return;
    var st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
    var d = document.createElement('div'); d.id = 'mvLabMask';
    d.innerHTML = '<div class="ml-panel" role="dialog" aria-label="模型实验室">' +
      '<div class="ml-head"><h2>🧪 模型实验室</h2><span class="ml-mut" id="mlSub"></span><button class="ml-x" id="mlClose">✕</button></div>' +
      '<div class="ml-tabs" id="mlTabs"><button class="ml-tab on" data-mt="cap">能力画像 · 1 秒</button><button class="ml-tab" data-mt="run">测试套件</button><button class="ml-tab" data-mt="hist">历史记录</button></div>' +
      '<div class="ml-body" id="mlBody"></div></div>';
    document.body.appendChild(d);
    document.getElementById('mlClose').addEventListener('click', close);
    d.addEventListener('click', function (ev) { if (ev.target === d) close(); });
    document.getElementById('mlTabs').addEventListener('click', function (ev) {
      var b = ev.target.closest ? ev.target.closest('[data-mt]') : null;
      if (b) { ST.tab = b.getAttribute('data-mt'); render(); if (ST.tab === 'hist') loadHistory(); }
    });
  }

  function open(tab) {
    mount();
    if (tab) ST.tab = tab;
    document.getElementById('mvLabMask').classList.add('open');
    render();
    if (!ST.caps) loadCaps();
    loadHistory();
  }
  function close() {
    var m = document.getElementById('mvLabMask'); if (m) m.classList.remove('open');
    if (ST.poll) { clearTimeout(ST.poll); ST.poll = null; }
  }

  function loadCaps() {
    var t0 = performance.now();
    document.getElementById('mlSub').textContent = '正在识别全部模型能力…';
    api('/api/capability').then(function (j) {
      ST.caps = j.items || []; ST.capsMs = (j.elapsedMs != null ? j.elapsedMs : Math.round(performance.now() - t0));
      document.getElementById('mlSub').textContent = '';
      if (ST.tab === 'cap' || ST.tab === 'run') render();
    }).catch(function (e) { document.getElementById('mlSub').textContent = '能力画像加载失败：' + e.message; });
  }
  function loadHistory() {
    api('/api/lab/results').then(function (j) { ST.results = j.results || []; if (ST.tab === 'hist') render(); }).catch(function () {});
  }

  function render() {
    var m = document.getElementById('mvLabMask'); if (!m) return;
    Array.prototype.forEach.call(m.querySelectorAll('[data-mt]'), function (b) { b.classList.toggle('on', b.getAttribute('data-mt') === ST.tab); });
    var body = document.getElementById('mlBody');
    if (ST.tab === 'cap') body.innerHTML = renderCap();
    else if (ST.tab === 'run') body.innerHTML = renderRun();
    else body.innerHTML = renderHist();
    bind(body);
  }

  function badges(it) {
    var h = '';
    if (it.vision) h += '<span class="ml-badge v">视觉</span>';
    if (it.tools) h += '<span class="ml-badge t">工具</span>';
    if (it.thinking) h += '<span class="ml-badge k">思考</span>';
    if (it.longContext) h += '<span class="ml-badge g">长上下文</span>';
    if (it.jsonMode) h += '<span class="ml-badge">JSON</span>';
    return h;
  }
  function passFilter(it) {
    var f = ST.filter;
    if (f === 'vision' && !it.vision) return false;
    if (f === 'tools' && !it.tools) return false;
    if (f === 'thinking' && !it.thinking) return false;
    if (f === 'long' && !it.longContext) return false;
    if (f === 'agent' && (it.agentScore || 0) < 80) return false;
    if (f === 'mock' && String(it.model).indexOf('mock/') !== 0) return false;
    if (ST.q) { var q = ST.q.toLowerCase(); if ((String(it.model) + ' ' + (it.displayName || '') + ' ' + (it.family || '') + ' ' + (it.group || '')).toLowerCase().indexOf(q) < 0) return false; }
    return true;
  }
  function renderCap() {
    var caps = ST.caps || [];
    var html = '<div class="ml-card"><div class="ml-between" style="display:flex;justify-content:space-between;align-items:center;gap:8px"><div><b>离线能力画像（不用发任何请求）</b><div class="ml-mut">' + (caps.length ? ('共 ' + caps.length + ' 个模型 · 识别耗时 ' + ST.capsMs + ' ms（' + (ST.capsMs < 1000 ? '不到 1 秒' : '超过 1 秒') + '）· 依据：命名家族/公开规格/版本约定') : '正在加载…') + '</div></div><button class="ml-btn ghost" data-a="reload-caps">重新扫描</button></div>' +
      '<div style="margin-top:8px"><input class="ml-inp" id="mlQ" placeholder="搜索模型 / 家族 / 来源…" value="' + esc(ST.q) + '"></div>' +
      '<div style="margin-top:8px">' + [['all', '全部'], ['vision', '有视觉'], ['tools', '有工具'], ['thinking', '会思考'], ['long', '长上下文'], ['agent', 'Agent≥80'], ['mock', '模拟器']].map(function (x) { return '<button class="ml-chip ' + (ST.filter === x[0] ? 'on' : '') + '" data-f="' + x[0] + '">' + x[1] + '</button>'; }).join('') + '</div></div>';
    var rows = caps.filter(passFilter).slice(0, 120).map(function (it) {
      return '<div class="ml-row" data-pick="' + esc(it.model) + '"><div class="ml-grow"><div class="ml-mono" style="font-size:12px;font-weight:700;word-break:break-all">' + esc(it.model) + '</div><div class="ml-mut" style="margin-top:2px">' + esc(it.family || '') + ' · ' + esc(it.provider || '') + ' · 上下文 ' + fmtK(it.contextWindow) + ' · ' + esc(it.speed || '') + '</div><div style="margin-top:4px">' + badges(it) + '</div><div class="ml-mut" style="margin-top:3px">依据：' + esc(it.basis || '') + '（置信 ' + Math.round((it.confidence || 0) * 100) + '%）</div></div><div style="text-align:right;flex:0 0 auto"><div style="font-size:18px;font-weight:800">' + (it.agentScore || 0) + '</div><div class="ml-mut">Agent分</div></div></div>';
    }).join('');
    if (!rows) rows = '<div class="ml-card ml-mut">没有匹配的模型</div>';
    html += '<div>' + rows + '</div>';
    if (caps.filter(passFilter).length > 120) html += '<div class="ml-mut" style="text-align:center;padding:8px">仅显示前 120 个，请用搜索或筛选缩小范围（共 ' + caps.filter(passFilter).length + ' 个匹配）</div>';
    return html;
  }
  function fmtK(n) { n = n || 0; return n >= 1000000 ? (n / 1000000) + 'M' : (n >= 1000 ? Math.round(n / 1000) + 'K' : String(n)); }

  function renderRun() {
    var caps = ST.caps || [];
    var suites = [['durability', '耐力持久'], ['concurrency', '并发压力'], ['toolchain', '工具联用调度'], ['compat', '兼容矩阵'], ['full', '全套综合']];
    var html = '<div class="ml-card"><b>1. 选择套件</b><div style="margin-top:8px">' + suites.map(function (s) { return '<button class="ml-chip ' + (ST.suite === s[0] ? 'on' : '') + '" data-suite="' + s[0] + '">' + s[1] + '</button>'; }).join('') + '</div>' +
      '<div class="ml-mut" style="margin-top:4px">' + ({ durability: '连续多轮串行请求：成功率 / 连过 / 首字 P50·P95 / 延迟衰减系数', concurrency: '多路并发 + 流式：吞吐 req/s / 在途峰值 / P95 / 成功率', toolchain: '多轮多工具编排：首轮并行 2 工具 → 顺序补 3 号工具 → 汇总，校验 ID/参数/回传', compat: '13 项兼容矩阵：Chat/Responses/SSE/工具/数组 system/多模态/usage', full: '耐力 30% + 并发 20% + 工具链 25% + 兼容 25% 加权评级' })[ST.suite] + '</div></div>';
    html += '<div class="ml-card"><b>2. 测试目标</b><div style="margin-top:8px"><button class="ml-chip ' + (ST.target === 'mock' ? 'on' : '') + '" data-target="mock">模拟器 · 零外网零额度（安全）</button><button class="ml-chip ' + (ST.target === 'live' ? 'on' : '') + '" data-target="live">真实模型 · 会消耗该模型额度</button></div>';
    if (ST.target === 'mock') {
      var mocks = ['mock/echo', 'mock/toolchain', 'mock/thinking', 'mock/vision', 'mock/tools', 'mock/slow:120', 'mock/slow:800', 'mock/long', 'mock/flaky', 'mock/error'];
      html += '<div class="ml-mut" style="margin-top:8px">自动按套件匹配最佳模拟模型（也可手选）：</div><div style="margin-top:4px">' + mocks.map(function (m) { return '<button class="ml-chip ' + (ST.model === m ? 'on' : '') + '" data-model="' + m + '">' + m + '</button>'; }).join('') + '</div>';
    } else {
      var cur = ST.model && String(ST.model).indexOf('mock/') !== 0 ? ST.model : '';
      html += '<div class="ml-mut" style="margin-top:8px">当前模型：<b class="ml-mono">' + esc(cur || '未选择（点下方选择）') + '</b> <button class="ml-btn ghost" style="padding:4px 10px;font-size:12px" data-a="toggle-picker">' + (ST.pickerOpen ? '收起列表' : '选择真实模型') + '</button></div>';
      if (ST.pickerOpen) {
        var list = caps.filter(function (it) { return String(it.model).indexOf('mock/') !== 0; }).filter(function (it) { if (!ST.q) return true; var q = ST.q.toLowerCase(); return (String(it.model) + ' ' + (it.displayName || '') + ' ' + (it.family || '')).toLowerCase().indexOf(q) >= 0; });
        html += '<input class="ml-inp" id="mlQ" style="margin-top:6px" placeholder="搜索 500+ 模型…" value="' + esc(ST.q) + '"><div class="ml-model-list">' + list.slice(0, 80).map(function (it) { return '<div class="ml-row" data-model="' + esc(it.model) + '" style="padding:6px 8px"><div class="ml-grow"><span class="ml-mono" style="font-size:12px">' + esc(it.model) + '</span><div class="ml-mut">' + esc(it.provider || '') + ' · ' + esc(it.family || '') + ' · Agent ' + (it.agentScore || 0) + '</div></div>' + badges(it) + '</div>'; }).join('') + (list.length ? '' : '<div class="ml-card ml-mut">无匹配</div>') + '</div>';
      }
    }
    html += '</div>';
    html += '<div class="ml-card"><b>3. 参数</b><div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">';
    if (ST.suite === 'durability' || ST.suite === 'full') html += '<label class="ml-mut">轮数 <input class="ml-inp" id="mlRounds" type="number" min="2" max="60" value="' + ST.params.rounds + '" style="width:80px;display:inline-block;margin-left:4px"></label>';
    if (ST.suite === 'concurrency' || ST.suite === 'full') html += '<label class="ml-mut">并发 <input class="ml-inp" id="mlConc" type="number" min="1" max="64" value="' + ST.params.concurrency + '" style="width:70px;display:inline-block;margin-left:4px"></label><label class="ml-mut">总数 <input class="ml-inp" id="mlTotal" type="number" min="1" max="200" value="' + ST.params.total + '" style="width:70px;display:inline-block;margin-left:4px"></label>';
    if (ST.suite === 'toolchain') html += '<label class="ml-mut">最大步数 <input class="ml-inp" id="mlSteps" type="number" min="2" max="10" value="' + ST.params.steps + '" style="width:70px;display:inline-block;margin-left:4px"></label>';
    html += '<label class="ml-mut"><input type="checkbox" id="mlStream" ' + (ST.params.stream ? 'checked' : '') + ' style="vertical-align:middle"> 流式</label></div></div>';
    html += '<div style="display:flex;gap:8px;margin-bottom:10px"><button class="ml-btn" id="mlStart" style="flex:1" ' + (ST.job && ST.job.running ? 'disabled' : '') + '>' + (ST.job && ST.job.running ? '测试进行中…' : '▶ 开始测试') + '</button>' + (ST.job && ST.job.running ? '<button class="ml-btn ghost" id="mlCancel">取消</button>' : '') + '</div>';
    // job progress / result
    if (ST.job) {
      var j = ST.job;
      html += '<div class="ml-card"><div style="display:flex;justify-content:space-between"><b>任务 ' + esc(j.id || '') + '</b><span class="ml-mut">' + esc(j.status === 'running' ? (j.stage || '运行中') : j.status === 'queued' ? '排队中' : j.status === 'done' ? '已完成' : '失败') + '</span></div>';
      html += '<div class="ml-progress"><i style="width:' + Math.max(2, j.progress || 0) + '%"></i></div><div class="ml-mut">' + (j.progress || 0) + '% · ' + esc(j.stage || '') + (j.error ? ' · ' + esc(j.error) : '') + '</div></div>';
    }
    if (ST.last) html += renderResult(ST.last);
    return html;
  }

  function renderResult(r) {
    if (!r) return '';
    var grade = r.grade || '-';
    var html = '<div class="ml-card"><div class="ml-score"><div class="ml-grade ' + esc(grade) + '">' + esc(grade) + '</div><div style="flex:1;min-width:0"><div style="font-size:20px;font-weight:800">' + esc(r.score != null ? r.score : '-') + ' 分 · ' + esc(suiteName(r.suite)) + '</div><div class="ml-mut" style="margin-top:3px;word-break:break-word">' + esc(r.summary || r.result && r.result.summary || '') + '</div></div></div>';
    var res = r.result || r;
    function checks(arr, title) {
      if (!arr || !arr.length) return '';
      return '<div style="margin-top:10px"><b>' + title + '</b>' + arr.map(function (c) { return '<div class="ml-check"><span class="' + (c.ok ? 'ml-ok' : 'ml-bad') + '">' + (c.ok ? '✓' : '✗') + '</span><div style="flex:1"><b>' + esc(c.name) + '</b>' + (c.detail ? '<div class="ml-mut">' + esc(c.detail) + (c.ms ? ' · ' + c.ms + 'ms' : '') + '</div>' : '') + '</div></div>'; }).join('') + '</div>';
    }
    html += checks(res.checks, '检查项');
    if (res.parts) {
      html += '<div style="margin-top:10px"><b>分项得分</b>';
      ['durability', 'concurrency', 'toolchain', 'compat'].forEach(function (k) {
        var p = res.parts[k]; if (!p) return;
        html += '<div class="ml-check"><span class="ml-ok">' + (p.grade || '') + '</span><div style="flex:1"><b>' + suiteName(k) + ' ' + (p.score || 0) + ' 分</b><div class="ml-mut">' + esc(p.summary || '') + '</div></div></div>';
        if (p.checks) html += '<div style="padding-left:16px">' + p.checks.map(function (c) { return '<div class="ml-check"><span class="' + (c.ok ? 'ml-ok' : 'ml-bad') + '">' + (c.ok ? '✓' : '✗') + '</span><div>' + esc(c.name) + (c.detail ? ' <span class="ml-mut">' + esc(c.detail) + '</span>' : '') + '</div></div>'; }).join('') + '</div>';
      });
      html += '</div>';
    }
    if (res.errors && res.errors.length) {
      html += '<div style="margin-top:10px"><b>失败样本</b>' + res.errors.map(function (e) { return '<div class="ml-mut ml-mono" style="font-size:11px">#' + esc(e.i) + ' HTTP ' + esc(e.status || 0) + ' ' + esc(e.err || '') + '</div>'; }).join('') + '</div>';
    }
    if (res.steps && res.steps.length) {
      html += '<div style="margin-top:10px"><b>工具调度轨迹</b>' + res.steps.map(function (s) { return '<div class="ml-check"><span>' + s.step + '</span><div style="flex:1"><span class="ml-mono">' + (s.toolCalls && s.toolCalls.length ? s.toolCalls.map(function (c) { return esc(c.name) + '(' + esc(String(c.args || '').slice(0, 60)) + ')'; }).join(' + ') : esc((s.content || '').slice(0, 80)) || '—') + '</span><div class="ml-mut">' + s.firstMs + 'ms / ' + s.totalMs + 'ms' + (s.error ? ' · ' + esc(s.error) : '') + '</div></div></div>'; }).join('') + '</div>';
    }
    html += '<details style="margin-top:10px"><summary class="ml-mut" style="cursor:pointer">原始 JSON 结果</summary><pre class="ml-mono" style="font-size:10.5px;white-space:pre-wrap;word-break:break-all;background:rgba(128,128,128,.12);padding:8px;border-radius:8px;max-height:220px;overflow:auto">' + esc(JSON.stringify(res, null, 2)) + '</pre></details></div>';
    return html;
  }
  function suiteName(s) { return ({ durability: '耐力持久', concurrency: '并发压力', toolchain: '工具联用调度', compat: '兼容矩阵', full: '全套综合' })[s] || s || ''; }

  function renderHist() {
    if (!ST.results.length) return '<div class="ml-card ml-mut">还没有测试记录。去「测试套件」跑一轮（模拟器零消耗），或回看历史结果。</div>';
    var html = '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px"><span class="ml-mut">最近 ' + ST.results.length + ' 条（持久化在 data/lab-results.json）</span><button class="ml-btn ghost" data-a="clear-hist">清空历史</button></div>';
    ST.results.forEach(function (r, idx) {
      html += '<div class="ml-card" style="cursor:pointer" data-hist="' + idx + '"><div style="display:flex;align-items:center;gap:10px"><div class="ml-grade ' + esc(r.grade) + '" style="width:42px;height:42px;font-size:20px;border-radius:12px">' + esc(r.grade) + '</div><div style="flex:1;min-width:0"><b>' + esc(suiteName(r.suite)) + ' · ' + esc(r.score) + ' 分 · <span class="ml-mono" style="font-size:11px">' + esc(r.target) + '</span></b><div class="ml-mut" style="word-break:break-word">' + esc(r.atText || '') + ' · ' + esc(r.model || '') + ' · ' + (r.durationMs || 0) + 'ms</div><div class="ml-mut" style="word-break:break-word">' + esc(r.summary || '') + '</div></div></div></div>';
    });
    return html;
  }

  function bind(body) {
    Array.prototype.forEach.call(body.querySelectorAll('[data-f]'), function (el) { el.addEventListener('click', function () { ST.filter = el.getAttribute('data-f'); render(); }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-pick]'), function (el) { el.addEventListener('click', function () { ST.model = el.getAttribute('data-pick'); ST.last = null; ST.tab = 'run'; if (String(ST.model).indexOf('mock/') === 0) ST.target = 'mock'; else ST.target = 'live'; render(); }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-suite]'), function (el) { el.addEventListener('click', function () { ST.suite = el.getAttribute('data-suite'); render(); }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-target]'), function (el) { el.addEventListener('click', function () { ST.target = el.getAttribute('data-target'); render(); }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-model]'), function (el) { el.addEventListener('click', function () { ST.model = el.getAttribute('data-model'); ST.pickerOpen = false; render(); }); });
    var q = body.querySelector('#mlQ');
    if (q) q.addEventListener('input', function () { ST.q = q.value; if (ST.tab === 'cap') { var pos = q.selectionStart; render(); var nq = document.querySelector('#mvLabMask #mlQ'); if (nq) { nq.focus(); try { nq.setSelectionRange(pos, pos); } catch (e) {} } } else render(); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-a]'), function (el) {
      el.addEventListener('click', function () {
        var a = el.getAttribute('data-a');
        if (a === 'reload-caps') { ST.caps = null; loadCaps(); }
        else if (a === 'toggle-picker') { ST.pickerOpen = !ST.pickerOpen; render(); }
        else if (a === 'clear-hist') { api('/api/lab/results', 'POST', { action: 'clear' }).then(function () { ST.results = []; render(); }); }
      });
    });
    Array.prototype.forEach.call(body.querySelectorAll('[data-hist]'), function (el) {
      el.addEventListener('click', function () {
        var r = ST.results[+el.getAttribute('data-hist')]; if (!r) return;
        ST.last = r; ST.tab = 'run'; ST.suite = r.suite || ST.suite; ST.target = r.target || ST.target; ST.model = r.model || ST.model; ST.job = null; render();
      });
    });
    var start = body.querySelector('#mlStart');
    if (start) start.addEventListener('click', startRun);
    var cancel = body.querySelector('#mlCancel');
    if (cancel) cancel.addEventListener('click', function () { if (ST.job && ST.job.id) api('/api/lab/job', 'POST', { id: ST.job.id, action: 'cancel' }); });
  }

  function collectParams() {
    function num(id, def) { var el = document.querySelector('#mvLabMask ' + id); var v = el ? parseInt(el.value, 10) : NaN; return isNaN(v) ? def : v; }
    ST.params.rounds = Math.max(2, Math.min(60, num('#mlRounds', ST.params.rounds)));
    ST.params.concurrency = Math.max(1, Math.min(64, num('#mlConc', ST.params.concurrency)));
    ST.params.total = Math.max(1, Math.min(200, num('#mlTotal', ST.params.total)));
    ST.params.steps = Math.max(2, Math.min(10, num('#mlSteps', ST.params.steps)));
    var s = document.querySelector('#mvLabMask #mlStream'); if (s) ST.params.stream = !!s.checked;
    return { rounds: ST.params.rounds, concurrency: ST.params.concurrency, total: ST.params.total, steps: ST.params.steps, stream: ST.params.stream };
  }

  function startRun() {
    var params = collectParams();
    var model = ST.model || '';
    if (ST.target === 'mock' && (!model || String(model).indexOf('mock/') !== 0)) model = '';
    if (ST.target === 'live' && (!model || String(model).indexOf('mock/') === 0)) { toast('请先选择一个真实模型（点「选择真实模型」）'); ST.pickerOpen = true; render(); return; }
    if (ST.target === 'live' && !confirm('真实模式会真的向 ' + model + ' 发送测试请求并消耗该模型额度，继续？')) return;
    ST.job = { id: '', status: 'queued', progress: 0, stage: '提交中', running: true };
    ST.last = null;
    render();
    api('/api/lab/run', 'POST', { suite: ST.suite, target: ST.target, model: model, params: params }).then(function (j) {
      ST.job = { id: j.jobId, status: 'queued', progress: 0, stage: '排队中', running: true };
      pollJob(j.jobId);
    }).catch(function (e) { ST.job = { status: 'error', error: e.message, progress: 0, stage: '启动失败' }; render(); });
  }
  function pollJob(id) {
    api('/api/lab/job?id=' + encodeURIComponent(id)).then(function (j) {
      var job = j.job || {};
      if (job.status === 'done') {
        ST.job = { id: id, status: 'done', progress: 100, stage: '完成', running: false };
        ST.last = job.result; ST.results = [Object.assign({ atText: new Date().toLocaleString(), durationMs: 0, target: job.target, model: job.model }, Object.assign({}, job.result, { result: job.result }))].concat(ST.results).slice(0, 40);
        if (ST.tab === 'run') render(); loadHistory();
        return;
      }
      if (job.status === 'error') { ST.job = { id: id, status: 'error', error: job.error || '未知错误', progress: job.progress || 0, stage: '失败', running: false }; render(); return; }
      ST.job = { id: id, status: 'running', progress: job.progress || 0, stage: job.stage || '运行中', running: true };
      if (ST.tab === 'run') render();
      ST.poll = setTimeout(function () { pollJob(id); }, 400);
    }).catch(function (e) {
      ST.job = { id: id, status: 'error', error: e.message, progress: 0, stage: '查询失败', running: false }; render();
    });
  }

  window.MvLab = { open: open, close: close, state: ST, reload: function () { ST.caps = null; loadCaps(); } };
})();
