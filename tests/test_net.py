"""Ağ kesintisine dayanıklılık testleri: python3 tests/test_net.py"""
import http.server
import json
import os
import queue
import socket
import sys
import tempfile
import threading
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import ai_agent, curator, downloader, fetcher, net  # noqa: E402
from core.ai_agent import Agent, ToolRunner  # noqa: E402
from database import Database  # noqa: E402


def fake_sys(ifaces, default_route):
    d = tempfile.mkdtemp()
    sysnet = os.path.join(d, "net")
    for name, state in ifaces.items():
        os.makedirs(os.path.join(sysnet, name))
        with open(os.path.join(sysnet, name, "operstate"), "w") as f:
            f.write(state + "\n")
    route = os.path.join(d, "route")
    with open(route, "w") as f:
        f.write("Iface\tDestination\tGateway\n")
        f.write("wlan0\t%s\t0102A8C0\n" % ("00000000" if default_route else "0002A8C0"))
    return sysnet, route


class NetStateTest(unittest.TestCase):
    def tearDown(self):
        net.mark(True)

    def test_link_up(self):
        self.assertTrue(net.link_up(*fake_sys({"lo": "unknown", "wlan0": "up"}, True)))
        self.assertFalse(net.link_up(*fake_sys({"lo": "unknown", "wlan0": "down"}, True)))
        self.assertFalse(net.link_up(*fake_sys({"wlan0": "up"}, False)))       # DHCP bekleniyor
        self.assertIsNone(net.link_up("/yok/boyle/bir/yer"))

    def test_transient(self):
        self.assertTrue(net.is_transient(urllib.error.URLError(socket.timeout("timed out"))))
        self.assertTrue(net.is_transient(urllib.error.URLError(socket.gaierror(-3, "Temporary failure"))))
        self.assertTrue(net.is_transient(ConnectionResetError(104, "reset")))
        self.assertTrue(net.is_transient(urllib.error.HTTPError("u", 503, "x", {}, None)))
        self.assertFalse(net.is_transient(urllib.error.HTTPError("u", 401, "x", {}, None)))
        self.assertFalse(net.is_transient(ValueError("bozuk json")))
        self.assertTrue(net.looks_network("ERROR: Unable to download webpage: <urlopen error timed out>"))
        self.assertFalse(net.looks_network("Video unavailable. This video is private"))
        self.assertFalse(net.looks_network("Unable to download webpage: HTTP Error 404: Not Found"))
        self.assertTrue(net.looks_network("Unable to download webpage: HTTP Error 503: Service Unavailable"))

    def test_server_busy_is_not_offline(self):
        sub429 = "Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests"
        self.assertTrue(net.looks_network(sub429))            # yeniden denenir (deneme hakkı düşmez)
        self.assertTrue(net.server_busy(sub429))
        self.assertFalse(net.offline_error(sub429))           # ama "bağlantı yok" sayılmaz
        self.assertTrue(net.server_busy(urllib.error.HTTPError("u", 503, "x", {}, None)))
        self.assertFalse(net.offline_error(urllib.error.HTTPError("u", 503, "x", {}, None)))
        self.assertTrue(net.offline_error("ERROR: <urlopen error timed out>"))
        self.assertTrue(net.offline_error(urllib.error.URLError(socket.gaierror(-3, "Temporary failure"))))
        self.assertFalse(net.offline_error("HTTP Error 404: Not Found"))
        self.assertFalse(net.offline_error(ValueError("bozuk json")))

    def test_retry_on_busy_keeps_online(self):
        net.mark(True)
        tries = []

        def fn():
            tries.append(1)
            if len(tries) == 1:
                raise urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
            return "ok"
        self.assertEqual(net.retry(fn, sleep=lambda s: None, check=lambda: True), "ok")
        self.assertEqual(len(tries), 2)
        self.assertTrue(net.known())

    def test_online_cache_and_listener(self):
        seen, calls = [], []
        net.on_change(seen.append)
        try:
            self.assertFalse(net.online(max_age=0, probe=lambda: calls.append(1) or False, link=lambda: True))
            self.assertFalse(net.online(probe=lambda: calls.append(1) or True, link=lambda: True))  # önbellek
            self.assertEqual(len(calls), 1)
            self.assertFalse(net.online(max_age=0, probe=lambda: 1 / 0, link=lambda: False))       # yoklamasız
            self.assertTrue(net.online(max_age=0, probe=lambda: True, link=lambda: None))
        finally:
            net.off_change(seen.append)
        self.assertEqual(seen[-2:], [False, True])

    def test_wait_online(self):
        t = [0.0]
        states = iter([False, False, False, True])
        waits = []
        ok = net.wait_online(300, check=lambda: next(states), on_wait=waits.append,
                             sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
        self.assertTrue(ok)
        self.assertEqual(len(waits), 3)
        self.assertGreater(t[0], 5)                       # 2 + 3.2 + 5.1 sn artan aralık
        t[0] = 0.0
        self.assertFalse(net.wait_online(10, check=lambda: False,
                                         sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0]))
        self.assertFalse(net.wait_online(10, cancelled=lambda: True, check=lambda: False))

    def test_retry(self):
        tries = []

        def flaky():
            tries.append(1)
            if len(tries) < 3:
                raise urllib.error.URLError(ConnectionResetError(104, "reset"))
            return "ok"
        self.assertEqual(net.retry(flaky, check=lambda: True, sleep=lambda s: None), "ok")
        self.assertEqual(len(tries), 3)
        with self.assertRaises(ValueError):            # ağ dışı hata beklemeden yükselir
            net.retry(lambda: int("x"), check=lambda: True, sleep=lambda s: None)


