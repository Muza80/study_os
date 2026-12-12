"""Müfredat asistanının süreli çalışması (GTK'ya bağımlı değil).

Uygulama asistana bir süre verir (ör. 15 dk). Asistan bu sürede iş listesindeki sıradaki işleri tek tek yapar:
  1. müfredat kontrolü  — dersin konu listesini resmi programla karşılaştırır, gerekirse düzeltir
  2. video seçimi       — videosu olmayan (ya da adayı başarısız olan) konulara video seçer
  3. kaynak araştırması — kaynağı olmayan konulara web'den kaynak ekler
Her iş kısa, bağımsız bir sohbet turudur. Süreklilik veritabanındaki hafızadan gelir: her işten sonra
yapılan aramalar, seçimler ve asistanın özeti konuya / derse not olarak yazılır ve bir sonraki çalışmada
asistana verilir. Böylece her seferinde sıfırdan başlamaz, kaldığı yerden sürer ve öncekini geliştirir.
Süre dolunca yeni iş başlatılmaz; süren iş en geç birkaç dakika içinde biter.
"""
import datetime as dt
import time

from core import net
from core.ai_agent import (CURATOR_PROMPT, CURATOR_TOOLS, RESOURCE_PROMPT, RESOURCE_TOOLS, SYLLABUS_PROMPT,
                           SYLLABUS_TOOLS, Agent)

KINDS = {"syllabus": "müfredat kontrolü", "videos": "video seçimi", "resources": "kaynak araştırması"}
MODES = [("all", "Her şey"), ("videos", "Yalnız videolar"), ("resources", "Yalnız kaynaklar"),
         ("syllabus", "Müfredatı kontrol et")]
TASK_GRACE = 180          # sn: süre dolduktan sonra süren işe tanınan ek süre (sonra kesilir)
MAX_ROUNDS = {"syllabus": 18, "videos": 6, "resources": 7}


def _older_than(stamp, days, now):
    if not stamp:
        return True
    try:
        t = dt.datetime.fromisoformat(stamp)
    except ValueError:
        return True
    return (now - t).total_seconds() > days * 86400


def next_task(db, cfg, mode="all", course_id=None, topic_ids=None, skip=(), now=None):
    """Sıradaki iş: (tür, kimlik) ya da None. Her seferinde veritabanından yeniden hesaplanır,
    böylece müfredat değişince (konu eklendi/çıkarıldı) liste kendiliğinden güncellenir."""
    now = now or dt.datetime.now()
    skip = set(skip)
    recheck = int(cfg.get("curator_recheck_days") or 30)
    retry = int(cfg.get("curator_retry_days") or 7)
    if topic_ids:                                            # elle seçilen konular: koşulsuz
        kind = "resources" if mode == "resources" else "videos"
        for tid in topic_ids:
            if (kind, tid) not in skip:
                return kind, tid
        return None
    courses = [c for c in db.list_courses() if not course_id or c["id"] == course_id]
    if mode in ("all", "syllabus"):
        for c in courses:
            if ("syllabus", c["id"]) in skip:
                continue
            if mode == "syllabus":
                return "syllabus", c["id"]
            # Doğrulanamayan müfredat her çalışmada baştan okunmasın: retry_days sonra yeniden denenir
            tried = db.last_curator_action(c["id"], "müfredat denendi")
            if _older_than(c["checked_at"], recheck, now) and _older_than(tried, retry, now):
                return "syllabus", c["id"]
    if mode in ("all", "videos"):
        for c in courses:
            for t in db.topics_overview(c["id"]):
                if ("videos", t["id"]) in skip or t["done"]:
                    continue
                has = t["ready"] or t["watched"] or t["queued"] or t["suggested"]
                if not has and _older_than(t["videos_at"], retry if t["videos_at"] else 0, now):
                    return "videos", t["id"]
    if mode in ("all", "resources"):
        for c in courses:
            for t in db.topics_overview(c["id"]):
                if ("resources", t["id"]) in skip or t["done"] or t["resources"]:
                    continue
                if _older_than(t["resources_at"], retry if t["resources_at"] else 0, now):  # kaynak yoksa
                    return "resources", t["id"]
    return None


