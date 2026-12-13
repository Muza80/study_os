"""Depolamaya ve cihazın boş zamanına göre indirme zamanlayıcısı.

Kural özeti (Ayarlar'dan değişir):
- Elle eklenen bağlantı hemen iner (yalnızca depolama sınırına bakılır).
- Asistanın seçtiği videolar yalnızca şu durumlarda iner:
  gece penceresindeyken (vars. 01:00-07:00) VEYA cihaz N dakikadır boştayken,
  video oynamıyorken, (istenirse) cihaz şarja takılıyken.
- Her zaman en az "boş bırakılacak alan" kadar yer kalır; istenirse video klasörüne kota konur.
- Video oynamaya başlarsa arka plan indirmesi durur; .part dosyası kalır, sonra kaldığı yerden sürer.
- İstenirse izlenmiş videoların dosyası N gün sonra silinir (notlar ve altyazı kalır).
- Ağ koparsa indirme "hata" sayılmaz: sıraya geri döner (deneme hakkı düşmez), .part kalır ve
  bağlantı gelince (core/net durum değişikliği ya da artan aralıklı yoklama) kaldığı yerden sürer.

GTK'ya bağımlı değildir: arayüz (main.py) ve arka plan işi (fetch.py) aynı sınıfı kullanır.
"""
import datetime as dt
import os
import shutil
import subprocess
import threading

import time

from core import net
from core.downloader import UPDATE_EVERY, UPDATE_ON_FAIL, Job, auto_update_ytdlp, estimate_size

GB = 1024 ** 3
UNKNOWN_SIZE = 600 * 1024 ** 2     # boyutu bilinmeyen indirme (ör. oynatma listesi) için ayrılan yer
MAX_ATTEMPTS = 3
NET_HOLD = (60, 120, 300, 600)     # art arda ağ hatasında bekleme (sn); bağlantı gelirse beklemeden sürer


# -- ortam yoklamaları ----------------------------------------------------------
def parse_window(text):
    """'01:00-07:00' -> ((1, 0), (7, 0)); bozuksa None."""
    try:
        a, b = (p.strip() for p in str(text).split("-", 1))
        ha, ma = (int(x) for x in a.split(":"))
        hb, mb = (int(x) for x in b.split(":"))
        if not (0 <= ha < 24 and 0 <= hb < 24 and 0 <= ma < 60 and 0 <= mb < 60):
            return None
        return (ha, ma), (hb, mb)
    except (ValueError, AttributeError):
        return None


def in_window(now, text):
    w = parse_window(text)
    if not w:
        return False
    start, end = w[0][0] * 60 + w[0][1], w[1][0] * 60 + w[1][1]
    cur = now.hour * 60 + now.minute
    if start == end:
        return False
    if start < end:
        return start <= cur < end
    return cur >= start or cur < end       # gece yarısını aşan pencere (23:00-06:00)


def on_ac_power(root="/sys/class/power_supply"):
    """True: prizde / pil yok. False: pilden çalışıyor. None: bilinmiyor."""
    try:
        names = os.listdir(root)
    except OSError:
        return None
    has_battery, mains_online = False, None
    for n in names:
        base = os.path.join(root, n)
        try:
            with open(os.path.join(base, "type")) as f:
                kind = f.read().strip()
        except OSError:
            continue
        if kind == "Battery":
            has_battery = True
        elif kind in ("Mains", "USB", "USB_C", "USB_PD"):
            try:
                with open(os.path.join(base, "online")) as f:
                    if f.read().strip() == "1":
                        mains_online = True
                    elif mains_online is None:
                        mains_online = False
            except OSError:
                pass
    if mains_online:
        return True
    if not has_battery:
        return True
    return False if mains_online is False else None


