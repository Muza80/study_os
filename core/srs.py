"""SM-2 aralıklı tekrar algoritması (Anki'nin atası). Saf Python, bağımlılık yok.

Kalite (q):  1 = Tekrar (bilemedim)  3 = Zor  4 = İyi  5 = Kolay
"""
import datetime as _dt

AGAIN, HARD, GOOD, EASY = 1, 3, 4, 5
MIN_EF = 1.3


def review(ef, interval, reps, quality, today=None):
    """Bir kart değerlendirmesinden sonra (ef, interval, reps, due) döndürür.

    due 'YYYY-MM-DD' metnidir. Bilinemeyen kart bugün tekrar sorulur (interval 0).
    """
    today = today or _dt.date.today()
    q = max(0, min(5, int(quality)))
    if q < 3:
        reps, interval = 0, 0
    else:
        reps += 1
        if reps == 1:
            interval = 1
        elif reps == 2:
            interval = 6
        else:
            interval = int(round(interval * ef))
        if q == EASY:
            interval = int(round(interval * 1.3)) or 1
    ef = ef + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)
    ef = max(MIN_EF, round(ef, 3))
    due = (today + _dt.timedelta(days=interval)).isoformat()
    return ef, interval, reps, due


def preview_intervals(ef, interval, reps, today=None):
    """Butonların altında 'x gün' göstermek için her kalitenin sonucu."""
    return {q: review(ef, interval, reps, q, today)[1] for q in (AGAIN, HARD, GOOD, EASY)}
