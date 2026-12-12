"""Koyu, düz tema. Performans için: gölge yok, gradyan yok, animasyon yok,
saydamlık yok. (Atom'un GPU'su yazılımsal Cairo çizimi yapıyor; her gölge/blur
her karede yeniden hesaplanır.)"""

CSS = """
* {
    box-shadow: none;
    text-shadow: none;
    -gtk-icon-shadow: none;
    transition: none;
    outline-width: 1px;
}
window, .main-bg { background-color: #16181d; color: #d7dae0; }
label { color: #d7dae0; }
.dim { color: #8b919c; }
.accent { color: #7aa2f7; }
.ok { color: #9ece6a; }
.warn { color: #e0af68; }
.danger { color: #f7768e; }
.h1 { font-size: 20px; font-weight: bold; }
.h2 { font-size: 15px; font-weight: bold; }
.big-time { font-size: 26px; font-weight: bold; font-family: monospace; }
.mono { font-family: monospace; }

/* Kenar çubuğu */
.sidebar { background-color: #1d2027; border-right: 1px solid #262a33; }
.sidebar button {
    background: none; border: none; border-radius: 6px;
    padding: 9px 12px; color: #a9b1c2;
}
.sidebar button:hover { background-color: #262a33; color: #ffffff; }
.sidebar button.active { background-color: #2b3a5c; color: #ffffff; }
.sidebar .brand { font-weight: bold; font-size: 16px; color: #7aa2f7; padding: 12px; }

/* Üst sayaç barı */
.topbar { background-color: #1d2027; border-bottom: 1px solid #262a33; padding: 4px 10px; }
.topbar.focus { border-bottom: 2px solid #f7768e; }
.topbar.break { border-bottom: 2px solid #9ece6a; }

/* Düğmeler ve girişler */
button {
    background-image: none; background-color: #262a33; color: #d7dae0;
    border: 1px solid #323744; border-radius: 6px; padding: 6px 12px; min-height: 24px;
}
button:hover { background-color: #2f3440; }
button:active, button:checked { background-color: #3a4152; }
button:disabled { color: #5c6370; }
button.primary { background-color: #3d59a1; border-color: #4a69b8; color: #ffffff; }
button.primary:hover { background-color: #4a69b8; }
button.flat { background: none; border-color: transparent; }
button.again { background-color: #5a2a33; } button.hard { background-color: #5a4a2a; }
button.good  { background-color: #2a4a33; } button.easy { background-color: #2a3f5a; }
entry, textview, textview text, spinbutton {
    background-image: none; background-color: #1f222a; color: #e5e8ee;
    border: 1px solid #323744; border-radius: 6px; caret-color: #7aa2f7;
}
entry { padding: 6px 8px; min-height: 24px; }
entry:focus { border-color: #4a69b8; }
textview text { border: none; }
textview { padding: 6px; }
selection, *:selected { background-color: #3d59a1; color: #ffffff; }

/* Listeler */
list, listbox, list row { background-color: transparent; }
list row { padding: 6px 8px; border-bottom: 1px solid #22252d; }
list row:hover { background-color: #20232b; }
list row:selected { background-color: #2b3a5c; }
.card-box { background-color: #1d2027; border: 1px solid #2a2e38; border-radius: 8px; padding: 12px; }
.flash { background-color: #1d2027; border: 1px solid #2a2e38; border-radius: 10px; padding: 24px; }
.flash label { font-size: 18px; }

progressbar trough { background-color: #262a33; border: none; min-height: 6px; border-radius: 3px; }
progressbar progress { background-color: #7aa2f7; border: none; min-height: 6px; border-radius: 3px; }
scale trough { background-color: #262a33; min-height: 4px; border: none; }
scale highlight { background-color: #7aa2f7; border: none; }
scale slider { background-color: #d7dae0; min-width: 12px; min-height: 12px; border-radius: 6px; border: none; }

calendar { background-color: #1d2027; color: #d7dae0; border: 1px solid #2a2e38; padding: 4px; }
calendar:selected { background-color: #3d59a1; color: #ffffff; }
calendar.header { background-color: #1d2027; }
calendar:indeterminate { color: #4b505c; }

notebook header { background-color: #1d2027; border: none; }
notebook tab { padding: 6px 12px; color: #8b919c; border: none; }
notebook tab:checked { color: #ffffff; border-bottom: 2px solid #7aa2f7; }
notebook stack { background-color: #16181d; }
combobox button, combobox box { padding: 2px 6px; }
menu, .popup { background-color: #1d2027; color: #d7dae0; }
scrollbar { background-color: transparent; }
scrollbar slider { background-color: #3a3f4b; min-width: 6px; min-height: 6px; border-radius: 3px; }
.video-area { background-color: #000000; }
"""

CSS = CSS.encode("utf-8")
