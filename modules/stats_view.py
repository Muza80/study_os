"""İstatistikler: özet kutucukları + 14 günlük çubuk grafik + 18 haftalık ısı haritası.

Matplotlib yerine doğrudan Cairo: ek bellek yok, çizim milisaniyeler sürer.
Veri yalnızca sayfa açıldığında / veri değiştiğinde okunur; fare gezinince
yalnızca ipucu (tooltip) hesaplanır, yeniden çizim yapılmaz.
"""
import datetime as dt
import math

from gi.repository import Gtk

from modules.common import fmt_min, hbox, label, vbox

SURFACE = (0x16 / 255, 0x18 / 255, 0x1d / 255)
GRID = (0x2a / 255, 0x2e / 255, 0x38 / 255)
TEXT_DIM = (0x8b / 255, 0x91 / 255, 0x9c / 255)
TEXT = (0xd7 / 255, 0xda / 255, 0xe0 / 255)
BAR = (0x7a / 255, 0xa2 / 255, 0xf7 / 255)
GOAL = (0xe0 / 255, 0xaf / 255, 0x68 / 255)
# Tek tonlu (mavi) sıralı rampa: koyu zeminde az = sönük, çok = parlak
RAMP = [(0x22, 0x25, 0x2d), (0x1f, 0x3a, 0x66), (0x2b, 0x52, 0x99), (0x4a, 0x74, 0xc9), (0x7a, 0xa2, 0xf7)]
RAMP = [tuple(c / 255 for c in rgb) for rgb in RAMP]
DAYS_SHORT = ["Pt", "Sa", "Ça", "Pe", "Cu", "Ct", "Pz"]
BAR_DAYS = 14
HEAT_WEEKS = 18


def _rounded_top_rect(cr, x, y, w, h, r=4):
    """Üst köşeleri yuvarlak, tabana oturan çubuk."""
    r = min(r, w / 2, h)
    cr.move_to(x, y + h)
    cr.line_to(x, y + r)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.arc(x + w - r, y + r, r, 1.5 * math.pi, 2 * math.pi)
    cr.line_to(x + w, y + h)
    cr.close_path()


