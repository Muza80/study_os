#!/bin/sh
# Ses teşhisi: ses kartı, sürücü, ses sunucusu, UCM profili, karıştırıcı ve kısa bir çalma denemesi.
#
# Bay Trail (Atom Z3735F) cihazlarda ses kartı çoğunlukla bytcr-rt5640, bytcr-rt5651 ya da
# bytcht-es8316'dır. Bu kartlarda hoparlör yolu UCM profiliyle açılır; açılmazsa ses gelmez.
# Ses aygıtı takılırsa video da donar (görüntü sese göre ilerler).
#
#   ./audio-check.sh            -> teşhis + 2 sn'lik test sesi (hiçbir ayarı değiştirmez)
#   ./audio-check.sh --no-play  -> test sesi çalmadan
#
# Sonuç ekrana ve ~/ses-rapor.txt dosyasına yazılır.

PLAY=1
case "${1:-}" in
    --no-play) PLAY=0 ;;
    "") ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) printf 'Bilinmeyen seçenek: %s (--no-play veya seçeneksiz)\n' "$1"; exit 2 ;;
esac

ASOUND="${STUDY_OS_ASOUND:-/proc/asound}"   # test için başka bir kök verilebilir
REPORT="${HOME:-/tmp}/ses-rapor.txt"
touch "$REPORT" 2>/dev/null || REPORT="/tmp/ses-rapor.txt"
TMP="${TMPDIR:-/tmp}/study-os-ses.$$"
mkdir -p "$TMP"
trap 'rm -rf "$TMP"' EXIT INT TERM
SUMMARY="$TMP/ozet"
: > "$SUMMARY"

say() { printf '%s\n' "$*"; }
head_() { printf '\n== %s\n' "$*"; }
note() { printf -- '- %s\n' "$*" >> "$SUMMARY"; }
have() { command -v "$1" >/dev/null 2>&1; }

