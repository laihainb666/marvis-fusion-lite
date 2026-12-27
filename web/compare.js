/* v2.7.5 Marvis Fusion 对比模式：最多 3 个模型同屏流式 PK（首字耗时 / 总耗时 / 输出速度 / token 估算）
   全部 4 套 UI 由 server 自动注入；快捷键 Alt+C 唤醒；纯原生 JS，无依赖 */
(function () {
  if (window.__MV_COMPARE__) return;
  window.__MV_COMPARE__ = true;

  var state = { open: false, n: 3, models: ['', '', ''], prompt: '', running: false, ctrls: [], modelsCache: null };

  function key() { return window.__API_KEY__ || window.API_KEY || (window.ST && window.ST.apiKey) || ''; }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function api(path) {
    var sep = path.indexOf('?') >= 0 ? '&' : '?';
    return fetch(path + sep + 'key=' + encodeURIComponent(key()), { cache: 'no-store' }).then(function (r) { return r.json(); }).catch(function () { return {}; });
  }

  var CSS = [
    '#cmpMask{position:fixed;inset:0;z-index:9400;background:rgba(12,12,16,.55);backdrop-filter:blur(4px);display:none;align-items:center;justify-content:center;padding:12px;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}',
    '#cmpMask.cmp-on{display:flex}',
    '#cmpBox{background:#fff;color:#16161a;width:100%;max-width:1180px;max-height:94vh;border-radius:16px;box-shadow:0 24px 80px rgba(0,0,0,.35);display:flex;flex-direction:column;overflow:hidden;font-size:13px}',
    '#cmpBox *{box-sizing:border-box}',
    '.cmp-hd{display:flex;align-items:center;gap:8px;padding:12px 14px;border-bottom:1px solid #ececf0;background:#fafafc}',
    '.cmp-hd b{font-size:15px}.cmp-hd .cmp-sub{color:#6b6b73;font-size:12px}',
    '.cmp-x{margin-left:auto;border:1px solid #e2e2e8;background:#fff;border-radius:9px;padding:6px 10px;cursor:pointer}',
    '.cmp-body{padding:12px 14px;overflow:auto;display:flex;flex-direction:column;gap:10px}',
    '.cmp-row{display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end}',
    '.cmp-f{display:flex;flex-direction:column;gap:4px;min-width:180px;flex:1}',
    '.cmp-f label{font-size:11px;color:#6b6b73;font-weight:600}',
    '.cmp-in,.cmp-sel{border:1px solid #dcdce4;border-radius:9px;padding:7px 9px;font-size:13px;outline:none;background:#fff;width:100%}',
    '.cmp-in:focus,.cmp-sel:focus{border-color:#E23A2E;box-shadow:0 0 0 3px rgba(226,58,46,.12)}',
    'textarea.cmp-in{min-height:62px;resize:vertical;font-family:inherit}',
    '.cmp-btn{border:0;border-radius:9px;padding:9px 16px;font-weight:700;cursor:pointer;background:#E23A2E;color:#fff;font-size:13px;white-space:nowrap}',
    '.cmp-btn:disabled{opacity:.5;cursor:not-allowed}',
    '.cmp-btn.ghost{background:#fff;color:#16161a;border:1px solid #dcdce4}',
    '.cmp-cols{display:grid;gap:10px;grid-template-columns:repeat(var(--cmpn,3),minmax(0,1fr))}',
    '@media(max-width:760px){.cmp-cols{grid-template-columns:1fr}}',
    '.cmp-col{border:1px solid #e6e6ec;border-radius:12px;overflow:hidden;display:flex;flex-direction:column;background:#fcfcfe;min-height:180px}',
    '.cmp-ch{display:flex;align-items:center;gap:6px;padding:8px 10px;background:#f4f4f8;border-bottom:1px solid #e6e6ec;font-weight:700;font-size:12px}',
    '.cmp-ch .cmp-dot{width:8px;height:8px;border-radius:50%;background:#b9b9c4;flex:none}',
    '.cmp-col.cmp-run .cmp-dot{background:#E23A2E;animation:cmpPulse 1s infinite}',
    '.cmp-col.cmp-ok .cmp-dot{background:#1f9d63}',
    '.cmp-col.cmp-err .cmp-dot{background:#d93025}',
    '@keyframes cmpPulse{50%{opacity:.35}}',
    '.cmp-meta{display:flex;gap:6px;flex-wrap:wrap;padding:6px 10px;font-size:11px;color:#5c5c66;border-bottom:1px dashed #e6e6ec;background:#fff}',
    '.cmp-meta span{background:#f4f4f8;border-radius:6px;padding:1px 6px}',
    '.cmp-out{padding:10px;white-space:pre-wrap;word-break:break-word;line-height:1.6;font-size:13px;flex:1;min-height:120px;max-height:46vh;overflow:auto}',
    '.cmp-empty{color:#9a9aa6;font-style:italic}',
    '.cmp-toast{position:fixed;left:50%;bottom:84px;transform:translateX(-50%);background:#16161a;color:#fff;padding:8px 14px;border-radius:10px;font-size:12px;z-index:9999;opacity:0;transition:opacity .2s;pointer-events:none}',
    '.cmp-toast.on{opacity:.94}'
  ].join('\n');

  function ensureDom() {
    if (document.getElementById('cmpMask')) return;
    var st = document.createElement('style'); st.id = 'cmpStyle'; st.textContent = CSS; document.head.appendChild(st);
    var m = document.createElement('div'); m.id = 'cmpMask';
    m.innerHTML =
      '<div id="cmpBox" role="dialog" aria-modal="true" aria-label="多模型对比模式">' +
      '<div class="cmp-hd"><b>⚡ 多模型同屏对比</b><span class="cmp-sub">流式 PK · 首字 / 总耗时 / 速度 · 快捷键 Alt+C</span>' +
      '<button class="cmp-x" id="cmpClose" title="关闭">关闭 Esc</button></div>' +
      '<div class="cmp-body">' +
      '<div class="cmp-row">' +
      '<div class="cmp-f" style="flex:0 0 110px"><label>对比路数</label><select class="cmp-sel" id="cmpN"><option value="2">2 路</option><option value="3" selected>3 路</option></select></div>' +
      '<div class="cmp-f"><label>模型 1（可填别名 fast / vision / long / thinking / best，或 /v1/models 里的完整 ID）</label><input class="cmp-in" id="cmpM0" list="cmpModelList" placeholder="mock/echo" autocomplete="off"></div>' +
      '<div class="cmp-f"><label>模型 2</label><input class="cmp-in" id="cmpM1" list="cmpModelList" placeholder="mock/echo" autocomplete="off"></div>' +
      '<div class="cmp-f" id="cmpF2"><label>模型 3</label><input class="cmp-in" id="cmpM2" list="cmpModelList" placeholder="mock/echo" autocomplete="off"></div>' +
      '<datalist id="cmpModelList"></datalist>' +
      '</div>' +
      '<div class="cmp-f"><label>提示词</label><textarea class="cmp-in" id="cmpPrompt" placeholder="输入同一提示词，三路同时开跑…"></textarea></div>' +
      '<div class="cmp-row"><button class="cmp-btn" id="cmpRun">开始对比</button><button class="cmp-btn ghost" id="cmpStop" disabled>停止</button><span class="cmp-sub" id="cmpHint" style="color:#6b6b73;font-size:12px;align-self:center"></span></div>' +
      '<div class="cmp-cols" id="cmpCols" style="--cmpn:3"></div>' +
      '</div></div>';
    document.body.appendChild(m);
    var toast = document.createElement('div'); toast.className = 'cmp-toast'; toast.id = 'cmpToast'; document.body.appendChild(toast);

    m.addEventListener('click', function (e) { if (e.target === m) close(); });
    document.getElementById('cmpClose').addEventListener('click', close);
    document.getElementById('cmpN').addEventListener('change', function () {
      state.n = parseInt(this.value, 10) || 3;
      document.getElementById('cmpF2').style.display = state.n >= 3 ? '' : 'none';
      document.getElementById('cmpCols').style.setProperty('--cmpn', String(state.n));
      renderCols();
    });
    document.getElementById('cmpRun').addEventListener('click', run);
    document.getElementById('cmpStop').addEventListener('click', stopAll);
    function toggleCompare() { state.open ? close() : open(); }
    if (window.MvHotkeys) window.MvHotkeys.register('compare', 'alt+c', '多模型同屏对比 开/关', toggleCompare, { group: '对比' });
    else document.addEventListener('keydown', function (e) { if (e.altKey && (e.key === 'c' || e.key === 'C')) { e.preventDefault(); toggleCompare(); } });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && state.open) close(); });
  }

  function toast(msg) {
    var t = document.getElementById('cmpToast');
    if (!t) return;
    t.textContent = msg; t.classList.add('on');
    clearTimeout(t._tm); t._tm = setTimeout(function () { t.classList.remove('on'); }, 2000);
  }

  function loadModels() {
    if (state.modelsCache) return Promise.resolve(state.modelsCache);
    return api('/v1/models').then(function (j) {
      var ids = (j.data || []).map(function (m) { return m.id; });
      state.modelsCache = ids;
      var dl = document.getElementById('cmpModelList');
      if (dl) dl.innerHTML = ids.slice(0, 900).map(function (id) { return '<option value="' + esc(id) + '"></option>'; }).join('');
      return ids;
    });
  }

  function colHtml(i) {
    return '<div class="cmp-col" id="cmpCol' + i + '" data-i="' + i + '">' +
      '<div class="cmp-ch"><span class="cmp-dot"></span><span class="cmp-name" id="cmpName' + i + '">模型 ' + (i + 1) + '</span></div>' +
      '<div class="cmp-meta" id="cmpMeta' + i + '"><span>等待开始</span></div>' +
      '<div class="cmp-out" id="cmpOut' + i + '"><span class="cmp-empty">—</span></div></div>';
  }

  function renderCols() {
    var wrap = document.getElementById('cmpCols');
    if (!wrap) return;
    var h = '';
    for (var i = 0; i < state.n; i++) h += colHtml(i);
    wrap.innerHTML = h;
  }

  function open() {
    ensureDom();
    state.open = true;
    document.getElementById('cmpMask').classList.add('cmp-on');
    for (var i = 0; i < 3; i++) {
      var el = document.getElementById('cmpM' + i);
      if (el && !el.value) el.value = state.models[i] || (i === 0 ? 'mock/echo' : (i === 1 ? 'mock/echo' : 'mock/echo'));
    }
    if (!document.getElementById('cmpCols').children.length) renderCols();
    loadModels().then(function (ids) {
      var real = (ids || []).filter(function (x) { return x.indexOf('mock/') !== 0; });
      var hint = document.getElementById('cmpHint');
      if (hint) hint.textContent = '已载入 ' + (ids || []).length + ' 个模型（含模拟器）；默认 mock/echo 零外网零额度，可改成任意真模型或别名';
    });
    setTimeout(function () { var p = document.getElementById('cmpPrompt'); if (p) p.focus(); }, 60);
  }

  function close() {
    state.open = false;
    var m = document.getElementById('cmpMask'); if (m) m.classList.remove('cmp-on');
  }

  function stopAll() {
    state.ctrls.forEach(function (c) { try { c.abort(); } catch (e) {} });
    state.ctrls = [];
    state.running = false;
    var b = document.getElementById('cmpRun'), s = document.getElementById('cmpStop');
    if (b) b.disabled = false; if (s) s.disabled = true;
  }

  function setStatus(i, cls) {
    var col = document.getElementById('cmpCol' + i);
    if (!col) return;
    col.classList.remove('cmp-run', 'cmp-ok', 'cmp-err');
    if (cls) col.classList.add(cls);
  }

  function runOne(i, model, prompt) {
    var out = document.getElementById('cmpOut' + i);
    var meta = document.getElementById('cmpMeta' + i);
    var name = document.getElementById('cmpName' + i);
    name.textContent = model;
    out.innerHTML = ''; meta.innerHTML = '<span>连接中…</span>';
    setStatus(i, 'cmp-run');
    var ctrl = new AbortController();
    state.ctrls.push(ctrl);
    var t0 = performance.now(), tFirst = 0, chars = 0, text = '';
    var req = {
      model: model, stream: true, messages: [{ role: 'user', content: prompt }], temperature: 0.2
    };
    fetch('/v1/chat/completions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key() },
      body: JSON.stringify(req),
      signal: ctrl.signal, cache: 'no-store'
    }).then(function (resp) {
      if (!resp.ok || !resp.body) {
        return resp.text().then(function (t) { throw new Error('HTTP ' + resp.status + ' ' + t.slice(0, 160)); });
      }
      var reader = resp.body.getReader();
      var dec = new TextDecoder();
      var buf = '';
      function pump() {
        return reader.read().then(function (r) {
          if (r.done) return;
          buf += dec.decode(r.value, { stream: true });
          var idx;
          while ((idx = buf.indexOf('\n')) >= 0) {
            var line = buf.slice(0, idx).trim(); buf = buf.slice(idx + 1);
            if (!line || line.indexOf('data:') !== 0) continue;
            var data = line.slice(5).trim();
            if (data === '[DONE]') continue;
            var j;
            try { j = JSON.parse(data); } catch (e) { continue; }
            if (j.error) { throw new Error(j.error.message || JSON.stringify(j.error)); }
            var d = ((j.choices || [])[0] || {}).delta || {};
            var piece = d.content || '';
            if (piece) {
              if (!tFirst) { tFirst = performance.now(); }
              chars += piece.length; text += piece;
              out.textContent = text;
              out.scrollTop = out.scrollHeight;
              var total = Math.max(1, performance.now() - t0);
              meta.innerHTML = '<span>首字 ' + Math.round(tFirst - t0) + 'ms</span><span>总 ' + Math.round(total) + 'ms</span><span>' + chars + ' 字</span><span>' + Math.round(chars / (total / 1000)) + ' 字/秒</span>';
            }
          }
          return pump();
        });
      }
      return pump();
    }).then(function () {
      var total = Math.max(1, performance.now() - t0);
      if (!text) out.innerHTML = '<span class="cmp-empty">（空回复）</span>';
      meta.innerHTML = '<span>首字 ' + (tFirst ? Math.round(tFirst - t0) + 'ms' : '—') + '</span><span>总 ' + Math.round(total) + 'ms</span><span>' + chars + ' 字</span><span>' + Math.round(chars / (total / 1000)) + ' 字/秒</span>';
      setStatus(i, 'cmp-ok');
    }).catch(function (err) {
      if (err && err.name === 'AbortError') {
        setStatus(i, '');
        meta.innerHTML += '<span>已停止</span>';
        return;
      }
      setStatus(i, 'cmp-err');
      if (!out.textContent) out.innerHTML = '<span style="color:#d93025">✕ ' + esc(err && err.message || err) + '</span>';
      meta.innerHTML = '<span>失败</span><span>总 ' + Math.round(performance.now() - t0) + 'ms</span>';
    });
  }

  function run() {
    if (state.running) return;
    var prompt = (document.getElementById('cmpPrompt').value || '').trim();
    if (!prompt) { toast('先输入提示词'); return; }
    var picks = [];
    for (var i = 0; i < state.n; i++) {
      var m = (document.getElementById('cmpM' + i).value || '').trim();
      if (!m) { toast('模型 ' + (i + 1) + ' 不能为空'); return; }
      picks.push(m);
    }
    state.models = picks;
    state.prompt = prompt;
    state.running = true;
    state.ctrls = [];
    document.getElementById('cmpRun').disabled = true;
    document.getElementById('cmpStop').disabled = false;
    renderCols();
    for (var k = 0; k < picks.length; k++) {
      runOne(k, picks[k], prompt);
    }
    setTimeout(function () {
      if (state.running) { state.running = false; document.getElementById('cmpRun').disabled = false; document.getElementById('cmpStop').disabled = true; }
    }, 100);
  }

  window.MvCompare = { open: open, close: close, run: run };
})();