class StatsView(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.app, self.db = app, app.db
        self.set_border_width(14)
        self.dirty = True
        self.daily = {}
        self.bar_hits = []    # (x0, x1, gün, saniye) ipucu için
        self.heat_hits = []   # (x, y, size, gün, saniye)

        self.pack_start(label("İstatistikler", "h1"), False, False, 0)
        self.tiles = hbox(10)
        self.tile_labels = {}
        for key, title in (("today", "Bugün"), ("week", "Son 7 gün"), ("streak", "Seri"),
                           ("videos", "Videolar"), ("cards", "Kart sırada"), ("reviews", "Bugün tekrar")):
            box = vbox(2)
            box.get_style_context().add_class("card-box")
            val = label("–", "h1")
            box.pack_start(label(title, "dim"), False, False, 0)
            box.pack_start(val, False, False, 0)
            self.tile_labels[key] = val
            self.tiles.pack_start(box, True, True, 0)
        self.pack_start(self.tiles, False, False, 0)

        self.pack_start(label("Son 14 gün · günlük odak (dakika)", "h2"), False, False, 4)
        self.bars = Gtk.DrawingArea()
        self.bars.set_size_request(-1, 200)
        self.bars.set_has_tooltip(True)
        self.bars.connect("draw", self._draw_bars)
        self.bars.connect("query-tooltip", self._bar_tooltip)
        self.pack_start(self.bars, True, True, 0)

        self.pack_start(label("Son 18 hafta", "h2"), False, False, 4)
        self.heat = Gtk.DrawingArea()
        self.heat.set_size_request(-1, 150)
        self.heat.set_has_tooltip(True)
        self.heat.connect("draw", self._draw_heat)
        self.heat.connect("query-tooltip", self._heat_tooltip)
        self.pack_start(self.heat, False, False, 0)

        app.bus.on("data-changed", self._on_data_changed)

    # -- veri ----------------------------------------------------------------------
    def refresh(self):
        s = self.db.summary()
        self.daily = self.db.daily_focus(HEAT_WEEKS * 7 + 7)
        t = self.tile_labels
        t["today"].set_text(fmt_min(s["today_focus"]))
        t["week"].set_text(fmt_min(s["week_focus"]))
        t["streak"].set_text("%d gün" % s["streak"])
        t["videos"].set_text("%d / %d" % (s["videos_done"], s["videos_total"]))
        t["cards"].set_text("%d / %d" % (s["cards_due"], s["cards_total"]))
        t["reviews"].set_text(str(s["reviews_today"]))
        self.dirty = False
        self.bars.queue_draw()
        self.heat.queue_draw()

    def _on_data_changed(self, *a):
        if self.app.is_visible_page(self):
            self.refresh()
        else:
            self.dirty = True

    def on_show(self):
        # Odak süresi sayaçla sürekli değiştiği için her açılışta tazele (tek sorgu, ucuz)
        self.refresh()

    def on_key(self, event, keyname):
        return False

    def shutdown(self):
        pass

    # -- çubuk grafik ------------------------------------------------------------------
    def _draw_bars(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        cr.set_source_rgb(*SURFACE)
        cr.paint()
        today = dt.date.today()
        days = [today - dt.timedelta(days=i) for i in range(BAR_DAYS - 1, -1, -1)]
        mins = [self.daily.get(d.isoformat(), 0) / 60.0 for d in days]
        goal = float(self.app.cfg.get("daily_goal_min") or 0)
        top = max(max(mins or [0]), goal, 30.0) * 1.15
        left, right, tpad, bpad = 36, 8, 10, 22
        pw, ph = w - left - right, h - tpad - bpad
        cr.select_font_face("Sans")
        cr.set_font_size(10)

        # ızgara: 3 yatay çizgi, sönük
        cr.set_line_width(1)
        for i in range(4):
            v = top * i / 3
            y = tpad + ph - ph * v / top
            cr.set_source_rgb(*GRID)
            cr.move_to(left, int(y) + 0.5)
            cr.line_to(w - right, int(y) + 0.5)
            cr.stroke()
            cr.set_source_rgb(*TEXT_DIM)
            cr.move_to(2, y + 3)
            cr.show_text("%d" % round(v))

        slot = pw / float(BAR_DAYS)
        bw = max(4.0, min(28.0, slot - 2))     # çubuklar arası >= 2px boşluk
        self.bar_hits = []
        imax = mins.index(max(mins)) if any(mins) else -1
        for i, (d, m) in enumerate(zip(days, mins)):
            x = left + i * slot + (slot - bw) / 2
            bh = ph * m / top
            if bh > 0:
                cr.set_source_rgb(*BAR)
                _rounded_top_rect(cr, x, tpad + ph - bh, bw, bh)
                cr.fill()
            self.bar_hits.append((left + i * slot, left + (i + 1) * slot, d, m))
            # x ekseni: gün kısaltması (bugün vurgulu)
            cr.set_source_rgb(*(TEXT if d == today else TEXT_DIM))
            txt = DAYS_SHORT[d.weekday()]
            ext = cr.text_extents(txt)
            cr.move_to(x + bw / 2 - ext.width / 2, h - 6)
            cr.show_text(txt)
            # seçici etiket: yalnızca en yüksek gün ve bugün
            if m > 0 and (i == imax or d == today):
                cr.set_source_rgb(*TEXT)
                val = "%d" % round(m)
                ext = cr.text_extents(val)
                cr.move_to(x + bw / 2 - ext.width / 2, tpad + ph - bh - 4)
                cr.show_text(val)

        if goal > 0:   # hedef çizgisi (kesikli)
            y = tpad + ph - ph * goal / top
            cr.set_source_rgb(*GOAL)
            cr.set_dash([4, 3])
            cr.set_line_width(1.5)
            cr.move_to(left, y)
            cr.line_to(w - right, y)
            cr.stroke()
            cr.set_dash([])
            cr.move_to(w - right - 70, y - 4)
            cr.show_text("hedef %d dk" % goal)
        return False

    def _bar_tooltip(self, area, x, y, keyboard, tooltip):
        for x0, x1, d, m in self.bar_hits:
            if x0 <= x < x1:
                tooltip.set_text("%s %s · %s" % (d.strftime("%d.%m"), DAYS_SHORT[d.weekday()],
                                                 fmt_min(m * 60)))
                return True
        return False

    # -- ısı haritası --------------------------------------------------------------------
    def _level(self, secs, goal_s):
        if secs <= 0:
            return 0
        if not goal_s:
            return 4
        r = secs / goal_s
        return 1 if r < 0.25 else 2 if r < 0.6 else 3 if r < 1 else 4

    def _draw_heat(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        cr.set_source_rgb(*SURFACE)
        cr.paint()
        left, tpad = 26, 4
        size = max(8.0, min(16.0, (h - tpad - 26) / 7.0, (w - left - 10) / float(HEAT_WEEKS) - 2))
        gap = 2
        goal_s = float(self.app.cfg.get("daily_goal_min") or 0) * 60
        today = dt.date.today()
        start = today - dt.timedelta(days=today.weekday() + 7 * (HEAT_WEEKS - 1))
        cr.select_font_face("Sans")
        cr.set_font_size(9)
        cr.set_source_rgb(*TEXT_DIM)
        for r, name in ((0, "Pt"), (2, "Ça"), (4, "Cu"), (6, "Pz")):
            cr.move_to(0, tpad + r * (size + gap) + size - 2)
            cr.show_text(name)
        self.heat_hits = []
        for wk in range(HEAT_WEEKS):
            for wd in range(7):
                d = start + dt.timedelta(days=wk * 7 + wd)
                if d > today:
                    continue
                secs = self.daily.get(d.isoformat(), 0)
                x, y = left + wk * (size + gap), tpad + wd * (size + gap)
                cr.set_source_rgb(*RAMP[self._level(secs, goal_s)])
                cr.rectangle(x, y, size, size)
                cr.fill()
                if d == today:
                    cr.set_source_rgb(*TEXT)
                    cr.set_line_width(1)
                    cr.rectangle(x + 0.5, y + 0.5, size - 1, size - 1)
                    cr.stroke()
                self.heat_hits.append((x, y, size, d, secs))
        # açıklama: az -> çok
        ly = tpad + 7 * (size + gap) + 6
        cr.set_source_rgb(*TEXT_DIM)
        cr.move_to(left, ly + 9)
        cr.show_text("az")
        for i, c in enumerate(RAMP):
            cr.set_source_rgb(*c)
            cr.rectangle(left + 18 + i * 12, ly, 10, 10)
            cr.fill()
        cr.set_source_rgb(*TEXT_DIM)
        cr.move_to(left + 18 + len(RAMP) * 12 + 4, ly + 9)
        cr.show_text("çok (hedefe göre)")
        return False

    def _heat_tooltip(self, area, x, y, keyboard, tooltip):
        for hx, hy, s, d, secs in self.heat_hits:
            if hx <= x < hx + s and hy <= y < hy + s:
                tooltip.set_text("%s · %s" % (d.strftime("%d.%m.%Y"), fmt_min(secs) if secs else "çalışma yok"))
                return True
        return False
