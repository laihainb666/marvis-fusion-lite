# -*- coding: utf-8 -*-
"""v2.7.5 架构层 · 极简 RFC6455 WebSocket 服务端（零依赖，标准库实现）。

用于 `/v1/ws`：让 Codex CLI 的 `responses_websockets = true` 真正走 WebSocket
（长对话免重复上传上下文，首字更快、断流更少）；不支持 WS 的客户端照常走 HTTP /v1/responses。

实现范围：握手（Sec-WebSocket-Accept）、文本帧收发、分片重组、ping/pong、close。
"""
import base64
import hashlib
import struct

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_FRAME = 16 * 1024 * 1024


class WSError(Exception):
    pass


class WSConn:
    def __init__(self, handler):
        self.handler = handler
        self.rfile = handler.rfile
        self.wfile = handler.wfile
        self.closed = False
        self._frag = None
        self._frag_op = 0x1

    # ---------- 发送 ----------
    def send_frame(self, opcode, payload=b""):
        if self.closed:
            return
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        hdr = bytearray([0x80 | (opcode & 0x0F)])
        n = len(payload)
        if n < 126:
            hdr.append(n)
        elif n < 65536:
            hdr.append(126)
            hdr += struct.pack(">H", n)
        else:
            hdr.append(127)
            hdr += struct.pack(">Q", n)
        self.wfile.write(bytes(hdr) + payload)
        try:
            self.wfile.flush()
        except Exception:
            pass

    def send_text(self, text):
        self.send_frame(0x1, text)

    def send_pong(self, payload=b""):
        self.send_frame(0xA, payload)

    def send_ping(self, payload=b""):
        self.send_frame(0x9, payload)

    def send_close(self, code=1000):
        if self.closed:
            return
        try:
            self.send_frame(0x8, struct.pack(">H", code))
        except Exception:
            pass
        self.closed = True

    # ---------- 接收 ----------
    def _read_exact(self, n):
        buf = bytearray()
        while len(buf) < n:
            try:
                chunk = self.rfile.read(n - len(buf))
            except Exception:
                return None
            if not chunk:
                return None
            buf += chunk
        return bytes(buf)

    def read_frame(self):
        hdr = self._read_exact(2)
        if hdr is None:
            return None
        b0, b1 = hdr[0], hdr[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        ln = b1 & 0x7F
        if ln == 126:
            ext = self._read_exact(2)
            if ext is None:
                return None
            ln = struct.unpack(">H", ext)[0]
        elif ln == 127:
            ext = self._read_exact(8)
            if ext is None:
                return None
            ln = struct.unpack(">Q", ext)[0]
        if ln > MAX_FRAME:
            raise WSError("frame too large")
        mask = self._read_exact(4) if masked else None
        if masked and mask is None:
            return None
        payload = self._read_exact(ln) if ln else b""
        if payload is None:
            return None
        if masked:
            payload = bytes(payload[i] ^ mask[i % 4] for i in range(ln))
        return fin, opcode, payload

    def recv_message(self):
        """返回 (kind, data)：
        kind ∈ text / binary / ping / pong / close / closed
        超时抛 socket.timeout（由调用方决定继续或断开）。"""
        while True:
            fr = self.read_frame()
            if fr is None:
                return "closed", None
            fin, opcode, payload = fr
            if opcode == 0x8:
                self.send_close()
                return "close", None
            if opcode == 0x9:
                self.send_pong(payload)
                return "ping", payload
            if opcode == 0xA:
                return "pong", payload
            if opcode in (0x1, 0x2, 0x0):
                if opcode in (0x1, 0x2):
                    self._frag_op = opcode
                    self._frag = bytearray(payload)
                else:
                    if self._frag is None:
                        continue
                    self._frag.extend(payload)
                if not fin:
                    continue
                data = bytes(self._frag)
                self._frag = None
                if self._frag_op == 0x1:
                    return "text", data.decode("utf-8", "replace")
                return "binary", data


def handshake(handler):
    """完成 101 升级握手；失败返回 None。成功后关闭 handler 的常规 HTTP 生命周期管理。"""
    key = (handler.headers.get("Sec-WebSocket-Key") or "").strip()
    upgrade = (handler.headers.get("Upgrade") or "").lower()
    if not key or "websocket" not in upgrade:
        return None
    accept = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
    resp = ("HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Accept: " + accept + "\r\n"
            "X-Marvis-Gateway: fusion-py/2.75\r\n\r\n")
    try:
        handler.wfile.write(resp.encode("ascii"))
        handler.wfile.flush()
    except Exception:
        return None
    handler.close_connection = True
    return WSConn(handler)


if __name__ == "__main__":
    # 单测：帧编解码（带掩码的客户端帧 → 服务端解析）
    import io

    class _H:
        def __init__(self, data):
            self.rfile = io.BytesIO(data)
            self.wfile = io.BytesIO()
            self.headers = {}
            self.close_connection = True

    payload = "你好 WS".encode("utf-8")
    mask = b"\x01\x02\x03\x04"
    masked = bytes(payload[i] ^ mask[i % 4] for i in range(len(payload)))
    frame = bytes([0x81, 0x80 | len(payload)]) + mask + masked
    h = _H(frame)
    ws = WSConn(h)
    kind, data = ws.recv_message()
    assert kind == "text" and data == "你好 WS", (kind, data)
    ws.send_text("pong-测试")
    out = h.wfile.getvalue()
    assert out[0] == 0x81 and len(out) == 2 + len("pong-测试".encode("utf-8"))
    print("ws_server self-test ok")
