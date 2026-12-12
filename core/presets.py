"""Hazır lise müfredatları (9-12. sınıf): sınıf ve alan seçilince bütün dersler konularıyla gelir.

2026-2027 eğitim yılında:
  - 9, 10 ve 11. sınıflar Türkiye Yüzyılı Maarif Modeli (TYMM) programlarıyla okur. Ünite ve konular
    MEB'in tymm.meb.gov.tr sitesindeki programların "İçerik Çerçevesi"nden alındı (Aralık 2026).
  - 12. sınıflar önceki (2018) programlarla devam eder; üniteler o programlardandır, konu başlıkları
    özetlenmiştir. Bu derslerde asistan müfredat kontrolünde listeyi doğrulayabilir.

Konu listeleri core/curriculum.parse_outline biçimindedir: "# Ünite" satırı üniteyi başlatır, altındaki
her satır bir konudur. GTK'ya bağımlı değildir.
"""
import datetime as dt

from core.curriculum import parse_outline

GRADES = ("9", "10", "11", "12")
ALANLAR = ("Sayısal", "Eşit Ağırlık", "Sözel")
ALAN_GRADES = ("11", "12")          # alan seçimi bu sınıflarda
SAY, EA, SOZ = ALANLAR

TYMM = "https://tymm.meb.gov.tr/ogretim-programlari/ders/"
OLD = "MEB 2018 öğretim programı (12. sınıflar 2026-2027'de bu programla okur)"


def _c(name, outline, slug=None, alan=None, hours=""):
    return {"name": name, "outline": outline.strip("\n"), "alan": alan,
            "source": (TYMM + slug) if slug else OLD, "official": bool(slug), "hours": hours}


