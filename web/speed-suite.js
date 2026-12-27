/* 极速与延迟中心 v2.3 —— 4 套 UI 共享（样式前缀 mvs- 完全隔离，不污染博朗/琥珀主题） */
(function () {
  if (window.__MV_SPEED_SUITE__) return;
  window.__MV_SPEED_SUITE__ = true;

  const S = {
    settings: null,
    stats: { recent: [], lastMs: null, avgMs: null, minMs: null, count: 0 },
    mvCatalog: [],
    enhOptions: [],
    tab: 0,
    chatModel: 'marvis/deepseek-v4.1-flash-external',
    chatBusy: false,
    chatAbort: null,
    chatMsgs: [],
    openModels: {},
    pipe: null,
    selPreset: {},
    fullStats: null,
    allModels: [],
    lastTestOut: (function () { try { return localStorage.getItem('mv_speed_out') || ''; } catch (e) { return ''; } })(),
  };

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function getKey() {
    if (window.__API_KEY__) return window.__API_KEY__;
    if (window.API_KEY) return window.API_KEY;
    if (window.ST && window.ST.apiKey) return window.ST.apiKey;
    try { return localStorage.getItem('apiKey') || localStorage.getItem('mv_api_key') || ''; } catch (e) { return ''; }
  }
  async function api(path, method, body, signal) {
    const headers = { 'X-Requested-With': 'fusion-web' };
    const k = getKey();
    if (k) headers['Authorization'] = 'Bearer ' + k;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const r = await fetch(path, { method: method || 'GET', headers, body: body !== undefined ? JSON.stringify(body) : undefined, signal });
    const j = await r.json().catch(() => ({ ok: false, error: 'HTTP ' + r.status }));
    return j;
  }
  function toast(msg) {
    if (typeof window.toast === 'function') { window.toast(msg); return; }
    let t = document.getElementById('mvsToast');
    if (!t) {
      t = document.createElement('div'); t.id = 'mvsToast'; t.className = 'mvs-toast'; document.body.appendChild(t);
    }
    t.textContent = msg; t.style.display = 'block';
    clearTimeout(t._t); t._t = setTimeout(() => { t.style.display = 'none'; }, 2800);
  }

  const CSS = `
  .mvs-pill{display:inline-flex;align-items:center;gap:4px;border:1px solid rgba(226,58,46,.25);background:rgba(226,58,46,.08);color:#E23A2E;border-radius:999px;padding:3px 9px;font:600 11px/1.3 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;cursor:pointer;user-select:none;white-space:nowrap;height:28px}
  .mvs-pill .mvs-dot{display:none}
  .mvs-mask{position:fixed;inset:0;background:rgba(8,10,15,.55);z-index:120000;display:none;align-items:flex-end;justify-content:center;backdrop-filter:blur(3px)}
  .mvs-mask.open{display:flex}
  .mvs-modal{width:100%;max-width:640px;max-height:90vh;background:#F7F7F9;color:#15171C;border-radius:22px 22px 0 0;display:flex;flex-direction:column;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.5;text-align:left;box-shadow:0 -8px 40px rgba(0,0,0,.25)}
  .mvs-modal *{box-sizing:border-box}
  .mvs-head{display:flex;align-items:center;justify-content:space-between;padding:16px 18px 10px;background:#F7F7F9;border-radius:22px 22px 0 0}
  .mvs-head h3{margin:0;font-size:18px;font-weight:700;color:#15171C}
  .mvs-sub{font-size:12px;color:#6E717B;margin-top:2px}
  .mvs-close{border:0;background:#E9E9EE;color:#333;font-size:18px;width:32px;height:32px;border-radius:50%;cursor:pointer;line-height:1}
  .mvs-tabs{display:flex;gap:6px;padding:2px 16px 12px;background:#F7F7F9;overflow-x:auto;scrollbar-width:none;-ms-overflow-style:none;align-items:center}
  .mvs-tabs::-webkit-scrollbar{display:none;height:0}
  .mvs-tab{flex:1 1 0;min-width:0;white-space:nowrap;border:1px solid #E2E3E8;background:#fff;color:#444;font-size:12px;font-weight:600;height:35px;line-height:33px;padding:0 6px;border-radius:10px;cursor:pointer;font-family:inherit;text-align:center;overflow:hidden}
  .mvs-tab.on{background:#E23A2E;color:#fff;border-color:#E23A2E}
  .mvs-body{padding:4px 16px 28px;overflow:auto;background:#F7F7F9;color:#15171C}
  .mvs-card{background:#fff;border:1px solid #E6E7EC;border-radius:16px;padding:14px;margin-bottom:12px;color:#15171C}
  .mvs-card h4{margin:0 0 10px;font-size:14px;font-weight:700;color:#15171C}
  .mvs-btn{border:1px solid #E2E3E8;background:#fff;color:#15171C;border-radius:12px;padding:9px 13px;font-size:13px;font-weight:600;cursor:pointer;font-family:inherit;display:inline-flex;align-items:center;justify-content:center;white-space:nowrap;flex:0 0 auto;gap:6px}
  .mvs-btn.primary{background:#E23A2E;color:#fff;border-color:#E23A2E}
  .mvs-btn.dark{background:#181A20;color:#fff;border-color:#181A20}
  .mvs-btn:disabled{opacity:.5;cursor:default}
  .mvs-preset-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
  .mvs-preset{border:2px solid #E6E7EC;background:#FAFAFC;border-radius:14px;padding:11px 8px;text-align:center;cursor:pointer;color:#15171C;font-family:inherit}
  .mvs-preset.on{border-color:#E23A2E;background:#FDECE9}
  .mvs-preset b{display:block;font-size:13px;margin-bottom:3px;color:#15171C}
  .mvs-preset span{font-size:11px;color:#6E717B;display:block;line-height:1.4}
  .mvs-seg{display:flex;flex-wrap:wrap;gap:6px}
  .mvs-seg button{border:1px solid #E2E3E8;background:#fff;color:#333;border-radius:999px;padding:6px 12px;font-size:12px;font-weight:600;cursor:pointer;font-family:inherit}
  .mvs-seg button.on{background:#181A20;color:#fff;border-color:#181A20}
  .mvs-row{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:9px 0;border-bottom:1px solid #F0F1F4;color:#15171C}
  .mvs-row:last-child{border-bottom:0}
  .mvs-row .mvs-k{font-size:13px;font-weight:600;color:#15171C}
  .mvs-row .mvs-d{font-size:11px;color:#7A7D87;margin-top:2px}
  .mvs-inp{border:1px solid #DCDEE5;border-radius:10px;padding:8px 10px;font-size:13px;background:#fff;color:#111;font-family:inherit;outline:none}
  .mvs-num{width:96px}
  .mvs-switch{position:relative;width:44px;height:25px;display:inline-block;flex-shrink:0}
  .mvs-switch input{opacity:0;width:0;height:0}
  .mvs-switch span{position:absolute;inset:0;background:#D5D7DE;border-radius:20px;transition:.15s;cursor:pointer}
  .mvs-switch span:before{content:"";position:absolute;width:19px;height:19px;left:3px;top:3px;border-radius:50%;background:#fff;transition:.15s}
  .mvs-switch input:checked+span{background:#E23A2E}
  .mvs-switch input:checked+span:before{transform:translateX(19px)}
  .mvs-grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:10px}
  .mvs-stat{background:#F4F5F8;border-radius:12px;padding:10px;text-align:center}
  .mvs-stat .mvs-v{font-size:21px;font-weight:800;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;color:#15171C}
  .mvs-stat .mvs-l{font-size:11px;color:#6E717B;margin-top:2px}
  .mvs-bars{display:flex;align-items:flex-end;gap:3px;height:88px;padding:8px;background:#F5F6F8;border-radius:12px}
  .mvs-bar{flex:1;background:#FF8A80;border-radius:3px 3px 0 0;min-height:3px;position:relative}
  .mvs-pre{background:#14161B;color:#E8EAEE;border-radius:12px;padding:11px;font:12px/1.6 ui-monospace,Menlo,monospace;white-space:pre-wrap;word-break:break-word;margin-top:10px;display:none}
  .mvs-msg{margin:8px 0;padding:10px 12px;border-radius:14px;max-width:92%;font-size:13px;line-height:1.6;word-break:break-word;white-space:pre-wrap}
  .mvs-msg.u{margin-left:auto;background:#E23A2E;color:#fff;border-bottom-right-radius:4px}
  .mvs-msg.a{background:#fff;border:1px solid #E4E5EB;color:#15171C;border-bottom-left-radius:4px}
  .mvs-think{background:#F4F4F7;color:#666A75;border-left:3px solid #C9CBD3;border-radius:8px;padding:7px 9px;font-size:12px;margin-bottom:6px;white-space:pre-wrap}
  .mvs-meta{font-size:10px;color:#8A8D96;margin-top:5px;font-family:ui-monospace,Menlo,monospace}
  .mvs-table{width:100%;border-collapse:collapse;font-size:11px;font-family:ui-monospace,Menlo,monospace;color:#222}
  .mvs-table td,.mvs-table th{padding:5px 4px;border-bottom:1px solid #EEE;text-align:left;color:#222}
  .mvs-btn.sm{padding:6px 10px;font-size:12px;border-radius:10px}
  .mvs-badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;background:#E8F7EF;color:#147A4D;font:700 10px/1.4 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;white-space:nowrap}
  .mvs-badge.on{background:#FDECE9;color:#B42A20}
  .mvs-tab{padding:0 4px}
  .mvs-toast{position:fixed;left:50%;bottom:120px;transform:translateX(-50%);background:#181A20;color:#fff;padding:9px 16px;border-radius:12px;font-size:13px;z-index:200000;display:none;max-width:88vw;text-align:center;font-family:sans-serif}
  @media(min-width:640px){.mvs-mask{align-items:center}.mvs-modal{border-radius:22px}}
  `;

  function injectCss() {
    if (document.getElementById('mvsStyle')) return;
    const st = document.createElement('style'); st.id = 'mvsStyle'; st.textContent = CSS;
    document.head.appendChild(st);
  }

  // ---- 被动监听所有界面发起的 /v1/chat/completions 流式请求首字节/首正文耗时 ----
  function installFetchObserver() {
    if (window.__mvsFetchObserved) return;
    window.__mvsFetchObserved = true;
    const of = window.fetch;
    window.fetch = async function (input, init) {
      const url = (typeof input === 'string') ? input : (input && input.url) || '';
      const isChat = /\/(v1\/)?(chat\/completions|responses)(\?|$)/.test(url) && (!init || !init.method || String(init.method).toUpperCase() === 'POST');
      const bodyModel = (init && typeof init.body === 'string') ? (() => { try { return JSON.parse(init.body).model; } catch (e) { return ''; } })() : '';
      if (!isChat) return of.apply(this, arguments);
      const t0 = performance.now();
      try {
        const resp = await of.apply(this, arguments);
        const tHdr = performance.now() - t0;
        if (resp && resp.ok && resp.body && (resp.headers.get('content-type') || '').includes('event-stream')) {
          try {
            const clone = resp.clone();
            (async () => {
              const rd = clone.body.getReader();
              const dec = new TextDecoder('utf-8');
              let buf = '', tFirstB = null, tTok = null, contentChars = 0;
              try {
                while (true) {
                  const r = await rd.read();
                  if (r.done) break;
                  const now = performance.now() - t0;
                  if (tFirstB === null) tFirstB = now;
                  buf += dec.decode(r.value, { stream: true });
                  const lines = buf.split('\n'); buf = lines.pop();
                  for (const ln of lines) {
                    if (!ln.startsWith('data:')) continue;
                    const ds = ln.slice(5).trim();
                    if (!ds || ds === '[DONE]') continue;
                    try {
                      const j = JSON.parse(ds);
                      for (const ch of (j.choices || [])) {
                        const d = ch.delta || {};
                        if ((d.content || d.reasoning_content) && tTok === null) {
                          tTok = now;
                        }
                        if (d.content) contentChars += String(d.content).length;
                      }
                    } catch (e) {}
                  }
                  if (tTok !== null || contentChars > 0) { try { await rd.cancel(); } catch (e) {} break; }
                }
              } catch (e) {}
              pushLocalStat({ model: bodyModel, hdrMs: Math.round(tHdr), firstMs: Math.round(tTok || tFirstB || tHdr), source: '界面实测' });
            })();
          } catch (e) {}
        } else {
          pushLocalStat({ model: bodyModel, hdrMs: Math.round(tHdr), firstMs: Math.round(tHdr), source: '非流式/其他' });
        }
        return resp;
      } catch (e) {
        throw e;
      }
    };
  }

  function setTestOut(text) {
    S.lastTestOut = String(text == null ? '' : text);
    try { localStorage.setItem('mv_speed_out', S.lastTestOut); } catch (e) {}
    const el = document.getElementById('mvsTestOut');
    if (el) { el.textContent = S.lastTestOut; el.style.display = S.lastTestOut ? 'block' : 'none'; }
  }
  function renderTestOut() {
    const el = document.getElementById('mvsTestOut');
    if (el) { el.textContent = S.lastTestOut || ''; el.style.display = S.lastTestOut ? 'block' : 'none'; }
  }

  function pushLocalStat(rec) {
    const arr = S.stats.recent || (S.stats.recent = []);
    rec.ts = Date.now();
    arr.push(rec);
    if (arr.length > 50) arr.shift();
    S.stats.lastMs = rec.firstMs;
    renderPill();
    window.dispatchEvent(new CustomEvent('mv-ttft', { detail: rec }));
  }

  async function refreshStats() {
    try {
      const j = await api('/api/latency_stats');
      if (j && j.ok && Array.isArray(j.recent)) {
        // 合并服务端记录（以服务端记录为准补充非界面来源请求）
        if (j.recent.length && (!S.stats.recent || !S.stats.recent.length)) {
          S.stats.recent = j.recent.slice(-50);
          S.stats.lastMs = S.stats.recent.length ? S.stats.recent[S.stats.recent.length - 1].firstMs : null;
        }
        renderPill();
        if (isOpen() && S.tab === 1) renderTab1Dynamic();
      }
    } catch (e) {}
  }

  function renderPill() {
    const last = S.stats.lastMs;
    let txt = '首字 --ms';
    if (last !== null && last !== undefined) {
      txt = last >= 1000 ? ('首字 ' + (last / 1000).toFixed(2) + 's') : ('首字 ' + Math.round(last) + 'ms');
    }
    const rsub = document.getElementById('mvRedTopSub');
    if (rsub) rsub.textContent = '本机 OpenAI 兼容网关 · ' + txt + ' ⚡';
    document.querySelectorAll('.mvs-pill').forEach(el => {
      el.innerHTML = '<span style="display:inline-block;width:6px;height:6px;border-radius:50%;background:' + (last != null && last <= 800 ? '#22A06B' : '#E23A2E') + ';margin-right:4px"></span>' + esc(txt);
      el.title = '点击打开「极速与延迟中心」';
    });
  }

  function mountPill() {
    injectCss();
    if (!document.getElementById('mvsMask')) {
      const m = document.createElement('div');
      m.id = 'mvsMask'; m.className = 'mvs-mask';
      m.addEventListener('click', (e) => { if (e.target === m) close(); });
      document.body.appendChild(m);
    }
    renderPill();
  }

  function isOpen() { const m = document.getElementById('mvsMask'); return m && m.classList.contains('open'); }

  function open(tab) {
    S.tab = tab == null ? S.tab : tab;
    const m = document.getElementById('mvsMask');
    m.classList.add('open');
    renderShell();
    loadData();
  }
  function close() {
    const m = document.getElementById('mvsMask');
    if (m) m.classList.remove('open');
    if (S.chatAbort) { try { S.chatAbort.abort(); } catch (e) {} S.chatAbort = null; S.chatBusy = false; }
  }

  function renderShell() {
    const m = document.getElementById('mvsMask');
    const tabs = ['极速', '测速', '直聊', '模型', '模式', '统计'];
    m.innerHTML = '<div class="mvs-modal" onclick="event.stopPropagation()">' +
      '<div class="mvs-head"><div><h3>极速与延迟中心</h3><div class="mvs-sub">热生效免重启 · 速度 / 统计 / 回退 / 备份一站式</div></div><button class="mvs-close" onclick="MvSpeed.close()">✕</button></div>' +
      '<div class="mvs-tabs">' + tabs.map((t, i) => '<button class="mvs-tab' + (S.tab === i ? ' on' : '') + '" onclick="MvSpeed.switchTab(' + i + ')">' + t + '</button>').join('') + '</div>' +
      '<div class="mvs-body" id="mvsBody"></div></div>';
  }

  async function loadData() {
    if (S.tab === 5) {
      const [st, ms, pl, stt, mdls] = await Promise.all([
        api('/api/marvis/settings'),
        api('/api/marvis/models', 'POST', { action: 'list' }),
        api('/api/pipeline'),
        api('/api/stats'),
        api('/v1/models'),
      ]);
      if (st && st.settings) S.settings = st.settings;
      if (ms && ms.catalog) { S.mvCatalog = ms.catalog; S.enhOptions = ms.enhanceOptions || []; }
      if (pl && pl.pipeline) S.pipe = pl.pipeline;
      if (stt && stt.ok) S.fullStats = stt;
      if (mdls && mdls.data) S.allModels = mdls.data.map(m => m.id);
      renderBody();
      return;
    }
    const [st, ms, pl] = await Promise.all([
      api('/api/marvis/settings'),
      api('/api/marvis/models', 'POST', { action: 'list' }),
      api('/api/pipeline'),
    ]);
    if (st && st.settings) S.settings = st.settings;
    if (ms && ms.catalog) { S.mvCatalog = ms.catalog; S.enhOptions = ms.enhanceOptions || []; }
    if (pl && pl.pipeline) S.pipe = pl.pipeline;
    renderBody();
  }

  function renderBody() {
    const b = document.getElementById('mvsBody');
    if (!b) return;
    if (window.MvPicker && window.MvPicker.isOpen && window.MvPicker.isOpen()) return;
    if (S.tab === 0) renderTab0(b);
    else if (S.tab === 1) renderTab1(b);
    else if (S.tab === 2) renderTab2(b);
    else if (S.tab === 3) renderTab3(b);
    else if (S.tab === 4) renderTab4(b);
    else renderTab5(b);
  }

  // ---- Tab 0：极速调节 ----
  function renderTab0(b) {
    const s = S.settings || {};
    const defEff = s.defaultReasoningEffort == null ? 'low' : s.defaultReasoningEffort;
    const presets = [
      { id: 'turbo', name: '⚡ 极速秒回', desc: 'low 低思考直接出正文\n0ms 节流 · 预热长连接', eff: 'low', gap: 0 },
      { id: 'balanced', name: '🛡 均衡稳态', desc: 'low 低思考 + 120ms 间隔\n官方码直签 · 防风控更稳', eff: 'low', gap: 120 },
      { id: 'think', name: '🧠 深度思考', desc: 'high 高思考强度\n适合复杂推理与数学代码', eff: 'high', gap: 120 },
    ];
    const segBtn = (val, cur, label) => '<button class="' + (val === cur ? 'on' : '') + '" onclick="MvSpeed.setEff(\'' + val + '\')">' + label + '</button>';
    b.innerHTML =
      '<div class="mvs-card"><h4>一键速度预设</h4><div class="mvs-preset-grid">' +
      presets.map(p => '<button class="mvs-preset' + (defEff === p.eff && Number(s.minGapMs) === p.gap ? ' on' : '') + '" onclick="MvSpeed.preset(\'' + p.id + '\')"><b>' + p.name + '</b><span>' + esc(p.desc).replace(/\n/g, '<br>') + '</span></button>').join('') +
      '</div><div class="mvs-sub" style="margin-top:8px">提示：实测马维斯默认带长思维链（先思考几百字才出正文）。设 low 可跳过冗长思考直接吐正文，实测正文首字立省数秒。</div></div>' +

      '<div class="mvs-card"><h4>马维斯默认思考强度（客户端未指定时生效）</h4>' +
      '<div class="mvs-seg">' + segBtn('', defEff, '跟随上游') + segBtn('low', defEff, 'low · 极速出字') + segBtn('high', defEff, 'high · 深度思考') + segBtn('max', defEff, 'max · 最深') + '</div>' +
      '<div class="mvs-sub" style="margin-top:6px">上游只认 low / high / max（medium 会自动按 high 处理）。</div></div>' +

      '<div class="mvs-card"><h4>出票与网络连接参数</h4>' +
      '<div class="mvs-row"><div><div class="mvs-k">上游请求最小间隔（ms）</div><div class="mvs-d">0 = 不人为等待（当年 0.2s 级路径），怕 429 可调 120~400</div></div>' +
      '<div class="row" style="display:flex;gap:4px"><input id="mvsMinGap" class="mvs-inp mvs-num" type="number" min="0" max="60000" value="' + (s.minGapMs || 0) + '"><button class="mvs-btn" onclick="MvSpeed.saveGap()">保存</button></div></div>' +
      '<div class="mvs-row"><div><div class="mvs-k">qimei36 设备码模式</div><div class="mvs-d">official = 官方可信码本地 2ms 直签（最快）；fresh = 后台预热新码池</div></div>' +
      '<select class="mvs-inp" style="width:170px" onchange="MvSpeed.saveSet({qimeiMode:this.value})">' +
      ['official', 'fresh', 'fixed'].map(v => '<option value="' + v + '"' + (s.qimeiMode === v ? ' selected' : '') + '>' + v + '</option>').join('') + '</select><button class="mvs-btn" style="flex:0 0 auto;margin-left:6px;padding:8px 10px" onclick="MvPicker&&MvPicker.openSettings(\'qimeiMode\')">详情</button></div>' +
      '<div class="mvs-row"><div><div class="mvs-k">启动预热长连接</div><div class="mvs-d">后台预建 2 条已握手 TCP/TLS 连接（不发任何消息），消除首请求 TLS 握手</div></div>' +
      '<label class="mvs-switch"><input type="checkbox" ' + (s.prewarm !== false ? 'checked' : '') + ' onchange="MvSpeed.saveSet({prewarm:this.checked})"><span></span></label></div>' +
      '<div class="mvs-row"><div><div class="mvs-k">TCP_NODELAY 禁 Nagle</div><div class="mvs-d">关闭小包合并延迟（上游和客户端双向启用，减少 SSE 卡顿延迟）</div></div>' +
      '<label class="mvs-switch"><input type="checkbox" ' + (s.tcpNoDelay !== false ? 'checked' : '') + ' onchange="MvSpeed.saveSet({tcpNoDelay:this.checked})"><span></span></label></div>' +
      '<div class="mvs-row"><div><div class="mvs-k">官方可信 qimei36</div><div class="mvs-d">36 位 hex，留空则回退 fresh 申请</div></div></div>' +
      '<div style="display:flex;gap:6px"><input id="mvsOq" class="mvs-inp" style="flex:1;font-family:monospace;font-size:12px" value="' + esc(s.officialQimei36 || '') + '"><button class="mvs-btn" onclick="MvSpeed.saveSet({officialQimei36:document.getElementById(\'mvsOq\').value})">保存</button></div>' +
      '</div>' +

      '<div class="mvs-card"><h4>上下文与首行（给长对话减负）</h4>' +
      '<div class="mvs-sub" style="margin-bottom:8px">历史实测：上下文 >80k 字符时上游首字中位数约 4.7s，而 <1k 时约 1.4s。给需要省上下文的模型在「按模型调优」里勾选「上下文裁剪」。</div>' +
      '<div class="mvs-row"><div><div class="mvs-k">首行防 403 改写策略</div></div><select class="mvs-inp" style="width:130px" onchange="MvSpeed.saveSet({firstLineMode:this.value})">' +
      [['blocked', '被拦时改写(推荐)'], ['off', '不改写'], ['always', '总是改写']].map(([v, t]) => '<option value="' + v + '"' + (s.firstLineMode === v ? ' selected' : '') + '>' + t + '</option>').join('') + '</select><button class="mvs-btn" style="flex:0 0 auto;margin-left:6px;padding:8px 10px" onclick="MvPicker&&MvPicker.openSettings(\'firstLineMode\')">详情</button></div></div>' +
      '<div class="mvs-card"><h4>更多能力</h4><div style="display:flex;gap:8px;flex-wrap:wrap">' +
      '<button class="mvs-btn" onclick="MvSpeed.switchTab(5)">请求统计 · 回退 · 备份</button>' +
      '<button class="mvs-btn" onclick="MvSpeed.switchTab(4)">切换破甲 / 模式</button>' +
      '<button class="mvs-btn" onclick="MvSpeed.switchTab(1)">测速记录</button></div></div>';
  }

  // ---- Tab 1：测速与记录 ----
  function renderTab1(b) {
    b.innerHTML =
      '<div class="mvs-card"><h4>实时首字延迟仪表盘</h4>' +
      '<div class="mvs-grid3"><div class="mvs-stat"><div class="mvs-v" id="mvsLastV">--</div><div class="mvs-l">最近首字 ms</div></div>' +
      '<div class="mvs-stat"><div class="mvs-v" id="mvsMinV">--</div><div class="mvs-l">最优首字 ms</div></div>' +
      '<div class="mvs-stat"><div class="mvs-v" id="mvsAvgV">--</div><div class="mvs-l">平均首字 ms</div></div></div>' +
      '<div class="mvs-bars" id="mvsBars"></div>' +
      '<div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">' +
      '<button class="mvs-btn primary" onclick="MvSpeed.testChatTtfb()">实测一发正文首字（发1条极短消息）</button>' +
      '<button class="mvs-btn" onclick="MvSpeed.testNet()">测网络握手与签名（0 对话）</button></div>' +
      '<div class="mvs-pre" id="mvsTestOut"></div></div>' +
      '<div class="mvs-card"><h4>最近请求记录</h4><div id="mvsRecentTable" style="max-height:240px;overflow:auto"></div></div>';
    renderTab1Dynamic();
    renderTestOut();
  }

  function renderTab1Dynamic() {
    const arr = (S.stats.recent || []).slice(-30);
    const vals = arr.map(x => Number(x.firstMs || 0)).filter(v => v > 0);
    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    setTxt('mvsLastV', vals.length ? vals[vals.length - 1] : '--');
    setTxt('mvsMinV', vals.length ? Math.min.apply(null, vals) : '--');
    setTxt('mvsAvgV', vals.length ? Math.round(vals.reduce((a, b) => a + b, 0) / vals.length) : '--');
    const bars = document.getElementById('mvsBars');
    if (bars) {
      const mx = Math.max.apply(null, vals.concat([1500]));
      bars.innerHTML = vals.slice(-30).map(v => '<div class="mvs-bar" title="' + v + 'ms" style="height:' + Math.max(4, Math.min(100, Math.round(v / mx * 100))) + '%;background:' + (v <= 500 ? '#22A06B' : (v <= 1200 ? '#F59E0B' : '#FF8A80')) + '"></div>').join('');
    }
    const tbl = document.getElementById('mvsRecentTable');
    if (tbl) {
      tbl.innerHTML = arr.length ? '<table class="mvs-table"><tr><th>模型</th><th>首字ms</th><th>来源</th></tr>' +
        arr.slice().reverse().map(r => '<tr><td style="max-width:170px;overflow:hidden;text-overflow:ellipsis">' + esc(String(r.model || '').replace(/^marvis\//, '')) + '</td><td style="font-weight:700">' + r.firstMs + '</td><td>' + esc(r.source || 'API') + '</td></tr>').join('') + '</table>'
        : '<div class="mvs-sub">还没有记录。点上方「实测一发正文首字」或在「极速直聊」发一句话即可看到真实首字毫秒数。</div>';
    }
  }

  // ---- Tab 2：极速直聊（自带思考折叠与精确首正文计时） ----
  function renderTab2(b) {
    const models = (S.mvCatalog || []).filter(m => m.enabled !== false);
    if (!models.length) {
      b.innerHTML = '<div class="mvs-card"><div class="mvs-sub">模型目录加载中…</div></div>';
      loadData();
      return;
    }
    b.innerHTML =
      '<div class="mvs-card"><div style="display:flex;gap:8px;align-items:center;margin-bottom:8px">' +
      '<span class="mvs-sub">模型</span><select id="mvsChatSel" class="mvs-inp" style="flex:1" onchange="MvSpeed.setChatModel(this.value)">' +
      models.map(m => '<option value="' + esc(m.id) + '"' + (S.chatModel === m.id ? ' selected' : '') + '>' + esc(m.slot) + ' · ' + esc(m.label || '') + '</option>').join('') +
      '</select><button class="mvs-btn" style="flex:0 0 auto;padding:8px 10px" title="全屏模型选择页（分组/搜索/收藏）" onclick="MvSpeed.pickChatModel()">🔍 选择页</button></div>' +
      '<div id="mvsChatList" style="max-height:340px;overflow:auto;padding:2px"></div>' +
      '<div style="display:flex;gap:8px;margin-top:8px">' +
      '<input id="mvsChatInp" class="mvs-inp" style="flex:1" placeholder="输入一句话，直接看真实首字毫秒数…" onkeydown="if(event.key===\'Enter\')MvSpeed.sendChat()">' +
      '<button class="mvs-btn primary" id="mvsChatBtn" onclick="MvSpeed.sendChat()">发送</button></div></div>';
    renderChatMsgs();
  }

  function renderChatMsgs() {
    const box = document.getElementById('mvsChatList');
    if (!box) return;
    box.innerHTML = S.chatMsgs.map(m => {
      if (m.role === 'user') return '<div class="mvs-msg u">' + esc(m.content) + '</div>';
      const th = m.reasoning ? '<div class="mvs-think">思考过程：\n' + esc(m.reasoning) + '</div>' : (m.streaming ? '<div class="mvs-sub" style="margin-bottom:4px">正在连接上游并思考中…</div>' : '');
      const meta = m.meta ? '<div class="mvs-meta">' + esc(m.meta) + '</div>' : '';
      return '<div class="mvs-msg a">' + th + (esc(m.content) || '') + (m.streaming ? '▍' : '') + meta + '</div>';
    }).join('');
    box.scrollTop = box.scrollHeight;
  }

  // ---- Tab 3：按模型调优 ----
  function renderTab3(b) {
    b.innerHTML =
      '<div class="mvs-card"><h4>马维斯每模型独立调节</h4><div class="mvs-sub">思考档位优先级：按模型指定 > 客户端自带 > 全局默认。改完立即写入配置，下一个请求生效。</div></div>' +
      (S.mvCatalog || []).map(m => {
        const eff = m.reasoningEffort || 'inherit';
        const enh = m.enhance || [];
        return '<div class="mvs-card" style="padding:11px 12px;margin-bottom:8px">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px">' +
          '<div style="min-width:0"><div style="font-weight:700;font-size:13px;color:#15171C;font-family:ui-monospace,Menlo,monospace;word-break:break-all">' + esc(m.slot) + '</div>' +
          '<div class="mvs-sub">' + esc(m.label || '') + '</div></div>' +
          '<select class="mvs-inp" style="width:130px;padding:6px 8px;font-size:12px" onchange="MvSpeed.setSlotEff(\'' + esc(m.slot) + '\',this.value)">' +
          [['inherit', '跟随全局'], ['low', 'low 极速'], ['high', 'high 深思'], ['max', 'max 最深'], ['off', 'off 不传参']].map(([v, t]) => '<option value="' + v + '"' + (eff === v ? ' selected' : '') + '>' + t + '</option>').join('') +
          '</select></div>' +
          '<div style="display:flex;gap:8px;margin-top:8px;align-items:center;justify-content:space-between">' +
          '<label style="font-size:12px;color:#333;display:flex;align-items:center;gap:6px;cursor:pointer"><input type="checkbox" ' + (enh.includes('contextTrim') ? 'checked' : '') + ' onchange="MvSpeed.toggleSlotEnh(\'' + esc(m.slot) + '\',\'contextTrim\',this.checked)">长对话裁剪上下文(加速首字)</label>' +
          '<span class="mvs-sub">' + (m.context && typeof m.context === 'string' ? esc(m.context) : '') + '</span></div></div>';
      }).join('');
  }

  // ---- Tab 4：模式与破甲提示词（一键切换 + 编辑 + 新建） ----
  function renderTab4(b) {
    const pl = S.pipe;
    if (!pl || !pl.features) { b.innerHTML = '<div class="mvs-card"><div class="mvs-sub">正在读取模式配置…</div></div>'; loadData(); return; }
    const jb = pl.features.jailbreak || { presets: [] };
    const sp = pl.features.systemPrompt || { presets: [] };
    const jbAct = jb.enabled ? (((jb.presets || []).find(p => p.enabled) || {}).id || '') : '';
    const spAct = sp.enabled ? (((sp.presets || []).find(p => p.enabled) || {}).id || '') : '';
    const selJb = S.selPreset.jailbreak != null ? S.selPreset.jailbreak : jbAct;
    const selSp = S.selPreset.systemPrompt != null ? S.selPreset.systemPrompt : spAct;
    const jbSel = (jb.presets || []).find(p => p.id === selJb) || (jb.presets || [])[0] || {};
    const spSel = (sp.presets || []).find(p => p.id === selSp) || (sp.presets || [])[0] || {};

    const modeCard = (fid, fc, actId, selId, selP, title, tip) =>
      '<div class="mvs-card"><h4>' + title + '</h4><div class="mvs-sub" style="margin-bottom:8px">' + tip + '</div>' +
      '<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px">' +
      '<button class="mvs-btn' + (!actId ? ' primary' : '') + '" onclick="MvSpeed.activatePreset(\'' + fid + '\',\'\')">原生（关闭）</button>' +
      (fc.presets || []).map(p => '<button class="mvs-btn' + (actId === p.id ? ' primary' : '') + '" onclick="MvSpeed.activatePreset(\'' + fid + '\',\'' + p.id + '\')" title="点此启用该预设">' + esc(p.name) + '</button>').join('') +
      '</div>' +
      '<div class="mvs-row" style="margin-bottom:4px"><div><div class="mvs-k">编辑预设</div><div class="mvs-d">点上方胶囊可切换生效预设；下方改完点保存即热生效</div></div>' +
      '<div style="display:flex;gap:6px"><button class="mvs-btn" onclick="MvSpeed.addPreset(\'' + fid + '\')">＋新建</button>' +
      ((fc.presets || []).length > 1 ? '<button class="mvs-btn" onclick="MvSpeed.deletePreset(\'' + fid + '\',\'' + selP.id + '\')">删除</button>' : '') + '</div></div>' +
      '<select class="mvs-inp" style="width:100%;margin-bottom:6px" onchange="MvSpeed.pickPreset(\'' + fid + '\',this.value)">' +
      (fc.presets || []).map(p => '<option value="' + p.id + '"' + (p.id === selP.id ? ' selected' : '') + '>' + esc(p.name) + (p.id === actId ? '（生效中）' : '') + '</option>').join('') + '</select>' +
      '<div class="mvs-row" style="margin:4px 0"><div class="mvs-k">注入方式</div>' +
      '<select class="mvs-inp" style="width:130px" onchange="MvSpeed.savePresetField(\'' + fid + '\',\'' + selP.id + '\',\'mode\',this.value)">' +
      [['prepend', 'prepend 前插'], ['append', 'append 后附'], ['replace', 'replace 替换'], ['user', 'user 注入'], ['assistant', 'assistant 预置']].map(([v, t]) => '<option value="' + v + '"' + ((selP.mode || 'prepend') === v ? ' selected' : '') + '>' + t + '</option>').join('') + '</select></div>' +
      '<textarea id="mvsPresetText_' + fid + '" class="mvs-inp" style="width:100%;min-height:120px;font-family:ui-monospace,Menlo,monospace;font-size:12px;padding:8px;line-height:1.6;resize:vertical">' + esc(selP.text || '') + '</textarea>' +
      '<div style="display:flex;gap:6px;margin-top:6px"><input id="mvsPresetName_' + fid + '" class="mvs-inp" style="flex:1" value="' + esc(selP.name || '') + '" placeholder="预设名称">' +
      '<button class="mvs-btn primary" onclick="MvSpeed.savePresetText(\'' + fid + '\',\'' + selP.id + '\')">保存</button></div>' +
      '<div class="mvs-sub" style="margin-top:6px">当前状态：' + (actId ? '已启用「' + esc(((fc.presets || []).find(p => p.id === actId) || {}).name || actId) + '」，对马维斯与所有车道生效' : '未启用（纯原生请求）') + '</div></div>';

    b.innerHTML =
      '<div class="mvs-card" style="background:#FFF7E6;border:1px solid #F4D9A6"><h4>⚡ 模式切换说明</h4><div class="mvs-sub">「破甲提示词」和「系统提示词」都可一键切换生效预设，选完立刻作用于下一个请求，不用重启。<br>马维斯车道也吃这两个模式（旧版本全局开关对马维斯不生效的 bug 已修）。</div></div>' +
      modeCard('jailbreak', jb, jbAct, selJb, jbSel, '破甲提示词模式（Jailbreak）', '默认全关 · 点胶囊选一个即启用，点「原生」关闭') +
      modeCard('systemPrompt', sp, spAct, selSp, spSel, '系统提示词模式（System Prompt）', '给对话统一加/改 system 指令，可多预设切换');
  }

  // ---- Tab 5：请求统计 · 回退熔断 · 备份恢复（v2.5 新增） ----
  function renderTab5(b) {
    const st = S.fullStats;
    if (!st) {
      b.innerHTML = '<div class="mvs-card"><div class="mvs-sub">正在读取请求统计…</div></div>';
      return;
    }
    const t = st.totals || {};
    const lat = st.latency || {};
    const models = st.models || [];
    const lanes = st.lanes || [];
    const errs = st.errors || [];
    const brs = st.breakers || [];
    const fb = st.fallback || { enabled: false, model: '' };
    const allModels = S.allModels || [];
    const fbOpts = ['<option value="">（不设置兜底：只使用模型级映射）</option>'].concat(allModels.map(id =>
      '<option value="' + esc(id) + '"' + (fb.model === id ? ' selected' : '') + '>' + esc(id) + '</option>')).join('');
    const statCard = (v, l) => '<div class="mvs-stat"><div class="mvs-v">' + v + '</div><div class="mvs-l">' + l + '</div></div>';
    const modelRows = models.length ? models.map(m =>
      '<tr><td style="max-width:150px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="' + esc(m.name) + '">' + esc(m.name) + '</td>' +
      '<td>' + m.count + '</td><td>' + m.successRate + '%</td><td>' + (m.avgFirstMs || m.avgMs || '-') + '</td><td>' + m.tokensIn + '/' + m.tokensOut + '</td></tr>').join('')
      : '<tr><td colspan="5" style="color:#888">还没有请求记录</td></tr>';
    const laneRows = lanes.length ? lanes.map(l =>
      '<tr><td>' + esc(l.name) + '</td><td>' + l.count + '</td><td>' + l.successRate + '%</td><td>' + (l.avgFirstMs || l.avgMs || '-') + '</td></tr>').join('')
      : '<tr><td colspan="4" style="color:#888">暂无车道数据</td></tr>';
    const errHtml = errs.length ? errs.slice().reverse().map(e =>
      '<div class="mvs-sub" style="padding:5px 0;border-bottom:1px solid #F0F1F4"><span style="color:#E23A2E;font-weight:700">[' + e.status + ']</span> ' + esc(e.clock || '') + ' · ' + esc(e.model || '') + ' — ' + esc(e.err || '') + '</div>').join('')
      : '<div class="mvs-sub">最近没有错误记录，运行良好。</div>';
    const brHtml = brs.length ? brs.map(x =>
      '<div class="mvs-row"><div style="min-width:0"><div class="mvs-k" style="font-family:monospace;word-break:break-all">' + esc(x.model) + '</div><div class="mvs-d">' + esc(x.lastErr || '') + '</div></div>' +
      '<div style="display:flex;align-items:center;gap:6px;flex:0 0 auto"><span class="mvs-badge' + (x.open ? ' on' : '') + '">' + (x.open ? ('熔断中 ' + x.retryInSec + 's') : ('失败 ' + x.fails + ' 次')) + '</span>' +
      '<button class="mvs-btn sm" onclick="MvSpeed.resetBreaker(this.getAttribute(\'data-m\'))" data-m="' + esc(x.model) + '">解除</button></div></div>').join('')
      : '<div class="mvs-sub">没有熔断中的模型。</div>';
    const key = getKey();
    b.innerHTML =
      '<div class="mvs-card"><div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px">' +
      '<h4 style="margin:0">请求统计与健康度</h4><div style="display:flex;gap:6px"><button class="mvs-btn sm" onclick="MvSpeed.reloadStats()">刷新</button>' +
      '<button class="mvs-btn sm" onclick="MvSpeed.resetStats()">清零</button></div></div>' +
      '<div class="mvs-grid3">' + statCard(t.requests || 0, '总请求') + statCard((t.successRate != null ? t.successRate : 100) + '%', '成功率') + statCard(t.fallback || 0, '自动回退') + '</div>' +
      '<div class="mvs-grid3" style="margin-top:8px;margin-bottom:0">' + statCard(lat.p50 ? lat.p50 + 'ms' : '--', '首字 P50') + statCard(lat.p95 ? lat.p95 + 'ms' : '--', '首字 P95') + statCard((t.tokensIn || 0) + '/' + (t.tokensOut || 0), 'Token 入/出') + '</div>' +
      '<div class="mvs-sub" style="margin-top:8px">统计起始 ' + esc(st.since || '') + ' · 流式 ' + (t.stream || 0) + ' 次 · 平均耗时 ' + (t.avgMs || 0) + 'ms</div></div>' +

      '<div class="mvs-card"><h4>按模型排行（Top ' + models.length + '）</h4><div style="overflow:auto"><table class="mvs-table"><tr><th>模型</th><th>次数</th><th>成功率</th><th>首字ms</th><th>Token</th></tr>' + modelRows + '</table></div></div>' +
      '<div class="mvs-card"><h4>按车道 / 来源</h4><table class="mvs-table"><tr><th>车道</th><th>次数</th><th>成功率</th><th>首字ms</th></tr>' + laneRows + '</table></div>' +

      '<div class="mvs-card"><h4>失败自动回退（兜底模型 + 熔断）</h4>' +
      '<div class="mvs-row"><div><div class="mvs-k">开启自动回退与熔断</div><div class="mvs-d">模型返回 404/429/5xx 时自动切到兜底模型；连续 3 次失败熔断 45 秒</div></div>' +
      '<label class="mvs-switch"><input type="checkbox" id="mvsFbOn"' + (fb.enabled ? ' checked' : '') + '><span></span></label></div>' +
      '<div class="mvs-row" style="border-bottom:0"><div style="min-width:0"><div class="mvs-k">兜底模型</div><div class="mvs-d">选择任意可用模型 ID（如 marvis/deepseek-v4.1-flash-external）</div></div></div>' +
      '<select id="mvsFbModel" class="mvs-inp" style="width:100%">' + fbOpts + '</select>' +
      '<div style="display:flex;gap:8px;margin-top:8px"><button class="mvs-btn primary" onclick="MvSpeed.saveFallback()">保存回退设置</button></div>' +
      '<div style="margin-top:10px"><div class="mvs-sub" style="font-weight:600;margin-bottom:4px">熔断状态</div>' + brHtml + '</div></div>' +

      '<div class="mvs-card"><h4>最近错误</h4><div style="max-height:160px;overflow:auto">' + errHtml + '</div></div>' +

      '<div class="mvs-card"><h4>数据与备份恢复</h4>' +
      '<div class="mvs-sub" style="margin-bottom:8px">导出包含账号、渠道 Key、分组、模式预设、回退设置的完整 JSON；恢复时合并更新，不会改动当前 API Key 与端口。</div>' +
      '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
      '<button class="mvs-btn primary" onclick="MvSpeed.exportBackup()">导出完整备份</button>' +
      '<label class="mvs-btn" style="cursor:pointer">导入恢复备份<input type="file" accept="application/json,.json" style="display:none" onchange="MvSpeed.restoreBackup(this)"></label>' +
      '<button class="mvs-btn" onclick="MvSpeed.reloadStats()">刷新统计</button></div>' +
      '<div class="mvs-pre" id="mvsBackupOut"></div></div>';
  }

  // ---- Actions ----
  async function saveSet(patch, silent) {
    const r = await api('/api/marvis/settings', 'POST', patch);
    if (r && r.ok) {
      S.settings = r.settings || Object.assign({}, S.settings || {}, patch);
      if (!silent) toast('已热保存生效');
      return true;
    }
    toast('保存失败：' + ((r && r.error) || '未知错误'));
    return false;
  }

  const ACTIONS = {
    open, close,
    switchTab(i) { S.tab = i; renderShell(); renderBody(); if (i !== 1 && i !== 2) loadData(); },
    async preset(id) {
      if (id === 'turbo') await saveSet({ defaultReasoningEffort: 'low', minGapMs: 0, qimeiMode: 'official', prewarm: true, tcpNoDelay: true });
      else if (id === 'balanced') await saveSet({ defaultReasoningEffort: 'low', minGapMs: 120, qimeiMode: 'official', prewarm: true, tcpNoDelay: true });
      else if (id === 'think') await saveSet({ defaultReasoningEffort: 'high', minGapMs: 120 });
      else await saveSet({ defaultReasoningEffort: 'max', minGapMs: 120 });
      loadData();
    },
    async setEff(v) {
      const ok = await saveSet({ defaultReasoningEffort: v });
      try { window.dispatchEvent(new Event('mvs-red-refresh')); } catch (e) {}
      if (isOpen()) { S.tab = Math.min(S.tab, 4); renderBody(); }
      return ok;
    },
    refreshActive() { if (isOpen()) loadData(); },
    async saveGap() { await saveSet({ minGapMs: Math.max(0, parseInt(document.getElementById('mvsMinGap').value || '0', 10) || 0) }); },
    saveSet(patch) { saveSet(patch); },

    async testNet() {
      const out = document.getElementById('mvsTestOut');
      if (out) { out.style.display = 'block'; out.textContent = '正在测 TCP/TLS 握手与本地签名（不发对话消息）…'; }
      const r = await api('/api/speedtest', 'POST', { mode: 'net' });
      const d = (r && r.rtt) || {};
      setTestOut('【纯网络与本地签名 · ' + new Date().toLocaleString() + '】\nTCP 往返最低/中位：' + d.tcpMinMs + ' / ' + d.tcpMedianMs + ' ms\n全新 TLS 握手最低/中位：' + d.tlsMinMs + ' / ' + d.tlsMedianMs + ' ms\n本地 uskey 签名：' + d.uskeyLocalMs + ' ms/次\n池内空闲长连接：' + JSON.stringify(((r || {}).settings || {}).poolIdle || {}));
    },
    async testChatTtfb() {
      if (!confirm('将向马维斯发送 1 条极短测试消息（hi，max_tokens=16）测真实正文首字。确认发送？')) return;
      const out = document.getElementById('mvsTestOut');
      if (out) { out.style.display = 'block'; out.textContent = '正在请求上游，请稍候…'; }
      const r = await api('/api/speedtest', 'POST', { mode: 'chat' });
      if (r && r.ok) {
        pushLocalStat({ model: r.model, firstMs: r.firstContentMs || r.firstByteMs || r.totalMs, source: '手动实测' });
        renderTab1Dynamic();
        setTestOut('【实测成功 HTTP 200 · ' + new Date().toLocaleString() + '】\n首个响应头到达：' + r.ttfbHeadersMs + ' ms\n首个流式数据块：' + r.firstByteMs + ' ms\n首个有效内容（正文或思考）：' + (r.firstContentMs || r.firstByteMs) + ' ms\n本次耗时：' + r.totalMs + ' ms\n思考档位：' + (r.reasoningEffort || '默认') + '\n模型：' + r.model + ' · 账号：' + r.account);
      } else {
        setTestOut('测试未成功：' + ((r && r.error) || '未知错误') + '\n（若提示登录失效，请点「QQ/微信登录」扫码或粘贴鱼登录凭证）');
      }
    },

    setChatModel(v) { S.chatModel = v; },
    pickChatModel() {
      if (!(window.MvPicker && window.MvPicker.openModels)) { toast('选择页加载中，请稍后再点'); return; }
      window.MvPicker.openModels({ title: '选择直聊模型', value: S.chatModel, allowDefault: false,
        onPick: v => { S.chatModel = v; const sel = document.getElementById('mvsChatSel'); if (sel) { sel.value = v; sel.dispatchEvent(new Event('change', { bubbles: true })); } toast('直聊模型：' + v); } });
    },
    async sendChat() {
      if (S.chatBusy) {
        if (S.chatAbort) S.chatAbort.abort();
        return;
      }
      const inp = document.getElementById('mvsChatInp');
      const txt = (inp.value || '').trim();
      if (!txt) return;
      inp.value = '';
      S.chatMsgs.push({ role: 'user', content: txt });
      const ai = { role: 'assistant', content: '', reasoning: '', streaming: true, meta: '' };
      S.chatMsgs.push(ai);
      S.chatBusy = true;
      document.getElementById('mvsChatBtn').textContent = '停止';
      renderChatMsgs();
      const t0 = performance.now();
      let tFirstHdr = null, tFirstTok = null, tFirstContent = null, rafPending = false;
      const scheduleRender = () => {
        if (!rafPending) { rafPending = true; requestAnimationFrame(() => { rafPending = false; renderChatMsgs(); }); }
      };
      const ctrl = new AbortController(); S.chatAbort = ctrl;
      try {
        const headers = { 'Content-Type': 'application/json' };
        const k = getKey(); if (k) headers['Authorization'] = 'Bearer ' + k;
        const resp = await fetch('/v1/chat/completions', {
          method: 'POST', headers, signal: ctrl.signal,
          body: JSON.stringify({ model: S.chatModel, messages: S.chatMsgs.filter(m => !m.streaming).map(m => ({ role: m.role, content: m.content })), stream: true }),
        });
        tFirstHdr = performance.now() - t0;
        if (!resp.ok) {
          const t = await resp.text();
          ai.content = ''; ai.meta = '';
          ai.reasoning = '';
          try { ai.content = JSON.parse(t).error.message; } catch (e) { ai.content = t.slice(0, 200); }
          ai.meta = 'HTTP ' + resp.status + ' · 耗时 ' + Math.round(performance.now() - t0) + 'ms';
          return;
        }
        const rd = resp.body.getReader(), dec = new TextDecoder('utf-8');
        let buf = '';
        while (true) {
          const r = await rd.read();
          if (r.done) break;
          const now = performance.now() - t0;
          if (tFirstHdr === null || now < tFirstHdr) tFirstHdr = now;
          buf += dec.decode(r.value, { stream: true });
          const parts = buf.split('\n\n'); buf = parts.pop();
          for (const p of parts) {
            const line = p.split('\n').find(l => l.startsWith('data:'));
            if (!line) continue;
            const ds = line.slice(5).trim();
            if (ds === '[DONE]') continue;
            try {
              const j = JSON.parse(ds);
              for (const ch of (j.choices || [])) {
                const d = ch.delta || {};
                if ((d.content || d.reasoning_content) && tFirstTok === null) tFirstTok = now;
                if (d.reasoning_content) ai.reasoning += d.reasoning_content;
                if (d.content) {
                  if (tFirstContent === null) tFirstContent = now;
                  ai.content += d.content;
                }
              }
            } catch (e) {}
          }
          scheduleRender();
        }
        const tot = Math.round(performance.now() - t0);
        const firstShown = Math.round(tFirstContent || tFirstTok || tFirstHdr);
        ai.meta = '首内容 ' + firstShown + 'ms · 总耗时 ' + tot + 'ms' + (tFirstContent && ai.reasoning ? '（思考耗时约 ' + Math.round(tFirstContent - tFirstTok || 0) + 'ms）' : '');
        pushLocalStat({ model: S.chatModel, firstMs: firstShown, source: '极速直聊' });
      } catch (e) {
        if (e.name === 'AbortError') ai.meta = '已手动停止';
        else ai.content += '\n[请求异常] ' + e.message;
      } finally {
        ai.streaming = false; S.chatBusy = false; S.chatAbort = null;
        const btn = document.getElementById('mvsChatBtn'); if (btn) btn.textContent = '发送';
        renderChatMsgs();
      }
    },

    async reloadStats() { if (S.tab === 5) await loadData(); else renderTab1Dynamic(); },
    async resetStats() {
      if (!confirm('清零所有请求统计与延迟记录？（不影响账号和配置）')) return;
      const r = await api('/api/stats', 'POST', { action: 'reset' });
      if (r && r.ok) {
        S.fullStats = r;
        S.stats = { recent: [], lastMs: null, avgMs: null, minMs: null, count: 0 };
        toast('统计已清零');
        renderBody();
      } else toast('清零失败：' + ((r && r.error) || ''));
    },
    async resetBreaker(model) {
      const r = await api('/api/stats', 'POST', { action: 'reset_breaker', model: model || '' });
      if (r && r.ok) { S.fullStats = r; toast('已解除熔断'); renderBody(); }
      else toast('操作失败：' + ((r && r.error) || ''));
    },
    async saveFallback() {
      const enEl = document.getElementById('mvsFbOn');
      const mdEl = document.getElementById('mvsFbModel');
      const cur = (S.fullStats && S.fullStats.fallback) || { map: {} };
      const r = await api('/api/config', 'POST', {
        fallback: Object.assign({}, cur, { enabled: !!(enEl && enEl.checked), model: (mdEl && mdEl.value) || '' }),
      });
      if (r && r.ok) { toast('回退设置已保存（下一个请求生效）'); loadData(); }
      else toast('保存失败：' + ((r && r.error) || ''));
    },
    async exportBackup() {
      try {
        const r = await fetch('/api/accounts/export', { headers: { 'Authorization': 'Bearer ' + getKey(), 'X-Confirm-Export': '1' }, cache: 'no-store' });
        if (!r.ok) { let m = 'HTTP ' + r.status; try { const j = await r.json(); m = (j && j.error) || m; } catch (e) {} toast('导出失败：' + m); return; }
        const j = await r.json();
        const blob = new Blob([JSON.stringify(j.backup || j, null, 2)], { type: 'application/json' });
        const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'fusion-gateway-backup.json'; a.click();
        toast('已导出完整备份：含账号/渠道 Key，请妥善保管勿外发');
      } catch (e) { toast('导出失败：' + e.message); }
    },
    async restoreBackup(input) {
      const f = input.files && input.files[0];
      if (!f) return;
      const out = document.getElementById('mvsBackupOut');
      try {
        const bk = JSON.parse(await f.text());
        if (!confirm('确认用该备份恢复账号、渠道、模式与配置？（合并更新，当前 API Key 不变）')) { input.value = ''; return; }
        const r = await api('/api/backup/restore', 'POST', { backup: bk });
        if (r && r.ok) {
          if (out) { out.style.display = 'block'; out.textContent = '恢复成功：' + JSON.stringify(r.report || {}, null, 2); }
          toast('备份恢复成功：' + JSON.stringify(r.report || {}), 4600);
          setTimeout(() => { try { location.reload(); } catch (e) {} }, 1400);
        } else {
          if (out) { out.style.display = 'block'; out.textContent = '恢复失败：' + ((r && r.error) || '未知错误'); }
          toast('恢复失败：' + ((r && r.error) || ''));
        }
      } catch (e) {
        toast('备份文件不是有效 JSON：' + e.message);
        if (out) { out.style.display = 'block'; out.textContent = '备份文件不是有效 JSON：' + e.message; }
      }
      input.value = '';
    },
    async setSlotEff(slot, val) {
      const m = S.mvCatalog.find(m => m.slot === slot) || {};
      const cur = m.enhance || [];
      const r = await api('/api/marvis/models', 'POST', { slot, reasoningEffort: val, enhance: cur });
      if (!r || !r.ok) { toast('设置失败：' + ((r && r.error) || '无权限/未保存')); return; }
      m.reasoningEffort = val;
      if (r.catalog) S.mvCatalog = r.catalog;
      if (window.ST) {
        window.ST.mvModelCfg = window.ST.mvModelCfg || {};
        window.ST.mvModelCfg[slot] = Object.assign({}, window.ST.mvModelCfg[slot] || {}, { reasoningEffort: val });
      }
      toast('已设置 ' + slot + ' 思考档位：' + val);
    },
    pickPreset(fid, pid) { S.selPreset[fid] = pid; renderTab4(document.getElementById('mvsBody')); },
    async activatePreset(fid, pid) {
      const r = await api('/api/pipeline', 'POST', { action: 'activate_preset', id: fid, presetId: pid });
      if (r && r.ok) {
        S.pipe = r.pipeline;
        S.selPreset[fid] = pid;
        toast(pid ? '已切换生效预设' : '已切回原生模式');
        try { window.dispatchEvent(new CustomEvent('mv-mode-changed', { detail: { fid, presetId: pid } })); } catch (e) {}
        renderTab4(document.getElementById('mvsBody'));
      } else toast('切换失败：' + ((r && r.error) || ''));
    },
    async savePresetField(fid, pid, field, val) {
      const pl = JSON.parse(JSON.stringify(S.pipe));
      const fc = pl.features[fid]; const p = (fc.presets || []).find(x => x.id === pid);
      if (!p) return;
      p[field] = val;
      const r = await api('/api/pipeline', 'POST', { action: 'feature_save', id: fid, config: fc });
      if (r && r.ok) { S.pipe = r.pipeline; toast('已热保存'); } else toast('保存失败');
    },
    async savePresetText(fid, pid) {
      const pl = JSON.parse(JSON.stringify(S.pipe));
      const fc = pl.features[fid]; const p = (fc.presets || []).find(x => x.id === pid);
      if (!p) return;
      const ta = document.getElementById('mvsPresetText_' + fid);
      const nm = document.getElementById('mvsPresetName_' + fid);
      if (ta) p.text = ta.value;
      if (nm && nm.value.trim()) p.name = nm.value.trim();
      const r = await api('/api/pipeline', 'POST', { action: 'feature_save', id: fid, config: fc });
      if (r && r.ok) { S.pipe = r.pipeline; toast('预设已保存（下一个请求即生效）'); renderTab4(document.getElementById('mvsBody')); }
      else toast('保存失败：' + ((r && r.error) || ''));
    },
    async addPreset(fid) {
      const name = prompt(fid === 'jailbreak' ? '新破甲预设名称（内容建好后可立即编辑）：' : '新系统提示词预设名称：', fid === 'jailbreak' ? '我的破甲预设' : '我的提示词');
      if (!name) return;
      const r = await api('/api/pipeline', 'POST', { action: 'preset_add', id: fid, name, text: fid === 'jailbreak' ? '（在此粘贴你的破甲提示词全文）' : '（在此填写系统提示词）' });
      if (r && r.ok) {
        S.pipe = r.pipeline;
        S.selPreset[fid] = r.presetId;
        toast('已新建，编辑正文后点保存，再点上方胶囊启用');
        renderTab4(document.getElementById('mvsBody'));
      } else toast('新建失败：' + ((r && r.error) || ''));
    },
    async deletePreset(fid, pid) {
      if (!confirm('删除这个预设？')) return;
      const r = await api('/api/pipeline', 'POST', { action: 'preset_delete', id: fid, presetId: pid });
      if (r && r.ok) { S.pipe = r.pipeline; S.selPreset[fid] = null; toast('已删除'); renderTab4(document.getElementById('mvsBody')); }
      else toast('删除失败');
    },
    async toggleSlotEnh(slot, fid, on) {
      const m = S.mvCatalog.find(x => x.slot === slot);
      if (!m) return;
      const enh = (m.enhance || []).filter(x => x !== fid);
      if (on) enh.push(fid);
      const r = await api('/api/marvis/models', 'POST', { slot, enhance: enh, enabled: m.enabled !== false });
      if (r && r.ok) { m.enhance = enh; toast(on ? '已为 ' + slot + ' 开启上下文裁剪' : '已关闭 ' + slot + ' 上下文裁剪'); }
    },
  };

  window.MvSpeed = ACTIONS;

  function boot() {
    mountPill();
    installFetchObserver();
    refreshStats();
    setInterval(() => { if (!document.hidden) refreshStats(); }, 6000);

    const isMarvisRed = !!document.getElementById('serviceCard') && !!document.getElementById('tab-1');
    const isBraun = !!document.querySelector('.brand') && !!document.querySelector('.powerdot');
    const isTerminal = !!document.querySelector('.hint-bar');
    const isClassic = !!document.getElementById('mvClassicStrip');

    // 1) 原版红：顶栏插「首字徽标」按钮 + 状态卡后插一行 4 档思考快捷卡 + 对话首字副标题
    if (isMarvisRed) {
      const rsub = document.getElementById('mvRedTopSub');
      if (rsub) rsub.onclick = () => open(1);
      if (!document.getElementById('mvsQuickRed')) {
        const svc = document.getElementById('serviceCard');
        const box = document.createElement('div');
        box.id = 'mvsQuickRed'; box.className = 'card card-pad';
        box.style.paddingTop = '11px'; box.style.paddingBottom = '12px';
        const paint = async () => {
          const st = await api('/api/marvis/settings');
          const cur = ((st || {}).settings || {}).defaultReasoningEffort || '';
          box.innerHTML = '<div class="between"><span style="font-size:13px;font-weight:600">⚡ 思考与出字速度</span>' +
            '<span style="display:flex;gap:2px"><button class="tbtn" style="font-size:12px;padding:2px 5px" onclick="MvSpeed.open(5)">统计 ›</button><button class="tbtn" style="font-size:12px;padding:2px 5px" onclick="MvSpeed.open(0)">全部参数 ›</button></span></div>' +
            '<div style="display:flex;gap:6px;margin-top:8px">' +
            [['low', '极速(low)'], ['medium', '均衡'], ['high', '深思(high)'], ['', '跟随上游']].map(([v, t]) =>
              '<button class="chip' + (cur === v ? ' active' : '') + '" style="flex:1;justify-content:center;padding:0 4px;font-size:11px;white-space:nowrap" onclick="MvSpeed.setEff(\'' + v + '\').then(()=>window.dispatchEvent(new Event(\'mvs-red-refresh\')))">' + t + '</button>').join('') + '</div>';
        };
        paint();
        window.addEventListener('mvs-red-refresh', paint);
        svc.parentNode.insertBefore(box, svc.nextSibling);
      }
      window.addEventListener('mv-ttft', (ev) => {
        const sub = document.getElementById('chatModelSub');
        if (sub && ev.detail) sub.textContent = '上次首字 ' + ev.detail.firstMs + 'ms · 本机网关直聊';
      });
    }

    // 2) 博朗仪表：只在博朗注入 01.5 首字仪表块（绝不串到别的皮肤）
    if (isBraun && !document.getElementById('mvsBraunPanel')) {
      const pg = document.getElementById('pg-0');
      const headSwitch = document.querySelector('button[onclick*="openUiSwitcher"]');
      if (headSwitch && headSwitch.parentNode) {
        const b = document.createElement('button');
        b.className = 'mvs-pill btn'; b.style.height = '36px'; b.style.padding = '0 10px';
        b.onclick = () => open(0);
        headSwitch.parentNode.insertBefore(b, headSwitch);
        renderPill();
      }
      const statusPanel = pg ? pg.querySelector('.panel') : null;
      if (statusPanel) {
        const wrap = document.createElement('div');
        wrap.id = 'mvsBraunPanel';
        wrap.innerHTML =
          '<div class="spec-title" style="margin-top:10px"><span>首字响应 TTFT</span><span class="mono small" style="cursor:pointer;text-decoration:underline" onclick="MvSpeed.open(0)">调节 ›</span></div>' +
          '<div class="panel" style="margin-bottom:10px;padding:12px 14px"><div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px">' +
          '<div><div class="tiny muted">最近 ms</div><div class="meter" id="brLastT" style="font-size:28px">--</div></div>' +
          '<div><div class="tiny muted">最优 ms</div><div class="meter-sm" id="brMinT" style="font-size:22px;margin-top:5px">--</div></div>' +
          '<div><div class="tiny muted">平均 ms</div><div class="meter-sm" id="brAvgT" style="font-size:22px;margin-top:5px">--</div></div></div>' +
          '<div style="display:flex;gap:6px;flex-wrap:wrap;border-top:1px solid #D6D3CB;margin-top:10px;padding-top:10px">' +
          '<button class="btn sm" onclick="MvSpeed.preset(\'turbo\').then(()=>toast(\'已切至极速秒回\'))">极速秒回</button>' +
          '<button class="btn sm" onclick="MvSpeed.preset(\'think\').then(()=>toast(\'已切至深度思考\'))">深度思考</button>' +
          '<button class="btn sm signal" onclick="MvSpeed.open(2)">直聊测首字</button>' +
          '<button class="btn sm" onclick="MvSpeed.open(5)">统计与回退</button></div></div>';
        statusPanel.parentNode.insertBefore(wrap, statusPanel.nextSibling);
        const upd = () => {
          const v = (S.stats.recent || []).map(x => Number(x.firstMs || 0)).filter(Boolean);
          if (!v.length) return;
          const a = document.getElementById('brLastT'), b1 = document.getElementById('brMinT'), c = document.getElementById('brAvgT');
          if (a) a.textContent = v[v.length - 1];
          if (b1) b1.textContent = Math.min.apply(null, v);
          if (c) c.textContent = Math.round(v.reduce((x, y) => x + y, 0) / v.length);
        };
        setInterval(() => { if (!document.hidden) upd(); }, 2000); upd();
      }
    }

    // 3) 琥珀终端：只在终端注入 LAT.TELEMETRY 窗格 + 顶部 TTFT 实时读数 + F11/F12
    if (isTerminal && !document.getElementById('mvsTermPane')) {
      const pg = document.getElementById('pg-0');
      const pane = document.createElement('div');
      pane.className = 'pane'; pane.id = 'mvsTermPane';
      pane.innerHTML = '<div class="pane-h"><span>▌LAT.TELEMETRY 首字延迟监控</span><span class="am" style="cursor:pointer" onclick="MvSpeed.open(0)">[F11 参数]</span></div>' +
        '<div class="pane-b"><div id="termLatLines" style="font-size:11px;line-height:1.7;min-height:60px">等待首字样本…（点上方按钮或按 F11 打开）</div>' +
        '<div style="display:flex;gap:6px;margin-top:6px;flex-wrap:wrap">' +
        '<button class="kbtn" onclick="MvSpeed.preset(\'turbo\').then(()=>toast(\'TURBO MODE ON\'))">[MODE:TURBO]</button>' +
        '<button class="kbtn" onclick="MvSpeed.preset(\'think\').then(()=>toast(\'THINK MODE ON\'))">[MODE:DEEP]</button>' +
        '<button class="kbtn" onclick="MvSpeed.testChatTtfb()">[PING:1TOK]</button>' +
        '<button class="kbtn" onclick="MvSpeed.open(5)">[STATS]</button></div></div>';
      pg.insertBefore(pane, pg.firstChild);
      const hint = document.querySelector('.hint-bar');
      if (hint) {
        hint.style.cursor = 'pointer';
        hint.onclick = () => open(0);
        setInterval(() => {
          if (document.hidden) return;
          const last = S.stats.lastMs;
          const pre = '【TTFT ' + (last ? Math.round(last) + 'ms' : '--') + ' · 点此调极速参数】 ';
          if (!hint.textContent.startsWith('【TTFT')) hint.textContent = pre + hint.textContent;
          else hint.textContent = pre + hint.textContent.replace(/^【TTFT[^】]*】\s*/, '');
        }, 2000);
      }
      const f10 = Array.from(document.querySelectorAll('span.k')).find(el => el.textContent.includes('F10'));
      if (f10 && f10.parentNode) {
        const span = document.createElement('span');
        span.className = 'k'; span.style.cursor = 'pointer';
        span.textContent = 'F11:极速';
        span.onclick = () => open(0);
        f10.parentNode.insertBefore(span, f10.nextSibling);
      }
      // v2.8：F11/F12 与浏览器全屏、开发者工具冲突，改为 Alt+1 / Alt+2 并交给热键中枢统一管理
      if (window.MvHotkeys) {
        window.MvHotkeys.register('speed-center', 'alt+1', '极速中心 · 设置与测速页', function () { try { open(0); } catch (e) {} }, { group: '速度' });
        window.MvHotkeys.register('speed-direct', 'alt+2', '极速中心 · 直聊测速页', function () { try { open(1); } catch (e) {} }, { group: '速度' });
      } else {
        window.addEventListener('keydown', (e) => {
          if (e.altKey && e.key === '1') { e.preventDefault(); open(0); }
          if (e.altKey && e.key === '2') { e.preventDefault(); open(1); }
        });
      }
      setInterval(() => {
        if (document.hidden) return;
        const el = document.getElementById('termLatLines');
        if (!el) return;
        const arr = (S.stats.recent || []).slice(-5).reverse();
        el.innerHTML = arr.length ? arr.map(r => '<div><span style="color:#FBBF24">' + String(Math.round(r.firstMs)).padStart(5, ' ') + 'ms</span>  ' + esc(String(r.model || '').slice(0, 28)) + '</div>').join('') : 'STATUS: READY | QIMEI: OFFICIAL | KEEP-ALIVE: ON';
      }, 2000);
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(boot, 300));
  else setTimeout(boot, 300);
})();
