"""Ayarlar ve dosya yolları.

Tüm kullanıcı verisi depo DIŞINDA tutulur; böylece `git pull` hiçbir şeyi ezmez:
  ~/.config/study_os/config.json   -> ayarlar + API anahtarı (izin 600)
  ~/.local/share/study_os/          -> SQLite veritabanı
  ~/Videos/StudyOS (veya ayarlardan SD kart) -> videolar
Bu modül GTK'ya bağımlı değildir (test edilebilir kalsın diye).
"""
import json
import os

APP_ID = "study_os"
APP_NAME = "Study OS"
APP_DIR = os.path.dirname(os.path.abspath(__file__))


def _xdg(env, fallback):
    return os.environ.get(env) or os.path.expanduser(fallback)


CONFIG_DIR = os.path.join(_xdg("XDG_CONFIG_HOME", "~/.config"), APP_ID)
DATA_DIR = os.path.join(_xdg("XDG_DATA_HOME", "~/.local/share"), APP_ID)
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
DB_PATH = os.path.join(DATA_DIR, "study.db")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")      # günlük otomatik yedekler (son 7 gün)


def _default_video_dir():
    base = os.path.expanduser("~/Videos")
    try:  # xdg-user-dirs (ör. ~/Videolar) varsa onu kullan
        with open(os.path.expanduser("~/.config/user-dirs.dirs")) as f:
            for line in f:
                if line.startswith("XDG_VIDEOS_DIR="):
                    val = line.split("=", 1)[1].strip().strip('"')
                    base = os.path.expandvars(val.replace("$HOME", os.path.expanduser("~")))
                    break
    except OSError:
        pass
    return os.path.join(base, "StudyOS")


DEFAULTS = {
    # DeepSeek (OpenAI uyumlu API)
    "deepseek_api_key": "",
    "deepseek_base_url": "https://api.deepseek.com",
    "deepseek_model": "deepseek-chat",
    "brave_api_key": "",           # isteğe bağlı: asistanın web araması için Brave Search API anahtarı
    "searx_url": "",               # isteğe bağlı: kendi SearXNG sunucunuz (JSON açık)
    "ai_temperature": 0.7,
    "ai_max_history": 16,          # bellekte tutulan mesaj sayısı (token + RAM tasarrufu)
    # Videolar
    "video_dir": _default_video_dir(),
    "max_height": 720,
    "sub_langs": "tr.*,en.*",
    "rate_limit": "",              # ör. "1M" -> indirme sırasında ağı/CPU'yu boğmasın
    # Otomatik indirme (asistanın seçtiği videolar; elle eklenen bağlantılar hemen iner)
    "auto_download": True,
    "dl_window": "01:00-07:00",    # bu saatlerde serbest (gece yarısını aşabilir: 23:00-06:00)
    "dl_idle_min": 10,             # ya da klavye/fare bu kadar dakikadır kullanılmıyorsa (0 = kapalı)
    "dl_require_ac": True,         # pilden çalışırken indirme (pil + eMMC ömrü)
    "storage_reserve_gb": 2,       # diskte her zaman en az bu kadar boş yer kalsın
    "video_quota_gb": 0,           # video klasörü en fazla (0 = sınır yok, yalnızca boş yer)
    "auto_cleanup_days": 0,        # izlenen videonun dosyasını N gün sonra sil (0 = asla); notlar kalır
    # Müfredat asistanı
    "curator_per_topic": 1,        # konu başına seçilecek video
    "curator_max_min": 45,         # tercih edilen en uzun video (dk)
    "curator_auto_queue": True,    # seçilenleri otomatik indirme sırasına koy (kapalıysa "öneri" olur)
    "curator_budget_min": 15,      # asistana bir çalışmada verilen süre (dk)
    "curator_recheck_days": 30,    # müfredat ve kaynaklar kaç günde bir yeniden kontrol edilsin
    "curator_retry_days": 7,       # uygun video bulunamayan konuya kaç gün sonra yeniden bakılsın
    "net_wait_min": 10,            # ağ koparsa asistan bağlantıyı kaç dk beklesin (beklenen süre bütçeden düşmez)
    # mpv (Bay Trail: H.264 donanım çözme -> vaapi)
    "mpv_hwdec": "auto-safe",
    "mpv_vo": "gpu,xv,x11",        # sırayla dener: gpu olmazsa xv, o da olmazsa x11
    "mpv_gpu_context": "x11egl",   # gömme X11 penceresine yapılır; Wayland denemesin
    "mpv_cache_mb": 32,
    "mpv_ao": "auto",              # antiX genelde saf ALSA: "alsa" seçmek PipeWire/Pulse denemesini atlar
    # Duraklatınca ses akışı kapanmasın, sessizlik gitsin: ses sunucusu birkaç sn boşta kalan aygıtı
    # uyutur, devam edince uyanması saniyelerce sürebilir ya da hiç olmaz; görüntü sese bağlı olduğu
    # için o sürede donar. Bedeli: duraklatılmışken çok az işlemci.
    "mpv_pause_silence": True,
    # Ses (oynatıcıdaki denetimlerden değişir, burada saklanır)
    "volume": 100,                 # 0-150; küçük hoparlör için 100'ün üstüne çıkılabilir
    "speech_boost": False,         # konuşmayı belirginleştir (hafif kompresör)
    # Pomodoro (dakika)
    "pomo_work": 25,
    "pomo_short": 5,
    "pomo_long": 15,
    "pomo_cycles": 4,
    "pause_video_on_break": True,
    "pause_timer_with_video": True,
    # Genel
    "daily_goal_min": 120,
    "cards_per_session": 30,
    # Yedek: her gün BACKUP_DIR'e alınır; burası doluysa (ör. SD kart) oraya da kopyalanır
    "backup_dir": "",
}


class Config:
    def __init__(self, path=CONFIG_PATH):
        self.path = path
        self.data = dict(DEFAULTS)
        try:
            with open(path, encoding="utf-8") as f:
                self.data.update(json.load(f))
        except (OSError, ValueError):
            pass
        env_key = os.environ.get("DEEPSEEK_API_KEY")
        if env_key and not self.data.get("deepseek_api_key"):
            self.data["deepseek_api_key"] = env_key

    def get(self, key, default=None):
        return self.data.get(key, DEFAULTS.get(key, default))

    def __getitem__(self, key):
        return self.get(key)

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        # API anahtarı içerdiği için yalnızca kullanıcı okuyabilsin
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
