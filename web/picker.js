/* MvPicker v1 —— 4 套 UI 共享的自绘选择体系（不依赖浏览器原生 select）
 *  · 自动把页面上所有 <select> 变成自绘触发行，点开是底部选择面板（支持搜索/分组/当前勾选）
 *  · MvPicker.openModels()：全屏「模型选择页」（来源分组胶囊 + 搜索 + 收藏/最近 + 默认 + 能力标签）
 *  · MvPicker.openModes() ：模式/破甲提示词一键切换页
 */
(function () {
  if (window.MvPicker) return;

  const CSS = `
  select[data-mvp-bound="1"]{display:none!important}
  .mvp-trigger{position:relative;height:38px;padding:0 12px;border:1px solid #E3E3E7;border-radius:12px;background:#fff;color:#15171C;font:500 13px/1.2 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;display:inline-flex;align-items:center;justify-content:space-between;gap:8px;width:100%;text-align:left;cursor:pointer;overflow:hidden;box-sizing:border-box}
  .mvp-trigger:active{background:#F4F4F6}
  .mvp-trigger svg{width:14px;height:14px;flex:0 0 auto;opacity:.5}
  .mvp-mask{position:fixed;inset:0;z-index:150000;background:rgba(8,10,15,.5);display:none;align-items:flex-end;justify-content:center;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
  .mvp-mask.open{display:flex}
  .mvp-sheet{width:100%;max-width:600px;max-height:86vh;background:#FCFCFD;color:#15171C;border-radius:22px 22px 0 0;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 -8px 40px rgba(0,0,0,.28);font-size:14px}
  .mvp-head{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:14px 16px 8px}
  .mvp-head h3{margin:0;font-size:17px;font-weight:700;line-height:1.3}
  .mvp-sub{font-size:12px;color:#6B6B73;margin-top:2px;line-height:1.45}
  .mvp-x{border:0;background:#ECECF0;color:#333;width:32px;height:32px;border-radius:50%;font-size:16px;cursor:pointer;flex:0 0 auto;line-height:1}
  .mvp-search-wrap{padding:4px 16px 8px}
  .mvp-search{width:100%;height:40px;border:1px solid #E3E3E7;border-radius:14px;padding:0 12px;font-size:14px;background:#fff;color:#15171C;outline:none;box-sizing:border-box}
  .mvp-search:focus{border-color:#E23A2E}
  .mvp-list{overflow:auto;padding:2px 16px 12px;flex:1;min-height:120px}
  .mvp-row{display:flex;align-items:center;gap:10px;padding:11px 10px;border-radius:14px;cursor:pointer;margin-top:4px;border:1px solid transparent}
  .mvp-row:active{background:#F1F1F4}
  .mvp-row.cur{background:#FDECE9;border-color:#F3C4BF}
  .mvp-row .mvp-t{font-size:14px;font-weight:600;color:#15171C;word-break:break-word;line-height:1.35}
  .mvp-row .mvp-d{font-size:11px;color:#74757E;margin-top:2px;line-height:1.45;word-break:break-word}
  .mvp-row .mvp-g{font-size:11px;color:#E23A2E;font-weight:600;margin-top:2px}
  .mvp-check{margin-left:auto;color:#E23A2E;font-weight:800;flex:0 0 auto;font-size:16px}
  .mvp-ghr{font-size:11px;font-weight:700;color:#8A8A93;padding:12px 6px 4px;letter-spacing:.3px}
  .mvp-chips{display:flex;gap:6px;overflow-x:auto;padding:2px 16px 8px;scrollbar-width:none;white-space:nowrap}
  .mvp-chips::-webkit-scrollbar{display:none}
  .mvp-chip{flex:0 0 auto;border:1px solid #E3E3E7;background:#fff;color:#3A3A42;border-radius:999px;height:30px;padding:0 12px;font-size:12px;font-weight:600;cursor:pointer}
  .mvp-chip.on{background:#E23A2E;border-color:#E23A2E;color:#fff}
  .mvp-screen{position:fixed;inset:0;z-index:140000;background:#FCFCFD;color:#15171C;display:none;flex-direction:column;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;font-size:14px}
  .mvp-screen.open{display:flex}
  .mvp-shead{display:flex;align-items:center;gap:10px;padding:12px 14px 8px;background:#FCFCFD;border-bottom:1px solid #ECECF0}
  .mvp-shead .mvp-back{width:34px;height:34px;border-radius:50%;border:0;background:#F1F1F4;font-size:18px;cursor:pointer;color:#222;flex:0 0 auto}
  .mvp-shead h2{margin:0;font-size:17px;font-weight:700;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .mvp-sbody{flex:1;overflow:auto;padding:8px 14px calc(20px + env(safe-area-inset-bottom,0px));max-width:640px;width:100%;margin:0 auto;box-sizing:border-box}
  .mvp-card{background:#fff;border:1px solid #E7E7EB;border-radius:16px;padding:12px 14px;margin-bottom:10px}
  .mvp-mrow{display:flex;align-items:center;gap:8px;padding:10px 4px;border-top:1px solid #F0F0F3;cursor:pointer}
  .mvp-mrow:first-child{border-top:0}
  .mvp-mrow .mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;font-weight:600;word-break:break-all;line-height:1.4}
  .mvp-tag{display:inline-block;font-size:10px;font-weight:600;padding:1px 6px;border-radius:6px;background:#F1F1F4;color:#666;margin-right:4px;margin-top:3px}
  .mvp-tag.red{background:#FDECE9;color:#B42A20}
  .mvp-tag.ok{background:#E6F6EE;color:#147A4D}
  .mvp-star{border:0;background:transparent;font-size:17px;color:#C5C5CC;cursor:pointer;padding:4px 2px;flex:0 0 auto}
  .mvp-star.on{color:#F0A020}
  .mvp-mini{border:0;background:#F1F1F4;color:#444;border-radius:8px;font-size:11px;font-weight:600;padding:5px 8px;cursor:pointer;flex:0 0 auto;white-space:nowrap}
  .mvp-mini.red{background:#FDECE9;color:#B42A20}
  .mvp-foot{display:flex;gap:8px;padding:0 16px 14px;flex-wrap:wrap}
  .mvp-btn{border:0;border-radius:12px;height:40px;padding:0 14px;font-size:13px;font-weight:600;background:#E23A2E;color:#fff;cursor:pointer;flex:1;min-width:120px}
  .mvp-btn.ghost{background:#F1F1F4;color:#222}
  .mvp-empty{text-align:center;color:#8A8A93;font-size:13px;padding:36px 12px}
  `;
  const st = document.createElement('style');
  st.textContent = CSS;
  document.head.appendChild(st);

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function apiKey() {
    return (window.__API_KEY__ || window.API_KEY || (window.ST && window.ST.apiKey) || '').toString();
  }
  async function api(path, method, body) {
    const h = { 'X-Requested-With': 'fusion-web' };
    const k = apiKey();
    if (k) h['Authorization'] = 'Bearer ' + k;
    if (body !== undefined) h['Content-Type'] = 'application/json';
    const r = await fetch(path, { method: method || 'GET', headers: h, body: body !== undefined ? JSON.stringify(body) : undefined });
    try { return await r.json(); } catch (e) { return { ok: false, error: 'HTTP ' + r.status }; }
  }
  function toast(msg) {
    if (typeof window.toast === 'function') { try { window.toast(msg); return; } catch (e) {} }
    let t = document.getElementById('mvpToast');
    if (!t) {
      t = document.createElement('div'); t.id = 'mvpToast';
      t.style.cssText = 'position:fixed;left:50%;bottom:90px;transform:translateX(-50%);z-index:190000;background:#15171C;color:#fff;padding:10px 16px;border-radius:12px;font:500 13px -apple-system,BlinkMacSystemFont,sans-serif;max-width:86vw;text-align:center;box-shadow:0 4px 16px rgba(0,0,0,.25)';
      document.body.appendChild(t);
    }
    t.style.display = 'block'; t.textContent = msg;
    clearTimeout(t._t); t._t = setTimeout(() => { t.style.display = 'none'; }, 2800);
  }
  function lsGet(k, d) { try { return JSON.parse(localStorage.getItem(k) || d); } catch (e) { return JSON.parse(d); } }
  function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }

  // ======================= 通用底部选择面板 =======================
  let mask, sheet, searchInp, chipsBox, listBox, headT, headS;
  let curOpts = null, curFilter = 'ALL', curQuery = '';

  function ensureSheet() {
    if (mask) return;
    mask = document.createElement('div');
    mask.className = 'mvp-mask'; mask.id = 'mvpMask';
    mask.innerHTML =
      '<div class="mvp-sheet" role="dialog">' +
      '<div class="mvp-head"><div style="min-width:0"><h3 id="mvpHeadT"></h3><div class="mvp-sub" id="mvpHeadS"></div></div><button class="mvp-x" id="mvpClose">✕</button></div>' +
      '<div class="mvp-search-wrap" id="mvpSearchWrap"><input class="mvp-search" id="mvpSearch" placeholder="搜索…" autocomplete="off"></div>' +
      '<div class="mvp-chips" id="mvpChips"></div>' +
      '<div class="mvp-list" id="mvpList"></div>' +
      '<div class="mvp-foot" id="mvpFoot" style="display:none"></div>' +
      '</div>';
    document.body.appendChild(mask);
    headT = mask.querySelector('#mvpHeadT'); headS = mask.querySelector('#mvpHeadS');
    searchInp = mask.querySelector('#mvpSearch'); chipsBox = mask.querySelector('#mvpChips');
    listBox = mask.querySelector('#mvpList');
    mask.querySelector('#mvpClose').onclick = closeSheet;
    mask.addEventListener('click', e => { if (e.target === mask) closeSheet(); });
    searchInp.addEventListener('input', () => { curQuery = searchInp.value.trim().toLowerCase(); renderList(); });
  }
  function syncOpenClass() {
    const anyOpen = (mask && mask.classList.contains('open')) || (screen && screen.classList.contains('open'));
    document.body.classList.toggle('mvp-open', !!anyOpen);
  }
  function closeSheet() { if (mask) mask.classList.remove('open'); curOpts = null; syncOpenClass(); }

  function open(opts) {
    ensureSheet();
    curOpts = opts || {};
    curFilter = 'ALL'; curQuery = '';
    headT.textContent = curOpts.title || '请选择';
    headS.textContent = curOpts.subtitle || '';
    const sw = mask.querySelector('#mvpSearchWrap');
    sw.style.display = curOpts.searchable === false ? 'none' : 'block';
    searchInp.value = ''; searchInp.placeholder = curOpts.placeholder || '搜索…';
    renderChips(); renderList();
    const foot = mask.querySelector('#mvpFoot');
    if (curOpts.footer && curOpts.footer.length) {
      foot.style.display = 'flex';
      foot.innerHTML = curOpts.footer.map((b, i) => '<button class="mvp-btn' + (b.ghost ? ' ghost' : '') + '" data-fi="' + i + '">' + esc(b.label) + '</button>').join('');
      foot.querySelectorAll('button').forEach(btn => {
        btn.onclick = () => {
          const b = curOpts.footer[Number(btn.getAttribute('data-fi'))];
          if (b && typeof b.onClick === 'function') b.onClick();
        };
      });
    } else { foot.style.display = 'none'; foot.innerHTML = ''; }
    mask.classList.add('open');
    syncOpenClass();
  }

  function optGroups() {
    const o = curOpts || {};
    if (Array.isArray(o.groups) && o.groups.length) return o.groups;
    const gs = [];
    (o.options || []).forEach(x => { if (x.group && !gs.some(g => g.key === x.group)) gs.push({ key: x.group, label: x.group }); });
    return gs;
  }
  function renderChips() {
    const o = curOpts || {};
    const gs = optGroups();
    if (!gs.length) { chipsBox.style.display = 'none'; chipsBox.innerHTML = ''; return; }
    chipsBox.style.display = 'flex';
    chipsBox.innerHTML = '<button class="mvp-chip' + (curFilter === 'ALL' ? ' on' : '') + '" data-g="ALL">全部</button>' +
      gs.map(g => '<button class="mvp-chip' + (curFilter === g.key ? ' on' : '') + '" data-g="' + esc(g.key) + '">' + esc(g.label) + '</button>').join('');
    chipsBox.querySelectorAll('button').forEach(b => {
      b.onclick = () => { curFilter = b.getAttribute('data-g'); renderChips(); renderList(); };
    });
  }
  function renderList() {
    const o = curOpts || {};
    let arr = (o.options || []).slice();
    if (curFilter !== 'ALL') arr = arr.filter(x => x.group === curFilter);
    if (curQuery) arr = arr.filter(x => ((x.label || '') + ' ' + (x.value || '') + ' ' + (x.desc || '') + ' ' + (x.group || '')).toLowerCase().includes(curQuery));
    if (!arr.length) { listBox.innerHTML = '<div class="mvp-empty">没有匹配项</div>'; return; }
    let html = '';
    let lastG = null;
    if (o.grouped) {
      arr.forEach(x => {
        if (x.group && x.group !== lastG) { html += '<div class="mvp-ghr">' + esc(x.group) + '</div>'; lastG = x.group; }
        html += rowHtml(x);
      });
    } else {
      arr.forEach(x => { html += rowHtml(x); });
    }
    listBox.innerHTML = html;
    listBox.querySelectorAll('.mvp-row').forEach(row => {
      row.onclick = () => {
        const v = row.getAttribute('data-v');
        const item = (o.options || []).find(x => String(x.value) === v);
        if (o.multiple) { if (row.classList.contains('cur')) row.classList.remove('cur'); else row.classList.add('cur'); return; }
        closeSheet();
        if (typeof o.onPick === 'function') o.onPick(v, item);
      };
    });
  }
  function rowHtml(x) {
    const o = curOpts || {};
    const cur = !o.multiple && String(x.value) === String(o.value);
    return '<div class="mvp-row' + (cur ? ' cur' : '') + '" data-v="' + esc(x.value) + '">' +
      '<div style="flex:1;min-width:0">' +
      '<div class="mvp-t">' + esc(x.label || x.value) + '</div>' +
      (x.desc ? '<div class="mvp-d">' + esc(x.desc) + '</div>' : '') +
      (x.group && !o.grouped ? '<div class="mvp-g">' + esc(x.group) + '</div>' : '') +
      '</div>' + (cur ? '<span class="mvp-check">✓</span>' : '') + '</div>';
  }

  // ======================= 自动增强原生 <select> =======================
  let mutationTimer = null;
  function chevron() {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>';
  }
  function syncTrigger(sel) {
    const btn = sel.__mvpBtn;
    if (!btn) return;
    const op = sel.options[sel.selectedIndex];
    const txt = op ? (op.textContent || op.value || '请选择') : '请选择';
    const span = btn.querySelector('.mvp-trigger-txt');
    if (span && span.textContent !== txt) span.textContent = txt;
  }
  function enhanceSelect(sel) {
    if (!sel || sel.__mvpDone) { if (sel && sel.__mvpBtn) syncTrigger(sel); return; }
    // 隐藏的 select（例如红色主题自绘模型按钮背后的兼容占位）与显式跳过的元素不接管
    if (sel.id === 'chatModelSel' || sel.hasAttribute('data-mvp-skip') || /display\s*:\s*none/i.test(sel.getAttribute('style') || '')) {
      sel.__mvpDone = true;
      return;
    }
    sel.__mvpDone = true;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'mvp-trigger' + (sel.className ? ' ' + sel.className : '');
    const origStyle = sel.getAttribute('style') || '';
    // 只继承尺寸相关样式（宽度/flex），几何交给 .mvp-trigger
    let geom = '';
    origStyle.split(';').forEach(part => {
      const kv = part.split(':');
      if (kv.length < 2) return;
      const k = kv[0].trim().toLowerCase(), v = kv.slice(1).join(':').trim();
      if (['width', 'flex', 'max-width', 'min-width', 'margin', 'margin-top', 'margin-bottom', 'margin-left', 'margin-right'].includes(k)) geom += k + ':' + v + ';';
    });
    if (geom) btn.setAttribute('style', geom);
    btn.innerHTML = '<span class="mvp-trigger-txt" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0"></span>' + chevron();
    sel.style.display = 'none';
    sel.setAttribute('data-mvp-bound', '1');
    sel.parentNode.insertBefore(btn, sel.nextSibling);
    sel.__mvpBtn = btn;
    syncTrigger(sel);
    btn.addEventListener('click', ev => {
      ev.preventDefault(); ev.stopPropagation();
      const options = [];
      Array.from(sel.options).forEach((o, idx) => {
        let g = '';
        if (o.parentElement && o.parentElement.tagName === 'OPTGROUP') g = o.parentElement.label || '';
        options.push({ value: o.value, label: o.textContent || o.value, group: g, idx });
      });
      const showSearch = sel.getAttribute('data-mvp-search') === '1' || options.length > 7;
      open({
        title: sel.getAttribute('data-mvp-title') || (sel.id ? ({ chatModelSel: '选择模型', mvsChatSel: '选择模型', srcSelB: '筛选模型来源', srcSelT: '筛选模型来源', qimeiMode: '设备码模式', firstLineMode: '首行策略' }[sel.id] || '请选择') : '请选择'),
        subtitle: sel.getAttribute('data-mvp-sub') || ('共 ' + options.length + ' 个选项'),
        options, value: sel.value, searchable: showSearch,
        onPick: v => {
          sel.value = v;
          sel.dispatchEvent(new Event('change', { bubbles: true }));
          syncTrigger(sel);
          setTimeout(() => syncTrigger(sel), 60);
        },
      });
    });
    sel.addEventListener('change', () => { syncTrigger(sel); setTimeout(() => syncTrigger(sel), 80); });
  }
  function scan() {
    if (!document.body) return;
    document.body.querySelectorAll('select').forEach(sel => {
      try { enhanceSelect(sel); } catch (e) {}
    });
    // 清理已被移除的旧按钮引用无意义；同时同步所有按钮文字
    document.body.querySelectorAll('select[data-mvp-bound="1"]').forEach(syncTrigger);
  }
  function scheduleScan() {
    if (mutationTimer) return;
    mutationTimer = setTimeout(() => {
      mutationTimer = null;
      try { scan(); } catch (e) {}
    }, 70);
  }
  function bootObserver() {
    scan();
    try {
      const mo = new MutationObserver(scheduleScan);
      mo.observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['value', 'disabled'] });
    } catch (e) {}
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => setTimeout(bootObserver, 0));
  else setTimeout(bootObserver, 0);

  // ======================= 全屏「模型选择页」 =======================
  let screen = null;
  let mState = { models: [], mvCatalog: [], category: 'ALL', query: '', value: '', onPick: null, allowDefault: true };
  function catOf(m) {
    const g = String(m.group || '');
    const id = String(m.id || '');
    if (g.includes('马维斯') || id.startsWith('marvis/')) return '马维斯';
    if (g.includes('Today') || id.startsWith('today/')) return 'Today';
    if (g.includes('IMA') || id.startsWith('ima/')) return 'IMA';
    if (g.includes('XDPOOL') || g.includes('WorkBuddy') || g.includes('wbp/') || id.startsWith('wbp/')) return 'XDPOOL';
    if (g.includes('ZCode') || id.startsWith('zcode/')) return 'ZCode';
    if (g.includes('OpenCode') || id.startsWith('opencode/')) return 'OpenCode';
    return '渠道API';
  }
  function favList() { return lsGet('mv_fav_models', '[]'); }
  function recentList() { return lsGet('mv_recent_models', '[]'); }
  function pushRecent(id) {
    try {
      let a = recentList().filter(x => x !== id); a.unshift(id); a = a.slice(0, 12); lsSet('mv_recent_models', a);
    } catch (e) {}
  }
  function ensureScreen() {
    if (screen) return;
    screen = document.createElement('div');
    screen.className = 'mvp-screen'; screen.id = 'mvpScreen';
    screen.innerHTML =
      '<div class="mvp-shead"><button class="mvp-back" id="mvpBack">‹</button><h2 id="mvpSTitle">选择模型</h2><button class="mvp-back" id="mvpSRefresh" title="刷新列表" style="font-size:14px">↻</button></div>' +
      '<div class="mvp-sbody">' +
      '<input class="mvp-search" id="mvpSQuery" placeholder="搜索模型 ID / 来源 / 能力（如 claude、hy4、tools）" style="margin-bottom:8px" autocomplete="off">' +
      '<div class="mvp-chips" id="mvpSChips" style="padding:0 0 8px"></div>' +
      '<div id="mvpSList"></div>' +
      '</div>';
    document.body.appendChild(screen);
    screen.querySelector('#mvpBack').onclick = closeScreen;
    screen.querySelector('#mvpSRefresh').onclick = async () => { await reloadModels(true); renderScreen(); toast('模型列表已刷新'); };
    screen.querySelector('#mvpSQuery').addEventListener('input', e => { mState.query = e.target.value.trim().toLowerCase(); renderSList(); });
  }
  function closeScreen() { if (screen) screen.classList.remove('open'); syncOpenClass(); }
  async function reloadModels(force) {
    let models = (window.MODELS && window.MODELS.length) ? window.MODELS : null;
    let mvcat = (window.ST && window.ST.mvCatalog) || [];
    if (force || !models || !models.length) {
      try {
        const j = await api('/v1/models?all=1');
        if (j && Array.isArray(j.data) && j.data.length) { models = j.data; }
      } catch (e) {}
    }
    if (force || !mvcat.length) {
      try {
        const st = await api('/api/state');
        if (st && st.ok) { mvcat = st.mvCatalog || mvcat; if (!window.ST) window.ST = st; else { window.ST.mvCatalog = mvcat; window.ST.defaultModel = st.defaultModel; } }
      } catch (e) {}
    }
    mState.models = models || [];
    mState.mvCatalog = mvcat || [];
  }
  async function openModels(opts) {
    opts = opts || {};
    mState.value = String(opts.value || '');
    mState.onPick = opts.onPick || null;
    mState.category = 'ALL'; mState.query = ''; mState.allowDefault = opts.allowDefault !== false;
    await reloadModels(!(window.MODELS && window.MODELS.length));
    ensureScreen();
    screen.querySelector('#mvpSQuery').value = '';
    screen.querySelector('#mvpSTitle').textContent = opts.title || '选择模型';
    screen.classList.add('open');
    syncOpenClass();
    renderScreen();
  }
  function renderScreen() { renderSChips(); renderSList(); }
  function modelCats() {
    const cnt = {};
    mState.models.forEach(m => { const c = catOf(m); cnt[c] = (cnt[c] || 0) + 1; });
    const order = ['马维斯', 'Today', 'IMA', 'XDPOOL', 'ZCode', 'OpenCode', '渠道API'];
    const fav = favList().filter(id => mState.models.some(m => m.id === id)).length;
    const rec = recentList().filter(id => mState.models.some(m => m.id === id)).length;
    return [{ key: 'ALL', label: '全部 ' + mState.models.length },
            { key: 'RECENT', label: '最近 ' + rec },
            { key: 'FAV', label: '收藏 ' + fav }].concat(order.filter(k => cnt[k]).map(k => ({ key: k, label: k + ' ' + cnt[k] })));
  }
  function renderSChips() {
    const box = screen.querySelector('#mvpSChips');
    const cats = modelCats();
    if (!cats.some(c => c.key === mState.category)) mState.category = 'ALL';
    box.innerHTML = cats.map(c => '<button class="mvp-chip' + (mState.category === c.key ? ' on' : '') + '" data-c="' + esc(c.key) + '">' + esc(c.label) + '</button>').join('');
    box.querySelectorAll('button').forEach(b => { b.onclick = () => { mState.category = b.getAttribute('data-c'); renderSChips(); renderSList(); }; });
  }
  function renderSList() {
    const box = screen.querySelector('#mvpSList');
    if (!box) return;
    const favs = favList(), recs = recentList();
    const mvMap = {};
    (mState.mvCatalog || []).forEach(x => { mvMap['marvis/' + x.slot] = x; mvMap[x.slot] = x; });
    let arr = mState.models.slice();
    if (mState.category === 'RECENT') arr = recs.map(id => arr.find(m => m.id === id)).filter(Boolean);
    else if (mState.category === 'FAV') arr = arr.filter(m => favs.includes(m.id));
    else if (mState.category !== 'ALL') arr = arr.filter(m => catOf(m) === mState.category);
    if (mState.category === 'RECENT' && !arr.length) { box.innerHTML = '<div class="mvp-empty">还没有最近使用的模型</div>'; return; }
    if (mState.category === 'FAV' && !arr.length) { box.innerHTML = '<div class="mvp-empty">还没有收藏模型：点模型行右侧的 ☆ 收藏</div>'; return; }
    if (mState.query) {
      arr = arr.filter(m => {
        const mc = mvMap[m.id] || {};
        return (m.id + ' ' + (m.displayName || '') + ' ' + (m.group || '') + ' ' + (mc.label || '') + ' ' + (mc.slot || '')).toLowerCase().includes(mState.query)
          || (mState.query.includes('tool') && mc.tools === true) || (mState.query.includes('vision') && mc.vision === true) || (mState.query.includes('reason') && mc.reasoning === true);
      });
    }
    if (!arr.length) { box.innerHTML = '<div class="mvp-empty">没有匹配的模型</div>'; return; }
    const shown = arr.slice(0, 240);
    let html = '<div class="mvp-card" style="padding:2px 12px">';
    shown.forEach(m => {
      const mc = mvMap[m.id] || mvMap[String(m.id || '').replace(/^marvis\//, '')] || {};
      const isCur = m.id === mState.value;
      const isDef = window.ST && window.ST.defaultModel === m.id;
      const fav = favs.includes(m.id);
      const tags = [];
      if (mc.tools) tags.push('<span class="mvp-tag ok">工具</span>');
      if (mc.reasoning) tags.push('<span class="mvp-tag">思考</span>');
      if (mc.vision) tags.push('<span class="mvp-tag">视觉</span>');
      if (isDef) tags.push('<span class="mvp-tag red">默认</span>');
      if (isCur) tags.push('<span class="mvp-tag red">当前</span>');
      const row = '<div class="mvp-mrow" data-id="' + esc(m.id) + '">' +
        '<div style="flex:1;min-width:0">' +
        '<div class="mono">' + esc(m.id) + '</div>' +
        '<div class="mvp-d" style="margin-top:2px">' + esc(catOf(m)) + (mc.label ? ' · ' + esc(mc.label) : (m.displayName ? ' · ' + esc(m.displayName) : '')) + '</div>' +
        (tags.length ? '<div>' + tags.join('') + '</div>' : '') +
        '</div>' +
        '<button class="mvp-star' + (fav ? ' on' : '') + '" data-star="' + esc(m.id) + '" title="收藏">' + (fav ? '★' : '☆') + '</button>' +
        (mState.allowDefault && !isDef ? '<button class="mvp-mini" data-def="' + esc(m.id) + '">设默认</button>' : '') +
        '</div>';
      html += row;
    });
    html += '</div>' + (arr.length > shown.length ? '<div class="mvp-empty">还有 ' + (arr.length - shown.length) + ' 个模型未显示，请用搜索缩小范围</div>' : '');
    box.innerHTML = html;
    box.querySelectorAll('.mvp-mrow').forEach(row => {
      row.addEventListener('click', ev => {
        const t = ev.target;
        const starId = t.getAttribute && t.getAttribute('data-star');
        if (starId) {
          ev.stopPropagation();
          let f = favList(); if (f.includes(starId)) f = f.filter(x => x !== starId); else f.push(starId); lsSet('mv_fav_models', f);
          renderSList(); return;
        }
        const defId = t.getAttribute && t.getAttribute('data-def');
        if (defId) {
          ev.stopPropagation();
          setDefaultModel(defId).then(() => renderSList());
          return;
        }
        const id = row.getAttribute('data-id');
        pushRecent(id);
        closeScreen();
        if (typeof mState.onPick === 'function') mState.onPick(id);
      });
    });
  }
  async function setDefaultModel(id) {
    const r = await api('/api/config', 'POST', { defaultModel: id });
    if (r && r.ok) {
      if (window.ST) window.ST.defaultModel = id;
      toast('默认模型已设为 ' + id);
      return true;
    }
    toast('设为默认失败：' + ((r && r.error) || ''));
    return false;
  }

  // ======================= 模式 / 破甲提示词切换页 =======================
  async function openModes(opts) {
    opts = opts || {};
    const r = await api('/api/pipeline');
    if (!r || !r.ok || !r.pipeline) { toast('读取模式失败：缺少 API Key 或网关未启动'); return; }
    const f = r.pipeline.features || {};
    const jb = f.jailbreak || {}, sp = f.systemPrompt || {};
    const jbActive = jb.enabled ? (((jb.presets || []).find(p => p.enabled) || {}).id || '') : '';
    const spActive = sp.enabled ? (((sp.presets || []).find(p => p.enabled) || {}).id || '') : '';
    const options = [
      { value: 'jb:', label: '原生模式（不套破甲）', desc: '关闭破甲提示词，发送原始对话', group: '破甲提示词模式' },
    ];
    (jb.presets || []).forEach(p => options.push({ value: 'jb:' + p.id, label: p.name, desc: (p.text || '').replace(/\s+/g, ' ').slice(0, 70), group: '破甲提示词模式' }));
    options.push({ value: 'sp:', label: '不叠加系统提示词', desc: '关闭自定义 system prompt', group: '系统提示词模式' });
    (sp.presets || []).forEach(p => options.push({ value: 'sp:' + p.id, label: p.name, desc: (p.text || '').replace(/\s+/g, ' ').slice(0, 70), group: '系统提示词模式' }));
    let val = jbActive ? 'jb:' + jbActive : (spActive ? 'sp:' + spActive : 'jb:');
    open({
      title: opts.title || '切换模式（破甲提示词 / 系统提示词）',
      subtitle: '选择后立即热生效 · 马维斯与所有车道通用（无需重启）',
      options, value: val, grouped: true, searchable: true,
      onPick: async (v) => {
        const idx = v.indexOf(':');
        const kind = v.slice(0, idx), pid = v.slice(idx + 1);
        const fid = kind === 'sp' ? 'systemPrompt' : 'jailbreak';
        const res = await api('/api/pipeline', 'POST', { action: 'activate_preset', id: fid, presetId: pid });
        if (res && res.ok) {
          // 另一类保持不动：仅提示当前切换结果
          let tipMsg = '已切回原生模式';
          if (pid) {
            const curP = (f[fid].presets || []).find(p => p.id === pid) || {};
            tipMsg = '已切换：' + (curP.name || pid);
          }
          toast(tipMsg);
          if (typeof opts.onDone === 'function') opts.onDone(res.pipeline);
          else if (typeof window.loadPipeline === 'function') { try { window.loadPipeline(); } catch (e) {} }
          window.dispatchEvent(new CustomEvent('mv-mode-changed', { detail: { fid, presetId: pid } }));
          if (window.MvSpeed && typeof window.MvSpeed.refreshActive === 'function') { try { window.MvSpeed.refreshActive(); } catch (e) {} }
        } else toast('切换失败：' + ((res && res.error) || ''));
      },
    });
  }


  // ======================= v2.7.6：交互守卫 + 更多自绘选择页 =======================
  function keepBusy() {
    try {
      if (document.querySelector('.mvp-mask.open, .mvp-screen.open')) return true;
      const a = document.activeElement;
      if (a) {
        const tag = a.tagName;
        if (tag === 'INPUT' || tag === 'TEXTAREA' || a.isContentEditable) return true;
        if (a.classList && (a.classList.contains('mvp-trigger') || a.classList.contains('mvs-inp'))) return true;
      }
    } catch (e) {}
    return false;
  }
  window.MvKeepBusy = keepBusy;

  // ---- 自绘设置选择页（替代原生 select，带详细说明 + 选中即热生效） ----
  async function openSettings(kind) {
    if (kind === 'skin') {
      const cur = (window.__CURRENT_UI__ || localStorage.getItem('fusion_ui_skin') || 'marvis');
      const skins = [
        { value: 'marvis', label: 'Marvis 原版红', desc: '对齐手机 Marvis-Gateway：品牌红 #E23A2E · 4 Tab 对话/反代/日志/设置', group: '界面皮肤' },
        { value: 'classic', label: '经典控制台', desc: '之前做过的 v2.0 全功能管理台', group: '界面皮肤' },
        { value: 'braun', label: '博朗工业仪表', desc: 'Dieter Rams 工业设计：暖灰纸面 + 信号橙圆点 + 物理拨杆', group: '界面皮肤' },
        { value: 'terminal', label: '琥珀数据终端', desc: '近黑底 + 琥珀金 #FFA02F 高密度终端 + 快捷键栏', group: '界面皮肤' },
      ];
      open({ title: '切换界面皮肤', subtitle: '当前：' + cur + ' · 选中后立即切换（4 套 UI 全部保留）', options: skins, value: cur, searchable: false,
        onPick: v => { try { localStorage.setItem('fusion_ui_skin', v); } catch (e) {} location.href = '/ui/' + v; } });
      return;
    }
    if (kind === 'connMode') {
      const r = await api('/api/conn-mode');
      if (!r || !r.ok) { toast('读取连接模式失败：缺少 API Key 或网关未启动'); return; }
      const modes = r.modes || [];
      const cur = r.active || '';
      open({ title: '连接方式（8 种）', subtitle: '当前：' + cur + ' · 热切换免重启，改完立即生效', grouped: true, searchable: false,
        options: modes.map(m => ({ value: m.id, label: m.name + (m.id === cur ? '（当前）' : ''), desc: (m.desc || '') + ' · 池:' + (m.usePool ? '开' : '关') + ' 节流:' + (m.minGapMs || 0) + 'ms' + (m.jitterMs ? ' 抖动:' + m.jitterMs + 'ms' : ''), group: '连接模式' })),
        value: cur,
        onPick: async v => {
          const res = await api('/api/conn-mode', 'POST', { mode: v });
          if (res && res.ok) { toast('连接方式已切换：' + ((res.applied || {}).name || v)); if (window.MvSpeed && window.MvSpeed.refreshActive) { try { window.MvSpeed.refreshActive(); } catch (e) {} } }
          else toast('切换失败：' + ((res && res.error) || ''));
        } });
      return;
    }
    let curVal = '';
    try {
      const st = await api('/api/marvis/settings');
      const stt = (st && st.settings) || {};
      if (kind === 'qimeiMode') curVal = stt.qimeiMode || 'official';
      else if (kind === 'firstLineMode') curVal = stt.firstLineMode || 'blocked';
      else if (kind === 'reasoning') curVal = stt.defaultReasoningEffort == null ? 'low' : String(stt.defaultReasoningEffort);
    } catch (e) {}
    const defs = {
      qimeiMode: {
        title: '设备码 qimei36 模式', subtitle: '当前：' + curVal + ' · 选完热生效（不重启、不发对话）',
        options: [
          { value: 'official', label: '官方码直签（推荐 · 最快）', desc: '用本机官方客户端提取的 qimei36，本地 2ms 签名、零联网申请', group: '设备指纹' },
          { value: 'fresh', label: '实时申请新码（预热池）', desc: '向 snowflake 申请新 qimei36（首次约 200ms），后台线程预热', group: '设备指纹' },
          { value: 'fixed', label: '固定码（兼容模式）', desc: '始终使用配置里的固定 qimei36', group: '设备指纹' },
        ],
        save: { qimeiMode: '' }, toastTxt: v => '设备码模式已切换：' + v,
      },
      firstLineMode: {
        title: '首行防 403 改写策略', subtitle: '当前：' + curVal + ' · 无 system 时按策略替换首行',
        options: [
          { value: 'blocked', label: '被拦截时改写（推荐）', desc: '正常透传；上游报首行拦截时自动替换并重试', group: '首行策略' },
          { value: 'off', label: '不改写（完全原生）', desc: '原样发送，不做任何首行替换', group: '首行策略' },
          { value: 'always', label: '总是改写', desc: '每次请求都把 system 首行换成安全兜底句', group: '首行策略' },
        ],
        save: { firstLineMode: '' }, toastTxt: v => '首行策略已切换：' + v,
      },
      reasoning: {
        title: '默认思考强度', subtitle: '当前：' + (curVal === '' ? '跟随上游' : curVal) + ' · 仅对支持思考的模型生效',
        options: [
          { value: 'low', label: '极速（low）', desc: '最快出正文，推荐日常使用', group: '思考强度' },
          { value: 'high', label: '均衡（high）', desc: '先思考再回答，质量更高', group: '思考强度' },
          { value: 'max', label: '深思（max）', desc: '最长推理链，适合难题/复杂代码', group: '思考强度' },
          { value: '', label: '跟随上游默认', desc: '不在请求里附加 reasoning_effort', group: '思考强度' },
        ],
        save: { defaultReasoningEffort: '' }, toastTxt: v => '默认思考强度已切换：' + (v === '' ? '跟随上游' : v),
      },
    };
    const def = defs[kind];
    if (!def) { toast('未知设置页：' + kind); return; }
    open({ title: def.title, subtitle: def.subtitle, options: def.options, value: curVal, grouped: true, searchable: false,
      onPick: async v => {
        const body = {}; for (const k in def.save) body[k] = (k === 'defaultReasoningEffort') ? v : v;
        const res = await api('/api/marvis/settings', 'POST', body);
        if (res && res.ok) {
          toast(def.toastTxt(v));
          window.dispatchEvent(new CustomEvent('mv-settings-changed', { detail: { kind: kind, value: v } }));
          if (window.MvSpeed && window.MvSpeed.refreshActive) { try { window.MvSpeed.refreshActive(); } catch (e) {} }
        } else toast('保存失败：' + ((res && res.error) || ''));
      } });
  }

  // ---- 马维斯模型雷达（最新社区实测快照，静态数据不自动探测） ----
  async function openRadar() {
    const r = await api('/api/marvis/radar');
    if (!r || !r.ok) { toast('读取模型雷达失败：缺少 API Key 或网关未启动'); return; }
    const items = r.items || [];
    const options = items.map(x => ({
      value: 'slot:' + (x.slot || ''), label: (x.status === 'verified' ? '✓ ' : x.status === 'gray' ? '◌ ' : '? ') + (x.slot || '') + '  ·  ' + (x.label || ''),
      desc: (x.upstream && x.upstream !== '-' ? '上游槽位：' + x.upstream + ' · ' : '') + (x.desc || '') + ' · 来源：' + (x.source || ''),
      group: x.status === 'verified' ? '已实测可用（' + (r.verifiedCount || 0) + '）' : (x.status === 'gray' ? '灰度 / 已失效（免费号 4130001）' : '尚未出现'),
    }));
    open({ title: '马维斯模型雷达 · ' + (r.updatedAt || ''), subtitle: '点任意已实测项可设为默认模型 · ' + (r.note || ''), grouped: true, searchable: true, options,
      onPick: async v => {
        const slot = String(v).slice(5);
        if (!slot || slot.indexOf(' ') >= 0) { toast('该候选尚未被实测确认，暂不可选'); return; }
        const id = 'marvis/' + slot;
        const res = await api('/api/config', 'POST', { defaultModel: id });
        if (res && res.ok) { if (window.ST) window.ST.defaultModel = id; toast('默认模型已设为 ' + id); }
        else toast('设置失败：' + ((res && res.error) || ''));
      } });
  }

  // ---- 全局命令面板（Ctrl/⌘ + K） ----
  let MODELS_CACHE = null;
  async function openCommand() {
    if (!MODELS_CACHE) {
      try {
        const j = await api('/v1/models?all=1');
        if (j && Array.isArray(j.data)) MODELS_CACHE = j.data;
      } catch (e) {}
    }
    if (!MODELS_CACHE) MODELS_CACHE = (window.MODELS || []).slice();
    const cmds = [
      { value: 'cmd:models', label: '🔍 全屏模型选择页', desc: '来源分组 + 搜索 + 收藏/最近 + 能力标签', group: '选择页' },
      { value: 'cmd:modes', label: '🎭 切换模式 / 破甲提示词', desc: '原生模式 / 破甲预设 / 系统提示词', group: '选择页' },
      { value: 'cmd:radar', label: '🛰 马维斯模型雷达（12-27）', desc: 'Hy4.1 Flash 映射 / 9 个实测槽位 / 失效灰度', group: '选择页' },
      { value: 'cmd:set:qimeiMode', label: '⚙ 设备码模式（qimei36）', desc: '官方码直签 / 实时新码 / 固定码', group: '设置页' },
      { value: 'cmd:set:firstLineMode', label: '⚙ 首行防 403 改写策略', desc: '被拦时改写 / 不改写 / 总是改写', group: '设置页' },
      { value: 'cmd:set:reasoning', label: '⚙ 默认思考强度', desc: 'low / high / max / 跟随上游', group: '设置页' },
      { value: 'cmd:set:connMode', label: '⚙ 连接方式（8 种直连）', desc: '冷/快/热/动态/涡轮/隐身/保温/对冲', group: '设置页' },
      { value: 'cmd:set:skin', label: '🎨 切换界面皮肤', desc: '原版红 / 经典控制台 / 博朗 / 琥珀终端', group: '设置页' },
      { value: 'cmd:speed', label: '⚡ 极速与延迟中心', desc: '参数调节 · 测速 · 直聊 · 模型 · 统计', group: '工具' },
      { value: 'cmd:ttft', label: '⏱ 测速与记录', desc: '网络握手/签名耗时（0 对话）+ 首字实测', group: '工具' },
      { value: 'cmd:direct', label: '💬 极速直聊测首字', desc: '面板内直聊，实时显示真实首字毫秒', group: '工具' },
      { value: 'cmd:stats', label: '📊 请求统计 · 回退 · 备份', desc: '成功/失败/回退/首字 P50 P95', group: '工具' },
      { value: 'cmd:arsenal', label: '🧨 破甲军火库', desc: '55 条框架 · 叠加启用', group: '工具' },
      { value: 'cmd:lab', label: '🧪 模型实验室', desc: '1 秒能力画像 · 耐力/并发/工具联用/兼容', group: '工具' },
      { value: 'cmd:geek', label: '🧭 极客中心', desc: '测速雷达 / 新闻 / 推荐军火 / 保活', group: '工具' },
      { value: 'cmd:compare', label: '🆚 多模型同屏对比', desc: '最多 3 路流式 PK', group: '工具' },
      { value: 'cmd:guide', label: '📖 打开完整指南', desc: '内置离线使用指南', group: '工具' },
    ];
    const models = (MODELS_CACHE || []).slice(0, 60).map(m => ({
      value: 'model:' + m.id, label: '🧠 ' + m.id, desc: '设为默认模型 · ' + (m.group || m.owned_by || ''), group: '设为默认模型（前 60）',
    }));
    open({ title: '命令面板', subtitle: 'Ctrl/⌘+K 随时唤出 · 输入关键词过滤 模型 / 设置 / 工具', placeholder: '搜索模型或功能…', grouped: true, searchable: true,
      options: cmds.concat(models),
      onPick: async v => {
        const call = (name, fn) => { const o = window[name]; if (o && typeof o[fn || 'open'] === 'function') { try { o[fn || 'open'](); return true; } catch (e) {} } return false; };
        if (v === 'cmd:models') { openModels({ title: '选择对话模型' }); return; }
        if (v === 'cmd:modes') { openModes({}); return; }
        if (v === 'cmd:radar') { openRadar(); return; }
        if (v.indexOf('cmd:set:') === 0) { openSettings(v.slice(8)); return; }
        if (v === 'cmd:speed') { if (!call('MvSpeed')) toast('极速中心加载中，请稍后再点一次'); return; }
        if (v === 'cmd:ttft') { if (!call('MvSpeed', 'open') || true) { try { window.MvSpeed && window.MvSpeed.open(1); } catch (e) { toast('极速中心加载中'); } } return; }
        if (v === 'cmd:direct') { try { window.MvSpeed && window.MvSpeed.open(2); } catch (e) { toast('极速中心加载中'); } return; }
        if (v === 'cmd:stats') { try { window.MvSpeed && window.MvSpeed.open(5); } catch (e) { toast('极速中心加载中'); } return; }
        if (v === 'cmd:arsenal') { if (!call('MvArsenal')) toast('军火库加载中，请从悬浮球再点一次'); return; }
        if (v === 'cmd:lab') { if (!call('MvLab')) toast('实验室加载中，请从悬浮球再点一次'); return; }
        if (v === 'cmd:geek') { if (!call('MvGeek')) toast('极客中心加载中，请从悬浮球再点一次'); return; }
        if (v === 'cmd:compare') { if (!call('MvCompare')) toast('对比面板加载中，请从悬浮球再点一次'); return; }
        if (v === 'cmd:guide') { if (window.MvUI && window.MvUI.openGuide) window.MvUI.openGuide(); else location.href = '/guide.html'; return; }
        if (v.indexOf('model:') === 0) {
          const id = v.slice(6);
          const res = await api('/api/config', 'POST', { defaultModel: id });
          if (res && res.ok) { if (window.ST) window.ST.defaultModel = id; toast('默认模型已设为 ' + id); if (typeof window.refreshAll === 'function') { try { window.refreshAll(false); } catch (e) {} } }
          else toast('设置失败：' + ((res && res.error) || ''));
        }
      } });
  }
  try {
    if (window.MvHotkeys) {
      window.MvHotkeys.register('palette', 'mod+k', '命令面板（功能 / 设置页 / 模型搜索）', openCommand, { group: '命令', priority: 7 });
    } else {
      document.addEventListener('keydown', e => {
        if ((e.ctrlKey || e.metaKey) && !e.altKey && String(e.key || '').toLowerCase() === 'k') {
          e.preventDefault(); openCommand();
        }
      });
    }
  } catch (e) {}

  window.MvPicker = { open, openModels, openModes, openSettings, openRadar, openCommand, busy: keepBusy,
    isOpen: () => !!(document.querySelector('.mvp-mask.open, .mvp-screen.open')),
    close: () => { closeSheet(); closeScreen(); }, setDefaultModel, refreshSelects: scan };

})();
