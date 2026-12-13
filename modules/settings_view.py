"""Ayarlar + bakım (yt-dlp güncelle, uygulamayı git pull ile güncelle)."""
import subprocess
import threading

from gi.repository import Gdk, Gtk

from config import APP_DIR
from core.ai_agent import test_connection
from core.downloader import update_ytdlp
from modules.common import button, hbox, label, post, scrolled, vbox

# (anahtar, etiket, tür, seçenekler)
FIELDS = [
    ("—", "DeepSeek asistanı", None, None),
    ("deepseek_api_key", "API anahtarı", "secret", None),
    ("deepseek_model", "Model", "combo_entry", ["deepseek-chat", "deepseek-reasoner"]),
    ("deepseek_base_url", "API adresi", "text", None),
    ("—", "Asistanın web araması (isteğe bağlı)", None, None),
    ("brave_api_key", "Brave Search API anahtarı", "secret", None),
    ("searx_url", "ya da SearXNG adresi", "text", None),
    ("—", "Videolar", None, None),
    ("video_dir", "Video klasörü (SD kart önerilir)", "folder", None),
    ("max_height", "En yüksek çözünürlük", "combo", ["360", "480", "720"]),
    ("sub_langs", "Altyazı dilleri", "text", None),
    ("rate_limit", "İndirme hız sınırı (ör. 1M, boş=sınırsız)", "text", None),
    ("—", "Otomatik indirme ve depolama", None, None),
    ("auto_download", "Asistanın seçtiği videoları boş zamanlarda indir", "bool", None),
    ("dl_window", "Serbest indirme saatleri (ör. 01:00-07:00)", "text", None),
    ("dl_idle_min", "Ya da cihaz şu kadar dakika boştaysa (0 = kapalı)", "int", (0, 240)),
    ("dl_require_ac", "Yalnızca şarja takılıyken indir", "bool", None),
    ("storage_reserve_gb", "Diskte boş bırakılacak alan (GB)", "int", (1, 64)),
    ("video_quota_gb", "Video klasörü en fazla (GB, 0 = sınırsız)", "int", (0, 512)),
    ("auto_cleanup_days", "İzlenen videoyu N gün sonra sil (0 = asla, notlar kalır)", "int", (0, 365)),
    ("—", "Müfredat asistanı", None, None),
    ("curator_per_topic", "Konu başına video", "int", (1, 5)),
    ("curator_max_min", "Tercih edilen en uzun video (dk)", "int", (5, 180)),
    ("curator_auto_queue", "Seçilen videoları otomatik indirme sırasına koy", "bool", None),
    ("curator_budget_min", "Asistana verilen süre (dk, varsayılan)", "int", (1, 120)),
    ("curator_recheck_days", "Müfredatı / kaynakları kaç günde bir yeniden kontrol et", "int", (1, 365)),
    ("curator_retry_days", "Video bulunamayan konuya kaç gün sonra yeniden bak", "int", (1, 90)),
    ("net_wait_min", "Ağ koparsa bağlantıyı en fazla kaç dk bekle", "int", (1, 60)),
    ("—", "Oynatıcı (yeniden başlatınca geçerli)", None, None),
    ("mpv_hwdec", "Donanım çözme", "combo", ["auto-safe", "vaapi", "vaapi-copy", "no"]),
    ("mpv_vo", "Video çıkışı", "combo", ["gpu,xv,x11", "gpu", "xv", "x11"]),
    ("mpv_gpu_context", "GPU bağlamı", "combo", ["x11egl", "auto"]),
    ("mpv_cache_mb", "Önbellek (MB)", "int", (8, 128)),
    ("mpv_ao", "Ses çıkışı", "combo", ["auto", "alsa", "pulse", "pipewire"]),
    ("mpv_pause_silence", "Duraklatınca ses aygıtını açık tut (devam edince donmayı önler)", "bool", None),
    ("—", "Pomodoro ve hedefler", None, None),
    ("pomo_work", "Odak süresi (dk)", "int", (5, 120)),
    ("pomo_short", "Kısa mola (dk)", "int", (1, 30)),
    ("pomo_long", "Uzun mola (dk)", "int", (5, 60)),
    ("pomo_cycles", "Uzun moladan önceki tur", "int", (2, 8)),
    ("daily_goal_min", "Günlük hedef (dk)", "int", (15, 720)),
    ("cards_per_session", "Oturum başına kart", "int", (5, 200)),
    ("pause_video_on_break", "Mola başlayınca videoyu durdur", "bool", None),
    ("pause_timer_with_video", "Video durunca sayaç da dursun / oynayınca başlasın", "bool", None),
    ("—", "Yedek (her gün otomatik, son 7 gün)", None, None),
    ("backup_dir", "Ek kopya klasörü (SD kart / USB; boş = yok)", "folder", None),
]


