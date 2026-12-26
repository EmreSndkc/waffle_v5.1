# Waffle 5.1 — PO Yönetim Sistemi

Acıbadem Üniversitesi CSE 311 (Software) & CSE 321 (Data Systems) ortak dönem projesi.
Her öğrencinin 11 Program Outcome (PO) puanını hesaplayan Django web sistemi.

## Hesaplama

Değerlendirme notu → (yüzdelerle) Learning Outcome → (1–5 ağırlıkla) Program Outcome.
Her adımda aynı formül:

```
puan = Σ(ağırlık × puan) ÷ Σ ağırlık
```

Kabul testi (hocanın örneği): Midterm 90, Project 80 → LO1 = 86.0, LO2 = 82.9 → PO1 = 85.0, PO2 = 82.9.

## Proje yapısı

```
config/      Django projesi (settings, urls, wsgi/asgi)
outcomes/    Uygulama: modeller (models.py) ve PO hesaplama servisi (services.py)
docs/        Diyagramlar, rapor ve slaytlar
manage.py
```

## Kurulum

Gereksinim: Python 3.10+ (PostgreSQL ve Redis isteğe bağlı).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Çalıştırma

Hiçbir ayar yapmadan SQLite ile çalışır:

```bash
python manage.py check
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Uygulama: http://127.0.0.1:8000/ (giriş yapınca rolünüzün paneli açılır) · Yönetim paneli: http://127.0.0.1:8000/admin/

### PostgreSQL ile

`POSTGRES_DB` ortam değişkeni tanımlıysa PostgreSQL, değilse SQLite kullanılır.

```bash
createdb waffle
cp .env.example .env        # değerleri doldurun
set -a; source .env; set +a
python manage.py migrate
```

### Docker ile (primary + okuma replikası + Redis)

```bash
docker compose up --build --wait
docker compose exec web python manage.py seed_demo --password demo-parola-2026
```

Uygulama http://localhost:8000 adresinde açılır. Paneller replikadan okunur, yazmalar primary'ye gider; sunuculardan biri kapansa da paneller çalışır. Nasıl çalıştığı ve sunum adımları: [docs/replication.md](docs/replication.md).

Her gece 03:00'te `backups/` klasörüne yedek alınır, son 7 gün saklanır. Geri yükleme: [docs/backup.md](docs/backup.md).

### Canlı yayın

Site: https://waffle-feyd.onrender.com (ücretsiz planda 15 dakika kullanılmazsa uyur, ilk açılış bir dakika sürebilir)

`main` dalı testlerden geçince Render'da kendiliğinden yayına alınır (`.github/workflows/cd.yml`, `render.yaml`). Kurulum: [docs/deploy.md](docs/deploy.md).

### Ortam değişkenleri

| Değişken | Tanımlı değilse | Açıklama |
|---|---|---|
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | SQLite (`db.sqlite3`) | Veritabanı |
| `POSTGRES_REPLICA_HOST`, `POSTGRES_REPLICA_PORT` | Replika yok, her şey primary'den okunur | Okuma replikası |
| `DATABASE_URL` | `POSTGRES_*` değişkenleri kullanılır | PostgreSQL bağlantısı tek adres olarak |
| `DJANGO_HTTPS` | `false` | HTTPS proxy'si arkasında güvenli çerez ve yönlendirme |
| `REDIS_URL` | Süreç içi bellek cache'i | Cache |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | E-postalar konsola yazılır | SMTP |
| `MEDIA_ROOT` | `./media` | Yüklenen Excel/CSV ve syllabus PDF dosyaları |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | Geliştirme varsayılanları | Güvenlik |

## Demo verisi

```bash
python manage.py seed_demo --students 60
```

Bölümün 11 PO'sunu (resmî metinleriyle), 9 dersi, 60 rastgele öğrenciyi ve her rol için demo kullanıcı yükler. Ders kodları ve adları gerçektir; kazanımlar, ağırlıklar ve notlar örnektir. CSE 220'nin planı bilerek boştur, syllabus yüklemeyi denemek içindir. `--students` yazılmazsa yalnızca üç ders ve altı öğrenci yüklenir. Komut tekrar çalıştırılabilir; kopya kayıt üretmez.

| Rol | Kullanıcı adı | Admin paneline girer mi |
|---|---|---|
| Sistem Yöneticisi | `admin` | Evet (tam yetki) |
| Bölüm Başkanı | `baskan` | Evet (PO, ders, kayıt) |
| Öğretim Üyesi | `hoca.yazilim`, `hoca.veri`, `hoca.mat` | Evet (LO, değerlendirme, eşleme, not) |
| Öğrenci | `elif`, `can`, `zeynep`, `mert`, `selin`, `emir` | Hayır |

Parola: `outcomes/management/commands/seed_demo.py` içindeki `DEMO_PASSWORD` (ya da `--password` ile verdiğiniz değer).

`elif` hocanın örneğindeki öğrencidir (Midterm 90, Project 80): PO1 = 84.95 ≈ 85.0, PO2 = 82.86 ≈ 82.9, diğer PO'lar NULL (veri yok).

### Ölçek verisi ve bakım komutları

```bash
python manage.py seed_large --students 500   # 6 ders ve 500 öğrenci ekler (seed_demo'dan sonra)
python manage.py table_sizes                 # tablo başına satır, sütun, veri ve index boyutu (PostgreSQL)
python manage.py refresh_summaries           # ders × PO özetini elle yeniler
python manage.py refresh_summaries --rebuild # tüm PO puanlarını notlardan sıfırdan kurar
```

Ders × PO ortalamaları PostgreSQL'de materialized view'dır (`outcomes_course_po_summary`). Not kaydeden transaction commit olunca `REFRESH ... CONCURRENTLY` ile yenilenir. SQLite'ta aynı sorgu normal view olarak çalışır.

## Not girişi

Öğretim üyesi **Derslerim → Not gir** sayfasında notları tablodan ya da CSV ile girer.

CSV sütunları: `username, assessment, score`. Sayfadaki şablon, dersin öğrencileri ve değerlendirmeleriyle dolu gelir; Türkçe Excel'in kaydettiği CSV (`;` ayırıcı, `85,5`) de kabul edilir.

CSV yükleme iki adımdır: önizlemede eski ve yeni notlar yan yana görünür, hoca onaylayınca yazılır. Önizleme ile onay arasında aynı notlardan biri değişmişse hiçbir şey yazılmaz ve hoca uyarılır.

Kayıt tek transaction'dır: önce bütün girdiler doğrulanır, tek bir hata varsa hiçbir not yazılmaz ve hatalar satır numarasıyla listelenir. PO puanları etkilenen her öğrenci için bir kez yeniden hesaplanır.

## Ders planı ve syllabus

**Derslerim → Ders planı** sayfasında kazanımlar (LO), değerlendirmeler ve hangi sınavın hangi kazanımı yüzde kaç etkilediği girilir.

Elle yazmak yerine syllabus yüklenebilir: dersin [Bilgi Paketi](https://obs.acibadem.edu.tr/oibs/bologna/) sayfası tarayıcıdan PDF olarak kaydedilir ve seçilir. Sistem kazanımları, sınav yüzdelerini ve 1–5 PO katkı tablosunu okuyup sayfayı doldurur. Hoca kontrol edip kaydedene kadar veritabanına hiçbir şey yazılmaz. Türkçe ve İngilizce sayfalar okunur; taranmış (yazısı seçilemeyen) PDF okunmaz.

Plan tek transaction'da yazılır ve etkilenen her öğrencinin PO puanı bir kez yeniden hesaplanır. Notu girilmiş bir değerlendirme silinemez.

## LO→PO matrisi

**Derslerim → LO→PO matrisi** sayfasında her Learning Outcome'ın 11 PO'ya katkısı 0–5 arası seçilir (0 = katkı yok). Kaydedince dersten notu olan öğrencilerin PO puanları güncellenir.

## Bölüm başkanı ekranları

- **Bölüm özeti:** ders × PO waffle ızgarası, her PO için ortalama ve eşiğin (60) altında kalan öğrenci sayısı.
- **Öğrenciler:** ada/numaraya göre arama; bir PO seçilince eşiğin altındakiler en düşükten başlayarak listelenir.
- **Öğrenci raporu:** öğrencinin PO profili; "Yazdır veya PDF kaydet" ile A4 rapor olur.

## Testler

```bash
python manage.py test
```

GitHub Actions aynı testleri her push ve PR'da SQLite ve PostgreSQL üzerinde çalıştırır (`.github/workflows/ci.yml`).

## Git düzeni

`main` (demo edilebilir) ← `develop` ← `feature/<kısa-ad>`. Conventional commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`).

## Ekip — Waffle 5.1 fast (high)

| Üye | Sorumlu olduğu iş | Diyagram |
|---|---|---|
| EmreSndkc | İlk veri modeli, proje kurulumu, CI, canlı yayın | Sistem mimarisi |
| brkznqr | Model düzeltmeleri, kısıtlar ve index'ler, gece yedeği | Veri modeli |
| eminozkanca | Hesaplama servisi, not girişi, önizlemeli CSV yükleme | Sınıf diyagramı |
| Berkegn | Roller ve paneller, LO→PO matrisi, bölüm analizi, replikasyon | Rol akışı |

Final raporları: [CSE 311](docs/report/CSE311_Final_Report.pdf), [CSE 321](docs/report/CSE321_Final_Report.pdf). Yeniden üretmek için: `python docs/report/build_report.py`.
