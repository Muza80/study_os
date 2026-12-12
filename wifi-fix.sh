#!/bin/sh
# Wi-Fi kopmalarını azaltma: kablosuz kartın güç tasarrufunu kapatır.
#
# Bay Trail (Atom Z3735F) cihazların kablosuz kartları (çoğunlukla Realtek rtl8723bs) güç tasarrufu
# açıkken bağlantıyı sık düşürür. Kapatmak pili çok az etkiler (boştayken birkaç yüz mW).
#
#   ./wifi-fix.sh              -> yalnızca teşhis: kart, sürücü, güç tasarrufu, sinyal (hiçbir şeyi değiştirmez)
#   sudo ./wifi-fix.sh --apply -> güç tasarrufunu hemen kapatır ve yeniden başlatmada da kapalı tutar
#   sudo ./wifi-fix.sh --undo  -> bu betiğin eklediği dosyaları siler (yeniden başlatınca eski haline döner)
#
# Yazdığı dosyalar (hepsi "study-os" adını taşır, --undo hepsini siler):
#   /etc/udev/rules.d/70-study-os-wifi-powersave.rules   kart her tanındığında güç tasarrufunu kapatır
#   /etc/modprobe.d/study-os-wifi.conf                   sürücü seçeneği (yalnız bilinen sürücülerde)
#   /etc/NetworkManager/conf.d/study-os-wifi-powersave.conf   (NetworkManager kuruluysa)
set -e

ROOT="${STUDY_OS_ROOT:-}"          # test için: dosyaları başka bir köke yaz
SYS="${STUDY_OS_SYS:-/sys}"
UDEV_RULE="$ROOT/etc/udev/rules.d/70-study-os-wifi-powersave.rules"
MODPROBE="$ROOT/etc/modprobe.d/study-os-wifi.conf"
NM_DIR="$ROOT/etc/NetworkManager"
NM_CONF="$NM_DIR/conf.d/study-os-wifi-powersave.conf"

say() { printf '%s\n' "$*"; }
warn() { printf '[uyarı] %s\n' "$*"; }

MODE=diag
case "${1:-}" in
    --apply) MODE=apply ;;
    --undo) MODE=undo ;;
    ""|--diag) ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) say "Bilinmeyen seçenek: $1 (--apply, --undo veya seçeneksiz)"; exit 2 ;;
esac

need_root() {
    if [ -z "$ROOT" ] && [ "$(id -u)" != 0 ]; then
        say "Bu işlem sistem dosyası yazar; şöyle çalıştırın: sudo $0 $1"
        exit 1
    fi
}

# -- teşhis ---------------------------------------------------------------------------
wifi_ifaces() {
    for d in "$SYS"/class/net/*; do
        [ -e "$d" ] || continue
        if [ -d "$d/wireless" ] || [ -e "$d/phy80211" ]; then
            basename "$d"
        fi
    done
}

driver_of() {
    for link in "$SYS/class/net/$1/device/driver/module" "$SYS/class/net/$1/device/driver"; do
        if [ -e "$link" ] || [ -L "$link" ]; then
            basename "$(readlink -f "$link" 2>/dev/null || readlink "$link")"
            return
        fi
    done
    echo "bilinmiyor"
}

IW="$(command -v iw 2>/dev/null || true)"     # sudo'suz kullanıcının PATH'inde /sbin olmayabilir
for p in /usr/sbin/iw /sbin/iw; do
    if [ -z "$IW" ] && [ -x "$p" ]; then IW="$p"; fi
done

modprobe_line() {        # bilinen sürücüler için güç tasarrufunu kapatan modül seçeneği
    case "$1" in
        r8723bs|rtl8723bs|8723bs) echo "options $1 rtw_power_mgnt=0 rtw_ips_mode=0" ;;
        8188eu|r8188eu|rtl8188eu) echo "options $1 rtw_power_mgnt=0 rtw_ips_mode=0" ;;
        iwlwifi) printf 'options iwlwifi power_save=0\noptions iwlmvm power_scheme=1\n' ;;
        *) ;;
    esac
}

IFACES="$(wifi_ifaces)"

if [ "$MODE" = diag ]; then
    if [ -z "$IFACES" ]; then
        say "Kablosuz ağ kartı bulunamadı (kablolu bağlantı ya da sürücü yüklenmemiş)."
        exit 0
    fi
    for IF in $IFACES; do
        DRV="$(driver_of "$IF")"
        say "Kablosuz kart: $IF  (sürücü: $DRV, durum: $(cat "$SYS/class/net/$IF/operstate" 2>/dev/null || echo ?))"
        if [ -z "$IW" ]; then
            warn "'iw' kurulu değil; güç tasarrufu okunamıyor. Kurmak için: sudo apt install iw"
            continue
        fi
        PS="$("$IW" dev "$IF" get power_save 2>/dev/null | sed 's/.*: *//' || true)"
        case "$PS" in
            on) say "  Güç tasarrufu: AÇIK  -> kopmaların olası nedeni. Kapatmak için: sudo $0 --apply" ;;
            off) say "  Güç tasarrufu: kapalı (iyi)" ;;
            *) say "  Güç tasarrufu: okunamadı (sürücü desteklemiyor olabilir)" ;;
        esac
        LINK="$("$IW" dev "$IF" link 2>/dev/null || true)"
        SIG="$(printf '%s\n' "$LINK" | sed -n 's/.*signal: *\(-\{0,1\}[0-9]*\).*/\1/p' | head -1)"
        if [ -n "$SIG" ]; then
            if [ "$SIG" -le -75 ]; then
                say "  Sinyal: $SIG dBm  -> zayıf; kopmaların asıl nedeni uzaklık/engel olabilir (modeme yaklaşın)"
            elif [ "$SIG" -le -67 ]; then
                say "  Sinyal: $SIG dBm  -> orta"
            else
                say "  Sinyal: $SIG dBm  -> iyi"
            fi
        elif printf '%s' "$LINK" | grep -q "Not connected"; then
            say "  Şu an bir ağa bağlı değil."
        fi
        if [ -n "$(modprobe_line "$DRV")" ] && [ ! -e "$MODPROBE" ]; then
            say "  Bu sürücü için kalıcı sürücü ayarı da yazılabilir (--apply)."
        fi
    done
    for f in "$UDEV_RULE" "$MODPROBE" "$NM_CONF"; do
        if [ -e "$f" ]; then say "Daha önce uygulanmış: $f"; fi
    done
    exit 0
