"""Müfredat: dönemin tüm dersleri ve konuları, konu başına video seçimi, indirme durumu.

- Genel bakış: her ders bir satır, her konu bir kare (video yok → sırada → hazır → tamamlandı).
  Tek DrawingArea ile çizilir; yüzlerce konu için bile tek çizim, widget yok.
- Ders sayfası: ünitelere göre konular, her konunun videoları ve indirme sırasındaki adayları.
- "Video bul": asistan her konu için ayrı, kısa bir turla YouTube'da arar ve seçer;
  seçilenler indirme sırasına girer, cihaz boştayken iner (core/fetcher.py).
"""
import datetime as dt
import math

from gi.repository import Gdk, GLib, Gtk, Pango

import subprocess

from core import curator, presets
from core.ai_agent import Agent
from core.curriculum import parse_outline
from core.fetcher import fmt_gb, storage_status
from database import DL_STATUS, Database
from modules.common import button, clear, fmt_ts, hbox, label, post, scrolled, vbox

# İstatistik sayfasıyla aynı mavi sıra (koyu → açık = hazırlık arttıkça)
RAMP = [(0x22, 0x25, 0x2d), (0x1f, 0x3a, 0x66), (0x2b, 0x52, 0x99), (0x4a, 0x74, 0xc9), (0x7a, 0xa2, 0xf7)]
RAMP = [tuple(c / 255 for c in rgb) for rgb in RAMP]
STATE_COLORS = [RAMP[0], RAMP[1], RAMP[3], RAMP[4]]
STATE_TEXT = ["video yok", "sırada / önerildi", "video hazır", "tamamlandı"]
TEXT = (0xd7 / 255, 0xda / 255, 0xe0 / 255)
TEXT_DIM = (0x8b / 255, 0x91 / 255, 0x9c / 255)
OUTLINE = (0x32 / 255, 0x37 / 255, 0x44 / 255)
CELL, GAP, NAME_W, ROW_PAD = 14, 3, 190, 14


def topic_state(t):
    if t["done"]:
        return 3
    if t["ready"]:
        return 2
    if t["queued"] or t["suggested"]:
        return 1
    return 0


def default_term(today=None):
    d = today or dt.date.today()
    # Türkiye'de güz dönemi Eylül-Ocak, bahar dönemi Şubat-Haziran
    if d.month >= 9:
        return "%d-%d Güz" % (d.year, d.year + 1)
    if d.month == 1:
        return "%d-%d Güz" % (d.year - 1, d.year)
    return "%d-%d Bahar" % (d.year - 1, d.year)