# ---------------------------------------------------------------------------------------------
# 9. sınıf (TYMM)
# ---------------------------------------------------------------------------------------------
G9 = [
    _c("Türk Dili ve Edebiyatı", """
# Sözün İnceliği
Şiir
Deneme
# Anlam Arayışı
Hikâye
Anı (Hatıra)
İstiklal Marşı
# Anlamın Yapı Taşları
Hikâyede Yapı Unsurları
Gezi Yazısı
# Dilin Zenginliği
Roman
Tiyatro
Eleştiri
Otobiyografi
""", "turk-dili-ve-edebiyati-dersi", hours="her tema 43 saat"),
    _c("Matematik", """
# Sayılar
Üslü ve Köklü Gösterimlerle İşlemler
Gerçek Sayı Aralıkları ve Küme Sembolleri
Sayı Kümeleri ve İşlem Özellikleri
Gerçek Sayıların İşlem Özelliklerini Cebirsel İfade Etme
# Nicelikler ve Değişimler
Doğrusal Fonksiyonlar ve Nitel Özellikleri
Mutlak Değer Fonksiyonu ve Nitel Özellikleri
Doğrusal Fonksiyonlarla Denklem ve Eşitsizlik Problemleri
# Geometrik Şekiller
Üçgende Açı ve Kenar Özellikleri
# Eşlik ve Benzerlik
Geometrik Dönüşümler
Eşlik ve Benzerlik Koşulları
Benzer Üçgenler Oluşturma
Tales, Öklid ve Pisagor Teoremleri
Eşlik ve Benzerlik Problemleri
# Algoritma ve Bilişim
Algoritma Temelli Problemler
Mantık Bağlaçları ve Niceleyiciler
Mantık Bağlaçlarının Algoritmik Problemlerde Kullanımı
# İstatistiksel Araştırma Süreci
Tek Nicel Değişkenli Veri Dağılımları
Başkalarının Oluşturduğu Veri Dağılımlarını İnceleme
# Veriden Olasılığa
Deneysel Olasılık
Teorik Olasılık
""", "matematik-dersi", hours="38, 38, 12, 36, 30, 34, 18 saat"),
    _c("Fizik", """
# Fizik Bilimi ve Kariyer Keşfi
Fizik Bilimi
Fizik Biliminin Alt Dalları
Fizik Bilimine Yön Verenler
Fizik Bilimi ile İlgili Kariyer Keşfi
# Kuvvet ve Hareket
Temel ve Türetilmiş Nicelikler
Skaler ve Vektörel Nicelikler
Vektörler
Doğadaki Temel Kuvvetler
Hareket ve Hareket Türleri
# Akışkanlar
Basınç
Sıvılarda Basınç
Açık Hava Basıncı
Kaldırma Kuvveti
Bernoulli İlkesi
# Enerji
İç Enerji, Isı ve Sıcaklık
Öz Isı ve Isı Sığası
Hâl Değişimi
Isıl Denge
Isı Aktarım Yolları
Isı İletim Hızı
""", "fizik-dersi", hours="8, 24, 18, 18 saat"),
    _c("Kimya", """
# Etkileşim
Günlük Hayatta Kimya
Kimyasal Maddelerin Kullanımı ve Güvenlik
Kimyanın Alt Disiplinleri ve Kariyer Olanakları
Atom Teorileri ve Atomun Yapısı
Atom Orbitalleri ve Elektron Dizilimi
Periyodik Tabloda Yer Bulma
Periyodik Özellikler
# Çeşitlilik
Metalik, İyonik ve Kovalent Bağ
Lewis Nokta Yapısı
Molekül Polarlığı ve Apolarlığı
Bileşiklerin Adlandırılması
Moleküller Arası Etkileşimler
Katılar ve Özellikleri
Sıvılar ve Özellikleri
# Sürdürülebilirlik
Metal Nanoparçacıklar
Metal, Alaşım ve Nanoparçacıkların Çevresel Etkileri
Yeşil Kimyanın Atık Önleme İlkesi
""", "kimya-dersi", hours="22, 38, 8 saat"),
    _c("Biyoloji", """
# Yaşam
Biyolojinin Önemi ve Gelişimi
Bilimin Doğası ve Bilimsel Araştırma Süreçleri
Bilim Etiği
Canlıların Ortak Özellikleri
İnorganik Moleküller (Su, Mineraller)
Karbohidratlar
Lipitler
Proteinler ve Enzimler
Nükleik Asitler
Vitaminler
# Organizasyon
Prokaryot ve Ökaryot Hücre
Hücre Zarı, Sitoplazma ve Organeller
Hücre Zarından Madde Geçişleri
Sınıflandırmada Temel Yaklaşımlar ve Modern Sınıflandırma
Üç Üst Âlem Sistemi ve Canlı Grupları
Biyoçeşitlilik
""", "biyoloji-dersi", hours="44, 24 saat"),
    _c("Tarih", """
# Geçmişin İnşa Sürecinde Tarih
Tarih Öğrenmenin Faydaları
Tarihin Doğası
Tarihsel Bilginin Üretim Süreci
Tarih Araştırma ve Yazımında Dijitalleşme
# Eski Çağ Medeniyetleri
Tarım Devrimi'nin Yerleşme ve Ekonomiye Etkisi
Eski Çağ'da Yönetim ve Ordu
Eski Çağ'da Hukuk
Eski Çağ'da İnançlar, Bilim ve Sanat
Türklerde Konargöçer Yaşam
# Orta Çağ Medeniyetleri
Orta Çağ'da Kitlesel Göçler
Orta Çağ Devletlerinde Yönetim ve Ordu
Orta Çağ'da Ticaret Yolları
Orta Çağ Medeniyet Havzalarında Bilim, Kültür ve Sanat
""", "tarih-dersi", hours="18, 24, 26 saat"),
    _c("Coğrafya", """
# Coğrafyanın Doğası
Coğrafya Biliminin Konusu ve Bölümleri
Niçin Coğrafya Öğrenmeliyiz?
Coğrafya Biliminin Gelişimi
# Mekânsal Bilgi Teknolojileri
Haritalar
Türkiye'nin Coğrafi Konumu
Mekânsal Bilgi Teknolojilerinin Bileşenleri
# Doğal Sistemler ve Süreçler
Hava Olayları ve Günlük Hayata Etkileri
İklim Sisteminin Bileşen ve Değişkenleri
İklim Türleri
İklim Sisteminde Yaşanan Değişiklikler
# Beşerî Sistemler ve Süreçler
Nüfusun Tarihsel Değişimi ve Geleceği
Nüfusun Dağılışı ve Hareketleri
Demografik Dönüşüm ve Nüfus Piramitleri
Nüfusla İlgili Fırsat, Sorun ve Politikalar
# Ekonomik Faaliyetler ve Etkileri
Ekonomik Faaliyetleri Etkileyen Coğrafi Faktörler
# Afetler ve Sürdürülebilir Çevre
Tehlike, Risk ve Afet
Afet Türleri
Bütüncül Afet Yönetimi
# Bölgeler, Ülkeler ve Küresel Bağlantılar
Bölge ve Bölge Sınırı
""", "cografya-dersi", hours="6, 10, 20, 16, 4, 8, 4 saat"),
    _c("Din Kültürü ve Ahlak Bilgisi", """
# Allah-İnsan İlişkisi
İnsan ve İnsanın Yaratılışı
Doğruyu Arayan Bir Varlık Olarak İnsan
İbadet ve Dua Eden Bir Varlık Olarak İnsan
# İslam'da İnanç Esasları
İman ve İmanın Mahiyeti
İslam'da İman Esasları
İmanın Bireye ve Topluma Kazandırdıkları
# İslam'da İbadetler
İslam'da İbadetin Kapsamı
İslam'da Temel İbadetler
İnsan ve İbadet
# İslam'da Ahlak İlkeleri
İslam'da Ahlakın Mahiyeti
Ahlakın Temel Unsurları
Ahlaki Tutum ve Davranışlar
# Kur'an'a Göre Hz. Muhammed
Hz. Muhammed'in Beşerî ve Peygamberlik Yönü
Hz. Muhammed'in Örnekliği
Kültürümüzde Hz. Muhammed ve Ehlibeyt Sevgisi
""", "din-kulturu-ve-ahlak-bilgisi-dersi-ortaogretim"),
    _c("İngilizce", """
# Themes (B1.1)
School Life
Classroom Life
Personal Life: Physical Appearance & Personality
Family Life
Life in the House & Neighbourhood
Life in the City & Country
Life in the World & Nature
Life in the Universe & Future
""", "ingilizce-dersi-9-12", hours="her tema 14 saat"),
]

