"""Gömülü libmpv oynatıcı + zaman damgalı notlar + video sırası/indirme.

Performans notları (Atom Z3735F):
- mpv GTK penceresine X11 `wid` ile gömülür; video kareleri GTK'dan geçmez,
  mpv doğrudan çizer (GTK OpenGL alanına göre çok daha hafif).
- hwdec + H.264 = işlemci neredeyse boşta. Ölçekleme bilinear, interpolasyon kapalı.
- Konum her karede değil, oynarken saniyede bir okunur.
"""
import locale
import os
import shutil
import subprocess

import gi

from gi.repository import Gdk, GLib, Gtk  # noqa: E402

try:  # get_xid() için gerekli (antiX = X11)
    gi.require_version("GdkX11", "3.0")
    from gi.repository import GdkX11  # noqa: F401
except (ValueError, ImportError):
    GdkX11 = None

from modules.common import button, clear, fmt_ts, hbox, label, post, scrolled, vbox  # noqa: E402

try:
    import mpv  # python3-mpv (libmpv'ye ctypes ile bağlanır)
    MPV_ERROR = None
except Exception as e:  # ImportError veya libmpv yoksa OSError
    mpv = None
    MPV_ERROR = str(e)

SPEEDS = [1.0, 1.25, 1.5, 1.75, 2.0]
VOLUME_MAX = 150
# Konuşmayı belirginleştir: küçük hoparlörün veremediği basları kes (yükseltince cızırdamasın),
# kısık yerleri hafif bir kompresörle öne çıkar. İkisi de çok az işlemci harcar.
SPEECH_AF = "@speech:lavfi=[highpass=f=100,acompressor=threshold=0.1:ratio=3:attack=5:release=200:makeup=2]"
VIDEO_EXT = (".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v")


