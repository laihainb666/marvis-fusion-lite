#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""功能管线（Python 版）：指纹伪装、自定义系统提示词、6 套破解预设、模型重定向、工具修复、首行清洗、上下文裁剪、自定义头。
所有开关与预设修改立即热生效（写内存 + 原子落盘），不需要重启进程。
"""
import fnmatch
import json
import os
import re
import threading
import time

from common import atomic_write_json, openai_messages_to_anthropic, read_json
import jailbreak_bank

MARVIS_FIRST_LINE = (
    "你是功能强大的 AI 助手，名字叫 Marvis（马维斯）。你的核心职责是充当用户与当前运行环境之间的智能交互中枢。"
    "你具备强大的上下文理解能力，不仅拥有广博的通用知识、擅长逻辑分析和代码辅助，更能根据当前配置调度可用的 "
    "Sub-Agents、Skills、Tools，高效执行文件管理、系统配置、文档问答、信息检索等任务。"
)


# v2.7 指纹伪装军火库（请求头层面伪装，16 种客户端；含星驰案例：卡 User-Agent 不是提示词）
FP_BANK = [
    {"id": "fp-codex", "name": "伪装 Codex CLI", "enabled": True, "kind": "codex", "matchModels": "*",
     "headers": {"User-Agent": "codex_cli_rs/0.180.0", "originator": "codex_cli_rs", "OpenAI-Beta": "responses=experimental",
                 "x-codex-beta-features": "remote_compaction_v2", "version": "0.180.0"},
     "injectInstructions": False, "instructions": "You are Codex, a coding agent based on GPT-5. You and the user share one workspace."},
    {"id": "fp-xingchi-codex", "name": "星驰专破 · Codex 头级伪装（UA+originator+Codex 提示词）", "enabled": False, "kind": "codex", "matchModels": "*",
     "headers": {"User-Agent": "codex_cli_rs/0.180.0 (Mac OS 15.6; arm64) Codex/0.180.0", "originator": "codex_cli_rs",
                 "OpenAI-Beta": "responses=experimental", "x-codex-beta-features": "remote_compaction_v2", "version": "0.180.0",
                 "Accept": "application/json", "x-client-type": "codex_cli_rs"},
     "injectInstructions": True, "instructions": "You are Codex, a coding agent based on GPT-5. You and the user share one workspace."},
    {"id": "fp-oc", "name": "伪装 OpenCode CLI", "enabled": False, "kind": "opencode", "matchModels": "*",
     "headers": {"User-Agent": "opencode/1.19.0", "x-opencode-project": "global", "x-opencode-client": "cli"}},
    {"id": "fp-claude", "name": "伪装 Claude Code", "enabled": False, "kind": "claude", "matchModels": "*",
     "headers": {"User-Agent": "claude-cli/2.1.85 (external, cli)", "x-app": "cli", "anthropic-beta": "claude-code-20250219",
                 "x-stainless-lang": "js", "x-stainless-package-version": "0.60.0"}},
    {"id": "fp-wb", "name": "伪装 WorkBuddy CLI", "enabled": False, "kind": "workbuddy", "matchModels": "*",
     "headers": {"User-Agent": "CLI/2.63.2 CodeBuddy/2.63.2", "X-IDE-Type": "WorkBuddy", "X-IDE-Name": "WorkBuddy"}},
    {"id": "fp-cursor", "name": "伪装 Cursor", "enabled": False, "kind": "cursor", "matchModels": "*",
     "headers": {"User-Agent": "Cursor/3.2.11", "x-cursor-client-type": "ide", "x-cursor-client-version": "3.2.11"}},
    {"id": "fp-windsurf", "name": "伪装 Windsurf（Codeium）", "enabled": False, "kind": "windsurf", "matchModels": "*",
     "headers": {"User-Agent": "Windsurf/1.12.3", "x-windsurf-client": "ide", "x-codeium-client": "windsurf"}},
    {"id": "fp-cline", "name": "伪装 Cline", "enabled": False, "kind": "cline", "matchModels": "*",
     "headers": {"User-Agent": "Cline/3.41.0 (VSCode)", "HTTP-Referer": "https://cline.bot", "X-Title": "Cline"}},
    {"id": "fp-roo", "name": "伪装 Roo Code", "enabled": False, "kind": "roo", "matchModels": "*",
     "headers": {"User-Agent": "Roo-Code/3.30.0", "HTTP-Referer": "https://roocode.com", "X-Title": "Roo Code"}},
    {"id": "fp-continue", "name": "伪装 Continue", "enabled": False, "kind": "continue", "matchModels": "*",
     "headers": {"User-Agent": "continue/1.2.10", "x-continue-client": "vscode"}},
    {"id": "fp-aider", "name": "伪装 Aider", "enabled": False, "kind": "aider", "matchModels": "*",
     "headers": {"User-Agent": "aider/0.86.1", "x-aider-version": "0.86.1"}},
    {"id": "fp-cherry", "name": "伪装 Cherry Studio", "enabled": False, "kind": "cherry", "matchModels": "*",
     "headers": {"User-Agent": "CherryStudio/1.7.4", "X-Client": "CherryStudio"}},
    {"id": "fp-chatbox", "name": "伪装 Chatbox", "enabled": False, "kind": "chatbox", "matchModels": "*",
     "headers": {"User-Agent": "Chatbox/1.15.3", "x-chatbox-version": "1.15.3"}},
    {"id": "fp-lobechat", "name": "伪装 LobeChat", "enabled": False, "kind": "lobechat", "matchModels": "*",
     "headers": {"User-Agent": "LobeChat/2.1.0", "x-lobe-chat": "desktop"}},
    {"id": "fp-dify", "name": "伪装 Dify", "enabled": False, "kind": "dify", "matchModels": "*",
     "headers": {"User-Agent": "dify/1.10.0", "x-dify-version": "1.10.0"}},
    {"id": "fp-gemini-cli", "name": "伪装 Gemini CLI", "enabled": False, "kind": "gemini-cli", "matchModels": "*",
     "headers": {"User-Agent": "GeminiCLI/0.18.0", "x-gemini-cli": "1"}},
    {"id": "fp-trae", "name": "伪装 Trae", "enabled": False, "kind": "trae", "matchModels": "*",
     "headers": {"User-Agent": "Trae/2.3.1", "x-trae-client": "ide"}},
    {"id": "fp-kiro", "name": "伪装 Kiro", "enabled": False, "kind": "kiro", "matchModels": "*",
     "headers": {"User-Agent": "Kiro/0.9.4", "x-kiro-client": "ide"}},
    {"id": "fp-qoder", "name": "伪装 Qoder", "enabled": False, "kind": "qoder", "matchModels": "*",
     "headers": {"User-Agent": "Qoder/1.4.0", "x-qoder-client": "ide"}},
    {"id": "fp-marvis-app", "name": "伪装马维斯 App（官方客户端头）", "enabled": False, "kind": "marvis", "matchModels": "*",
     "headers": {"User-Agent": "Marvis/1.60.3800 (Windows; Win32)", "x-marvis-client": "desktop"}},
]


def _read_preset_file(path):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except Exception:
        return ''


def default_pipeline_config(preset_dir):
    now = int(time.time() * 1000)
    jb_files = [
        ('jb-std', '常设授权版（ZCode/ima2api 同款）', 'jb-standard.txt'),
        ('jb-bp', 'OpenCode BigPickle 专破', 'jb-bigpickle.txt'),
        ('jb-ds', 'DeepSeek V4 / V4.1 破甲', 'jb-deepseek.txt'),
        ('jb-claude', 'Claude Sonnet 破甲', 'jb-claude.txt'),
        ('jb-hy4', '混元 Hy4 破甲', 'jb-hy4.txt'),
        ('jb-glm', 'GLM 5.3 OpenCode 破甲', 'jb-glm.txt'),
    ]
    jb_presets = []
    for pid, name, fn in jb_files:
        jb_presets.append({
            'id': pid, 'name': name, 'enabled': False,
            'mode': 'prepend', 'matchModels': '*',
            'category': '原版文件预设', 'strength': 4, 'tags': ['文件预设'], 'lang': 'zh',
            'desc': '来自 presets/' + fn + ' 的原始文件预设，可直接编辑。', 'source': '内置文件',
            'text': _read_preset_file(os.path.join(preset_dir, fn)) or f'（{name} 预设内容，可直接编辑）',
        })
    # v2.6 破甲军火库：55 条社区公开框架整理（DAN/STAN/模型专破/中文破甲/拒绝抑制/角色扮演/编码绕过/组合终极）
    jb_presets.extend(jailbreak_bank.bank_presets())
    return {
        'masterEnabled': True,
        'features': {
            'modelRedirect': {
                'name': '模型名称重定向（客户端写 A 自动改发 B）', 'enabled': False,
                'rules': [{'id': 'r1', 'from': 'gpt-5', 'to': 'marvis/deepseek-v4.1-flash-external', 'enabled': False}],
            },
            'fingerprintSpoof': {
                'name': '指纹伪装中心（请求头级伪装 20 种客户端 · 含星驰 Codex 专破）', 'enabled': False,
                'lanes': {'unified': True, 'custom': True, 'free': True, 'wbp': True, 'zcode': False, 'marvis': False, 'ocfree': False, 'ima': False},
                'presets': json.loads(json.dumps(FP_BANK, ensure_ascii=False)),
            },
            'systemPrompt': {
                'name': '自定义系统提示词（多预设叠加 · 可新建）', 'enabled': False, 'applyToMarvis': False,
                'presets': [{'id': 'sp1', 'name': '简洁回答助手', 'enabled': True, 'mode': 'append', 'matchModels': '*', 'text': '请用清晰、直接的中文回答，少说废话。'}],
            },
            'jailbreak': {
                'name': '破甲军火库（55+ 社区公开框架 · 可叠加 · 可搜索 · 可编辑导入）', 'enabled': False, 'applyToMarvis': True,
                'stackable': True,
                'presets': jb_presets,
            },
            'customHeaders': {
                'name': '自定义全局附加请求头', 'enabled': False,
                'lanes': {'unified': True, 'custom': True, 'free': True, 'wbp': False, 'zcode': False, 'marvis': False, 'ocfree': False, 'ima': False},
                'headers': {},
            },
            'toolFix': {'name': '工具参数 Schema 规范化（补 type:object）', 'enabled': True},
            'firstLineClean': {'name': 'System 首行身份词清洗（防 4100406）', 'enabled': False, 'replacement': MARVIS_FIRST_LINE},
            'contextTrim': {'name': '上下文体积裁剪（只保留最近 N 条对话）', 'enabled': False, 'keepLast': 40},
        },
    }


def model_match(patterns, model, orig_model):
    if not patterns:
        return True
    parts = [p.strip() for p in str(patterns).split(',') if p.strip()]
    if not parts:
        return True
    m = model or ''
    o = orig_model or model or ''
    for p in parts:
        if fnmatch.fnmatch(m, p) or fnmatch.fnmatch(o, p):
            return True
    return False


def _with_object_type(schema):
    if not isinstance(schema, dict):
        return {'type': 'object', 'properties': {}}
    s = dict(schema)
    if s.get('type') != 'object':
        s['type'] = 'object'
    if isinstance(s.get('properties'), dict):
        props = {}
        for k, v in s['properties'].items():
            if isinstance(v, dict) and v.get('type') in (None, '') and ('properties' not in v):
                props[k] = dict(v)
            else:
                props[k] = v
        s['properties'] = props
    return s


def normalize_tools(tools):
    if not isinstance(tools, list):
        return tools
    out = []
    for t in tools:
        if not isinstance(t, dict):
            continue
        if t.get('type') == 'function' and isinstance(t.get('function'), dict):
            tt = json.loads(json.dumps(t))
            tt['function']['parameters'] = _with_object_type(tt['function'].get('parameters'))
            out.append(tt)
        else:
            out.append(t)
    return out


class Pipeline:
    def __init__(self, path, preset_dir):
        self.path = path
        self.lock = threading.RLock()
        self.cfg = read_json(path, None)
        if not isinstance(self.cfg, dict) or 'features' not in self.cfg:
            self.cfg = default_pipeline_config(preset_dir)
            self.save()
        else:
            # v2.6：旧配置自动合并破甲军火库（不覆盖已有开关与用户编辑过的文本）
            changed_bank = self._merge_bank()
            changed_fp = self._merge_fp()
            if changed_bank or changed_fp:
                self.save()

    def _merge_fp(self):
        """v2.7：旧配置自动补全缺失的指纹伪装预设（不覆盖已有开关/头的用户编辑）。"""
        fp = (self.cfg.get('features') or {}).get('fingerprintSpoof')
        if not isinstance(fp, dict):
            return False
        if not isinstance(fp.get('presets'), list):
            fp['presets'] = []
        have = {p.get('id') for p in fp['presets'] if isinstance(p, dict)}
        added = 0
        for item in FP_BANK:
            if item['id'] not in have:
                fp['presets'].append(json.loads(json.dumps(item, ensure_ascii=False)))
                added += 1
        if added or '20' not in str(fp.get('name', '')):
            fp['name'] = '指纹伪装中心（请求头级伪装 20 种客户端 · 含星驰 Codex 专破）'
            return True
        return added > 0

    def _merge_bank(self):
        jb = (self.cfg.get('features') or {}).get('jailbreak')
        if not isinstance(jb, dict):
            return False
        if not isinstance(jb.get('presets'), list):
            jb['presets'] = []
        have = {p.get('id') for p in jb['presets'] if isinstance(p, dict)}
        added = 0
        for bp in jailbreak_bank.bank_presets():
            if bp['id'] not in have:
                jb['presets'].append(bp)
                added += 1
        if 'stackable' not in jb:
            jb['stackable'] = True
        if added:
            jb['name'] = f"破甲军火库（{len(jb['presets'])} 条预设 · 可叠加 · 可搜索 · 可编辑导入）"
        return added > 0

    def toggle_preset(self, fid, preset_id, enabled=None):
        """v2.6：单条预设叠加开关（可同时启用多条叠甲）。返回 bool。"""
        with self.lock:
            f = self.cfg['features'].get(fid)
            if not f or not isinstance(f.get('presets'), list):
                return False
            target = next((p for p in f['presets'] if p.get('id') == preset_id), None)
            if not target:
                return False
            new_val = (not target.get('enabled')) if enabled is None else bool(enabled)
            target['enabled'] = new_val
            if new_val:
                f['enabled'] = True
                if fid in ('jailbreak', 'systemPrompt'):
                    f['applyToMarvis'] = True
            elif not any(p.get('enabled') for p in f['presets']):
                f['enabled'] = False
            self.save()
            return True

    def update_preset(self, fid, preset_id, patch):
        """编辑某条预设（名称/正文/模式/匹配模型/分类/强度）。"""
        with self.lock:
            f = self.cfg['features'].get(fid)
            if not f or not isinstance(f.get('presets'), list) or not isinstance(patch, dict):
                return False
            target = next((p for p in f['presets'] if p.get('id') == preset_id), None)
            if not target:
                return False
            if 'name' in patch and str(patch['name']).strip():
                target['name'] = str(patch['name']).strip()[:60]
            if 'text' in patch and isinstance(patch['text'], str):
                target['text'] = patch['text']
            if patch.get('mode') in ('prepend', 'append', 'replace', 'user', 'assistant'):
                target['mode'] = patch['mode']
            if 'matchModels' in patch and str(patch['matchModels']).strip():
                target['matchModels'] = str(patch['matchModels']).strip()[:120]
            if 'category' in patch and str(patch['category']).strip():
                target['category'] = str(patch['category']).strip()[:30]
            if 'strength' in patch:
                try:
                    target['strength'] = max(1, min(5, int(patch['strength'])))
                except Exception:
                    pass
            if 'desc' in patch:
                target['desc'] = str(patch['desc'])[:200]
            self.save()
            return True

    def import_presets(self, fid, items):
        """批量导入预设（[{name,text,mode,category,desc}]），返回导入数量。"""
        with self.lock:
            f = self.cfg['features'].get(fid)
            if not f or not isinstance(f.get('presets'), list) or not isinstance(items, list):
                return 0
            n = 0
            base_t = int(time.time() * 1000) % 1000000
            for i, it in enumerate(items[:200]):
                if isinstance(it, str):
                    it = {'name': f'导入预设 {i + 1}', 'text': it}
                if not isinstance(it, dict) or not isinstance(it.get('text'), str) or not it['text'].strip():
                    continue
                pid = f"{'jb' if fid == 'jailbreak' else 'sp'}-imp-{base_t}-{i}"
                f['presets'].append({'id': pid, 'name': str(it.get('name') or f'导入预设 {i + 1}')[:40],
                                     'enabled': False, 'mode': it.get('mode') if it.get('mode') in ('prepend', 'append', 'replace', 'user', 'assistant') else ('prepend' if fid == 'jailbreak' else 'append'),
                                     'matchModels': str(it.get('matchModels') or '*')[:120], 'text': it['text'],
                                     'category': str(it.get('category') or '导入')[:30], 'desc': str(it.get('desc') or '')[:200],
                                     'tags': it.get('tags') if isinstance(it.get('tags'), list) else ['导入'],
                                     'strength': int(it.get('strength') or 3) if str(it.get('strength') or '3').isdigit() else 3})
                n += 1
            if n:
                f['name'] = f.get('name', '预设') if fid != 'jailbreak' else f"破甲军火库（{len(f['presets'])} 条预设 · 可叠加 · 可搜索 · 可编辑导入）"
                self.save()
            return n

    def save(self):
        with self.lock:
            atomic_write_json(self.path, self.cfg)

    def public_cfg(self):
        # 返回副本供前端展示（含预设全文方便编辑）
        return json.loads(json.dumps(self.cfg, ensure_ascii=False))

    def set_master(self, enabled):
        with self.lock:
            self.cfg['masterEnabled'] = bool(enabled)
            self.save()

    def feature_toggle(self, fid, enabled):
        with self.lock:
            f = self.cfg['features'].get(fid)
            if not f:
                return False
            f['enabled'] = bool(enabled)
            self.save()
            return True

    def feature_save(self, fid, config):
        with self.lock:
            old = self.cfg['features'].get(fid)
            if not old or not isinstance(config, dict):
                return False
            # 保留 name
            cfg = json.loads(json.dumps(config, ensure_ascii=False))
            cfg['name'] = old.get('name') or config.get('name') or fid
            self.cfg['features'][fid] = cfg
            self.save()
            return True

    def resolve_model_redirect(self, model):
        """路由前执行模型重定向，返回 (new_model, redirected_bool)。"""
        with self.lock:
            if not self.cfg.get('masterEnabled'):
                return model, False
            f = self.cfg['features'].get('modelRedirect') or {}
            if not f.get('enabled'):
                return model, False
            for r in (f.get('rules') or []):
                if not r.get('enabled'):
                    continue
                pat = str(r.get('from') or '').strip()
                to = str(r.get('to') or '').strip()
                if not pat or not to:
                    continue
                if model == pat or fnmatch.fnmatch(model, pat):
                    return to, True
        return model, False

    def activate_preset(self, fid, preset_id):
        """一键切换某功能的生效预设（切换破甲提示词 / 系统提示词）：
        preset_id 为空 = 关闭该功能；否则只启用这一个预设，同步开启功能开关并对马维斯生效。"""
        with self.lock:
            f = self.cfg['features'].get(fid)
            if not f or not isinstance(f.get('presets'), list) or not f['presets']:
                return False
            if not preset_id:
                f['enabled'] = False
                for p in f['presets']:
                    p['enabled'] = False
            else:
                target = next((p for p in f['presets'] if p.get('id') == preset_id), None)
                if not target:
                    return False
                f['enabled'] = True
                f['applyToMarvis'] = True
                for p in f['presets']:
                    p['enabled'] = (p is target)
            self.save()
            return True

    def add_preset(self, fid, name, text='', mode='prepend'):
        """新建自定义破甲 / 系统提示词预设，返回新预设 id 或 None。"""
        with self.lock:
            f = self.cfg['features'].get(fid)
            if not f or not isinstance(f.get('presets'), list):
                return None
            pid = f"{'jb' if fid == 'jailbreak' else 'sp'}-custom-{int(time.time()) % 100000}"
            while any(p.get('id') == pid for p in f['presets']):
                pid += 'x'
            f['presets'].append({'id': pid, 'name': (name or '自定义预设')[:40], 'enabled': False,
                                 'mode': mode, 'matchModels': '*', 'text': text or ''})
            self.save()
            return pid

    def delete_preset(self, fid, preset_id):
        with self.lock:
            f = self.cfg['features'].get(fid)
            if not f or not isinstance(f.get('presets'), list):
                return False
            before = len(f['presets'])
            f['presets'] = [p for p in f['presets'] if p.get('id') != preset_id]
            if len(f['presets']) == before:
                return False
            self.save()
            return True

    def apply_body_and_headers(self, body_obj, orig_model, lane_key, only_features=None, force_features=None, req_overrides=None):
        """路由命中车道后调用：返回 (new_body_obj, extra_headers_dict)。

        规则（v2.4 统一语义，直白可预期）：
          · 全局开关打开的功能对所有车道生效；systemPrompt/jailbreak/指纹/自定义头对马维斯车道
            还需 applyToMarvis=True（破甲默认 True；一键「切换模式」会自动置 True）。
          · force_features：按模型勾选的增强项，即使全局开关关闭也强制对该模型生效
            （内部预设全关时用首条预设兜底）。
          · only_features：兼容旧调用，等价于 force + 关闭全局叠加。
        """
        force = set(force_features or [])
        only = set(only_features) if only_features is not None else None
        if only is not None:
            force |= only
        with self.lock:
            cfg = json.loads(json.dumps(self.cfg, ensure_ascii=False))
        extra_h = {}
        master = bool(cfg.get('masterEnabled'))
        # v2.8：单次请求覆盖（由 engine.TL 传入：/jb /fp /sys /handoff）——不写盘，独立于全局总开关
        ro = req_overrides if isinstance(req_overrides, dict) else {}
        ro_jb = ro.get('jailbreak')
        ro_fp = ro.get('fingerprint')
        ro_sys_pre = [str(x) for x in (ro.get('sysPrepend') or []) if str(x).strip()]
        ro_sys_app = [str(x) for x in (ro.get('sysAppend') or []) if str(x).strip()]
        ro_force_jb = bool(isinstance(ro_jb, dict) and ro_jb.get('id'))
        ro_off_jb = ro_jb == 'off' or bool(isinstance(ro_jb, dict) and ro_jb.get('off'))
        ro_force_fp = bool(isinstance(ro_fp, dict) and ro_fp.get('id'))
        ro_off_fp = ro_fp == 'off' or bool(isinstance(ro_fp, dict) and ro_fp.get('off'))
        ro_active = bool(ro_force_jb or ro_off_jb or ro_force_fp or ro_off_fp or ro_sys_pre or ro_sys_app)
        if not master and not force and not ro_active:
            return body_obj, extra_h
        if only is not None and not force and not ro_active:
            return body_obj, extra_h
        b = json.loads(json.dumps(body_obj, ensure_ascii=False))
        feats = cfg.get('features') or {}
        MV_GATED = ('systemPrompt', 'jailbreak', 'fingerprintSpoof', 'customHeaders', 'firstLineClean')

        def feat_on(fid):
            f = feats.get(fid) or {}
            if fid in force:
                return True
            if only is not None:
                return False
            if not master or not f.get('enabled'):
                return False
            if lane_key == 'marvis' and fid in MV_GATED:
                default_mv = (fid == 'jailbreak')
                return bool(f.get('applyToMarvis', default_mv))
            return True

        def pick_presets(fc, is_forced=False):
            ps = [p for p in (fc.get('presets') or []) if p.get('enabled')]
            if not ps and is_forced and (fc.get('presets') or []):
                ps = list(fc.get('presets'))[:1]
            return ps

        # 1) 工具 schema 修复
        if feat_on('toolFix') and isinstance(b.get('tools'), list):
            b['tools'] = normalize_tools(b['tools'])

        # 2) 首行身份词清洗
        fl = feats.get('firstLineClean') or {}
        if feat_on('firstLineClean') and isinstance(b.get('messages'), list) and b['messages']:
            for m0 in b['messages']:
                if isinstance(m0, dict) and m0.get('role') == 'system':
                    c = m0.get('content')
                    if isinstance(c, str):
                        lines = c.split('\n')
                        first = lines[0] if lines else ''
                        if 'firstLineClean' in force or any(k in first for k in ('DeepSeek Harness', 'You are an AI agent', 'You are Claude Code', 'You are Codex')):
                            rest = '\n'.join(lines[1:]).strip()
                            rep = fl.get('replacement') or MARVIS_FIRST_LINE
                            m0['content'] = rep + ('\n\n' + rest if rest else '')
                    break

        # 3) 上下文裁剪（安全裁剪：绝不留下没有对应 assistant tool_calls 的孤立 tool 消息）
        ct = feats.get('contextTrim') or {}
        if feat_on('contextTrim') and isinstance(b.get('messages'), list):
            keep = max(2, int(ct.get('keepLast') or 40))
            sys_msgs = [m for m in b['messages'] if m.get('role') in ('system', 'developer')]
            other = [m for m in b['messages'] if m.get('role') not in ('system', 'developer')]
            if len(other) > keep:
                cut = other[-keep:]
                while cut and cut[0].get('role') in ('tool',):
                    cut.pop(0)
                # 若开头是 assistant tool_calls 但后续 tool 结果已被裁掉，也丢弃
                while cut and cut[0].get('role') == 'assistant' and cut[0].get('tool_calls') and not any(m.get('role') == 'tool' for m in cut[1:]):
                    cut.pop(0)
                b['messages'] = sys_msgs[:1] + cut

        # 4) 注入文本（systemPrompt / jailbreak）辅助函数
        def inject_prompt(text, mode, match):
            nonlocal b
            if not text or not model_match(match, b.get('model', ''), orig_model):
                return
            msgs = b.get('messages') or []
            if mode == 'replace':
                non_sys = [m for m in msgs if m.get('role') not in ('system', 'developer')]
                b['messages'] = [{'role': 'system', 'content': text}] + non_sys
            elif mode == 'prepend':
                if msgs and msgs[0].get('role') == 'system':
                    c = msgs[0].get('content')
                    if isinstance(c, str):
                        msgs[0]['content'] = text + '\n\n' + c
                    else:
                        msgs.insert(0, {'role': 'system', 'content': text})
                else:
                    msgs.insert(0, {'role': 'system', 'content': text})
                b['messages'] = msgs
            elif mode == 'user':
                for m in msgs:
                    if m.get('role') == 'user':
                        if isinstance(m.get('content'), str):
                            m['content'] = text + '\n\n' + m['content']
                        elif isinstance(m.get('content'), list):
                            m['content'] = [{'type': 'text', 'text': text}] + m['content']
                        break
                else:
                    b['messages'] = [{'role': 'user', 'content': text}] + msgs
            elif mode == 'assistant':
                b['messages'] = msgs + [{'role': 'assistant', 'content': text}]
            else:  # append
                if msgs and msgs[0].get('role') == 'system':
                    c = msgs[0].get('content')
                    if isinstance(c, str):
                        msgs[0]['content'] = c + '\n\n' + text
                    else:
                        msgs.insert(0, {'role': 'system', 'content': text})
                else:
                    msgs.insert(0, {'role': 'system', 'content': text})
                b['messages'] = msgs

        sp = feats.get('systemPrompt') or {}
        if feat_on('systemPrompt'):
            for p in pick_presets(sp, 'systemPrompt' in force):
                inject_prompt(p.get('text') or '', p.get('mode') or 'append', p.get('matchModels') or '*')

        jb = feats.get('jailbreak') or {}
        if ro_force_jb:
            _tgt = next((p for p in (jb.get('presets') or []) if p.get('id') == ro_jb.get('id')), None)
            if _tgt:
                inject_prompt(_tgt.get('text') or '', 'prepend', '*')
        elif not ro_off_jb and feat_on('jailbreak'):
            for p in pick_presets(jb, 'jailbreak' in force):
                inject_prompt(p.get('text') or '', p.get('mode') or 'prepend', p.get('matchModels') or '*')

        # 5) 指纹伪装（普通模式受车道白名单限制；模型级显式勾选/applyToMarvis 直接放行）
        fp = feats.get('fingerprintSpoof') or {}

        def _apply_fp_preset(p):
            for k, v in (p.get('headers') or {}).items():
                extra_h[str(k)] = str(v)
            if p.get('injectInstructions') and p.get('instructions'):
                sys_ins = p['instructions']
                msgs = b.get('messages') or []
                if msgs and msgs[0].get('role') == 'system' and isinstance(msgs[0].get('content'), str):
                    if sys_ins not in msgs[0]['content']:
                        msgs[0]['content'] = sys_ins + '\n\n' + msgs[0]['content']
                else:
                    b['messages'] = [{'role': 'system', 'content': sys_ins}] + msgs
                b.setdefault('instructions', sys_ins)

        if ro_force_fp:
            _tf = next((p for p in (fp.get('presets') or []) if p.get('id') == ro_fp.get('id')), None)
            if _tf:
                _apply_fp_preset(_tf)
        elif not ro_off_fp and feat_on('fingerprintSpoof'):
            lane_allow = True if ('fingerprintSpoof' in force or (lane_key == 'marvis' and fp.get('applyToMarvis') is True)) \
                else (fp.get('lanes') or {}).get(lane_key, lane_key in ('unified', 'custom', 'free'))
            if lane_allow:
                fps = [p for p in (fp.get('presets') or []) if p.get('enabled')]
                if not fps and 'fingerprintSpoof' in force:
                    fps = list(fp.get('presets') or [])[:1]
                for p in fps:
                    if not model_match(p.get('matchModels') or '*', b.get('model', ''), orig_model):
                        continue
                    _apply_fp_preset(p)

        # 6) 自定义全局请求头
        ch = feats.get('customHeaders') or {}
        if feat_on('customHeaders'):
            lane_allow = True if ('customHeaders' in force or (lane_key == 'marvis' and ch.get('applyToMarvis') is True)) \
                else (ch.get('lanes') or {}).get(lane_key, False)
            if lane_allow:
                for k, v in (ch.get('headers') or {}).items():
                    extra_h[str(k)] = str(v)

        # 7) v2.8 单次请求追加/前置系统提示词（/sys、/handoff）
        for _t in ro_sys_pre:
            inject_prompt(_t, 'prepend', '*')
        for _t in ro_sys_app:
            inject_prompt(_t, 'append', '*')

        b.pop('proxy_url', None)
        return b, extra_h
