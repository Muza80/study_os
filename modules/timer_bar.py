"""Üst bar: Pomodoro / kronometre + bugünkü odak süresi.

- Saniye sayımı GLib.timeout_add_seconds ile: yalnızca sayaç çalışırken bir
  kaynak var, durunca tamamen kaldırılıyor (boşta sıfır CPU).
- Odak süresi her saniye değil, faz bitince / durdurunca / 5 dakikada bir
  veritabanına yazılır (eMMC'yi yormamak için).
"""
import threading

from gi.repository import GLib, Gtk

from core import net
from modules.common import button, fmt_min, hbox, label, post

NET_CHECK_S = 30       # bağlantı göstergesi: /sys okuması 30 sn'de bir
NET_PROBE_S = 120      # başka trafik yoksa en fazla 2 dk'da bir tek TCP yoklaması

PHASE_TEXT = {"focus": "Odak", "short": "Kısa mola", "long": "Uzun mola", "stopwatch": "Kronometre"}
FLUSH_EVERY = 300


class TimerBar(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.app = app
        self.get_style_context().add_class("topbar")
        self.mode = "pomodoro"        # veya "stopwatch"
        self.phase = "focus"
        self.running = False
        self.auto_paused = False      # video durdu diye mi durdu?
        self.cycle = 0
        self.remaining = self._phase_len()
        self.elapsed = 0              # kronometre
        self.unlogged = 0             # henüz DB'ye yazılmamış odak saniyesi
        self.today_base = 0
        self._src = None

        self.phase_lb = label("Odak", "dim")
        self.time_lb = label(self._fmt(self.remaining), "big-time")
        self.start_btn = button("▶  Başlat", self.toggle, "primary", "Başlat / duraklat (Ctrl+Boşluk)")
        self.reset_btn = button("↺", self.reset, "flat", "Sıfırla")
        self.skip_btn = button("»", self.skip, "flat", "Sonraki faza geç")
        self.mode_btn = button("Kronometre", self.toggle_mode, "flat", "Pomodoro / kronometre")
        self.cycle_lb = label("", "dim")

        self.today_lb = label("", "dim")
        self.goal_bar = Gtk.ProgressBar()
        self.goal_bar.set_size_request(120, -1)
        self.goal_bar.set_valign(Gtk.Align.CENTER)
        self.due_btn = button("", lambda: app.show_page("cards"), "flat", "Sırası gelen kartlar")
        # görünürlüğünü biz yönettiğimiz için show_all() bunlara dokunmasın
        self.skip_btn.set_no_show_all(True)
        self.due_btn.set_no_show_all(True)
        self.net_lb = label("⚠ Bağlantı yok", "warn")
        self.net_lb.set_tooltip_text("İndirmeler ve asistan bekliyor; bağlantı gelince kaldıkları yerden sürer.")
        self.net_lb.set_no_show_all(True)
        self._probing = False

        left = hbox(8, self.phase_lb, self.time_lb, self.start_btn, self.reset_btn,
                    self.skip_btn, self.mode_btn, self.cycle_lb)
        self.right = hbox(8, self.net_lb, self.due_btn, self.today_lb, self.goal_bar)
        self.pack_start(left, False, False, 0)
        self.pack_end(self.right, False, False, 0)

        app.bus.on("video-play", self._on_video_play)
        app.bus.on("video-pause", self._on_video_pause)
        app.bus.on("data-changed", lambda *a: self.refresh_today())
        net.on_change(lambda ok: post(self._show_net, ok))      # indirme/asistan sonuçlarından, yoklamasız
        GLib.timeout_add_seconds(NET_CHECK_S, self._check_net)
        GLib.timeout_add_seconds(3, lambda: (self._check_net(), False)[1])
        self._update_style()
        self.refresh_today()

    # -- yardımcılar --------------------------------------------------------
    @staticmethod
    def _fmt(sec):
        sec = max(0, int(sec))
        h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
        return "%d:%02d:%02d" % (h, m, s) if h else "%02d:%02d" % (m, s)

    def _phase_len(self):
        cfg = self.app.cfg
        key = {"focus": "pomo_work", "short": "pomo_short", "long": "pomo_long"}[self.phase]
        return int(cfg.get(key)) * 60

    def _is_focus(self):
        return self.mode == "stopwatch" or self.phase == "focus"

    def _update_style(self):
        ctx = self.get_style_context()
        ctx.remove_class("focus")
        ctx.remove_class("break")
        if self.running:
            ctx.add_class("focus" if self._is_focus() else "break")
        self.start_btn.set_label("❚❚  Duraklat" if self.running else "▶  Başlat")
        self.phase_lb.set_text(PHASE_TEXT["stopwatch" if self.mode == "stopwatch" else self.phase])
        self.skip_btn.set_visible(self.mode == "pomodoro")
        n = int(self.app.cfg.get("pomo_cycles"))
        self.cycle_lb.set_text("" if self.mode == "stopwatch" else "%d/%d" % (self.cycle % n + 1, n))

    def _render(self):
        self.time_lb.set_text(self._fmt(self.elapsed if self.mode == "stopwatch" else self.remaining))
        self._render_today()

    def _render_today(self):
        total = self.today_base + self.unlogged
        goal = int(self.app.cfg.get("daily_goal_min")) * 60
        self.today_lb.set_text("Bugün " + fmt_min(total))
        self.goal_bar.set_fraction(min(1.0, total / goal) if goal else 0)

    # -- bağlantı göstergesi -------------------------------------------------------
    def _show_net(self, ok):
        self.net_lb.set_visible(ok is False)

    def _check_net(self):
        if net.link_up() is False:
            net.mark(False)                  # kablosuz kopmuş: yoklamaya gerek yok
        elif not self._probing and (net.known() is not True or net.age() > NET_PROBE_S):
            self._probing = True

            def probe():
                try:
                    net.online(max_age=0)
                finally:
                    post(setattr, self, "_probing", False)
            threading.Thread(target=probe, daemon=True).start()
        self._show_net(net.known())
        return True

    def refresh_today(self):
        s = self.app.db.summary()
        self.today_base = s["today_focus"]
        self.due_btn.set_label("Kart: %d" % s["cards_due"])
        self.due_btn.set_visible(s["cards_due"] > 0)
        self._render_today()

    def set_compact(self, compact):
        """Zen modunda yalnızca sayaç kalsın."""
        for w in (self.reset_btn, self.skip_btn, self.mode_btn, self.right):
            w.set_visible(not compact)
        if not compact:
            self._update_style()

    # -- kontrol -------------------------------------------------------------
    def start(self):
        if self.running:
            return
        self.running = True
        self.auto_paused = False
        self._src = GLib.timeout_add_seconds(1, self._tick)
        self._update_style()
        if self._is_focus():
            self.app.bus.emit("focus-start")

    def pause(self, auto=False):
        if not self.running:
            return
        self.running = False
        self.auto_paused = auto
        if self._src:
            GLib.source_remove(self._src)
            self._src = None
        self.flush()
        self._update_style()

    def toggle(self):
        self.pause() if self.running else self.start()

    def reset(self):
        self.pause()
        self.elapsed = 0
        self.remaining = self._phase_len() if self.mode == "pomodoro" else 0
        self._render()

    def skip(self):
        self.pause()
        self._next_phase(auto_start=False)

    def toggle_mode(self):
        self.pause()
        self.mode = "stopwatch" if self.mode == "pomodoro" else "pomodoro"
        self.mode_btn.set_label("Pomodoro" if self.mode == "stopwatch" else "Kronometre")
        self.phase = "focus"
        self.reset()
        self._update_style()

    def flush(self):
        if self.unlogged >= 30:
            vid = self.app.current_video_id()
            self.app.db.log_session(self.unlogged, "focus", vid)
            self.today_base += self.unlogged
        self.unlogged = 0
        self._render_today()

    def _tick(self):
        if self._is_focus():
            self.unlogged += 1
            if self.unlogged >= FLUSH_EVERY:
                self.flush()
        if self.mode == "stopwatch":
            self.elapsed += 1
        else:
            self.remaining -= 1
            if self.remaining <= 0:
                self._src = None
                self.running = False
                self.flush()
                self._next_phase(auto_start=self.phase == "focus")
                self.app.notify("Mola zamanı!" if self.phase != "focus" else "Mola bitti, odaklanma zamanı.")
                return False
        self._render()
        return True

    def _next_phase(self, auto_start):
        if self.phase == "focus":
            self.cycle += 1
            n = int(self.app.cfg.get("pomo_cycles"))
            self.phase = "long" if self.cycle % n == 0 else "short"
            self.remaining = self._phase_len()
            self._update_style()
            self._render()
            self.app.bus.emit("break-start")
            if auto_start:      # mola kendiliğinden başlar
                self.start()
        else:
            self.phase = "focus"
            self.remaining = self._phase_len()
            self._update_style()
            self._render()

    # -- video bağlantısı ------------------------------------------------------
    def _on_video_play(self):
        if not self.app.cfg.get("pause_timer_with_video") or not self._is_focus():
            return
        if not self.running:      # video oynayınca odak sayacı başlasın
            self.start()

    def _on_video_pause(self):
        if self.app.cfg.get("pause_timer_with_video") and self.running and self._is_focus():
            self.pause(auto=True)

    def shutdown(self):
        self.pause()
