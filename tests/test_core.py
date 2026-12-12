"""GTK gerektirmeyen çekirdek testleri: python3 tests/test_core.py"""
import datetime as dt
import http.server
import json
import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import srs  # noqa: E402
from core.ai_agent import Agent, ToolRunner, read_transcript  # noqa: E402
from core.downloader import build_command, find_subtitle, parse_line, progress_text  # noqa: E402
from database import Database  # noqa: E402


class SrsTest(unittest.TestCase):
    def test_progression(self):
        d = dt.date(2026, 1, 1)
        ef, iv, reps, due = srs.review(2.5, 0, 0, srs.GOOD, d)
        self.assertEqual((iv, reps, due), (1, 1, "2026-01-02"))
        ef, iv, reps, due = srs.review(ef, iv, reps, srs.GOOD, d)
        self.assertEqual(iv, 6)
        ef, iv, reps, due = srs.review(ef, iv, reps, srs.GOOD, d)
        self.assertEqual(iv, 15)

    def test_again_resets(self):
        ef, iv, reps, due = srs.review(2.5, 15, 3, srs.AGAIN)
        self.assertEqual((iv, reps), (0, 0))
        self.assertGreaterEqual(ef, srs.MIN_EF)
        self.assertEqual(due, dt.date.today().isoformat())

    def test_ef_floor(self):
        ef = 2.5
        for _ in range(20):
            ef = srs.review(ef, 1, 1, srs.AGAIN)[0]
        self.assertEqual(ef, srs.MIN_EF)


class DbTest(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")

    def test_videos_notes(self):
        vid = self.db.add_video("Türev 1", "/v/a.mp4", yt_id="abc", duration=600)
        self.assertEqual(self.db.add_video("Türev 1 (yeni)", "/v/a.mp4", yt_id="abc"), vid)  # tekrar eklenmez
        self.db.add_note("limit tanımı", vid, 42.5)
        self.db.add_note("zincir kuralı", vid, 12.0)
        notes = self.db.notes_for_video(vid)
        self.assertEqual([n["ts"] for n in notes], [12.0, 42.5])
        self.assertEqual(self.db.search_notes("zincir")[0]["video"], "Türev 1 (yeni)")
        self.db.save_position(vid, 120, 600)
        self.assertEqual(self.db.get_video(vid)["position"], 120)
        self.db.delete_video(vid)
        self.assertEqual(self.db.notes_for_video(vid), [])   # ON DELETE CASCADE

    def test_cards(self):
        cid = self.db.add_card("2+2?", "4", "Mat")
        self.assertEqual(self.db.count_due(), 1)
        self.assertEqual(self.db.review_card(cid, srs.GOOD), 1)
        self.assertEqual(self.db.count_due(), 0)
        self.assertEqual(self.db.summary()["reviews_today"], 1)
        self.assertEqual(self.db.decks()[0]["deck"], "Mat")

    def test_events_and_streak(self):
        t = dt.date.today()
        self.db.add_event(t.isoformat(), "Sınav", "exam")
        self.assertIn(t.day, self.db.days_with_events(t.year, t.month))
        self.assertEqual(len(self.db.upcoming_exams()), 1)
        for i in range(3):
            day = dt.datetime.combine(t - dt.timedelta(days=i), dt.time(12))
            self.db.log_session(15 * 60, started_at=day)
        self.assertEqual(self.db.streak(), 3)
        self.assertIsNone(self.db.log_session(10))       # 30 sn altı kaydedilmez


class DownloaderTest(unittest.TestCase):
    def test_parse(self):
        ev = parse_line("PROG  45.0%|12345678|25000000|1234567.8|42|avc1.64001F|Ders 1 | Türev\n")
        self.assertEqual(ev[0], "progress")
        self.assertAlmostEqual(ev[1], 45.0)
        self.assertEqual(ev[2], "%45 · 12,3 / 25,0 MB · 1,2 MB/s · kalan 0:42")
        self.assertEqual(ev[3], "Ders 1 | Türev")          # başlıktaki "|" bozmasın
        # ses parçası ayrıca iner; bilinmeyen alanlar (NA) yazılmaz, yüzde baytlardan hesaplanır
        ev = parse_line("PROG NA|1500000|3000000|NA|NA|none|Ders 1")
        self.assertAlmostEqual(ev[1], 50.0)
        self.assertEqual(ev[2], "%50 · 1,5 / 3,0 MB · ses")
        ev = parse_line("PROG  N/A%|NA|NA|NA|NA|NA|Ders")
        self.assertEqual((ev[1], ev[2]), (0.0, "%0"))
        # gerçek yt-dlp çıktısı: altyazının başlığı yok; kalan süre 0 yazılmaz
        ev = parse_line("PROG 100.0%|41234|41234|410000.5|NA|NA|NA")
        self.assertEqual((ev[2], ev[3]), ("%100 · 41 / 41 KB · 410 KB/s · altyazı", ""))
        ev = parse_line("PROG  84.7%|8387584|9897613|7701650.6|0|avc1.42001E|Karekök")
        self.assertEqual(ev[2], "%84 · 8,4 / 9,9 MB · 7,7 MB/s")
        ev = parse_line('DONE {"id": "x", "title": "T", "duration": 10, "filepath": "/a.mp4", "channel": null}')
        self.assertEqual(ev[1]["id"], "x")
        self.assertEqual(parse_line("ERROR: [youtube] nope")[0], "error")
        self.assertIsNone(parse_line("[download] something"))

    def test_progress_text(self):
        self.assertEqual(progress_text(100.0, 25e6, 25e6, 2e6, 0), "%100 · 25,0 / 25,0 MB · 2,0 MB/s")
        self.assertEqual(progress_text(3.2, 9e5, 1.5e9, 85e3, 4000),
                         "%3 · 900 KB / 1,5 GB · 85 KB/s · kalan 1 sa 06 dk")
        self.assertEqual(progress_text(10, 1e6, None, None, 75), "%10 · 1,0 MB · kalan 1:15")
        self.assertEqual(progress_text(60, 180e6, 300e6), "%60 · 180 / 300 MB")

    def test_command_forces_h264(self):
        cmd = build_command("yt-dlp", "https://y/v", {"video_dir": "/tmp/v", "max_height": 720,
                                                       "sub_langs": "tr.*"})
        fmt = cmd[cmd.index("-f") + 1]
        self.assertTrue(fmt.startswith("bv*[vcodec^=avc1][height<=720]") or fmt.startswith("b[vcodec^=avc1]"))
        self.assertEqual(cmd[-1], "https://y/v")

    def test_subtitle_preference(self):
        d = tempfile.mkdtemp()
        base = os.path.join(d, "Ders [abc]")
        for ext in (".en.srt", ".tr.srt", ".mp4"):
            open(base + ext, "w").close()
        self.assertTrue(find_subtitle(base + ".mp4").endswith(".tr.srt"))


SRT = """1
00:00:01,000 --> 00:00:03,000
Merhaba <b>arkadaşlar</b>

2
00:00:03,000 --> 00:00:05,000
Merhaba <b>arkadaşlar</b>

3
00:00:40,000 --> 00:00:42,000
Türevin tanımı
"""


class TranscriptTest(unittest.TestCase):
    def test_read(self):
        p = os.path.join(tempfile.mkdtemp(), "a.tr.srt")
        with open(p, "w", encoding="utf-8") as f:
            f.write(SRT)
        txt = read_transcript(p)
        self.assertEqual(txt.count("Merhaba arkadaşlar"), 1)
        self.assertIn("[0:40] Türevin tanımı", txt)


# -- Sahte DeepSeek sunucusu: akışlı araç çağrısı + ikinci turda metin ---------------
def _sse(chunks):
    return "".join("data: %s\n\n" % json.dumps(c) for c in chunks) + "data: [DONE]\n\n"


ROUND1 = _sse([
    {"choices": [{"delta": {"role": "assistant", "content": ""}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                                            "function": {"name": "add_flashcards", "arguments": ""}}]}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {
        "arguments": '{"deck": "Mat", "cards": [{"front": "türev?", '}}]}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {
        "arguments": '"back": "değişim hızı"}, {"front": "2+2", "back": "4"}]}'}}]}}]},
    {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
])
ROUND2 = _sse([{"choices": [{"delta": {"content": "Tamam, "}}]},
               {"choices": [{"delta": {"content": "2 kart ekledim."}}]},
               {"choices": [{"delta": {}, "finish_reason": "stop"}]}])