# ---------------------------------------------------------------------------------------------
# 10. sınıf (TYMM)
# ---------------------------------------------------------------------------------------------
G10 = [
    _c("Türk Dili ve Edebiyatı", """
# Sözün Ezgisi
Koşuk
Türkü
Koşma ve Ninni
# Kelimelerin Ritmi
Gazel
Saf Şiir
# Dünden Bugüne
Destan
Mesnevi
# Nesillerin Mirası
Dede Korkut Hikâyeleri
Tanzimat Dönemi Şiiri
Servetifünun Dönemi Romanı
Fecriati Dönemi Şiiri
""", "turk-dili-ve-edebiyati-dersi", hours="her tema 43 saat"),
    _c("Matematik", """
# Geometrik Şekiller
Dik Üçgende Trigonometrik Oranlar ve Özdeşlikler
Üçgende Yardımcı Elemanlar
Üçgenin Alanı
Sinüs ve Kosinüs Teoremleri
# İstatistiksel Araştırma Süreci
İki Kategorik Değişkenli Veriler
Başkalarının Oluşturduğu İki Kategorik Değişkenli Verileri İnceleme
# Sayılar
Asal Çarpanlar ve Bölenler
EBOB ve EKOK
Bölünebilme
# Nicelikler ve Değişimler
Fonksiyon Olma Şartları
Karesel Fonksiyon ve Nitel Özellikleri
Karekök Fonksiyonu ve Nitel Özellikleri
Rasyonel Fonksiyon ve Nitel Özellikleri
Ters Fonksiyonlar
Fonksiyonlarla Denklem ve Eşitsizlik Problemleri
# Sayma, Algoritma ve Bilişim
Sayma Stratejileri
Cebirsel ve Fonksiyonel İşlemlerin Algoritmik Yapısı
# Analitik İnceleme
Noktanın Analitik İncelenmesi
Doğrunun Analitik İncelenmesi
# Veriden Olasılığa
Koşullu Olasılık
Bayes Teoremi
""", "matematik-dersi", hours="36, 24, 20, 58, 28, 22, 18 saat"),
    _c("Fizik", """
# Kuvvet ve Hareket
Sabit Hızlı Hareket
Bir Boyutta Sabit İvmeli Hareket
# Enerji
İş, Enerji ve Güç
Enerji Biçimleri
Mekanik Enerji
Enerji Kaynakları
# Elektrik
Basit Elektrik Devreleri
Elektrik Akımı
Ohm Yasası
Dirençlerin Bağlanması
Üreteçlerin Bağlanması
Elektrik Tehlikelerine Karşı Önlemler ve Topraklama
# Dalgalar
Periyodik Hareketler
Dalgaların Temel Kavramları
Dalgaların Sınıflandırılması
Dalgaların Yayılma Süratini Etkileyen Etmenler
Su Dalgalarında Yansıma ve Kırılma
Rezonans ve Deprem
""", "fizik-dersi", hours="14, 16, 22, 16 saat"),
    _c("Kimya", """
# Etkileşim
Kimyasal Değişimin Göstergeleri ve Tepkimelerin Oluşumu
Kimyasal Tepkime Türleri
Mol Kavramı
Kimyasal Tepkime Denklemlerinin Denkleştirilmesi
Kimyasal (Stokiyometrik) Hesaplamalar
Gazların Özellikleri ve Kinetik Moleküler Teori
Gaz Yasaları ve İdeal Gaz Yasası
Graham Difüzyon ve Efüzyon Yasası
# Çeşitlilik
Çözünme Süreci ve Çözünebilirlik
Çözünürlük ve Etki Eden Faktörler
Çözeltilerin Sınıflandırılması
Derişim Birimleri (Molarite, ppm)
Koligatif Özellikler
# Sürdürülebilirlik
Makro ve Mikro Ölçekli Deneyler
Atmosferdeki Tepkimeler ve Küresel Sorunlar
""", "kimya-dersi", hours="32, 26, 10 saat"),
    _c("Biyoloji", """
# Enerji
ATP ve Canlılık İçin Enerjinin Önemi
Fotosentez
Fotosentez Hızına Etki Eden Faktörler
Kemosentez
Sindirim ve İnsanda Sindirim
Emilim ve Taşınma
Hücresel Solunum
Fermantasyon
Enerji-Metabolizma İlişkisi
# Ekoloji
Ekosistemin Bileşenleri
Tür İçi ve Türler Arası Etkileşimler
Süksesyon ve Popülasyon Dinamikleri
Ekosistemde Madde ve Enerji Akışı
Madde Döngüleri (Su, Karbon, Azot)
Ekolojik Sürdürülebilirlik
""", "biyoloji-dersi", hours="34, 34 saat"),
    _c("Tarih", """
# Türkistan'dan Türkiye'ye (1040-1299)
Önemli Askerî Mücadeleler
Devlet ve Ordu Teşkilatındaki Değişim
Türklerin Sosyal Yaşamı ve Ekonomik Faaliyetleri
Türk-İslam Medeniyetinin Bilim, Kültür ve Sanata Etkileri
# Beylikten Devlete Osmanlı (1299-1453)
Osmanlı Devleti'nin Kuruluşuna Dair Görüşler
Anadolu ve Rumeli'deki Siyasi ve Askerî Mücadeleler
Devletleşme Süreci: Ordu, Hukuk ve Toprak Sistemi
Fethedilen Topraklarda İzlenen Politikalar
İlim ve İrfan Geleneğinin Oluşması
# Cihan Devleti Osmanlı (1453-1683)
1453-1683 Siyasi ve Askerî Mücadeleler
Yönetim ve Ordu Yapısındaki Değişim
Avrupa'nın Sömürgeci Politikalarının Etkileri
Önemli İsyanların Neden ve Sonuçları
1453-1683 Bilim, Kültür, Eğitim ve Sanat
""", "tarih-dersi", hours="20, 24, 24 saat"),
    _c("Coğrafya", """
# Coğrafyanın Doğası
Coğrafi Bakış
# Mekânsal Bilgi Teknolojileri
CBS ve Uzaktan Algılamanın Uygulama Alanları
Mekânsal Verilerin Haritalara Aktarılması
# Doğal Sistemler ve Süreçler
Tektonik Süreçler
Aşınma ve Çözünme Süreçleri
Aşınım-Birikim ve Yeryüzü Şekilleri
Yeryüzü Şekilleri ve Beşerî Faaliyetler
# Beşerî Sistemler ve Süreçler
Yerleşmelerin Kuruluşu ve Gelişimi
Yerleşmelerin Fonksiyonları
# Ekonomik Faaliyetler ve Etkileri
Ekonomik Faaliyetlerin Özellikleri
Ekonomik Sektörler ve Gelişmişlik
Türkiye Ekonomisinin Sektörel Dağılımı
# Afetler ve Sürdürülebilir Çevre
Afetlerle Mücadelede İyi Uygulama Örnekleri
Afetlere Karşı Dirençli Yaşam Alanları
Afetlerden Korunma ve Afet Bilinci
# Bölgeler, Ülkeler ve Küresel Bağlantılar
Türk Kültürünün Mekânsal Özellikleri
""", "cografya-dersi", hours="4, 6, 18, 8, 10, 16, 6 saat"),
    _c("Felsefe", """
# Felsefenin Doğası
Felsefenin Anlamı ve Felsefi Düşüncenin Özellikleri
Felsefi Düşüncenin Gelişimi
Felsefi Sorunun Özellikleri
Felsefenin Diğer Alanlarla İlişkisi ve İşlevi
# Felsefe, Mantık ve Argümantasyon
Düşünme ve Dil İlişkisi
Mantık ve Argümantasyonun Temel Kavramları
Argümantasyonun Yapısı
# Varlık Felsefesi
Varlık Felsefesinin Konusu ve Temel Problemleri
# Bilgi Felsefesi
Bilgi Felsefesinin Konusu ve Temel Problemleri
# Ahlak Felsefesi
Ahlak Felsefesinin Konusu ve Temel Problemleri
# Estetik ve Sanat Felsefesi
Estetik ve Sanat Felsefesinin Temel Problemleri
# Siyaset Felsefesi
Siyaset Felsefesinin Temel Problemleri
# Din Felsefesi
Din Felsefesinin Temel Problemleri
# Bilim Felsefesi
Bilim Felsefesinin Temel Problemleri
""", "felsefe-dersi"),
    _c("Din Kültürü ve Ahlak Bilgisi", """
# İslam'da Varlık ve Bilgi
İslam'da Bilgi ve Bilginin Kaynakları
Allah-Âlem İlişkisi
# Allah'ı Tanımak
Allah'ın Varlığının Delilleri
Allah'ı İsim ve Sıfatlarıyla Tanımak
# İslam'ın Evrensel Mesajları
İslam'ın Tevhit İlkesi
İslam'da Adalet ve Eşitlik
İslam ve Barış
# Din, Çevre ve Teknoloji
İnsan, Çevre ve Ahlak
Teknoloji ve Ahlak
# İslam Düşüncesinde İtikadi-Siyasi ve Fıkhi Yorumlar
Dinî Yorum Farklılıklarının Sebepleri
İtikadi-Siyasi ve Fıkhi Yorumlar
""", "din-kulturu-ve-ahlak-bilgisi-dersi-ortaogretim"),
    _c("İngilizce", """
# Themes (B1.2)
School Life & Education
Classroom Life & Learning
Personal Life & Well-Being
Family Life & Home
Life in the Neighbourhood, City & Social Life
Life in the World & Culture
Life in Nature & Global Problems
Life in the Universe & the Future
""", "ingilizce-dersi-9-12", hours="her tema 14 saat"),
]

