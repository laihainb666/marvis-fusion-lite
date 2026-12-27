# -*- coding: utf-8 -*-
"""v2.7 全球新闻脉冲（News Pulse）：聚合 RSS/Atom 全球新闻、科技、安全、中文、财经频道。
纯标准库（urllib + xml.etree）；按来源缓存 300 秒；仅在用户打开新闻面板时拉取，后台不轮询外网。
"""
import concurrent.futures
import html
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET

SOURCES = [
    # 国际
    {"id": "bbc-world", "name": "BBC World", "category": "国际", "region": "英国", "url": "https://feeds.bbci.co.uk/news/world/rss.xml"},
    {"id": "guardian-world", "name": "The Guardian World", "category": "国际", "region": "英国", "url": "https://www.theguardian.com/world/rss"},
    {"id": "aljazeera", "name": "Al Jazeera", "category": "国际", "region": "卡塔尔", "url": "https://www.aljazeera.com/xml/rss/all.xml"},
    {"id": "npr", "name": "NPR News", "category": "国际", "region": "美国", "url": "https://feeds.npr.org/1001/rss.xml"},
    {"id": "nyt-world", "name": "NYT World", "category": "国际", "region": "美国", "url": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"},
    {"id": "dw-world", "name": "DW World", "category": "国际", "region": "德国", "url": "https://rss.dw.com/rdf/rss-en-world"},
    {"id": "france24", "name": "France 24", "category": "国际", "region": "法国", "url": "https://www.france24.com/en/rss"},
    # 科技
    {"id": "hn", "name": "Hacker News", "category": "科技", "region": "全球", "url": "https://hnrss.org/frontpage"},
    {"id": "verge", "name": "The Verge", "category": "科技", "region": "美国", "url": "https://www.theverge.com/rss/index.xml"},
    {"id": "ars", "name": "Ars Technica", "category": "科技", "region": "美国", "url": "https://feeds.arstechnica.com/arstechnica/index"},
    {"id": "techcrunch", "name": "TechCrunch", "category": "科技", "region": "美国", "url": "https://techcrunch.com/feed/"},
    {"id": "mittr", "name": "MIT Tech Review", "category": "科技", "region": "美国", "url": "https://www.technologyreview.com/feed/"},
    # 安全
    {"id": "thn", "name": "The Hacker News", "category": "安全", "region": "全球", "url": "https://feeds.feedburner.com/TheHackersNews"},
    {"id": "bleeping", "name": "BleepingComputer", "category": "安全", "region": "美国", "url": "https://www.bleepingcomputer.com/feed/"},
    {"id": "krebs", "name": "Krebs on Security", "category": "安全", "region": "美国", "url": "https://krebsonsecurity.com/feed/"},
    # 中文
    {"id": "sspai", "name": "少数派", "category": "中文", "region": "中国", "url": "https://sspai.com/feed"},
    {"id": "36kr", "name": "36氪", "category": "中文", "region": "中国", "url": "https://36kr.com/feed"},
    {"id": "solidot", "name": "Solidot 奇客", "category": "中文", "region": "中国", "url": "https://www.solidot.org/index.rss"},
    {"id": "v2ex", "name": "V2EX 热帖", "category": "中文", "region": "中国", "url": "https://www.v2ex.com/index.xml"},
    {"id": "jiqizhixin", "name": "机器之心", "category": "中文", "region": "中国", "url": "https://www.jiqizhixin.com/rss"},
    # 财经
    {"id": "cnbc", "name": "CNBC Top", "category": "财经", "region": "美国", "url": "https://www.cnbc.com/id/100003114/device/rss/rss.html"},
    {"id": "marketwatch", "name": "MarketWatch", "category": "财经", "region": "美国", "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories"},
    {"id": "wallstreetcn", "name": "华尔街见闻", "category": "财经", "region": "中国", "url": "https://dedicated.wallstreetcn.com/rss.xml"},
]

_CACHE = {}   # source_id -> {"ts": float, "items": [...], "err": str, "ok": bool}
_LOCK = threading.RLock()
_CACHE_TTL = 300.0
_TAG_RE = re.compile(r"<[^>]+>")


def _clean(text, limit=300):
    if not text:
        return ""
    s = html.unescape(str(text))
    s = _TAG_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _text_of(el, names):
    for ch in list(el):
        if _local(ch.tag) in names:
            t = (ch.text or "").strip()
            if not t and len(list(ch)):
                t = " ".join((g.text or "").strip() for g in ch.iter() if _local(g.tag) == "text").strip()
            if t:
                return t
    return ""


def _link_of(el):
    for ch in list(el):
        if _local(ch.tag) == "link":
            href = ch.attrib.get("href")
            if href:
                return href
            if ch.text and ch.text.strip():
                return ch.text.strip()
    return ""


def _date_of(el):
    raw = _text_of(el, ("pubdate", "published", "updated", "date", "created"))
    if not raw:
        return 0, ""
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z", "%Y-%m-%dT%H:%M:%S%z",
                "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f%z"):
        try:
            st = time.strptime(raw.replace("GMT", "+0000").replace("UTC", "+0000").strip(), fmt)
            return int(time.mktime(st) * 1000), time.strftime("%m-%d %H:%M", st)
        except Exception:
            continue
    return 0, raw[:16]