class TopicMap(Gtk.DrawingArea):
    """Tüm derslerin konuları tek bakışta: satır = ders, kare = konu."""

    def __init__(self, on_pick):
        super().__init__()
        self.on_pick = on_pick
        self.rows = []          # [(course, [topic, ...])]
        self.hits = []          # [(x, y, w, h, course_id, topic)]
        self._h = 0
        self.set_has_tooltip(True)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("draw", self._draw)
        self.connect("query-tooltip", self._tooltip)
        self.connect("button-press-event", self._click)
        self.connect("size-allocate", lambda w, a: self._fit(a.width))

    def set_rows(self, rows):
        self.rows = rows
        self._fit(self.get_allocated_width())
        self.queue_draw()

    def _cols(self, width):
        return max(4, (max(width, 300) - NAME_W) // (CELL + GAP))

    def _fit(self, width):
        cols = self._cols(width)
        h = 4
        for _c, topics in self.rows:
            lines = max(1, math.ceil(len(topics) / cols))
            h += max(34, lines * (CELL + GAP)) + ROW_PAD
        h += 30   # açıklama satırı
        if h != self._h:
            self._h = h
            self.set_size_request(-1, h)

    def _draw(self, w, cr):
        width = w.get_allocated_width()
        cols = self._cols(width)
        self.hits = []
        y = 4
        for course, topics in self.rows:
            done = sum(1 for t in topics if t["done"])
            cr.set_source_rgb(*TEXT)
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(12)
            name = course["name"] if len(course["name"]) <= 24 else course["name"][:23] + "…"
            cr.move_to(0, y + 12)
            cr.show_text(name)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(11)
            cr.set_source_rgb(*TEXT_DIM)
            cr.move_to(0, y + 27)
            cr.show_text("%d / %d konu" % (done, len(topics)) if topics else "konu yok")
            for i, t in enumerate(topics):
                x = NAME_W + (i % cols) * (CELL + GAP)
                cy = y + (i // cols) * (CELL + GAP)
                cr.set_source_rgb(*STATE_COLORS[topic_state(t)])
                self._rounded(cr, x, cy, CELL, CELL, 3)
                cr.fill()
                if t["failed"] and not t["ready"]:
                    cr.set_source_rgb(0xe0 / 255, 0xaf / 255, 0x68 / 255)   # indirme hatası: turuncu çerçeve
                    cr.set_line_width(1.5)
                    self._rounded(cr, x + 0.75, cy + 0.75, CELL - 1.5, CELL - 1.5, 3)
                    cr.stroke()
                self.hits.append((x - 1, cy - 1, CELL + GAP, CELL + GAP, course["id"], t))
            lines = max(1, math.ceil(len(topics) / cols))
            y += max(34, lines * (CELL + GAP)) + ROW_PAD
        # Açıklama
        x = 0
        y += 6
        cr.set_font_size(11)
        for i, text in enumerate(STATE_TEXT):
            cr.set_source_rgb(*STATE_COLORS[i])
            self._rounded(cr, x, y, 12, 12, 3)
            cr.fill()
            cr.set_source_rgb(*TEXT_DIM)
            cr.move_to(x + 17, y + 10)
            cr.show_text(text)
            x += 17 + cr.text_extents(text).x_advance + 18
        return False

    @staticmethod
    def _rounded(cr, x, y, w, h, r):
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _hit(self, x, y):
        for hx, hy, hw, hh, cid, t in self.hits:
            if hx <= x < hx + hw and hy <= y < hy + hh:
                return cid, t
        return None

    def _tooltip(self, w, x, y, kb, tip):
        h = self._hit(x, y)
        if not h:
            return False
        t = h[1]
        parts = [t["course"]] + ([t["unit"]] if t["unit"] else []) + [t["title"]]
        extra = STATE_TEXT[topic_state(t)]
        if t["ready"]:
            extra += " (%d video)" % t["ready"]
        if t["failed"] and not t["ready"]:
            extra += " · indirme hatası"
        tip.set_text(" › ".join(parts) + "\n" + extra)
        return True

    def _click(self, w, ev):
        h = self._hit(ev.x, ev.y)
        if h:
            self.on_pick(h[0], h[1]["id"])
        return True


class CurriculumView(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.app, self.db, self.cfg = app, app.db, app.cfg
        self.course_id = None          # None = genel bakış
        self.dirty = False
        self.session = None            # süreli asistan çalışması (core/curator.py)
        self.cur_agent = None          # müfredat çıkarma (tek tur)
        self.cur_text = []

        top = hbox(8)
        top.set_border_width(10)
        top.pack_start(label("Müfredat", "h1"), False, False, 0)
        self.term_lb = label("", "dim")
        top.pack_start(self.term_lb, False, False, 0)
        top.pack_start(Gtk.Box(), True, True, 0)
        # Asistana süre ver: seçilen işleri bu sürede yapar, kalanı bir dahaki çalışmaya kalır
        self.mode_combo = Gtk.ComboBoxText()
        for mid, text in curator.MODES:
            self.mode_combo.append(mid, text)
        self.mode_combo.set_active_id("all")
        self.mode_combo.set_tooltip_text("Her şey: önce müfredat kontrolü, sonra eksik videolar, sonra kaynaklar")
        top.pack_start(self.mode_combo, False, False, 0)
        self.budget = Gtk.SpinButton.new_with_range(1, 120, 1)
        self.budget.set_increments(1, 5)
        self.budget.set_value(int(self.cfg.get("curator_budget_min") or 15))
        self.budget.set_tooltip_text("Asistana verilen süre (dakika)")
        top.pack_start(self.budget, False, False, 0)
        top.pack_start(label("dk", "dim"), False, False, 0)
        self.find_all_btn = button("Asistanı çalıştır", self.run_session, "primary",
                                   "Açık ders varsa yalnız o ders, yoksa bütün dersler. Önceki notlarından devam eder.")
        top.pack_start(self.find_all_btn, False, False, 0)
        top.pack_start(button("Hazır müfredat", self.preset_dialog, None,
                              "Sınıfınızı seçin: o sınıfın bütün dersleri ünite ve konularıyla eklenir"),
                       False, False, 0)
        top.pack_start(button("+ Ders", self.add_course_dialog), False, False, 0)
        self.pack_start(top, False, False, 0)

        st = hbox(8)
        st.set_margin_start(10)
        st.set_margin_end(10)
        self.storage_lb = label("", "dim", wrap=True)
        st.pack_start(self.storage_lb, True, True, 0)
        self.now_btn = button("Şimdi indir", self.app_fetch_now, "flat",
                              "Sıradakileri gece / boşta olmayı beklemeden indir (yer sınırı yine geçerli)")
        st.pack_start(self.now_btn, False, False, 0)
        self.now_btn.set_no_show_all(True)
        self.pack_start(st, False, False, 0)

        body = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_margin_top(8)
        self.course_list = Gtk.ListBox()
        self.course_list.connect("row-selected", self._on_course_selected)
        left = scrolled(self.course_list)
        left.set_size_request(210, -1)
        body.pack1(left, False, False)

        self.stack = Gtk.Stack()
        # Genel bakış
        ov = vbox(8)
        ov.set_border_width(12)
        self.ov_summary = label("", "dim", wrap=True)
        ov.pack_start(self.ov_summary, False, False, 0)
        self.map = TopicMap(self._pick_topic)
        ov.pack_start(self.map, False, False, 0)
        # Boş başlangıç: tek tıkla sınıfın hazır müfredatı ya da elle ders
        self.ov_empty = vbox(10)
        self.ov_empty.pack_start(label("Henüz ders yok.", "h2"), False, False, 0)
        self.ov_empty.pack_start(label("Hızlı başlangıç: sınıfınızı seçin, o sınıfın bütün dersleri MEB "
                                       "programındaki ünite ve konularıyla eklensin.", "dim", wrap=True),
                                 False, False, 0)
        start = button("Sınıfımı seç ve başla", self.preset_dialog, "primary")
        start.set_halign(Gtk.Align.START)
        self.ov_empty.pack_start(start, False, False, 0)
        self.ov_empty.pack_start(label("Ya da sağ üstten “+ Ders” ile kendi dersinizi ekleyin; konu listesini "
                                       "yapıştırabilir ya da asistana çıkarttırabilirsiniz.", "dim", wrap=True),
                                 False, False, 0)
        for w in self.ov_empty.get_children():
            w.show()
        ov.pack_start(self.ov_empty, False, False, 0)
        for w in (self.map, self.ov_empty):
            w.set_no_show_all(True)      # görünürlüğü refresh() belirler, show_all() değil
        self.stack.add_named(scrolled(ov), "overview")
        # Ders
        cv = vbox(6)
        cv.set_border_width(12)
        head = hbox(8)
        self.course_title = label("", "h2", wrap=True)
        head.pack_start(self.course_title, True, True, 0)
        head.pack_start(button("Konu ekle…", lambda: self.add_course_dialog(self.course_id)), False, False, 0)
        head.pack_start(button("Kaynaklar", self.show_course_resources, None,
                               "Dersin genel kaynakları ve asistanın ders notları"), False, False, 0)
        head.pack_start(button("Sil", self.delete_course, "flat"), False, False, 0)
        cv.pack_start(head, False, False, 0)
        self.course_info = label("", "dim", wrap=True)
        cv.pack_start(self.course_info, False, False, 0)
        self.topic_list = Gtk.ListBox()
        self.topic_list.set_selection_mode(Gtk.SelectionMode.NONE)
        cv.pack_start(self.topic_list, False, False, 0)
        # Asistanın son değişiklikleri ve müfredattan çıkardıkları (geri alınabilir)
        self.extra_box = vbox(4)
        cv.pack_start(self.extra_box, False, False, 8)
        self.course_scroll = scrolled(cv)
        self.stack.add_named(self.course_scroll, "course")
        body.pack2(self.stack, True, False)
        self.pack_start(body, True, True, 0)

        # Asistan günlüğü (çalışırken görünür)
        self.log_box = vbox(4)
        self.log_box.set_border_width(8)
        lh = hbox(8)
        self.log_title = label("Asistan", "h2")
        lh.pack_start(self.log_title, False, False, 0)
        lh.pack_start(Gtk.Box(), True, True, 0)
        self.stop_btn = button("Durdur", self.stop_curator, "flat")
        lh.pack_start(self.stop_btn, False, False, 0)
        lh.pack_start(button("Kapat", self._close_log, "flat"), False, False, 0)
        self.log_box.pack_start(lh, False, False, 0)
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log_view.set_left_margin(6)
        self.log_buf = self.log_view.get_buffer()
        sw = scrolled(self.log_view)
        sw.set_size_request(-1, 120)
        self.log_box.pack_start(sw, False, False, 0)
        self.log_box.set_no_show_all(True)
        self.pack_start(self.log_box, False, False, 0)

        app.bus.on("data-changed", self._on_data_changed)
        app.bus.on("dl-state", lambda text: self._update_storage(text))
        app.bus.on("dl-progress", lambda item, pct, text: self._show_storage())
        self.refresh()

    # -- veri ------------------------------------------------------------------
    def refresh(self):
        self.dirty = False
        courses = self.db.list_courses()
        topics = self.db.topics_overview()
        by_course = {c["id"]: [] for c in courses}
        for t in topics:
            by_course.setdefault(t["course_id"], []).append(t)
        terms = sorted({c["term"] for c in courses if c["term"]})
        self.term_lb.set_text(" · ".join(terms))

        # Sol liste: genel bakış + dersler (ilerleme çubuğuyla)
        sel = self.course_id
        self._filling = True
        clear(self.course_list)
        row = Gtk.ListBoxRow()
        row.course_id = None
        row.add(label("Genel bakış", "h2"))
        self.course_list.add(row)
        select_row = row
        for c in courses:
            ts = by_course.get(c["id"], [])
            done = sum(1 for t in ts if t["done"])
            row = Gtk.ListBoxRow()
            row.course_id = c["id"]
            box = vbox(3)
            box.pack_start(label(c["name"], wrap=True), False, False, 0)
            bar = Gtk.ProgressBar()
            bar.set_fraction(done / len(ts) if ts else 0)
            box.pack_start(bar, False, False, 0)
            ready = sum(1 for t in ts if t["ready"] or t["done"])
            box.pack_start(label("%d/%d konu · %d hazır" % (done, len(ts), ready), "dim"), False, False, 0)
            row.add(box)
            self.course_list.add(row)
            if c["id"] == sel:
                select_row = row
        self.course_list.show_all()
        self.course_list.select_row(select_row)
        self._filling = False

        # Genel bakış
        total = len(topics)
        n_done = sum(1 for t in topics if t["done"])
        n_ready = sum(1 for t in topics if not t["done"] and t["ready"])
        n_q = sum(1 for t in topics if topic_state(t) == 1)
        n_none = sum(1 for t in topics if topic_state(t) == 0)
        self.ov_summary.set_text(
            "%d ders · %d konu: %d tamamlandı, %d konunun videosu hazır, %d sırada, %d konunun videosu yok."
            % (len(courses), total, n_done, n_ready, n_q, n_none) if courses else "")
        self.map.set_rows([(c, by_course.get(c["id"], [])) for c in courses])
        self.map.set_visible(bool(courses))
        self.ov_empty.set_visible(not courses)
        self.find_all_btn.set_sensitive(bool(courses) and not self.busy())

        if self.course_id and self.course_id in by_course:
            self._fill_course(self.course_id, by_course[self.course_id])
            self.stack.set_visible_child_name("course")
        else:
            self.course_id = None
            self.stack.set_visible_child_name("overview")
        self._update_storage()

    def _update_storage(self, state=None):
        st = storage_status(self.cfg)
        q = self.db.queue_stats()
        parts = ["Boş yer %s (en az %s boş kalır)" % (fmt_gb(st["free"]), fmt_gb(st["reserve"]))]
        if st["quota"]:
            parts.append("video klasörü %s / %s" % (fmt_gb(st["used"]), fmt_gb(st["quota"])))
        if q["n"]:
            parts.append("indirme sırasında %d video (≈%s)" % (q["n"], fmt_gb(q["bytes"])))
        if q["suggested"]:
            parts.append("%d öneri onay bekliyor" % q["suggested"])
        fetch = getattr(self.app, "fetch", None)
        self._storage_parts, self._fetch_state = parts, state or (fetch.state if fetch else "")
        self._show_storage()
        self.now_btn.set_visible(bool(q["n"]) and not (fetch and fetch.busy))

    def _show_storage(self):
        """Durum satırını yeniden yazar; disk ve sıra bilgisi önbellekten, indirme ilerlemesi canlı.
        İlerleme saniyede birkaç kez gelebilir: burada disk taraması / veritabanı sorgusu yok."""
        parts = list(getattr(self, "_storage_parts", []))
        fetch = getattr(self.app, "fetch", None)
        prog = fetch.progress if fetch and fetch.busy else None
        if prog:
            name, _, detail = prog[1].partition("\n")
            parts.append("İniyor: %s · %s" % (name[:50], detail))
        elif getattr(self, "_fetch_state", ""):
            parts.append(self._fetch_state)
        self.storage_lb.set_text(" · ".join(parts))

    def _fill_course(self, course_id, topics):
        course = next((c for c in self.db.list_courses() if c["id"] == course_id), None)
        if not course:
            return
        self.course_title.set_text(course["name"] + ("  ·  " + course["term"] if course["term"] else ""))
        cands = {}
        for d in self.db.downloads_for_course(course_id):
            cands.setdefault(d["topic_id"], []).append(d)
        vids = {}
        for v in self.db.videos_for_course(course_id):
            vids.setdefault(v["topic_id"], []).append(v)
        res = {}
        for r in self.db.resources_for_course(course_id):
            res.setdefault(r["topic_id"], []).append(r)
        done = sum(1 for t in topics if t["done"])
        info = ("%d konu, %d tamamlandı." % (len(topics), done)) if topics else \
            "Bu derste konu yok. “Konu ekle…” ile ekleyin ya da asistana müfredatı kontrol ettirin."
        if course["checked_at"]:
            info += " Müfredat en son %s tarihinde kontrol edildi." % course["checked_at"][:10]
        self.course_info.set_text(info)
        if course["source"]:
            self.course_info.set_tooltip_text("Kaynak: " + course["source"])
        clear(self.topic_list)
        unit = None
        for t in topics:
            if t["unit"] != unit:
                unit = t["unit"]
                if unit:
                    hr = Gtk.ListBoxRow(activatable=False, selectable=False)
                    hr.add(label(unit, "h2"))
                    self.topic_list.add(hr)
            self.topic_list.add(self._topic_row(t, vids.get(t["id"], []), cands.get(t["id"], []),
                                                res.get(t["id"], [])))
        self.topic_list.show_all()
        self._fill_extra(course_id)

    def _fill_extra(self, course_id):
        clear(self.extra_box)
        arch = self.db.archived_topics(course_id)
        if arch:
            self.extra_box.pack_start(label("Müfredattan çıkarılanlar (%d)" % len(arch), "h2"), False, False, 0)
            for t in arch:
                line = hbox(6)
                line.pack_start(self._sub_line(t["title"]), True, True, 0)
                line.pack_start(button("Geri al", lambda tid=t["id"]: self._unarchive(tid), "flat"), False, False, 0)
                line.pack_start(button("Kalıcı sil", lambda tid=t["id"]: self._delete_topic(tid), "flat",
                                       "Konuyu, notlarını ve kaynaklarını sil"), False, False, 0)
                self.extra_box.pack_start(line, False, False, 0)
        hist = self.db.curator_history(course_id, 12)
        if hist:
            self.extra_box.pack_start(label("Asistanın son değişiklikleri", "h2"), False, False, 0)
            for h in hist:
                self.extra_box.pack_start(self._sub_line("%s · %s: %s" % (h["at"][:16], h["action"], h["detail"])),
                                          False, False, 0)
        self.extra_box.show_all()

    def _topic_row(self, t, videos, cands, resources=()):
        row = Gtk.ListBoxRow(activatable=False, selectable=False)
        outer = vbox(3)
        line = hbox(8)
        chk = Gtk.CheckButton()
        chk.set_active(bool(t["done"]))
        chk.set_tooltip_text("Konu tamamlandı")
        chk.connect("toggled", lambda c, tid=t["id"]: self._set_done(tid, c.get_active()))
        line.pack_start(chk, False, False, 0)
        title = label(t["title"] + ("  ✎" if t["curator_notes"] else ""), "dim" if t["done"] else None, wrap=True)
        if t["curator_notes"]:
            title.set_has_tooltip(True)
            title.set_tooltip_text("Asistanın notları:\n" + t["curator_notes"][-900:])
        line.pack_start(title, True, True, 0)
        ready = [v for v in videos if not v["file_deleted"]]
        if ready:
            first = next((v for v in ready if not v["completed"]), ready[0])
            line.pack_start(button("▶ İzle", lambda vid=first["id"]: self._play(vid), "flat",
                                   first["title"]), False, False, 0)
        line.pack_start(button("Video bul", lambda tid=t["id"]: self.find_for([tid], "videos"), "flat",
                               "Asistan bu konu için video arar (önceki notlarından devam eder)"), False, False, 0)
        line.pack_start(button("Kaynak bul", lambda tid=t["id"]: self.find_for([tid], "resources"), "flat",
                               "Asistan web'de bu konu için kaynak arar"), False, False, 0)
        line.pack_start(button("×", lambda tid=t["id"]: self._archive(tid), "flat",
                               "Müfredattan çıkar (geri alınabilir)"), False, False, 0)
        outer.pack_start(line, False, False, 0)
        for v in videos:
            mark = "✓ izlendi" if v["completed"] else ("dosya silindi" if v["file_deleted"] else "hazır")
            outer.pack_start(self._sub_line("▶ %s · %s · %s" % (v["title"], fmt_ts(v["duration"]), mark)),
                             False, False, 0)
        for d in cands:
            outer.pack_start(self._cand_line(d), False, False, 0)
        for r in resources:
            outer.pack_start(self._res_line(r), False, False, 0)
        row.add(outer)
        return row

    def _sub_line(self, text, tip=None):
        lb = label(text, "dim", wrap=True)
        lb.set_margin_start(30)
        lb.set_ellipsize(Pango.EllipsizeMode.END)
        lb.set_lines(2)
        if tip:
            lb.set_tooltip_text(tip)
        return lb

    KIND_MARK = {"pdf": "PDF", "exercise": "Soru", "book": "Kitap", "web": "Web", "other": "Kaynak", "video": "Video"}

    def _res_line(self, r):
        box = hbox(6)
        text = "%s · %s%s" % (self.KIND_MARK.get(r["kind"], "Kaynak"), r["title"],
                              " — " + r["note"] if r["note"] else "")
        box.pack_start(self._sub_line(text, r["url"] or None), True, True, 0)
        if r["url"]:
            box.pack_start(button("Aç", lambda u=r["url"]: self._open_url(u), "flat", r["url"]), False, False, 0)
        box.pack_start(button("×", lambda i=r["id"]: self._delete_resource(i), "flat", "Kaynağı kaldır"),
                       False, False, 0)
        return box

    def _open_url(self, url):
        try:
            subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.app.notify("Tarayıcı açılamadı: " + url)

    def _delete_resource(self, res_id):
        self.db.delete_resource(res_id)
        self.app.bus.emit("data-changed", "curriculum")

    def _archive(self, topic_id):
        t = self.db.get_topic(topic_id)
        if t:
            self.db.archive_topic(topic_id, True)
            self.db.log_curator(t["course_id"], "konu çıkarıldı", t["title"] + " (öğrenci)", topic_id)
            self.app.bus.emit("data-changed", "curriculum")

    def _unarchive(self, topic_id):
        t = self.db.get_topic(topic_id)
        if t:
            self.db.archive_topic(topic_id, False)
            self.db.log_curator(t["course_id"], "konu geri alındı", t["title"] + " (öğrenci)", topic_id)
            self.app.bus.emit("data-changed", "curriculum")

    def show_course_resources(self):
        if not self.course_id:
            return
        course = self.db.get_course(self.course_id)
        dlg = Gtk.Dialog(title="Kaynaklar · " + course["name"], transient_for=self.app.win, modal=True)
        dlg.set_default_size(620, 460)
        dlg.add_button("Kapat", Gtk.ResponseType.CLOSE)
        box = vbox(6)
        box.set_border_width(10)
        if course["source"]:
            box.pack_start(label("Müfredat kaynağı: " + course["source"], wrap=True, selectable=True), False, False, 0)
        general = [r for r in self.db.resources_for_course(self.course_id) if not r["topic_id"]]
        box.pack_start(label("Dersin genel kaynakları", "h2"), False, False, 4)
        if not general:
            box.pack_start(label("Yok. Asistan müfredatı kontrol ederken resmi belgeleri buraya ekler.", "dim",
                                 wrap=True), False, False, 0)
        for r in general:
            box.pack_start(self._res_line(r), False, False, 0)
        n_topic = sum(1 for r in self.db.resources_for_course(self.course_id) if r["topic_id"])
        box.pack_start(label("Konulara bağlı %d kaynak, konu satırlarının altında." % n_topic, "dim"), False, False, 0)
        box.pack_start(label("Asistanın ders notları", "h2"), False, False, 4)
        notes = Gtk.TextView(editable=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        notes.get_buffer().set_text(course["notes"] or "")
        notes.set_tooltip_text("Asistan her çalışmada bu notları okur; tercihlerinizi buraya yazabilirsiniz "
                               "(ör. “Hoca X'in serisini tercih et”, “video 30 dk'yı geçmesin”).")
        sw = scrolled(notes)
        sw.set_size_request(-1, 160)
        box.pack_start(sw, True, True, 0)
        area = dlg.get_content_area()
        area.pack_start(scrolled(box), True, True, 0)
        dlg.show_all()
        dlg.run()
        buf = notes.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        if text != (course["notes"] or ""):
            self.db.set_course_meta(self.course_id, notes=text)
        dlg.destroy()

    def _cand_line(self, d):
        box = hbox(6)
        status = DL_STATUS.get(d["status"], d["status"])
        text = "⇣ %s · %s · %s · %s" % (d["title"] or d["url"], d["channel"] or "?", fmt_ts(d["duration"]), status)
        tip = d["reason"] or ""
        if d["status"] == "failed" and d["error"]:
            tip = (tip + "\n" if tip else "") + "Hata: " + d["error"]
        box.pack_start(self._sub_line(text, tip or None), True, True, 0)
        if d["status"] == "suggested":
            box.pack_start(button("Sıraya al", lambda i=d["id"]: self._queue(i), "flat"), False, False, 0)
        if d["status"] == "failed":
            box.pack_start(button("Tekrar dene", lambda i=d["id"]: self._queue(i), "flat"), False, False, 0)
        if d["status"] != "downloading":
            box.pack_start(button("Kaldır", lambda i=d["id"]: self._reject(i), "flat",
                                  "Bu videoyu indirme"), False, False, 0)
        return box

    # -- eylemler ------------------------------------------------------------
    def _on_course_selected(self, lb, row):
        if getattr(self, "_filling", False) or row is None:
            return
        self.course_id = row.course_id
        # Listeyi kendi sinyalinin içinde yeniden kurma: bir sonraki boş anda
        GLib.idle_add(lambda: (self.refresh(), self.course_scroll.get_vadjustment().set_value(0), False)[2])

    def _pick_topic(self, course_id, topic_id):
        self.course_id = course_id
        self.refresh()

    def _set_done(self, topic_id, done):
        self.db.set_topic_done(topic_id, done)
        self.app.bus.emit("data-changed", "curriculum")

    def _delete_topic(self, topic_id):
        self.db.delete_topic(topic_id)
        self.app.bus.emit("data-changed", "curriculum")

    def _play(self, video_id):
        self.app.show_page("player")
        self.app.pages["player"].load_video(video_id)

    def _queue(self, dl_id):
        d = self.db.get_download(dl_id)
        if d:
            self.db.queue_download(d["url"], yt_id=d["yt_id"], topic_id=d["topic_id"], priority=10)
            self.app.bus.emit("data-changed", "curriculum")
            self.app.fetch.tick()

    def _reject(self, dl_id):
        d = self.db.get_download(dl_id)
        if d and d["status"] != "downloading":
            self.db.set_download_status(dl_id, "rejected")
            self.app.bus.emit("data-changed", "curriculum")

    def app_fetch_now(self):
        self._update_storage(self.app.fetch.start_now())

    def delete_course(self):
        if not self.course_id:
            return
        dlg = Gtk.MessageDialog(transient_for=self.app.win, modal=True, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.OK_CANCEL,
                                text="Ders ve tüm konuları silinsin mi?")
        dlg.format_secondary_text("İndirilmiş videolar ve notlar silinmez.")
        if dlg.run() == Gtk.ResponseType.OK:
            self.db.delete_course(self.course_id)
            self.course_id = None
            self.app.bus.emit("data-changed", "curriculum")
        dlg.destroy()

    def add_course_dialog(self, course_id=None):
        course = None
        if course_id:
            course = next((c for c in self.db.list_courses() if c["id"] == course_id), None)
        dlg = Gtk.Dialog(title="Konu ekle" if course else "Yeni ders", transient_for=self.app.win, modal=True)
        dlg.set_default_size(560, 460)
        box = dlg.get_content_area()
        box.set_spacing(6)
        box.set_border_width(10)
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        name = Gtk.Entry(text=course["name"] if course else "")
        name.set_placeholder_text("ör. 11. Sınıf Matematik, Fizik I, TYT Türkçe")
        term = Gtk.Entry(text=course["term"] if course else default_term())
        grid.attach(label("Ders", "dim"), 0, 0, 1, 1)
        grid.attach(name, 1, 0, 1, 1)
        grid.attach(label("Dönem", "dim"), 0, 1, 1, 1)
        grid.attach(term, 1, 1, 1, 1)
        name.set_hexpand(True)
        box.pack_start(grid, False, False, 0)
        box.pack_start(label("Konu listesi (isteğe bağlı): izlenceyi / kazanım listesini yapıştırın. Her satır bir "
                             "konu; “# Ünite adı” ya da “:” ile biten satır ünite başlatır.", "dim", wrap=True),
                       False, False, 0)
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        sw = scrolled(tv)
        sw.set_vexpand(True)
        box.pack_start(sw, True, True, 0)
        box.pack_start(label("“Asistan çıkarsın”: liste boşsa asistan dersin dönem konularını kendisi önerir "
                             "(kontrol edin); liste doluysa onu düzenleyip ünitelere ayırır.", "dim", wrap=True),
                       False, False, 0)
        dlg.add_button("İptal", Gtk.ResponseType.CANCEL)
        dlg.add_button("Asistan çıkarsın", 2)
        ok = dlg.add_button("Listeden ekle", Gtk.ResponseType.OK)
        ok.get_style_context().add_class("primary")
        dlg.show_all()
        resp = dlg.run()
        buf = tv.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        cname, cterm = name.get_text().strip(), term.get_text().strip()
        dlg.destroy()
        if resp not in (Gtk.ResponseType.OK, 2) or not cname:
            return
        if resp == Gtk.ResponseType.OK:
            cid = course["id"] if course else self.db.add_course(cname, cterm)
            if course and (cname, cterm) != (course["name"], course["term"]):
                self.db.rename_course(cid, cname, cterm)
            for unit, title in parse_outline(text):
                self.db.add_topic(cid, title, unit)
            self.course_id = cid
            self.app.bus.emit("data-changed", "curriculum")
        else:
            self._ai_build(cname, cterm, text)

    def preset_dialog(self):
        """Sınıf (ve 11-12'de alan) seçilir; o sınıfın dersleri konularıyla birlikte eklenir."""
        dlg = Gtk.Dialog(title="Hazır müfredat", transient_for=self.app.win, modal=True)
        dlg.set_default_size(520, 480)
        box = dlg.get_content_area()
        box.set_spacing(8)
        box.set_border_width(10)
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        grade = Gtk.ComboBoxText()
        for g in presets.GRADES:
            grade.append(g, "%s. sınıf" % g)
        grade.set_active_id("12")
        alan = Gtk.ComboBoxText()
        for a in presets.ALANLAR:
            alan.append(a, a)
        alan.append("", "Bütün dersler")
        alan.set_active_id(presets.SAY)
        alan_lb = label("Alan", "dim")
        term = Gtk.Entry(text=default_term())
        term.set_hexpand(True)
        grid.attach(label("Sınıf", "dim"), 0, 0, 1, 1)
        grid.attach(grade, 1, 0, 1, 1)
        grid.attach(alan_lb, 0, 1, 1, 1)
        grid.attach(alan, 1, 1, 1, 1)
        grid.attach(label("Dönem", "dim"), 0, 2, 1, 1)
        grid.attach(term, 1, 2, 1, 1)
        box.pack_start(grid, False, False, 0)
        info = label("", "dim", wrap=True)
        box.pack_start(info, False, False, 0)
        checks = vbox(2)
        sw = scrolled(checks)
        sw.set_vexpand(True)
        box.pack_start(sw, True, True, 0)
        box.pack_start(label("Var olan dersler ve konular tekrar eklenmez. Listeyi sonra düzenleyebilir, "
                             "asistana kontrol ettirebilirsiniz.", "dim", wrap=True), False, False, 0)

        def rebuild(*_):
            g = grade.get_active_id()
            with_alan = g in presets.ALAN_GRADES
            alan_lb.set_visible(with_alan)
            alan.set_visible(with_alan)
            a = (alan.get_active_id() or None) if with_alan else None
            clear(checks)
            for c in presets.courses_for(g, a):
                n = len(parse_outline(c["outline"]))
                cb = Gtk.CheckButton(label="%s  (%d konu)" % (c["name"], n), active=True)
                cb.course_name = c["name"]
                checks.pack_start(cb, False, False, 0)
            checks.show_all()
            info.set_text("Kaynak: MEB Türkiye Yüzyılı Maarif Modeli programı (tymm.meb.gov.tr). 2026-2027'de "
                          "9, 10 ve 11. sınıflar bu programla okur." if g != "12" else
                          "12. sınıflar 2026-2027'de önceki (2018) programla okur; üniteler o programdandır. "
                          "Asistan “Her şey” kipinde bu listeyi kontrol edebilir.")

        grade.connect("changed", rebuild)
        alan.connect("changed", rebuild)
        dlg.add_button("İptal", Gtk.ResponseType.CANCEL)
        ok = dlg.add_button("Dersleri ekle", Gtk.ResponseType.OK)
        ok.get_style_context().add_class("primary")
        dlg.show_all()
        rebuild()
        resp = dlg.run()
        g = grade.get_active_id()
        names = [cb.course_name for cb in checks.get_children() if cb.get_active()]
        a = (alan.get_active_id() or None) if g in presets.ALAN_GRADES else None
        t = term.get_text().strip()
        dlg.destroy()
        if resp != Gtk.ResponseType.OK or not names:
            return
        n_c, n_t = presets.apply_preset(self.db, g, names, a, t)
        self.course_id = None
        self.app.bus.emit("data-changed", "curriculum")
        if not (n_c or n_t):            # eklenenler genel bakışta görünür; hiçbir şey eklenmediyse söyle
            msg = Gtk.MessageDialog(title="Hazır müfredat", transient_for=self.app.win, modal=True,
                                    message_type=Gtk.MessageType.INFO,
                                    buttons=Gtk.ButtonsType.OK,
                                    text="%s. sınıfın seçilen dersleri zaten ekli; yeni konu yok." % g)
            msg.run()
            msg.destroy()

    # -- asistan ---------------------------------------------------------------
    def _log(self, text, newline=True):
        if not self.log_box.get_visible():
            self.log_box.set_no_show_all(False)
            self.log_box.show_all()
        self.log_buf.insert(self.log_buf.get_end_iter(), text + ("\n" if newline else ""))
        self.log_view.scroll_to_iter(self.log_buf.get_end_iter(), 0, False, 0, 0)

    def _close_log(self):
        if not self.busy():
            self.log_buf.set_text("")
            self.log_box.hide()

    def _ai_build(self, name, term, text):
        if self.busy():
            self._log("Asistan zaten çalışıyor.")
            return
        self.cur_agent = Agent(self.cfg, post, Database)
        self.log_title.set_text("Asistan: müfredat")
        self._log("“%s” için konular çıkarılıyor…" % name)
        src = ("Şu izlence / kazanım listesini düzenleyip ünitelere ayır, anlamı değiştirme:\n" + text) if text else (
            "Türkiye'deki güncel öğretim programını esas al; emin olmadığın konuları ekleme.")
        msg = ("“%s” dersi (%s) için dönem müfredatını add_curriculum ile ekle. Konular öğretim sırasıyla, "
               "ünitelere ayrılmış ve kısa başlıklı olsun (15-40 konu). %s Sonunda kaç konu eklediğini tek "
               "cümleyle söyle." % (name, term or "bu dönem", src))
        self.cur_text = []
        if not self.cur_agent.send(msg, {}, self._cur_delta, self._cur_tool, self._build_done, self._cur_error):
            self.cur_agent = None

    def _build_done(self, changed):
        self._log("".join(self.cur_text).strip() or "Bitti.")
        self.cur_agent = None
        c = self.db.list_courses()
        if c:
            self.course_id = c[-1]["id"] if self.course_id is None else self.course_id
        self.app.bus.emit("data-changed", "curriculum")

    def busy(self):
        return bool(self.cur_agent) or bool(self.session and self.session.running)

    def run_session(self):
        mode = self.mode_combo.get_active_id() or "all"
        minutes = int(self.budget.get_value())
        if minutes != int(self.cfg.get("curator_budget_min") or 15):
            self.cfg.set("curator_budget_min", minutes)
            self.cfg.save()
        self._start_session(mode, minutes, self.course_id)

    def find_for(self, topic_ids, kind="videos"):
        """Tek konu için kısa çalışma (en fazla 5 dk)."""
        self._start_session(kind, min(5, int(self.budget.get_value())), None, topic_ids)

    def _start_session(self, mode, minutes, course_id, topic_ids=None):
        if self.busy():
            self._log("Asistan zaten çalışıyor.")
            return
        self.log_buf.set_text("")
        s = curator.Session(self.cfg, self.db, Database, post, minutes, mode, course_id, topic_ids)
        s.on_log = self._log
        s.on_tool = self._session_tool
        s.on_changed = lambda: self.app.bus.emit("data-changed", "curriculum")
        s.on_finish = self._session_finished
        self.session = s
        scope = self.db.get_course(course_id)["name"] if course_id else "bütün dersler"
        self.log_title.set_text("Asistan · %s" % (scope if not topic_ids else "tek konu"))
        self.find_all_btn.set_sensitive(False)
        if s.start():
            GLib.timeout_add_seconds(5, self._session_tick)

    def _session_tick(self):
        s = self.session
        if not s or not s.running:
            return False
        left = s.check()
        self.log_title.set_text("Asistan · kalan %d:%02d%s" % (
            left // 60, left % 60, " · bağlantı bekleniyor (süre durdu)" if s.waiting_net else ""))
        return True

    TOOL_TEXT = {"search_videos": "YouTube'da aranıyor", "select_videos": "video seçiliyor",
                 "web_search": "web'de aranıyor", "read_page": "okunuyor", "add_resource": "kaynak ekleniyor",
                 "add_topics": "konu ekleniyor", "update_topics": "konu düzeltiliyor",
                 "archive_topics": "konu çıkarılıyor", "reorder_topics": "sıra düzenleniyor",
                 "save_course_notes": "notlar kaydediliyor", "remove_candidate": "aday kaldırılıyor",
                 "list_curriculum": "müfredat okunuyor", "get_storage_status": "depolama kontrol ediliyor"}

    def _session_tool(self, name, args):
        detail = args.get("query") or args.get("url") or args.get("title") or ""
        self._log("  · %s%s" % (self.TOOL_TEXT.get(name, name), ": " + str(detail)[:90] if detail else ""))

    def _session_finished(self, summary):
        self.session = None
        self.find_all_btn.set_sensitive(True)
        self.log_title.set_text("Asistan")
        self.app.bus.emit("data-changed", "curriculum")
        q = self.db.queue_stats()
        if q["n"]:
            self._log("İndirme sırasında %d video var (≈%s); cihaz boştayken veya gece inecek."
                      % (q["n"], fmt_gb(q["bytes"])))
        self.app.fetch.tick()

    def stop_curator(self):
        if self.session:
            self.session.stop()
        if self.cur_agent:
            self.cur_agent.cancel()

    def _cur_delta(self, text):
        self.cur_text.append(text)

    def _cur_tool(self, name, args=None):
        self._session_tool(name, args or {})

    def _cur_error(self, msg):
        self._log("  Hata: %s" % msg)
        self.cur_agent = None
        self.find_all_btn.set_sensitive(True)

    # -- sayfa arayüzü -------------------------------------------------------------
    def _on_data_changed(self, what=None):
        if what not in (None, "curriculum", "videos", "downloads"):
            return
        if self.get_mapped():
            self.refresh()
        else:
            self.dirty = True

    def on_show(self):
        if self.dirty:
            self.refresh()
        else:
            self._update_storage()

    def on_key(self, event, keyname):
        return False

    def shutdown(self):
        self.stop_curator()
