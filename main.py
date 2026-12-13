#!/usr/bin/env python3
"""Study OS - düşük donanımlı cihazlar için ders çalışma ortamı (GTK3).

Açılış hızını ve RAM'i korumak için:
- Erişilebilirlik veriyolu kapalı (NO_AT_BRIDGE) ve animasyonlar kapalı.
- Sekmeler "tembel" yüklenir: bir sayfanın modülü ilk açıldığında import edilir.
- Tek örnek kilidi: yanlışlıkla iki kez açıp RAM'i ikiye katlamayı engeller.
"""
import os
import signal
import sys
import time

os.environ.setdefault("NO_AT_BRIDGE", "1")
os.environ.setdefault("GDK_BACKEND", "x11")   # mpv gömme için X11 penceresi gerekir
os.environ.pop("WAYLAND_DISPLAY", None)       # mpv/vaapi de Wayland'ı denemesin (WSLg vb.)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import importlib  # noqa: E402

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from config import APP_NAME, BACKUP_DIR, DATA_DIR, Config  # noqa: E402
from core.fetcher import FetchManager, try_lock  # noqa: E402
from database import Database, daily_backup  # noqa: E402
from modules.common import Bus, label, post, vbox  # noqa: E402
from modules.theme import CSS  # noqa: E402
from modules.timer_bar import TimerBar  # noqa: E402

# (kimlik, menü yazısı, modül, sınıf)
PAGES = [
    ("player", "▶  Oynatıcı", "modules.player_view", "PlayerView"),
    ("curriculum", "☰  Müfredat", "modules.curriculum_view", "CurriculumView"),
    ("calendar", "▦  Takvim", "modules.calendar_view", "CalendarView"),
    ("cards", "◆  Kartlar", "modules.flashcards", "FlashcardsView"),
    ("stats", "▮  İstatistik", "modules.stats_view", "StatsView"),
    ("ai", "✦  Asistan", "modules.assistant_view", "AssistantView"),
    ("settings", "⚙  Ayarlar", "modules.settings_view", "SettingsView"),
]


def single_instance_lock():
    try:
        import fcntl
    except ImportError:      # Windows'ta geliştirme: kilit yok
        return True
    os.makedirs(DATA_DIR, exist_ok=True)
    f = open(os.path.join(DATA_DIR, "app.lock"), "w")
    for _ in range(10):      # arka plan indirmesi kilidi bir anlığına yokluyor olabilir
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f  # dosya açık kaldıkça kilit sürer
        except OSError:
            time.sleep(0.1)
    return None