# ---------------------------------------------------------------------------------------------
# 11. sınıf (TYMM, 2026-2027'de ilk yıl)
# ---------------------------------------------------------------------------------------------
G11 = [
    _c("Türk Dili ve Edebiyatı", """
# Bir Diyeceğim Var!
Karagöz ve Geleneksel Türk Tiyatrosu
Mektup
Dilekçe
# Kültür Yolculuğu
Türk Dünyasından Hikâye
Orhun Abideleri
Anı
Dîvânu Lugâti't-Türk
# Yaşamın İzinde
Roman
Biyografi
Tezkire
# Hayatın Aynası
Tiyatro
Küçürek Hikâye
""", "turk-dili-ve-edebiyati-dersi", hours="her tema 43 saat"),
    _c("Tarih", """
# Değişen Dünyada Osmanlı Devleti (1683-1789)
1683-1789 Siyasi ve Askerî Mücadeleler
Lale Devri
1755 Lizbon ve 1766 İstanbul Depremleri
Sanayi Devrimi'nin Etkileri
# Dönüşüm Sürecinde Osmanlı (1789-1908)
Fransız İhtilali'nin Etkileri
1789-1908 Siyasi, Askerî ve İdari Gelişmeler
1789-1908 Bilim, Sanat ve Teknoloji
Osmanlı'da Sanayileşme Çabaları
# Savaşlar Sarmalında Osmanlı (1908-1918)
1908-1918 Siyasi ve Askerî Gelişmeler
Kitlesel Göçler ve Salgınlar
Osmanlı Devleti'nin İnsanlık Tarihine Katkıları
""", "tarih-dersi", hours="22, 26, 20 saat"),
    _c("Felsefe", """
# Çevre Sorunları ve Felsefe
Çevre ve İnsan İlişkisi
Çevre Etiği
# Teknoloji ve Hayat
Teknoloji ve İnsan Hayatı
Teknoloji Bağlamında Ontolojik Problemler
Teknoloji Bağlamında Aksiyolojik Problemler
# Akıl ve İnanç
Akıl-İnanç İlişkisine Yönelik Sorular ve Problemler
Akıl-İnanç İlişkisine Yönelik Görüş ve Argümanlar
# Edebiyat ve Felsefe
Edebiyat-Felsefe İlişkisi ve Problemleri
# Hayatın Anlamı
Hayatın Anlamına Yönelik Sorular, Görüş ve Argümanlar
# Hukuk ve Felsefe
Hukuk ve İnsan
Hukukun Doğasına Yönelik Felsefi Problemler
""", "felsefe-dersi"),
    _c("Din Kültürü ve Ahlak Bilgisi", """
# Kader, İrade ve Sorumluluk
İnsan ve Kader
Akıl, İrade ve Sorumluluk
# Din, Felsefe, Bilim ve Sanat
Din, Felsefe ve Bilim
Din ve Sanat
# İslam Medeniyeti ve Gönül Coğrafyamız
Medeniyetin Oluşumu
İslam Medeniyetinin İzleri
İslam Medeniyetinin Bugünü ve Geleceği
# İnançla İlgili Meseleler
İnançla İlgili Felsefi Yaklaşımlar
Kötülük Problemi
Yeni Dinî Hareketler ve Din İstismarı
# Yahudilik ve Hristiyanlık
Yahudilik
Hristiyanlık
""", "din-kulturu-ve-ahlak-bilgisi-dersi-ortaogretim"),
    _c("İngilizce", """
# Themes (B1.3)
School Life & Education
Classroom Life & Learning
Personal Life & Well-Being
Family Life & Home
Life in the Neighbourhood, City & Social Life
Life in the World & Culture
Life in Nature & Global Problems
Life in the Universe & Future
""", "ingilizce-dersi-9-12", hours="her tema 14 saat"),
    _c("Matematik", """
# İstatistiksel Araştırma Süreci
İki Nicel Değişkenli Veriler
Başkalarının Oluşturduğu İki Nicel Değişkenli Verileri İnceleme
# Geometrik Şekiller
Dörtgenlerin Özellikleri
Özel Dörtgenler Arasındaki İlişkiler
Çokgenlerin Sınıflandırılması
Dışbükey Çokgenlerin Özellikleri
Çokgenlerle İlgili Problemler
# Nicelikler ve Değişimler: Trigonometrik Fonksiyonlar
Trigonometrik Fonksiyonlar ve Nitel Özellikleri
Trigonometrik Denklem Problemleri
# Nicelikler ve Değişimler: Üstel ve Logaritmik Fonksiyonlar
Üstel Fonksiyonlar ve Nitel Özellikleri
Üstel Fonksiyonların Ters Fonksiyonları
Logaritmik Fonksiyonlar ve Nitel Özellikleri
Üstel ve Logaritmik Denklem ve Eşitsizlikler
# Nicelikler ve Değişimler: Fonksiyonlarda İşlemler
Fonksiyonların Bileşkesi
Fonksiyonlarda Dört İşlem
""", "matematik-dersi", alan=(SAY, EA), hours="24, 62, 42, 42, 36 saat"),
    _c("Fizik", """
# Kuvvet ve Hareket
Serbest Düşme
İki Boyutta Sabit İvmeli Hareket
Newton Hareket Yasaları
Sürtünme Kuvveti
Limit Hız
Çembersel Hareket
# Elektrik ve Manyetizma
Elektriksel Kuvvet ve Elektriksel Alan
Manyetik Alan ve Manyetik Kuvvet
İndüksiyon Akımı
Transformatörler
# Optik
Işık Şiddeti, Işık Akısı ve Aydınlanma
Düzlem Aynalar
Küresel Aynalar
Kırılma ve Görünür Derinlik
Fiber Optik
Prizmalar
Mercekler
""", "fizik-dersi", alan=(SAY,), hours="54, 48, 36 saat"),
    _c("Kimya", """
# Etkileşim
Tepkimelerde Enerji Değişimi
Maddelerin Enerji Kaynağı Olma Potansiyeli
Bağ Enerjileriyle Tepkime Entalpisi
Standart Oluşum Entalpileriyle Tepkime Entalpisi
Tepkimelerin Gerçekleşme Şartları
Ortalama Tepkime Hızı
Tepkime Hızına Etki Eden Faktörler
Hız Denkleminin Deneysel Verilerle Belirlenmesi
# Çeşitlilik
Tersinir Tepkimeler ve Denge
Denge Sabiti ve Tepkime Oranı
Dengeyi Etkileyen Faktörler
Suyun Otoiyonizasyonu ve Asit-Baz Teorileri
Asit ve Bazların Kuvveti, pH Hesaplamaları
Nötralleşme ve Titrasyon
Çözünürlük Dengesi ve Çözünürlük Çarpımı (Kçç)
Çözünürlüğe Etki Eden Faktörler (Sıcaklık, Ortak İyon)
# Sürdürülebilirlik
Fermantasyonla Yeşil Hidrojen Enerjisi
Nanoteknolojik Ürünlerin Faydaları ve Zararları
Mikroplastik ve Nanoplastiklerin Etkileri
""", "kimya-dersi", alan=(SAY,), hours="48, 70, 20 saat"),
    _c("Biyoloji", """
# Tepki
Canlılarda Uyaranlara Tepki
Bitki Hormonları
Bitkilerde Tepki Mekanizmaları (Tropizma, Nasti)
Uyartıların Alınması ve Nöronlar
Sinyal İletimi ve Sinaps
Duyu Organları
İnsan Sinir Sistemi ve Refleksler
Kemik, Eklem ve Kaslar
Kas Kasılma Mekanizması
Bağışıklık ve Alerji
# Homeostazi
Homeostazi ve Geri Bildirim
Sistemler ve Homeostazi (Sinir, Endokrin, Dolaşım, Solunum, Boşaltım)
Sistemlerin Eş Güdümlü Çalışması
Homeostazi Bozuklukları (Diyabet, Kan Basıncı, Obezite)
""", "biyoloji-dersi", alan=(SAY,), hours="78, 60 saat"),
    _c("Coğrafya", """
# Coğrafyanın Doğası
Mekânsal Sorunlar Karşısında Coğrafya Bilimi
# Mekânsal Bilgi Teknolojileri
Web Tabanlı CBS Uygulamaları
# Doğal Sistemler ve Süreçler
Su Kaynakları
Türkiye'deki Su Kaynaklarının Etkileri
# Beşerî Sistemler ve Süreçler
Yerleşmelerin Mekânsal Organizasyonları
Yerleşmelerin Etki Alanları
# Ekonomik Faaliyetler ve Etkileri
Tarımsal Faaliyetler ve Gıda Güvencesi
Tarımda Sürdürülebilirlik
Stratejik ve Kritik Madenler
Enerji Kaynakları
Sanayileşmenin Mekânsal Etkileri
# Afetler ve Sürdürülebilir Çevre
Gezegen Sınırı
Küresel İklim Değişikliği
Türkiye'de Suyun Sürdürülebilir Kullanımı
# Bölgeler, Ülkeler ve Küresel Bağlantılar
Türkiye'nin Kültürel Hinterlandı
Örnek Ülkelerde Tarım, Sanayi, Madencilik ve Enerji
""", "cografya-dersi", alan=(EA, SOZ), hours="6, 12, 16, 12, 34, 22, 36 saat"),
]

