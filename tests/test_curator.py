"""Süreli asistan çalışması, hafıza, müfredat düzenleme ve web araştırma testleri: python3 tests/test_curator.py"""
import datetime as dt
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import curator, research  # noqa: E402
from core.ai_agent import RESOURCE_TOOLS, SYLLABUS_TOOLS, TOOLS, ToolRunner  # noqa: E402
from database import Database  # noqa: E402

CFG = {"deepseek_api_key": "test", "curator_per_topic": 1, "curator_auto_queue": True, "max_height": 720,
       "curator_recheck_days": 30, "curator_retry_days": 7}


class MigrationV3Test(unittest.TestCase):
    def test_v2_curriculum_upgrades(self):
        path = os.path.join(tempfile.mkdtemp(), "v2.db")
        c = sqlite3.connect(path)
        c.executescript("""
            CREATE TABLE courses (id INTEGER PRIMARY KEY, name TEXT NOT NULL, term TEXT DEFAULT '',
                sort_order INTEGER DEFAULT 0, created_at TEXT);
            CREATE TABLE topics (id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL, unit TEXT DEFAULT '',
                title TEXT NOT NULL, sort_order INTEGER DEFAULT 0, done INTEGER DEFAULT 0, created_at TEXT);
            INSERT INTO courses(name) VALUES('Fizik'); INSERT INTO topics(course_id, title) VALUES(1, 'Hız');
            PRAGMA user_version=2;""")
        c.close()
        db = Database(path)
        t = db.topics_overview()[0]
        self.assertEqual((t["title"], t["resources"], t["curator_notes"]), ("Hız", 0, ""))
        self.assertIsNone(db.get_course(1)["checked_at"])
        db.close()


