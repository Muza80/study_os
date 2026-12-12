"""Asistan için web araştırması: arama ve sayfa/PDF okuma (yalnızca urllib; GTK'ya bağımlı değil).

- search: sırasıyla Brave Search API (anahtar ayarlıysa), kendi SearXNG sunucunuz (adres ayarlıysa),
  DuckDuckGo'nun HTML sürümü (anahtarsız). DuckDuckGo otomatik isteği engellerse bunu aşmaya çalışmaz;
  Vikipedi'nin resmi arama API'sine düşer ve asistana durumu not olarak söyler.
- read_page: HTML'yi düz metne çevirir; PDF'leri (MEB öğretim programları gibi) pdftotext ile okur.
  Uzun belgeler parça parça okunur (offset); son belgeler bellekte tutulur, tekrar indirilmez.
- Yerel ağ adresleri okunmaz: sayfa içeriğinden gelen bir bağlantı cihazın kendisine istek attıramaz.
"""
import html
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) StudyOS/1.0"
MAX_BYTES = 8 * 1024 * 1024       # en fazla 8 MB indir (MEB programları ~1-5 MB)
CHUNK = 6000                      # asistana tek seferde verilen karakter
PDF_PAGES = 300                   # MEB 9-12 programları ~200 sayfa; 12. sınıf en sonda
_cache = {}                       # url -> (başlık, metin, bağlantılar); en son 4 belge
MAX_LINKS = 40
_CACHE_MAX = 4

TAG = re.compile(r"<[^>]+>")
LINK = re.compile(r'<a\b[^>]*?href\s*=\s*["\']([^"\'#][^"\']*)["\'][^>]*>(.*?)</a>', re.S | re.I)
DROP = re.compile(r"<(script|style|noscript|svg|nav|footer|header|iframe)\b.*?</\1\s*>", re.S | re.I)
BLOCK = re.compile(r"</?(p|div|br|li|tr|h[1-6]|section|article|table|ul|ol)\b[^>]*>", re.I)
TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
DDG_RESULT = re.compile(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
DDG_SNIPPET = re.compile(r'class="result__snippet"[^>]*>(.*?)</(?:a|div|td)>', re.S)


class ResearchError(Exception):
    pass


def _clean(text):
    return re.sub(r"\s+", " ", html.unescape(TAG.sub("", text or ""))).strip()


def _check_url(url):
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ResearchError("yalnızca http/https bağlantıları okunur")
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except socket.gaierror:
        raise ResearchError("adres bulunamadı: %s" % p.hostname)
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ResearchError("yerel ağ adresleri okunmaz")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)                     # yönlendirme de yerel ağa gidemez
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SafeRedirect)


def norm_url(url):
    """Boşluk ve Türkçe karakter içeren adresleri (MEB PDF'leri gibi) güvenli biçime getirir."""
    p = urllib.parse.urlsplit(url.strip())
    path = urllib.parse.quote(p.path, safe="/%:@!$&'()*+,;=-._~")
    query = urllib.parse.quote(p.query, safe="=&%+/?:@!$'()*,;-._~")
    return urllib.parse.urlunsplit((p.scheme, p.netloc.encode("idna").decode() if p.netloc else "",
                                    path, query, ""))


def _get(url, data=None, timeout=30, headers=None):
    try:
        url = norm_url(url)
    except (ValueError, UnicodeError):
        raise ResearchError("geçersiz adres")
    _check_url(url)
    req = urllib.request.Request(url, data=data, headers=dict({
        "User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5"}, **(headers or {})))
    try:
        with _opener.open(req, timeout=timeout) as r:
            ctype = r.headers.get("Content-Type", "")
            body = r.read(MAX_BYTES + 1)
            final = r.geturl()
    except urllib.error.HTTPError as e:
        raise ResearchError("HTTP %d" % e.code)
    except (urllib.error.URLError, OSError, ValueError) as e:     # InvalidURL de ValueError'dır
        raise ResearchError("bağlantı kurulamadı: %s" % getattr(e, "reason", e))
    if len(body) > MAX_BYTES:
        raise ResearchError("belge çok büyük (8 MB üstü)")
    return body, ctype, final


def _ddg_url(href):
    href = html.unescape(href)
    if href.startswith("//"):
        href = "https:" + href
    q = urllib.parse.urlparse(href)
    if "duckduckgo.com" in (q.hostname or "") and q.path.startswith("/l/"):
        real = urllib.parse.parse_qs(q.query).get("uddg")
        if real:
            return real[0]
    return href