def parse_feed(xml_bytes, source, limit=30):
    """解析 RSS2.0 / RSS1.0(RDF) / Atom，返回条目列表；容错非法字符与 HTML 实体。"""
    if isinstance(xml_bytes, str):
        xml_bytes = xml_bytes.encode("utf-8", errors="ignore")
    try:
        root = ET.fromstring(xml_bytes)
    except Exception:
        # 容错：去掉 XML 声明与非法控制字符后重试
        txt = xml_bytes.decode("utf-8", errors="ignore")
        txt = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", txt)
        txt = re.sub(r"^\s*<\?xml[^>]*\?>", "", txt)
        try:
            root = ET.fromstring(txt.encode("utf-8", errors="ignore"))
        except Exception:
            return []
    entries = []
    if _local(root.tag) == "feed":
        cand = [e for e in root if _local(e.tag) == "entry"]
    else:
        cand = [e for e in root.iter() if _local(e.tag) == "item"]
        if not cand:
            cand = [e for e in root.iter() if _local(e.tag) == "entry"]
    for el in cand[:limit]:
        title = _clean(_text_of(el, ("title",)), 200)
        link = _link_of(el)
        if not title and not link:
            continue
        desc = _clean(_text_of(el, ("summary", "description", "content", "encoded")), 240)
        ts, tstr = _date_of(el)
        entries.append({"title": title, "link": link, "summary": desc, "ts": ts, "time": tstr,
                        "source": source["id"], "sourceName": source["name"],
                        "category": source.get("category", ""), "region": source.get("region", "")})
    return entries


def _fetch_one(src, timeout=8.0):
    req = urllib.request.Request(src["url"], headers={
        "User-Agent": "Mozilla/5.0 (compatible; MarvisFusionNews/2.7)",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    })
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with op.open(req, timeout=timeout) as r:
        raw = r.read(1_500_000)
    return parse_feed(raw, src)


def _cached_source(src, fresh=False):
    now = time.time()
    with _LOCK:
        c = _CACHE.get(src["id"])
        if c and not fresh and now - c["ts"] < _CACHE_TTL:
            return c
    try:
        items = _fetch_one(src)
        c = {"ts": now, "items": items, "ok": True, "err": "", "source": src["id"]}
    except Exception as e:
        c = {"ts": now, "items": [], "ok": False, "err": f"{type(e).__name__}: {e}"[:160], "source": src["id"]}
    with _LOCK:
        _CACHE[src["id"]] = c
    return c


def sources_public():
    return {"ok": True, "sources": [dict(s) for s in SOURCES],
            "categories": sorted({s["category"] for s in SOURCES})}


def fetch_news(category="", source="", limit=40, fresh=False, timeout=8.0):
    limit = max(5, min(120, int(limit or 40)))
    if source:
        srcs = [s for s in SOURCES if s["id"] == source]
    elif category and category not in ("全部", "all", "*"):
        srcs = [s for s in SOURCES if s["category"] == category]
    else:
        srcs = list(SOURCES)
    items = []
    status = []

    def one(s):
        c = _cached_source(s, fresh=fresh)
        return s, c

    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(10, max(1, len(srcs)))) as ex:
        for s, c in ex.map(one, srcs):
            status.append({"id": s["id"], "name": s["name"], "category": s["category"], "ok": c["ok"],
                           "count": len(c["items"]), "err": c["err"]})
            items.extend(c["items"])
    # 去重 + 排序（有时间的按时间倒序，无时间的保持来源顺序）
    seen = set()
    uniq = []
    for it in items:
        key = (it.get("link") or it.get("title") or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    with_ts = sorted([x for x in uniq if x.get("ts")], key=lambda x: -x["ts"])
    no_ts = [x for x in uniq if not x.get("ts")]
    merged = (with_ts + no_ts)[:limit]
    ok_sources = sum(1 for x in status if x["ok"])
    return {"ok": True, "items": merged, "total": len(uniq), "sources": status,
            "okSources": ok_sources, "failedSources": len(status) - ok_sources,
            "elapsedMs": int((time.time() - t0) * 1000), "cached": not fresh, "at": int(time.time() * 1000)}


if __name__ == "__main__":
    sample = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>T</title><item><title>Hello &amp; World</title><link>https://example.com/a</link><description>&lt;p&gt;Body text&lt;/p&gt;</description><pubDate>Sun, 27 Dec 2026 10:00:00 +0000</pubDate></item></channel></rss>"""
    r = parse_feed(sample, {"id": "t", "name": "Test", "category": "科技"})
    assert r and r[0]["title"] == "Hello & World" and r[0]["summary"] == "Body text", r
    print("news parse OK:", r)