run_checks() {
    head_ "Sistem"
    say "Çekirdek: $(uname -r)  Mimari: $(uname -m)"
    [ -r /etc/antix-version ] && say "antiX: $(cat /etc/antix-version)"

    # -- 1. ses kartı -----------------------------------------------------------------------
    head_ "Ses kartları ($ASOUND/cards)"
    CARDS=""
    if [ -r "$ASOUND/cards" ]; then
        cat "$ASOUND/cards"
        CARDS=$(sed -n 's/^ *\([0-9][0-9]*\) \[\([^] ]*\) *\].*/\1:\2/p' "$ASOUND/cards")
    fi
    if [ -z "$CARDS" ]; then
        say "Ses kartı yok."
        note "SES KARTI YOK: çekirdek ses sürücüsü yüklenmemiş ya da firmware eksik (yukarıdaki 'Çekirdek iletileri' bölümü)."
    fi

    head_ "Ses modülleri"
    if [ -r /proc/modules ]; then
        grep -oE '^snd_(soc_sst[a-z0-9_]*|soc_rt5640|soc_rt5651|soc_es8316|sof[a-z0-9_]*|intel_sst[a-z0-9_]*|hda_intel)' \
            /proc/modules | sort -u | tr '\n' ' '
        echo
    fi

    head_ "Firmware"
    FW=""
    for f in /lib/firmware/intel/fw_sst_0f28.bin /lib/firmware/intel/fw_sst_0f28.bin-48kHz_i2s_master \
             /lib/firmware/intel/sof/sof-byt.ri /lib/firmware/intel/sof/sof-byt.ri.xz \
             /lib/firmware/intel/sof/community/sof-byt.ri; do
        if [ -e "$f" ]; then say "var: $f"; FW="$FW $f"; fi
    done
    [ -z "$FW" ] && say "Bay Trail ses firmware'i bulunamadı (fw_sst_0f28 / sof-byt)."

    head_ "Çekirdek iletileri (ses ile ilgili son satırlar)"
    if dmesg >/dev/null 2>&1; then
        pat='intel_sst|sst-acpi|sst_|baytrail|bytcr|bytcht|rt5640|rt5651|es8316|snd_sof|sof-audio|sof_|asoc|snd_soc|snd_hda|firmware.*(sst|sof)'
        dmesg | grep -iE "$pat" | tail -n 25
        if dmesg | grep -iE "$pat" | grep -qiE 'fail|error|timeout|timed out'; then
            note "ÇEKİRDEK HATASI: ses sürücüsü hata veriyor (yukarıdaki 'Çekirdek iletileri' bölümü)."
        fi
    else
        say "(okunamadı: 'sudo ./audio-check.sh' ile çalıştırırsanız burası da dolar)"
    fi

    # -- 2. ses sunucusu --------------------------------------------------------------------
    head_ "Ses sunucusu"
    SERVER=""
    for p in pipewire pipewire-pulse wireplumber pulseaudio; do
        if pgrep -x "$p" >/dev/null 2>&1; then SERVER="$SERVER $p"; fi
    done
    if [ -n "$SERVER" ]; then say "Çalışıyor:$SERVER"; else say "Ses sunucusu yok (saf ALSA)."; fi

    # -- 3. UCM -----------------------------------------------------------------------------
    head_ "UCM (hoparlör/kulaklık yolunu açan profil)"
    if have dpkg-query; then
        v=$(dpkg-query -W -f='${Version}' alsa-ucm-conf 2>/dev/null)
        if [ -n "$v" ]; then say "alsa-ucm-conf: $v"; else say "alsa-ucm-conf kurulu değil"; fi
    fi
    UCM_CARD=""
    for c in $CARDS; do
        n=${c%%:*}
        drv=$(cat "$ASOUND/card$n/id" 2>/dev/null)
        long=$(sed -n "s/^ *$n \[.*\]: *//p" "$ASOUND/cards" | head -n 1)
        if have alsaucm; then
            verbs=""; ucm=""
            for name in "hw:$n" "$drv"; do      # eski alsa-lib "hw:N" adını tanımaz
                verbs=$(alsaucm -c "$name" list _verbs 2>/dev/null | tr -s ' \n' ' ')
                [ -n "$verbs" ] && { ucm="$name"; break; }
            done
            if [ -n "$verbs" ]; then
                say "kart $n ($drv): UCM profili var -> $verbs"
                UCM_CARD="$n"
                devs=$(alsaucm -c "$ucm" set _verb HiFi list _devices 2>/dev/null | tr -s ' \n' ' ')
                [ -n "$devs" ] && say "  HiFi aygıtları: $devs"
            else
                say "kart $n ($drv): UCM profili yok ($long)"
            fi
        else
            say "alsaucm yok (alsa-utils paketi)"
        fi
    done
    case "$CARDS" in
        *byt*|*cht*)
            if [ -n "$UCM_CARD" ] && [ -z "$SERVER" ]; then
                note "UCM UYGULANMAMIŞ OLABİLİR: Bay Trail kartı var ama ses sunucusu yok; saf ALSA'da hoparlör yolu kendiliğinden açılmaz."
            elif [ -z "$UCM_CARD" ]; then
                note "UCM PROFİLİ YOK: alsa-ucm-conf eksik ya da eski; Bay Trail kartında hoparlör yolu açılamaz."
            fi ;;
    esac

    # -- 4. karıştırıcı -----------------------------------------------------------------------
    head_ "Karıştırıcı (ses düzeyleri ve kapalı anahtarlar)"
    if have amixer; then
        for c in $CARDS; do
            n=${c%%:*}
            say "kart $n:"
            amixer -c "$n" scontrols 2>/dev/null | sed -n "s/^Simple mixer control '\(.*\)',[0-9]*$/\1/p" |
            grep -iE 'master|speaker|spk|headphone|hp|pcm|dac|stereo|playback|mono out|lineout' | head -n 25 |
            while IFS= read -r ctl; do
                st=$(amixer -c "$n" sget "$ctl" 2>/dev/null | grep -oE '\[[0-9]+%\]|\[(on|off)\]' | sort -u | tr '\n' ' ')
                [ -n "$st" ] && say "  $ctl: $st"
            done
            if amixer -c "$n" scontents 2>/dev/null | grep -qE 'Playback.*\[off\]'; then
                note "KAPALI ANAHTAR (kart $n): kapalı (off) çalma anahtarı var; 'alsamixer' ile açılabilir (yukarıdaki 'Karıştırıcı' bölümü)."
            fi
        done
    else
        say "amixer yok (alsa-utils paketi)"
    fi

    head_ "ALSA aygıtları (aplay -l)"
    if have aplay; then aplay -l 2>&1 | head -n 20; else say "aplay yok (alsa-utils paketi)"; fi
}