# -- indirme sırası --------------------------------------------------------------------
class NetJob:
    script = []        # her çalıştırmada (ok, hata, ağ_mı)
    runs = 0

    def __init__(self, url, cfg, on_progress=None, on_item=None):
        self.network = False

    def cancel(self):
        pass

    def run(self):
        ok, err, self.network = NetJob.script[NetJob.runs]
        NetJob.runs += 1
        return ok, err


class FetchNetTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.path = os.path.join(d, "f.db")
        self.db = Database(self.path)
        self.dl = self.db.queue_download("https://y/watch?v=a", yt_id="a", source="manual")
        self.calls = queue.Queue()
        self.t = [1000.0]
        self.link = [True]
        self.online = [True]
        NetJob.runs = 0

    def tearDown(self):
        self.db.close()

    def mgr(self):
        import datetime as dt
        return fetcher.FetchManager(
            {"video_dir": tempfile.mkdtemp(), "max_height": 720}, lambda: Database(self.path),
            post=lambda fn, *a: self.calls.put((fn, a)), job_factory=NetJob,
            now=lambda: dt.datetime(2026, 1, 1, 15), probe_ac=lambda: True, probe_idle=lambda: 0,
            probe_storage=lambda cfg: {"free": 10 ** 12, "reserve": 0, "quota": 0, "used": 0, "room": 10 ** 12},
            link=lambda: self.link[0], net_check=lambda: self.online[0], clock=lambda: self.t[0])

    def drain(self, m):
        while m.busy:
            fn, a = self.calls.get(timeout=5)
            fn(*a)
        while not self.calls.empty():
            fn, a = self.calls.get_nowait()
            fn(*a)

    def row(self):
        return self.db._one("SELECT * FROM downloads WHERE id=?", (self.dl,))

    def test_network_drop_requeues_without_penalty_and_resumes(self):
        NetJob.script = [(False, "Unable to download: timed out", True), (True, "", False)]
        m = self.mgr()
        m.tick()
        self.drain(m)
        r = self.row()
        self.assertEqual((r["status"], r["attempts"]), ("queued", 0))      # hata sayılmadı
        self.assertIn("bağlantı", m.tick())                                 # bekleme süresi dolmadı
        self.assertFalse(m.busy)
        net.mark(False)
        net.mark(True)                                                      # bağlantı geldi bildirimi
        self.drain(m)
        self.drain(m)
        self.assertEqual(self.row()["status"], "done")
        self.assertEqual(NetJob.runs, 2)
        m.shutdown()

    def test_no_link_does_not_start(self):
        NetJob.script = [(True, "", False)]
        self.link[0] = False
        m = self.mgr()
        self.assertIn("ağ bağlantısı yok", m.tick())
        self.assertFalse(m.busy)
        self.link[0] = True
        self.online[0] = False                     # arayüz var ama internet yok: yt-dlp hiç açılmaz
        m.tick()
        self.drain(m)
        self.assertEqual(NetJob.runs, 0)
        self.assertEqual(self.row()["status"], "queued")
        self.online[0] = True
        self.t[0] += 61                            # bekleme bitti
        m.tick()
        self.drain(m)
        self.assertEqual(self.row()["status"], "done")
        m.shutdown()

    def test_youtube_busy_waits_without_going_offline(self):
        NetJob.script = [(False, "Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests",
                          True), (True, "", False)]
        net.mark(True)
        m = self.mgr()
        m.tick()
        self.drain(m)
        r = self.row()
        self.assertEqual((r["status"], r["attempts"]), ("queued", 0))
        self.assertIn("meşgul (çok fazla istek): 1 dk sonra", m.state)
        self.assertTrue(net.known())                    # üstteki "Bağlantı yok" yanmamalı
        self.t[0] += 61
        m.tick()
        self.drain(m)
        self.assertEqual(self.row()["status"], "done")
        m.shutdown()

    def test_real_error_still_counts(self):
        NetJob.script = [(False, "Video unavailable", False)]
        m = self.mgr()
        m.tick()
        self.drain(m)
        r = self.row()
        self.assertEqual((r["status"], r["attempts"]), ("failed", 1))
        m.shutdown()