def parse_ddg(page, n=8):
    out, seen = [], set()
    snippets = DDG_SNIPPET.findall(page)
    for i, (href, title) in enumerate(DDG_RESULT.findall(page)):
        url = _ddg_url(href)
        host = urllib.parse.urlparse(url).hostname or ""
        if not url.startswith("http") or "duckduckgo.com" in host or url in seen:
            continue
        if "y.js?" in url or "/aclick" in url:        # reklam
            continue
        seen.add(url)
        out.append({"title": _clean(title)[:160], "url": url,
                    "snippet": _clean(snippets[i])[:300] if i < len(snippets) else ""})
        if len(out) >= n:
            break
    return out


class Blocked(ResearchError):
    """Arama motoru otomatik isteği kabul etmedi (bot denetimi). Aşılmaya çalışılmaz."""


_blocked_until = {}               # motor -> time.monotonic(); engellenen motor bir süre denenmez
BLOCK_COOLDOWN = 1800


def _ddg(query, n):
    if _blocked_until.get("ddg", 0) > time.monotonic():
        raise Blocked("DuckDuckGo otomatik aramayı engelledi (30 dk beklenecek)")
    data = urllib.parse.urlencode({"q": query, "kl": "tr-tr"}).encode()
    body, _ct, _u = _get("https://html.duckduckgo.com/html/", data=data)
    page = body.decode("utf-8", "replace")
    results = parse_ddg(page, n)
    if not results and ("anomaly" in page or "challenge" in page.lower()):
        _blocked_until["ddg"] = time.monotonic() + BLOCK_COOLDOWN
        raise Blocked("DuckDuckGo otomatik aramayı engelledi")
    return results


def _brave(query, n, key):
    q = urllib.parse.urlencode({"q": query, "count": n, "country": "TR", "search_lang": "tr"})
    body, _ct, _u = _get("https://api.search.brave.com/res/v1/web/search?" + q,
                         headers={"Accept": "application/json", "X-Subscription-Token": key})
    data = json.loads(body.decode("utf-8", "replace"))
    return [{"title": _clean(r.get("title", ""))[:160], "url": r.get("url", ""),
             "snippet": _clean(r.get("description", ""))[:300]}
            for r in (data.get("web") or {}).get("results", [])[:n] if r.get("url", "").startswith("http")]


def _searx(query, n, base):
    q = urllib.parse.urlencode({"q": query, "format": "json", "language": "tr"})
    body, _ct, _u = _get(base.rstrip("/") + "/search?" + q, headers={"Accept": "application/json"})
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        raise ResearchError("SearXNG JSON döndürmedi (sunucuda format=json açık olmalı)")
    return [{"title": _clean(r.get("title", ""))[:160], "url": r.get("url", ""),
             "snippet": _clean(r.get("content", ""))[:300]}
            for r in data.get("results", [])[:n] if r.get("url", "").startswith("http")]


def _wikipedia(query, n):
    q = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": query, "format": "json",
                                "srlimit": n, "utf8": 1})
    body, _ct, _u = _get("https://tr.wikipedia.org/w/api.php?" + q)
    hits = json.loads(body.decode("utf-8", "replace")).get("query", {}).get("search", [])
    return [{"title": h["title"], "url": "https://tr.wikipedia.org/wiki/" + urllib.parse.quote(h["title"].replace(" ", "_")),
             "snippet": _clean(h.get("snippet", ""))[:300]} for h in hits]


def search(query, n=8, cfg=None):
    """{"results": [{title,url,snippet}], "engine": ..., "note"?: ...} ya da ResearchError."""
    query = (query or "").strip()
    if not query:
        raise ResearchError("boş arama")
    n = max(1, min(10, int(n or 8)))
    cfg = cfg or {}
    key, base = (cfg.get("brave_api_key") or "").strip(), (cfg.get("searx_url") or "").strip()
    if key:
        return {"results": _brave(query, n, key), "engine": "brave"}
    if base:
        return {"results": _searx(query, n, base), "engine": "searxng"}
    try:
        res = _ddg(query, n)
        if res:
            return {"results": res, "engine": "duckduckgo"}
        note = "genel aramada sonuç yok"
    except ResearchError as e:
        note = str(e)
    res = _wikipedia(query, n)
    return {"results": res, "engine": "wikipedia",
            "note": note + "; yalnızca Vikipedi arandı. Bilinen resmi siteleri read_page ile doğrudan aç "
                           "(ör. https://mufredat.meb.gov.tr/Programlar.aspx, https://ogmmateryal.eba.gov.tr). "
                           "Genel arama için öğrenci Ayarlar'dan Brave Search API anahtarı ekleyebilir."}


def web_search(query, n=8, cfg=None):
    """Yalnızca sonuç listesi (eski arayüz)."""
    out = search(query, n, cfg)
    if not out["results"]:
        raise ResearchError("sonuç yok; farklı sözcüklerle deneyin")
    return out["results"]