class EditToolsTest(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.cid = self.db.add_course("Matematik", "Güz")
        self.a = self.db.add_topic(self.cid, "Limit", "Analiz")
        self.b = self.db.add_topic(self.cid, "Integral", "Analiz")
        self.r = ToolRunner(self.db, {}, CFG)

    def titles(self):
        return [t["title"] for t in self.db.topics_overview(self.cid)]

    def test_add_after_update_archive_reorder(self):
        out = self.r.t_add_topics({"course_id": self.cid, "topics": [
            {"title": "Türev", "unit": "Analiz", "after_topic_id": self.a}, {"title": ""}]})
        self.assertEqual(len(out["added"]), 1)
        self.assertEqual(self.titles(), ["Limit", "Türev", "Integral"])
        self.r.t_update_topics({"changes": [{"topic_id": self.b, "title": "İntegral"}]})
        self.assertEqual(self.titles()[-1], "İntegral")
        self.r.t_archive_topics({"topic_ids": [self.a], "reason": "programda yok"})
        self.assertEqual(self.titles(), ["Türev", "İntegral"])
        self.assertEqual([t["title"] for t in self.db.archived_topics(self.cid)], ["Limit"])
        self.r.t_reorder_topics({"course_id": self.cid, "topic_ids": [self.b]})
        self.assertEqual(self.titles(), ["İntegral", "Türev"])
        # Çıkarılan konu yeniden eklenirse geri gelir, kopyası oluşmaz
        self.r.t_add_topics({"course_id": self.cid, "topics": [{"title": "limit", "unit": "Analiz"}]})
        self.assertIn("Limit", self.titles())
        self.assertEqual(self.db.archived_topics(self.cid), [])
        actions = [h["action"] for h in self.db.curator_history(self.cid)]
        for a in ("konu eklendi", "konu düzeltildi", "konu çıkarıldı", "sıra değişti"):
            self.assertIn(a, actions)
        self.assertGreaterEqual(self.r.counts["edits"], 4)

    def test_resources_and_notes(self):
        self.r.t_add_resource({"topic_id": self.a, "kind": "pdf", "title": "Limit notu",
                               "url": "https://ornek.edu.tr/limit.pdf", "note": "özet"})
        self.r.t_add_resource({"topic_id": self.a, "kind": "pdf", "title": "Limit notu v2",
                               "url": "https://ornek.edu.tr/limit.pdf"})          # aynı bağlantı: güncellenir
        self.r.t_add_resource({"course_id": self.cid, "title": "MEB programı", "url": "https://meb.gov.tr/p.pdf"})
        self.assertEqual([r["title"] for r in self.db.resources_for_topic(self.a)], ["Limit notu v2"])
        self.assertEqual(len(self.db.resources_for_course(self.cid)), 2)
        self.assertIn("error", self.r.t_add_resource({"topic_id": self.a, "title": "x", "url": "javascript:1"}))
        self.r.t_save_course_notes({"course_id": self.cid, "notes": "X serisi", "source": "MEB 2024",
                                    "curriculum_checked": True})
        c = self.db.get_course(self.cid)
        self.assertEqual((c["notes"], c["source"]), ("X serisi", "MEB 2024"))
        self.assertIsNotNone(c["checked_at"])
        d = self.r.t_get_topic_details({"topic_id": self.a})
        self.assertEqual(len(d["resources"]), 1)
        self.assertEqual(self.db.topics_overview(self.cid)[0]["resources"], 1)

    def test_remove_candidate(self):
        d = self.db.queue_download("u", yt_id="q1", topic_id=self.a, source="assistant")
        self.assertTrue(self.r.t_remove_candidate({"download_id": d, "reason": "daha iyisi var"})["ok"])
        self.assertEqual(self.db.get_download(d)["status"], "rejected")
        self.db.set_download_status(d, "done")
        self.assertIn("error", self.r.t_remove_candidate({"download_id": d}))

    def test_tool_sets(self):
        names = {t["function"]["name"] for t in TOOLS}
        self.assertTrue({"web_search", "read_page", "archive_topics", "add_topics"} <= names)
        self.assertNotIn("delete_topic", names)            # asistan konu silemez, yalnız çıkarır
        self.assertEqual({t["function"]["name"] for t in RESOURCE_TOOLS}, {"web_search", "read_page", "add_resource"})
        self.assertIn("save_course_notes", {t["function"]["name"] for t in SYLLABUS_TOOLS})


class PlannerTest(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.cid = self.db.add_course("Kimya")
        self.t1 = self.db.add_topic(self.cid, "Piller")
        self.t2 = self.db.add_topic(self.cid, "Elektroliz")
        self.now = dt.datetime(2026, 12, 12, 12)

    def test_order_and_memory(self):
        nt = lambda **kw: curator.next_task(self.db, CFG, now=self.now, **kw)  # noqa: E731
        self.assertEqual(nt(), ("syllabus", self.cid))                 # önce müfredat kontrolü
        self.db.set_course_meta(self.cid, checked=True)
        self.assertEqual(nt(), ("videos", self.t1))
        self.assertEqual(nt(skip={("videos", self.t1)}), ("videos", self.t2))
        # Video bulunamayan konuya yakın zamanda bakıldıysa atla (retry_days)
        self.db.add_topic_memory(self.t1, "uygun video yok", "video")
        self.assertEqual(nt(), ("videos", self.t2))
        self.db.queue_download("u", yt_id="e1", topic_id=self.t2, source="assistant")
        self.assertEqual(nt(), ("resources", self.t1))
        self.assertEqual(nt(mode="videos"), None)
        self.assertEqual(nt(mode="syllabus"), ("syllabus", self.cid))  # elle istenince her zaman
        self.assertEqual(nt(topic_ids=[self.t1], mode="videos"), ("videos", self.t1))
        later = self.now + dt.timedelta(days=10)
        self.assertEqual(curator.next_task(self.db, CFG, mode="videos", now=later), ("videos", self.t1))

    def test_context_includes_memory(self):
        self.db.add_topic_memory(self.t1, "Denenen aramalar: yt: piller konu anlatımı", "video")
        self.db.set_course_meta(self.cid, notes="Hoca X serisi tercih")
        ctx = curator.topic_context(self.db, self.db.get_topic(self.t1))
        self.assertIn("piller konu anlatımı", ctx)
        self.assertIn("Hoca X serisi", ctx)
        cctx = curator.course_context(self.db, self.db.get_course(self.cid))
        self.assertIn("#%d Piller" % self.t1, cctx)


class FakeAgent:
    """DeepSeek yerine: her işte ToolRunner ile bir şey yapar, sonra özet döndürür."""
    sent = []
    clock = None
    fail = None
    unverified = False

    def __init__(self, cfg, post, db_factory, prompt=None, tools=None, search=None, max_rounds=6):
        self.cfg, self.post, self.db_factory, self.prompt = cfg, post, db_factory, prompt
        self.busy, self.deadline, self.last_runner = False, None, None

    def send(self, msg, ctx, on_delta, on_tool, on_done, on_error):
        FakeAgent.sent.append((msg, ctx["extra"]))
        FakeAgent.clock[0] += 120                        # her iş 2 dk sürsün
        db = self.db_factory()
        r = ToolRunner(db, ctx, self.cfg)
        self.last_runner = r
        if FakeAgent.fail:
            db.close()
            on_error(FakeAgent.fail)
            return True
        if "müfredatını" in msg:
            r.t_save_course_notes({"course_id": 1, "source": "MEB",
                                   "curriculum_checked": not FakeAgent.unverified})
        elif "kaynak" in msg:
            r.queries.append("web: konu pdf")
            tid = int(msg.split("#")[1].split()[0])
            r.t_add_resource({"topic_id": tid, "title": "Ders notu", "url": "https://x.edu.tr/%d" % tid})
        else:
            r.queries.append("yt: konu anlatımı")
        on_delta("Kanal Y uygun, ")
        on_delta("seçildi.")
        db.close()
        on_done(True)
        return True

    def cancel(self):
        pass


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "c.db")
        self.db = Database(self.path)
        self.cid = self.db.add_course("Biyoloji")
        self.topics = [self.db.add_topic(self.cid, "Konu %d" % i) for i in range(4)]
        FakeAgent.sent, FakeAgent.clock, FakeAgent.fail = [], [0], None
        self.logs, self.finished = [], []

    def session(self, minutes, **kw):
        s = curator.Session(CFG, self.db, lambda: Database(self.path), lambda fn, *a: fn(*a), minutes,
                            agent_factory=FakeAgent, clock=lambda: FakeAgent.clock[0], **kw)
        s.on_log = self.logs.append
        s.on_finish = self.finished.append
        return s

    def test_budget_and_resume(self):
        s = self.session(5)                       # 5 dk; her iş 2 dk -> 3 iş, sonra süre dolar
        s.start()
        self.assertEqual(len(FakeAgent.sent), 3)
        self.assertIn("Süre doldu", self.finished[0])
        self.assertIn("müfredatını", FakeAgent.sent[0][0])
        self.assertIsNotNone(self.db.get_course(self.cid)["checked_at"])
        notes = self.db.get_topic(self.topics[0])["curator_notes"]
        self.assertIn("yt: konu anlatımı", notes)
        self.assertIn("Kanal Y uygun", notes)
        # İkinci çalışma kaldığı yerden: müfredat ve ilk iki konu tekrar edilmez, notlar bağlama girer
        FakeAgent.sent = []
        self.session(4).start()
        self.assertIn("#%d" % self.topics[2], FakeAgent.sent[0][0])
        self.db.add_topic_memory(self.topics[0], "ek not", "video")
        self.assertFalse(any("müfredatını" in m for m, _ in FakeAgent.sent))

    def test_previous_notes_reach_agent(self):
        self.db.set_course_meta(self.cid, checked=True)
        self.db.add_topic_memory(self.topics[0], "Denenen aramalar: yt: eski sorgu", "video")
        self.db.conn.execute("UPDATE topics SET videos_at='2020-01-01 00:00:00'")
        self.db.conn.commit()
        self.session(3, mode="videos").start()
        self.assertIn("eski sorgu", FakeAgent.sent[0][1])

    def test_resources_mode_and_stats(self):
        self.db.set_course_meta(self.cid, checked=True)
        self.session(30, mode="resources").start()
        self.assertEqual(len(FakeAgent.sent), 4)
        self.assertIn("4 kaynak eklendi", self.finished[0])
        self.assertIn("Yapılacak iş kalmadı", self.finished[0])
        self.assertIsNotNone(self.db.get_topic(self.topics[0])["resources_at"])

    def test_unverified_syllabus_waits(self):
        FakeAgent.unverified = True
        try:
            self.session(2, mode="all").start()
        finally:
            FakeAgent.unverified = False
        self.assertIsNone(self.db.get_course(self.cid)["checked_at"])
        self.assertIn("müfredat denendi", [h["action"] for h in self.db.curator_history(self.cid)])
        nt = curator.next_task(self.db, CFG)
        self.assertEqual(nt[0], "videos")                  # 7 gün dolmadan yeniden denenmez
        self.assertEqual(curator.next_task(self.db, CFG, mode="syllabus"), ("syllabus", self.cid))

    def test_api_error_stops(self):
        FakeAgent.fail = "DeepSeek bakiyesi yetersiz."
        self.session(30).start()
        self.assertEqual(len(FakeAgent.sent), 1)
        self.assertIn("Durdu", self.finished[0])

    def test_no_key(self):
        s = curator.Session(dict(CFG, deepseek_api_key=""), self.db, None, None, 5, agent_factory=FakeAgent)
        s.on_log = self.logs.append
        self.assertFalse(s.start())
        self.assertIn("anahtarı yok", self.logs[0])


class ResearchTest(unittest.TestCase):
    DDG = '''<div class="result"><a rel="nofollow" class="result__a"
        href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fogmmateryal.eba.gov.tr%2Fkonu%3Fid%3D5&amp;rut=abc">OGM <b>Materyal</b></a>
        <a class="result__snippet" href="#">Limit konu &amp; özet</a></div>
        <div class="result"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Reklam</a></div>
        <div class="result"><a class="result__a" href="https://meb.gov.tr/program.pdf">MEB Program</a>
        <a class="result__snippet">Öğretim programı</a></div>'''

    def test_parse_ddg(self):
        r = research.parse_ddg(self.DDG)
        self.assertEqual([x["url"] for x in r], ["https://ogmmateryal.eba.gov.tr/konu?id=5",
                                                 "https://meb.gov.tr/program.pdf"])
        self.assertEqual(r[0]["title"], "OGM Materyal")
        self.assertEqual(r[0]["snippet"], "Limit konu & özet")

    def test_html_to_text(self):
        title, text = research.html_to_text("<html><head><title>Başlık &amp; X</title><style>a{}</style></head>"
                                            "<body><nav>menü</nav><h1>Limit</h1><p>Tanım<br>ikinci</p>"
                                            "<script>bad()</script></body></html>")
        self.assertEqual(title, "Başlık & X")
        self.assertIn("Limit", text)
        self.assertIn("ikinci", text)
        self.assertNotIn("bad()", text)
        self.assertNotIn("menü", text)

    def test_blocks_local(self):
        for url in ("http://127.0.0.1/x", "http://localhost:8080/", "file:///etc/passwd", "http://192.168.1.1/"):
            with self.assertRaises(research.ResearchError):
                research.read_page(url)

    def test_links_and_filter(self):
        research._cache.clear()
        page = ('<html><title>Programlar</title><body><form><a href="ProgramDetay.aspx?PID=1">MATEMATİK DERSİ</a>'
                '<a href="/dosya/fizik.pdf">Fizik programı</a><a href="javascript:void(0)">x</a>'
                '<a href="mailto:a@b.c">posta</a></form></body></html>').encode()
        orig = research._get
        research._get = lambda url, data=None, timeout=30, headers=None: (page, "text/html", url)
        try:
            p = research.read_page("https://mufredat.meb.gov.tr/Programlar.aspx")
            self.assertEqual(p["links"][0]["url"], "https://mufredat.meb.gov.tr/dosya/fizik.pdf")  # PDF önce
            self.assertEqual(len(p["links"]), 2)
            self.assertIn("MATEMATİK", p["text"])                  # <form> içi metin atılmaz (ASP.NET)
            f = research.read_page("https://mufredat.meb.gov.tr/Programlar.aspx", link_filter="matematik")
            self.assertEqual([x["url"] for x in f["links"]],
                             ["https://mufredat.meb.gov.tr/ProgramDetay.aspx?PID=1"])
        finally:
            research._get = orig
            research._cache.clear()

    def test_search_fallback_and_brave(self):
        calls = []

        def fake(url, data=None, timeout=30, headers=None):
            calls.append((url.split("?")[0], headers or {}))
            if "duckduckgo" in url:
                return b"<html>anomaly challenge</html>", "text/html", url
            if "wikipedia" in url:
                return (rb'{"query":{"search":[{"title":"T\u00fcrev","snippet":"<b>t\u00fcrev</b> tan\u0131m"}]}}',
                        "application/json", url)
            return (b'{"web":{"results":[{"title":"MEB","url":"https://meb.gov.tr/a.pdf","description":"d"}]}}',
                    "application/json", url)
        orig = research._get
        research._get = fake
        research._blocked_until.clear()
        try:
            out = research.search("türev", 5, {})
            self.assertEqual(out["engine"], "wikipedia")
            self.assertEqual(out["results"][0]["url"], "https://tr.wikipedia.org/wiki/T%C3%BCrev")
            self.assertIn("engelledi", out["note"])
            out = research.search("türev", 5, {"brave_api_key": "k"})
            self.assertEqual((out["engine"], out["results"][0]["url"]), ("brave", "https://meb.gov.tr/a.pdf"))
            self.assertEqual(calls[-1][1].get("X-Subscription-Token"), "k")
        finally:
            research._get = orig

    def test_norm_url(self):
        self.assertEqual(research.norm_url("https://mufredat.meb.gov.tr/Dosyalar/1-Matematik (1-4) DÖP.pdf"),
                         "https://mufredat.meb.gov.tr/Dosyalar/1-Matematik%20(1-4)%20D%C3%96P.pdf")
        self.assertEqual(research.norm_url("https://a.org/x?q=a b&p=1"), "https://a.org/x?q=a%20b&p=1")
        self.assertEqual(research.norm_url("https://a.org/%C3%96"), "https://a.org/%C3%96")

    def test_paging(self):
        research._cache.clear()
        orig = research._get
        research._get = lambda url, data=None, timeout=30, headers=None: (("<p>" + "a" * 7000 + "</p>").encode(),
                                                            "text/html; charset=utf-8", url)
        try:
            p1 = research.read_page("https://ornek.org/u")
            self.assertEqual((len(p1["text"]), p1["next_offset"]), (6000, 6000))
            research._get = None                 # ikinci parça önbellekten gelmeli
            p2 = research.read_page("https://ornek.org/u", p1["next_offset"])
            self.assertIsNone(p2["next_offset"])
            research._cache["https://ornek.org/t"] = ("t", "x" * 5000 + "12. SINIF KONULARI" + "y" * 900
                                                      + "12. sınıf sonu", [])
            f = research.read_page("https://ornek.org/t", find="12. sınıf")
            self.assertTrue(f["found"])
            self.assertEqual(f["offset"], 4800)
            self.assertEqual([m["offset"] for m in f["matches"]], [4800, 5718])
            self.assertEqual(research.read_page("https://ornek.org/t", 5001, find="12. sınıf")["offset"], 5718)
            self.assertFalse(research.read_page("https://ornek.org/t", find="13. sınıf")["found"])
        finally:
            research._get = orig
            research._cache.clear()


if __name__ == "__main__":
    unittest.main(verbosity=1)