class StallTest(unittest.TestCase):
    def test_stalled_download_is_killed_as_network(self):
        old = (downloader.STALL_S, downloader.WATCH_EVERY, downloader.find_ytdlp, downloader.build_command)
        downloader.STALL_S, downloader.WATCH_EVERY = 1, 0.2
        downloader.find_ytdlp = lambda: sys.executable
        downloader.build_command = lambda y, u, c: [sys.executable, "-c", "import time; time.sleep(30)"]
        try:
            job = downloader.Job("u", {"video_dir": tempfile.mkdtemp()})
            ok, err = job.run()
        finally:
            downloader.STALL_S, downloader.WATCH_EVERY, downloader.find_ytdlp, downloader.build_command = old
            net.mark(True)
        self.assertFalse(ok)
        self.assertTrue(job.network)
        self.assertIn("takıldı", err)

    def test_job_429_marks_busy_not_offline(self):
        old = (downloader.find_ytdlp, downloader.build_command)
        downloader.find_ytdlp = lambda: sys.executable
        downloader.build_command = lambda y, u, c: [sys.executable, "-c", "import sys; print(\"ERROR: Unable to "
                                                    "download video subtitles for 'en': HTTP Error 429: Too Many "
                                                    "Requests\"); sys.exit(1)"]
        net.mark(True)
        try:
            ok, err = downloader.Job("u", {"video_dir": tempfile.mkdtemp()}).run()
        finally:
            downloader.find_ytdlp, downloader.build_command = old
        self.assertFalse(ok)
        self.assertIn("429", err)
        self.assertTrue(net.known())

    def test_command_has_retry_flags(self):
        cmd = downloader.build_command("yt-dlp", "u", {"video_dir": "/tmp", "max_height": 720})
        for flag in ("--socket-timeout", "--fragment-retries", "--retry-sleep", "--continue", "--ignore-errors"):
            self.assertIn(flag, cmd)


# -- DeepSeek akışı: kopmada turu yeniden iste -------------------------------------------
def _sse(chunks, done=True):
    return "".join("data: %s\n\n" % json.dumps(c) for c in chunks) + ("data: [DONE]\n\n" if done else "")


GOOD = _sse([{"choices": [{"delta": {"content": "Tamam."}}]},
             {"choices": [{"delta": {}, "finish_reason": "stop"}]}])
CUT = _sse([{"choices": [{"delta": {"content": "Yar"}}]}], done=False)     # [DONE] gelmeden biten akış


class Flaky(http.server.BaseHTTPRequestHandler):
    plan = []
    hits = 0

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        step = Flaky.plan[min(Flaky.hits, len(Flaky.plan) - 1)]
        Flaky.hits += 1
        if step == "drop":                     # bağlantıyı yanıt vermeden kapat
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        if step == "503":
            self.send_response(503)
            self.end_headers()
            return
        payload = (GOOD if step == "ok" else CUT).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *a):
        pass


