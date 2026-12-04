# Kamera Nəzarət Sistemi — İstifadə təlimatı

Bu proqram kameranızdan gələn görüntüdə **insanları, maşınları, heyvanları** və s. real vaxtda tanıyır,
onları idarə panelində çərçivə ilə göstərir, hadisələri yadda saxlayır və qaydalarınıza uyğun olaraq
**şəkil çəkir, video yazır, Telegram-a mesaj göndərir və ya səs siqnalı verir**.

Hər şey sizin kompüterinizdə işləyir — görüntülər heç bir xarici serverə göndərilmir
(yalnız Telegram-ı özünüz aktiv etsəniz, xəbərdarlıq şəkli Telegram-a gedir).

---

## Mündəricat
1. [Nə lazımdır](#1-nə-lazımdır)
2. [Quraşdırma (Windows)](#2-quraşdırma-windows)
3. [İlk işə salma](#3-ilk-işə-salma)
4. [İdarə paneli](#4-idarə-paneli)
5. [Zonalar əlavə etmək](#5-zonalar-əlavə-etmək)
6. [Qaydalar](#6-qaydalar)
7. [Telegram botunu qurmaq](#7-telegram-botunu-qurmaq)
8. [Telefondan baxmaq](#8-telefondan-baxmaq-eyni-wi-fi)
9. [Sonradan IP (küçə) kamerası əlavə etmək](#9-sonradan-ip-küçə-kamerası-əlavə-etmək)
10. [Küçə üçün kamera alarkən nəyə baxmalı](#10-küçə-üçün-kamera-alarkən-nəyə-baxmalı)
11. [Sürət və performans](#11-sürət-və-performans)
12. [Problemlər və həlləri](#12-problemlər-və-həlləri)
13. [Məxfilik və qanun](#13-məxfilik-və-qanun)
14. [Proqramçılar üçün](#14-proqramçılar-üçün)

---

## 1. Nə lazımdır

- Windows 10 və ya 11 olan noutbuk/kompüter (Linux və macOS-da da işləyir)
- Daxili və ya USB veb-kamera (markası fərq etmir)
- **Python 3.11 və ya daha yeni** (tövsiyə: 3.12)
- İlk quraşdırma üçün internet (təxminən 1–2 GB paket yüklənəcək). Sonra internet lazım deyil
  (Telegram istisna).
- Ekran kartı (GPU) **lazım deyil** — adi prosessorda işləyir.

## 2. Quraşdırma (Windows)

### Addım 1 — Python-u quraşdırın
1. https://www.python.org/downloads/ saytına girin və **Download Python 3.12** düyməsini basın.
2. Yüklənmiş faylı açın.
3. **Çox vacib:** ilk pəncərənin aşağısında **"Add python.exe to PATH"** qutusunu işarələyin.
4. **Install Now** basın və sonuna qədər gözləyin.

### Addım 2 — Proqramı kompüterə köçürün
- GitHub səhifəsində yaşıl **Code → Download ZIP** düyməsini basın, ZIP-i açın
  (məsələn `C:\Kamera` qovluğuna). *və ya*
- Git varsa: `git clone <repo ünvanı> C:\Kamera`

> Qovluq yolunda boşluq və ya Azərbaycan hərfləri olmasa daha yaxşıdır (məs. `C:\Kamera`).

### Addım 3 — `run.bat` faylını iki dəfə klikləyin
İlk dəfə:
- `.venv` adlı ayrıca mühit yaradılır,
- lazımi paketlər yüklənir (**5–15 dəqiqə** çəkə bilər, pəncərəni bağlamayın),
- `.env` faylı yaradılır,
- tanıma modeli (`yolo11n.pt`, ~6 MB) avtomatik yüklənir,
- brauzerdə **http://localhost:8000** açılır.

Növbəti dəfələr `run.bat` bir neçə saniyəyə açılır.

**Dayandırmaq:** qara pəncərədə `Ctrl + C` basın və ya pəncərəni bağlayın.

> Windows "Windows protected your PC" desə: **More info → Run anyway**.
> Firewall (təhlükəsizlik divarı) icazə istəsə: **Private networks** seçib **Allow** basın.

## 3. İlk işə salma

Panel açılanda yuxarıda yaşıl **"Qoşulub"** yazısı və canlı görüntü görünməlidir.
Kameranın qarşısına keçin — üzərinizdə **"insan 92% #1"** kimi çərçivə görünəcək.

Görüntü yoxdursa:
1. Kameranı istifadə edən başqa proqramları bağlayın (Zoom, Teams, Skype, Kamera tətbiqi).
2. Windows **Settings → Privacy & security → Camera** bölməsində
   **"Let desktop apps access your camera"** aktiv olsun.
3. Bir neçə kameranız varsa, `config.yaml`-da `source: 0` əvəzinə `source: 1` yazın.
4. Yenə alınmırsa, `config.yaml`-da `webcam_backend: msmf` yazıb yenidən başladın.

Kamera olmadan sınamaq üçün: `config.yaml`-da `source: mock` (süni görüntü) və ya
`source: tests/assets/sample.mp4` (test videosu; əvvəlcə `.venv\Scripts\python tests\assets\make_sample.py`
əmri ilə yaradın).

## 4. İdarə paneli

Ünvan: **http://localhost:8000**

| Bölmə | Nə var |
|---|---|
| **Canlı** | Canlı görüntü (çərçivələr, adlar, faiz, izləmə nömrəsi, zonalar), hazırda kadrda olanların sayı, bu günün statistikası, son hadisələr |
| **Hadisələr** | Bütün hadisələr (ən yenisi yuxarıda): kiçik şəkil, vaxt, sinif, zona, qayda. Sinif, tarix və növə görə filtr. Şəkil/video linkinə klikləyin |
| **Qalereya** | Çəkilmiş şəkillər və videolar; baxmaq, yükləmək, silmək |
| **Zonalar** | Zona redaktoru (aşağıda) |
| **Ayarlar** | Video mənbəyi, model, əminlik həddi, FPS, izlənən siniflər, qaydalar (YAML), bildiriş testləri |

Yuxarıdakı status sətri: bağlantı vəziyyəti, FPS (saniyədə analiz olunan kadr), model və mənbə.

**"Hadisə"** nədir? Maraqlı sinifdən (insan, maşın...) **yeni bir obyekt** kadra girəndə bir dəfə qeyd olunur —
hər kadrda yox. Proqram hər obyektə nömrə verir (#5) və onu izləyir.

Bütün məlumatlar `data\` qovluğundadır: `events.db` (hadisələr), `snapshots\` (şəkillər),
`clips\` (videolar), `app.log` (jurnal). 30 gündən köhnələr avtomatik silinir (`retention_days`).

## 5. Zonalar əlavə etmək

Zona — kadrın müəyyən hissəsidir (məs. **darvaza**, **həyət**). Qaydalar yalnız zonada olan obyektlərə
tətbiq oluna bilər.

1. **Zonalar** bölməsini açın — kameradan son kadr donmuş şəkildə görünür
   (**🔄 Kadrı yenilə** ilə təzələyin).
2. Şəkil üzərində zonanın künclərinə ardıcıl klikləyin (ən azı 3 nöqtə). Səhv olsa
   **↶ Son nöqtəni sil** və ya **✕ Təmizlə**.
3. **Zona adı** yazın (məs. `darvaza`) və rəng seçin.
4. **💾 Zonanı yadda saxla** — zona dərhal canlı görüntüdə yarımşəffaf rəngdə görünür.

Obyekt **"zonadadır"** — əgər onun çərçivəsinin **aşağı-orta nöqtəsi** (ayaqların/təkərlərin yeri)
zonanın içindədirsə. Ona görə zonanı yerin üzərində (darvazanın qarşısındakı sahə) çəkin.

Redaktə: siyahıda ✎ basın, nöqtələri dəyişin, eyni adla yadda saxlayın. Qaydada istifadə olunan zona
silinə bilməz — əvvəlcə qaydanı dəyişin.

## 6. Qaydalar

Qaydalar **Ayarlar → Qaydalar (YAML)** bölməsində (və ya `config.yaml`-da) yazılır.
Nümunə:

```yaml
- name: gecə insan darvazada
  classes: [person]        # hansı siniflər (boş = hamısı)
  zone: darvaza            # istəyə görə
  time: "22:00-06:00"      # istəyə görə; gecə yarısını keçə bilər
  min_seconds: 2           # obyekt ən azı 2 saniyə qalmalıdır
  cooldown: 60             # qayda işlədikdən sonra 60 san. susur
  actions: [snapshot, clip, telegram, sound]

- name: maşın həyətdə
  classes: [car, truck]
  zone: həyət
  actions: [snapshot, {webhook: {url: "http://192.168.1.50/relay/on"}}]
```

Siniflərin adı ingiliscə yazılır: `person` (insan), `car` (maşın), `truck` (yük maşını), `bus` (avtobus),
`motorcycle` (motosiklet), `bicycle` (velosiped), `dog` (it), `cat` (pişik), `bird` (quş).
Başqa sinifləri (məs. `horse`, `backpack`) əvvəlcə **Ayarlar → İzlənən siniflər**-də aktiv edin.

Əməliyyatlar (actions):

| Ad | Nə edir |
|---|---|
| `snapshot` | Çərçivəli şəkli `data\snapshots\` qovluğuna yazır |
| `clip` | ~10 saniyəlik video: hadisədən **5 san. əvvəl + 5 san. sonra** → `data\clips\` |
| `telegram` | Şəkli və izahı Telegram-a göndərir (bölmə 7) |
| `sound` | Kompüterdə səs siqnalı |
| `webhook` | Başqa cihaza (ağıllı rele, lampa, Home Assistant) JSON göndərir |
| `log` | Həmişə aktivdir — hadisəni bazaya yazır |

**✔ Yoxla** düyməsi səhvləri göstərir (məs. olmayan zona, səhv vaxt formatı). **💾 Yadda saxla** dərhal tətbiq edir.

## 7. Telegram botunu qurmaq

1. Telegram-da **@BotFather**-i tapın, **/newbot** yazın.
2. Bota ad verin (məs. `Ev Kamerası`), sonra sonu `bot` ilə bitən istifadəçi adı (məs. `ev_kamera_123_bot`).
3. BotFather sizə **token** verəcək, belə görünür: `7123456789:AAH...xyz`. Onu heç kimə göstərməyin.
4. Yeni botunuzu açın və ona **/start** (və ya istənilən mesaj) yazın.
5. Brauzerdə bu ünvanı açın (TOKEN yerinə öz tokeninizi yazın):
   `https://api.telegram.org/botTOKEN/getUpdates`
   Cavabda `"chat":{"id":123456789` hissəsini tapın — bu rəqəm sizin **chat_id**-dir.
   (Qrupa göndərmək üçün botu qrupa əlavə edin, qrupda mesaj yazın; qrup id-si mənfi olur, məs. `-1001234...`.)
6. Proqram qovluğundakı **`.env`** faylını Notepad ilə açın və doldurun:
   ```
   TELEGRAM_BOT_TOKEN=7123456789:AAH...xyz
   TELEGRAM_CHAT_ID=123456789
   ```
7. Proqramı yenidən başladın, **Ayarlar → Telegram test** düyməsini basın — telefonunuza şəkil gəlməlidir.
8. Qaydanın `actions` siyahısına `telegram` əlavə edin.

Token yazılmayıbsa, `telegram` əməliyyatı sadəcə ötürülür (jurnalda xəbərdarlıq yazılır), proqram dayanmır.

## 8. Telefondan baxmaq (eyni Wi-Fi)

1. `.env` faylında şifrə təyin edin:
   ```
   DASHBOARD_USER=admin
   DASHBOARD_PASSWORD=öz-güclü-şifrəniz
   ```
2. `config.yaml`-da `server:` bölməsində `lan_access: true` yazın.
3. Proqramı yenidən başladın. Qara pəncərədə belə sətir görünəcək:
   `From your phone (same Wi-Fi): http://192.168.1.25:8000`
   (və ya `cmd`-də `ipconfig` yazıb **IPv4 Address**-ə baxın).
4. Windows Firewall icazə istəsə — **Private networks → Allow**.
5. Telefonda həmin ünvanı açın, istifadəçi adı və şifrəni yazın.

> Bu yalnız evdəki şəbəkə üçündür. Paneli routerdə port açaraq **internetə çıxarmayın** — şifrə şifrələnmədən
> göndərilir. Evdən kənardan baxmaq lazımdırsa, Telegram bildirişlərindən və ya VPN-dən (məs. Tailscale) istifadə edin.

Kompüter yuxuya getməsin: **Settings → System → Power → Screen and sleep → Never** (şəbəkəyə qoşulu olanda).
Windows açılanda avtomatik başlasın: `Win + R` → `shell:startup` → açılan qovluğa `run.bat`-ın **qısayolunu** (shortcut) qoyun.

## 9. Sonradan IP (küçə) kamerası əlavə etmək

Kod dəyişmir — `config.yaml`-da **yalnız bir sətri** dəyişirsiniz:

```yaml
source: rtsp://admin:ŞİFRƏ@192.168.1.64:554/Streaming/Channels/102
```

(və ya panelin **Ayarlar → Video mənbəyi** sahəsində). Kameranın IP ünvanını routerin
"bağlı cihazlar" siyahısından və ya kameranın tətbiqindən tapın.

Məşhur markalar üçün RTSP ünvanları (`102`/`sub` = kiçik keyfiyyətli "substream" — prosessor üçün daha yüngül, tövsiyə olunur):

| Marka | Ünvan |
|---|---|
| Hikvision / HiLook | `rtsp://admin:ŞİFRƏ@IP:554/Streaming/Channels/102` (`101` = əsas axın) |
| Dahua / Imou | `rtsp://admin:ŞİFRƏ@IP:554/cam/realmonitor?channel=1&subtype=1` |
| Reolink | `rtsp://admin:ŞİFRƏ@IP:554/h264Preview_01_sub` |
| TP-Link Tapo | `rtsp://İSTİFADƏÇİ:ŞİFRƏ@IP:554/stream2` (tətbiqdə **Advanced → Camera Account** yaradın) |
| EZVIZ | `rtsp://admin:DOĞRULAMA_KODU@IP:554/h264/ch1/sub/av_stream` |
| Digər | Kameranın təlimatında "RTSP URL" axtarın və ya ONVIF Device Manager proqramı ilə tapın |

Məsləhət: ünvanı əvvəlcə **VLC** proqramında yoxlayın (**Media → Open Network Stream**). VLC-də görünürsə,
burada da işləyəcək. Şifrədə `@`, `:` və ya `/` varsa, onları `%40`, `%3A`, `%2F` kimi yazın.

Bağlantı kəsilsə proqram özü yenidən qoşulur (1, 2, 4 … 30 saniyə fasilə ilə) və bu, jurnala yazılır.

## 10. Küçə üçün kamera alarkən nəyə baxmalı

| Xüsusiyyət | Nə tələb edin | Niyə |
|---|---|---|
| **RTSP / ONVIF dəstəyi** | Mütləq! Spesifikasiyada "RTSP" və ya "ONVIF" yazılmalıdır | Proqram kameraya məhz RTSP ilə qoşulur. Yalnız "bulud tətbiqi" ilə işləyən kameralar (bəzi Ring, Arlo, Blink, bəzi Xiaomi modelləri) **uyğun deyil** |
| **Suya/toza davamlılıq** | **IP66** və ya **IP67** | Yağış, qar, toz |
| **Gecə görmə (IR)** | İnfraqırmızı işıq, ən azı **20–30 m** | Qaranlıqda görüntü (ağ-qara). "ColorVu/Full-color" modelləri gecə rəngli göstərir, amma işıq yandırır |
| **Ayırdetmə** | **2–4 MP** (1080p–2K) kifayətdir | Daha yüksək = daha ağır, faydası az (proqram onsuz da kiçildir) |
| **Obyektiv** | 2.8 mm = geniş həyət; 4 mm = darvaza/uzaq | Bucaq və məsafə |
| **Qidalanma** | **PoE** (bir kabeldən həm internet, həm elektrik) — ən etibarlısı. Wi-Fi model alırsınızsa, siqnal güclü olmalıdır | Wi-Fi küçədə tez-tez kəsilir |
| **Kodek** | H.264 (H.265 də olar) | Uyğunluq |
| **Temperatur** | −30 °C … +60 °C | Qış/yay |

Əlavə lazım ola bilər: **PoE switch** və ya **PoE injector**, küçə üçün **CAT6 kabel**, montaj qutusu.
Etibarlı və RTSP dəstəkləyən markalar: Hikvision, Dahua, Reolink, TP-Link Tapo/VIGI, Uniview, EZVIZ (əksər modellər).
Almadan əvvəl satıcıdan soruşun: **"RTSP ilə kompüterə qoşmaq olur?"**

## 11. Sürət və performans

- Standart ayarlar (`yolo11n.pt`, `fps_limit: 10`, `frame_width: 960`) adi noutbukda rahat işləyir.
- Kompüter yavaşıyırsa: `fps_limit: 5`, `frame_width: 640`, `imgsz: 480`.
- Daha dəqiq tanıma lazımdırsa (güclü kompüter): `model: yolo11s.pt`.
- **NVIDIA ekran kartı** varsa: `device: auto` onu özü istifadə edir, amma əvvəlcə CUDA versiyalı PyTorch qurmaq lazımdır
  (standart quraşdırma yalnız prosessor üçündür). https://pytorch.org/get-started/locally/ saytında
  **Stable → Windows → Pip → Python → CUDA** seçin, göstərilən əmrin əvvəlinə `.venv\Scripts\` və sonuna
  `--force-reinstall` əlavə edib proqram qovluğunda işlədin, məs.:
  `.venv\Scripts\pip3 install torch torchvision --index-url https://download.pytorch.org/whl/cuXXX --force-reinstall`
  Status sətrində `cuda:0` görünməlidir.
- Uzaqdakı kiçik obyektlər pis tanınırsa `confidence`-i azaldın (məs. 0.35), səhv tanımalar çoxdursa artırın (0.6).

## 12. Problemlər və həlləri

| Problem | Həll |
|---|---|
| `run.bat` "Python tapilmadi" deyir | Python-u yenidən quraşdırın, **Add python.exe to PATH** işarələyin, kompüteri yenidən başladın |
| Paketlər quraşdırılarkən xəta | İnterneti yoxlayın, `run.bat`-ı yenidən açın. Davam edərsə `.venv` qovluğunu silib yenidən açın |
| "Bağlantı yoxdur" | Bölmə 3-ə baxın; IP kamerada ünvanı VLC-də yoxlayın |
| "Model yüklənmədi" | İlk açılışda internet lazımdır (model yüklənir). Və ya `yolo11n.pt` faylını əl ilə proqram qovluğuna qoyun |
| Görüntü gecikir / FPS aşağıdır | Bölmə 11 |
| Telegram gəlmir | Token/chat_id-ni yoxlayın, bota /start yazın, **Telegram test**; `data\app.log`-a baxın |
| Telefondan açılmır | `lan_access: true`, Firewall icazəsi, telefon eyni Wi-Fi-dadır? |
| `config.yaml`-ı səhv redaktə etdim | Proqram başlayanda səhvi göstərir. `config.example.yaml`-dan nümunəyə baxın və ya ondan kopyalayın |

Bütün jurnal `data\app.log` faylındadır.

## 13. Məxfilik və qanun

> **Vacib:** Küçə kamerasını **yalnız öz ərazinizə** (həyətiniz, darvazanız, maşınınız) yönəldin.
> Qonşuların həyətini, pəncərələrini, şəxsi sahələrini çəkməyin. Ümumi yol və səki mümkün qədər az görünsün.
> Kamera olduğunu bildirən lövhə asmaq yaxşı təcrübədir. Yazıları başqaları ilə paylaşmazdan əvvəl düşünün —
> başqa insanların görüntüsü onların şəxsi məlumatıdır. Azərbaycan Respublikasının "Fərdi məlumatlar haqqında"
> qanununa əməl edin.

Proqram görüntüləri yalnız sizin kompüterinizdə saxlayır; `retention_days` müddətindən köhnə yazıları özü silir.

## 14. Proqramçılar üçün

```bash
# Linux/macOS
./run.sh                      # və ya: python -m app --source mock --no-browser
pip install -r requirements-dev.txt
python -m pytest              # bütün testlər (kamera lazım deyil)
```

- Arxitektura və qərarlar: `docs/DECISIONS.md`; tələblər: `docs/SPEC.md`
- Yeni əməliyyat əlavə etmək: `app/actions/` qovluğunda `Action` sinfindən törəyən sinif yazın,
  `@register` ilə qeyd edin, `app/actions/__init__.py`-da import edin və adını `app/config.py`-dakı `KNOWN_ACTIONS`-a əlavə edin.
- API sənədləri: http://localhost:8000/api/docs
- Komanda sətri: `python -m app --source 1`, `--config başqa.yaml`, `--port 8001`, `--no-browser`
