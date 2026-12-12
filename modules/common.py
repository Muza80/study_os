"""Arayüz yardımcıları ve basit olay yolu (bus)."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from core.ai_agent import fmt_ts  # noqa: E402,F401  (modüller buradan alır)


def post(fn, *args):
    """Başka thread'den arayüz thread'ine güvenli çağrı."""
    def _call():
        fn(*args)
        return False
    GLib.idle_add(_call)


class Bus:
    """Modüller arası gevşek bağlantı: 'video-play', 'video-pause', 'break-start',
    'focus-start', 'data-changed', 'video-changed'."""

    def __init__(self):
        self._subs = {}

    def on(self, name, fn):
        self._subs.setdefault(name, []).append(fn)

    def emit(self, name, *args):
        for fn in list(self._subs.get(name, ())):
            fn(*args)


def label(text="", css=None, xalign=0.0, wrap=False, selectable=False):
    lb = Gtk.Label(label=text, xalign=xalign)
    if wrap:
        lb.set_line_wrap(True)
        lb.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if selectable:
        lb.set_selectable(True)
    for c in (css or "").split():
        lb.get_style_context().add_class(c)
    return lb


def button(text, cb=None, css=None, tooltip=None):
    b = Gtk.Button(label=text)
    if cb:
        b.connect("clicked", lambda *_: cb())
    for c in (css or "").split():
        b.get_style_context().add_class(c)
    if tooltip:
        b.set_tooltip_text(tooltip)
    return b


def scrolled(child, hpolicy=Gtk.PolicyType.NEVER):
    sw = Gtk.ScrolledWindow()
    sw.set_policy(hpolicy, Gtk.PolicyType.AUTOMATIC)
    sw.add(child)
    return sw


def clear(container):
    for ch in container.get_children():
        container.remove(ch)
        ch.destroy()


def hbox(spacing=6, *children):
    b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing)
    for c in children:
        b.pack_start(c, False, False, 0)
    return b


def vbox(spacing=6):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)


def fmt_min(seconds):
    m = int(seconds or 0) // 60
    return "%d sa %02d dk" % (m // 60, m % 60) if m >= 60 else "%d dk" % m
