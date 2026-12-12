"""Ağ durumu ve kesintiye dayanıklı yeniden deneme.

Thinbook'un Wi-Fi'ı sık kopuyor. Kural: ağ hatası bir "hata" değil, bir "bekleme"dir.
- link_up(): ağ arayüzü ve varsayılan yol var mı? Yalnız /sys ve /proc okur, ağa paket göndermez.
- online(): link_up + bilinen bir sunucuya TCP bağlantısı (sonuç 20 sn önbellekte).
- is_transient(hata): yeniden denemeye değer ağ hatası mı (zaman aşımı, kopma, DNS, 5xx, 429)?
- wait_online(): bağlantı gelene kadar artan aralıklarla (2→30 sn) bekler; iptal edilebilir.
Diğer modüller ağ işlemini başarınca mark(True), ağ hatası alınca mark(False) çağırır: böylece
durum göstergesi ek yoklama yapmadan güncel kalır. Sunucu meşgul/arızalı yanıtları (429, 5xx;
server_busy) yeniden denenir ama bağlantı "yok" sayılmaz: yanıt geldiyse ağ çalışıyordur.
GTK'ya bağımlı değildir.
"""
import http.client
import os
import re
import socket
import ssl
import threading
import time
import urllib.error

PROBES = (("api.deepseek.com", 443), ("www.youtube.com", 443), ("tr.wikipedia.org", 443))
CACHE_S = 20
PROBE_TIMEOUT = 4

_lock = threading.Lock()
_state = {"ok": None, "at": 0.0, "since": time.monotonic(), "listeners": []}

NET_WORDS = ("timed out", "timeout", "zaman aşımı", "temporary failure in name resolution",
             "name or service not known", "network is unreachable", "no route to host",
             "connection reset", "connection refused", "connection aborted", "broken pipe",
             "remote end closed", "incompleteread", "getaddrinfo failed",
             "failed to resolve", "errno 101", "errno 104", "errno 110", "errno 113", "errno -3",
             "ssl: ", "eof occurred", "read operation timed out", "bağlantı kurulamadı")


def link_up(sys_net="/sys/class/net", route="/proc/net/route"):
    """True: yerel ağ bağlantısı ve varsayılan yol var. False: kesin yok. None: bilinemiyor."""
    try:
        names = [n for n in os.listdir(sys_net) if n != "lo"]
    except OSError:
        return None
    up = False
    for n in names:
        try:
            with open(os.path.join(sys_net, n, "operstate")) as f:
                st = f.read().strip()
        except OSError:
            continue
        if st in ("up", "unknown"):          # bazı Wi-Fi/USB sürücüleri "unknown" der
            up = True
    if not up:
        return False
    try:
        with open(route) as f:
            next(f, None)
            for line in f:
                parts = line.split()
                if len(parts) > 2 and parts[1] == "00000000":
                    return True
        return False                          # arayüz açık ama varsayılan yol yok (DHCP bekliyor)
    except OSError:
        return True


def _probe(timeout=PROBE_TIMEOUT):
    for host, port in PROBES:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def mark(ok):
    """Bir ağ işleminin sonucunu bildir (yoklamasız durum güncellemesi)."""
    ok = bool(ok)
    with _lock:
        changed = _state["ok"] is not ok
        _state["ok"], _state["at"] = ok, time.monotonic()
        if changed:
            _state["since"] = _state["at"]
        listeners = list(_state["listeners"])
    if changed:
        for fn in listeners:
            try:
                fn(ok)
            except Exception:
                pass


def on_change(fn):
    """fn(ok) durum değişince (çağıran thread'de) çağrılır."""
    with _lock:
        _state["listeners"].append(fn)


def off_change(fn):
    with _lock:
        if fn in _state["listeners"]:
            _state["listeners"].remove(fn)


def known():
    """Son bilinen durum (True/False/None), yoklama yapmaz."""
    return _state["ok"]


def age():
    """Son durumun yaşı (sn); hiç bilinmiyorsa sonsuz."""
    return time.monotonic() - _state["at"] if _state["ok"] is not None else float("inf")


