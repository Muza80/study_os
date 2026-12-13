#!/bin/sh
# Study OS kurulumu (antiX / Debian). Kullanım:
#   ./install.sh            -> bağımlılıklar + yt-dlp + menü ve masaüstü kısayolu
#   ./install.sh --no-apt   -> paket kurmadan yalnızca kısayolları yenile
#   ./install.sh --no-cron  -> uygulama kapalıyken arka plan indirmesini kurma
#   ./install.sh --uninstall
set -e

NO_APT=0; NO_CRON=0; UNINSTALL=0
for a in "$@"; do
    case "$a" in
        --no-apt) NO_APT=1 ;;
        --no-cron) NO_CRON=1 ;;
        --uninstall) UNINSTALL=1 ;;
    esac
done
CRON_TAG="# study-os arka plan indirmesi"

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
DESKTOP_FILE="$APPS_DIR/study-os.desktop"
ARCH="$(uname -m)"

say() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[uyarı]\033[0m %s\n' "$*"; }
has_pkg() { apt-cache show "$1" >/dev/null 2>&1; }

desktop_dir() {
    d="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
    [ -n "$d" ] && [ "$d" != "$HOME" ] && echo "$d" || echo "$HOME/Desktop"
}

remove_cron() {
    command -v crontab >/dev/null 2>&1 || return 0
    crontab -l 2>/dev/null | grep -v "study-os --fetch" | grep -v "$CRON_TAG" | crontab - 2>/dev/null || true
}

if [ "$UNINSTALL" = 1 ]; then
    rm -f "$DESKTOP_FILE" "$(desktop_dir)/study-os.desktop" "$BIN_DIR/study-os"
    remove_cron
    say "Kısayollar kaldırıldı. Verileriniz duruyor: ~/.local/share/study_os ve ~/.config/study_os"
    exit 0
fi

say "Sistem: $ARCH, $(cat /etc/antix-version 2>/dev/null || cat /etc/debian_version 2>/dev/null || echo bilinmiyor)"

# ---------------------------------------------------------------------------
# 1) Paketler (hepsi apt'tan: pip ile derleme yok, RAM/disk dostu)
# ---------------------------------------------------------------------------
if [ "$NO_APT" != 1 ]; then
    say "Paket listesi güncelleniyor (sudo şifresi istenebilir)"
    sudo apt-get update

    # librsvg2-common: GTK temasının SVG simgeleri (onay kutusu tiki vb.) için gerekli
    PKGS="python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 librsvg2-common mpv ffmpeg ca-certificates curl git fonts-dejavu-core"
    PIP_MPV=0
    if has_pkg python3-mpv; then PKGS="$PKGS python3-mpv"; else PIP_MPV=1; fi
    # Bay Trail (Z3735F) için VA-API sürücüsü: H.264 donanımla çözülür
    # xprintidle: cihaz boşta mı (otomatik indirme için); cron: uygulama kapalıyken indirme
    # poppler-utils: asistanın MEB programı gibi PDF'leri okuyabilmesi (pdftotext)
    # iw: wifi-fix.sh'nin Wi-Fi güç tasarrufunu okuyup kapatabilmesi (yalnız kurulur, ayar değiştirmez)
    for p in i965-va-driver vainfo libnotify-bin unzip xprintidle cron poppler-utils iw; do
        has_pkg "$p" && PKGS="$PKGS $p"
    done
    # 32-bit sistemde deno yok; YouTube için hafif JS motoru olarak quickjs
    if [ "$ARCH" != "x86_64" ] && has_pkg quickjs; then PKGS="$PKGS quickjs"; fi

    say "Kuruluyor: $PKGS"
    # shellcheck disable=SC2086
    sudo apt-get install -y --no-install-recommends $PKGS

    if [ "$PIP_MPV" = 1 ]; then
        warn "python3-mpv paketi yok, pip ile kullanıcıya kuruluyor"
        sudo apt-get install -y --no-install-recommends python3-pip || true
        python3 -m pip install --user python-mpv 2>/dev/null \
            || python3 -m pip install --user --break-system-packages python-mpv
    fi
fi

# ---------------------------------------------------------------------------
# 2) yt-dlp: Debian'daki sürüm çabuk eskir; resmi tek dosyalık sürümü ~/.local/bin'e
# ---------------------------------------------------------------------------
mkdir -p "$BIN_DIR" "$APPS_DIR"
if [ ! -x "$BIN_DIR/yt-dlp" ]; then
    say "yt-dlp indiriliyor"
    curl -fL --retry 3 -o "$BIN_DIR/yt-dlp" \
        https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp \
        && chmod +x "$BIN_DIR/yt-dlp" || warn "yt-dlp indirilemedi; internet bağlantısını kontrol edin."
else
    say "yt-dlp güncelleniyor"
    "$BIN_DIR/yt-dlp" -U || true
fi

# YouTube imza çözümü için JS motoru (64-bit: deno). 32-bit'te quickjs yukarıda kuruldu.
if [ "$ARCH" = "x86_64" ] && ! command -v deno >/dev/null 2>&1 && [ ! -x "$BIN_DIR/deno" ]; then
    if command -v unzip >/dev/null 2>&1; then
        say "deno (YouTube için JS motoru) indiriliyor"
        tmp="$(mktemp -d)"
        if curl -fL --retry 3 -o "$tmp/deno.zip" \
            https://github.com/denoland/deno/releases/latest/download/deno-x86_64-unknown-linux-gnu.zip; then
            unzip -o -q "$tmp/deno.zip" -d "$BIN_DIR" && chmod +x "$BIN_DIR/deno"
        else
            warn "deno indirilemedi; YouTube indirmeleri çalışmayabilir."
        fi
        rm -rf "$tmp"
    else
        warn "unzip yok, deno kurulamadı."
    fi
fi
if [ "$ARCH" != "x86_64" ] && ! command -v qjs >/dev/null 2>&1 && ! command -v node >/dev/null 2>&1; then
    warn "32-bit sistemde JS motoru bulunamadı; YouTube indirmeleri başarısız olabilir. 'Dosya ekle' her zaman çalışır."
fi
# yt-dlp, YouTube için quickjs'in 2023-12-09 ve sonrası sürümünü ister (Debian 12'deki 2021 sürümü yetmez)
if [ "$ARCH" != "x86_64" ] && command -v qjs >/dev/null 2>&1; then
    QJS_V="$(qjs -h 2>&1 | grep -o '20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]' | head -1 | tr -d -)"
    if [ -n "$QJS_V" ] && [ "$QJS_V" -lt 20231209 ]; then
        warn "quickjs sürümü eski ($QJS_V); YouTube indirmeleri çalışmayabilir. Debian 13 tabanlı antiX 26 yeni sürümü getirir. 'Dosya ekle' her zaman çalışır."
    fi
fi
# yt-dlp en az Python 3.10 ister (antiX 21 / Debian 11'deki 3.9 yetmez)
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    warn "Python $(python3 -c 'import platform; print(platform.python_version())' 2>/dev/null) eski: yt-dlp en az 3.10 ister, video indirme çalışmaz. antiX 23 veya 26'ya geçmeniz gerekir."
fi

# ---------------------------------------------------------------------------
# 3) Başlatıcı, menü ve masaüstü kısayolu
# ---------------------------------------------------------------------------
chmod +x "$APP_DIR/study-os" "$APP_DIR/main.py" "$APP_DIR/wifi-fix.sh" "$APP_DIR/audio-check.sh"
ln -sf "$APP_DIR/study-os" "$BIN_DIR/study-os"

say "Python dosyaları önceden derleniyor (daha hızlı açılış)"
python3 -m compileall -q "$APP_DIR" >/dev/null 2>&1 || true

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Study OS
GenericName=Ders Çalışma
Comment=Video ders, not, takvim, pomodoro ve bilgi kartları
Exec="$APP_DIR/study-os"
Icon=$APP_DIR/assets/icon.svg
Terminal=false
Categories=Education;Office;
StartupNotify=false
EOF
chmod +x "$DESKTOP_FILE"

DESK="$(desktop_dir)"
if [ -d "$DESK" ]; then
    cp "$DESKTOP_FILE" "$DESK/study-os.desktop"
    chmod +x "$DESK/study-os.desktop"
    say "Masaüstü kısayolu: $DESK/study-os.desktop"
fi

# ---------------------------------------------------------------------------
# Arka plan indirmesi: uygulama kapalıyken 15 dakikada bir sıraya bakar. Kurallar (gece penceresi,
# boşta olma, şarj, ayrılan yer) Ayarlar > Otomatik indirme'den yönetilir; iş yoksa hemen çıkar.
# ---------------------------------------------------------------------------
if [ "$NO_CRON" = 1 ]; then
    remove_cron
elif command -v crontab >/dev/null 2>&1; then
    remove_cron
    DISP="${DISPLAY:-:0}"
    { crontab -l 2>/dev/null; echo "$CRON_TAG"; echo "*/15 * * * * DISPLAY=$DISP $BIN_DIR/study-os --fetch"; } | crontab -
    say "Arka plan indirmesi kuruldu (cron, 15 dakikada bir). Kaldırmak için: ./install.sh --no-apt --no-cron"
    if ! pgrep -x cron >/dev/null 2>&1 && ! pgrep -x crond >/dev/null 2>&1; then
        warn "cron servisi çalışmıyor. antiX'te: sudo service cron start  (açılışta başlaması için: sudo update-rc.d cron defaults)"
    fi
else
    warn "crontab yok: uygulama kapalıyken indirme olmaz (uygulama açıkken yine iner). 'sudo apt install cron' ile kurabilirsiniz."
fi

# antiX menüsünü yenile (varsa)
if command -v desktop-menu >/dev/null 2>&1; then
    desktop-menu --write-out-global >/dev/null 2>&1 || desktop-menu --write-out >/dev/null 2>&1 || true
fi
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS_DIR" 2>/dev/null || true

# ---------------------------------------------------------------------------
# 4) Donanım kontrolü
# ---------------------------------------------------------------------------
if command -v vainfo >/dev/null 2>&1; then
    if vainfo 2>/dev/null | grep -q "H264"; then
        say "Donanım video çözme (VA-API H.264) çalışıyor."
    else
        warn "VA-API H.264 bulunamadı; video işlemciyle çözülecek. Ayarlar > Donanım çözme = 'no' deneyebilirsiniz."
    fi
fi
if [ "$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)" -lt 2500 ] && ! grep -q zram /proc/swaps 2>/dev/null; then
    warn "RAM az ve zram kapalı. 'sudo apt install zram-tools' ile sıkıştırılmış takas açmak akıcılığı artırır."
fi

say "Kurulum bitti. Menüden 'Study OS' ile veya terminalden 'study-os' ile açabilirsiniz."
echo "Güncellemek için: cd \"$APP_DIR\" && git pull   (veya uygulamada Ayarlar > Uygulamayı güncelle)"
