"""DeepSeek asistan ekranı.

Sohbet tek bir Gtk.TextView içinde tutulur (her mesaj için ayrı widget
oluşturmak 2 GB RAM'de pahalı). Metin akışı ~10 kez/sn toplu eklenir.
"""
from gi.repository import Gtk, Pango

from core.ai_agent import Agent
from database import Database
from modules.common import button, hbox, label, post, scrolled

TOOL_NAMES = {
    "get_today_overview": "bugünkü durum okunuyor", "list_events": "takvim okunuyor",
    "add_event": "takvime ekleniyor", "add_flashcards": "kartlar ekleniyor",
    "list_videos": "videolar listeleniyor", "get_video_transcript": "altyazı okunuyor",
    "get_notes": "notlar okunuyor", "search_notes": "notlarda aranıyor",
    "add_note": "not kaydediliyor", "get_study_stats": "istatistikler okunuyor",
    "list_curriculum": "müfredat okunuyor", "add_curriculum": "müfredata ekleniyor",
    "search_videos": "YouTube'da aranıyor", "select_videos": "videolar seçiliyor",
    "get_storage_status": "depolama kontrol ediliyor", "set_topic_done": "konu işaretleniyor",
    "web_search": "web'de aranıyor", "read_page": "sayfa okunuyor", "add_resource": "kaynak ekleniyor",
    "get_topic_details": "konu okunuyor", "add_topics": "konu ekleniyor", "update_topics": "konu düzeltiliyor",
    "archive_topics": "konu çıkarılıyor", "reorder_topics": "sıra düzenleniyor",
    "save_course_notes": "ders notu kaydediliyor", "remove_candidate": "aday kaldırılıyor",
}
QUICK = [
    ("Videodan kart çıkar", "Açık videonun altyazısından en önemli kavramlar için 10 bilgi kartı oluştur "
                            "ve ekle."),
    ("Videoyu özetle", "Açık videonun altyazısını madde madde özetle, önemli anların zamanlarını yaz. "
                       "Özeti videoya not olarak da kaydet."),
    ("Notlarımdan soru sor", "Açık videodaki notlarıma göre bana 5 kısa soru sor, cevapları sonra ver."),
    ("Bugünü planla", "Bugünkü durumuma, sırası gelen kartlara ve yaklaşan sınavlara göre bugün için "
                      "gerçekçi bir çalışma planı yap ve görevleri takvime ekle."),
    ("Haftalık plan", "Yaklaşan sınavları ve izlenmemiş videoları göz önüne alarak önümüzdeki 7 gün için "
                      "plan yap ve takvime ekle."),
    ("İstatistiğimi yorumla", "Son 14 günlük çalışma istatistiklerimi yorumla ve kısa öneriler ver."),
]
MAX_CHARS = 60000   # sohbet penceresi çok büyürse baştan kırp


class AssistantView(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.app = app
        self.set_border_width(12)
        self.agent = Agent(app.cfg, post, Database)
        self.dirty = False
        self._started = False

        top = hbox(8)
        top.pack_start(label("Asistan", "h1"), False, False, 0)
        self.model_lb = label("", "dim")
        top.pack_start(self.model_lb, False, False, 0)
        top.pack_end(button("Yeni sohbet", self.new_chat, "flat"), False, False, 0)
        self.pack_start(top, False, False, 0)

        self.view = Gtk.TextView()
        self.view.set_editable(False)
        self.view.set_cursor_visible(False)
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.view.set_left_margin(8)
        self.view.set_right_margin(8)
        self.buf = self.view.get_buffer()
        self.buf.create_tag("user", foreground="#7aa2f7", weight=Pango.Weight.BOLD, pixels_above_lines=10)
        self.buf.create_tag("ai", foreground="#d7dae0", pixels_above_lines=4)
        self.buf.create_tag("tool", foreground="#8b919c", style=Pango.Style.ITALIC)
        self.buf.create_tag("err", foreground="#f7768e")
        self.end_mark = self.buf.create_mark("end", self.buf.get_end_iter(), False)
        self.pack_start(scrolled(self.view), True, True, 0)

        quick = Gtk.FlowBox()
        quick.set_selection_mode(Gtk.SelectionMode.NONE)
        quick.set_max_children_per_line(6)
        for title, prompt in QUICK:
            quick.add(button(title, lambda p=prompt: self.send(p), "flat"))
        self.pack_start(quick, False, False, 0)

        row = hbox(6)
        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("Bir şey sor… (ör. \"Türev konusunu 3 güne böl ve takvime ekle\")")
        self.entry.connect("activate", lambda *_: self.send())
        self.send_btn = button("Gönder", self.send_or_stop, "primary")
        row.pack_start(self.entry, True, True, 0)
        row.pack_start(self.send_btn, False, False, 0)
        self.pack_start(row, False, False, 0)
        self._welcome()

    def _welcome(self):
        self.model_lb.set_text(self.app.cfg.get("deepseek_model") or "")
        if self.app.cfg.get("deepseek_api_key"):
            self._append("Merhaba! Videolarını, notlarını, kartlarını ve takvimini görebiliyorum. "
                         "Aşağıdaki hızlı düğmeleri deneyebilirsin.\n", "tool")
        else:
            self._append("DeepSeek API anahtarı henüz girilmedi. Ayarlar sekmesinden ekleyebilirsin "
                         "(platform.deepseek.com > API Keys).\n", "err")

    def _append(self, text, tag="ai"):
        it = self.buf.get_end_iter()
        self.buf.insert_with_tags_by_name(it, text, tag)
        if self.buf.get_char_count() > MAX_CHARS:
            start = self.buf.get_start_iter()
            cut = self.buf.get_iter_at_offset(self.buf.get_char_count() - MAX_CHARS // 2)
            self.buf.delete(start, cut)
        self.view.scroll_mark_onscreen(self.end_mark)

    def send_or_stop(self):
        if self.agent.busy:
            self.agent.cancel()
        else:
            self.send()

    def send(self, text=None):
        text = (text or self.entry.get_text()).strip()
        if not text or self.agent.busy:
            return
        self.entry.set_text("")
        self._append("\nSen: " + text + "\n", "user")
        ok = self.agent.send(text, self.app.current_context(), self._on_delta, self._on_tool,
                             self._on_done, self._on_error)
        if ok:
            self._started = False
            self.send_btn.set_label("Durdur")

    def _on_delta(self, chunk):
        if not self._started:
            self._started = True
            self._append("Asistan: ", "user")
        self._append(chunk, "ai")

    def _on_tool(self, name, args=None):
        extra = ": " + args["query"] if name == "search_videos" and args and args.get("query") else ""
        self._append("\n  · %s%s…\n" % (TOOL_NAMES.get(name, name), extra), "tool")
        self._started = False

    def _on_done(self, changed):
        self._append("\n")
        self.send_btn.set_label("Gönder")
        if changed:
            self.app.bus.emit("data-changed")

    def _on_error(self, msg):
        self._append("\n" + msg + "\n", "err")
        self.send_btn.set_label("Gönder")

    def new_chat(self):
        if self.agent.busy:
            return
        self.agent.reset()
        self.buf.set_text("")
        self._welcome()

    def config_changed(self):
        self.model_lb.set_text(self.app.cfg.get("deepseek_model") or "")

    def on_show(self):
        self.entry.grab_focus()

    def on_key(self, event, keyname):
        return False

    def shutdown(self):
        self.agent.cancel()