class FakeHandler(http.server.BaseHTTPRequestHandler):
    bodies = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeHandler.bodies.append(body)
        payload = (ROUND1 if len(FakeHandler.bodies) == 1 else ROUND2).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *a):
        pass


class AgentTest(unittest.TestCase):
    def test_stream_tool_loop(self):
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        dbpath = os.path.join(tempfile.mkdtemp(), "t.db")
        cfg = {"deepseek_api_key": "test", "deepseek_base_url": "http://127.0.0.1:%d" % srv.server_port,
               "deepseek_model": "deepseek-chat", "ai_max_history": 16}
        events, done = [], threading.Event()
        agent = Agent(cfg, lambda fn, *a: fn(*a), lambda: Database(dbpath))
        agent.send("kart çıkar", {}, lambda t: events.append(("delta", t)),
                   lambda n, *a: events.append(("tool", n)),
                   lambda ch: (events.append(("done", ch)), done.set()),
                   lambda m: (events.append(("err", m)), done.set()))
        self.assertTrue(done.wait(10))
        srv.shutdown()
        self.assertIn(("tool", "add_flashcards"), events)
        self.assertEqual(events[-1], ("done", True))
        self.assertEqual("".join(t for k, t in events if k == "delta"), "Tamam, 2 kart ekledim.")
        db = Database(dbpath)
        self.assertEqual(db.decks()[0]["total"], 2)
        # ikinci istekte tool sonucu doğru id ile gönderilmiş olmalı
        msgs = FakeHandler.bodies[1]["messages"]
        self.assertEqual(msgs[-2]["tool_calls"][0]["id"], "call_1")
        self.assertEqual(msgs[-1]["role"], "tool")
        self.assertEqual(msgs[-1]["tool_call_id"], "call_1")
        self.assertEqual(json.loads(msgs[-1]["content"])["added"], 2)
        self.assertEqual([m["role"] for m in agent.history], ["user", "assistant", "tool", "assistant"])

    def test_tool_errors_do_not_crash(self):
        r = ToolRunner(Database(":memory:"), {})
        self.assertIn("error", r.run("add_event", {"date": "yarın", "title": "x"}))
        self.assertIn("error", r.run("nope", {}))
        self.assertIn("error", r.run("get_notes", {}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