class SettingsView(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.app, self.cfg = app, app.cfg
        self.widgets = {}
        self.dirty = False

        # Üst çubuk kaydırılmaz: Kaydet her zaman görünür
        top = hbox(8)
        top.set_border_width(10)
        top.set_margin_start(4)
        top.pack_start(label("Ayarlar", "h1"), False, False, 0)
        self.state_lb = label("", "dim", wrap=True)
        top.pack_start(self.state_lb, True, True, 8)
        top.pack_start(button("API bağlantısını test et", self.test_api), False, False, 0)
        self.save_btn = button("Kaydet", self.save, "primary", "Ctrl+S")
        top.pack_start(self.save_btn, False, False, 0)
        self.pack_start(top, False, False, 0)

        inner = vbox(8)
        inner.set_border_width(14)
        inner.set_margin_top(0)
        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        r = 0
        for key, text, kind, opts in FIELDS:
            if key == "—":
                grid.attach(label(text, "h2"), 0, r, 2, 1)
                r += 1
                continue
            if kind == "bool":
                w = Gtk.CheckButton(label=text)
                w.set_active(bool(self.cfg.get(key)))
                grid.attach(w, 0, r, 2, 1)
            else:
                grid.attach(label(text, "dim"), 0, r, 1, 1)
                w = self._make(key, kind, opts)
                grid.attach(w, 1, r, 1, 1)
            self.widgets[key] = (kind, w)
            self._watch(kind, w)
            r += 1
        inner.pack_start(grid, False, False, 0)

        inner.pack_start(label("Bakım", "h2"), False, False, 8)
        row = hbox(8)
        row.pack_start(button("yt-dlp'yi güncelle", self.update_ytdlp), False, False, 0)
        row.pack_start(button("Uygulamayı güncelle (git pull)", self.update_app), False, False, 0)
        inner.pack_start(row, False, False, 0)
        self.out = label("", "dim", wrap=True, selectable=True)
        inner.pack_start(self.out, False, False, 0)
        inner.pack_start(label("Veriler: ~/.local/share/study_os · Yedekler: ~/.local/share/study_os/backups"
                               " · Ayarlar: ~/.config/study_os", "dim"),
                         False, False, 8)
        self.pack_start(scrolled(inner), True, True, 0)

    def _watch(self, kind, w):
        """Bir alan değişince üst çubukta "kaydedilmedi" uyarısı göster."""
        target = w.entry if kind in ("secret", "folder") else w
        sig = {"bool": "toggled", "int": "value-changed"}.get(kind, "changed")
        target.connect(sig, lambda *_: self._set_dirty(True))

    def _set_dirty(self, dirty):
        self.dirty = dirty
        if dirty:
            self.state_lb.set_text("Kaydedilmemiş değişiklik var")
        self.save_btn.set_sensitive(True)

    def _make(self, key, kind, opts):
        val = self.cfg.get(key)
        if kind in ("text", "secret"):
            w = Gtk.Entry()
            w.set_text(str(val or ""))
            w.set_width_chars(36)
            if kind == "secret":   # simge temasına güvenmeden "Göster" anahtarı
                w.set_visibility(False)
                box = hbox(6)
                box.pack_start(w, True, True, 0)
                show = Gtk.CheckButton(label="Göster")
                show.connect("toggled", lambda c: w.set_visibility(c.get_active()))
                box.pack_start(show, False, False, 0)
                box.entry = w
                return box
            return w
        if kind == "int":
            w = Gtk.SpinButton.new_with_range(opts[0], opts[1], 1)
            w.set_value(int(val))
            return w
        if kind == "combo":
            w = Gtk.ComboBoxText()
            for o in opts:
                w.append(o, o)
            if not w.set_active_id(str(val)):
                w.append(str(val), str(val))
                w.set_active_id(str(val))
            return w
        if kind == "combo_entry":
            w = Gtk.ComboBoxText.new_with_entry()
            for o in opts:
                w.append_text(o)
            w.get_child().set_text(str(val or ""))
            return w
        if kind == "folder":
            box = hbox(6)
            e = Gtk.Entry()
            e.set_text(str(val or ""))
            e.set_width_chars(30)
            box.pack_start(e, True, True, 0)
            box.pack_start(button("Seç…", lambda: self._pick_folder(e)), False, False, 0)
            box.entry = e
            return box
        raise ValueError(kind)

    def _pick_folder(self, entry):
        dlg = Gtk.FileChooserDialog(title="Klasör seç", transient_for=self.app.win,
                                    action=Gtk.FileChooserAction.SELECT_FOLDER)
        dlg.add_buttons("İptal", Gtk.ResponseType.CANCEL, "Seç", Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK:
            entry.set_text(dlg.get_filename())
        dlg.destroy()

    def _read(self, key, kind, w):
        if kind == "bool":
            return w.get_active()
        if kind == "secret":
            return w.entry.get_text().strip()
        if kind == "text":
            return w.get_text().strip()
        if kind == "int":
            return int(w.get_value())
        if kind == "combo":
            v = w.get_active_id()
            return int(v) if key == "max_height" else v
        if kind == "combo_entry":
            return w.get_child().get_text().strip()
        if kind == "folder":
            return w.entry.get_text().strip()

    def save(self):
        for key, (kind, w) in self.widgets.items():
            self.cfg.set(key, self._read(key, kind, w))
        try:
            self.cfg.save()
            self.dirty = False
            self.state_lb.set_text("Kaydedildi.")
        except OSError as e:
            self.state_lb.set_text("Kaydedilemedi: %s" % e)
        self.app.config_changed()

    def _bg(self, fn, busy_text, out=None):
        out = out or self.out
        out.set_text(busy_text)

        def run():
            res = fn()
            post(out.set_text, res)
        threading.Thread(target=run, daemon=True).start()

    def test_api(self):
        self.save()
        self._bg(lambda: test_connection(self.cfg)[1], "DeepSeek'e bağlanılıyor…", self.state_lb)

    def update_ytdlp(self):
        self._bg(update_ytdlp, "yt-dlp güncelleniyor…")

    def update_app(self):
        def run():
            try:
                r = subprocess.run(["git", "-C", APP_DIR, "pull", "--ff-only"], capture_output=True,
                                   text=True, timeout=120)
                txt = (r.stdout + r.stderr).strip()
                if r.returncode == 0 and "Already up to date" not in txt and "Zaten güncel" not in txt:
                    txt += "\n\nGüncellendi. Değişikliklerin geçerli olması için uygulamayı yeniden başlatın."
                return txt or "Tamam."
            except (OSError, subprocess.SubprocessError) as e:
                return "git çalıştırılamadı: %s" % e
        self._bg(run, "Güncellemeler kontrol ediliyor…")

    def on_show(self):
        pass

    def on_key(self, event, keyname):
        if keyname in ("s", "S") and event.state & Gdk.ModifierType.CONTROL_MASK:
            self.save()
            return True
        return False

    def shutdown(self):
        pass
