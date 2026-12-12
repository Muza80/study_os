"""Takvim: yerleşik Gtk.Calendar + günün görevleri + sınav geri sayımı."""
import datetime as dt

from gi.repository import Gtk

from database import EVENT_KINDS
from modules.common import button, clear, fmt_min, hbox, label, scrolled, vbox

MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
          "Eylül", "Ekim", "Kasım", "Aralık"]
DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
KIND_CSS = {"exam": "danger", "task": "accent", "video": "ok", "review": "warn"}


class CalendarView(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.app, self.db = app, app.db
        self.set_border_width(14)
        self.dirty = False

        left = vbox(10)
        self.cal = Gtk.Calendar()
        self.cal.set_display_options(Gtk.CalendarDisplayOptions.SHOW_HEADING |
                                     Gtk.CalendarDisplayOptions.SHOW_DAY_NAMES |
                                     Gtk.CalendarDisplayOptions.SHOW_WEEK_NUMBERS)
        self.cal.connect("day-selected", lambda *_: self.refresh_day())
        self.cal.connect("month-changed", lambda *_: self.refresh_marks())
        left.pack_start(self.cal, False, False, 0)
        left.pack_start(button("Bugün", self.go_today, "flat"), False, False, 0)
        left.pack_start(label("Yaklaşan sınavlar", "h2"), False, False, 6)
        self.exams = vbox(4)
        left.pack_start(self.exams, False, False, 0)
        self.pack_start(left, False, False, 0)

        right = vbox(8)
        self.day_lb = label("", "h1")
        right.pack_start(self.day_lb, False, False, 0)
        self.info_lb = label("", "dim", wrap=True)
        right.pack_start(self.info_lb, False, False, 0)
        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.NONE)
        right.pack_start(scrolled(self.list), True, True, 0)

        form = hbox(6)
        self.title_entry = Gtk.Entry()
        self.title_entry.set_placeholder_text("Yeni görev / sınav / video hedefi…")
        self.title_entry.connect("activate", lambda *_: self.add_event())
        self.kind = Gtk.ComboBoxText()
        for k, v in EVENT_KINDS.items():
            self.kind.append(k, v)
        self.kind.set_active_id("task")
        form.pack_start(self.title_entry, True, True, 0)
        form.pack_start(self.kind, False, False, 0)
        form.pack_start(button("Ekle", self.add_event, "primary"), False, False, 0)
        right.pack_start(form, False, False, 0)
        self.pack_start(right, True, True, 0)

        app.bus.on("data-changed", self._on_data_changed)
        self.refresh()

    def selected_date(self):
        y, m, d = self.cal.get_date()   # GTK3: ay 0'dan başlar
        return dt.date(y, m + 1, d)

    def go_today(self):
        t = dt.date.today()
        self.cal.select_month(t.month - 1, t.year)
        self.cal.select_day(t.day)

    def refresh(self):
        self.refresh_marks()
        self.refresh_day()
        self.refresh_exams()
        self.dirty = False

    def refresh_marks(self):
        y, m, _ = self.cal.get_date()
        self.cal.clear_marks()
        for day in self.db.days_with_events(y, m + 1):
            self.cal.mark_day(day)

    def refresh_day(self):
        d = self.selected_date()
        self.day_lb.set_text("%d %s %d, %s" % (d.day, MONTHS[d.month - 1], d.year, DAYS[d.weekday()]))
        info = []
        if d == dt.date.today():
            s = self.db.summary()
            info.append("Bugün %s çalıştın (hedef %d dk) · %d kart sırada · seri %d gün" % (
                fmt_min(s["today_focus"]), int(self.app.cfg.get("daily_goal_min")), s["cards_due"], s["streak"]))
        else:
            secs = self.db.daily_focus(max(1, (dt.date.today() - d).days + 1)).get(d.isoformat(), 0)
            if secs:
                info.append("Bu gün %s çalışılmış." % fmt_min(secs))
        self.info_lb.set_text("  ".join(info))

        clear(self.list)
        events = self.db.events_on(d.isoformat())
        if not events:
            self.list.add(label("Bu gün için kayıt yok.", "dim"))
        for e in events:
            row = hbox(8)
            chk = Gtk.CheckButton()
            chk.set_active(bool(e["done"]))
            eid = e["id"]
            chk.connect("toggled", lambda c, eid=eid: self._set_done(eid, c.get_active()))
            row.pack_start(chk, False, False, 0)
            row.pack_start(label(EVENT_KINDS.get(e["kind"], e["kind"]), KIND_CSS.get(e["kind"], "dim")),
                           False, False, 0)
            row.pack_start(label(e["title"], "dim" if e["done"] else None, wrap=True), True, True, 0)
            row.pack_end(button("×", lambda eid=eid: self._delete(eid), "flat", "Sil"), False, False, 0)
            self.list.add(row)
        self.list.show_all()

    def refresh_exams(self):
        clear(self.exams)
        exams = self.db.upcoming_exams()
        if not exams:
            self.exams.pack_start(label("Kayıtlı sınav yok.", "dim"), False, False, 0)
        today = dt.date.today()
        for e in exams:
            days = (dt.date.fromisoformat(e["day"]) - today).days
            when = "BUGÜN" if days == 0 else "%d gün" % days
            css = "danger" if days <= 3 else "warn" if days <= 10 else "accent"
            row = hbox(8, label(when, css + " mono"), label(e["title"], wrap=True))
            self.exams.pack_start(row, False, False, 0)
        self.exams.show_all()

    def add_event(self):
        title = self.title_entry.get_text().strip()
        if not title:
            return
        self.db.add_event(self.selected_date().isoformat(), title, self.kind.get_active_id() or "task")
        self.title_entry.set_text("")
        self.app.bus.emit("data-changed", "events")

    def _set_done(self, eid, done):
        self.db.set_event_done(eid, done)
        self.app.bus.emit("data-changed", "events")

    def _delete(self, eid):
        self.db.delete_event(eid)
        self.app.bus.emit("data-changed", "events")

    def _on_data_changed(self, what=None):
        if what in (None, "events", "cards"):
            if self.app.is_visible_page(self):
                self.refresh()
            else:
                self.dirty = True

    def on_show(self):
        if self.dirty:
            self.refresh()

    def on_key(self, event, keyname):
        return False

    def shutdown(self):
        pass
