#!/usr/bin/env python3
"""Arka plan indirmesi: uygulama kapalıyken indirme sırasını işler (GTK yüklemez, ~20 MB RAM).

cron her 15 dakikada bir çalıştırır (install.sh kurar):
    */15 * * * * DISPLAY=:0 $HOME/.local/bin/study-os --fetch
Kurallar uygulamadakiyle aynıdır (core/fetcher.py): gece penceresi veya cihaz boştayken, şarjdayken,
yer ayrıldıktan sonra. Uygulama açıksa hiçbir şey yapmaz; çalışırken uygulama açılırsa indirmeyi
bırakıp çıkar (yarım dosya .part olarak kalır, uygulama kaldığı yerden sürdürür).
"""
import datetime as dt
import os
import queue
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import BACKUP_DIR, DATA_DIR, Config  # noqa: E402
from core import fetcher  # noqa: E402
from database import Database, daily_backup  # noqa: E402

POLL = 5            # sn: indirme sürerken uygulama açıldı mı / video oynuyor mu kontrolü
MAX_RUN = 6 * 3600  # tek çalışmada en fazla 6 saat (cron zaten yeniden başlatır)
LOG_MAX = 200 * 1024


def log(msg):
    path = os.path.join(DATA_DIR, "fetch.log")
    try:
        if os.path.exists(path) and os.path.getsize(path) > LOG_MAX:   # günlük şişmesin
            os.replace(path, path + ".1")
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except OSError:
        pass
    if sys.stdout.isatty():
        print(msg)


def gui_running():
    """Uygulama app.lock'u tutuyor mu?"""
    lock = fetcher.try_lock(os.path.join(DATA_DIR, "app.lock"))
    if lock is None:
        return True
    if lock is not True:
        lock.close()
    return False


def idle_probe():
    """Grafik oturum yoksa (kimse giriş yapmamış) cihaz boştadır; varsa xprintidle'a sor."""
    disp = os.environ.get("DISPLAY", "")
    num = disp.split(":")[-1].split(".")[0] if ":" in disp else ""
    if not num or not os.path.exists("/tmp/.X11-unix/X" + num):
        return float("inf")
    return fetcher.user_idle_seconds()


def backup(cfg):
    try:
        db = Database()
        try:
            for p in daily_backup(db, [BACKUP_DIR, cfg.get("backup_dir")]):
                log("yedek alındı: " + p)
        finally:
            db.close()
    except Exception as e:
        log("yedek alınamadı: %s" % e)


def main(argv):
    once = "--once" in argv          # test için: tek tik
    force = "--now" in argv          # şartları bekleme (yer sınırı yine geçerli)
    if gui_running():
        return 0                     # uygulama açıksa yedeği ve indirmeyi o yapar
    cfg = Config()
    backup(cfg)                      # uygulama hiç açılmasa da günlük yedek alınsın
    dl_lock = fetcher.try_lock(os.path.join(DATA_DIR, "download.lock"))
    if dl_lock is None:
        return 0                     # başka bir arka plan indirmesi sürüyor
    if not cfg.get("auto_download") and not force:
        db = Database()
        manual = [p for p in db.pending_downloads() if p["source"] == "manual"]
        db.close()
        if not manual:
            return 0
    # İndirme thread'inin sonuçları bu (ana) thread'de işlenir: sqlite bağlantısı thread'ler arası paylaşılmaz
    calls = queue.Queue()
    mgr = fetcher.FetchManager(cfg, Database, post=lambda fn, *a: calls.put((fn, a)),
                               chain=False, probe_idle=idle_probe)
    mgr.on_state = log
    stats = {"ok": 0, "stop": False}

    def finished(item, ok, err):
        stats["ok"] += 1 if ok else 0
    mgr.on_finish = finished

    def on_signal(*_):
        stats["stop"] = True
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, on_signal)

    mgr.force = force
    started = time.time()
    try:
        while not stats["stop"] and time.time() - started < MAX_RUN:
            mgr.tick()
            if not mgr.busy:
                break                # şartlar uygun değil ya da sıra boş: cron sonra yine dener
            while mgr.busy:
                try:
                    fn, a = calls.get(timeout=POLL)
                    fn(*a)
                    continue
                except queue.Empty:
                    pass
                if stats["stop"] or gui_running():
                    log("uygulama açıldı / durduruldu: indirme bırakılıyor (kaldığı yerden sürer)")
                    stats["stop"] = True
                    break
            if once:
                break
    finally:
        mgr.shutdown()               # yarım kalan iş sıraya geri döner
        if stats["ok"]:
            log("%d video indirildi" % stats["ok"])
        dl_lock.close() if dl_lock is not True else None
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