def offline_for():
    """Kaç saniyedir çevrimdışı (çevrimiçiyse 0)."""
    return time.monotonic() - _state["since"] if _state["ok"] is False else 0.0


def online(max_age=CACHE_S, probe=None, link=None):
    probe, link = probe or _probe, link or link_up        # çağrı anında çöz (testler değiştirebilsin)
    if link() is False:
        mark(False)
        return False
    with _lock:
        fresh = _state["ok"] is not None and time.monotonic() - _state["at"] < max_age
        cached = _state["ok"]
    if fresh:
        return cached
    ok = probe()
    mark(ok)
    return ok


def wait_online(max_wait, cancelled=lambda: False, on_wait=None, check=None, sleep=time.sleep,
                clock=time.monotonic):
    """Bağlantı gelene kadar bekler. True: geldi; False: süre doldu ya da iptal.

    on_wait(beklenen_sn) her denemede çağrılır (arayüze "bağlantı bekleniyor" demek için).
    """
    check = check or (lambda: online(max_age=0))
    start, delay = clock(), 2.0
    while True:
        if cancelled():
            return False
        if check():
            return True
        waited = clock() - start
        if waited >= max_wait:
            return False
        if on_wait:
            on_wait(waited)
        step = min(delay, max_wait - waited)
        end = clock() + step
        while clock() < end:              # iptali en geç 1 sn içinde fark et
            if cancelled():
                return False
            sleep(min(1.0, end - clock()))
        delay = min(30.0, delay * 1.6)


def is_transient(err):
    """Yeniden denemeye değer bir ağ hatası mı?"""
    if isinstance(err, urllib.error.HTTPError):
        return err.code in (408, 425, 429, 500, 502, 503, 504)
    if isinstance(err, (socket.timeout, TimeoutError, ConnectionError, socket.gaierror,
                        http.client.IncompleteRead, http.client.RemoteDisconnected, ssl.SSLError)):
        return True
    if isinstance(err, urllib.error.URLError):
        r = err.reason
        return isinstance(r, (OSError, ssl.SSLError)) or looks_network(str(r))
    if isinstance(err, OSError) and err.errno in (101, 103, 104, 110, 111, 113, -2, -3):
        return True
    return looks_network(str(err))


HTTP_CODE = re.compile(r"http error (\d{3})")
BUSY_CODES = (429, 500, 502, 503, 504)


def server_busy(err):
    """Sunucu yanıt verdi ama meşgul ya da arızalı (429, 5xx): beklenip denenir, ağ kopması değildir."""
    if isinstance(err, urllib.error.HTTPError):
        return err.code in BUSY_CODES
    m = HTTP_CODE.search(str(err or "").lower())
    return bool(m) and int(m.group(1)) in BUSY_CODES


def offline_error(err):
    """Hata bağlantının gerçekten koptuğunu mu gösteriyor? (mark(False) için)"""
    return not server_busy(err) and (is_transient(err) if isinstance(err, BaseException) else looks_network(err))


def looks_network(text):
    """Hata metni geçici bir ağ sorunu mu? (404/403 gibi kalıcı HTTP hataları değil)"""
    t = (text or "").lower()
    m = HTTP_CODE.search(t)
    if m:
        return int(m.group(1)) in (408, 429, 500, 502, 503, 504)
    return any(w in t for w in NET_WORDS)


def retry(fn, attempts=4, max_wait=600, cancelled=lambda: False, on_wait=None, sleep=time.sleep,
          check=None):
    """fn()'i ağ hatalarında yeniden dener; arada bağlantının gelmesini bekler.

    Ağ dışı hatalar hemen yükselir. Son denemenin hatası da yükselir.
    """
    for i in range(attempts):
        try:
            out = fn()
            mark(True)
            return out
        except Exception as e:
            if not is_transient(e) or i == attempts - 1 or cancelled():
                if offline_error(e):
                    mark(False)
                raise
            if offline_error(e):
                mark(False)
            if not wait_online(max_wait, cancelled, on_wait, check=check, sleep=sleep):
                raise
            sleep(min(2 * (i + 1), 6))     # bağlantı yeni geldiyse DNS/DHCP otursun