# ---------------------------------------------------------------------------------------------
# 12. sınıf (2018 programları; 2026-2027'de hâlâ geçerli)
# ---------------------------------------------------------------------------------------------
G12 = [
    _c("Türk Dili ve Edebiyatı", """
# Giriş
Cumhuriyet Dönemi Edebiyatına Giriş
# Hikâye
1923-1940 Arası Hikâye
1940-1960 Arası Hikâye
1960 Sonrası Hikâye
Dünya Edebiyatında Hikâye
# Şiir
1923-1940 Arası Şiir
1940-1960 Arası Şiir
1960 Sonrası Şiir
Dünya Edebiyatında Şiir
# Roman
1923-1940 Arası Roman
1940-1960 Arası Roman
1960 Sonrası Roman
Dünya Edebiyatında Roman
# Tiyatro
Cumhuriyet Dönemi Tiyatrosu
Dünya Edebiyatında Tiyatro
# Deneme
Deneme
# Söylev (Nutuk)
Söylev (Nutuk)
"""),
    _c("T.C. İnkılap Tarihi ve Atatürkçülük", """
# XX. Yüzyıl Başlarında Osmanlı Devleti ve Dünya
Trablusgarp ve Balkan Savaşları
Birinci Dünya Savaşı
Mondros Ateşkesi, İşgaller ve Cemiyetler
# Millî Mücadele
Mustafa Kemal'in Samsun'a Çıkışı ve Kongreler
TBMM'nin Açılması
Cepheler ve Savaşlar
Mudanya Ateşkesi ve Lozan Barış Antlaşması
# Atatürkçülük ve Türk İnkılabı
Siyasi Alanda İnkılaplar
Hukuk, Eğitim ve Kültür Alanında İnkılaplar
Toplumsal Hayat ve Ekonomide Gelişmeler
Atatürk İlkeleri
# İki Savaş Arasındaki Dönemde Türkiye ve Dünya
Atatürk Dönemi Türk Dış Politikası
Dünyada Totaliter Rejimler
# II. Dünya Savaşı Sürecinde Türkiye ve Dünya
II. Dünya Savaşı ve Türkiye
# II. Dünya Savaşı Sonrasında Türkiye ve Dünya
Soğuk Savaş Dönemi
Türkiye'de Çok Partili Hayata Geçiş
# Toplumsal Devrim Çağında Dünya ve Türkiye
1960-1980 Arası Dünya ve Türkiye
# XXI. Yüzyılın Eşiğinde Türkiye ve Dünya
1980 Sonrası Türkiye ve Küreselleşme
"""),
    _c("Din Kültürü ve Ahlak Bilgisi", """
# İslam ve Bilim
İslam ve Bilim İlişkisi
Müslümanların Bilime Katkıları
# Anadolu'da İslam
Anadolu'nun İslamlaşması
Anadolu'da Dinî-Tasavvufi Oluşumlar
# İslam Düşüncesinde Tasavvufi Yorumlar
Tasavvufi Yorumlar
# Güncel Dinî Meseleler
Güncel Dinî Meseleler
# Hint ve Çin Dinleri
Hint Dinleri (Hinduizm, Budizm)
Çin Dinleri (Konfüçyüsçülük, Taoizm)
"""),
    _c("İngilizce", """
# Units
Music
Friendship
Human Rights
Coming Soon
Psychology
Favours
News Stories
Alternative Energy
Technology
Manners
"""),
    _c("Matematik", """
# Üstel ve Logaritmik Fonksiyonlar
Üstel Fonksiyon
Logaritma Fonksiyonu
Üstel ve Logaritmik Denklem ve Eşitsizlikler
# Diziler
Gerçek Sayı Dizileri
Aritmetik Dizi
Geometrik Dizi
# Trigonometri
Toplam-Fark ve İki Kat Açı Formülleri
Trigonometrik Denklemler
# Dönüşümler
Analitik Düzlemde Temel Dönüşümler
# Türev
Limit ve Süreklilik
Anlık Değişim Oranı ve Türev
Türev Alma Kuralları
Türevin Uygulamaları
# İntegral
Belirsiz İntegral
Belirli İntegral ve Uygulamaları
# Çemberin Analitik İncelemesi
Çemberin Denklemi
Doğru ile Çemberin Durumları
""", alan=(SAY, EA)),
    _c("Fizik", """
# Çembersel Hareket
Düzgün Çembersel Hareket
Dönerek Öteleme Hareketi
Açısal Momentum
Kütle Çekim ve Kepler Kanunları
# Basit Harmonik Hareket
Basit Harmonik Hareket (Yay ve Basit Sarkaç)
# Dalga Mekaniği
Dalgalarda Kırınım, Girişim ve Doppler Olayı
Elektromanyetik Dalgalar
# Atom Fiziğine Giriş ve Radyoaktivite
Atom Modelleri
Büyük Patlama ve Evrenin Oluşumu
Radyoaktivite
# Modern Fizik
Özel Görelilik
Kuantum Fiziğine Giriş
Fotoelektrik Olay
Compton Saçılması ve de Broglie Dalga Boyu
# Modern Fiziğin Teknolojideki Uygulamaları
Görüntüleme Teknolojileri
Yarı İletkenler, Süper İletkenler ve Nanoteknoloji
Lazer Işınları
""", alan=(SAY,)),
    _c("Kimya", """
# Kimya ve Elektrik
İndirgenme-Yükseltgenme Tepkimelerinde Elektrik Akımı
Elektrotlar ve Elektrokimyasal Hücreler
Elektrot Potansiyelleri
Kimyasallardan Elektrik Üretimi (Piller)
Elektroliz
Korozyon
# Karbon Kimyasına Giriş
Anorganik ve Organik Bileşikler
Basit Formül ve Molekül Formülü
Doğada Karbon
Hibritleşme ve Molekül Geometrisi
# Organik Bileşikler
Hidrokarbonlar
Fonksiyonel Gruplar
Alkoller ve Eterler
Karbonil Bileşikleri (Aldehit, Keton)
Karboksilik Asitler ve Esterler
# Enerji Kaynakları ve Bilimsel Gelişmeler
Fosil Yakıtlar
Alternatif Enerji Kaynakları
Sürdürülebilirlik
Nanoteknoloji
""", alan=(SAY,)),
    _c("Biyoloji", """
# Genden Proteine
Nükleik Asitlerin Keşfi ve Önemi
Genetik Şifre ve Protein Sentezi
# Canlılarda Enerji Dönüşümleri
Canlılık ve Enerji (ATP)
Fotosentez
Kemosentez
Hücresel Solunum ve Fermantasyon
# Bitki Biyolojisi
Bitkilerin Yapısı (Kök, Gövde, Yaprak)
Bitkilerde Madde Taşınması
Bitkilerde Eşeyli Üreme
# Canlılar ve Çevre
Canlılar ve Çevre
""", alan=(SAY,)),
    _c("Coğrafya", """
# Doğal Sistemler
Ekstrem Doğa Olayları
Küresel İklim Değişimi
# Beşerî Sistemler
Şehirleşme, Göç ve Sanayileşme
Türkiye'de Ekonomik Faaliyetler
Küresel Ticaret ve Ulaşım
Kültürel Miras ve Turizm
# Küresel Ortam: Bölgeler ve Ülkeler
Jeopolitik Konum
Ülkeler Arası Etkileşim ve Bölgesel Kalkınma
Kültür Bölgeleri
# Çevre ve Toplum
Çevre Sorunları ve Çevre Bilinci
Doğal Kaynakların Sürdürülebilir Kullanımı
Ortak Doğal ve Kültürel Mirasın Korunması
""", alan=(EA, SOZ)),
    _c("Çağdaş Türk ve Dünya Tarihi", """
# XX. Yüzyıl Başlarında Dünya
Birinci Dünya Savaşı Öncesi ve Sonrası Dünya
# İkinci Dünya Savaşı
İkinci Dünya Savaşı
# Soğuk Savaş Dönemi
Soğuk Savaş Dönemi ve Türkiye
# Yumuşama Dönemi ve Sonrası
Yumuşama Dönemi ve Sonrası
# Küreselleşen Dünya
Küreselleşen Dünya
""", alan=(SOZ,)),
]