def extract_links(raw, base):
    """Sayfadaki bağlantılar: [{text, url}] (mutlak adres, tekrarsız, javascript/mailto hariç)."""
    out, seen = [], set()
    for href, text in LINK.findall(raw):
        href = html.unescape(href.strip())
        if href.lower().startswith(("javascript:", "mailto:", "tel:")):
            continue
        url = urllib.parse.urljoin(base, href)
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        out.append({"text": _clean(TAG.sub(" ", text))[:120], "url": url})
    return out


def html_to_text(raw):
    m = TITLE.search(raw)
    title = _clean(m.group(1)) if m else ""
    raw = DROP.sub(" ", raw)
    raw = BLOCK.sub("\n", raw)
    text = html.unescape(TAG.sub(" ", raw))
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in text.split("\n")]
    text = "\n".join(ln for ln in lines if len(ln) > 1)
    return title, re.sub(r"\n{3,}", "\n\n", text)


def pdf_to_text(data):
    exe = shutil.which("pdftotext")
    if not exe:
        raise ResearchError("PDF okumak için pdftotext gerekli (sudo apt install poppler-utils)")
    fd, path = tempfile.mkstemp(suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        r = subprocess.run([exe, "-l", str(PDF_PAGES), "-enc", "UTF-8", path, "-"],
                           capture_output=True, timeout=90)
    except (OSError, subprocess.SubprocessError) as e:
        raise ResearchError("PDF okunamadı: %s" % e)
    finally:
        os.unlink(path)
    text = r.stdout.decode("utf-8", "replace")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _fold(s):
    return " ".join(s.replace("I", "ı").replace("İ", "i").lower().split())


def _low(s):
    """Uzunluğu değiştirmeyen Türkçe küçük harf (indeksler metinle aynı kalır)."""
    return s.replace("I", "ı").replace("İ", "i").lower()


def read_page(url, offset=0, chunk=CHUNK, link_filter=None, find=None):
    """{title, url, text, offset, next_offset|None, total_chars, links} — uzun belgeyi parça parça verir.

    links: sayfadaki bağlantılar (ilk parçada ya da link_filter verilince; filtre metinde/adreste arar).
    find: metinde (offset'ten itibaren) bu ifadeyi arar ve okumaya oradan başlar."""
    if url not in _cache:
        body, ctype, final = _get(url)
        links = []
        if "pdf" in ctype.lower() or body[:5] == b"%PDF-":
            title, text = urllib.parse.unquote(os.path.basename(urllib.parse.urlparse(final).path)), pdf_to_text(body)
        else:
            m = re.search(r"charset=([\w-]+)", ctype)
            raw = body.decode(m.group(1) if m else "utf-8", "replace")
            title, text = html_to_text(raw)
            links = extract_links(raw, final)
        if not text.strip() and not links:
            raise ResearchError("sayfada okunabilir metin yok")
        if len(_cache) >= _CACHE_MAX:
            _cache.pop(next(iter(_cache)))
        _cache[url] = (title, text, links)
    title, text, links = _cache[url]
    offset = max(0, int(offset or 0))
    found, matches = None, []
    if find:
        low, needle = _low(text), _low(find.strip())
        i = low.find(needle)
        while i >= 0 and len(matches) < 25:          # bütün eşleşmeler: asistan doğru yere atlayabilsin
            matches.append({"offset": max(0, i - 200),
                            "context": " ".join(text[max(0, i - 60):i + 100].split())})
            i = low.find(needle, i + len(needle))
        nxt_hit = next((m for m in matches if m["offset"] + 200 >= offset), None)
        found = bool(nxt_hit)
        if found:
            offset = nxt_hit["offset"]
    part = text[offset:offset + chunk]
    nxt = offset + chunk if offset + chunk < len(text) else None
    out = {"title": title[:200], "url": url, "text": part, "offset": offset, "next_offset": nxt,
           "total_chars": len(text)}
    if found is not None:
        out["found"] = found
        if len(matches) > 1:
            out["matches"] = matches       # diğer eşleşmeler: offset ile doğrudan oraya git
        if not found:
            out["text"], out["next_offset"] = "", None      # boşuna belge başını gönderme
            out["note"] = "“%s” bulunamadı; başka bir ifade dene" % find
    if link_filter:
        f = _fold(link_filter)
        hits = [ln for ln in links if f in _fold(ln["text"]) or f in _fold(ln["url"])]
        out["links"] = hits[:MAX_LINKS]
        out["links_found"] = len(hits)
    elif not offset and links:
        pdfs = [ln for ln in links if ln["url"].lower().split("?")[0].endswith(".pdf")]
        rest = [ln for ln in links if ln not in pdfs and len(ln["text"]) > 3]
        out["links"] = (pdfs + rest)[:MAX_LINKS]
        out["links_total"] = len(links)
        if len(links) > MAX_LINKS:
            out["links_hint"] = "Daha fazla bağlantı var; link_filter ile ara (ör. 'matematik')."
    return out
