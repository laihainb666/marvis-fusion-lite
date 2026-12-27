# -*- coding: utf-8 -*-
"""pure_qimei.py — 100% 纯标准库向 snowflake.qq.com 申请 qimei36（零 httpx / 零 cryptography 依赖）。

组包与签名算法与 try2223/magpie-marvis-2api 的 qimei-*.mjs（同源 MiraiHub MIT 算法）完全等价。
AES 复用 uskey_local.py 自带的纯 Python AES-128；ChaCha20 与 RSA PKCS#1 v1.5 在本文件用纯 Python 实现。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import struct
import time
import urllib.request

from uskey_local import _expand_key, aes128_encrypt_block, aes128_decrypt_block

INNER_IV = bytes.fromhex("B8221969C27A8019D533B139ADE71BCC")
FALLBACK_INNER_KEY = bytes.fromhex("FF802003F67F55BE8B535A97B01B459D")
_DEVICE_UINT32_FIELDS = frozenset((49, 53))
_DEVICE_BYTE_FIELDS = frozenset(range(1, 58)) - {31, 49, 52, 53}
_DEVICE_FIELDS = _DEVICE_BYTE_FIELDS | _DEVICE_UINT32_FIELDS
_PRIMARY = re.compile(rb"[0-9A-Fa-f]{24}3000[0-9A-Fa-f]{8}")

_DEFAULT_PREFIX = bytes.fromhex("B435B4069B69AD11ED309651F7DBFA2D")
_CHACHA_NONCE = bytes(8) + bytes.fromhex("a3a244ef7fe5a465")
_SIG_HEADER = bytes.fromhex("4c438510")
_MASK_SUFFIX = bytes.fromhex("78563412")


# ── 纯 Python AES-128-CBC（PKCS#7）────────────────────────────────
def aes128_cbc_encrypt(data: bytes, key: bytes, iv: bytes) -> bytes:
    if len(key) != 16 or len(iv) != 16:
        raise ValueError("AES-128 key/iv 必须 16 字节")
    w = _expand_key(key)
    pad = 16 - (len(data) % 16)
    buf = data + bytes([pad]) * pad
    out = bytearray()
    prev = iv
    for off in range(0, len(buf), 16):
        blk = bytes(a ^ b for a, b in zip(buf[off:off + 16], prev))
        enc = aes128_encrypt_block(blk, w)
        out.extend(enc)
        prev = enc
    return bytes(out)


def aes128_cbc_decrypt(ct: bytes, key: bytes, iv: bytes) -> bytes:
    if len(key) != 16 or len(iv) != 16 or not ct or len(ct) % 16:
        raise ValueError("AES-CBC 参数长度非法")
    w = _expand_key(key)
    out = bytearray()
    prev = iv
    for off in range(0, len(ct), 16):
        block = ct[off:off + 16]
        dec = aes128_decrypt_block(block, w)
        out.extend(bytes(a ^ b for a, b in zip(dec, prev)))
        prev = block
    pad = out[-1]
    if not (1 <= pad <= 16) or out[-pad:] != bytes([pad]) * pad:
        raise ValueError("PKCS#7 padding 校验失败")
    return bytes(out[:-pad])


# ── 纯 Python ChaCha20（OpenSSL 16 字节 nonce 布局：8 字节计数器 + 8 字节 nonce）──
def _rotl32(v: int, n: int) -> int:
    return ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF


def _quarter(s, a, b, c, d):
    s[a] = (s[a] + s[b]) & 0xFFFFFFFF
    s[d] = _rotl32(s[d] ^ s[a], 16)
    s[c] = (s[c] + s[d]) & 0xFFFFFFFF
    s[b] = _rotl32(s[b] ^ s[c], 12)
    s[a] = (s[a] + s[b]) & 0xFFFFFFFF
    s[d] = _rotl32(s[d] ^ s[a], 8)
    s[c] = (s[c] + s[d]) & 0xFFFFFFFF
    s[b] = _rotl32(s[b] ^ s[c], 7)


def chacha20_xor(data: bytes, key: bytes, nonce16: bytes) -> bytes:
    if len(key) != 32 or len(nonce16) != 16:
        raise ValueError("ChaCha20 key 需 32 字节，OpenSSL nonce 需 16 字节")
    init = [0x61707865, 0x3320646e, 0x79622d32, 0x6b206574]
    kw = list(struct.unpack("<8I", key))
    nw = list(struct.unpack("<4I", nonce16))  # word12, word13(高32位计数器), word14, word15
    out = bytearray()
    block_counter = 0
    for off in range(0, len(data), 64):
        st = init + kw + [block_counter & 0xFFFFFFFF, nw[1], nw[2], nw[3]]
        ws = st[:]
        for _ in range(10):
            _quarter(ws, 0, 4, 8, 12)
            _quarter(ws, 1, 5, 9, 13)
            _quarter(ws, 2, 6, 10, 14)
            _quarter(ws, 3, 7, 11, 15)
            _quarter(ws, 0, 5, 10, 15)
            _quarter(ws, 1, 6, 11, 12)
            _quarter(ws, 2, 7, 8, 13)
            _quarter(ws, 3, 4, 9, 14)
        stream = struct.pack("<16I", *[((ws[i] + st[i]) & 0xFFFFFFFF) for i in range(16)])
        chunk = data[off:off + 64]
        out.extend(bytes(a ^ b for a, b in zip(chunk, stream)))
        block_counter += 1
    return bytes(out)


# ── 纯 Python RSA PKCS#1 v1.5 公钥加密（解析 SPKI PEM）─────────────────
def _der_read(data: bytes, off: int):
    tag = data[off]
    length = data[off + 1]
    pos = off + 2
    if length & 0x80:
        n = length & 0x7F
        length = int.from_bytes(data[pos:pos + n], "big")
        pos += n
    return tag, data[pos:pos + length], pos + length


def rsa_pubkey_numbers(pem: bytes) -> tuple[int, int]:
    b64 = b"".join(line.strip() for line in pem.strip().splitlines() if b"---" not in line)
    der = base64.b64decode(b64)
    _, spki, _ = _der_read(der, 0)          # SEQUENCE (SPKI)
    _, _alg, pos = _der_read(spki, 0)       # algorithm sequence
    tag, bitstr, _ = _der_read(spki, pos)   # BIT STRING (0x03)
    if tag != 0x03:
        raise ValueError("非法 RSA SPKI 公钥")
    _, seq, _ = _der_read(bitstr, 1)        # skip unused-bits byte
    _, n_bytes, p2 = _der_read(seq, 0)
    _, e_bytes, _ = _der_read(seq, p2)
    return int.from_bytes(n_bytes, "big"), int.from_bytes(e_bytes, "big")


# ── 组包 ──────────────────────────────────────────────────────────
def _append_varint(out: bytearray, value: int) -> None:
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)


def _append_bytes_field(out: bytearray, number: int, value: bytes) -> None:
    _append_varint(out, (number << 3) | 2)
    _append_varint(out, len(value))
    out.extend(value)


def encode_header(fields: dict) -> bytes:
    out = bytearray()
    for n in range(1, 14):
        v = fields[n]
        if n in (1, 3, 13):
            out.append(n << 3)
            _append_varint(out, v & 0xFFFFFFFFFFFFFFFF)
        else:
            _append_bytes_field(out, n, v)
    return bytes(out)


def encode_device_payload(fields: dict) -> bytes:
    out = bytearray()
    for n in sorted(fields):
        v = fields[n]
        if n in _DEVICE_UINT32_FIELDS:
            _append_varint(out, n << 3)
            _append_varint(out, v)
        elif v:
            cut = v.find(b"\x00")
            if cut < 0:
                cut = len(v)
            _append_bytes_field(out, n, v[:cut])
    return bytes(out)


def encode_inner_frame(header: bytes, body: bytes, version: int, key: bytes) -> bytes:
    outer = bytearray()
    _append_bytes_field(outer, 1, header)
    _append_bytes_field(outer, 2, body)
    return b"\x03" + int(version).to_bytes(4, "big") + aes128_cbc_encrypt(bytes(outer), key, INNER_IV)


def compute_signature(material: bytes, ticks_100ns: int, version: int = 0,
                      seed8: bytes = bytes(8), tail4: bytes = bytes(4), enabled: bool = True) -> bytes:
    if not material or not enabled:
        return b""
    first = hashlib.md5(material).digest()
    fraction_us = (ticks_100ns % 10000000) // 10
    chacha_key = fraction_us.to_bytes(4, "little") + bytes(28)
    transformed = chacha20_xor(first, chacha_key, _CHACHA_NONCE)
    dynamic_key = bytes((0x28, transformed[5], 0x47, 0x2B, first[4], 0x2C, 0x4C, 0x4B))
    prefix = seed8 if version else _DEFAULT_PREFIX
    second = hashlib.md5(prefix + dynamic_key).digest()
    mask = first[:4] + bytes((fraction_us >> 24, 0, 0, 0)) + transformed[1:5] + _MASK_SUFFIX
    obfuscated = bytes(second[i] ^ dynamic_key[i & 7] ^ mask[i] for i in range(16))
    header = _SIG_HEADER + first[4:5] + transformed[5:6] + fraction_us.to_bytes(4, "big") + obfuscated
    suffix = int(version).to_bytes(4, "big") + tail4
    return (header + suffix).hex().encode("ascii")


def _escape_value(v: bytes) -> bytes:
    return v.replace(b"\\", b"\\\\").replace(b'"', b'\\"').replace(b"/", b"\\/")


def _serialize_map(d: dict) -> bytes:
    return b"{" + b",".join(b'"' + k + b'":"' + _escape_value(d[k]) + b'"' for k in sorted(d)) + b"}"


def encode_packet(inner_frame: bytes, *, app_key: bytes, rsa_public_key_pem: bytes,
                  key: bytes, iv: bytes, nonce: bytes, timestamp_ms: int, ticks_100ns: int,
                  signing_cfg: dict, rsa_padding: bytes) -> bytes:
    n, e = rsa_pubkey_numbers(rsa_public_key_pem)
    encoded_key = b"\x00\x02" + rsa_padding + b"\x00" + key + iv
    enc_key = pow(int.from_bytes(encoded_key, "big"), e, n).to_bytes(256, "big")
    key_b64 = base64.b64encode(enc_key)
    params_b64 = base64.b64encode(aes128_cbc_encrypt(inner_frame, key, iv))
    nonce_ascii = nonce.hex().encode("ascii")
    material = b"1" + key_b64 + params_b64 + str(timestamp_ms).encode("ascii") + nonce_ascii
    sig = compute_signature(
        material, ticks_100ns=ticks_100ns,
        version=int(signing_cfg.get("version", 0)),
        seed8=bytes.fromhex(signing_cfg.get("seed8_hex", "0000000000000000")),
        tail4=bytes.fromhex(signing_cfg.get("tail4_hex", "00000000")),
        enabled=signing_cfg.get("enabled", True) is not False,
    )
    ext = _serialize_map({b"app_key": app_key})
    return _serialize_map({
        b"cpt": b"1", b"ext": ext, b"ky": key_b64, b"nn": nonce_ascii,
        b"pms": params_b64, b"sn": sig, b"tm": str(timestamp_ms).encode("ascii"),
    })


def _read_varint(data: bytes, off: int) -> tuple[int, int]:
    val = 0
    for i in range(10):
        b = data[off]
        off += 1
        val |= (b & 0x7F) << (i * 7)
        if b < 0x80:
            return val, off
    raise ValueError("varint 超长")


def decode_response(response_text: str, key: bytes, iv: bytes) -> str:
    env = json.loads(response_text)
    if str(env.get("code")) != "0" or not isinstance(env.get("data"), str):
        raise RuntimeError(f"QIMEI 上游返回非成功包: code={env.get('code')}")
    ct = base64.b64decode(env["data"])
    plain = aes128_cbc_decrypt(ct, key, iv)
    fields = {}
    off = 0
    while off < len(plain):
        tag, off = _read_varint(plain, off)
        num, wt = tag >> 3, tag & 7
        if wt == 0:
            _, off = _read_varint(plain, off)
            continue
        if wt == 1:
            ln = 8
        elif wt == 2:
            ln, off = _read_varint(plain, off)
        elif wt == 5:
            ln = 4
        else:
            raise ValueError("未知 wire type")
        if 1 <= num <= 4 and wt == 2:
            fields[num] = plain[off:off + ln]
        off += ln
    q = fields.get(1, b"")
    if not _PRIMARY.fullmatch(q):
        raise RuntimeError("上游返回了占位/异常 qimei（MAC 设备参数被拒），将换随机 MAC 重试")
    return q.decode("ascii").lower()


DEFAULT_CFG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qimei-default.json")


def random_mac() -> str:
    b = bytearray(secrets.token_bytes(6))
    b[0] = 0x02 | (b[0] & 0xFC)
    return bytes(b).hex()


def generate_qimei36(config: dict | None = None, mac: str | None = None, timeout: float = 12.0) -> str:
    """用随机单播 MAC 向 snowflake 申请一枚新 qimei36。纯标准库 urllib，禁环境代理。"""
    if config is None:
        with open(DEFAULT_CFG_PATH, encoding="utf-8") as f:
            config = json.load(f)
    mac_hex = (mac or random_mac()).replace(":", "").replace("-", "").lower()
    guid = hashlib.md5(("qimei-experimental-mac-v1:" + mac_hex).encode("ascii")).hexdigest().upper().encode("ascii")

    now_ns = time.time_ns()
    ts_ms = now_ns // 1_000_000
    ticks100ns = now_ns // 100

    header = {i: b"" for i in range(1, 14)}
    for k, v in (config.get("header") or {}).items():
        header[int(k)] = str(v).encode("utf-8")
    header.update({1: 1, 2: str(ts_ms).encode("ascii") + secrets.token_hex(8).encode("ascii"),
                   3: 3, 4: config["app_key"].encode("ascii"), 5: b"5.1.4.2",
                   6: config["app_version"].encode("ascii"), 8: guid, 9: b"", 13: 1})
    device = {}
    for k, v in (config.get("device") or {}).items():
        n = int(k)
        device[n] = int(v) if n in (49, 53) else str(v).encode("utf-8")
    device.update({20: mac_hex.encode("ascii"), 32: guid,
                   42: ("Synthetic Ethernet Adapter,6," + mac_hex + ";").encode("ascii")})

    key, iv, nonce = secrets.token_bytes(16), secrets.token_bytes(16), secrets.token_bytes(8)
    ps = bytes(secrets.randbelow(255) + 1 for _ in range(221))
    inner_key = bytes.fromhex(config["inner_key_hex"]) if config.get("inner_key_hex") else FALLBACK_INNER_KEY

    inner = encode_inner_frame(encode_header(header), encode_device_payload(device),
                               int(config.get("inner_version", 1)), inner_key)
    body = encode_packet(inner, app_key=config["app_key"].encode("ascii"),
                         rsa_public_key_pem=config["rsa_public_key_pem"].encode("utf-8"),
                         key=key, iv=iv, nonce=nonce, timestamp_ms=ts_ms, ticks_100ns=ticks100ns,
                         signing_cfg=config.get("signing") or {}, rsa_padding=ps)
    headers = dict(config.get("headers") or {})
    headers["Accept-Encoding"] = "identity"
    req = urllib.request.Request(config["endpoint"], data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8")
    return decode_response(text, key, iv)
