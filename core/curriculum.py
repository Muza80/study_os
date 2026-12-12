"""Yapıştırılan konu listesini (ders izlencesi, MEB kazanım listesi vb.) ünite/konu çiftlerine çevirir.

Tanınanlar:
  # Ünite adı            -> ünite başlığı
  1. Ünite: Türev         -> ünite başlığı ("ünite", "bölüm", "unit", "chapter" ile başlayan)
  Limit ve Süreklilik:    -> ':' ile biten satır ünite başlığıdır
  Limit                   -> altında girintili satırlar varsa ünite başlığıdır
    - Soldan limit        -> konu (madde işareti ve numaralar atılır)
GTK'ya bağımlı değildir.
"""
import re

BULLET = re.compile(r"^\s*(?:[-*•–·]+|\(?\d+(?:\.\d+)*[.)]|\(?[a-zçğıöşü][.)])\s+", re.IGNORECASE)
UNIT_WORD = re.compile(r"^(?:\d+\s*[.)]?\s*)?(?:ünite|unite|bölüm|bolum|unit|chapter|tema)\b\s*\d*\s*[:.\-–]?\s*",
                       re.IGNORECASE)


def _indent(line):
    return len(line) - len(line.lstrip(" \t").replace("\t", "    ")) if line.strip() else -1


def _clean(text):
    text = BULLET.sub("", text.strip())
    return text.strip(" \t-–:;.").strip()


def parse_outline(text):
    """[(ünite, konu), ...] döndürür; boş satırlar ve yinelenen konular atılır."""
    lines = [ln.rstrip() for ln in (text or "").splitlines()]
    raw = [(_indent(ln.expandtabs(4)), ln.strip()) for ln in lines if ln.strip()]
    out, seen, unit = [], set(), ""
    unit_indent = None     # ünite girintiyle belirlendiyse onun girintisi
    for i, (ind, line) in enumerate(raw):
        nxt = raw[i + 1][0] if i + 1 < len(raw) else -1
        is_unit = False
        name = line
        if line.startswith("#"):
            is_unit, name = True, line.lstrip("#")
        elif UNIT_WORD.match(line):
            is_unit = True
            rest = UNIT_WORD.sub("", line)
            name = rest or line
        elif line.endswith(":") and len(line) < 90:
            is_unit = True
        elif nxt > ind:
            is_unit = True
        if is_unit:
            unit = _clean(name)
            unit_indent = ind if not line.startswith("#") and nxt > ind else None
            continue
        if unit_indent is not None and ind <= unit_indent:
            unit, unit_indent = "", None     # girintili blok bitti: üniteye ait değil
        title = _clean(line)
        if not title or len(title) < 2:
            continue
        key = (unit.lower(), title.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append((unit, title[:200]))
    return out
