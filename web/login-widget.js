/* 共享马维斯登录组件（4 套 UI 通用）：自动扫码免粘贴 + 兜底粘贴 + 免扫码电脑同步 */
(function(){
  if (window.MvLogin) return;
  const css = `
#mvLwMask{position:fixed;inset:0;z-index:99990;background:rgba(10,10,14,.56);display:none;align-items:flex-end;justify-content:center;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
#mvLwMask.lw-open{display:flex}
#mvLwBox{width:100%;max-width:560px;max-height:94vh;background:var(--lw-bg,#FCFCFD);color:var(--lw-fg,#161618);border-radius:24px 24px 0 0;display:flex;flex-direction:column;box-shadow:0 -8px 40px rgba(0,0,0,.28);overflow:hidden;border:1px solid rgba(128,128,128,.18)}
@media(min-width:640px){#mvLwMask{align-items:center}#mvLwBox{border-radius:24px;max-height:90vh}}
#mvLwBox *{box-sizing:border-box}
.lw-head{display:flex;align-items:center;justify-content:space-between;padding:16px 20px 10px;gap:10px}
.lw-title{font-size:19px;font-weight:700;line-height:1.3}
.lw-sub{font-size:12px;color:var(--lw-muted,#6E6E76);margin-top:2px}
.lw-x{width:34px;height:34px;border-radius:50%;border:0;background:rgba(128,128,128,.14);color:var(--lw-fg,#161618);font-size:18px;cursor:pointer;line-height:1}
.lw-body{padding:4px 20px 28px;overflow:auto}
.lw-tabs{display:flex;gap:8px;margin-bottom:14px;flex-wrap:wrap}
.lw-chip{border:1px solid rgba(128,128,128,.28);background:transparent;color:var(--lw-fg,#161618);height:36px;padding:0 14px;border-radius:11px;font-size:13px;font-weight:600;cursor:pointer}
.lw-chip.on{background:var(--lw-red,#E23A2E);border-color:var(--lw-red,#E23A2E);color:#fff}
.lw-chip.soft{background:var(--lw-red-bg,#FDECE9);border-color:transparent;color:var(--lw-red,#E23A2E)}
.lw-qr-card{background:var(--lw-card,#FFFFFF);border:1px solid rgba(128,128,128,.2);border-radius:18px;padding:18px 14px 14px;text-align:center}
.lw-qr-holder{width:228px;height:228px;margin:8px auto;background:#fff;border-radius:14px;display:flex;align-items:center;justify-content:center;overflow:hidden;padding:8px}
.lw-qr-holder img,.lw-qr-holder svg{width:212px;height:212px;display:block}
.lw-status{display:inline-flex;align-items:center;gap:7px;padding:6px 12px;border-radius:999px;font-size:12px;font-weight:600;background:rgba(34,160,107,.12);color:#178A58;margin-top:6px;text-align:left}
.lw-status.dot-wait{background:rgba(224,162,46,.15);color:#B57A00}
.lw-status.dot-scan{background:rgba(226,58,46,.12);color:#E23A2E;animation:lwPulse 1.1s infinite}
.lw-status.dot-err{background:rgba(186,26,26,.12);color:#BA1A1A}
@keyframes lwPulse{0%,100%{opacity:1}50%{opacity:.55}}
.lw-msg{font-size:13px;margin-top:10px;line-height:1.5;color:var(--lw-fg,#161618);font-weight:500}
.lw-row{display:flex;gap:8px;margin-top:10px}
.lw-btn{flex:1;height:44px;border-radius:13px;border:0;background:var(--lw-red,#E23A2E);color:#fff;font-size:14px;font-weight:600;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;text-decoration:none;padding:0 12px}
.lw-btn.lw-out{background:transparent;border:1px solid rgba(128,128,128,.32);color:var(--lw-fg,#161618)}
.lw-btn.sm{height:36px;font-size:12px;border-radius:10px}
.lw-hint{font-size:12px;color:var(--lw-muted,#6E6E76);line-height:1.7;margin:12px 2px;background:rgba(128,128,128,.08);border-radius:12px;padding:10px 12px}
.lw-lbl{font-size:12px;font-weight:600;display:block;margin:12px 0 6px;color:var(--lw-muted,#6E6E76)}
.lw-input{width:100%;border:1px solid rgba(128,128,128,.3);border-radius:12px;padding:10px 12px;font-size:13px;background:transparent;color:var(--lw-fg,#161618);outline:none;font-family:inherit}
textarea.lw-input{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;resize:vertical;min-height:66px}
.lw-input:focus{border-color:var(--lw-red,#E23A2E)}
.lw-err{color:#D92D20;font-size:12px;margin-top:8px;word-break:break-all}
.lw-busy{font-size:12px;color:var(--lw-muted,#6E6E76);margin-top:6px}
.lw-sec{margin-top:14px;border-top:1px solid rgba(128,128,128,.16);padding-top:10px}
.lw-sec-h{font-size:13px;font-weight:600;cursor:pointer;padding:4px 0;color:var(--lw-red,#E23A2E)}
.lw-grid3{display:grid;grid-template-columns:1.3fr .7fr 1.2fr;gap:6px}
.lw-ok{color:#178A58;font-size:12px;margin-top:6px;font-weight:600}
`;
  const style = document.createElement('style');
  style.textContent = css;
  document.head.appendChild(style);

  const html = `
<div id="mvLwMask">
  <div id="mvLwBox" role="dialog" aria-label="登录马维斯">
    <div class="lw-head">
      <div>
        <div class="lw-title">登录马维斯 · 内置授权页</div>
        <div class="lw-sub">独立设备标识 guid，不挤掉电脑客户端 · 账号仅存本机</div>
      </div>
      <button class="lw-x" id="lwCloseBtn" title="关闭">✕</button>
    </div>
    <div class="lw-body">
      <div class="lw-tabs">
        <button class="lw-chip on" id="lwTabQC">QQ 一键扫码</button>
        <button class="lw-chip" id="lwTabWX">微信一键扫码</button>
        <button class="lw-chip soft" id="lwTabPc">免扫码：从电脑拉号</button>
      </div>

      <div id="lwScanPane">
        <div class="lw-qr-card">
          <div style="font-size:13px;font-weight:700" id="lwQrTitle">QQ 登录二维码</div>
          <div class="lw-qr-holder" id="lwQrHolder"><div style="font-size:12px;color:#666;padding:10px">正在生成二维码…</div></div>
          <div><span class="lw-status dot-wait" id="lwStatusPill">● 初始化中</span></div>
          <div class="lw-msg" id="lwMsg">正在向服务器请求二维码…</div>
          <div class="lw-err" id="lwQrErr"></div>
        </div>
        <div class="lw-row">
          <button class="lw-btn lw-out sm" id="lwRefreshQrBtn">刷新二维码</button>
          <a class="lw-btn lw-out sm" id="lwOpenAuthA" href="#" target="_blank" rel="noopener" style="flex:1.4">本机浏览器打开授权页</a>
          <button class="lw-btn lw-out sm" id="lwCopyUrlBtn">复制链接</button>
        </div>
        <div class="lw-hint" id="lwGuideHint">
          <b>现在真的只需扫码 + 点确认：</b><br>
          ① 打开手机 <b>QQ / 微信「扫一扫」</b> 扫上方二维码（也可点「本机浏览器打开授权页」在本机完成授权）。<br>
          ② 在手机上点 <b>「同意登录 / 确认登录」</b>。<br>
          ③ 网关后台会自动收到确认信号并换票入库，<b>弹窗自动关闭、账号自动出现</b>，全程不用复制粘贴。<br>
          <span style="opacity:.85">如果个别机型腾讯跳转受限，用下面粘贴框兜底即可（粘贴即自动提交）。</span>
        </div>

        <label class="lw-lbl">兜底粘贴：回调完整网址 / code / Cookie</label>
        <textarea class="lw-input" id="lwCbInput" placeholder="支持粘贴：①「鱼登录」App 复制的 JSON 凭证 ②含 code= 的回调网址 ③accesstoken=...; openid=... Cookie ④36位设备指纹 qimei36（粘贴即自动提交）"></textarea>
        <div class="lw-row">
          <button class="lw-btn" id="lwSubmitCbBtn">完成登录</button>
          <button class="lw-btn lw-out" id="lwClipReadBtn" style="flex:1.25">一键读剪贴板</button>
        </div>
        <div class="lw-busy" id="lwBusyTxt"></div>
        <div class="lw-err" id="lwLoginErr"></div>
      </div>

      <div id="lwPcPane" style="display:none">
        <div class="lw-hint" style="margin-top:0">
          <b>电脑开着？那就连码都不用扫：</b><br>
          1. 电脑上双击包里的「启动电脑账号同步服务.cmd」（默认端口 18940、口令 mv-sync-2026）。<br>
          2. 手机与电脑连同一个 Wi-Fi，填电脑局域网 IP（电脑 cmd 运行 ipconfig 可查）。<br>
          3. 点下方拉取，马维斯 / WorkBuddy / IMA / ZCode 账号与渠道 Key 一次性合并进来（保护手机已有新 token）。
        </div>
        <label class="lw-lbl">电脑局域网 IP</label>
        <input class="lw-input" id="lwPcHost" placeholder="例如 192.168.1.100">
        <div class="lw-grid3" style="margin-top:6px">
          <div style="grid-column:span 1"><input class="lw-input" id="lwPcPort" value="18940" placeholder="端口"></div>
          <div style="grid-column:span 2"><input class="lw-input" id="lwPcToken" value="mv-sync-2026" placeholder="同步口令"></div>
        </div>
        <div class="lw-row">
          <button class="lw-btn" id="lwPcPullBtn">一键拉取电脑全部账号</button>
        </div>
        <div class="lw-busy" id="lwPcBusy"></div>
        <div class="lw-err" id="lwPcErr"></div>
        <div class="lw-ok" id="lwPcOk"></div>
      </div>

      <div class="lw-sec">
        <div class="lw-sec-h" id="lwTokToggle">高级：手动导入已有 Token / 查看完整图文指南 ›</div>
        <div id="lwTokBody" style="display:none">
          <input class="lw-input" id="lwMOpenid" placeholder="openid" style="margin-top:8px">
          <input class="lw-input" id="lwMAccess" placeholder="access_token" style="margin-top:6px">
          <input class="lw-input" id="lwMRefresh" placeholder="refresh_token（可留空）" style="margin-top:6px">
          <div class="lw-row">
            <button class="lw-btn lw-out sm" id="lwImportTokBtn">导入 Token</button>
            <a class="lw-btn lw-out sm" href="/guide.html" target="_blank" style="text-decoration:none">完整使用指南</a>
          </div>
          <div class="lw-err" id="lwTokErr"></div>
        </div>
      </div>
    </div>
  </div>
</div>`;
  document.body.insertAdjacentHTML('beforeend', html);

  const $ = id => document.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let TYPE = 'QC', SESS = null, POLL_TIMER = null, LAST_QV = -1, LOGIN_BUSY = false, LAST_SUB = '';
  let PC_SAVED = false;

  function apiKey(){
    return window.__API_KEY__ || window.API_KEY || (window.ST && window.ST.apiKey) || '';
  }
  async function req(path, method, body){
    const h = {'X-Requested-With': 'fusion-web'};
    if (apiKey()) h['Authorization'] = 'Bearer ' + apiKey();
    if (body !== undefined) { h['Content-Type'] = 'application/json'; body = JSON.stringify(body); }
    const r = await fetch(path, {method: method || 'GET', headers: h, body});
    return r.json();
  }
  function toast(s){
    if (typeof window.toast === 'function') { window.toast(s, 3600); return; }
    const t = document.createElement('div');
    t.style.cssText = 'position:fixed;left:50%;bottom:40px;transform:translateX(-50%);background:#19191c;color:#fff;padding:11px 20px;border-radius:14px;font-size:13px;z-index:99999;max-width:88vw;text-align:center;box-shadow:0 4px 20px rgba(0,0,0,.25)';
    t.textContent = s; document.body.appendChild(t);
    setTimeout(() => t.remove(), 3600);
  }

  function renderQr(s){
    const holder = $('lwQrHolder');
    if (!s.qrValue) return;
    if (s.qrType === 'png' && s.qrValue.startsWith('data:image')) {
      holder.innerHTML = '<img alt="QQ扫码登录二维码" src="' + s.qrValue + '">';
    } else {
      holder.innerHTML = '';
      if (window.qrcode) {
        try {
          const qr = window.qrcode(0, 'M');
          qr.addData(s.qrValue); qr.make();
          holder.innerHTML = qr.createSvgTag(4, 0);
        } catch (e) {
          try { const qr = window.qrcode(0, 'M'); qr.addData(s.qrValue); qr.make(); holder.innerHTML = qr.createSvgTag(4); }
          catch (e2) { holder.innerHTML = '<div style="font-size:11px;color:#333;word-break:break-all;padding:6px">' + esc(s.qrValue) + '</div>'; }
        }
      } else {
        holder.innerHTML = '<div style="font-size:11px;color:#333;word-break:break-all;padding:6px">' + esc(s.qrValue) + '</div>';
      }
    }
    LAST_QV = s.qrVersion || 0;
  }

  function updateStatusUI(s){
    const pill = $('lwStatusPill');
    let cls = 'lw-status dot-wait', label = '● 等待扫码';
    const st = s.status;
    if (st === 'waiting' || st === 'starting') { cls = 'lw-status dot-wait'; label = '● 等待扫码'; }
    else if (st === 'scanned') { cls = 'lw-status dot-scan'; label = '● 已扫码，待手机确认'; }
    else if (st === 'exchanging') { cls = 'lw-status dot-scan'; label = '● 正在自动换票…'; }
    else if (st === 'success') { cls = 'lw-status'; label = '✔ 登录成功'; }
    else if (st === 'need_paste') { cls = 'lw-status dot-err'; label = '▲ 请用下方粘贴兜底'; }
    else if (st === 'expired') { cls = 'lw-status dot-err'; label = '● 二维码已过期'; }
    else if (st === 'fallback') { cls = 'lw-status dot-wait'; label = '● 链接授权模式'; }
    pill.className = cls;
    pill.textContent = label;
    $('lwMsg').textContent = s.message || '';
    $('lwQrErr').textContent = '';
    if (s.qrVersion && s.qrVersion !== LAST_QV) renderQr(s);
    if (s.fallbackAuthUrl) $('lwOpenAuthA').href = s.fallbackAuthUrl;
  }

  async function poll(){
    if (!SESS || LOGIN_BUSY || !$('mvLwMask').classList.contains('lw-open')) return;
    try {
      const s = await req('/api/marvis/qr/auto_status?id=' + encodeURIComponent(SESS.sessionId));
      if (!s.ok || !SESS) return;
      updateStatusUI(s);
      if (s.status === 'success' && s.account) {
        clearInterval(POLL_TIMER); POLL_TIMER = null;
        const acc = s.account;
        toast('扫码登录成功！账号 ' + (acc.openidMasked || '') + ' 已加入');
        await afterLoginSuccess(acc);
      } else if (s.status === 'expired' && s.auto) {
        // 再试一次无感刷新（后台多数情况已自动刷新）
        await req('/api/marvis/qr/auto_start', 'POST', {type: TYPE}).then(r => {
          if (r.ok) { SESS = Object.assign(SESS, r); updateStatusUI(r); renderQr(r); }
        }).catch(() => {});
      }
    } catch (e) { /* 轮询瞬时网络抖动忽略 */ }
  }

  async function afterLoginSuccess(acc){
    try { window.dispatchEvent(new CustomEvent('mv-account-added', {detail: acc})); } catch (e) {}
    if (typeof window.refreshAll === 'function') {
      try { await window.refreshAll(true); } catch (e) {}
    }
    if (typeof window.loadState === 'function') { try { window.loadState(); } catch (e) {} }
    setTimeout(() => close(), 900);
  }

  async function start(type){
    TYPE = (type === 'WX') ? 'WX' : 'QC';
    clearInterval(POLL_TIMER);
    SESS = null; LAST_SUB = ''; LAST_QV = -1; LOGIN_BUSY = false;
    $('lwTabQC').classList.toggle('on', TYPE === 'QC');
    $('lwTabWX').classList.toggle('on', TYPE === 'WX');
    $('lwTabPc').classList.remove('on');
    $('lwScanPane').style.display = '';
    $('lwPcPane').style.display = 'none';
    $('lwLoginErr').textContent = ''; $('lwBusyTxt').textContent = '';
    $('lwQrTitle').textContent = (TYPE === 'WX' ? '微信' : 'QQ') + ' 登录二维码（扫码后手机点确认即可）';
    $('lwMsg').textContent = '正在申请官方二维码…';
    try {
      const r = await req('/api/marvis/qr/auto_start', 'POST', {type: TYPE});
      if (!r.ok) throw new Error(r.error || '生成二维码失败');
      SESS = r;
      if (r.qrType === 'png') { renderQr(r); } else { renderQr(r); }
      updateStatusUI(r);
      if (r.status !== 'fallback') POLL_TIMER = setInterval(poll, 1800);
    } catch (e) {
      $('lwQrErr').textContent = '生成二维码失败：' + e.message + '（仍可用下方粘贴授权或从电脑拉号）';
      $('lwStatusPill').className = 'lw-status dot-err';
      $('lwStatusPill').textContent = '连接失败';
    }
  }

  function open(type){
    $('mvLwMask').classList.add('lw-open');
    start(type || 'QC');
  }
  function close(){
    clearInterval(POLL_TIMER); POLL_TIMER = null; SESS = null;
    $('mvLwMask').classList.remove('lw-open');
  }

  function looksReady(v){
    return /^[0-9a-fA-F]{36}$/.test(v) || /[?&]code=([A-Za-z0-9_-]{4,})/.test(v)
      || /^[A-Za-z0-9_-]{10,}$/.test(v)
      || ((/accesstoken=/i.test(v) || /access_token=/i.test(v)) && /openid=/i.test(v))
      || (v.startsWith('{') && /access_token|accessToken/.test(v));
  }

  async function completeLogin(auto){
    if (LOGIN_BUSY) return;
    const inp = $('lwCbInput').value.trim();
    if (!inp) { if (!auto) toast('请先粘贴回调网址或 Cookie'); return; }
    if (!SESS) {
      // 未生成会话时用一次性 guid 换票
      const guid = Array.from(crypto.getRandomValues(new Uint8Array(16))).map(b => b.toString(16).padStart(2, '0')).join('');
      SESS = {sessionId: '', guid: guid, type: TYPE};
    }
    LAST_SUB = inp; LOGIN_BUSY = true;
    $('lwLoginErr').textContent = '';
    $('lwBusyTxt').textContent = '正在用本次独立 guid 换取登录态…';
    try {
      const r = await req('/api/marvis/login/complete', 'POST', {
        sessionId: SESS.sessionId || undefined, guid: SESS.guid, loginType: SESS.type || TYPE, input: inp
      });
      LOGIN_BUSY = false;
      if (r.ok && r.qimeiOnly) {
        LOGIN_BUSY = false; $('lwBusyTxt').textContent = ''; $('lwCbInput').value = ''; LAST_SUB = '';
        toast(r.message || '设备指纹已绑定');
        return;
      }
      if (r.ok && r.account) {
        $('lwBusyTxt').textContent = ''; $('lwCbInput').value = '';
        clearInterval(POLL_TIMER); POLL_TIMER = null;
        toast('登录成功！账号 ' + (r.account.openidMasked || '') + ' 已加入');
        await afterLoginSuccess(r.account);
      } else {
        $('lwBusyTxt').textContent = '';
        $('lwLoginErr').textContent = '登录失败：' + (r.error || '未获取到登录态');
      }
    } catch (e) {
      LOGIN_BUSY = false; $('lwBusyTxt').textContent = '';
      $('lwLoginErr').textContent = '请求异常：' + e.message;
    }
  }

  let cbDeb = null;
  $('lwCbInput').addEventListener('input', () => {
    const v = $('lwCbInput').value.trim();
    if (!v || LOGIN_BUSY || v === LAST_SUB || !looksReady(v)) return;
    clearTimeout(cbDeb);
    cbDeb = setTimeout(() => {
      const now = $('lwCbInput').value.trim();
      if (now === v && !LOGIN_BUSY) completeLogin(true);
    }, 650);
  });

  $('lwSubmitCbBtn').onclick = () => completeLogin(false);
  $('lwClipReadBtn').onclick = async () => {
    try {
      if (!navigator.clipboard || !navigator.clipboard.readText) throw new Error('浏览器不支持直接读剪贴板，请长按输入框粘贴');
      const t = (await navigator.clipboard.readText() || '').trim();
      if (!t) { toast('剪贴板是空的'); return; }
      $('lwCbInput').value = t;
      if (looksReady(t)) completeLogin(true);
      else toast('已填入剪贴板内容，若含完整网址请点击「完成登录」');
    } catch (e) { toast('读取剪贴板需浏览器授权：请长按输入框手动粘贴'); }
  };
  $('lwRefreshQrBtn').onclick = () => start(TYPE);
  $('lwCopyUrlBtn').onclick = () => {
    if (!SESS || !SESS.fallbackAuthUrl) return;
    const u = SESS.fallbackAuthUrl;
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(u).then(() => toast('授权链接已复制'), () => {});
    toast('授权链接已复制（或长按链接手动复制）');
  };
  $('lwTabQC').onclick = () => start('QC');
  $('lwTabWX').onclick = () => start('WX');
  $('lwTabPc').onclick = () => {
    $('lwScanPane').style.display = 'none'; $('lwPcPane').style.display = '';
    $('lwTabQC').classList.remove('on'); $('lwTabWX').classList.remove('on'); $('lwTabPc').classList.add('on');
    clearInterval(POLL_TIMER); POLL_TIMER = null;
  };
  $('lwCloseBtn').onclick = close;
  $('mvLwMask').addEventListener('click', e => { if (e.target.id === 'mvLwMask') close(); });

  $('lwPcPullBtn').onclick = async () => {
    const host = $('lwPcHost').value.trim();
    if (!host) { $('lwPcErr').textContent = '请填电脑局域网 IP'; return; }
    $('lwPcErr').textContent = ''; $('lwPcOk').textContent = '';
    $('lwPcBusy').textContent = '正在连接电脑同步服务…';
    try {
      const r = await req('/api/accounts/pull_pc', 'POST', {
        host, port: parseInt($('lwPcPort').value || '18940', 10),
        token: $('lwPcToken').value.trim() || 'mv-sync-2026'
      });
      $('lwPcBusy').textContent = '';
      if (r.ok) {
        const rp = r.report || {};
        $('lwPcOk').textContent = '拉取成功：马维斯 +' + ((rp.marvis || {}).imported || 0) + '，WorkBuddy +' + ((rp.wbp || {}).added || 0) + '，IMA +' + ((rp.ima || {}).added || 0) + '，ZCode +' + ((rp.zcode || {}).added || 0) + '，渠道 Key 更新 ' + (rp.channelsUpdated || 0);
        toast('电脑账号同步完成！');
        await afterLoginSuccess(null);
      } else {
        $('lwPcErr').textContent = r.error || '连接电脑失败';
      }
    } catch (e) { $('lwPcBusy').textContent = ''; $('lwPcErr').textContent = '网络异常：' + e.message; }
  };

  $('lwTokToggle').onclick = () => {
    const b = $('lwTokBody');
    const open = b.style.display === 'none';
    b.style.display = open ? '' : 'none';
  };
  $('lwImportTokBtn').onclick = async () => {
    const oid = $('lwMOpenid').value.trim(), at = $('lwMAccess').value.trim(), rt = $('lwMRefresh').value.trim();
    if (!oid || !at) { $('lwTokErr').textContent = 'openid 与 access_token 必填'; return; }
    const r = await req('/api/accounts/import', 'POST', {target: 'marvis', data: [{openid: oid, accessToken: at, refreshToken: rt}]});
    if (r.ok) { toast('Token 已导入'); close(); if (window.refreshAll) window.refreshAll(true); }
    else $('lwTokErr').textContent = r.error || '导入失败';
  };

  window.MvLogin = {open, close, start};
  window.openAutoLogin = open;
  // 覆盖宿主页面原有 startLogin（若存在），统一走升级后的自动扫码登录
  window.startLogin = function(type){ open(type || 'QC'); };
  window.startMvLogin = function(type){ open(type || 'QC'); };
})();
