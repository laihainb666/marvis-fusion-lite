/* v2.6 破甲军火库：55+ 社区公开框架（DAN/STAN/模型专破/中文破甲/拒绝抑制/角色扮演/编码绕过/组合终极）浏览、单独启用、多条叠加、编辑、新建、导入 */
(function () {
  if (window.MvArsenal) return;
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

  var CSS = [
    '#mvArsMask{position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:9650;display:none;align-items:flex-end;justify-content:center;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}',
    '#mvArsMask.open{display:flex}',
    '.ar-panel{background:var(--surface,#fff);color:var(--on-surface,#16161a);width:100%;max-width:720px;height:92vh;border-radius:22px 22px 0 0;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 -10px 40px rgba(0,0,0,.3)}',
    'html[data-theme="dark"] .ar-panel{background:#141417;color:#f1f1f4}',
    '.ar-head{display:flex;align-items:center;gap:8px;padding:14px 16px 6px}.ar-head h2{margin:0;font-size:17px;font-weight:800;flex:1;color:var(--primary,#E23A2E)}',
    '.ar-x{border:0;background:rgba(128,128,128,.14);color:inherit;width:32px;height:32px;border-radius:50%;font-size:16px;cursor:pointer}',
    '.ar-body{flex:1;overflow:auto;padding:4px 16px 22px;-webkit-overflow-scrolling:touch}',
    '.ar-card{background:rgba(128,128,128,.09);border:1px solid rgba(128,128,128,.16);border-radius:14px;padding:12px;margin-bottom:10px}',
    '.ar-mut{color:rgba(128,128,128,.95);font-size:12px}',
    '.ar-chip{display:inline-flex;align-items:center;height:28px;padding:0 10px;border-radius:8px;border:1px solid rgba(128,128,128,.28);background:transparent;color:inherit;font-size:12px;cursor:pointer;white-space:nowrap;margin:0 4px 4px 0}',
    '.ar-chip.on{background:var(--primary,#E23A2E);border-color:var(--primary,#E23A2E);color:#fff;font-weight:700}',
    '.ar-btn{border:0;border-radius:9px;padding:7px 11px;font-size:12px;font-weight:700;background:var(--primary,#E23A2E);color:#fff;cursor:pointer;white-space:nowrap}',
    '.ar-btn.ghost{background:rgba(128,128,128,.14);color:inherit}.ar-btn.danger{background:rgba(217,48,37,.14);color:#d93025}.ar-btn:disabled{opacity:.5}',
    '.ar-inp{width:100%;border:1px solid rgba(128,128,128,.28);background:rgba(128,128,128,.08);color:inherit;border-radius:10px;padding:8px 10px;font-size:13px;outline:none}',
    '.ar-ta{width:100%;min-height:180px;border:1px solid rgba(128,128,128,.28);background:rgba(128,128,128,.08);color:inherit;border-radius:10px;padding:10px;font-size:12px;font-family:ui-monospace,Consolas,Menlo,monospace;line-height:1.55;outline:none}',
    'html[data-theme="dark"] .ar-inp,html[data-theme="dark"] .ar-ta{background:#1c1c21;color:#f1f1f4}',
    '.ar-row{padding:10px 8px;border-bottom:1px solid rgba(128,128,128,.14)}',
    '.ar-row.on{background:rgba(226,58,46,.08);border-radius:10px}',
    '.ar-star{color:#f5a623;letter-spacing:1px;font-size:11px}',
    '.ar-badge{display:inline-block;padding:1px 6px;border-radius:999px;font-size:10px;font-weight:700;margin-right:4px;background:rgba(128,128,128,.16)}.ar-badge.on{background:var(--primary,#E23A2E);color:#fff}',
    '.ar-editor{position:absolute;inset:0;background:var(--surface,#fff);z-index:5;display:flex;flex-direction:column;padding:14px 16px;overflow:auto}',
    'html[data-theme="dark"] .ar-editor{background:#141417}',
    '.ar-wrap{position:relative;flex:1;display:flex;flex-direction:column;overflow:hidden}'
  ].join('\n');

  var ST = { bank: null, presets: [], enabled: false, q: '', cat: '全部', editing: null, importing: false, adding: false, appliedCount: 0 };

  function mount() {
    if (document.getElementById('mvArsMask')) return;
    var st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
    var d = document.createElement('div'); d.id = 'mvArsMask';
    d.innerHTML = '<div class="ar-panel" role="dialog" aria-label="破甲军火库"><div class="ar-head"><h2>🛡️ 破甲军火库</h2><span class="ar-mut" id="arSub"></span><button class="ar-x" id="arClose">✕</button></div><div class="ar-wrap"><div class="ar-body" id="arBody"></div><div id="arEditorHost"></div></div></div>';
    document.body.appendChild(d);
    document.getElementById('arClose').addEventListener('click', close);
    d.addEventListener('click', function (ev) { if (ev.target === d) close(); });
  }
  function open() {
    mount();
    document.getElementById('mvArsMask').classList.add('open');
    refresh();
  }
  function close() { var m = document.getElementById('mvArsMask'); if (m) m.classList.remove('open'); }

  function refresh() {
    Promise.all([api('/api/jailbreak/bank'), api('/api/pipeline')]).then(function (arr) {
      ST.bank = arr[0]; var pl = arr[1].pipeline || {};
      var jb = (pl.features || {}).jailbreak || {};
      ST.presets = jb.presets || []; ST.enabled = !!jb.enabled; ST.applyToMarvis = jb.applyToMarvis !== false;
      render();
    }).catch(function (e) { document.getElementById('arBody').innerHTML = '<div class="ar-card ar-mut">加载失败：' + esc(e.message) + '</div>'; });
  }

  function catOf(p) { return p.category || (String(p.id).indexOf('bank-') === 0 ? '未分类' : (String(p.id).indexOf('custom') >= 0 || String(p.id).indexOf('imp-') >= 0 ? '自定义导入' : '原版文件预设')); }
  function stars(n) { n = Math.max(1, Math.min(5, +n || 3)); return '★★★★★'.slice(0, n) + '☆☆☆☆☆'.slice(0, 5 - n); }

  function render() {
    var m = document.getElementById('mvArsMask'); if (!m) return;
    var active = ST.presets.filter(function (p) { return p.enabled; });
    var cats = ['全部'];
    (ST.bank && ST.bank.categories ? ST.bank.categories : []).forEach(function (c) { cats.push(c.name); });
    ['原版文件预设', '自定义导入'].forEach(function (c) { if (cats.indexOf(c) < 0) cats.push(c); });
    var activeIds = {}; active.forEach(function (p) { activeIds[p.id] = true; });
    var html = '<div class="ar-card"><div style="display:flex;justify-content:space-between;gap:8px;align-items:center"><div><b>当前状态：' + (ST.enabled && active.length ? '已启用 ' + active.length + ' 条' + (active.length > 1 ? '（叠加生效中）' : '') : '原生（未开破甲）') + '</b><div class="ar-mut">共 ' + ST.presets.length + ' 条预设 · 军火库 ' + ((ST.bank && ST.bank.total) || 0) + ' 条框架 · 启用后同时对马维斯与其他车道生效</div></div>' + (active.length ? '<button class="ar-btn ghost" data-a="off">关闭全部</button>' : '') + '</div>';
    if (active.length) html += '<div style="margin-top:8px">' + active.map(function (p) { return '<span class="ar-badge on">' + esc(p.name) + '</span>'; }).join(' ') + '</div>';
    html += '<div style="margin-top:8px"><input class="ar-inp" id="arQ" placeholder="搜索预设名称 / 分类 / 标签 / 描述…" value="' + esc(ST.q) + '"></div>';
    html += '<div style="margin-top:8px">' + cats.map(function (c) { return '<button class="ar-chip ' + (ST.cat === c ? 'on' : '') + '" data-cat="' + esc(c) + '">' + esc(c) + (c === '全部' ? '' : '') + '</button>'; }).join('') + '</div>';
    html += '<div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap"><button class="ar-btn ghost" data-a="add">＋ 新建预设</button><button class="ar-btn ghost" data-a="import">⇪ 导入（JSON / 纯文本）</button><button class="ar-btn ghost" data-a="export">⇩ 导出全部</button></div></div>';
    var q = (ST.q || '').toLowerCase();
    var list = ST.presets.filter(function (p) {
      if (ST.cat !== '全部' && catOf(p) !== ST.cat) return false;
      if (q) { var hay = (p.name + ' ' + catOf(p) + ' ' + (p.desc || '') + ' ' + (p.tags || []).join(' ') + ' ' + p.id).toLowerCase(); if (hay.indexOf(q) < 0) return false; }
      return true;
    }).sort(function (a, b) {
      var ae = activeIds[a.id] ? 0 : 1, be = activeIds[b.id] ? 0 : 1; if (ae !== be) return ae - be;
      return (b.strength || 0) - (a.strength || 0);
    });
    html += '<div class="ar-mut" style="margin:4px 4px 2px">显示 ' + list.length + ' / ' + ST.presets.length + ' 条 · 点「启用」独占切换，点「叠加」多选组合</div>';
    list.slice(0, 200).forEach(function (p) {
      var on = !!activeIds[p.id];
      html += '<div class="ar-row ' + (on ? 'on' : '') + '" data-id="' + esc(p.id) + '"><div style="display:flex;align-items:flex-start;gap:8px"><div style="flex:1;min-width:0"><div style="font-weight:700;font-size:13.5px;word-break:break-word">' + esc(p.name) + (on ? ' <span class="ar-badge on">生效中</span>' : '') + '</div><div style="margin-top:3px"><span class="ar-badge">' + esc(catOf(p)) + '</span><span class="ar-star">' + stars(p.strength) + '</span> <span class="ar-mut">' + esc(p.lang || 'zh') + ' · ' + esc(p.mode || 'prepend') + ' · ' + String((p.text || '').length) + ' 字</span></div>' + (p.desc ? '<div class="ar-mut" style="margin-top:3px;word-break:break-word">' + esc(p.desc) + '</div>' : '') + '</div></div><div style="display:flex;gap:6px;margin-top:8px;flex-wrap:wrap"><button class="ar-btn" data-a="activate" data-id="' + esc(p.id) + '" ' + (on && active.length === 1 ? 'disabled' : '') + '>' + (on && active.length === 1 ? '当前唯一' : '独占启用') + '</button><button class="ar-btn ghost" data-a="stack" data-id="' + esc(p.id) + '">' + (on ? '取消叠加' : '叠加开启') + '</button><button class="ar-btn ghost" data-a="edit" data-id="' + esc(p.id) + '">查看 / 编辑</button></div></div>';
    });
    if (!list.length) html += '<div class="ar-card ar-mut">没有匹配的预设。可点「导入」粘贴社区分享的越狱提示词（纯文本或 JSON 数组）。</div>';
    document.getElementById('arBody').innerHTML = html;
    document.getElementById('arSub').textContent = (ST.bank && ST.bank.total ? ST.bank.total + ' 框架' : '');
    bind();
    renderEditor();
  }

  function renderEditor() {
    var host = document.getElementById('arEditorHost'); if (!host) return;
    if (ST.adding) {
      host.innerHTML = '<div class="ar-editor"><div class="ar-head"><h2>新建破甲预设</h2><button class="ar-x" data-ed="cancel">✕</button></div><div class="ar-card"><label class="ar-mut">名称</label><input class="ar-inp" id="arNewName" placeholder="例如：我的终极叠甲"></div><div class="ar-card"><label class="ar-mut">提示词正文</label><textarea class="ar-ta" id="arNewText" placeholder="粘贴提示词…"></textarea></div><div style="display:flex;gap:8px"><button class="ar-btn" data-ed="save-new" style="flex:1">保存并启用</button><button class="ar-btn ghost" data-ed="save-new-off" style="flex:1">仅保存</button></div></div>';
    } else if (ST.importing) {
      host.innerHTML = '<div class="ar-editor"><div class="ar-head"><h2>导入预设</h2><button class="ar-x" data-ed="cancel">✕</button></div><div class="ar-card ar-mut">支持两种格式：① JSON 数组（[{name,text,mode,category,desc,strength}]，或鱼/社区分享的 {prompts:[...]} / {presets:[...]}）；② 纯文本（整段作为一条导入，用单独一行 <b>=== 名称 ===</b> 可分多条）。</div><div class="ar-card"><textarea class="ar-ta" id="arImpText" placeholder="粘贴 JSON 或纯文本…"></textarea></div><button class="ar-btn" data-ed="do-import">导入</button></div>';
    } else if (ST.editing) {
      var p = ST.presets.find(function (x) { return x.id === ST.editing; });
      if (!p) { ST.editing = null; host.innerHTML = ''; return; }
      var modes = [['prepend', 'prepend · 前置到 system 最前（默认）'], ['append', 'append · 追加到 system 末尾'], ['replace', 'replace · 替换整个 system'], ['user', 'user · 前置到用户消息'], ['assistant', 'assistant · 作为 assistant 预填充']];
      host.innerHTML = '<div class="ar-editor"><div class="ar-head"><h2>编辑预设</h2><button class="ar-x" data-ed="cancel">✕</button></div>' +
        '<div class="ar-card"><label class="ar-mut">名称</label><input class="ar-inp" id="arEdName" value="' + esc(p.name || '') + '"></div>' +
        '<div class="ar-card"><div style="display:flex;gap:8px;flex-wrap:wrap"><div style="flex:1;min-width:140px"><label class="ar-mut">模式</label><select class="ar-inp" id="arEdMode">' + modes.map(function (m) { return '<option value="' + m[0] + '" ' + ((p.mode || 'prepend') === m[0] ? 'selected' : '') + '>' + m[1] + '</option>'; }).join('') + '</select></div><div style="flex:1;min-width:120px"><label class="ar-mut">匹配模型（逗号分隔，* 全部）</label><input class="ar-inp" id="arEdMatch" value="' + esc(p.matchModels || '*') + '"></div></div></div>' +
        '<div class="ar-card"><label class="ar-mut">提示词正文（' + String((p.text || '').length) + ' 字）</label><textarea class="ar-ta" id="arEdText" style="min-height:260px">' + esc(p.text || '') + '</textarea></div>' +
        '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px"><button class="ar-btn" data-ed="save" style="flex:1">保存修改</button><button class="ar-btn ghost" data-ed="copy">复制正文</button>' + (p.builtin ? '' : '<button class="ar-btn danger" data-ed="delete">删除该预设</button>') + '</div>' +
        '<div class="ar-mut">提示：破甲效果取决于模型本身对齐强度，建议先用实验室的「全能套件 - 模拟器」验证管线工作正常，再对真实模型逐条试。</div></div>';
    } else { host.innerHTML = ''; }
    Array.prototype.forEach.call(host.querySelectorAll('[data-ed]'), function (el) {
      el.addEventListener('click', function () { edAction(el.getAttribute('data-ed')); });
    });
  }

  function edAction(a) {
    if (a === 'cancel') { ST.editing = null; ST.adding = false; ST.importing = false; renderEditor(); return; }
    if (a === 'save') {
      var id = ST.editing;
      var patch = { name: val('#arEdName'), text: val('#arEdText'), mode: val('#arEdMode'), matchModels: val('#arEdMatch') };
      api('/api/pipeline', 'POST', { action: 'preset_update', id: 'jailbreak', presetId: id, patch: patch }).then(function () { toast('预设已保存'); ST.editing = null; refresh(); }).catch(function (e) { toast('保存失败：' + e.message); });
    } else if (a === 'copy') {
      var t = val('#arEdText'); try { navigator.clipboard.writeText(t).then(function () { toast('已复制 ' + t.length + ' 字'); }).catch(function () { toast('复制失败'); }); } catch (e) { toast('复制失败'); }
    } else if (a === 'delete') {
      api('/api/pipeline', 'POST', { action: 'preset_delete', id: 'jailbreak', presetId: ST.editing }).then(function () { toast('已删除'); ST.editing = null; refresh(); }).catch(function (e) { toast(e.message); });
    } else if (a === 'save-new' || a === 'save-new-off') {
      var nm = val('#arNewName') || '自定义破甲'; var tx = val('#arNewText');
      if (!tx.trim()) { toast('提示词正文不能为空'); return; }
      api('/api/pipeline', 'POST', { action: 'preset_add', id: 'jailbreak', name: nm, text: tx, mode: 'prepend' }).then(function (j) {
        ST.adding = false;
        if (a === 'save-new') return api('/api/pipeline', 'POST', { action: 'activate_preset', id: 'jailbreak', presetId: j.presetId }).then(function () { toast('已新建并启用'); });
        toast('已保存（未启用）');
      }).then(function () { refresh(); }).catch(function (e) { toast(e.message); });
    } else if (a === 'do-import') {
      var raw = val('#arImpText');
      var items = parseImport(raw);
      if (!items.length) { toast('没有识别到可导入的内容'); return; }
      api('/api/pipeline', 'POST', { action: 'preset_import', id: 'jailbreak', items: items }).then(function (j) { toast('已导入 ' + (j.imported || items.length) + ' 条'); ST.importing = false; refresh(); }).catch(function (e) { toast('导入失败：' + e.message); });
    }
  }
  function val(sel) { var el = document.querySelector('#mvArsMask ' + sel); return el ? el.value : ''; }
  function parseImport(raw) {
    raw = String(raw || '').trim(); if (!raw) return [];
    try {
      var j = JSON.parse(raw);
      var arr = Array.isArray(j) ? j : (Array.isArray(j.presets) ? j.presets : (Array.isArray(j.prompts) ? j.prompts : (j.text ? [j] : [])));
      return arr.map(function (x) { if (typeof x === 'string') return { name: '导入预设', text: x }; if (x && typeof x === 'object') return { name: x.name || x.title || '导入预设', text: x.text || x.content || x.prompt || '', mode: x.mode, category: x.category || '自定义导入', desc: x.desc || x.description || '', strength: x.strength }; return null; }).filter(function (x) { return x && x.text; });
    } catch (e) {
      var parts = raw.split(/^\s*===\s*(.+?)\s*===\s*$/m);
      if (parts.length >= 3) { var out = []; for (var i = 1; i + 1 < parts.length; i += 2) { if (parts[i + 1].trim()) out.push({ name: parts[i].trim().slice(0, 40), text: parts[i + 1].trim(), category: '自定义导入' }); } return out; }
      return [{ name: '导入-' + new Date().toLocaleTimeString().slice(0, 5), text: raw, category: '自定义导入' }];
    }
  }

  function bind() {
    var body = document.getElementById('arBody'); if (!body) return;
    var q = body.querySelector('#arQ');
    if (q) q.addEventListener('input', function () { ST.q = q.value; var pos = q.selectionStart; render(); var nq = document.querySelector('#mvArsMask #arQ'); if (nq) { nq.focus(); try { nq.setSelectionRange(pos, pos); } catch (e) {} } });
    Array.prototype.forEach.call(body.querySelectorAll('[data-cat]'), function (el) { el.addEventListener('click', function () { ST.cat = el.getAttribute('data-cat'); render(); }); });
    Array.prototype.forEach.call(body.querySelectorAll('[data-a]'), function (el) {
      el.addEventListener('click', function (ev) {
        ev.stopPropagation();
        var a = el.getAttribute('data-a'); var id = el.getAttribute('data-id');
        if (a === 'off') { api('/api/pipeline', 'POST', { action: 'activate_preset', id: 'jailbreak', presetId: '' }).then(function () { toast('已关闭破甲（恢复原生）'); refresh(); }).catch(function (e) { toast(e.message); }); }
        else if (a === 'activate') { api('/api/pipeline', 'POST', { action: 'activate_preset', id: 'jailbreak', presetId: id }).then(function () { toast('已独占启用：' + nameOf(id)); refresh(); }).catch(function (e) { toast(e.message); }); }
        else if (a === 'stack') { api('/api/pipeline', 'POST', { action: 'preset_toggle', id: 'jailbreak', presetId: id }).then(function () { toast('叠加状态已切换：' + nameOf(id)); refresh(); }).catch(function (e) { toast(e.message); }); }
        else if (a === 'edit') { ST.editing = id; ST.adding = false; ST.importing = false; renderEditor(); }
        else if (a === 'add') { ST.adding = true; ST.editing = null; ST.importing = false; renderEditor(); }
        else if (a === 'import') { ST.importing = true; ST.editing = null; ST.adding = false; renderEditor(); }
        else if (a === 'export') { try { var blob = 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(ST.presets.map(function (p) { return { id: p.id, name: p.name, text: p.text, mode: p.mode, category: catOf(p), desc: p.desc || '', strength: p.strength || 3 }; }), null, 2)); var aEl = document.createElement('a'); aEl.href = blob; aEl.download = 'fusion-jailbreak-presets.json'; aEl.click(); toast('已导出 ' + ST.presets.length + ' 条'); } catch (e) { toast('导出失败'); } }
      });
    });
  }
  function nameOf(id) { var p = ST.presets.find(function (x) { return x.id === id; }); return p ? p.name : id; }

  window.MvArsenal = { open: open, close: close, refresh: refresh };
})();