def topic_context(db, t):
    """Konu görevinde asistana verilen bağlam: konu, ders notları, hafıza, mevcut videolar/kaynaklar."""
    course = db.get_course(t["course_id"])
    lines = ["Konu #%d: %s" % (t["id"], t["title"]), "Ders #%d: %s %s" % (course["id"], course["name"],
                                                                       course["term"] or "")]
    if t["unit"]:
        lines.append("Ünite: %s" % t["unit"])
    if course["notes"]:
        lines.append("Ders notları: %s" % course["notes"][:600])
    chans = db.course_channels(course["id"])
    if chans:
        lines.append("Bu derste seçilen kanallar: %s" % ", ".join(chans))
    vids = db.videos_for_topic(t["id"])
    if vids:
        lines.append("Mevcut videolar: " + "; ".join(
            "%s%s" % (v["title"][:80], " (izlendi)" if v["completed"] else "") for v in vids))
    cands = [d for d in db.downloads_for_topic(t["id"]) if d["status"] != "done"]
    if cands:
        lines.append("İndirme adayları: " + "; ".join(
            "#%d %s [%s, %s]%s" % (d["id"], (d["title"] or d["url"])[:70], d["channel"] or "?", d["status"],
                                   (" hata: " + d["error"][:60]) if d["status"] == "failed" and d["error"] else "")
            for d in cands))
    res = db.resources_for_topic(t["id"])
    if res:
        lines.append("Mevcut kaynaklar: " + "; ".join("%s (%s)" % (r["title"][:60], r["url"][:80]) for r in res))
    if t["curator_notes"]:
        lines.append("Önceki çalışma notların:\n" + t["curator_notes"][-1500:])
    else:
        lines.append("Önceki çalışma notu yok (ilk kez bakılıyor).")
    return "\n".join(lines)


def course_context(db, course):
    lines = ["Ders #%d: %s %s" % (course["id"], course["name"], course["term"] or "")]
    if course["source"]:
        lines.append("Önceki kontrolde kullanılan kaynak: %s (tarih %s)" % (course["source"],
                                                                         course["checked_at"] or "?"))
    if course["notes"]:
        lines.append("Ders notları: %s" % course["notes"][:1000])
    unit = None
    rows = []
    for t in db.topics_overview(course["id"]):
        if t["unit"] != unit:
            unit = t["unit"]
            rows.append("  [%s]" % (unit or "ünitesiz"))
        flags = []
        if t["done"]:
            flags.append("tamamlandı")
        if t["ready"] or t["queued"]:
            flags.append("videolu")
        rows.append("  #%d %s%s" % (t["id"], t["title"], " (" + ", ".join(flags) + ")" if flags else ""))
    lines.append("Şu anki konu listesi:\n" + ("\n".join(rows) if rows else "  (boş)"))
    arch = db.archived_topics(course["id"])
    if arch:
        lines.append("Daha önce çıkarılan konular: " + ", ".join(t["title"] for t in arch[:30]))
    hist = db.curator_history(course["id"], 8)
    if hist:
        lines.append("Son değişiklikler: " + "; ".join("%s %s: %s" % (h["at"][:10], h["action"], h["detail"][:60])
                                                       for h in hist))
    return "\n".join(lines)


