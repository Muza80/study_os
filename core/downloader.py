"""yt-dlp indirme kuyruğu.

- Bay Trail (Atom Z3735F) yalnızca H.264'ü donanımla çözebilir; VP9/AV1 işlemciyi
  boğar. Bu yüzden format her zaman avc1 (H.264) + m4a ve en fazla 720p seçilir.
- İndirme `nice`/`ionice` ile düşük öncelikte, ayrı süreçte çalışır; arayüz donmaz.
- Aynı anda tek indirme yapılır (2 GB RAM ve yavaş eMMC için); sırayı core/fetcher.py yönetir.
- YouTube araması (search_videos) da burada: asistan konuya uygun video seçerken kullanır.
- Kesintiye dayanıklı: yt-dlp kısa kopmalarda kendisi yeniden dener (artan bekleme), parçalar
  .part dosyasında kalır ve sonraki denemede kaldığı yerden sürer. Hiç veri gelmeyen (takılan)
  bağlantı STALL_S sonra kesilir. Ağ hatası Job.network ile işaretlenir; sıra bunu "hata" saymaz.
GTK'ya bağımlı değildir.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time

from core import net

ANSI = re.compile(r"\x1b\[[0-9;]*m")
LOCAL_BIN = os.path.expanduser("~/.local/bin")
UPDATE_EVERY = 7 * 86400   # yt-dlp haftada bir kendini günceller (YouTube sık değişir)
UPDATE_ON_FAIL = 12 * 3600  # indirme hata verirse: son denemeden bu kadar geçtiyse hemen güncelle
STALL_S = 180          # bu kadar süre yt-dlp'den hiç satır gelmezse bağlantı takıldı say
WATCH_EVERY = 5
NET_ARGS = [           # zayıf Wi-Fi: kısa kopmaları yt-dlp içinde atlat, takılan soketi 30 sn'de bırak
    "--socket-timeout", "30", "--retries", "15", "--fragment-retries", "30",
    "--retry-sleep", "http:exp=2:60", "--retry-sleep", "fragment:exp=2:60",
    "--extractor-retries", "5", "--continue",
]


def _which(name, extra=()):
    found = shutil.which(name)
    if found:
        return found
    for d in (LOCAL_BIN,) + tuple(extra):
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def find_ytdlp():
    # install.sh'nin kurduğu resmi sürüm (~/.local/bin) önce: dağıtımın paketi çabuk eskir ve YouTube'da bozulur
    p = os.path.join(LOCAL_BIN, "yt-dlp")
    if os.path.isfile(p) and os.access(p, os.X_OK):
        return p
    return _which("yt-dlp")


def js_runtime_args():
    """YouTube artık imza çözmek için bir JS motoru istiyor (deno varsayılan).

    32-bit antiX'te deno yok; quickjs veya node bulunursa onu açıkça bildiririz.
    """
    deno = _which("deno", (os.path.expanduser("~/.deno/bin"),))
    if deno:
        return ["--js-runtimes", "deno:" + deno]
    for name, rt in (("qjs", "quickjs"), ("quickjs", "quickjs"), ("node", "node"), ("bun", "bun")):
        p = _which(name)
        if p:
            return ["--js-runtimes", "%s:%s" % (rt, p)]
    return []


def _low_priority():
    prefix = []
    if shutil.which("nice"):
        prefix += ["nice", "-n", "10"]
    if shutil.which("ionice"):
        prefix += ["ionice", "-c", "3"]
    return prefix


def build_command(ytdlp, url, cfg):
    h = int(cfg.get("max_height") or 720)
    if shutil.which("ffmpeg"):
        fmt = ("bv*[vcodec^=avc1][height<={h}]+ba[ext=m4a]/b[vcodec^=avc1][height<={h}]"
               "/bv*[height<={h}]+ba/b[height<={h}]/b").format(h=h)
    else:  # ffmpeg yoksa birleştirme gerektirmeyen tek dosyalık formatlar
        fmt = "b[vcodec^=avc1][height<={h}]/b[height<={h}]/b".format(h=h)
    out = os.path.join(cfg.get("video_dir"), "%(title).90B [%(id)s].%(ext)s")
    cmd = _low_priority() + [
        # --ignore-errors: altyazı inemezse (YouTube çeviri altyazılarında sık 429 verir) video yine iner;
        # videonun kendisi inemezse yt-dlp yine hata kodu döner. Oynatma listesinde bozuk video sırayı durdurmaz.
        ytdlp, "--newline", "--no-mtime", "--ignore-errors", "--concurrent-fragments", "1", *NET_ARGS,
        "-f", fmt, "--merge-output-format", "mp4",
        "--write-subs", "--write-auto-subs", "--sub-langs", cfg.get("sub_langs") or "tr.*,en.*",
        "-o", out,
        "--progress", "--progress-template",
        # ham sayılar: biçimlendirmeyi (Türkçe, MB) parse_line yapar; bilinmeyen alan "NA" gelir
        "download:PROG %(progress._percent_str)s|%(progress.downloaded_bytes)s|"
        "%(progress.total_bytes,progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s|"
        "%(info.vcodec)s|%(info.title)s",
        "--print", "after_move:DONE %(.{id,title,duration,filepath,channel})j",
    ]
    if shutil.which("ffmpeg"):
        cmd += ["--convert-subs", "srt"]
    if cfg.get("rate_limit"):
        cmd += ["-r", str(cfg.get("rate_limit"))]
    cmd += js_runtime_args()
    cmd.append(url)
    return cmd


def find_subtitle(video_path):
    """Video ile aynı adı taşıyan altyazıyı bul (Türkçe öncelikli)."""
    base = os.path.splitext(video_path)[0]
    cands = []
    for ext in ("srt", "vtt"):
        cands += glob.glob(glob.escape(base) + ".*." + ext) + glob.glob(glob.escape(base) + "." + ext)
    if not cands:
        return None
    cands.sort(key=lambda p: (".tr" not in os.path.basename(p)[len(os.path.basename(base)):], p))
    return cands[0]


def _num(text):
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if v == v and v >= 0 else None      # NaN ve eksi değerleri at


def fmt_mb(n):
    """Bayt -> '12,3 MB' (1 GB üstü '1,2 GB', 1 MB altı '850 KB'); virgüllü Türkçe yazım."""
    if n < 1000 ** 2:
        return "%d KB" % max(1, round(n / 1000)) if n else "0 KB"
    if n >= 1000 ** 3:
        return ("%.1f GB" % (n / 1000 ** 3)).replace(".", ",")
    mb = n / 1000 ** 2
    return ("%.1f MB" % mb if mb < 100 else "%d MB" % round(mb)).replace(".", ",")


def fmt_eta(sec):
    sec = int(sec)
    if sec >= 3600:
        return "%d sa %02d dk" % (sec // 3600, sec % 3600 // 60)
    return "%d:%02d" % (sec // 60, sec % 60)


def progress_text(pct, done=None, total=None, speed=None, eta=None, part=""):
    """'%45 · 12,3 / 25,0 MB · 1,2 MB/s · kalan 0:42' (bilinmeyen parçalar yazılmaz)."""
    bits = ["%%%d" % int(pct)]
    if done is not None and total:
        a, b = fmt_mb(done), fmt_mb(total)
        bits.append("%s / %s" % (a[:-3], b) if a[-2:] == b[-2:] else "%s / %s" % (a, b))
    elif done is not None:
        bits.append(fmt_mb(done))
    if speed:
        bits.append(fmt_mb(speed) + "/s")
    if eta and pct < 100:
        bits.append("kalan " + fmt_eta(eta))
    if part:
        bits.append(part)
    return " · ".join(bits)


def parse_line(line):
    """('progress', yüzde, metin, başlık) | ('done', info) | ('error', msg) | None"""
    line = ANSI.sub("", line).strip()
    if line.startswith("PROG "):
        parts = (line[5:].split("|") + [""] * 7)[:7]
        title = "|".join(line[5:].split("|")[6:]).strip() or parts[6].strip()
        done, total, speed, eta = (_num(p.strip()) for p in parts[1:5])
        pct = _num(parts[0].strip().rstrip("%"))
        if pct is None:
            pct = 100.0 * done / total if done is not None and total else 0.0
        pct = min(pct, 100.0)
        if title == "NA":            # altyazı dosyası: kendi başlığı yok
            title, part = "", "altyazı"
        else:                        # 720p'de görüntü ve ses ayrı iner, sonra birleşir
            part = "ses" if parts[5].strip() == "none" else ""
        return ("progress", pct, progress_text(pct, done, total, speed, eta, part), title)
    if line.startswith("DONE "):
        try:
            return ("done", json.loads(line[5:]))
        except ValueError:
            return None
    if line.startswith("ERROR:"):
        return ("error", line[6:].strip())
    return None


class Job:
    """Tek bir yt-dlp çalıştırması (bir bağlantı; oynatma listesiyse birden çok video).

    run() çağıran thread'i bloklar; cancel() başka thread'den süreci sonlandırır.
    Geri çağırmalar run()'ı çalıştıran thread'den çağrılır.
    """

    def __init__(self, url, cfg, on_progress=None, on_item=None):
        self.url, self.cfg = url, cfg
        self.on_progress = on_progress or (lambda pct, text: None)
        self.on_item = on_item or (lambda info: None)
        self.proc = None
        self.cancelled = False
        self.stalled = False
        self.network = False       # başarısızlık ağdan mı (sıra deneme hakkı düşmesin)
        self.items = 0
        self.title = ""            # inen videonun adı (oynatma listesinde o anki video)
        self.last_out = time.monotonic()

    def cancel(self):
        self.cancelled = True
        p = self.proc
        if p and p.poll() is None:
            try:
                p.terminate()   # yt-dlp .part dosyasını bırakır; sonraki denemede kaldığı yerden sürer
            except OSError:
                pass

    def run(self):
        """(ok, hata_mesajı) döndürür."""
        ytdlp = find_ytdlp()
        if not ytdlp:
            return False, "yt-dlp bulunamadı. install.sh'yi çalıştırın."
        if self.cancelled:          # süreç açılmadan durduruldu (ör. video oynamaya başladı)
            return False, "iptal"
        os.makedirs(self.cfg.get("video_dir"), exist_ok=True)
        env = dict(os.environ, NO_COLOR="1", PYTHONUNBUFFERED="1")
        try:
            self.proc = subprocess.Popen(build_command(ytdlp, self.url, self.cfg), stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True, bufsize=1,
                                         env=env, errors="replace")
        except OSError as e:
            return False, str(e)
        if self.cancelled:          # cancel() süreç açılırken geldiyse onu kaçırma
            self.cancel()
        last_err, last_pct, last_t = "", -1.0, 0.0
        self.last_out = time.monotonic()
        threading.Thread(target=self._watch, args=(self.proc,), daemon=True).start()
        for raw in self.proc.stdout:
            self.last_out = time.monotonic()
            ev = parse_line(raw)
            if not ev:
                continue
            if ev[0] == "progress":
                self.title = ev[3] or self.title
                # Arayüzü her satırda değil: en az %1 değişince ya da 2 sn'de bir (yavaş ağda hız/kalan süre için)
                now = time.monotonic()
                if abs(ev[1] - last_pct) >= 1 or ev[1] >= 100 or now - last_t >= 2:
                    last_pct, last_t = ev[1], now
                    self.on_progress(ev[1], ev[2])
            elif ev[0] == "done":
                info = ev[1]
                info["sub_path"] = find_subtitle(info.get("filepath") or "")
                self.items += 1
                self.on_item(info)
                last_pct = -1.0
            elif ev[0] == "error":
                last_err = ev[1]
        rc = self.proc.wait()
        self.proc = None
        if self.cancelled:
            return False, "iptal"
        if self.stalled:
            self.network = True
            net.mark(False)
            return False, "bağlantı takıldı (%d sn veri gelmedi)" % STALL_S
        if rc != 0 and not self.items:
            self.network = net.looks_network(last_err)     # sıra deneme hakkı düşürmesin, beklesin
            if net.offline_error(last_err):                 # 429/5xx: sunucu meşgul, ağ var
                net.mark(False)
            return False, last_err or "İndirme başarısız (kod %d)" % rc
        net.mark(True)
        return True, ""

    def _watch(self, proc):
        while proc.poll() is None:
            time.sleep(WATCH_EVERY)
            if proc.poll() is None and time.monotonic() - self.last_out > STALL_S:
                self.stalled = True
                try:
                    proc.terminate()
                except OSError:
                    pass
                return


SIZE_RATE = {360: 70_000, 480: 110_000, 720: 190_000}   # bayt/sn: H.264 + AAC, ders videosu için cömert


def estimate_size(duration, max_height=720):
    """Süreden tahmini dosya boyutu (bayt). Süre bilinmiyorsa 0."""
    rate = SIZE_RATE.get(int(max_height or 720), SIZE_RATE[720])
    return int((duration or 0) * rate)


def normalize_search(data, min_sec=120):
    """yt-dlp --flat-playlist JSON'undan sade aday listesi; shorts/canlı yayınları ayıklar."""
    out = []
    for e in (data or {}).get("entries") or []:
        if not e or not e.get("id"):
            continue
        dur = e.get("duration")
        if not dur or dur < min_sec or e.get("live_status") in ("is_live", "is_upcoming"):
            continue
        out.append({
            "yt_id": e["id"],
            "title": e.get("title") or "",
            "channel": e.get("channel") or e.get("uploader") or "",
            "duration_min": round(dur / 60.0, 1),
            "views": e.get("view_count") or 0,
            "url": e.get("url") if str(e.get("url", "")).startswith("http")
            else "https://www.youtube.com/watch?v=" + e["id"],
        })
    return out