def user_idle_seconds():
    """Klavye/fare kaç sn'dir kullanılmıyor (xprintidle ile). Bilinmiyorsa None."""
    exe = shutil.which("xprintidle")
    if not exe or not os.environ.get("DISPLAY"):
        return None
    try:
        r = subprocess.run([exe], capture_output=True, text=True, timeout=5)
        return int(r.stdout.strip()) / 1000.0 if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _existing(path):
    path = os.path.abspath(os.path.expanduser(path or "~"))
    while not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def dir_size(path):
    total = 0
    stack = [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def storage_status(cfg):
    """Video klasörünün bulunduğu disk: boş alan, ayrılan pay, kota ve indirilebilir yer (bayt)."""
    vdir = cfg.get("video_dir")
    try:
        free = shutil.disk_usage(_existing(vdir)).free
    except OSError:
        free = 0
    reserve = int(float(cfg.get("storage_reserve_gb") or 0) * GB)
    quota = int(float(cfg.get("video_quota_gb") or 0) * GB)
    used = dir_size(vdir) if os.path.isdir(vdir or "") else 0
    room = free - reserve
    if quota:
        room = min(room, quota - used)
    return {"free": free, "reserve": reserve, "quota": quota, "used": used, "room": max(0, room)}


def try_lock(path):
    """Engellemeyen dosya kilidi; alınamazsa None. Dosya nesnesi açık kaldıkça kilit sürer."""
    try:
        import fcntl
    except ImportError:          # Windows'ta geliştirme
        return True
    os.makedirs(os.path.dirname(path), exist_ok=True)
    f = open(path, "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def ytdlp_updater(min_age):
    """Gerçek güncelleyici: deneme zamanı veri klasöründe tutulur."""
    from config import DATA_DIR
    return auto_update_ytdlp(os.path.join(DATA_DIR, "ytdlp-update.stamp"), min_age)


def fmt_gb(n):
    return ("%.1f GB" % (n / GB)).replace(".", ",")


def auto_allowed(cfg, now, playing, idle_s, ac):
    """Asistanın seçtiği videolar şimdi inebilir mi? (evet/hayır, neden)"""
    if not cfg.get("auto_download"):
        return False, "otomatik indirme kapalı"
    if playing:
        return False, "video oynuyor"
    if cfg.get("dl_require_ac") and ac is False:
        return False, "cihaz şarjda değil"
    if in_window(now, cfg.get("dl_window")):
        return True, "gece penceresi"
    idle_min = int(cfg.get("dl_idle_min") or 0)
    if idle_min > 0 and idle_s is not None and idle_s >= idle_min * 60:
        return True, "cihaz boşta"
    if idle_min > 0 and idle_s is None and not cfg.get("dl_window"):
        return False, "boşta süresi ölçülemiyor (xprintidle kurun)"
    return False, "bekliyor: %s veya %d dk boşta" % (cfg.get("dl_window") or "gece", idle_min)


def item_size(item, cfg):
    if item.get("size_est"):
        return int(item["size_est"])
    est = estimate_size(item.get("duration"), cfg.get("max_height"))
    return est or UNKNOWN_SIZE


def cleanup_watched(db, cfg):
    """İzlenmiş ve N günü geçmiş, bizim indirdiğimiz videoların dosyasını sil. Silinen bayt."""
    days = int(cfg.get("auto_cleanup_days") or 0)
    if days <= 0:
        return 0
    vdir = os.path.realpath(cfg.get("video_dir") or "")
    freed = 0
    for v in db.videos_to_clean(days):
        path = v["path"] or ""
        # Yalnızca uygulamanın indirdiği (YouTube kimliği olan) ve video klasöründeki dosyalar
        if not v["yt_id"] or not os.path.realpath(path).startswith(vdir + os.sep):
            continue
        try:
            size = os.path.getsize(path)
            os.remove(path)
            freed += size
        except FileNotFoundError:
            pass
        except OSError:
            continue
        db.mark_file_deleted(v["id"])     # notlar ve altyazı (asistan için) kalır
    return freed


class FetchManager:
    """Kalıcı indirme sırasını işler. Aynı anda tek indirme.

    post(fn, *args): sonuçları çağıranın thread'ine iletir (GTK'da GLib.idle_add).
    Arayüz tick()'i dakikada bir çağırır; arka plan işi (fetch.py) döngüde çağırır.
    """

    def __init__(self, cfg, db_factory, post=None, job_factory=Job, now=dt.datetime.now,
                 probe_ac=on_ac_power, probe_idle=user_idle_seconds, probe_storage=storage_status,
                 chain=True, gate=None, link=None, net_check=None, clock=time.monotonic, updater=None):
        self.cfg, self.db_factory = cfg, db_factory
        self.db = db_factory()
        self.db.recover_interrupted()     # önceki çalışmada yarıda kalan indirme yeniden sıraya
        # yt-dlp güncelleyici (işçi thread'inde çağrılır). Sahte iş fabrikasıyla (testler) gerçek yt-dlp'ye dokunma.
        if updater is None:
            updater = ytdlp_updater if job_factory is Job else (lambda min_age: False)
        self.updater = updater
        self.post = post or (lambda fn, *a: fn(*a))
        self.job_factory, self.now = job_factory, now
        self.probe_ac, self.probe_idle, self.probe_storage = probe_ac, probe_idle, probe_storage
        self.chain = chain                # bitince sıradakine kendiliğinden geç (arayüz)
        self.gate = gate or (lambda: (True, ""))   # başka süreç indiriyorsa (False, neden)
        self.link = link or (lambda: net.link_up())
        self.net_check = net_check or (lambda: net.online())
        self.clock = clock
        self.net_fails = 0
        self.net_hold_until = 0.0
        self._listener = self._net_changed
        net.on_change(self._listener)
        self.playing = False
        self.force = False                # "Şimdi indir": pencere/boşta şartını yok say
        self.job = None
        self.current = None
        self.thread = None
        self.state = ""
        self.progress = None              # (yüzde, "başlık\nayrıntı") o anki indirme için; yoksa None
        self._paused_for_video = False
        self._last_cleanup = None
        # Geri çağırmalar (çağıranın thread'inde)
        self.on_progress = lambda item, pct, text: None
        self.on_item = lambda item, video_id: None
        self.on_finish = lambda item, ok, err: None
        self.on_state = lambda text: None

    @property
    def busy(self):
        return self.thread is not None

    def _set_state(self, text):
        if text != self.state:
            self.state = text
            self.on_state(text)
        return text

    # -- dışarıdan çağrılanlar -------------------------------------------------------
    def add_manual(self, url):
        url = url.strip()
        if not url:
            return None
        dl_id = self.db.queue_download(url, source="manual", priority=0)
        self.tick()
        return dl_id

    def start_now(self):
        """Sıradakilerin hepsini şartları beklemeden indir (depolama sınırı yine geçerli)."""
        self.force = True
        return self.tick()

    def set_playing(self, playing):
        self.playing = bool(playing)
        cur = self.current
        if playing and cur and cur["source"] != "manual" and not self.force:
            self._paused_for_video = True   # iş henüz başlamadıysa işçi bunu görüp hemen bırakır
            job = self.job
            if job:
                job.cancel()              # .part kalır; sonra kaldığı yerden
            self._set_state("Video oynuyor: arka plan indirmesi durdu")

    def _net_changed(self, ok):
        """core/net bağlantının geldiğini bildirdi (herhangi bir thread'den)."""
        if ok and self.net_hold_until:
            self.post(self._net_back)

    def _net_back(self):
        if self.net_hold_until and not self.thread:
            self.net_hold_until = 0.0
            self.tick()

    def cancel_current(self):
        if self.job:
            self.job.cancel()

    def tick(self):
        """Şartlar uygunsa sıradaki indirmeyi başlat. Durum metnini döndürür."""
        if self.thread:
            return self.state
        now = self.now()
        if not self._last_cleanup or (now - self._last_cleanup).total_seconds() > 3600:
            self._last_cleanup = now
            freed = cleanup_watched(self.db, self.cfg)
            if freed:
                self._set_state("İzlenmiş videolardan %s yer açıldı" % fmt_gb(freed))
        self.db.retry_failed(MAX_ATTEMPTS)
        pending = self.db.pending_downloads()
        if not pending:
            self.force = False
            return self._set_state("Sıra boş")
        ok, why = self.gate()
        if not ok:
            return self._set_state("%d video sırada · %s" % (len(pending), why))
        # Ağ yoksa süreç başlatma (link_up yalnız /sys okur; arayüzü bekletmez)
        if self.link() is False:
            return self._set_state("%d video sırada · ağ bağlantısı yok" % len(pending))
        if self.clock() < self.net_hold_until:
            return self._set_state("%d video sırada · bağlantı bekleniyor (kaldığı yerden sürecek)"
                                   % len(pending))
        manual = [p for p in pending if p["source"] == "manual"]
        if manual:
            candidates = manual
        else:
            if not self.force:
                ok, why = auto_allowed(self.cfg, now, self.playing, self.probe_idle(), self.probe_ac())
                if not ok:
                    return self._set_state("%d video sırada · %s" % (len(pending), why))
            candidates = pending
        st = self.probe_storage(self.cfg)
        for item in candidates:
            if item_size(item, self.cfg) <= st["room"]:
                self._start(item)
                return self.state
        return self._set_state("Yer yok: %d video bekliyor (boş %s, ayrılan %s)" % (
            len(pending), fmt_gb(st["free"]), fmt_gb(st["reserve"])))

    # -- iş ---------------------------------------------------------------------------
    def _start(self, item):
        self.db.set_download_status(item["id"], "downloading")
        self.current = item
        self._paused_for_video = False
        self._set_state("İniyor: %s" % (item["title"] or item["url"])[:60])
        self.thread = threading.Thread(target=self._work, args=(item,), daemon=True)
        self.thread.start()

    def _work(self, item):
        db = self.db_factory()   # sqlite bağlantısı thread'ler arası paylaşılmaz

        def progress(pct, text):
            # ilk satır video adı (oynatma listesinde o anki video), ikinci satır yüzde/boyut/hız/kalan süre
            name = getattr(self.job, "title", "") or item["title"] or item["url"]
            self.post(self._progress, item, pct, "%s\n%s" % (name, text))

        def got_item(info):
            path = info.get("filepath")
            if not path or not os.path.exists(path):
                return
            vid = db.add_video(info.get("title") or item["title"] or os.path.basename(path), path,
                               yt_id=info.get("id"), sub_path=info.get("sub_path"),
                               duration=info.get("duration") or item["duration"] or 0,
                               course=info.get("channel") or item["channel"] or "",
                               topic_id=item["topic_id"])
            db.conn.execute("UPDATE downloads SET video_id=? WHERE id=?", (vid, item["id"]))
            db.conn.commit()
            self.post(self.on_item, item, vid)

        network = updated = False
        try:
            self.job = self.job_factory(item["url"], self.cfg, progress, got_item)
            if self._paused_for_video:
                self.job.cancel()
            if not self._paused_for_video and not self.net_check():
                ok, err, network = False, "ağ bağlantısı yok", True    # boşuna yt-dlp açma
            else:
                updated = not self._paused_for_video and self._update(UPDATE_EVERY)   # haftalık
                ok, err = self.job.run()
                network = bool(getattr(self.job, "network", False))
                # YouTube değişince eski yt-dlp hata verir: yeni sürüm varsa güncelle, bir kez daha dene
                if (not ok and not network and err != "iptal" and not self._paused_for_video
                        and self._update(UPDATE_ON_FAIL)):
                    updated = True
                    self.post(self._set_state, "yt-dlp güncellendi, yeniden deneniyor: %s"
                              % (item["title"] or item["url"])[:60])
                    self.job = self.job_factory(item["url"], self.cfg, progress, got_item)
                    if self._paused_for_video:
                        self.job.cancel()
                    ok, err = self.job.run()
                    network = bool(getattr(self.job, "network", False))
        except Exception as e:     # beklenmeyen hata sırayı kilitlemesin
            ok, err = False, str(e)
        finally:
            db.close()
        self.post(self._finish, item, ok, err, network, updated)

    def _update(self, min_age):
        """yt-dlp güncellemesi (işçi thread'inde; ağ yoksa ya da zamanı gelmediyse hemen döner)."""
        try:
            return bool(self.updater(min_age))
        except Exception:
            return False

    def _progress(self, item, pct, text):
        if self.current is item:          # bitmiş bir işin geç gelen satırı eskisinin üstüne yazmasın
            self.progress = (pct, text)
            self.on_progress(item, pct, text)

    def _finish(self, item, ok, err, network=False, updated=False):
        self.progress = None
        paused = self._paused_for_video
        held = False
        if ok:
            self.db.set_download_status(item["id"], "done")
            self.net_fails, self.net_hold_until = 0, 0.0
        elif network and not paused and err != "iptal":
            # Ağ kopması: hata sayma, sıraya geri koy; bağlantı gelince ya da bekleme bitince sürer
            self.db.set_download_status(item["id"], "queued", "ağ: " + err)
            hold = NET_HOLD[min(self.net_fails, len(NET_HOLD) - 1)]
            self.net_hold_until = self.clock() + hold
            self.net_fails += 1
            held = "busy:%d" % hold if net.server_busy(err) else "net"
        elif paused:
            self.db.set_download_status(item["id"], "queued")   # video bitince sürer
        elif err == "iptal":
            self.db.set_download_status(item["id"], "rejected", "iptal edildi")
        else:
            self.db.set_download_status(item["id"], "failed", err)
        if updated:      # eski sürümle başarısız olanlar yeni sürümle baştan denensin
            self.db.requeue_failed(exclude=None if ok else item["id"])
        self.thread, self.job, self.current = None, None, None
        self._paused_for_video = False
        if held == "net":
            self._set_state("Bağlantı koptu: indirme bekliyor, bağlantı gelince kaldığı yerden sürecek")
        elif held:     # ağ var ama YouTube "çok fazla istek" / sunucu hatası verdi: bekleyip yeniden dene
            self._set_state("YouTube şu an meşgul (%s): %d dk sonra kaldığı yerden yeniden denenecek"
                            % ("çok fazla istek" if "429" in err else "sunucu hatası",
                               max(1, round(int(held[5:]) / 60))))
        else:
            self._set_state("İndirildi: %s" % (item["title"] or "video")[:60] if ok
                            else ("Durdu (video oynuyor)" if paused else "Hata: %s" % err[:80]))
        if updated and not held:
            self._set_state(self.state + " · yt-dlp güncellendi")
        self.on_finish(item, ok, err)
        if self.chain and not paused and not held:
            self.tick()

    def shutdown(self):
        net.off_change(self._listener)
        if self.job:
            self._paused_for_video = True   # kapanırken yarıda kalan, sıraya geri dönsün
            self.job.cancel()
        if self.thread:
            self.thread.join(timeout=5)
        cur = self.current
        if cur:
            self.db.set_download_status(cur["id"], "queued")
        self.db.close()
