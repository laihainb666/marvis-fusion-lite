# -*- coding: utf-8 -*-
"""v2.7.5 架构层 · HTTP 加速工具。

职责：
  1. ETag 计算 / If-None-Match 判定（静态资源、/v1/models 等可缓存响应）
  2. 静态资源预压缩缓存（首次读盘时同时生成 gzip 副本，之后命中直接零拷贝发送）
  3. 渲染结果缓存（皮肤 HTML 注入 Key 后的成品字节 + gzip，避免每次请求重复拼接/压缩）
  4. 缓存命中统计（/api/trace 里可见）

全部使用标准库；线程安全；内存占用有上限（超过后整表清空重建）。
"""
import gzip
import hashlib
import os
import threading
import time

GZIP_MIN_BYTES = 1024
GZIP_LEVEL = 5


def etag_of(data):
    """短 ETag（强校验），16 位十六进制。"""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return '"' + hashlib.md5(data).hexdigest()[:16] + '"'


def gz_compress(data, level=GZIP_LEVEL):
    return gzip.compress(data, compresslevel=level)


def if_none_match(header_value, etag):
    """判定 If-None-Match 是否命中（支持逗号分隔列表 / W/ 弱前缀 / *）。"""
    if not header_value or not etag:
        return False
    hv = str(header_value).strip()
    if hv == "*":
        return True
    target = etag.strip().lstrip("W/").strip('"')
    for part in hv.split(","):
        p = part.strip()
        if p.startswith("W/"):
            p = p[2:]
        if p.strip('"') == target:
            return True
    return False


class _Asset:
    __slots__ = ("raw", "etag", "gz", "mtime_ns", "size")

    def __init__(self, raw, gz, mtime_ns, size):
        self.raw = raw
        self.etag = etag_of(raw)
        self.gz = gz
        self.mtime_ns = mtime_ns
        self.size = size


class StaticCache:
    """文件 → (bytes, gzip bytes, etag) 缓存，按 mtime+size 自动失效。"""

    def __init__(self, max_entries=128):
        self._lock = threading.Lock()
        self._data = {}
        self._max = max_entries
        self.hits = 0
        self.misses = 0
        self.gz_hits = 0

    def get(self, path, compress=True, min_bytes=GZIP_MIN_BYTES):
        """返回 _Asset；文件不存在返回 None。compress=False 时 gz 为 None。"""
        try:
            st = os.stat(path)
        except OSError:
            return None
        key = os.path.abspath(path)
        mtime_ns, size = st.st_mtime_ns, st.st_size
        with self._lock:
            hit = self._data.get(key)
            if hit is not None and hit.mtime_ns == mtime_ns and hit.size == size:
                self.hits += 1
                if compress and hit.gz is not None:
                    self.gz_hits += 1
                return hit
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            return None
        gz = gz_compress(raw) if (compress and len(raw) >= min_bytes) else None
        asset = _Asset(raw, gz, mtime_ns, size)
        with self._lock:
            self.misses += 1
            if len(self._data) >= self._max:
                self._data.clear()
            self._data[key] = asset
        return asset

    def put_bytes(self, key, raw, compress=True):
        """渲染产物（如注入 Key 后的 HTML）直接入缓存，key 由调用方给出。"""
        gz = gz_compress(raw) if (compress and len(raw) >= GZIP_MIN_BYTES) else None
        asset = _Asset(raw, gz, 0, len(raw))
        with self._lock:
            if len(self._data) >= self._max:
                self._data.clear()
            self._data["mem:" + str(key)] = asset
        return asset

    def get_bytes(self, key):
        with self._lock:
            hit = self._data.get("mem:" + str(key))
            if hit is not None:
                self.hits += 1
                if hit.gz is not None:
                    self.gz_hits += 1
            return hit

    def stats(self):
        with self._lock:
            total = self.hits + self.misses
            return {
                "entries": len(self._data), "hits": self.hits, "misses": self.misses,
                "gzHits": self.gz_hits,
                "hitRate": round(self.hits / total, 3) if total else 0.0,
            }


# 全局单例：所有静态文件、渲染页面共用
STATIC = StaticCache()


def estimate_gzip_saved(data):
    """粗略估算 gzip 后节省字节（仅用于启动日志/展示）。"""
    if len(data) < GZIP_MIN_BYTES:
        return 0
    return max(0, len(data) - len(gz_compress(data)))


if __name__ == "__main__":
    a = b"x" * 5000
    e = etag_of(a)
    assert if_none_match(e, e) and if_none_match('W/' + e, e) and not if_none_match('"deadbeef"', e)
    sc = StaticCache()
    sc.put_bytes("k", a)
    h = sc.get_bytes("k")
    assert h and h.raw == a and h.gz and len(h.gz) < len(a)
    print("http_kit self-test ok", sc.stats())
