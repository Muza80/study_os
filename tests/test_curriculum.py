"""Müfredat, indirme sırası ve zamanlayıcı testleri (GTK gerektirmez): python3 tests/test_curriculum.py"""
import datetime as dt
import os
import queue
import sqlite3
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import fetcher  # noqa: E402
from core.ai_agent import CURATOR_TOOLS, TOOLS, ToolRunner  # noqa: E402
from core.curriculum import parse_outline  # noqa: E402
from core.downloader import estimate_size, normalize_search  # noqa: E402
from database import Database  # noqa: E402

GB = 1024 ** 3


def write(path, data):
    with open(path, "wb" if isinstance(data, bytes) else "w") as f:
        f.write(data)
CFG = {"auto_download": True, "dl_window": "01:00-07:00", "dl_idle_min": 10, "dl_require_ac": True,
       "storage_reserve_gb": 2, "video_quota_gb": 0, "auto_cleanup_days": 0, "max_height": 720,
       "curator_per_topic": 1, "curator_auto_queue": True, "video_dir": tempfile.gettempdir()}


class MigrationTest(unittest.TestCase):
    def test_v1_database_upgrades(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        c = sqlite3.connect(path)
        c.executescript("""CREATE TABLE videos (id INTEGER PRIMARY KEY, yt_id TEXT UNIQUE, title TEXT NOT NULL,
            path TEXT NOT NULL, sub_path TEXT, duration REAL DEFAULT 0, position REAL DEFAULT 0,
            completed INTEGER DEFAULT 0, course TEXT DEFAULT '', sort_order INTEGER DEFAULT 0,
            added_at TEXT DEFAULT (datetime('now','localtime')));
            INSERT INTO videos(title, path) VALUES('eski', '/x.mp4'); PRAGMA user_version=1;""")
        c.close()
        db = Database(path)
        v = db.list_videos()[0]
        self.assertEqual(v["title"], "eski")
        self.assertIsNone(v["topic_id"])
        self.assertEqual(v["file_deleted"], 0)
        self.assertEqual(db.list_courses(), [])
        db.close()


class CurriculumDbTest(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")

    def test_courses_topics_overview(self):
        m = self.db.add_course("Matematik", "2026 Bahar")
        self.assertEqual(self.db.add_course("Matematik", "2026 Bahar"), m)     # yinelenmez
        f = self.db.add_course("Fizik", "2026 Bahar")
        t1 = self.db.add_topic(m, "Limit", "Analiz")
        t2 = self.db.add_topic(m, "Türev", "Analiz")
        self.assertEqual(self.db.add_topic(m, "limit", "Analiz"), t1)
        self.db.add_topic(f, "Kuvvet")
        ov = self.db.topics_overview()
        self.assertEqual([t["title"] for t in ov], ["Limit", "Türev", "Kuvvet"])
        self.db.add_video("Limit 1", "/v/l.mp4", yt_id="aaa", topic_id=t1)
        self.db.queue_download("u", yt_id="bbb", topic_id=t2, source="assistant")
        ov = {t["id"]: t for t in self.db.topics_overview(m)}
        self.assertEqual((ov[t1]["ready"], ov[t2]["queued"]), (1, 1))
        self.assertEqual([t["title"] for t in self.db.topics_without_videos()], ["Kuvvet"])
        self.db.set_topic_done(t2, True)
        self.assertTrue(self.db.get_topic(t2)["done"])
        self.db.delete_course(m)
        self.assertEqual([t["title"] for t in self.db.topics_overview()], ["Kuvvet"])

    def test_queue_dedupe_and_order(self):
        c = self.db.add_course("Ders")
        a = self.db.add_topic(c, "Birinci")
        b = self.db.add_topic(c, "İkinci")
        d2 = self.db.queue_download("u2", yt_id="y2", topic_id=b, source="assistant")
        d1 = self.db.queue_download("u1", yt_id="y1", topic_id=a, source="assistant")
        self.assertEqual(self.db.queue_download("u1", yt_id="y1", topic_id=a), d1)   # aynı video tek kayıt
        m = self.db.queue_download("http://elle", source="manual", priority=0)
        self.assertEqual([p["id"] for p in self.db.pending_downloads()], [m, d1, d2])
        self.db.add_video("var", "/v.mp4", yt_id="y9")
        self.assertIsNone(self.db.queue_download("u9", yt_id="y9"))                  # zaten indirilmiş
        self.db.set_download_status(d1, "failed", "ağ")
        self.assertEqual(self.db.get_download(d1)["attempts"], 1)
        self.db.retry_failed(3, after_min=0)
        self.assertEqual(self.db.get_download(d1)["status"], "queued")
        st = self.db.queue_stats()
        self.assertEqual(st["n"], 3)

    def test_reopen_keeps_downloading_until_recover(self):
        path = os.path.join(tempfile.mkdtemp(), "s.db")
        db = Database(path)
        d = db.queue_download("u", yt_id="z")
        db.set_download_status(d, "downloading")
        other = Database(path)       # başka bir thread bağlantı açtı: inen video "sırada"ya dönmemeli
        self.assertEqual(db.get_download(d)["status"], "downloading")
        self.assertEqual(db.pending_downloads(), [])
        other.close()
        db.close()
        db = Database(path)          # çökmeden sonra: indirme yöneticisi açılınca yeniden sıraya
        db.recover_interrupted()
        self.assertEqual(db.get_download(d)["status"], "queued")
        db.close()

    def test_requeue_failed_after_update(self):
        d1 = self.db.queue_download("u1", yt_id="a")
        d2 = self.db.queue_download("u2", yt_id="b")
        d3 = self.db.queue_download("u3", yt_id="c")
        for d in (d1, d2, d3):
            for _ in range(3):
                self.db.set_download_status(d, "failed", "eski sürüm")
        self.db.requeue_failed(exclude=d3)
        for d in (d1, d2):
            r = self.db.get_download(d)
            self.assertEqual((r["status"], r["attempts"], r["error"]), ("queued", 0, ""))
        self.assertEqual(self.db.get_download(d3)["status"], "failed")


class OutlineTest(unittest.TestCase):
    def test_parse(self):
        text = """# Limit ve Süreklilik
1. Limit kavramı
2) Soldan ve sağdan limit
2. Ünite: Türev
  a) Türevin tanımı
İntegral:
• Belirsiz integral
Olasılık
    Koşullu olasılık
Tekrar
1. Limit kavramı"""
        got = parse_outline(text)
        self.assertEqual(got, [
            ("Limit ve Süreklilik", "Limit kavramı"), ("Limit ve Süreklilik", "Soldan ve sağdan limit"),
            ("Türev", "Türevin tanımı"), ("İntegral", "Belirsiz integral"), ("Olasılık", "Koşullu olasılık"),
            ("", "Tekrar"), ("", "Limit kavramı")])
        self.assertEqual(parse_outline(""), [])


class PolicyTest(unittest.TestCase):
    def test_window(self):
        self.assertTrue(fetcher.in_window(dt.datetime(2026, 1, 1, 2, 0), "01:00-07:00"))
        self.assertFalse(fetcher.in_window(dt.datetime(2026, 1, 1, 8, 0), "01:00-07:00"))
        self.assertTrue(fetcher.in_window(dt.datetime(2026, 1, 1, 23, 30), "23:00-06:00"))   # gece yarısını aşar
        self.assertTrue(fetcher.in_window(dt.datetime(2026, 1, 1, 5, 0), "23:00-06:00"))
        self.assertFalse(fetcher.in_window(dt.datetime(2026, 1, 1, 12, 0), "23:00-06:00"))
        self.assertFalse(fetcher.in_window(dt.datetime(2026, 1, 1, 2, 0), ""))

    def test_auto_allowed(self):
        night, day = dt.datetime(2026, 1, 1, 3), dt.datetime(2026, 1, 1, 15)
        self.assertTrue(fetcher.auto_allowed(CFG, night, False, 0, True)[0])
        self.assertFalse(fetcher.auto_allowed(CFG, night, True, 9999, True)[0])      # video oynuyor
        self.assertFalse(fetcher.auto_allowed(CFG, night, False, 9999, False)[0])    # pilde
        self.assertTrue(fetcher.auto_allowed(CFG, night, False, 0, None)[0])         # pil bilinmiyor (masaüstü)
        self.assertFalse(fetcher.auto_allowed(CFG, day, False, 60, True)[0])
        self.assertTrue(fetcher.auto_allowed(CFG, day, False, 900, True)[0])         # 15 dk boşta
        self.assertFalse(fetcher.auto_allowed(dict(CFG, auto_download=False), night, False, 0, True)[0])

    def test_power_supply(self):
        root = tempfile.mkdtemp()
        for name, typ, online in (("AC", "Mains", "0"), ("BAT0", "Battery", None)):
            os.makedirs(os.path.join(root, name))
            write(os.path.join(root, name, "type"), typ + "\n")
            if online is not None:
                write(os.path.join(root, name, "online"), online + "\n")
        self.assertFalse(fetcher.on_ac_power(root))
        write(os.path.join(root, "AC", "online"), "1\n")
        self.assertTrue(fetcher.on_ac_power(root))
        self.assertIsNot(fetcher.on_ac_power(os.path.join(root, "yok")), False)   # bilinmiyor: engellemez
        os.makedirs(os.path.join(root, "bos"))
        self.assertTrue(fetcher.on_ac_power(os.path.join(root, "bos")))          # pil yok: prizde

    def test_estimates(self):
        self.assertEqual(estimate_size(0), 0)
        self.assertGreater(estimate_size(600, 720), estimate_size(600, 360))
        data = {"entries": [
            {"id": "a", "title": "Limit konu anlatımı", "channel": "Hoca", "duration": 900, "view_count": 5},
            {"id": "b", "title": "#shorts", "duration": 40},
            {"id": "c", "title": "canlı", "duration": 3600, "live_status": "is_live"},
            {"id": "d", "title": "süresiz"}]}
        r = normalize_search(data)
        self.assertEqual([x["yt_id"] for x in r], ["a"])
        self.assertEqual(r[0]["duration_min"], 15.0)
        self.assertTrue(r[0]["url"].endswith("v=a"))


class FakeJob:
    """yt-dlp yerine: dosya yazıp bilgi döndürür ya da iptal bekler."""
    created = []
    block = None

    def __init__(self, url, cfg, on_progress, on_item):
        self.url, self.cfg, self.on_progress, self.on_item = url, cfg, on_progress, on_item
        self.cancelled = threading.Event()
        FakeJob.created.append(self)

    def run(self):
        if FakeJob.block is not None:
            FakeJob.block.wait(5)
            if self.cancelled.is_set():
                return False, "iptal"
        self.on_progress(50.0, "yarı")
        path = os.path.join(self.cfg["video_dir"], "v_%d.mp4" % len(FakeJob.created))
        write(path, b"x" * 10)
        vid = self.url.rsplit("=", 1)[-1]
        self.on_item({"filepath": path, "id": vid, "title": "Video " + vid, "duration": 600})
        return True, ""

    def cancel(self):
        self.cancelled.set()
        if FakeJob.block is not None:
            FakeJob.block.set()


class FetchManagerTest(unittest.TestCase):
    def setUp(self):
        FakeJob.created, FakeJob.block = [], None
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "f.db")
        self.cfg = dict(CFG, video_dir=self.dir)
        self.db = Database(self.path)
        c = self.db.add_course("Ders")
        self.topic = self.db.add_topic(c, "Konu")
        self.clock = dt.datetime(2026, 1, 1, 15, 0)     # gündüz: pencere dışı
        self.idle = 0
        self.room = 50 * GB
        self.events = []
        self.calls = queue.Queue()     # arayüz thread'i yerine: işçi sonuçları burada işlenir

    def mgr(self, **kw):
        m = fetcher.FetchManager(
            self.cfg, lambda: Database(self.path), post=lambda fn, *a: self.calls.put((fn, a)),
            job_factory=FakeJob, now=lambda: self.clock,
            probe_ac=lambda: True, probe_idle=lambda: self.idle,
            probe_storage=lambda cfg: {"free": self.room + 2 * GB, "reserve": 2 * GB, "quota": 0,
                                       "used": 0, "room": self.room},
            **dict({"link": lambda: True, "net_check": lambda: True}, **kw))
        m.on_finish = lambda item, ok, err: self.events.append((item["id"], ok, err))
        return m

    def wait(self, m):
        """İş bitip sonucu (ana thread'de) işlenene kadar olay kuyruğunu boşalt."""
        while m.busy:
            fn, a = self.calls.get(timeout=5)
            fn(*a)
        while not self.calls.empty():
            fn, a = self.calls.get_nowait()
            fn(*a)

    def test_progress_carries_title_and_clears_after(self):
        self.db.queue_download("https://y/watch?v=p1", yt_id="p1", title="Türev giriş", topic_id=self.topic,
                               source="manual", size_est=GB)
        m = self.mgr()
        seen = []
        m.on_progress = lambda item, pct, text: seen.append((pct, text, m.progress))
        m.tick()
        self.wait(m)
        self.assertEqual(seen, [(50.0, "Türev giriş\nyarı", (50.0, "Türev giriş\nyarı"))])
        self.assertIsNone(m.progress)

    def test_assistant_waits_for_idle_then_downloads_into_topic(self):
        d = self.db.queue_download("https://y/watch?v=k1", yt_id="k1", topic_id=self.topic, source="assistant",
                                   size_est=GB)
        m = self.mgr()
        self.assertIn("bekliyor", m.tick())
        self.assertFalse(m.busy)
        self.idle = 20 * 60
        m.tick()
        self.wait(m)
        self.assertEqual(self.events, [(d, True, "")])
        self.assertEqual(self.db.get_download(d)["status"], "done")
        vids = self.db.videos_for_topic(self.topic)
        self.assertEqual([v["yt_id"] for v in vids], ["k1"])
        self.assertEqual(self.db.get_download(d)["video_id"], vids[0]["id"])
        m.shutdown()

    def test_manual_goes_first_and_ignores_window(self):
        self.db.queue_download("https://y/watch?v=a1", yt_id="a1", topic_id=self.topic, source="assistant")
        m = self.mgr(chain=False)
        mid = m.add_manual("https://y/watch?v=m1")
        self.wait(m)
        self.assertEqual(self.events[0][0], mid)
        self.assertEqual(m.tick() and len(FakeJob.created), 1)    # asistanınki gündüz beklemede
        m.shutdown()

    def test_storage_limit(self):
        self.db.queue_download("https://y/watch?v=b1", yt_id="b1", source="assistant", size_est=5 * GB)
        self.room = 1 * GB
        self.clock = dt.datetime(2026, 1, 1, 3, 0)
        m = self.mgr()
        self.assertIn("Yer yok", m.tick())
        self.assertFalse(m.busy)
        self.room = 10 * GB
        m.tick()
        self.wait(m)
        self.assertEqual(len(self.events), 1)
        m.shutdown()

    def test_playback_pauses_and_requeues(self):
        FakeJob.block = threading.Event()
        d = self.db.queue_download("https://y/watch?v=p1", yt_id="p1", source="assistant")
        self.clock = dt.datetime(2026, 1, 1, 3, 0)
        m = self.mgr(chain=False)
        m.tick()
        self.assertTrue(m.busy)
        m.set_playing(True)
        self.wait(m)
        self.assertEqual(self.db.get_download(d)["status"], "queued")
        self.assertIn("video oynuyor", m.tick())
        m.set_playing(False)
        FakeJob.block = None
        m.tick()
        self.wait(m)
        self.assertEqual(self.db.get_download(d)["status"], "done")
        m.shutdown()

    def test_gate_blocks(self):
        self.db.queue_download("https://y/watch?v=g1", yt_id="g1", source="manual", priority=0)
        m = self.mgr(gate=lambda: (False, "başka süreç"))
        self.assertIn("başka süreç", m.tick())
        self.assertFalse(m.busy)
        m.shutdown()

    def test_cleanup_watched(self):
        p = os.path.join(self.dir, "w.mp4")
        write(p, b"y" * 100)
        outside = os.path.join(tempfile.mkdtemp(), "o.mp4")
        write(outside, b"y")
        v1 = self.db.add_video("izlendi", p, yt_id="w1")
        v2 = self.db.add_video("dışarıda", outside, yt_id="w2")
        v3 = self.db.add_video("yerel", p + ".local", yt_id=None)
        for v in (v1, v2, v3):
            self.db.set_completed(v, True)
        old = (dt.datetime.now() - dt.timedelta(days=10)).isoformat(timespec="seconds")
        self.db.conn.execute("UPDATE videos SET completed_at=?", (old,))
        self.db.conn.commit()
        self.assertEqual(fetcher.cleanup_watched(self.db, dict(self.cfg, auto_cleanup_days=0)), 0)
        freed = fetcher.cleanup_watched(self.db, dict(self.cfg, auto_cleanup_days=7))
        self.assertEqual(freed, 100)
        self.assertFalse(os.path.exists(p))
        self.assertTrue(os.path.exists(outside))
        self.assertEqual(self.db.get_video(v1)["file_deleted"], 1)
        self.assertEqual(self.db.get_video(v2)["file_deleted"], 0)
        # Silinen video yeniden sıraya alınabilir
        self.assertIsNotNone(self.db.queue_download("u", yt_id="w1"))


class CuratorToolsTest(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        c = self.db.add_course("Matematik")
        self.topic = self.db.add_topic(c, "Limit")
        self.results = [{"yt_id": "v1", "title": "Limit anlatım", "channel": "Hoca", "duration_min": 20.0,
                         "views": 10, "url": "https://www.youtube.com/watch?v=v1"},
                        {"yt_id": "v2", "title": "Limit 2", "channel": "Hoca", "duration_min": 12.0,
                         "views": 3, "url": "https://www.youtube.com/watch?v=v2"}]
        self.runner = ToolRunner(self.db, {}, CFG, search=lambda q, n: (self.results, ""))

    def test_tool_schemas(self):
        names = {t["function"]["name"] for t in TOOLS}
        for n in ("list_curriculum", "add_curriculum", "search_videos", "select_videos", "get_storage_status"):
            self.assertIn(n, names)
        self.assertEqual({t["function"]["name"] for t in CURATOR_TOOLS},
                         {"search_videos", "select_videos", "get_storage_status", "remove_candidate"})

    def test_search_and_select(self):
        r = self.runner.t_search_videos({"query": "limit konu anlatımı"})
        self.assertEqual([x["yt_id"] for x in r], ["v1", "v2"])
        out = self.runner.t_select_videos({"topic_id": self.topic, "videos": [
            {"yt_id": "v1", "reason": "tam konu"}, {"yt_id": "v2"}]})
        self.assertEqual(out["added"], ["Limit anlatım"])        # konu başına 1 (curator_per_topic)
        q = self.db.pending_downloads()
        self.assertEqual(len(q), 1)
        self.assertEqual((q[0]["source"], q[0]["topic_id"], q[0]["reason"]), ("assistant", self.topic, "tam konu"))
        self.assertGreater(q[0]["size_est"], 0)

    def test_rejects_unseen_ids(self):
        out = self.runner.t_select_videos({"topic_id": self.topic, "videos": [{"yt_id": "uydurma"}]})
        self.assertEqual(out["added"], [])
        self.assertEqual(self.db.pending_downloads(), [])
        self.assertIn("error", self.runner.t_select_videos({"topic_id": 999, "videos": []}))

    def test_suggest_mode(self):
        r = ToolRunner(self.db, {}, dict(CFG, curator_auto_queue=False), search=lambda q, n: (self.results, ""))
        r.t_search_videos({"query": "x"})
        r.t_select_videos({"topic_id": self.topic, "videos": [{"yt_id": "v2"}]})
        self.assertEqual(self.db.pending_downloads(), [])
        self.assertEqual(self.db.queue_stats()["suggested"], 1)

    def test_add_and_list_curriculum(self):
        out = self.runner.t_add_curriculum({"course": "Fizik", "term": "Bahar", "topics": [
            {"unit": "Mekanik", "title": "Hız"}, {"unit": "Mekanik", "title": "İvme"}, {"title": ""}]})
        self.assertEqual(out["topics_added"], 2)
        lst = self.runner.t_list_curriculum({})
        fizik = next(c for c in lst if c["course"] == "Fizik")
        self.assertEqual([t["title"] for t in fizik["topics"]], ["Hız", "İvme"])
        st = self.runner.t_get_storage_status({})
        self.assertIn("downloadable_gb", st)


if __name__ == "__main__":
    unittest.main(verbosity=1)