PRESETS = {"9": G9, "10": G10, "11": G11, "12": G12}


def school_year(today=None):
    d = today or dt.date.today()
    y = d.year if d.month >= 8 else d.year - 1
    return "%d-%d" % (y, y + 1)


def courses_for(grade, alan=None):
    """Seçilen sınıf ve alanın dersleri. alan None ise hepsi (alanı olmayanlar her zaman dahil)."""
    out = []
    for c in PRESETS.get(str(grade), []):
        if c["alan"] is None or alan is None or alan in c["alan"]:
            out.append(c)
    return out


def course_name(grade, course):
    return "%s. Sınıf %s" % (grade, course["name"])


def apply_preset(db, grade, names=None, alan=None, term=None):
    """Dersleri ve konuları ekler; olan ders/konu tekrar eklenmez. (eklenen ders, eklenen konu) döndürür."""
    term = term if term is not None else school_year()
    added_c = added_t = 0
    for c in courses_for(grade, alan):
        if names is not None and c["name"] not in names:
            continue
        name = course_name(grade, c)
        existed = any(r["name"] == name and r["term"] == term for r in db.list_courses())
        cid = db.add_course(name, term)
        added_c += 0 if existed else 1
        before = len(db._all("SELECT id FROM topics WHERE course_id=?", (cid,)))
        for unit, title in parse_outline(c["outline"]):
            db.add_topic(cid, title, unit)
        added_t += len(db._all("SELECT id FROM topics WHERE course_id=?", (cid,))) - before
        if not existed:
            note = ("Hazır müfredat: %s. sınıf, %s." % (grade, "MEB Türkiye Yüzyılı Maarif Modeli programı"
                                                         if c["official"] else OLD))
            if c["hours"]:
                note += " Ünite ders saatleri: %s." % c["hours"]
            # MEB sitesinden alınan listeler kontrol edilmiş sayılır; 12. sınıf listelerini asistan doğrulayabilir
            db.set_course_meta(cid, notes=note, source=c["source"], checked=c["official"])
    return added_c, added_t