class PlayerView(Gtk.Paned):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL)
        self.app, self.db, self.cfg = app, app.db, app.cfg
        self.player = None
        self.video = None          # şu anki video satırı (dict)
        self.note_ts = None        # not yazmaya başlanan an
        self.poll_src = None
        self.save_counter = 0
        self.speed_i = 0
        self.dirty = False
        self._cfg_dirty = False    # ses/konuşma ayarı değişti mi (kapanışta kaydedilir)

        self.pack1(self._build_video_side(), True, False)
        self.pack2(self._build_side_panel(), False, False)

        app.bus.on("dl-progress", self._dl_progress)
        app.bus.on("dl-finish", self._dl_finish)
        app.bus.on("dl-state", lambda text: self.q_state.set_text(text))

        app.bus.on("request-pause-video", self._pause_for_break)
        app.bus.on("break-start", self._pause_for_break)
        app.bus.on("data-changed", self._on_data_changed)
        self.refresh_queue()
        self.refresh_notes()

    # -- arayüz kurulumu ------------------------------------------------------
    def _build_video_side(self):
        box = vbox(0)
        self.area = Gtk.DrawingArea()
        self.area.get_style_context().add_class("video-area")
        self.area.set_hexpand(True)
        self.area.set_vexpand(True)
        self.area.set_size_request(320, 180)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.area.connect("button-press-event", self._on_area_click)

        overlay = Gtk.Overlay()
        overlay.add(self.area)
        self.placeholder = label("Sıradan bir video seçin veya bağlantı yapıştırıp indirin.",
                                 "dim", xalign=0.5)
        if MPV_ERROR:
            self.placeholder.set_text("libmpv / python3-mpv bulunamadı; videolar harici mpv ile açılır.\n"
                                      "(%s)" % MPV_ERROR[:120])
        self.placeholder.set_halign(Gtk.Align.CENTER)
        self.placeholder.set_valign(Gtk.Align.CENTER)
        overlay.add_overlay(self.placeholder)
        box.pack_start(overlay, True, True, 0)

        ctl = hbox(4)
        ctl.set_border_width(6)
        self.play_btn = button("▶", self.toggle_play, "primary", "Oynat / duraklat (Boşluk)")
        self.play_btn.set_size_request(48, -1)
        ctl.pack_start(self.play_btn, False, False, 0)
        ctl.pack_start(button("−10", lambda: self.seek_rel(-10), "flat", "10 sn geri (←)"), False, False, 0)
        ctl.pack_start(button("+10", lambda: self.seek_rel(10), "flat", "10 sn ileri (→)"), False, False, 0)
        self.speed_btn = button("1.0×", self.cycle_speed, "flat", "Oynatma hızı ([ ])")
        ctl.pack_start(self.speed_btn, False, False, 0)
        ctl.pack_start(Gtk.Box(), True, True, 0)     # boşluk: ses ve sağdaki düğmeleri sağa yasla
        # Ses: 0-150 (100 üstü yazılımsal yükseltme), M ile sessiz, ↑/↓ ile ±5
        self.vol_lb = label("", "mono dim")
        self.vol_lb.set_width_chars(6)
        self.vol_lb.set_xalign(1)
        ctl.pack_start(self.vol_lb, False, False, 4)
        self.vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, VOLUME_MAX, 5)
        self.vol_scale.set_draw_value(False)
        self.vol_scale.set_size_request(80, -1)
        self.vol_scale.set_can_focus(False)          # oklar sayfa kısayollarında kalsın
        self.vol_scale.add_mark(100, Gtk.PositionType.BOTTOM, None)
        self.vol_scale.set_tooltip_text("Ses (↑ ↓, M: sessiz). 100'ün üstü küçük hoparlör için yükseltir.")
        self.vol_scale.set_value(self._cfg_volume())
        self.vol_scale.connect("value-changed", lambda s: self.set_volume(s.get_value()))
        ctl.pack_start(self.vol_scale, False, False, 0)
        self.boost_btn = Gtk.ToggleButton(label="Konuşma")
        self.boost_btn.get_style_context().add_class("flat")
        self.boost_btn.set_can_focus(False)
        self.boost_btn.set_tooltip_text("Konuşmayı belirginleştir: basları keser, kısık sesleri öne çıkarır")
        self.boost_btn.set_active(bool(self.cfg.get("speech_boost")))
        self.boost_btn.connect("toggled", lambda b: self.set_speech_boost(b.get_active()))
        ctl.pack_start(self.boost_btn, False, False, 0)
        self._update_vol_label()
        ctl.pack_start(button("Altyazı", self.cycle_sub, "flat", "Altyazı değiştir (S)"), False, False, 0)
        ctl.pack_start(button("Odak", self.app.toggle_zen, "flat", "Odak (zen) modu (F11)"), False, False, 0)
        # Zaman çubuğu kendi satırında: dar ekranda düğmeler onu ezmesin
        seek = hbox(6)
        seek.set_margin_start(8)
        seek.set_margin_end(8)
        seek.set_margin_top(4)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        self.scale.set_draw_value(False)
        self.scale.set_can_focus(False)
        self.scale.connect("change-value", self._on_scale)
        seek.pack_start(self.scale, True, True, 0)
        self.pos_lb = label("0:00 / 0:00", "mono dim")
        seek.pack_start(self.pos_lb, False, False, 0)
        box.pack_start(seek, False, False, 0)
        box.pack_start(ctl, False, False, 0)
        return box

    def _build_side_panel(self):
        self.side = Gtk.Notebook()
        self.side.set_size_request(300, -1)

        # Notlar
        notes = vbox(6)
        notes.set_border_width(8)
        self.title_lb = label("Video seçilmedi", "h2", wrap=True)
        notes.pack_start(self.title_lb, False, False, 0)
        self.notes_list = Gtk.ListBox()
        self.notes_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.notes_list.connect("row-activated", self._on_note_activated)
        notes.pack_start(scrolled(self.notes_list), True, True, 0)
        self.note_entry = Gtk.Entry()
        self.note_entry.set_placeholder_text("Not yaz, Enter'a bas (zaman otomatik eklenir)")
        self.note_entry.connect("changed", self._on_note_changed)
        self.note_entry.connect("activate", self._on_note_add)
        notes.pack_start(self.note_entry, False, False, 0)
        notes.pack_start(label("İpucu: notun zamanı yazmaya başladığın an kaydedilir. Ctrl+N ile buraya gel.",
                               "dim", wrap=True), False, False, 0)
        self.side.append_page(notes, Gtk.Label(label="Notlar"))

        # Sıra / indirme
        q = vbox(6)
        q.set_border_width(8)
        self.url_entry = Gtk.Entry()
        self.url_entry.set_placeholder_text("YouTube video / oynatma listesi bağlantısı")
        self.url_entry.connect("activate", lambda *_: self.start_download())
        q.pack_start(self.url_entry, False, False, 0)
        row = hbox(6)
        self.dl_btn = button("İndir (720p)", self.start_download, "primary")
        row.pack_start(self.dl_btn, True, True, 0)
        row.pack_start(button("Dosya ekle…", self.add_files), False, False, 0)
        q.pack_start(row, False, False, 0)
        self.dl_box = vbox(4)
        self.dl_bar = Gtk.ProgressBar(show_text=True)
        self.dl_lb = label("", "dim", wrap=True)
        cancel = button("İptal", self.dl_cancel, "flat")
        self.dl_box.pack_start(self.dl_bar, False, False, 0)
        lb_row = hbox(6, self.dl_lb)
        self.dl_box.pack_start(lb_row, False, False, 0)
        self.dl_box.pack_start(cancel, False, False, 0)
        self.dl_box.set_no_show_all(True)        # içindekileri tek tek göster (show_all kutuya inmez)
        for w in (self.dl_bar, lb_row, self.dl_lb, cancel):
            w.show()
        q.pack_start(self.dl_box, False, False, 0)
        self.q_state = label(getattr(self.app, "fetch", None) and self.app.fetch.state or "", "dim", wrap=True)
        q.pack_start(self.q_state, False, False, 0)

        self.queue_list = Gtk.ListBox()
        self.queue_list.connect("row-activated", lambda lb, row: self.load_video(row.video_id))
        q.pack_start(scrolled(self.queue_list), True, True, 0)
        row2 = hbox(6)
        row2.pack_start(button("✓ Tamamlandı", self.toggle_done_selected), True, True, 0)
        row2.pack_start(button("Kaldır", self.remove_selected, "flat", "Listeden kaldırır, dosyayı silmez"),
                        False, False, 0)
        q.pack_start(row2, False, False, 0)
        self.side.append_page(q, Gtk.Label(label="Sıra"))
        return self.side

    # -- mpv -----------------------------------------------------------------
    def _ensure_player(self):
        if self.player or not mpv:
            return self.player
        if not self.area.get_realized():
            self.area.realize()
        xid = self.area.get_window().get_xid()
        # libmpv, ondalık ayracı virgül olan yerel ayarda (tr_TR) açılmayı reddeder
        locale.setlocale(locale.LC_NUMERIC, "C")
        mb = int(self.cfg.get("mpv_cache_mb") or 32)
        opts = dict(
            wid=str(xid), vo=self.cfg.get("mpv_vo") or "gpu,xv,x11",
            hwdec=self.cfg.get("mpv_hwdec") or "auto-safe",
            keep_open="yes", osc=True, input_default_bindings=True, ytdl=False,
            cache="yes", demuxer_max_bytes="%dMiB" % mb, demuxer_max_back_bytes="8MiB",
            video_sync="audio", interpolation=False, scale="bilinear", dscale="bilinear",
            cscale="bilinear", deband=False, sub_auto="fuzzy", slang="tr,tur,en,eng",
            osd_level=1, hr_seek="yes",
            # Ses: daha büyük tampon, indirme sürerken işlemci sıkışsa da cızırtı/kesilme olmasın
            audio_buffer=0.5, volume_max=VOLUME_MAX, volume=self._cfg_volume(),
            # Duraklatınca ses aygıtı uyumasın: uzun duraklatmadan sonra devam edince görüntü donuyordu
            audio_stream_silence=bool(self.cfg.get("mpv_pause_silence")),
        )
        ao = self.cfg.get("mpv_ao") or "auto"
        if ao != "auto":
            opts["ao"] = ao
        if self.cfg.get("speech_boost"):
            opts["af"] = SPEECH_AF
        if self.cfg.get("mpv_gpu_context") and self.cfg.get("mpv_gpu_context") != "auto":
            opts["gpu_context"] = self.cfg.get("mpv_gpu_context")
        try:
            self.player = mpv.MPV(**opts)
        except Exception:
            # Bazı eski sürümlerde bilinmeyen seçenek hata verir: en sade hâliyle dene
            self.player = mpv.MPV(wid=str(xid), keep_open="yes", hwdec=opts["hwdec"],
                                  volume_max=VOLUME_MAX, volume=self._cfg_volume())
        self.player.observe_property("pause", lambda n, v: post(self._on_pause_prop, v))
        self.player.observe_property("eof-reached", lambda n, v: post(self._on_eof, v))
        return self.player

    def load_video(self, video_id):
        v = self.db.get_video(video_id)
        if not v:
            return
        if not os.path.exists(v["path"]):
            if v.get("file_deleted"):
                self.app.notify("Bu videonun dosyası yer açmak için silindi; notları duruyor.")
            else:
                self.app.notify("Dosya bulunamadı: " + v["path"])
            return
        self.save_position()
        self.video = v
        self.title_lb.set_text(v["title"])
        self.refresh_notes()
        self.side.set_current_page(0)
        start = 0 if v["completed"] else max(0, (v["position"] or 0) - 3)
        if not self._ensure_player():
            self._external_play(v["path"], start)
            return
        self.placeholder.hide()
        self.player["start"] = "%d" % start
        self.player.play(v["path"])
        self.player.pause = False
        self._start_poll()
        self.app.bus.emit("video-changed", v["id"])

    def _external_play(self, path, start):
        exe = shutil.which("mpv")
        if not exe:
            self.app.notify("mpv kurulu değil.")
            return
        subprocess.Popen([exe, "--start=%d" % start, "--hwdec=" + (self.cfg.get("mpv_hwdec") or "auto-safe"),
                          path])

    def _start_poll(self):
        if not self.poll_src:
            self.poll_src = GLib.timeout_add(1000, self._poll)

    def _update_pos(self):
        p = self.player
        try:
            pos, dur = p.time_pos, p.duration
        except Exception:
            pos, dur = None, None
        if dur:
            self.scale.set_range(0, dur)
            if pos is not None:
                self.scale.set_value(pos)
        self.pos_lb.set_text("%s / %s" % (fmt_ts(pos), fmt_ts(dur)))

    def _poll(self):
        p = self.player
        if not p or not self.video:
            self.poll_src = None
            return False
        self._update_pos()
        self.save_counter += 1
        if self.save_counter >= 30:
            self.save_counter = 0
            self.save_position()
        if p.pause:            # duraklatılmışsa yoklamayı bırak, oynayınca tekrar başlar
            self.poll_src = None
            return False
        return True

    def _on_pause_prop(self, paused):
        self.play_btn.set_label("▶" if paused else "❚❚")
        if paused:
            self.save_position()
            self.app.bus.emit("video-pause")
        else:
            self._start_poll()
            self.app.bus.emit("video-play")

    def _on_eof(self, eof):
        if eof and self.video and not self.video["completed"]:
            self.db.set_completed(self.video["id"], True)
            self.video["completed"] = 1
            self.app.notify("Video tamamlandı: " + self.video["title"][:50])
            tid = self.video.get("topic_id")
            if tid and all(v["completed"] for v in self.db.videos_for_topic(tid)):
                self.db.set_topic_done(tid, True)     # konunun bütün videoları izlendi
                self.app.bus.emit("data-changed", "curriculum")
            self.app.bus.emit("data-changed", "videos")

    def current_pos(self):
        if not self.player:
            return None
        try:
            return self.player.time_pos
        except Exception:
            return None

    def save_position(self):
        if self.video and self.player:
            pos = self.current_pos()
            if pos is not None:
                try:
                    dur = self.player.duration
                except Exception:
                    dur = None
                self.db.save_position(self.video["id"], pos, dur)

    # -- kontroller ------------------------------------------------------------
    def toggle_play(self):
        if self.player and self.video:
            self.player.pause = not self.player.pause
        elif not self.video:
            # Sıradaki, dosyası diskte duran ilk videoyu aç
            i = 0
            while True:
                row = self.queue_list.get_row_at_index(i)
                if row is None:
                    self.app.notify("Sırada oynatılabilir video yok.")
                    return
                v = self.db.get_video(row.video_id)
                if v and os.path.exists(v["path"]):
                    self.load_video(v["id"])
                    return
                i += 1

    def seek_rel(self, sec):
        if self.player and self.video:
            try:
                self.player.seek(sec, reference="relative")
            except Exception:
                pass
            self._poll_once()

    def seek_abs(self, sec):
        if self.player and self.video and sec is not None:
            try:
                self.player.seek(max(0, sec - 1), reference="absolute")
            except Exception:
                pass
            self._poll_once()

    def _poll_once(self):
        def once():
            if self.player and self.video:
                self._update_pos()
            return False
        GLib.timeout_add(150, once)

    def cycle_speed(self, step=1):
        if not self.player:
            return
        self.speed_i = (self.speed_i + step) % len(SPEEDS)
        self.player.speed = SPEEDS[self.speed_i]
        self.speed_btn.set_label("%g×" % SPEEDS[self.speed_i])

    # -- ses ------------------------------------------------------------------
    def _cfg_volume(self):
        try:
            return max(0, min(VOLUME_MAX, int(self.cfg.get("volume"))))
        except (TypeError, ValueError):
            return 100

    def _update_vol_label(self):
        muted = False
        if self.player:
            try:
                muted = bool(self.player.mute)
            except Exception:
                pass
        self.vol_lb.set_text("sessiz" if muted else "%d%%" % self._cfg_volume())
        self.vol_lb.set_tooltip_text("Sessiz (M)" if muted else None)

    def set_volume(self, value):
        v = int(round(max(0, min(VOLUME_MAX, value))))
        if v != self._cfg_volume():
            self.cfg.set("volume", v)
            self._cfg_dirty = True
        if abs(self.vol_scale.get_value() - v) >= 1:
            self.vol_scale.set_value(v)          # klavyeden gelince kaydırıcıyı da güncelle
        if self.player:
            try:
                self.player.volume = v
            except Exception:
                pass
        self._update_vol_label()

    def toggle_mute(self):
        if self.player:
            try:
                self.player.mute = not self.player.mute
            except Exception:
                pass
            self._update_vol_label()

    def set_speech_boost(self, on):
        self.cfg.set("speech_boost", bool(on))
        self._cfg_dirty = True
        if self.player:
            try:
                if on:
                    self.player.command("af", "add", SPEECH_AF)
                else:
                    self.player.command("af", "remove", "@speech")
            except Exception as e:
                self.app.notify("Ses filtresi uygulanamadı: %s" % e)

    def cycle_sub(self):
        if self.player:
            try:
                self.player.command("cycle", "sub")
            except Exception:
                pass

    def _on_scale(self, scale, scroll, value):
        if self.player and self.video:
            try:
                self.player.seek(value, reference="absolute")
            except Exception:
                pass
        return False

    def _on_area_click(self, area, event):
        if event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:   # çift tık: odak modu
            self.app.toggle_zen()
        return False

    def _pause_for_break(self, *a):
        if self.cfg.get("pause_video_on_break") and self.player and self.video and not self.player.pause:
            self.player.pause = True

    # -- notlar ------------------------------------------------------------------
    def refresh_notes(self):
        clear(self.notes_list)
        if not self.video:
            self.notes_list.add(label("Bir video açınca notların burada zamanıyla listelenir.", "dim", wrap=True))
            self.notes_list.show_all()
            return
        notes = self.db.notes_for_video(self.video["id"])
        if not notes:
            self.notes_list.add(label("Henüz not yok.", "dim"))
        for n in notes:
            row = Gtk.ListBoxRow()
            row.ts = n["ts"]
            box = hbox(8)
            box.pack_start(label(fmt_ts(n["ts"]) if n["ts"] is not None else "—", "accent mono"), False, False, 0)
            txt = label(n["text"], wrap=True, selectable=False)
            box.pack_start(txt, True, True, 0)
            nid = n["id"]
            box.pack_end(button("×", lambda nid=nid: self._delete_note(nid), "flat", "Notu sil"), False, False, 0)
            row.add(box)
            self.notes_list.add(row)
        self.notes_list.show_all()

    def _on_note_activated(self, lb, row):
        ts = getattr(row, "ts", None)
        if ts is not None:
            self.seek_abs(ts)

    def _on_note_changed(self, entry):
        text = entry.get_text()
        if text and self.note_ts is None:
            self.note_ts = self.current_pos()
        elif not text:
            self.note_ts = None

    def _on_note_add(self, entry):
        text = entry.get_text().strip()
        if not text:
            return
        ts = self.note_ts if self.note_ts is not None else self.current_pos()
        self.db.add_note(text, self.video["id"] if self.video else None, ts)
        entry.set_text("")
        self.note_ts = None
        self.refresh_notes()

    def _delete_note(self, nid):
        self.db.delete_note(nid)
        self.refresh_notes()

    def focus_note_entry(self):
        self.side.set_current_page(0)
        self.note_entry.grab_focus()

    # -- sıra ----------------------------------------------------------------------
    def refresh_queue(self):
        clear(self.queue_list)
        videos = self.db.list_videos()
        if not videos:
            self.queue_list.add(label("Liste boş. Yukarıya bir bağlantı yapıştırın.", "dim", wrap=True))
        for v in videos:
            row = Gtk.ListBoxRow()
            row.video_id = v["id"]
            box = vbox(2)
            mark = "✓ " if v["completed"] else ""
            box.pack_start(label(mark + v["title"], "dim" if v["completed"] else None, wrap=True), False, False, 0)
            info = fmt_ts(v["duration"])
            if v["position"] and v["duration"] and not v["completed"]:
                info += "  ·  %%%d izlendi" % int(100 * v["position"] / v["duration"])
            if v["sub_path"]:
                info += "  ·  altyazı"
            box.pack_start(label(info, "dim"), False, False, 0)
            row.add(box)
            self.queue_list.add(row)
        self.queue_list.show_all()

    def _selected_id(self):
        row = self.queue_list.get_selected_row()
        return getattr(row, "video_id", None) if row else None

    def toggle_done_selected(self):
        vid = self._selected_id()
        if vid:
            v = self.db.get_video(vid)
            self.db.set_completed(vid, not v["completed"])
            self.app.bus.emit("data-changed", "videos")

    def remove_selected(self):
        vid = self._selected_id()
        if vid:
            if self.video and self.video["id"] == vid and self.player:
                self.player.command("stop")
                self.video = None
                self.title_lb.set_text("Video seçilmedi")
                self.refresh_notes()
            self.db.delete_video(vid)
            self.app.bus.emit("data-changed", "videos")

    def add_files(self):
        dlg = Gtk.FileChooserDialog(title="Video dosyası ekle", transient_for=self.app.win,
                                    action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons("İptal", Gtk.ResponseType.CANCEL, "Ekle", Gtk.ResponseType.OK)
        dlg.set_select_multiple(True)
        flt = Gtk.FileFilter()
        flt.set_name("Videolar")
        for ext in VIDEO_EXT:
            flt.add_pattern("*" + ext)
        dlg.add_filter(flt)
        if dlg.run() == Gtk.ResponseType.OK:
            from core.downloader import find_subtitle
            for path in dlg.get_filenames():
                title = os.path.splitext(os.path.basename(path))[0]
                self.db.add_video(title, path, sub_path=find_subtitle(path))
            self.app.bus.emit("data-changed", "videos")
        dlg.destroy()

    def _on_data_changed(self, what=None):
        if what in (None, "videos"):
            self.refresh_queue()
        if what in (None, "notes"):
            self.refresh_notes()

    # -- indirme ---------------------------------------------------------------------
    def start_download(self):
        url = self.url_entry.get_text().strip()
        if not url:
            return
        self.url_entry.set_text("")
        self.app.fetch.add_manual(url)
        self.dl_box.show()
        self.dl_bar.set_fraction(0)
        self.dl_bar.set_text("%0")
        self.dl_lb.set_text("Başlatılıyor…")
        self.side.set_current_page(1)

    def _dl_progress(self, item, pct, text):
        # text: "video adı\n%45 · 12,3 / 25,0 MB · 1,2 MB/s · kalan 0:42"
        # yüzde çubuğun üstünde, boyut/hız/kalan altında, ad durum satırında (iki kez yazılmasın)
        self.dl_box.show()
        self.dl_bar.set_fraction(pct / 100.0)
        name, _, detail = text.partition("\n")
        pct_txt, _, rest = detail.partition(" · ")
        self.dl_bar.set_text(pct_txt or "%%%d" % pct)
        self.dl_lb.set_text(rest)
        if name:
            self.q_state.set_text("İniyor: " + name)

    def _dl_finish(self, item, ok, err):
        if ok or err in ("iptal", ""):
            self.dl_box.hide()
        else:
            self.dl_lb.set_text("Hata: " + err)

    def dl_cancel(self):
        self.app.fetch.cancel_current()
        self.dl_lb.set_text("İptal edildi.")

    # -- sayfa arayüzü (main.py çağırır) ---------------------------------------------
    def context(self):
        if not self.video:
            return {}
        try:
            dur = self.player.duration if self.player else self.video["duration"]
        except Exception:
            dur = self.video["duration"]
        return {"video_id": self.video["id"], "title": self.video["title"], "position": self.current_pos(),
                "duration": dur, "has_sub": bool(self.video["sub_path"]), "course": self.video["course"]}

    def set_zen(self, zen):
        self.side.get_nth_page(1).set_visible(not zen)
        if zen:
            self.side.set_current_page(0)

    def on_show(self):
        pass

    def on_key(self, event, keyname):
        if keyname == "space":
            self.toggle_play()
        elif keyname == "Left":
            self.seek_rel(-5)
        elif keyname == "Right":
            self.seek_rel(5)
        elif keyname == "bracketright":
            self.cycle_speed(1)
        elif keyname == "bracketleft":
            self.cycle_speed(-1)
        elif keyname in ("s", "S"):
            self.cycle_sub()
        elif keyname == "Up":
            self.set_volume(self._cfg_volume() + 5)
        elif keyname == "Down":
            self.set_volume(self._cfg_volume() - 5)
        elif keyname in ("m", "M"):
            self.toggle_mute()
        else:
            return False
        return True

    def shutdown(self):
        self.save_position()
        if self._cfg_dirty:
            try:
                self.cfg.save()
            except OSError:
                pass
        if self.player:
            try:
                self.player.terminate()
            except Exception:
                pass
            self.player = None
