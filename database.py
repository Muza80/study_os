"""Tek SQLite dosyası, şema ve tüm sorgular.

Her thread kendi `Database()` örneğini açar (sqlite3 bağlantıları thread'ler arası
paylaşılmaz). WAL modu sayesinde arayüz okurken asistan thread'i yazabilir.
GTK'ya bağımlı değildir.
"""
import datetime as dt
import os
import re
import sqlite3

from config import DB_PATH
from core import srs

SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY,
    yt_id TEXT UNIQUE,
    title TEXT NOT NULL,
    path TEXT NOT NULL,
    sub_path TEXT,
    duration REAL DEFAULT 0,
    position REAL DEFAULT 0,
    completed INTEGER DEFAULT 0,
    course TEXT DEFAULT '',
    sort_order INTEGER DEFAULT 0,
    added_at TEXT DEFAULT (datetime('now','localtime')),
    topic_id INTEGER,                 -- müfredattaki konu (topics.id)
    completed_at TEXT,
    file_deleted INTEGER DEFAULT 0    -- izlendikten sonra yer açmak için dosya silindi
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    video_id INTEGER REFERENCES videos(id) ON DELETE CASCADE,
    ts REAL,
    text TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_notes_video ON notes(video_id, ts);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    title TEXT NOT NULL,
    kind TEXT DEFAULT 'task',
    video_id INTEGER REFERENCES videos(id) ON DELETE SET NULL,
    done INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_events_day ON events(day);
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY,
    deck TEXT DEFAULT 'Genel',
    front TEXT NOT NULL,
    back TEXT NOT NULL,
    ef REAL DEFAULT 2.5,
    interval INTEGER DEFAULT 0,
    reps INTEGER DEFAULT 0,
    due TEXT DEFAULT (date('now','localtime')),
    video_id INTEGER REFERENCES videos(id) ON DELETE SET NULL,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_cards_due ON cards(due);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY,
    card_id INTEGER REFERENCES cards(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    quality INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reviews_day ON reviews(day);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    started_at TEXT NOT NULL,
    seconds INTEGER NOT NULL,
    kind TEXT DEFAULT 'focus',
    video_id INTEGER REFERENCES videos(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_day ON sessions(day);
CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    term TEXT DEFAULT '',
    sort_order INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY,
    course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    unit TEXT DEFAULT '',
    title TEXT NOT NULL,
    sort_order INTEGER DEFAULT 0,
    done INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_topics_course ON topics(course_id, sort_order);
-- Kalıcı indirme kuyruğu: arayüz kapalıyken arka plan (cron) da aynı sırayı işler
CREATE TABLE IF NOT EXISTS downloads (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL,
    yt_id TEXT,
    title TEXT DEFAULT '',
    channel TEXT DEFAULT '',
    duration REAL DEFAULT 0,
    topic_id INTEGER REFERENCES topics(id) ON DELETE SET NULL,
    source TEXT DEFAULT 'manual',     -- manual | assistant
    status TEXT DEFAULT 'queued',     -- suggested | queued | downloading | done | failed | rejected
    priority INTEGER DEFAULT 10,      -- küçük olan önce (elle eklenen 0)
    size_est INTEGER DEFAULT 0,       -- bayt, tahmini
    reason TEXT DEFAULT '',
    error TEXT DEFAULT '',
    attempts INTEGER DEFAULT 0,
    video_id INTEGER REFERENCES videos(id) ON DELETE SET NULL,
    added_at TEXT DEFAULT (datetime('now','localtime')),
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_downloads_status ON downloads(status, priority);
-- Asistanın bulduğu / öğrencinin eklediği kaynaklar (site, PDF, kitap, soru bankası...)
CREATE TABLE IF NOT EXISTS resources (
    id INTEGER PRIMARY KEY,
    course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    topic_id INTEGER REFERENCES topics(id) ON DELETE CASCADE,   -- NULL: dersin geneli
    kind TEXT DEFAULT 'web',          -- web | pdf | book | exercise | video | other
    title TEXT NOT NULL,
    url TEXT DEFAULT '',
    note TEXT DEFAULT '',
    source TEXT DEFAULT 'assistant',  -- assistant | user
    added_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_resources_course ON resources(course_id, topic_id);
-- Asistanın müfredatta yaptığı her değişiklik (görünürlük ve geri alma için)
CREATE TABLE IF NOT EXISTS curator_log (
    id INTEGER PRIMARY KEY,
    at TEXT DEFAULT (datetime('now','localtime')),
    course_id INTEGER REFERENCES courses(id) ON DELETE CASCADE,
    topic_id INTEGER,
    action TEXT NOT NULL,
    detail TEXT DEFAULT ''
);
"""

# Eski veritabanlarına sonradan eklenen sütunlar (tablo, sütun, tanım)
MIGRATIONS = [
    ("videos", "topic_id", "INTEGER"),
    ("videos", "completed_at", "TEXT"),
    ("videos", "file_deleted", "INTEGER DEFAULT 0"),
    # v3: asistan hafızası — her çalışmada sıfırdan başlamasın, öncekini geliştirsin
    ("courses", "notes", "TEXT DEFAULT ''"),          # dersle ilgili kalıcı notlar (tercih edilen seri vb.)
    ("courses", "source", "TEXT DEFAULT ''"),         # müfredatın dayandığı kaynak (ör. MEB programı bağlantısı)
    ("courses", "checked_at", "TEXT"),                # müfredat en son ne zaman kaynakla karşılaştırıldı
    ("topics", "archived", "INTEGER DEFAULT 0"),      # müfredattan çıkarıldı (silinmez, geri alınabilir)
    ("topics", "curator_notes", "TEXT DEFAULT ''"),   # önceki aramalar, seçim gerekçeleri, eksikler
    ("topics", "videos_at", "TEXT"),                  # video araştırması en son ne zaman yapıldı
    ("topics", "resources_at", "TEXT"),               # kaynak araştırması en son ne zaman yapıldı
]

def tr_key(text):
    """Türkçe büyük/küçük harf duyarsız karşılaştırma anahtarı (I→ı, İ→i)."""
    return " ".join((text or "").replace("I", "ı").replace("İ", "i").lower().split())


DL_STATUS = {"suggested": "öneri", "queued": "sırada", "downloading": "iniyor", "done": "indi",
             "failed": "hata", "rejected": "reddedildi"}

EVENT_KINDS = {"task": "Görev", "exam": "Sınav", "video": "Video", "review": "Tekrar"}


BACKUP_KEEP = 7
BACKUP_RE = re.compile(r"^study-\d{4}-\d{2}-\d{2}\.db$")


def daily_backup(db, dirs, keep=BACKUP_KEEP, today=None):
    """Günde bir kez veritabanının tutarlı bir kopyası (study-YYYY-MM-DD.db); en yeni `keep` tanesi kalır.

    dirs[0] gerekirse oluşturulur; diğerleri (ör. SD kart, USB) yalnızca o an varsa kullanılır, takılı
    olmayan kartın yerine iç belleğe klasör açılmaz. Yeni alınan yedeklerin yollarını döndürür."""
    name = "study-%s.db" % (today or dt.date.today()).isoformat()
    made = []
    for i, d in enumerate(dirs):
        if not d:
            continue
        d = os.path.expanduser(d)
        try:
            if i == 0:
                os.makedirs(d, exist_ok=True)
            elif not os.path.isdir(d):
                continue
        except OSError:
            continue
        path = os.path.join(d, name)
        if not os.path.exists(path):
            tmp = path + ".tmp"
            try:
                dst = sqlite3.connect(tmp)
                try:
                    db.conn.backup(dst)      # yazma sürerken bile tutarlı kopya (SQLite yedekleme API'si)
                finally:
                    dst.close()
                os.replace(tmp, path)
                made.append(path)
            except (sqlite3.Error, OSError):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                continue
        try:
            old = sorted(f for f in os.listdir(d) if BACKUP_RE.match(f))
        except OSError:
            continue
        for f in old[:-keep] if keep > 0 else []:
            try:
                os.remove(os.path.join(d, f))
            except OSError:
                pass
    return made


def today_str(d=None):
    return (d or dt.date.today()).isoformat()


class Database:
    def __init__(self, path=DB_PATH):
        if path != ":memory:":
            os.makedirs(os.path.dirname(path), exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=10)
        self.conn.row_factory = sqlite3.Row
        c = self.conn
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")   # eMMC'ye daha az fsync
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA temp_store=MEMORY")
        c.execute("PRAGMA cache_size=-2048")     # en fazla ~2 MB önbellek
        c.executescript(SCHEMA)
        for table, col, decl in MIGRATIONS:
            cols = {r[1] for r in c.execute("PRAGMA table_info(%s)" % table)}
            if col not in cols:
                c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, decl))
        c.execute("CREATE INDEX IF NOT EXISTS idx_videos_topic ON videos(topic_id)")
        c.execute("PRAGMA user_version=%d" % SCHEMA_VERSION)
        c.commit()

    def close(self):
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    # -- yardımcılar -------------------------------------------------------
    def _all(self, sql, args=()):
        return [dict(r) for r in self.conn.execute(sql, args)]

    def _one(self, sql, args=()):
        r = self.conn.execute(sql, args).fetchone()
        return dict(r) if r else None

    def _run(self, sql, args=()):
        cur = self.conn.execute(sql, args)
        self.conn.commit()
        return cur.lastrowid

    # -- videolar ----------------------------------------------------------
    def add_video(self, title, path, yt_id=None, sub_path=None, duration=0, course="", topic_id=None):
        if yt_id:
            old = self._one("SELECT id, topic_id FROM videos WHERE yt_id=?", (yt_id,))
            if old:
                self._run("UPDATE videos SET title=?, path=?, sub_path=?, duration=?, file_deleted=0, "
                          "topic_id=? WHERE id=?",
                          (title, path, sub_path, duration or 0, topic_id or old["topic_id"], old["id"]))
                return old["id"]
        order = self._one("SELECT COALESCE(MAX(sort_order),0)+1 AS n FROM videos")["n"]
        return self._run(
            "INSERT INTO videos(yt_id,title,path,sub_path,duration,course,sort_order,topic_id) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (yt_id, title, path, sub_path, duration or 0, course, order, topic_id))

    def list_videos(self):
        return self._all("SELECT * FROM videos ORDER BY completed, sort_order, id")

    def get_video(self, video_id):
        return self._one("SELECT * FROM videos WHERE id=?", (video_id,))

    def save_position(self, video_id, pos, duration=None):
        if duration:
            self._run("UPDATE videos SET position=?, duration=? WHERE id=?", (pos, duration, video_id))
        else:
            self._run("UPDATE videos SET position=? WHERE id=?", (pos, video_id))

    def set_completed(self, video_id, done=True):
        self._run("UPDATE videos SET completed=?, completed_at=? WHERE id=?",
                  (1 if done else 0, dt.datetime.now().isoformat(timespec="seconds") if done else None,
                   video_id))

    def videos_for_topic(self, topic_id):
        return self._all("SELECT * FROM videos WHERE topic_id=? ORDER BY sort_order, id", (topic_id,))

    def videos_to_clean(self, older_than_days):
        """İzlenmiş, dosyası hâlâ duran ve N günden eski videolar (yer açmak için)."""
        limit = (dt.datetime.now() - dt.timedelta(days=older_than_days)).isoformat(timespec="seconds")
        return self._all("SELECT * FROM videos WHERE completed=1 AND file_deleted=0 AND completed_at IS NOT NULL "
                         "AND completed_at<=?", (limit,))

    def mark_file_deleted(self, video_id):
        self._run("UPDATE videos SET file_deleted=1 WHERE id=?", (video_id,))

    def delete_video(self, video_id):
        self._run("DELETE FROM videos WHERE id=?", (video_id,))

    # -- notlar ------------------------------------------------------------
    def add_note(self, text, video_id=None, ts=None):
        return self._run("INSERT INTO notes(video_id, ts, text) VALUES(?,?,?)", (video_id, ts, text))

    def notes_for_video(self, video_id):
        return self._all("SELECT * FROM notes WHERE video_id=? ORDER BY ts, id", (video_id,))

    def delete_note(self, note_id):
        self._run("DELETE FROM notes WHERE id=?", (note_id,))

    def search_notes(self, query, limit=30):
        return self._all(
            "SELECT n.id, n.ts, n.text, n.created_at, v.title AS video "
            "FROM notes n LEFT JOIN videos v ON v.id=n.video_id "
            "WHERE n.text LIKE ? ORDER BY n.id DESC LIMIT ?", ("%" + query + "%", limit))

    # -- takvim ------------------------------------------------------------
    def add_event(self, day, title, kind="task", video_id=None):
        return self._run("INSERT INTO events(day,title,kind,video_id) VALUES(?,?,?,?)",
                         (day, title, kind, video_id))

    def events_on(self, day):
        return self._all("SELECT * FROM events WHERE day=? ORDER BY done, kind='exam' DESC, id", (day,))

    def events_between(self, start, end):
        return self._all("SELECT * FROM events WHERE day BETWEEN ? AND ? ORDER BY day, id", (start, end))

    def days_with_events(self, year, month):
        prefix = "%04d-%02d-%%" % (year, month)
        return {int(r["day"][8:10]) for r in
                self._all("SELECT DISTINCT day FROM events WHERE day LIKE ?", (prefix,))}

    def set_event_done(self, event_id, done):
        self._run("UPDATE events SET done=? WHERE id=?", (1 if done else 0, event_id))

    def delete_event(self, event_id):
        self._run("DELETE FROM events WHERE id=?", (event_id,))

    def upcoming_exams(self, limit=5):
        return self._all("SELECT * FROM events WHERE kind='exam' AND day>=? ORDER BY day LIMIT ?",
                         (today_str(), limit))

    # -- kartlar -----------------------------------------------------------
    def add_card(self, front, back, deck="Genel", video_id=None):
        return self._run("INSERT INTO cards(front,back,deck,video_id,due) VALUES(?,?,?,?,?)",
                         (front.strip(), back.strip(), deck or "Genel", video_id, today_str()))

    def due_cards(self, limit=30, deck=None):
        if deck:
            return self._all("SELECT * FROM cards WHERE due<=? AND deck=? ORDER BY due, id LIMIT ?",
                             (today_str(), deck, limit))
        return self._all("SELECT * FROM cards WHERE due<=? ORDER BY due, id LIMIT ?",
                         (today_str(), limit))

    def count_due(self, deck=None):
        if deck:
            return self._one("SELECT COUNT(*) AS n FROM cards WHERE due<=? AND deck=?",
                             (today_str(), deck))["n"]
        return self._one("SELECT COUNT(*) AS n FROM cards WHERE due<=?", (today_str(),))["n"]

    def decks(self):
        return self._all("SELECT deck, COUNT(*) AS total, SUM(due<=?) AS due "
                         "FROM cards GROUP BY deck ORDER BY deck", (today_str(),))

    def review_card(self, card_id, quality):
        c = self._one("SELECT ef, interval, reps FROM cards WHERE id=?", (card_id,))
        if not c:
            return None
        ef, interval, reps, due = srs.review(c["ef"], c["interval"], c["reps"], quality)
        self.conn.execute("UPDATE cards SET ef=?, interval=?, reps=?, due=? WHERE id=?",
                          (ef, interval, reps, due, card_id))
        self.conn.execute("INSERT INTO reviews(card_id, day, quality) VALUES(?,?,?)",
                          (card_id, today_str(), quality))
        self.conn.commit()
        return interval

    def delete_card(self, card_id):
        self._run("DELETE FROM cards WHERE id=?", (card_id,))

    # -- müfredat ----------------------------------------------------------
    def add_course(self, name, term=""):
        name = name.strip()
        old = self._one("SELECT id FROM courses WHERE name=? AND term=?", (name, term or ""))
        if old:
            return old["id"]
        order = self._one("SELECT COALESCE(MAX(sort_order),0)+1 AS n FROM courses")["n"]
        return self._run("INSERT INTO courses(name, term, sort_order) VALUES(?,?,?)", (name, term or "", order))

    def find_course(self, name):
        return self._one("SELECT * FROM courses WHERE name=? COLLATE NOCASE ORDER BY id DESC LIMIT 1",
                         (name.strip(),))

    def list_courses(self):
        return self._all("SELECT * FROM courses ORDER BY sort_order, id")

    def rename_course(self, course_id, name, term):
        self._run("UPDATE courses SET name=?, term=? WHERE id=?", (name.strip(), term or "", course_id))

    def delete_course(self, course_id):
        self._run("DELETE FROM courses WHERE id=?", (course_id,))

    def add_topic(self, course_id, title, unit=""):
        title, unit = " ".join(title.split()), " ".join((unit or "").split())
        key = tr_key(title)
        for r in self._all("SELECT id, title FROM topics WHERE course_id=? AND unit=?", (course_id, unit)):
            if tr_key(r["title"]) == key:       # büyük/küçük harf farkı aynı konu sayılır
                return r["id"]
        order = self._one("SELECT COALESCE(MAX(sort_order),0)+1 AS n FROM topics WHERE course_id=?",
                          (course_id,))["n"]
        return self._run("INSERT INTO topics(course_id, unit, title, sort_order) VALUES(?,?,?,?)",
                         (course_id, unit or "", title, order))

    def get_topic(self, topic_id):
        return self._one("SELECT t.*, c.name AS course FROM topics t JOIN courses c ON c.id=t.course_id "
                         "WHERE t.id=?", (topic_id,))

    def set_topic_done(self, topic_id, done):
        self._run("UPDATE topics SET done=? WHERE id=?", (1 if done else 0, topic_id))

    def delete_topic(self, topic_id):
        self._run("DELETE FROM topics WHERE id=?", (topic_id,))

    def update_topic(self, topic_id, title=None, unit=None):
        t = self.get_topic(topic_id)
        if not t:
            return False
        self._run("UPDATE topics SET title=?, unit=? WHERE id=?",
                  (" ".join((title if title is not None else t["title"]).split()) or t["title"],
                   " ".join((unit if unit is not None else t["unit"]).split()), topic_id))
        return True

    def archive_topic(self, topic_id, archived=True):
        self._run("UPDATE topics SET archived=? WHERE id=?", (1 if archived else 0, topic_id))

    def archived_topics(self, course_id):
        return self._all("SELECT * FROM topics WHERE course_id=? AND archived=1 ORDER BY sort_order, id",
                         (course_id,))

    def reorder_topics(self, course_id, topic_ids):
        """Verilen sırayı uygular; listede olmayan konular sonra, eski sıralarıyla gelir."""
        ids = [int(i) for i in topic_ids]
        rest = [r["id"] for r in self._all("SELECT id FROM topics WHERE course_id=? ORDER BY sort_order, id",
                                            (course_id,)) if r["id"] not in ids]
        for n, tid in enumerate(ids + rest, 1):
            self.conn.execute("UPDATE topics SET sort_order=? WHERE id=? AND course_id=?", (n, tid, course_id))
        self.conn.commit()

    def get_course(self, course_id):
        return self._one("SELECT * FROM courses WHERE id=?", (course_id,))

    def set_course_meta(self, course_id, notes=None, source=None, checked=False):
        c = self.get_course(course_id)
        if not c:
            return
        self._run("UPDATE courses SET notes=?, source=?, checked_at=CASE WHEN ? THEN datetime('now','localtime') "
                  "ELSE checked_at END WHERE id=?",
                  (c["notes"] if notes is None else notes[:4000], c["source"] if source is None else source[:1000],
                   1 if checked else 0, course_id))

    def add_topic_memory(self, topic_id, text, kind="videos", keep=2500, mark=True):
        """Konu hafızasına tarihli not ekle (eskiler kırpılır) ve araştırma zamanını işaretle.

        mark=False: iş ağ yüzünden yarıda kaldı; konu bir sonraki çalışmada yine sıraya girer."""
        t = self.get_topic(topic_id)
        if not t:
            return
        stamp = dt.datetime.now().strftime("%Y-%m-%d")
        notes = ((t["curator_notes"] or "") + "\n[%s %s] %s" % (stamp, kind, text.strip())).strip()
        if len(notes) > keep:                      # en yeniler kalsın
            notes = "…" + notes[-keep:]
        if not mark:
            self._run("UPDATE topics SET curator_notes=? WHERE id=?", (notes, topic_id))
            return
        col = "resources_at" if kind == "kaynak" else "videos_at"
        self._run("UPDATE topics SET curator_notes=?, %s=datetime('now','localtime') WHERE id=?" % col,
                  (notes, topic_id))

    # -- kaynaklar ----------------------------------------------------------
    def add_resource(self, course_id, title, url="", topic_id=None, kind="web", note="", source="assistant"):
        url = (url or "").strip()
        if url:
            old = self._one("SELECT id FROM resources WHERE course_id=? AND url=? AND "
                            "COALESCE(topic_id,0)=COALESCE(?,0)", (course_id, url, topic_id))
            if old:
                self._run("UPDATE resources SET title=?, note=?, kind=? WHERE id=?",
                          (title[:300], note[:600], kind, old["id"]))
                return old["id"]
        return self._run("INSERT INTO resources(course_id, topic_id, kind, title, url, note, source) "
                         "VALUES(?,?,?,?,?,?,?)", (course_id, topic_id, kind, title[:300], url, note[:600], source))

    def resources_for_course(self, course_id):
        return self._all("SELECT * FROM resources WHERE course_id=? ORDER BY topic_id IS NOT NULL, topic_id, id",
                         (course_id,))

    def resources_for_topic(self, topic_id):
        return self._all("SELECT * FROM resources WHERE topic_id=? ORDER BY id", (topic_id,))

    def delete_resource(self, res_id):
        self._run("DELETE FROM resources WHERE id=?", (res_id,))

    # -- asistan değişiklik günlüğü -------------------------------------------
    def log_curator(self, course_id, action, detail="", topic_id=None):
        self._run("INSERT INTO curator_log(course_id, topic_id, action, detail) VALUES(?,?,?,?)",
                  (course_id, topic_id, action, detail[:500]))

    def curator_history(self, course_id=None, limit=30):
        if course_id:
            return self._all("SELECT * FROM curator_log WHERE course_id=? ORDER BY id DESC LIMIT ?",
                             (course_id, limit))
        return self._all("SELECT * FROM curator_log ORDER BY id DESC LIMIT ?", (limit,))

    def last_curator_action(self, course_id, action):
        r = self._one("SELECT at FROM curator_log WHERE course_id=? AND action=? ORDER BY id DESC LIMIT 1",
                      (course_id, action))
        return r["at"] if r else None

    def topics_overview(self, course_id=None):
        """Konular + video durumları: ready (dosyası duran video), watched, queued, suggested."""
        where, args = ("WHERE t.archived=0 AND t.course_id=?", (course_id,)) if course_id else (
            "WHERE t.archived=0", ())
        return self._all(
            "SELECT t.id, t.course_id, t.unit, t.title, t.done, t.sort_order, c.name AS course, "
            " t.curator_notes, t.videos_at, t.resources_at, "
            " (SELECT COUNT(*) FROM resources r WHERE r.topic_id=t.id) AS resources, "
            " (SELECT COUNT(*) FROM videos v WHERE v.topic_id=t.id AND v.file_deleted=0) AS ready, "
            " (SELECT COUNT(*) FROM videos v WHERE v.topic_id=t.id AND v.completed=1) AS watched, "
            " (SELECT COUNT(*) FROM downloads d WHERE d.topic_id=t.id "
            "    AND d.status IN ('queued','downloading')) AS queued, "
            " (SELECT COUNT(*) FROM downloads d WHERE d.topic_id=t.id AND d.status='suggested') AS suggested, "
            " (SELECT COUNT(*) FROM downloads d WHERE d.topic_id=t.id AND d.status='failed') AS failed "
            "FROM topics t JOIN courses c ON c.id=t.course_id %s "
            "ORDER BY c.sort_order, c.id, t.sort_order, t.id" % where, args)

    def topics_without_videos(self, course_id=None):
        return [t for t in self.topics_overview(course_id)
                if not t["done"] and not (t["ready"] or t["watched"] or t["queued"] or t["suggested"])]

    # -- indirme kuyruğu --------------------------------------------------
    def queue_download(self, url, yt_id=None, title="", channel="", duration=0, topic_id=None,
                       source="manual", status="queued", priority=10, size_est=0, reason=""):
        """Aynı video ikinci kez sıraya girmez; reddedilmiş/hatalı olan yeniden sıraya alınabilir."""
        if yt_id:
            if self._one("SELECT id FROM videos WHERE yt_id=? AND file_deleted=0", (yt_id,)):
                return None   # zaten indirilmiş
            old = self._one("SELECT id, status FROM downloads WHERE yt_id=?", (yt_id,))
            if old:
                if old["status"] in ("failed", "rejected", "suggested", "done") and status == "queued":
                    self._run("UPDATE downloads SET status='queued', attempts=0, error='', priority=?, "
                              "topic_id=COALESCE(?, topic_id) WHERE id=?", (priority, topic_id, old["id"]))
                return old["id"]
        return self._run(
            "INSERT INTO downloads(url, yt_id, title, channel, duration, topic_id, source, status, priority, "
            "size_est, reason) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (url, yt_id, title, channel, duration or 0, topic_id, source, status, priority,
             int(size_est or 0), reason))

    def get_download(self, dl_id):
        return self._one("SELECT * FROM downloads WHERE id=?", (dl_id,))

    def pending_downloads(self):
        """Sıradakiler, öncelik + müfredat sırasıyla (önce gelen konu önce iner)."""
        return self._all(
            "SELECT d.* FROM downloads d LEFT JOIN topics t ON t.id=d.topic_id "
            "LEFT JOIN courses c ON c.id=t.course_id WHERE d.status='queued' "
            "ORDER BY d.priority, COALESCE(c.sort_order, 0), COALESCE(t.sort_order, 0), d.id")

    def downloads_for_topic(self, topic_id):
        return self._all("SELECT * FROM downloads WHERE topic_id=? AND status!='done' ORDER BY id", (topic_id,))

    def set_download_status(self, dl_id, status, error="", video_id=None):
        if status == "done":
            self._run("UPDATE downloads SET status=?, error='', video_id=COALESCE(?, video_id), "
                      "finished_at=datetime('now','localtime') WHERE id=?", (status, video_id, dl_id))
        elif status == "failed":
            self._run("UPDATE downloads SET status=?, error=?, attempts=attempts+1, "
                      "finished_at=datetime('now','localtime') WHERE id=?", (status, error[:300], dl_id))
        else:
            self._run("UPDATE downloads SET status=?, error=? WHERE id=?", (status, error[:300], dl_id))

    def recover_interrupted(self):
        """Yarıda kalan indirmeler (çökme / elektrik kesilmesi) yeniden sıraya.

        Yalnızca indirme yöneticisi açılırken çağrılır; her bağlantı açılışında değil (yoksa o an
        inmekte olan video "sırada" görünür)."""
        self._run("UPDATE downloads SET status='queued' WHERE status='downloading'")

    def requeue_failed(self, exclude=None):
        """yt-dlp güncellendi: eski sürümle başarısız olan indirmelere baştan yeni şans ver."""
        self._run("UPDATE downloads SET status='queued', attempts=0, error='' WHERE status='failed' AND id!=?",
                  (exclude or 0,))

    def retry_failed(self, max_attempts=3, after_min=30):
        """Hata alanları (ağ kopması vb.) yarım saat sonra, en fazla birkaç kez yeniden dene."""
        self._run("UPDATE downloads SET status='queued' WHERE status='failed' AND attempts<? "
                  "AND (finished_at IS NULL OR finished_at<=datetime('now','localtime',?))",
                  (max_attempts, "-%d minutes" % after_min))

    def delete_download(self, dl_id):
        self._run("DELETE FROM downloads WHERE id=?", (dl_id,))

    def downloads_for_course(self, course_id):
        return self._all("SELECT d.* FROM downloads d JOIN topics t ON t.id=d.topic_id WHERE t.course_id=? "
                         "AND d.status NOT IN ('done','rejected') ORDER BY d.id", (course_id,))

    def videos_for_course(self, course_id):
        return self._all("SELECT v.* FROM videos v JOIN topics t ON t.id=v.topic_id WHERE t.course_id=? "
                         "ORDER BY v.sort_order, v.id", (course_id,))

    def course_channels(self, course_id, limit=3):
        """Bu derste en çok seçilen kanallar (asistan seri tutarlılığı için)."""
        return [r["channel"] for r in self._all(
            "SELECT d.channel, COUNT(*) AS n FROM downloads d JOIN topics t ON t.id=d.topic_id "
            "WHERE t.course_id=? AND d.channel!='' AND d.status IN ('suggested','queued','downloading','done') "
            "GROUP BY d.channel ORDER BY n DESC LIMIT ?", (course_id, limit))]

    def queue_stats(self):
        r = self._one("SELECT COUNT(*) AS n, COALESCE(SUM(size_est),0) AS bytes FROM downloads "
                      "WHERE status IN ('queued','downloading')")
        r["suggested"] = self._one("SELECT COUNT(*) AS n FROM downloads WHERE status='suggested'")["n"]
        return r

    # -- çalışma oturumları / istatistik ------------------------------------
    def log_session(self, seconds, kind="focus", video_id=None, started_at=None):
        if seconds < 30:      # yanlışlıkla başlat/durdur kayıtlarını alma
            return None
        now = dt.datetime.now()
        started = started_at or (now - dt.timedelta(seconds=seconds))
        return self._run("INSERT INTO sessions(day, started_at, seconds, kind, video_id) VALUES(?,?,?,?,?)",
                         (started.date().isoformat(), started.isoformat(timespec="seconds"),
                          int(seconds), kind, video_id))

    def daily_focus(self, days=120):
        start = (dt.date.today() - dt.timedelta(days=days - 1)).isoformat()
        rows = self._all("SELECT day, SUM(seconds) AS s FROM sessions WHERE kind='focus' AND day>=? "
                         "GROUP BY day", (start,))
        return {r["day"]: r["s"] for r in rows}

    def streak(self, min_seconds=10 * 60):
        days = self.daily_focus(400)
        d = dt.date.today()
        if days.get(d.isoformat(), 0) < min_seconds:   # bugün henüz çalışılmadıysa seriyi bozma
            d -= dt.timedelta(days=1)
        n = 0
        while days.get(d.isoformat(), 0) >= min_seconds:
            n += 1
            d -= dt.timedelta(days=1)
        return n

    def summary(self):
        t = today_str()
        one = self._one
        return {
            "today_focus": one("SELECT COALESCE(SUM(seconds),0) AS s FROM sessions "
                               "WHERE kind='focus' AND day=?", (t,))["s"],
            "week_focus": one("SELECT COALESCE(SUM(seconds),0) AS s FROM sessions WHERE kind='focus' "
                              "AND day>=?", ((dt.date.today() - dt.timedelta(days=6)).isoformat(),))["s"],
            "videos_done": one("SELECT COUNT(*) AS n FROM videos WHERE completed=1")["n"],
            "videos_total": one("SELECT COUNT(*) AS n FROM videos")["n"],
            "cards_total": one("SELECT COUNT(*) AS n FROM cards")["n"],
            "cards_due": self.count_due(),
            "reviews_today": one("SELECT COUNT(*) AS n FROM reviews WHERE day=?", (t,))["n"],
            "tasks_today": one("SELECT COUNT(*) AS n FROM events WHERE day=? AND kind!='exam'", (t,))["n"],
            "tasks_done_today": one("SELECT COUNT(*) AS n FROM events WHERE day=? AND done=1 "
                                    "AND kind!='exam'", (t,))["n"],
            "streak": self.streak(),
        }