class Session:
    """Bir süreli çalışma. post(fn, *args): sonuçları arayüz thread'ine taşır.

    Arayüz birkaç saniyede bir check() çağırır (kalan süreyi gösterir, süre aşımında işi keser)."""

    def __init__(self, cfg, db, db_factory, post, budget_min=15, mode="all", course_id=None, topic_ids=None,
                 agent_factory=Agent, clock=time.monotonic, search=None):
        self.cfg, self.db, self.db_factory, self.post = cfg, db, db_factory, post
        self.budget = max(1, int(budget_min)) * 60
        self.mode, self.course_id, self.topic_ids = mode, course_id, list(topic_ids or [])
        self.agent_factory, self.clock, self.search = agent_factory, clock, search
        self.started = None
        self.offline = 0.0          # bağlantı beklenen süre: bütçeden düşülmez
        self.wait_since = None      # şu an bağlantı bekleniyorsa başlangıcı
        self.agent = None
        self.task = None
        self.skip = set()
        self.running = False
        self.stopped = False
        self.text = []
        self.stats = {"tasks": 0, "videos": 0, "resources": 0, "edits": 0, "errors": 0}
        # Geri çağırmalar (arayüz thread'inde)
        self.on_log = lambda text: None
        self.on_tool = lambda name, args: None
        self.on_changed = lambda: None
        self.on_finish = lambda summary: None

    # -- dışarıdan -------------------------------------------------------------------
    def start(self):
        if not self.cfg.get("deepseek_api_key"):
            self.on_log("DeepSeek API anahtarı yok. Ayarlar sekmesinden ekleyin.")
            self.on_finish("")
            return False
        self.started = self.clock()
        self.running = True
        self.on_log("Asistana %d dakika verildi. Önceki notlarından devam ediyor." % (self.budget // 60))
        self._next()
        return True

    def used(self):
        """Çalışılan süre (sn): bağlantı beklenen süre sayılmaz."""
        if self.started is None:
            return 0.0
        now = self.clock()
        waiting = now - self.wait_since if self.wait_since is not None else 0.0
        return now - self.started - self.offline - waiting

    @property
    def waiting_net(self):
        return self.wait_since is not None

    def remaining(self):
        return max(0, self.budget - self.used())

    def stop(self):
        self.stopped = True
        if self.agent and self.agent.busy:
            self.agent.cancel()
        elif self.running:
            self._finish("Durduruldu.")

    def check(self):
        """Süre + ek süre aşıldıysa süren işi kes."""
        if self.running and self.agent and self.agent.busy and not self.waiting_net and \
                self.used() > self.budget + TASK_GRACE:
            self.on_log("  süre aşıldı, iş kesiliyor")
            self.stopped = True
            self.agent.cancel()
        return self.remaining()

    # -- iş döngüsü -----------------------------------------------------------------
    def _next(self):
        if self.stopped:
            return self._finish("Durduruldu.")
        if self.remaining() <= 0:
            return self._finish("Süre doldu; kalan işler bir sonraki çalışmada kaldığı yerden sürecek.")
        task = next_task(self.db, self.cfg, self.mode, self.course_id, self.topic_ids, self.skip)
        if not task:
            return self._finish("Yapılacak iş kalmadı.")
        self.skip.add(task)
        kind, ident = task
        if kind == "syllabus":
            course = self.db.get_course(ident)
            title, ctx = course["name"], course_context(self.db, course)
            msg = "Ders #%d (“%s”) müfredatını kontrol et ve gerekiyorsa güncelle." % (ident, course["name"])
            prompt, tools = SYLLABUS_PROMPT, SYLLABUS_TOOLS
        else:
            t = self.db.get_topic(ident)
            if not t or t["archived"]:
                return self._next()
            title, ctx = t["title"], topic_context(self.db, t)
            if kind == "videos":
                msg = "Konu #%d (“%s”) için video seçimini yap ya da geliştir." % (t["id"], t["title"])
                prompt, tools = CURATOR_PROMPT, CURATOR_TOOLS
            else:
                msg = "Konu #%d (“%s”) için kaynak araştır ve ekle." % (t["id"], t["title"])
                prompt, tools = RESOURCE_PROMPT, RESOURCE_TOOLS
        self.task = task
        self.text = []
        self.stats["tasks"] += 1
        self.on_log("\n[%s · kalan %d dk] %s" % (KINDS[kind], round(self.remaining() / 60), title))
        self.agent = self.agent_factory(self.cfg, self.post, self.db_factory, prompt=prompt, tools=tools,
                                        search=self.search, max_rounds=MAX_ROUNDS[kind])
        self.agent.deadline = self.clock() + max(60, self.remaining())   # turlar arası süre kontrolü
        self.agent.on_net = self._net
        self.agent.on_reset = lambda: self.text.clear()
        self.agent.net_wait = max(1, int(self.cfg.get("net_wait_min") or 10)) * 60
        ok = self.agent.send(msg, {"extra": ctx}, self._delta, self._tool, self._done, self._error)
        if not ok:
            self._finish("Asistan başlatılamadı.")

    def _net(self, note):
        """Asistan bağlantı bekliyor (note) ya da bağlantı geldi (None)."""
        if note:
            if self.wait_since is None:
                self.wait_since = self.clock()
                self.on_log("  ⟳ %s (bu süre asistanın süresinden düşülmez)" % note)
        elif self.wait_since is not None:
            waited = self.clock() - self.wait_since
            self.offline += waited
            self.wait_since = None
            self.on_log("  bağlantı geldi (%d sn beklendi), iş kaldığı yerden sürüyor" % waited)
        self.text = []        # yarıda kalan yanıt özete karışmasın

    def _delta(self, text):
        self.text.append(text)

    def _tool(self, name, args=None):
        self.text = []        # özet olarak yalnızca son araç çağrısından sonraki metin saklanır
        self.on_tool(name, args or {})

    def _remember(self, error=None):
        """Yapılanı hafızaya yaz: bir sonraki çalışma buradan devam eder."""
        kind, ident = self.task
        runner = getattr(self.agent, "last_runner", None)
        queries = runner.queries if runner else []
        done = runner.done if runner else []
        summary = " ".join("".join(self.text).split())[:1500 if kind == "syllabus" else 500]
        parts = []
        if done:
            parts.append("Yapılan: " + "; ".join(done))
        if queries:
            parts.append("Denenen aramalar: " + " | ".join(q[:80] for q in queries[:8]))
        if summary:
            parts.append("Özet: " + summary)
        if error:
            parts.append("Hata: " + error[:150])
        note = " ".join(parts) or "sonuç yok"
        netfail = bool(error) and net.looks_network(error)    # ağ koptu: iş yapılmış sayılmasın
        if kind == "syllabus":
            course = self.db.get_course(ident)
            if course:
                stamp = dt.datetime.now().strftime("%Y-%m-%d")
                notes = ((course["notes"] or "") + "\n[%s kontrol] %s" % (stamp, note)).strip()[-3000:]
                # Yalnızca asistan programı okuyup kaydettiyse "kontrol edildi" sayılır
                self.db.set_course_meta(ident, notes=notes, checked=bool(runner and runner.checked))
                if not (runner and runner.checked) and not netfail:
                    self.db.log_curator(ident, "müfredat denendi",
                                        "doğrulanamadı, değişiklik yapılmadı; ayrıntı ders notlarında")
        else:
            self.db.add_topic_memory(ident, note, "kaynak" if kind == "resources" else "video", mark=not netfail)
        if runner:
            for k, v in runner.counts.items():
                self.stats[k] += v
        return summary, done

    def _done(self, changed):
        summary, done = self._remember()
        for d in done:
            self.on_log("  ✓ " + d)
        if summary:
            self.on_log("  " + summary)
        self.on_changed()
        self.post(self._next)

    def _error(self, msg):
        self.stats["errors"] += 1
        self._remember(error=msg)
        self.on_log("  Hata: %s" % msg)
        self.on_changed()
        # API hatası (anahtar, bakiye, bağlantı) her işte tekrarlanır: dur
        if self.stopped or any(k in msg for k in ("anahtar", "bakiye", "Bağlantı", "401", "402", "İptal")):
            return self._finish("Durdu: " + msg)
        self.post(self._next)

    def _finish(self, reason):
        if not self.running and self.started is not None:
            return
        self.running = False
        s = self.stats
        if self.wait_since is not None:
            self._net(None)
        used = round(self.used() / 60, 1)
        summary = "%s %d iş, %s dk: %d video seçildi, %d kaynak eklendi, %d müfredat değişikliği%s%s." % (
            reason, s["tasks"], str(used).replace(".", ","), s["videos"], s["resources"], s["edits"],
            ", %d hata" % s["errors"] if s["errors"] else "",
            " (%d dk bağlantı beklendi, süreden sayılmadı)" % round(self.offline / 60) if self.offline >= 60 else "")
        self.on_log("\n" + summary)
        self.on_finish(summary)
