/* 多 UI 切换器 + 内置完整指南查看器（4 套界面通用） */
(function(){
  if (window.MvUI) return;
  const SKINS = [
    {key:'marvis', name:'Marvis 原版红', tag:'官方复刻 · 4 Tab', desc:'对齐手机 Marvis-Gateway：品牌红 #E23A2E、浅红状态大卡、底部 对话/反代/日志/设置。'},
    {key:'classic', name:'经典控制台', tag:'之前做过的 v2.0 界面', desc:'多 Tab 全功能管理台：实时启动进度、账号继承、模型分组、功能开关、渠道管理一页搞定。'},
    {key:'braun', name:'博朗工业仪表', tag:'全新设计 A · Rams 极简器械', desc:'Dieter Rams 工业设计语言：暖灰纸面 #F5F4F0、信号橙圆点、直角细线分区、仪表读数与物理拨杆。'},
    {key:'terminal', name:'琥珀数据终端', tag:'全新设计 B · 高密度终端', desc:'交易终端美学：近黑底 + 琥珀金 #FFA02F、全等宽字、顶部滚动状态带、多窗格数据表与指令快捷键栏。'}
  ];
  function curSkin(){
    if (window.__CURRENT_UI__) return window.__CURRENT_UI__;
    const m = location.pathname.match(/\/ui\/([^/.]+)/);
    if (m) return m[1];
    return localStorage.getItem('fusion_ui_skin') || 'marvis';
  }
  const css = `
#mvUiMask,#mvGuideMask{position:fixed;inset:0;z-index:100000;background:rgba(10,10,14,.55);display:none;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
#mvUiMask.mv-open{display:flex;align-items:flex-end;justify-content:center}
#mvGuideMask.mv-open{display:flex;align-items:stretch;justify-content:center}
.mv-udlg{background:#FCFCFD;color:#161618;width:100%;max-width:560px;max-height:88vh;border-radius:24px 24px 0 0;padding:20px 18px 26px;overflow:auto;box-shadow:0 -8px 40px rgba(0,0,0,.3)}
@media(min-width:640px){#mvUiMask.mv-open{align-items:center}.mv-udlg{border-radius:24px}}
.mv-urow{display:flex;gap:12px;align-items:center;padding:12px;border:1.5px solid #E3E3E7;border-radius:16px;margin-top:10px;cursor:pointer;background:#fff;transition:border-color .15s}
.mv-urow.cur{border-color:#E23A2E;background:#FFF6F4}
.mv-thumb{width:76px;height:60px;border-radius:8px;flex:0 0 auto;overflow:hidden;position:relative;border:1px solid rgba(0,0,0,.08)}
.mv-btn{border:0;border-radius:10px;padding:7px 12px;font-size:12px;font-weight:600;cursor:pointer;background:#E23A2E;color:#fff;white-space:nowrap}
.mv-btn.ghost{background:#F1F1F4;color:#222}
.mv-gbar{background:#fff;color:#161618;border-bottom:1px solid #E5E5EA;padding:10px 14px;display:flex;align-items:center;gap:8px;flex:none}
.mv-gframe{flex:1;width:100%;max-width:900px;border:0;background:#fff;height:calc(100vh - 60px)}
#mvClassicStrip{position:sticky;top:0;z-index:80;background:#111827;color:#F9FAFB;display:flex;align-items:center;gap:6px;padding:6px 10px;font-size:11px;font-family:-apple-system,BlinkMacSystemFont,sans-serif;flex-wrap:nowrap;white-space:nowrap;overflow:hidden}
#mvClassicStrip button{background:#2B3648;color:#fff;border:0;border-radius:7px;padding:4px 9px;font-size:11px;cursor:pointer}
`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

  function thumbHtml(k){
    if (k === 'marvis') return '<div class="mv-thumb" style="background:#FCFCFD;padding:5px"><div style="background:#FDECE9;border-radius:4px;height:24px;padding:3px"><div style="width:8px;height:8px;background:#E23A2E;border-radius:50%"></div></div><div style="height:6px;background:#eee;margin-top:4px;border-radius:2px"></div><div style="position:absolute;bottom:3px;left:5px;right:5px;display:flex;gap:3px"><div style="flex:1;height:5px;background:#FDECE9"></div><div style="flex:1;height:5px;background:#FDECE9"></div><div style="flex:1;height:5px;background:#FDECE9"></div></div></div>';
    if (k === 'classic') return '<div class="mv-thumb" style="background:#F5F7FC;padding:5px"><div style="background:linear-gradient(135deg,#2563EB,#4F46E5);height:16px;border-radius:3px"></div><div style="display:flex;gap:3px;margin-top:4px"><div style="flex:1;background:#fff;height:30px;border-radius:3px"></div><div style="flex:1;background:#fff;height:30px;border-radius:3px"></div></div></div>';
    if (k === 'braun') return '<div class="mv-thumb" style="background:#F5F4F0;padding:6px;border-color:#A8A8A8"><div style="display:flex;align-items:center;gap:4px"><div style="width:9px;height:9px;background:#E96A26;border-radius:50%"></div><div style="height:3px;width:34px;background:#191919"></div></div><div style="border-top:1px solid #191919;margin-top:6px"></div><div style="font:700 14px monospace;color:#191919;margin-top:4px">ON</div></div>';
    return '<div class="mv-thumb" style="background:#0A0E1A;padding:5px"><div style="background:#FFA02F;color:#0A0E1A;font:bold 7px monospace;height:10px;line-height:10px;padding-left:3px">SYS:ON 527</div><div style="font:8px monospace;color:#FFA02F;line-height:11px;margin-top:2px">MV+200 OK 182ms<br>DS+200 OK 095ms<br><span style="color:#00B96B">POOL 4/4 READY</span></div></div>';
  }

  function mount(){
    document.body.insertAdjacentHTML('beforeend',
      '<div id="mvUiMask"><div class="mv-udlg">'+
      '<div style="display:flex;justify-content:space-between;align-items:center"><b style="font-size:17px">切换界面 UI（4 套任选 · 数据互通）</b><button class="mv-btn ghost" id="mvUiClose">关闭</button></div>'+
      '<div style="font-size:12px;color:#6B6B73;margin-top:4px">切换只是换皮肤与排版，账号、模型增强配置、日志、登录状态完全共享不丢失。</div>'+
      '<div id="mvUiList"></div>'+
      '<div style="font-size:11px;color:#888;margin-top:14px">设计规范来源：已安装的 Impeccable（前端设计工具集）与 Web Design Engineer 技能包（Braun / Bloomberg Terminal 配方）。</div>'+
      '</div></div>'+
      '<div id="mvGuideMask"><div style="display:flex;flex-direction:column;width:100%;max-width:920px;background:#fff;margin:0 auto;height:100%">'+
      '<div class="mv-gbar"><b style="flex:1;font-size:14px">马维斯融合网关 · 完整使用指南</b>'+
      '<button class="mv-btn ghost" onclick="window.open(\'/guide.html\',\'_blank\')">浏览器打开</button>'+
      '<button class="mv-btn" id="mvGuideClose">关闭指南</button></div>'+
      '<iframe class="mv-gframe" src="about:blank" id="mvGuideFrame" title="完整使用指南"></iframe>'+
      '</div></div>');

    document.getElementById('mvUiClose').onclick = () => document.getElementById('mvUiMask').classList.remove('mv-open');
    document.getElementById('mvGuideClose').onclick = () => {
      document.getElementById('mvGuideMask').classList.remove('mv-open');
      document.getElementById('mvGuideFrame').src = 'about:blank';
    };
    document.getElementById('mvUiMask').addEventListener('click', e => { if (e.target.id === 'mvUiMask') e.target.classList.remove('mv-open'); });

    // 经典 v2.0 UI 没有顶栏切换按钮，给它顶部注入一条精致的工具条（不遮挡底部 Tab）
    if (curSkin() === 'classic' && !document.getElementById('mvClassicStrip')) {
      const bar = document.createElement('div');
      bar.id = 'mvClassicStrip';
      bar.innerHTML = '<span style="opacity:.85;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis">当前：经典控制台 v2.0</span>' +
        '<button onclick="openUiSwitcher()" style="flex:0 0 auto">切换 UI</button>' +
        '<button onclick="openAutoLogin(\'QC\')" style="flex:0 0 auto">扫码登录</button>' +
        '<button onclick="window.MvPicker&&MvPicker.openModes()" style="flex:0 0 auto;background:#2B3648;color:#fff;border:0;border-radius:7px;padding:4px 9px;font-size:11px;cursor:pointer">模式</button>' +
        '<button class="mvs-pill" onclick="window.MvSpeed&&MvSpeed.open(0)" style="flex:0 0 auto;background:#E23A2E;color:#fff;border-color:#E23A2E">⚡ 极速面板</button>' +
        '<button onclick="openGuide()" style="flex:0 0 auto">完整指南</button>';
      document.body.insertBefore(bar, document.body.firstChild);
    }
  }

  function openUiSwitcher(){
    if (window.MvLogin) { try { window.MvLogin.close(); } catch(e){} }
    const cur = curSkin();
    const def = localStorage.getItem('fusion_ui_default') || 'marvis';
    const list = document.getElementById('mvUiList');
    list.innerHTML = SKINS.map(s => {
      const isCur = s.key === cur;
      const isDef = s.key === def;
      return '<div class="mv-urow' + (isCur ? ' cur' : '') + '" data-k="' + s.key + '">' +
        thumbHtml(s.key) +
        '<div style="flex:1;min-width:0">' +
          '<div style="font-weight:700;font-size:14px">' + s.name + (isCur ? ' <span style="color:#E23A2E;font-size:11px">（当前）</span>' : '') + (isDef ? ' <span style="font-size:10px;background:#eee;padding:1px 5px;border-radius:4px">默认</span>' : '') + '</div>' +
          '<div style="font-size:11px;color:#E23A2E;font-weight:600;margin-top:1px">' + s.tag + '</div>' +
          '<div style="font-size:11px;color:#666;margin-top:3px;line-height:1.45">' + s.desc + '</div>' +
        '</div>' +
        '<div style="display:flex;flex-direction:column;gap:6px;align-items:flex-end">' +
          (isCur ? '<button class="mv-btn ghost" data-act="def" data-k="' + s.key + '">设为默认</button>' :
            '<button class="mv-btn" data-act="go" data-k="' + s.key + '">切换</button><button class="mv-btn ghost" data-act="def" data-k="' + s.key + '">设默认</button>') +
        '</div></div>';
    }).join('');
    list.querySelectorAll('button').forEach(b => {
      b.onclick = async ev => {
        ev.stopPropagation();
        const k = b.getAttribute('data-k'), act = b.getAttribute('data-act');
        localStorage.setItem('fusion_ui_skin', k);
        if (act === 'go') { location.href = '/ui/' + k; return; }
        try {
          const h = {'Content-Type':'application/json', 'X-Requested-With':'fusion-web'};
          const ak = window.__API_KEY__ || window.API_KEY || '';
          if (ak) h['Authorization'] = 'Bearer ' + ak;
          const r = await fetch('/api/ui/pref', {method:'POST', headers:h, body:JSON.stringify({uiSkin:k})}).then(x=>x.json());
          if (r.ok) {
            localStorage.setItem('fusion_ui_default', k);
            openUiSwitcher();
            if (typeof window.toast === 'function') window.toast('已将「' + k + '」设为默认首页（下次直接打开 http://127.0.0.1:端口/ 就是它）');
          }
        } catch (e) {}
      };
    });
    // 整行也可点击切换界面（原来只有按钮能点 → 点击行没反应）
    list.querySelectorAll('.mv-urow').forEach(row => {
      row.onclick = () => {
        const k = row.getAttribute('data-k');
        if (k && k !== curSkin()) { localStorage.setItem('fusion_ui_skin', k); location.href = '/ui/' + k; }
      };
    });
    document.getElementById('mvUiMask').classList.add('mv-open');
  }

  function openGuide(){
    if (window.MvLogin) { try { window.MvLogin.close(); } catch(e){} }
    document.getElementById('mvGuideFrame').src = '/guide.html';
    document.getElementById('mvGuideMask').classList.add('mv-open');
  }

  window.MvUI = {openUiSwitcher, openGuide, skins: SKINS};
  window.openUiSwitcher = openUiSwitcher;
  window.openGuide = openGuide;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();

  // 加载共享「极速与延迟中心」组件与自绘选择器（4 套 UI 自动生效）
  (function(){
    function loadShared(){
      if (!document.querySelector('script[src="/picker.js"]')) {
        var p = document.createElement('script'); p.src = '/picker.js'; p.async = true;
        (document.body || document.documentElement).appendChild(p);
      }
      if (!document.querySelector('script[src="/speed-suite.js"]') && !window.__MV_SPEED_SUITE__) {
        var s = document.createElement('script'); s.src = '/speed-suite.js'; s.async = true;
        (document.body || document.documentElement).appendChild(s);
      }
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', loadShared);
    else loadShared();
  })();
