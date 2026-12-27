/* v2.8 前端守护（Guard）：错误边界 + 悬浮层自愈 + 离线提示条 + 客户端错误回传
 * 所有 UI 自动注入；与 overlay/hotkeys 解耦，任何一处 JS 崩溃都不影响其它功能。 */
(function () {
  if (window.__MV_GUARD__) return;
  window.__MV_GUARD__ = true;

  var BUF = [], SENT = {}, MAX = 60;
  function keyq() { return window.__API_KEY__ || window.API_KEY || ''; }
  function trim(s, n) { s = String(s == null ? '' : s); return s.length > n ? s.slice(0, n) + '…' : s; }

  function report(kind, msg, src, line, col) {
    msg = trim(msg, 400); src = trim(src, 160);
    var sig = kind + '|' + msg.slice(0, 100);
    if (SENT[sig] && Date.now() - SENT[sig] < 15000) return;
    SENT[sig] = Date.now();
    var item = { kind: kind || 'error', msg: msg, src: src || '', line: line || 0, col: col || 0, ts: Date.now() };
    BUF.push(item); if (BUF.length > MAX) BUF.shift();
    try { sessionStorage.setItem('mv_client_err', JSON.stringify(BUF.slice(-15))); } catch (e) {}
    try { console.warn('[MvGuard]', item.kind, item.msg, item.src + ':' + item.line); } catch (e) {}
    try {
      var k = keyq(); if (!k) return;
      fetch('/api/client-log?key=' + encodeURIComponent(k), {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items: [item] }), keepalive: true
      }).catch(function () {});
    } catch (e) {}
  }

  window.addEventListener('error', function (ev) {
    try {
      var t = ev && ev.target;
      if (t && t.tagName && /^(SCRIPT|LINK|IMG)$/i.test(t.tagName)) {
        report('resource', '资源加载失败：' + (t.src || t.href || ''), '', 0, 0);
        return;
      }
      var err = ev && ev.error;
      report('js', (err && (err.stack || err.message)) || (ev && ev.message) || 'unknown error',
             (ev && ev.filename) || '', (ev && ev.lineno) || 0, (ev && ev.colno) || 0);
    } catch (e) {}
  }, true);

  window.addEventListener('unhandledrejection', function (ev) {
    try {
      var r = ev && ev.reason;
      report('promise', (r && (r.stack || r.message)) || String(r || ''), '', 0, 0);
    } catch (e) {}
  });

  // ---------- 悬浮层自愈：DOM 被清空 / 被其它脚本误删时 3 秒内自动重新挂载 ----------
  var healCount = 0;
  function heal() {
    try {
      if (!document.body || document.getElementById('ovRoot')) return;
      if (window.MvOverlay && typeof window.MvOverlay.ensure === 'function') {
        window.MvOverlay.ensure();
        if (document.getElementById('ovRoot')) healCount++;
      }
    } catch (e) {}
  }
  setInterval(function () { if (!document.hidden) heal(); }, 3000);
  try {
    var mo = new MutationObserver(function () { if (document.body && !document.getElementById('ovRoot')) setTimeout(heal, 60); });
    function startMo() { try { mo.observe(document.body, { childList: true }); } catch (e) {} heal(); }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', startMo); else startMo();
  } catch (e) {}

  // ---------- 离线提示条（仅浏览器判定离线时显示；恢复自动隐藏） ----------
  function ensureNetBar() {
    if (!navigator.onLine && document.body) {
      var b = document.getElementById('mvNetBar');
      if (!b) {
        b = document.createElement('div'); b.id = 'mvNetBar';
        b.style.cssText = 'position:fixed;left:50%;top:8px;transform:translateX(-50%);z-index:9800;background:#b3261e;color:#fff;padding:6px 14px;border-radius:999px;font:600 12px/1.4 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;box-shadow:0 4px 14px rgba(0,0,0,.3);pointer-events:none';
        b.textContent = '离线：请求发不出去，恢复网络后自动消失';
        document.body.appendChild(b);
      }
    } else {
      var old = document.getElementById('mvNetBar');
      if (old && old.parentNode) old.parentNode.removeChild(old);
    }
  }
  window.addEventListener('online', function () { ensureNetBar(); try { window.MvOverlay && window.MvOverlay.heartbeat && window.MvOverlay.heartbeat(); } catch (e) {} });
  window.addEventListener('offline', ensureNetBar);
  try { if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensureNetBar); else ensureNetBar(); } catch (e) {}

  window.MvGuard = {
    report: report, errors: function () { return BUF.slice(); },
    heal: heal, healCount: function () { return healCount; }, online: function () { return !!navigator.onLine; },
    version: '2.8'
  };
})();