# -- 5. çalma denemesi ------------------------------------------------------------------------
make_tone() {
    python3 - "$1" <<'PY' 2>/dev/null
import math, struct, sys, wave
w = wave.open(sys.argv[1], "wb")
w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
frames = bytearray()
for i in range(int(48000 * 1.5)):
    v = int(9000 * math.sin(2 * math.pi * 523 * i / 48000) * min(1, i / 2400, (72000 - i) / 2400))
    frames += struct.pack("<hh", v, v)
w.writeframes(bytes(frames))
w.close()
PY
}

ask_heard() {
    if ( : < /dev/tty ) 2>/dev/null; then        # terminal yoksa (ör. cron) sormadan geç
        printf '  Ses duydunuz mu? [e/h] ' > /dev/tty
        read -r ans < /dev/tty || ans=""
        case "$ans" in e*|E*|y*|Y*) echo e ;; *) echo h ;; esac
    else
        echo "?"
    fi
}

play_tests() {
    head_ "Çalma denemesi (1,5 sn'lik bip)"
    if ! have aplay; then say "aplay yok, deneme atlandı."; return; fi
    tone="$TMP/bip.wav"
    if ! make_tone "$tone"; then
        for f in /usr/share/sounds/alsa/Front_Center.wav /usr/share/sounds/alsa/Noise.wav; do
            [ -r "$f" ] && { tone="$f"; break; }
        done
    fi
    [ -r "$tone" ] || { say "Test sesi oluşturulamadı, deneme atlandı."; return; }

    devs="default"
    for c in $CARDS; do devs="$devs plughw:${c%%:*},0"; done
    heard_any=0; hung_any=0; asked=0
    for d in $devs; do
        say "aygıt: $d"
        start=$(date +%s)
        timeout 8 aplay -q -D "$d" "$tone" > "$TMP/aplay.err" 2>&1
        rc=$?
        took=$(( $(date +%s) - start ))
        if [ "$rc" = 124 ]; then
            say "  TAKILDI: 1,5 sn'lik ses 8 sn'de bitmedi."
            hung_any=1
            continue
        elif [ "$rc" != 0 ]; then
            say "  hata: $(tail -n 2 "$TMP/aplay.err" | tr '\n' ' ')"
            continue
        fi
        say "  çaldı ($took sn)"
        h=$(ask_heard)
        say "  duyuldu: $h"
        [ "$h" = "?" ] || asked=1
        [ "$h" = e ] && heard_any=1
    done
    if [ "$hung_any" = 1 ]; then
        note "AYGIT TAKILIYOR: ses çalma bitmiyor; videonun donmasının nedeni bu (görüntü sese göre ilerler)."
    fi
    if [ "$asked" = 0 ]; then
        :                               # soru sorulamadı (terminal yok): duyulup duyulmadığı bilinmiyor
    elif [ "$heard_any" = 0 ]; then
        note "HİÇBİR AYGITTAN SES DUYULMADI."
    else
        note "En az bir aygıttan ses duyuldu (yukarıda hangisi olduğu yazıyor)."
    fi
}

{
    say "Study OS ses teşhisi - $(date '+%Y-%m-%d %H:%M')"
    run_checks
    [ "$PLAY" = 1 ] && play_tests
    head_ "ÖZET"
    if [ -s "$SUMMARY" ]; then cat "$SUMMARY"; else say "- Belirgin bir sorun bulunamadı."; fi
} 2>&1 | tee "$REPORT"

printf '\nRapor kaydedildi: %s\n' "$REPORT"
