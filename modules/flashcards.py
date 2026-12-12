"""Bilgi kartları (SM-2). Klavye: Boşluk = cevabı göster, 1-4 = değerlendir."""
from gi.repository import Gtk

from core import srs
from modules.common import button, hbox, label, vbox

GRADES = [(srs.AGAIN, "Tekrar", "again"), (srs.HARD, "Zor", "hard"),
          (srs.GOOD, "İyi", "good"), (srs.EASY, "Kolay", "easy")]


def _days(n):
    return "bugün" if n == 0 else "%d g" % n if n < 30 else "%.1f ay" % (n / 30.0)


class FlashcardsView(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.app, self.db, self.cfg = app, app.db, app.cfg
        self.set_border_width(14)
        self.session = []
        self.card = None
        self.revealed = False
        self.done_count = 0
        self.dirty = False

        top = hbox(8)
        top.pack_start(label("Bilgi Kartları", "h1"), False, False, 0)
        self.deck_combo = Gtk.ComboBoxText()
        self.deck_combo.connect("changed", lambda *_: self.start_session())
        top.pack_start(self.deck_combo, False, False, 8)
        self.count_lb = label("", "dim")
        top.pack_start(self.count_lb, False, False, 0)
        self.add_toggle = Gtk.ToggleButton(label="+ Kart ekle")
        self.add_toggle.connect("toggled", lambda b: self.add_box.set_visible(b.get_active()))
        top.pack_end(self.add_toggle, False, False, 0)
        self.pack_start(top, False, False, 0)

        # ekleme formu
        self.add_box = vbox(6)
        self.add_box.get_style_context().add_class("card-box")
        self.front_entry = Gtk.Entry()
        self.front_entry.set_placeholder_text("Ön yüz (soru)")
        self.back_entry = Gtk.Entry()
        self.back_entry.set_placeholder_text("Arka yüz (cevap)")
        self.back_entry.connect("activate", lambda *_: self.add_card())
        self.deck_entry = Gtk.Entry()
        self.deck_entry.set_placeholder_text("Deste (boş: Genel)")
        self.add_box.pack_start(self.front_entry, False, False, 0)
        self.add_box.pack_start(self.back_entry, False, False, 0)
        row = hbox(6)
        row.pack_start(self.deck_entry, True, True, 0)
        row.pack_start(button("Ekle", self.add_card, "primary"), False, False, 0)
        self.add_box.pack_start(row, False, False, 0)
        self.add_box.pack_start(label("İpucu: Asistan'a \"bu videodan 10 kart çıkar\" diyebilirsin.", "dim"),
                                False, False, 0)
        self.add_box.set_no_show_all(True)
        for w in self.add_box.get_children():
            w.show_all()
        self.pack_start(self.add_box, False, False, 0)

        # kart yüzü
        self.flash = vbox(16)
        self.flash.get_style_context().add_class("flash")
        self.flash.set_vexpand(True)
        self.deck_lb = label("", "dim", xalign=0.5)
        self.front_lb = label("", wrap=True, xalign=0.5, selectable=True)
        self.sep = Gtk.Separator()
        self.back_lb = label("", "accent", wrap=True, xalign=0.5, selectable=True)
        self.flash.pack_start(self.deck_lb, False, False, 0)
        self.flash.pack_start(self.front_lb, True, True, 0)
        self.flash.pack_start(self.sep, False, False, 0)
        self.flash.pack_start(self.back_lb, True, True, 0)
        self.pack_start(self.flash, True, True, 0)

        # alt düğmeler
        self.reveal_btn = button("Cevabı göster  (Boşluk)", self.reveal, "primary")
        self.grade_box = hbox(8)
        self.grade_btns = {}
        for i, (q, name, css) in enumerate(GRADES):
            b = button(name, lambda q=q: self.grade(q), css, "Kısayol: %d" % (i + 1))
            b.set_hexpand(True)
            self.grade_btns[q] = (b, name)
            self.grade_box.pack_start(b, True, True, 0)
        bottom = vbox(6)
        bottom.pack_start(self.reveal_btn, False, False, 0)
        bottom.pack_start(self.grade_box, False, False, 0)
        tools = hbox(6)
        tools.pack_end(button("Kartı sil", self.delete_card, "flat"), False, False, 0)
        bottom.pack_start(tools, False, False, 0)
        self.pack_start(bottom, False, False, 0)
        for w in (self.sep, self.back_lb, self.grade_box, self.reveal_btn):
            w.set_no_show_all(True)
        self.grade_box.foreach(lambda w: w.show())

        app.bus.on("data-changed", self._on_data_changed)
        self.reload_decks()

    # -- oturum ------------------------------------------------------------------
    def reload_decks(self):
        current = self.deck_combo.get_active_id()
        self._loading = True      # liste yeniden doldurulurken "changed" sinyalini yok say
        self.deck_combo.remove_all()
        total_due = self.db.count_due()
        self.deck_combo.append("", "Tüm desteler (%d)" % total_due)
        for d in self.db.decks():
            self.deck_combo.append(d["deck"], "%s (%d/%d)" % (d["deck"], d["due"] or 0, d["total"]))
        self._loading = False
        if not self.deck_combo.set_active_id(current or ""):
            self.deck_combo.set_active_id("")

    def start_session(self):
        if getattr(self, "_loading", False):
            return
        deck = self.deck_combo.get_active_id() or None
        self.session = self.db.due_cards(int(self.cfg.get("cards_per_session") or 30), deck)
        self.done_count = 0
        self.next_card()
        self.dirty = False

    def next_card(self):
        self.revealed = False
        self.sep.hide()
        self.back_lb.hide()
        self.grade_box.hide()
        if not self.session:
            self.card = None
            self.deck_lb.set_text("")
            due = self.db.count_due()
            self.front_lb.set_text("Bugünlük bu kadar! Sırada kart yok." if not due
                                   else "Oturum bitti. %d kart daha sırada; desteyi yeniden seçerek devam et." % due)
            self.reveal_btn.hide()
            self.count_lb.set_text("%d kart çalışıldı" % self.done_count if self.done_count else "")
            return
        self.card = self.session[0]
        self.deck_lb.set_text(self.card["deck"])
        self.front_lb.set_text(self.card["front"])
        self.back_lb.set_text(self.card["back"])
        self.reveal_btn.show()
        self.count_lb.set_text("Sırada %d · çalışılan %d" % (len(self.session), self.done_count))

    def reveal(self):
        if not self.card or self.revealed:
            return
        self.revealed = True
        c = self.card
        prev = srs.preview_intervals(c["ef"], c["interval"], c["reps"])
        for q, (b, name) in self.grade_btns.items():
            b.set_label("%s · %s" % (name, _days(prev[q])))
        self.sep.show()
        self.back_lb.show()
        self.reveal_btn.hide()
        self.grade_box.show()

    def grade(self, q):
        if not self.card or not self.revealed:
            return
        card = self.session.pop(0)
        interval = self.db.review_card(card["id"], q)
        self.done_count += 1
        if interval == 0:              # bilinemeyen kart oturum sonunda tekrar gelir
            fresh = dict(card, ef=card["ef"], interval=0, reps=0)
            self.session.append(fresh)
        self.next_card()
        self.app.bus.emit("data-changed", "cards-reviewed")

    def delete_card(self):
        if self.card:
            self.db.delete_card(self.card["id"])
            self.session.pop(0)
            self.next_card()
            self.app.bus.emit("data-changed", "cards")

    def add_card(self):
        front, back = self.front_entry.get_text().strip(), self.back_entry.get_text().strip()
        if not front or not back:
            return
        self.db.add_card(front, back, self.deck_entry.get_text().strip() or "Genel",
                         self.app.current_video_id())
        self.front_entry.set_text("")
        self.back_entry.set_text("")
        self.front_entry.grab_focus()
        self.app.bus.emit("data-changed", "cards")

    # -- sayfa arayüzü -------------------------------------------------------------
    def _on_data_changed(self, what=None):
        if what == "cards-reviewed":
            return
        if what in (None, "cards"):
            if self.app.is_visible_page(self) and self.card is None:
                self.reload_decks()
            else:
                self.dirty = True

    def on_show(self):
        if self.dirty or self.card is None:
            self.reload_decks()

    def on_key(self, event, keyname):
        if keyname in ("space", "Return") and not self.revealed:
            self.reveal()
        elif self.revealed and keyname in ("1", "2", "3", "4", "KP_1", "KP_2", "KP_3", "KP_4"):
            self.grade(GRADES[int(keyname[-1]) - 1][0])
        else:
            return False
        return True

    def shutdown(self):
        pass