fi

if [ "$MODE" = undo ]; then
    need_root --undo
    for f in "$UDEV_RULE" "$MODPROBE" "$NM_CONF"; do
        if [ -e "$f" ]; then rm -f "$f" && say "Silindi: $f"; fi
    done
    say "Tamam. Güç tasarrufu yeniden başlatınca sürücünün varsayılanına döner."
    exit 0
fi

# -- uygula -----------------------------------------------------------------------------
need_root --apply
if [ -z "$IFACES" ]; then
    say "Kablosuz ağ kartı bulunamadı; değişiklik yapılmadı."
    exit 1
fi
if [ -z "$IW" ]; then
    say "'iw' gerekli: sudo apt install iw   (sonra bu komutu yeniden çalıştırın)"
    exit 1
fi

DRIVERS=""
for IF in $IFACES; do
    if "$IW" dev "$IF" set power_save off 2>/dev/null; then
        say "$IF: güç tasarrufu şimdi kapatıldı."
    else
        warn "$IF: güç tasarrufu şimdi kapatılamadı (sürücü desteklemiyor olabilir)."
    fi
    DRIVERS="$DRIVERS $(driver_of "$IF")"
done

mkdir -p "$(dirname "$UDEV_RULE")"
cat > "$UDEV_RULE" <<EOF
# study-os wifi-fix.sh: kablosuz kart her tanındığında güç tasarrufunu kapat (geri almak: wifi-fix.sh --undo)
ACTION=="add", SUBSYSTEM=="net", ENV{DEVTYPE}=="wlan", RUN+="$IW dev %k set power_save off"
EOF
say "Yazıldı: $UDEV_RULE"

OPTS=""
for d in $DRIVERS; do
    OPTS="$OPTS$(modprobe_line "$d")
"
done
if [ -n "$(printf '%s' "$OPTS" | tr -d '\n ')" ]; then
    mkdir -p "$(dirname "$MODPROBE")"
    { echo "# study-os wifi-fix.sh: sürücü güç tasarrufu kapalı (geri almak: wifi-fix.sh --undo)"
      printf '%s' "$OPTS" | sed '/^$/d'; } > "$MODPROBE"
    say "Yazıldı: $MODPROBE"
fi

if [ -d "$NM_DIR" ]; then
    mkdir -p "$(dirname "$NM_CONF")"
    printf '# study-os wifi-fix.sh\n[connection]\nwifi.powersave = 2\n' > "$NM_CONF"
    say "Yazıldı: $NM_CONF (NetworkManager yeniden başlayınca geçerli)"
fi

say ""
say "Tamam. Etkisi hemen başladı; yeniden başlattıktan sonra da sürer."
say "Durumu görmek için: $0    Geri almak için: sudo $0 --undo"
