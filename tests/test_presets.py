"""Hazır müfredat testleri (GTK gerektirmez): python3 tests/test_presets.py"""
import datetime as dt
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import presets  # noqa: E402
from core.curriculum import parse_outline  # noqa: E402
from database import Database  # noqa: E402


def new_db():
    return Database(os.path.join(tempfile.mkdtemp(), "t.db"))


class PresetDataTest(unittest.TestCase):
    def test_every_line_survives_parsing(self):
        """Her konu satırı olduğu gibi kalmalı (ör. 'I. Dünya' gibi baştaki harf/numara atılmamalı)."""
        for g, courses in presets.PRESETS.items():
            for c in courses:
                lines = [ln for ln in c["outline"].splitlines() if ln.strip() and not ln.startswith("#")]
                units = [ln[1:].strip() for ln in c["outline"].splitlines() if ln.startswith("#")]
                items = parse_outline(c["outline"])
                self.assertEqual([t for _, t in items], lines, "%s %s" % (g, c["name"]))
                self.assertEqual(sorted({u for u, _ in items}), sorted(set(units)), "%s %s" % (g, c["name"]))
                self.assertTrue(c["outline"].startswith("#"), "%s %s ünitesiz başlıyor" % (g, c["name"]))

    def test_each_grade_has_core_courses(self):
        for g in presets.GRADES:
            names = {c["name"] for c in presets.courses_for(g)}
            for must in ("Türk Dili ve Edebiyatı", "Matematik", "İngilizce", "Din Kültürü ve Ahlak Bilgisi"):
                self.assertIn(must, names, g)
        self.assertIn("T.C. İnkılap Tarihi ve Atatürkçülük", {c["name"] for c in presets.courses_for("12")})

    def test_alan_filter(self):
        say = {c["name"] for c in presets.courses_for("11", presets.SAY)}
        soz = {c["name"] for c in presets.courses_for("11", presets.SOZ)}
        ea = {c["name"] for c in presets.courses_for("12", presets.EA)}
        self.assertTrue({"Matematik", "Fizik", "Kimya", "Biyoloji", "Tarih"} <= say)
        self.assertNotIn("Coğrafya", say)
        self.assertNotIn("Matematik", soz)
        self.assertIn("Coğrafya", soz)
        self.assertTrue({"Matematik", "Coğrafya"} <= ea)
        self.assertNotIn("Fizik", ea)
        # 9-10'da alan yok: alan verilse de bütün dersler gelir
        self.assertEqual(presets.courses_for("9", presets.SOZ), presets.courses_for("9"))
        self.assertEqual(presets.courses_for("13"), [])

    def test_sources(self):
        for g in ("9", "10", "11"):
            for c in presets.courses_for(g):
                self.assertTrue(c["official"] and c["source"].startswith("https://tymm.meb.gov.tr/"), c["name"])
        for c in presets.courses_for("12"):
            self.assertFalse(c["official"])

    def test_school_year(self):
        self.assertEqual(presets.school_year(dt.date(2026, 12, 13)), "2026-2027")
        self.assertEqual(presets.school_year(dt.date(2027, 3, 1)), "2026-2027")
        self.assertEqual(presets.school_year(dt.date(2027, 9, 1)), "2027-2028")


class ApplyPresetTest(unittest.TestCase):
    def test_adds_courses_topics_and_meta(self):
        db = new_db()
        n_c, n_t = presets.apply_preset(db, "12", alan=presets.SAY, term="2026-2027 Güz")
        expected = presets.courses_for("12", presets.SAY)
        self.assertEqual(n_c, len(expected))
        self.assertEqual(n_t, sum(len(parse_outline(c["outline"])) for c in expected))
        courses = db.list_courses()
        self.assertEqual([c["name"] for c in courses], ["12. Sınıf " + c["name"] for c in expected])
        mat = db.find_course("12. Sınıf Matematik")
        self.assertEqual(mat["term"], "2026-2027 Güz")
        self.assertIn("2018", mat["source"])
        self.assertIsNone(mat["checked_at"])          # 12. sınıf: asistan kontrol edebilir
        units = {r["unit"] for r in db._all("SELECT unit FROM topics WHERE course_id=?", (mat["id"],))}
        self.assertIn("Türev", units)

    def test_official_courses_marked_checked(self):
        db = new_db()
        presets.apply_preset(db, "9", names=["Fizik"], term="T")
        fiz = db.find_course("9. Sınıf Fizik")
        self.assertTrue(fiz["checked_at"])
        self.assertIn("tymm.meb.gov.tr", fiz["source"])
        self.assertIn("Ünite ders saatleri", fiz["notes"])
        self.assertEqual(len(db.list_courses()), 1)

    def test_idempotent_and_keeps_user_edits(self):
        db = new_db()
        presets.apply_preset(db, "10", term="T")
        mat = db.find_course("10. Sınıf Matematik")
        db.set_course_meta(mat["id"], notes="kendi notum")
        tid = db._one("SELECT id FROM topics WHERE course_id=? ORDER BY sort_order LIMIT 1", (mat["id"],))["id"]
        db.set_topic_done(tid, True)
        before = db._one("SELECT COUNT(*) AS n FROM topics")["n"]
        self.assertEqual(presets.apply_preset(db, "10", term="T"), (0, 0))
        self.assertEqual(db._one("SELECT COUNT(*) AS n FROM topics")["n"], before)
        self.assertEqual(db.get_course(mat["id"])["notes"], "kendi notum")
        self.assertEqual(db.get_topic(tid)["done"], 1)
        # silinen konu yeniden uygulanınca geri gelir, diğerleri tekrar eklenmez
        db.delete_topic(tid)
        self.assertEqual(presets.apply_preset(db, "10", names=["Matematik"], term="T"), (0, 1))

    def test_other_term_is_separate(self):
        db = new_db()
        presets.apply_preset(db, "11", names=["Tarih"], term="A")
        self.assertEqual(presets.apply_preset(db, "11", names=["Tarih"], term="B")[0], 1)
        self.assertEqual(len(db.list_courses()), 2)


if __name__ == "__main__":
    unittest.main()
