# Study OS

Düşük donanımlı cihazlar (Intel Atom Z3735F, 2 GB RAM, antiX) için hafif bir ders çalışma
ortamı. Python 3 + GTK3 + libmpv + SQLite ile yazıldı; Electron yok, tarayıcı yok.

- **Oynatıcı:** Gömülü mpv, H.264 donanım çözme, kaldığın yerden devam, hız ayarı
- **Zaman damgalı notlar:** Yazmaya başladığın an kaydedilir, nota tıklayınca video o saniyeye atlar
- **İndirme:** yt-dlp ile 720p H.264 ve altyazı (TR/EN), oynatma listesi desteği, yerel dosya ekleme
- **Müfredat:** Dönemin bütün dersleri ve konuları tek ekranda; konu başına video, ilerleme
- **Hazır müfredat:** 9-12. sınıf seçin (11-12'de alan da), o sınıfın bütün dersleri MEB programındaki ünite ve konularıyla tek tıkla eklenir
- **Asistan video seçimi:** Her konu için YouTube'da arar, en uygun ders videosunu seçer
- **Akıllı indirme:** Seçilen videolar gece ya da cihaz boştayken, boş yere göre iner; uygulama kapalıyken de
- **Takvim:** Görevler, sınav geri sayımı, gün işaretleri
- **Pomodoro / kronometre:** Video ile senkron (video durunca sayaç durur, mola gelince video durur)
- **Bilgi kartları:** SM-2 aralıklı tekrar (Anki mantığı)
- **İstatistikler:** Günlük odak grafiği, 18 haftalık ısı haritası, seri
- **Asistan (DeepSeek):** Altyazıdan kart çıkarma, video özeti, plan yapıp takvime yazma
- **Odak modu (F11):** Tam ekran, yalnızca video ve notlar

## Kurulum (antiX)

Önce sistemi kontrol edin:

```bash
uname -m; cat /etc/antix-version; python3 --version
```

- **Python 3.10 veya üstü gerekir** (video indirme aracı yt-dlp bunu ister). antiX 23 ve 26 uygundur; antiX 21'deki 3.9 yetmez.
- **`x86_64` (64-bit):** Her şey çalışır.
- **`i686` (32-bit):** YouTube indirmesi için quickjs'in 2023-12-09 veya daha yeni sürümü gerekir. Bu sürüm antiX 26'da (Debian 13) var, antiX 23'te yok. Eski sistemde yerel dosya ekleme ve uygulamanın geri kalanı yine çalışır.

Kurulum betiği bu durumları kendisi de denetler ve sorun varsa uyarır.

```bash
sudo apt install git
git clone https://github.com/Muza80/study_os.git ~/study_os
cd ~/study_os && ./install.sh
```

Ardından menüden veya masaüstünden **Study OS**'u açın.
DeepSeek anahtarını **Ayarlar** sekmesine girin (platform.deepseek.com → API Keys).

### Güncelleme

```bash
cd ~/study_os && git pull
```

Ya da uygulamada **Ayarlar → Uygulamayı güncelle**.

yt-dlp (video indirici) kendini haftada bir otomatik günceller. YouTube değiştiği için bir indirme
hata verirse hemen güncellenip bir kez daha denenir; yeni sürüm gelince daha önce hata alan indirmeler
de baştan sıraya girer. Elle güncellemek için: **Ayarlar → yt-dlp'yi güncelle**.

## Veriler nerede?

Depo dışında tutulur; `git pull` hiçbir zaman notlarınızı ya da kartlarınızı ezmez.

| Ne | Nerede |
|---|---|
| Veritabanı (notlar, kartlar, takvim, istatistik) | `~/.local/share/study_os/study.db` |
| Günlük yedekler (son 7 gün) | `~/.local/share/study_os/backups/` |
| Ayarlar ve API anahtarı (izin 600) | `~/.config/study_os/config.json` |
| Videolar | `~/Videos/StudyOS` (Ayarlar'dan SD karta alınabilir) |
| Son çalıştırma hata günlüğü | `~/.local/share/study_os/last-run.log` |
| Arka plan indirme günlüğü | `~/.local/share/study_os/fetch.log` |

### Yedek ve geri yükleme

Veritabanı her gün kendiliğinden yedeklenir (`study-YYYY-AA-GG.db`); son 7 günün yedeği saklanır.
Uygulama kapalıyken de arka plan işi yedek alır. Cihaz bozulursa yedekler de gider; bu yüzden
**Ayarlar → Yedek → Ek kopya klasörü** ile bir SD kart ya da USB bellek klasörü seçmeniz önerilir.
Kart o gün takılı değilse yalnızca iç belleğe yedeklenir.

Geri yüklemek için uygulamayı kapatın ve istediğiniz günün yedeğini veritabanının yerine koyun:

```bash
cd ~/.local/share/study_os && for f in study.db study.db-wal study.db-shm; do [ -e "$f" ] && mv "$f" "$f.eski"; done
cp backups/study-2026-12-13.db study.db
```

## Kısayollar

| Tuş | İş |
|---|---|
| Boşluk | Oynat / duraklat (Kartlar'da: cevabı göster) |
| ← / → | 5 sn geri / ileri |
| [ / ] | Hız azalt / artır |
| S | Altyazı değiştir |
| ↑ / ↓ | Ses ±5 (150'ye kadar) |
| M | Sessiz |
| Ctrl+N | Not yazmaya geç |
| Ctrl+Boşluk | Pomodoro başlat / duraklat |
| Ctrl+1…7 | Sekmeler |
| Ctrl+S | Ayarlar sekmesinde kaydet |
| 1–4 | Kart değerlendirme (Tekrar / Zor / İyi / Kolay) |
| F11, Esc | Odak modu aç / kapat |

## Müfredat ve otomatik indirme

**Müfredat** sekmesi dönemin bütün konularını gösterir. Genel bakışta her ders bir satır, her
konu bir karedir. Kare rengi koyudan açığa doğru konunun durumunu gösterir: video yok, video
sırada, video hazır, konu bitti. Turuncu çerçeve indirme hatası demektir. Kareye tıklayınca o ders açılır.

1. En hızlısı **Hazır müfredat** (ders yokken **Sınıfımı seç ve başla**): sınıfı, 11 ve 12. sınıfta
   alanı (Sayısal, Eşit Ağırlık, Sözel) seçin, istemediğiniz dersin işaretini kaldırın. Dersler
   ünite ve konularıyla eklenir, internet gerekmez. 2026-2027'de 9, 10 ve 11. sınıflar Türkiye
   Yüzyılı Maarif Modeli programıyla okur; bu listeler [tymm.meb.gov.tr](https://tymm.meb.gov.tr)
   adresindeki programlardan alındı. 12. sınıflar önceki (2018) programla okur; bu derslerin listesini
   asistan ilk müfredat kontrolünde doğrular. Aynı sınıfı yeniden eklemek var olan ders ve konuları
   çoğaltmaz, işaretlediğiniz konulara dokunmaz.

   Kendi dersiniz için **+ Ders** ile ders ekleyin. İzlenceyi ya da kazanım listesini yapıştırın; her satır bir konu
   olur, `# Ünite` ile başlayan ya da `:` ile biten satır ünite başlatır. Liste yoksa
   **Asistan çıkarsın** ile asistan dönem konularını önerir; mutlaka kontrol edin.
2. **Asistanı çalıştır**: asistana süre verin (varsayılan 15 dk) ve ne yapacağını seçin. Açık
   bir ders varsa yalnızca o derste, yoksa bütün derslerde çalışır. "Her şey" seçiliyken sırası şöyledir:
   - **Müfredat kontrolü**: konu listesini resmi programla (okul dersleri için
     mufredat.meb.gov.tr'deki PDF) karşılaştırır. Eksik konuyu doğru yere ekler, yanlış başlığı
     düzeltir, programda olmayanı **çıkarır**. Çıkarılan konu silinmez: ders sayfasının altındaki
     "Müfredattan çıkarılanlar" bölümünden **Geri al** ile geri getirilebilir. Bir ders 30 günde bir kontrol edilir.
     Asistan programın o sınıfta o dönem uygulandığını doğrulayamazsa (yeni programlar sınıflara yıl yıl
     geçer) hiçbir şeyi değiştirmez; bulduğu farkları dersin notlarına yazar (**Kaynaklar** penceresi).
     Kararınızı aynı notlara yazarsanız (ör. "yeni programa göre güncelle") bir sonraki kontrolde ona uyar.
     Doğrulanamayan ders 7 gün sonra yeniden denenir.
   - **Video seçimi**: videosu olmayan her konu için YouTube'da arar (yt-dlp ile, API anahtarı
     gerekmez). Shorts ve canlı yayınları eler, Türkçe ve konuyu doğrudan anlatan videoyu seçer.
     Aynı dersteki önceki kanalları tercih ederek seriyi korur.
   - **Kaynak araştırması**: kaynağı olmayan konulara web'den en fazla 3 kaynak ekler (ders notu,
     PDF, çalışma kağıdı). Kaynaklar konunun altında görünür ve **Aç** ile tarayıcıda açılır.

   **Sıfırdan başlamaz.** Her işten sonra yaptığı aramaları, seçimlerini ve kısa bir özeti konuya
   not olarak yazar (konu adının yanında ✎; üzerine gelince görünür). Bir sonraki çalışmada bu
   notları okur, denediği aramaları tekrarlamaz, iyi seçimi korur ve yalnızca eksik ya da zayıf
   olanı geliştirir. Süre dolunca yeni işe başlamaz; kalan işler bir sonraki çalışmada kaldığı
   yerden sürer. Asistanın bütün müfredat değişiklikleri ders sayfasının altında listelenir.
   Ders sayfasındaki **Kaynaklar** penceresinde asistanın ders notları durur. Buraya kendi
   tercihlerinizi de yazabilirsiniz (ör. "X hocanın serisini tercih et"); asistan her çalışmada okur.

   **Web araması**: anahtarsız arama motorları otomatik istekleri zaman zaman engeller. O zaman
   asistan yalnızca Vikipedi'de arar ve bildiği resmi siteleri (MEB, OGM Materyal) doğrudan
   açar. Daha iyi sonuç için **Ayarlar → Asistanın web araması** bölümüne bir Brave Search API
   anahtarı ya da kendi SearXNG sunucunuzun adresini girin.
3. Seçilen videolar **indirme sırasına** girer ve şu durumlarda kendiliğinden iner:
   - gece penceresinde (varsayılan 01:00–07:00) **ya da** klavye/fare 10 dakikadır kullanılmıyorsa,
   - cihaz şarjdaysa ve video oynamıyorsa,
   - indirme sonrasında diskte en az 2 GB boş yer kalacaksa (isteğe bağlı video klasörü kotası).

   Video açılınca arka plan indirmesi durur; yarım dosya kaldığı yerden sürer.
   **Şimdi indir** beklemeden indirir; yer sınırı yine geçerlidir.

   İnen video hem Müfredat'ın durum satırında hem Oynatıcı → Sıra'da görünür:
   `İniyor: Türev giriş · %45 · 12 / 25 MB · 1,2 MB/s · kalan 0:42`. YouTube görüntü ve sesi ayrı
   indirir; ses parçası inerken satırın sonunda "ses" yazar ve yüzde yeniden sıfırdan sayar.
4. Uygulama kapalıyken de iner: `install.sh` 15 dakikada bir çalışan bir cron işi kurar
   (`study-os --fetch`). İş yoksa saniyesinde çıkar; uygulama açılınca indirmeyi ona bırakır.
   Cihaz uykudayken indirme olmaz. Gece indirmesi için cihazı şarjda ve açık bırakın.
5. **Yer açma** (isteğe bağlı): Ayarlar → "İzlenen videoyu N gün sonra sil". İzlenmiş videoların
   dosyası N gün sonra silinir; notlar, kartlar ve altyazı kalır. Yalnızca uygulamanın
   YouTube'dan video klasörüne indirdikleri silinir, bilgisayardan eklenen dosyalara dokunulmaz.

Elle yapıştırılan bağlantılar her zaman hemen iner. Bütün kurallar **Ayarlar → Otomatik
indirme ve depolama** ile **Müfredat asistanı** bölümlerinden değiştirilebilir. Bir konunun
bütün videoları izlenince konu kendiliğinden tamamlandı olarak işaretlenir.

Arka plan işini kapatmak için: `./install.sh --no-apt --no-cron`.

## Ağ kesintileri

Wi-Fi koparsa hiçbir iş baştan başlamaz ve kopma "hata" sayılmaz:

- **İndirmeler:** Kısa kopmaları yt-dlp kendisi atlatır (artan aralıklarla yeniden dener; takılan bağlantıyı
  30 sn'de bırakır). İnen kısım `.part` dosyasında kalır, devamı kaldığı yerden istenir. Kopma uzun sürerse
  video sıraya geri döner (deneme hakkı düşmez) ve bağlantı gelince kendiliğinden sürer.
  3 dakika hiç veri gelmeyen indirme takılmış sayılıp yeniden başlatılır (yine kaldığı yerden).
  YouTube "çok fazla istek" (429) ya da sunucu hatası (5xx) verirse bağlantı yok sayılmaz: indirme
  1, 2, 5, 10 dakika arayla yeniden denenir. Altyazı inemese de video iner.
- **Asistan:** DeepSeek yanıtı yarıda kesilirse aynı adım yeniden istenir; önceki adımlar ve araç
  sonuçları korunur. Web/YouTube araması ağ yüzünden başarısız olursa bağlantı beklenip bir kez daha
  denenir. Bağlantı beklenen süre asistanın süresinden **düşülmez**. Ağ Ayarlar'daki süre kadar
  (varsayılan 10 dk) gelmezse çalışma durur; yarım kalan konular yapılmış sayılmaz, sonraki çalışmada
  yeniden sıraya girer.
- **Gösterge:** Bağlantı yokken üst çubukta **⚠ Bağlantı yok** görünür. Uygulama bunu ağ arayüzünden
  (`/sys/class/net`) okur; başka trafik yoksa en fazla 2 dakikada bir tek bir bağlantı denemesi yapar.

### Wi-Fi'ın kendisi sık kopuyorsa

Bay Trail cihazların kablosuz kartları (çoğunlukla Realtek rtl8723bs) güç tasarrufu açıkken bağlantıyı
sık düşürür. `wifi-fix.sh` önce durumu gösterir, isterseniz güç tasarrufunu kapatır:

```sh
./wifi-fix.sh                # teşhis: kart, sürücü, güç tasarrufu, sinyal gücü (hiçbir şeyi değiştirmez)
sudo ./wifi-fix.sh --apply   # güç tasarrufunu kapat; yeniden başlatınca da kapalı kalır
sudo ./wifi-fix.sh --undo    # geri al
```

`--apply` bir udev kuralı yazar (kart her tanındığında güç tasarrufunu kapatır). Kart rtl8723bs ya da
Intel ise bir sürücü ayarı da ekler; NetworkManager kuruluysa onun ayarını da yazar. Dosyaların hepsinin
adında `study-os` geçer. Pil süresine etkisi küçüktür. Teşhis sinyali zayıf (−75 dBm ve altı) gösteriyorsa
kopmaların asıl nedeni uzaklık ya da engeldir. `iw` paketini install.sh kurar.

## Performans tercihleri

- Sekmeler ilk açıldıklarında yüklenir; açılış yalnızca oynatıcı ve sayaçla başlar.
- mpv, GTK penceresine X11 `wid` ile gömülür; kareler GTK üzerinden geçmez.
- Videolar her zaman H.264 (avc1) olarak indirilir: Bay Trail VP9 ve AV1'i donanımla çözemez.
- Animasyon, gölge ve saydamlık yoktur; erişilebilirlik veriyolu (`NO_AT_BRIDGE`) kapalıdır.
- Sayaç yalnızca çalışırken saniyede bir uyanır. Odak süresi veritabanına 5 dakikada bir yazılır.
- İndirme `nice`/`ionice` ile düşük öncelikte çalışır.
- Ses tamponu 0,5 sn: indirme sürerken işlemci sıkışsa da ses cızırdamaz.
- Ses 150'ye kadar açılabilir. Oynatıcıdaki **Konuşma** düğmesi basları keser ve kısık anlatımı öne çıkarır; küçük hoparlörde ders sesini netleştirir.
- Asistan ek kütüphane kullanmaz (urllib). Yanıt saniyede ~10 kez toplu olarak ekrana yazılır.

## Sorun giderme

- **Video takılıyor:** Ayarlar → Donanım çözme = `vaapi`. `vainfo` çıktısında H264 görünmeli. Olmazsa Video çıkışı = `xv`.
- **Görüntü yok, ses var:** Video çıkışı = `x11` veya GPU bağlamı = `auto` deneyin.
- **Uzun duraklatmadan sonra video devam etmiyor (düğme ❚❚, görüntü donuk):** Ses aygıtı duraklatma
  sırasında uykuya geçip uyanamıyordu. Uygulama artık duraklatılmışken sessizlik göndererek aygıtı açık
  tutar (Ayarlar → "Duraklatınca ses aygıtını açık tut", varsayılan açık). Yine olursa
  Ayarlar → Ses çıkışı = `alsa` deneyin.
- **Ses yok ya da video bir süre sonra donuyor:** `./audio-check.sh` ses kartını, sürücüyü, ses sunucusunu,
  UCM profilini ve karıştırıcıyı denetler, kısa bir bip çalıp duyup duymadığınızı sorar. Hiçbir ayarı
  değiştirmez; sonuç `~/ses-rapor.txt` dosyasına yazılır ve sonunda bir ÖZET bölümü vardır.
  Ses aygıtı takılırsa video da donar, çünkü görüntü sese göre ilerler.
- **Ses yok (elle):** `aplay -l` ile ses kartının göründüğünü kontrol edin. Bay Trail cihazlarda genelde `alsa-ucm-conf` paketi gerekir. antiX'te Ayarlar → Ses çıkışı = `alsa` deneyin.
- **YouTube indirmesi hata veriyor:** Ayarlar → yt-dlp'yi güncelle. 32-bit sistemde `quickjs` kurulu olmalı.
  Uygulama `~/.local/bin/yt-dlp`'yi (install.sh'nin kurduğu güncel sürüm) dağıtımın paketine tercih eder;
  `apt` ile kurulmuş eski bir yt-dlp YouTube'da "The page needs to be reloaded" hatası verebilir.
- **Videolar inmiyor:** Müfredat sekmesinin üstündeki durum satırı nedenini yazar (ör. "cihaz şarjda değil", "Yer yok"). Uygulama kapalıyken için `~/.local/share/study_os/fetch.log` dosyasına bakın; `crontab -l` içinde `study-os --fetch` satırı olmalı ve cron servisi çalışmalı (`sudo service cron start`).
- **Uygulama açılmıyor:** `~/.local/share/study_os/last-run.log` dosyasına bakın veya terminalden `study-os` çalıştırın.

## Geliştirme

Windows'ta WSL2 (WSLg) ile denerken Ayarlar → Video çıkışı = `x11` seçin; WSLg'nin sanal GPU'sunda `gpu` çıkışı siyah ekran verir.

Mantık katmanı (`database.py`, `core/`) GTK'ya bağlı değildir ve her yerde test edilebilir:

```bash
for t in tests/test_*.py; do python3 "$t"; done
```

## Lisans

MIT. Ayrıntı için [LICENSE](LICENSE) dosyasına bakın.
