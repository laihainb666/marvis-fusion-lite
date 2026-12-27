#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号继承与自助更新：内置种子非覆盖合并、自动续期循环（马维斯/IMA/WorkBuddy）、从电脑一键拉取最新凭据。"""
import json
import os
import threading
import time
import urllib.parse

from common import http_json, read_json, atomic_write_json
from lanes import LaneError


def load_seed(seed_path):
    d = read_json(seed_path, {})
    return d if isinstance(d, dict) else {}


def merge_all(bundle, mv_core, wbp_pool, ima_pool, zc_pool, channels, overwrite=False):
    report = {'marvis': {}, 'ima': {}, 'zcode': {}, 'wbp': {}, 'channelsUpdated': 0}
    # 马维斯：非覆盖模式保护手机新 token
    mv_added = mv_skipped = 0
    for m in (bundle.get('marvis') or []):
        oid = m.get('openid')
        at = m.get('accessToken')
        if not oid or not at:
            continue
        with mv_core._lock:
            cur = next((x for x in mv_core.accounts['accounts'] if x.get('openid') == oid), None)
        need = False
        if not cur:
            need = True
        elif overwrite:
            # 只有电脑端 token 更新（或手机已失效）才在 overwrite 下替换
            need = True
        else:
            if cur.get('needsLogin') and (m.get('refreshToken') or at):
                need = True
            elif not cur.get('refreshToken') and m.get('refreshToken'):
                need = True
        if need:
            mv_core.upsert_account({
                'openid': oid, 'accessToken': at, 'refreshToken': m.get('refreshToken') or '',
                'loginType': str(m.get('loginType') or '2'), 'nickname': m.get('nickname') or '',
                'expiresAt': m.get('expiresAt') or (int(time.time() * 1000) + 30 * 86400_000),
                'guid': m.get('guid') if m.get('guid') and len(str(m.get('guid'))) == 32 else None,
            })
            mv_added += 1
        else:
            mv_skipped += 1
    report['marvis'] = {'imported': mv_added, 'skipped': mv_skipped}

    report['ima'] = ima_pool.merge(bundle.get('ima') or [], overwrite=overwrite)
    zc_items = bundle.get('zcode') or []
    report['zcode'] = zc_pool.merge_jwts(zc_items, overwrite=overwrite)
    report['wbp'] = wbp_pool.merge(bundle.get('wbp') or [], overwrite=overwrite, source='pc-pull' if overwrite else 'seed')
    # 渠道 Key 覆盖只在 overwrite=True 或渠道缺 key 时更新
    if overwrite:
        ov = bundle.get('ugKeyOverrides') or {}
        for p in channels.providers:
            k = ov.get(p.get('provider'))
            if isinstance(k, str) and k.strip():
                p['key'] = k
                p['hasKey'] = True
                report['channelsUpdated'] += 1
        extras = bundle.get('ugExtraProviders') or []
        channels.apply_seed_keys({}, extras)
        channels.save()
    return report


def pull_from_pc(host, port, token, timeout=15, proxy_url=''):
    host = (host or '').strip()
    if not host:
        raise LaneError('请填写电脑局域网 IP（如 192.168.1.100）', 400, False)
    if host.startswith('http://') or host.startswith('https://'):
        base = host.rstrip('/')
    else:
        base = f'http://{host}:{int(port or 18940)}'
    url = f'{base}/export?token=' + urllib.parse.quote(str(token or ''))
    # 直连电脑局域网 IP，不经过任何代理
    st, j, raw = http_json('GET', url, {'Accept': 'application/json'}, None, timeout=timeout, proxy_url='')
    if st == 401:
        raise LaneError('同步口令不正确（请核对电脑同步窗口里的口令）', 401, False)
    if st != 200 or not isinstance(j, dict):
        raise LaneError(f'连接电脑同步服务失败 HTTP {st}: {raw[:150].decode("utf-8", errors="replace")}（请确认电脑已双击启动「启动电脑账号同步服务.cmd」且手机与电脑在同一 Wi-Fi）', st if st >= 400 else 502, True)
    return j