class AgentNetTest(unittest.TestCase):
    def setUp(self):
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Flaky)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.cfg = {"deepseek_api_key": "test", "deepseek_model": "deepseek-chat", "ai_max_history": 16,
                    "deepseek_base_url": "http://127.0.0.1:%d" % self.srv.server_port}
        self.dbpath = os.path.join(tempfile.mkdtemp(), "t.db")
        Flaky.hits = 0
        self.old = (net.online, ai_agent.time.sleep)
        self.online = [True]
        net.online = lambda max_age=0, **k: self.online[0]
        ai_agent.time.sleep = lambda s: None

    def tearDown(self):
        net.online, ai_agent.time.sleep = self.old
        self.srv.shutdown()
        self.srv.server_close()
        net.mark(True)

    def ask(self, agent=None):
        agent = agent or Agent(self.cfg, lambda fn, *a: fn(*a), lambda: Database(self.dbpath))
        ev, done = [], threading.Event()
        agent.send("merhaba", {}, lambda t: ev.append(("d", t)), lambda *a: None,
                   lambda ch: (ev.append(("done", None)), done.set()),
                   lambda m: (ev.append(("err", m)), done.set()))
        self.assertTrue(done.wait(10))
        return ev, agent

    def test_drop_cut_and_503_are_retried(self):
        Flaky.plan = ["drop", "cut", "503", "ok"]
        ev, agent = self.ask()
        self.assertEqual(ev[-1], ("done", None))
        self.assertEqual(Flaky.hits, 4)
        self.assertEqual(agent.history[-1]["content"], "Tamam.")
        self.assertIn("yarıda kesildi", "".join(t for k, t in ev if k == "d"))

    def test_gives_up_when_network_stays_down(self):
        Flaky.plan = ["drop"]
        self.online[0] = False
        old_wait = net.wait_online
        net.wait_online = lambda *a, **k: False
        try:
            ev, agent = self.ask()
        finally:
            net.wait_online = old_wait
        self.assertEqual(ev[-1][0], "err")
        self.assertIn("Bağlantı kurulamadı", ev[-1][1])
        self.assertEqual(agent.history, [])            # başarısız tur geçmişe yazılmaz

    def test_on_net_and_offline_time(self):
        Flaky.plan = ["drop", "ok"]
        agent = Agent(self.cfg, lambda fn, *a: fn(*a), lambda: Database(self.dbpath))
        notes = []
        agent.on_net = notes.append
        agent.deadline = 10 ** 9
        self.online[0] = False
        old_wait = net.wait_online

        def wait(*a, **k):
            self.online[0] = True
            return True
        net.wait_online = wait
        try:
            ev, _ = self.ask(agent)
        finally:
            net.wait_online = old_wait
        self.assertEqual(ev[-1], ("done", None))
        self.assertTrue(notes[0] and notes[-1] is None)
        self.assertGreater(agent.deadline, 10 ** 9 - 1)

    def test_network_tool_waits_and_retries(self):
        r = ToolRunner(Database(":memory:"), {}, {}, search=None)
        results = iter([([], "ERROR: Unable to download API page: <urlopen error timed out>"),
                        ([{"yt_id": "x", "title": "T", "channel": "C", "duration_min": 20, "views": 1,
                           "url": "u"}], "")])
        r.search = lambda q, n: next(results)
        waited = []
        r.wait_net = lambda: waited.append(1) or True
        out = r.run("search_videos", {"query": "türev"})
        self.assertEqual(out[0]["yt_id"], "x")
        self.assertEqual(waited, [1])
        self.assertEqual(r.queries, ["yt: türev", "yt: türev"])


# -- süreli çalışma: beklenen süre bütçeden düşülmez -----------------------------------
class SessionNetTest(unittest.TestCase):
    def test_offline_time_is_not_counted(self):
        t = [0.0]
        db = Database(":memory:")
        s = curator.Session({"deepseek_api_key": "x"}, db, lambda: db, lambda fn, *a: fn(*a), budget_min=5,
                            clock=lambda: t[0])
        s.started, s.running = 0.0, True
        t[0] = 60
        s._net("Bağlantı koptu; bağlantı bekleniyor…")
        self.assertTrue(s.waiting_net)
        t[0] = 60 + 600                                  # 10 dk ağ yok
        self.assertEqual(round(s.remaining()), 240)      # süre durdu
        s._net(None)
        t[0] = 60 + 600 + 30
        self.assertEqual(round(s.remaining()), 210)
        self.assertEqual(round(s.offline), 600)

    def test_network_error_does_not_mark_topic_done(self):
        db = Database(":memory:")
        cid = db.add_course("Mat")
        tid = db.add_topic(cid, "Türev")
        s = curator.Session({"deepseek_api_key": "x"}, db, lambda: db, lambda fn, *a: fn(*a))
        s.task = ("resources", tid)
        s._remember(error="Bağlantı kurulamadı: ağ 10 dk boyunca gelmedi")
        self.assertIsNone(db.get_topic(tid)["resources_at"])
        s._remember(error="model geçersiz yanıt verdi")
        self.assertIsNotNone(db.get_topic(tid)["resources_at"])


if __name__ == "__main__":
    unittest.main()
