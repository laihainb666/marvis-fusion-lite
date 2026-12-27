/* v2.8 全域热键中枢（Hotkey Hub）：统一注册表 / 冲突检测 / 自定义重绑 / 帮助面板
 * 约定：所有页面（4 套 UI + 注入脚本）都通过 MvHotkeys.register 注册，不再各自裸绑 keydown，
 * 从根上解决 F11/F12 被浏览器占用、重复绑定、多处同时触发、用户不知道有哪些快捷键的问题。 */
(function () {
  if (window.MvHotkeys) return;
  var LS = 'mv_hotkeys_v28';
  var REG = {};          // id -> {id, combo, defCombo, desc, handler, group, priority, order, keys}
  var ORDER = [];
  var MAP = {};          // concreteCombo -> id
  var CONFLICTS = [];    // [{combo, winner, loser, desc}]
  var OVERRIDES = {};
  var seq = 0;
  var capturing = null;

  try { OVERRIDES = JSON.parse(localStorage.getItem(LS) || '{}') || {}; } catch (e) { OVERRIDES = {}; }
  function save() { try { localStorage.setItem(LS, JSON.stringify(OVERRIDES)); } catch (e) {} }

  function norm(combo) {
    var parts = String(combo || '').toLowerCase().split('+').map(function (s) { return s.trim(); }).filter(Boolean);
    var ctrl = false, alt = false, shift = false, meta = false, mod = false, key = '';
    parts.forEach(function (p) {
      if (p === 'mod' || p === 'cmdorctrl' || p === 'ctrl/cmd') mod = true;
      else if (p === 'ctrl' || p === 'control') ctrl = true;
      else if (p === 'alt' || p === 'option') alt = true;
      else if (p === 'shift') shift = true;
      else if (p === 'meta' || p === 'cmd' || p === 'command') meta = true;
      else key = p;
    });
    if (mod) { ctrl = true; meta = true; }
    var out = [];
    if (ctrl) out.push('ctrl');
    if (alt) out.push('alt');
    if (shift) out.push('shift');
    if (meta) out.push('meta');
    if (key) out.push(key);
    return out.join('+');
  }
  function concrete(c) {
    var parts = c.split('+');
    if (parts.indexOf('ctrl') >= 0 && parts.indexOf('meta') >= 0) {
      var a = parts.filter(function (x) { return x !== 'meta'; }).join('+');
      var b = parts.filter(function (x) { return x !== 'ctrl'; }).join('+');
      return [a, b];
    }
    return [c];
  }
  function pretty(combo) {
    return norm(combo).split('+').map(function (p) {
      return ({
        ctrl: 'Ctrl', alt: 'Alt', shift: 'Shift', meta: '⌘', mod: 'Ctrl/⌘', space: 'Space',
        escape: 'Esc', arrowup: '↑', arrowdown: '↓', arrowleft: '←', arrowright: '→', enter: 'Enter',
        backspace: 'Backspace', delete: 'Del', tab: 'Tab'
      }[p]) || (p.length === 1 ? p.toUpperCase() : p.toUpperCase());
    }).join(' + ');
  }
  function eventCombo(e) {
    var k = String(e.key || '').toLowerCase();
    if (!k || k === 'control' || k === 'alt' || k === 'shift' || k === 'meta' || k === 'os' || k === 'dead' || k === 'unidentified') return '';
    if (k === ' ') k = 'space';
    if (k === 'esc') k = 'escape';
    var parts = [];
    if (e.ctrlKey) parts.push('ctrl');
    if (e.altKey) parts.push('alt');
    if (e.shiftKey) parts.push('shift');
    if (e.metaKey) parts.push('meta');
    parts.push(k);
    return parts.join('+');
  }
  function editableTarget(t) {
    if (!t) return false;
    var tag = String(t.tagName || '').toLowerCase();
    return tag === 'input' || tag === 'textarea' || tag === 'select' || t.isContentEditable;
  }

  function rebuild() {
    MAP = {};
    CONFLICTS = [];
    var list = ORDER.map(function (id) { return REG[id]; }).filter(Boolean);
    list.sort(function (a, b) { return (b.priority - a.priority) || (a.order - b.order); });
    list.forEach(function (en) {
      en.keys = [];
      en.active = false;
      var combo = norm(OVERRIDES[en.id] || en.combo);
      en.effCombo = combo;
      var keys = concrete(combo);
      var clash = null;
      keys.forEach(function (k) { if (MAP[k] && MAP[k] !== en.id) clash = MAP[k]; });
      if (clash) {
        CONFLICTS.push({ combo: pretty(combo), raw: combo, winner: clash, loser: en.id,
                         loserDesc: en.desc || en.id, winnerDesc: (REG[clash] && REG[clash].desc) || clash });
        return;
      }
      keys.forEach(function (k) { MAP[k] = en.id; en.keys.push(k); });
      en.active = true;
    });
  }

  function register(id, combo, desc, handler, opts) {
    if (!id || typeof handler !== 'function') return false;
    opts = opts || {};
    var old = REG[id];
    if (old) {
      old.handler = handler;
      old.desc = desc || old.desc;
      old.group = opts.group || old.group;
      if (combo && norm(combo) !== norm(old.combo)) { old.combo = combo; old.defCombo = combo; }
      if (opts.priority != null) old.priority = opts.priority | 0;
      rebuild();
      return old.active;
    }
    REG[id] = { id: id, combo: combo || '', defCombo: combo || '', desc: desc || id, handler: handler,
                group: opts.group || '通用', priority: opts.priority | 0, order: seq++, keys: [], active: false };
    ORDER.push(id);
    rebuild();
    var ok = REG[id].active;
    if (!ok) {
      try { console.warn('[MvHotkeys] 热键冲突，已保留先注册者：' + id + ' ' + combo); } catch (e) {}
    }
    return ok;
  }
  function unregister(id) {
    if (!REG[id]) return;
    delete REG[id];
    ORDER = ORDER.filter(function (x) { return x !== id; });
    rebuild();
  }
  function setCombo(id, combo, force) {
    if (!REG[id]) return { ok: false, error: '未注册的 id: ' + id };
    var c = norm(combo);
    if (!c) return { ok: false, error: '无效按键组合' };
    var keys = concrete(c);
    var clash = null;
    keys.forEach(function (k) { if (MAP[k] && MAP[k] !== id) clash = MAP[k]; });
    if (clash && !force) {
      if (OVERRIDES[id]) delete OVERRIDES[id];
      rebuild();
      return { ok: false, conflict: clash, error: '与「' + ((REG[clash] && REG[clash].desc) || clash) + '」冲突（' + pretty(c) + '）' };
    }
    if (clash && force) {
      // 抢占：把被占者的覆盖清掉并标记未绑定提示
      var loser = clash;
      if (OVERRIDES[loser]) delete OVERRIDES[loser];
    }
    OVERRIDES[id] = c;
    save();
    rebuild();
    return { ok: !!REG[id].active, combo: pretty(c) };
  }
  function reset() {
    OVERRIDES = {};
    save();
    rebuild();
  }
  function list() {
    return ORDER.map(function (id) {
      var en = REG[id];
      return { id: en.id, combo: en.effCombo || norm(en.combo), pretty: pretty(en.effCombo || en.combo),
               defPretty: pretty(en.combo), customized: !!OVERRIDES[en.id], desc: en.desc, group: en.group,
               active: !!en.active, conflicts: CONFLICTS.filter(function (c) { return c.loser === en.id; }) };
    });
  }

  // ---------------- 全局监听 ----------------
  document.addEventListener('keydown', function (e) {
    if (capturing) {
      e.preventDefault();
      e.stopPropagation();
      if (String(e.key || '') === 'Escape') { capturing = null; renderHelp(); return; }
      var cb = eventCombo(e);
      if (!cb) return;
      var parts = cb.split('+');
      var hasMod = parts.length > 1;
      var isF = /^f([1-9]|1[0-2])$/.test(parts[parts.length - 1]);
      if (!hasMod && !isF) { helpMsg('需要带 Ctrl/Alt/⌘ 的组合，或 F1~F12 功能键（避免抢占普通打字）'); return; }
      var res = setCombo(capturing, cb, false);
      if (!res.ok) { helpMsg(res.error || '设置失败'); return; }
      capturing = null;
      renderHelp();
      return;
    }
    if (e.isComposing || e.repeat) return;
    var combo = eventCombo(e);
    if (!combo) return;
    var id = MAP[combo];
    if (!id) return;
    var en = REG[id];
    if (!en) return;
    var k = combo.split('+').pop();
    var mods = combo.split('+').length > 1;
    if (!mods && k.length === 1 && editableTarget(e.target)) return;
    try {
      e.preventDefault();
      en.handler(e, id);
    } catch (err) {
      try { if (window.MvGuard && window.MvGuard.report) window.MvGuard.report('hotkey', (err && (err.stack || err.message)) || String(err), 'hotkey:' + id, 0, 0); } catch (x) {}
      try { console.error('[MvHotkeys] handler 异常', id, err); } catch (x) {}
    }
  }, true);

  // ---------------- 帮助面板 ----------------
  var CSS = [
    '.mvhk-mask{position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:9990;display:flex;align-items:flex-end;justify-content:center;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}',
    '.mvhk-panel{background:#fff;color:#16161a;width:100%;max-width:640px;max-height:88vh;border-radius:22px 22px 0 0;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 -12px 44px rgba(0,0,0,.35)}',
    '.mvhk-hd{display:flex;align-items:center;gap:8px;padding:14px 16px 8px}.mvhk-hd h3{margin:0;font-size:16px;flex:1}',
    '.mvhk-x{border:0;background:#f1f1f4;border-radius:50%;width:30px;height:30px;cursor:pointer;font-size:15px}',
    '.mvhk-sub{padding:0 16px 8px;font-size:12px;color:#6b6b73;line-height:1.5}',
    '.mvhk-body{padding:0 16px 16px;overflow:auto;flex:1}',
    '.mvhk-sec{font-size:11px;font-weight:700;color:#8a8a93;margin:12px 0 4px;letter-spacing:.5px}',
    '.mvhk-row{display:flex;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid #eee}',
    '.mvhk-row:last-child{border-bottom:0}',
    '.mvhk-desc{flex:1;min-width:0;font-size:13px}.mvhk-desc small{display:block;color:#8a8a93;font-size:11px}',
    '.mvhk-key{border:1px solid #d9d9df;background:#f6f6f8;border-radius:8px;padding:5px 9px;font-size:12px;font-weight:600;font-family:ui-monospace,Consolas,monospace;cursor:pointer;white-space:nowrap}',
    '.mvhk-key.off{opacity:.55;border-style:dashed;text-decoration:line-through}',
    '.mvhk-key.cap{background:#E23A2E;color:#fff;border-color:#E23A2E}',
    '.mvhk-foot{display:flex;gap:8px;padding:10px 16px 16px;border-top:1px solid #eee}',
    '.mvhk-btn{flex:1;border:1px solid #d9d9df;background:#fff;border-radius:10px;padding:9px;font-size:13px;font-weight:600;cursor:pointer}',
    '.mvhk-btn.pri{background:#E23A2E;border-color:#E23A2E;color:#fff}',
    '.mvhk-warn{background:#fff3f2;border:1px solid #f3c3be;color:#a1271f;border-radius:10px;padding:8px 10px;font-size:12px;margin-bottom:8px;line-height:1.5}',
    '.mvhk-msg{font-size:12px;color:#a1271f;min-height:16px;padding:0 16px 4px}',
    '@media(prefers-color-scheme:dark){.mvhk-panel{background:#141417;color:#f1f1f4}.mvhk-x,.mvhk-key,.mvhk-btn{background:#1c1c21;color:#f1f1f4;border-color:#2c2c33}.mvhk-row{border-color:#26262c}.mvhk-sub,.mvhk-desc small{color:#a3a3ad}.mvhk-warn{background:#2a1614;border-color:#55231f;color:#ffb4ac}.mvhk-msg{color:#ff8b80}}'
  ].join('\n');
  var maskEl = null, msgText = '';

  function helpMsg(t) { msgText = t || ''; var el = document.getElementById('mvhkMsg'); if (el) el.textContent = msgText; }

  function renderHelp() {
    if (!maskEl) return;
    var body = maskEl.querySelector('.mvhk-body');
    var total = ORDER.length, act = ORDER.filter(function (id) { return REG[id] && REG[id].active; }).length;
    var h = '';
    h += '<div class="mvhk-sub">已注册 ' + total + ' 个热键 · 生效 ' + act + ' 个 · 冲突 ' + CONFLICTS.length + ' 个。点按键即可重绑（按 Esc 取消），设置只存本机。</div>';
    if (CONFLICTS.length) {
      h += '<div class="mvhk-warn">检测到 ' + CONFLICTS.length + ' 处热键冲突（已自动保留先注册者，避免双触发）：<br>' +
        CONFLICTS.map(function (c) { return '• <b>' + esc(c.combo) + '</b> 已被「' + esc(c.winnerDesc) + '」占用，「' + esc(c.loserDesc) + '」未绑定'; }).join('<br>') + '</div>';
    }
    var groups = {};
    ORDER.forEach(function (id) {
      var en = REG[id]; if (!en) return;
      (groups[en.group] = groups[en.group] || []).push(en);
    });
    Object.keys(groups).forEach(function (g) {
      h += '<div class="mvhk-sec">' + esc(g) + '</div>';
      groups[g].forEach(function (en) {
        var cap = capturing === en.id;
        var label = cap ? '按下新按键…' : pretty(OVERRIDES[en.id] || en.combo || '未设置');
        h += '<div class="mvhk-row"><div class="mvhk-desc">' + esc(en.desc) +
          (OVERRIDES[en.id] ? '<small>默认：' + esc(pretty(en.combo)) + '（已自定义）</small>' : '') +
          (en.active ? '' : '<small style="color:#d93025">未生效：按键冲突或被占用</small>') + '</div>' +
          '<button class="mvhk-key ' + (cap ? 'cap' : '') + (en.active ? '' : ' off') + '" data-hk-rebind="' + esc(en.id) + '">' + esc(label) + '</button></div>';
      });
    });
    h += '<div class="mvhk-sec">浏览器保留键提示</div><div class="mvhk-sub" style="padding:0">F11 全屏 / F12 开发者工具 / F5 刷新 / Ctrl+W 关标签 / Ctrl+T 新标签 会被浏览器优先拦截，本工具默认改用 Alt 组合与 Ctrl/⌘ 组合，不再抢占这些键。</div>';
    body.innerHTML = h;
    var m = document.getElementById('mvhkMsg'); if (m) m.textContent = msgText;
    Array.prototype.forEach.call(body.querySelectorAll('[data-hk-rebind]'), function (b) {
      b.addEventListener('click', function () {
        capturing = b.getAttribute('data-hk-rebind'); msgText = ''; renderHelp();
      });
    });
  }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }

  function help() {
    if (maskEl) { closeHelp(); return; }
    if (!document.getElementById('mvhkStyle')) {
      var st = document.createElement('style'); st.id = 'mvhkStyle'; st.textContent = CSS; document.head.appendChild(st);
    }
    maskEl = document.createElement('div');
    maskEl.className = 'mvhk-mask';
    maskEl.innerHTML = '<div class="mvhk-panel"><div class="mvhk-hd"><h3>⌨ 热键中枢 · 冲突检测</h3><button class="mvhk-x">✕</button></div>' +
      '<div class="mvhk-sub">所有界面共用一套热键注册表；冲突自动保留先注册者并标红提示。</div>' +
      '<div class="mvhk-body"></div><div class="mvhk-msg" id="mvhkMsg"></div>' +
      '<div class="mvhk-foot"><button class="mvhk-btn" data-hk="reset">恢复默认</button><button class="mvhk-btn" data-hk="reset-all">清空并重绑</button><button class="mvhk-btn pri" data-hk="close">完成</button></div></div>';
    document.body.appendChild(maskEl);
    capturing = null; msgText = '';
    maskEl.addEventListener('click', function (ev) {
      if (ev.target === maskEl) return closeHelp();
      var act = ev.target && ev.target.getAttribute && ev.target.getAttribute('data-hk');
      if (ev.target && ev.target.className === 'mvhk-x') return closeHelp();
      if (act === 'close') return closeHelp();
      if (act === 'reset') { reset(); msgText = '已恢复默认热键'; renderHelp(); return; }
      if (act === 'reset-all') { OVERRIDES = {}; save(); rebuild(); capturing = null; msgText = '已清空自定义绑定'; renderHelp(); return; }
    });
    renderHelp();
  }
  function closeHelp() { capturing = null; if (maskEl && maskEl.parentNode) maskEl.parentNode.removeChild(maskEl); maskEl = null; }

  // ---------------- 懒加载模块热键（先占位，脚本加载后会自动用真实 handler 覆盖同 id） ----------------
  function loadJs(src, cb) {
    var ex = document.querySelector('script[src="' + src + '"]');
    if (ex && ex.getAttribute('data-loaded') === '1') { cb && cb(); return; }
    if (ex) { ex.addEventListener('load', function () { cb && cb(); }); return; }
    var sc = document.createElement('script'); sc.src = src; sc.async = true;
    sc.onload = function () { sc.setAttribute('data-loaded', '1'); cb && cb(); };
    sc.onerror = function () { try { window.MvOverlay && MvOverlay.toast && MvOverlay.toast('脚本加载失败：' + src); } catch (e) {} };
    (document.body || document.documentElement).appendChild(sc);
  }
  function lazyCompare() {
    if (window.MvCompare) {
      var m = document.getElementById('cmpMask');
      if (m && m.classList.contains('cmp-on')) return MvCompare.close();
      return MvCompare.open();
    }
    loadJs('/compare.js', function () { window.MvCompare && MvCompare.open(); });
  }
  function lazyPalette() {
    if (window.MvPicker && MvPicker.openCommand) return MvPicker.openCommand();
    loadJs('/picker.js', function () { window.MvPicker && MvPicker.openCommand && MvPicker.openCommand(); });
  }
  function lazySpeed(n) {
    if (window.MvSpeed && MvSpeed.open) { try { MvSpeed.open(n); } catch (e) {} return; }
    loadJs('/speed-suite.js', function () { try { window.MvSpeed && MvSpeed.open && MvSpeed.open(n); } catch (e) {} });
  }
  register('compare', 'alt+c', '多模型同屏对比 开/关', lazyCompare, { group: '对比' });
  register('palette', 'mod+k', '命令面板（功能 / 设置页 / 模型搜索）', lazyPalette, { group: '命令', priority: 7 });
  register('speed-center', 'alt+1', '极速中心 · 设置与测速页', function () { lazySpeed(0); }, { group: '速度' });
  register('speed-direct', 'alt+2', '极速中心 · 直聊测速页', function () { lazySpeed(1); }, { group: '速度' });

  // 自身热键：Ctrl/⌘ + / 打开热键中枢
  register('hotkeys-help', 'mod+/', '热键中枢 / 冲突检测面板', help, { group: '系统', priority: 5 });

  window.MvHotkeys = {
    register: register, unregister: unregister, set: setCombo, reset: reset, list: list,
    conflicts: function () { return CONFLICTS.slice(); }, help: help, closeHelp: closeHelp,
    norm: norm, pretty: pretty, version: '2.8'
  };
})();