class StudyApp:
    def __init__(self):
        self.cfg = Config()
        self.db = Database()
        self.bus = Bus()
        self.pages = {}         # kimlik -> widget (oluşturulanlar)
        self.buttons = {}
        self.current = None
        self.zen = False
        self._setup_fetch()

        settings = Gtk.Settings.get_default()
        settings.set_property("gtk-enable-animations", False)
        settings.set_property("gtk-application-prefer-dark-theme", True)
        provider = Gtk.CssProvider()
        try:
            provider.load_from_data(CSS)
        except GLib.Error as e:
            print("CSS uyarısı:", e, file=sys.stderr)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.win = Gtk.Window(title=APP_NAME)
        self.win.set_default_size(1100, 680)
        self.win.set_icon_name("accessories-dictionary")
        self.win.connect("delete-event", self.on_quit)
        self.win.connect("key-press-event", self.on_key)

        root = vbox(0)
        self.timer = TimerBar(self)
        root.pack_start(self.timer, False, False, 0)
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.sidebar = vbox(2)
        self.sidebar.get_style_context().add_class("sidebar")
        self.sidebar.set_size_request(150, -1)
        self.sidebar.pack_start(label("Study OS", "brand"), False, False, 0)
        for i, (pid, text, _m, _c) in enumerate(PAGES):
            b = Gtk.Button(label=text)
            b.get_child().set_xalign(0)
            b.set_tooltip_text("Ctrl+%d" % (i + 1))
            b.connect("clicked", lambda _b, pid=pid: self.show_page(pid))
            self.buttons[pid] = b
            self.sidebar.pack_start(b, False, False, 0)
        hint = label("F11: odak modu", "dim", xalign=0.5)
        self.sidebar.pack_end(hint, False, False, 8)
        body.pack_start(self.sidebar, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        body.pack_start(self.stack, True, True, 0)
        root.pack_start(body, True, True, 0)
        self.win.add(root)

        display = Gdk.Display.get_default()
        mon = display.get_primary_monitor() or display.get_monitor(0) if display else None
        if mon:
            geo = mon.get_geometry()
            if geo.width <= 1366 or geo.height <= 800:   # küçük ekranda tam boy aç
                self.win.maximize()
        self.win.show_all()
        self.show_page("player")

    # -- indirme sırası ---------------------------------------------------------------
    def _setup_fetch(self):
        """Tek indirme yöneticisi: elle eklenenler hemen, asistanın seçtikleri cihaz boştayken iner."""
        self._dl_lock = None

        def gate():
            # Arka plan işi (study-os --fetch) indiriyorsa o kapanana kadar bekle: aynı dosyaya iki yazan olmasın
            if self._dl_lock is None:
                self._dl_lock = try_lock(os.path.join(DATA_DIR, "download.lock"))
            return (True, "") if self._dl_lock else (False, "arka plan indirmesi kapanıyor")

        self.fetch = FetchManager(self.cfg, Database, post, gate=gate)
        self.fetch.on_progress = lambda item, pct, text: self.bus.emit("dl-progress", item, pct, text)
        self.fetch.on_item = lambda item, vid: self.bus.emit("data-changed", "videos")
        self.fetch.on_finish = self._dl_finished
        self.fetch.on_state = lambda text: self.bus.emit("dl-state", text)
        self.bus.on("video-play", lambda *a: self.fetch.set_playing(True))
        self.bus.on("video-pause", lambda *a: self.fetch.set_playing(False))
        GLib.timeout_add_seconds(5, lambda: (self.fetch.tick(), False)[1])     # açılışı yavaşlatma
        GLib.timeout_add_seconds(60, lambda: (self.fetch.tick(), True)[1])
        # Günlük yedek: açılıştan biraz sonra, sonra 3 saatte bir bakar (bugünkü varsa hiçbir şey yapmaz)
        GLib.timeout_add_seconds(90, lambda: (self._backup(), False)[1])
        GLib.timeout_add_seconds(3 * 3600, lambda: (self._backup(), True)[1])

    def _backup(self):
        try:
            daily_backup(self.db, [BACKUP_DIR, self.cfg.get("backup_dir")])
        except Exception as e:      # yedek alınamaması uygulamayı durdurmasın
            print("yedek hatası:", e, file=sys.stderr)

    def _dl_finished(self, item, ok, err):
        self.bus.emit("dl-finish", item, ok, err)
        self.bus.emit("data-changed", "downloads")
        if not ok and err not in ("iptal", "") and item["source"] == "manual":
            self.notify("İndirme hatası: " + err[:120])

    # -- sayfalar -----------------------------------------------------------------
    def _create(self, pid):
        for p, _t, mod, cls in PAGES:
            if p == pid:
                widget = getattr(importlib.import_module(mod), cls)(self)
                self.stack.add_named(widget, pid)
                widget.show_all()
                self.pages[pid] = widget
                return widget

    def show_page(self, pid):
        page = self.pages.get(pid) or self._create(pid)
        self.stack.set_visible_child(page)
        for p, b in self.buttons.items():
            ctx = b.get_style_context()
            (ctx.add_class if p == pid else ctx.remove_class)("active")
        self.current = pid
        # Gizlenen sayfadaki bir metin kutusu odağı tutmasın (yoksa Boşluk/oklar ona gider)
        focus = self.win.get_focus()
        if focus is not None and not focus.is_ancestor(page):
            self.win.set_focus(None)
        page.on_show()

    def is_visible_page(self, widget):
        return self.stack.get_visible_child() is widget

    def page(self, pid):
        return self.pages.get(pid)

    # -- modüllerin kullandığı ortak bilgiler ---------------------------------------
    def current_context(self):
        p = self.pages.get("player")
        return p.context() if p else {}

    def current_video_id(self):
        return self.current_context().get("video_id")

    def notify(self, text):
        """Hafif bildirim: pencere başlığında + (varsa) notify-send."""
        self.win.set_title("%s — %s" % (APP_NAME, text))
        GLib.timeout_add_seconds(6, lambda: (self.win.set_title(APP_NAME), False)[1])
        if GLib.find_program_in_path("notify-send"):
            try:
                GLib.spawn_async(["notify-send", "-t", "5000", APP_NAME, text],
                                 flags=GLib.SpawnFlags.SEARCH_PATH)
            except GLib.Error:
                pass
        if not self.win.is_active():
            self.win.set_urgency_hint(True)

    def config_changed(self):
        self.timer.reset()
        self.timer.refresh_today()
        ai = self.pages.get("ai")
        if ai:
            ai.config_changed()

    # -- odak (zen) modu ------------------------------------------------------------
    def toggle_zen(self):
        self.zen = not self.zen
        self.show_page("player")
        self.sidebar.set_visible(not self.zen)
        self.timer.set_compact(self.zen)
        self.pages["player"].set_zen(self.zen)
        if self.zen:
            self.win.fullscreen()
        else:
            self.win.unfullscreen()

    # -- klavye -----------------------------------------------------------------------
    def on_key(self, win, event):
        keyname = Gdk.keyval_name(event.keyval) or ""
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if keyname == "F11" or (keyname == "Escape" and self.zen):
            self.toggle_zen()
            return True
        if ctrl:
            if keyname.isdigit() and 1 <= int(keyname) <= len(PAGES):
                self.show_page(PAGES[int(keyname) - 1][0])
                return True
            if keyname in ("n", "N"):
                self.show_page("player")
                self.pages["player"].focus_note_entry()
                return True
            if keyname == "space":
                self.timer.toggle()
                return True
            if keyname in ("s", "S"):          # Ctrl+S: açık sayfa kaydetsin (Ayarlar)
                page = self.pages.get(self.current)
                return bool(page and page.on_key(event, keyname))
            return False
        # Bir metin kutusuna yazılıyorsa kısayolları ona bırak
        focus = win.get_focus()
        if isinstance(focus, (Gtk.Entry, Gtk.TextView)) and (
                not isinstance(focus, Gtk.TextView) or focus.get_editable()):
            if keyname == "Escape":
                win.set_focus(None)
                return True
            return False
        page = self.pages.get(self.current)
        return bool(page and page.on_key(event, keyname))

    # -- kapanış ------------------------------------------------------------------------
    def on_quit(self, *a):
        if getattr(self, "_quitting", False):     # pencere kapatma + sinyal birlikte gelebilir
            return False
        self._quitting = True
        self.timer.shutdown()
        for p in self.pages.values():
            try:
                p.shutdown()
            except Exception as e:
                print("kapanış hatası:", e, file=sys.stderr)
        try:
            self.fetch.shutdown()
        except Exception as e:
            print("indirme kapanış hatası:", e, file=sys.stderr)
        self.db.close()
        Gtk.main_quit()
        return False


def main():
    lock = single_instance_lock()
    if lock is None:
        print("Study OS zaten açık.", file=sys.stderr)
        return 1
    app = StudyApp()
    # Oturum kapanırken / sistem kapanırken (SIGTERM, SIGHUP) ya da Ctrl+C ile de düzgün kapan:
    # odak süresi, video konumu ve ses ayarı kaybolmasın.
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, lambda *_: (app.on_quit(), GLib.SOURCE_REMOVE)[1])
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