def search_videos(query, n=8, timeout=60):
    """YouTube'da arar (API anahtarı gerekmez). (sonuçlar, hata) döndürür."""
    ytdlp = find_ytdlp()
    if not ytdlp:
        return [], "yt-dlp bulunamadı"
    n = max(1, min(15, int(n or 8)))
    cmd = _low_priority() + [ytdlp, "--flat-playlist", "--dump-single-json", "--no-warnings",
                             "--socket-timeout", "20", "--extractor-retries", "3",
                             "ytsearch%d:%s" % (n, query)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
    except subprocess.TimeoutExpired:
        net.mark(False)
        return [], "arama zaman aşımına uğradı (bağlantı zayıf)"
    except (OSError, subprocess.SubprocessError) as e:
        return [], str(e)
    if r.returncode != 0:
        err = ANSI.sub("", r.stderr.strip())[-300:] or "arama başarısız"
        if net.offline_error(err):
            net.mark(False)
        return [], err
    net.mark(True)
    try:
        return normalize_search(json.loads(r.stdout)), ""
    except ValueError:
        return [], "arama sonucu okunamadı"


def ytdlp_version(exe):
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def auto_update_ytdlp(stamp, min_age, clock=time.time):
    """Son denemenin üzerinden min_age sn geçtiyse yt-dlp'yi günceller. Sürüm değiştiyse True.

    Yalnızca kullanıcının yazabildiği kurulum (install.sh'nin ~/.local/bin'e koyduğu) güncellenir;
    dağıtım paketine dokunulmaz. Deneme zamanı `stamp` dosyasına yazılır: ağ yoksa ya da güncelleme
    başarısızsa her indirmede yeniden denemez."""
    exe = find_ytdlp()
    if not exe or not os.access(exe, os.W_OK) or not os.access(os.path.dirname(exe), os.W_OK):
        return False
    try:
        if clock() - os.path.getmtime(stamp) < min_age:
            return False
    except OSError:
        pass                        # hiç denenmemiş
    try:
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        with open(stamp, "w") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S\n"))
    except OSError:
        return False
    old = ytdlp_version(exe)
    try:
        subprocess.run(_low_priority() + [exe, "-U"], capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return False
    new = ytdlp_version(exe)
    return bool(new) and new != old


def update_ytdlp():
    """yt-dlp'yi kendi kendine günceller (yalnızca ~/.local/bin kurulumu için). Çıktıyı döndürür."""
    ytdlp = find_ytdlp()
    if not ytdlp:
        return "yt-dlp bulunamadı."
    try:
        r = subprocess.run([ytdlp, "-U"], capture_output=True, text=True, timeout=300)
        return ANSI.sub("", (r.stdout + r.stderr).strip())[-600:]
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)
