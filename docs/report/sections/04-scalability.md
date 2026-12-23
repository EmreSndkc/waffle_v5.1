## 4 Scalability & Fault Tolerance

Sistem okuma ağırlıklıdır: bir not dönemde birkaç kez yazılır, PO profili ise her panel açılışında okunur. Bu yüzden pahalı hesap yazma anında yapılır, okumalar hazır sonuçtan ve replikadan gelir.

### Index'ler

Bütün index'ler B-tree'dir. Eşitlik, aralık ve sıralama sorguları için uygundur; sistemde tam metin ya da coğrafi arama yoktur.

| Tablo | Index | Hızlandırdığı sorgu |
|---|---|---|
| `StudentGrade` | unique (`student`, `assessment`) | Öğrencinin bütün notları; aynı nottan iki tane yazılmasını da engeller |
| `StudentGrade` | (`assessment`, `student`) | Dersin not tablosu |
| `StudentPOSnapshot` | unique (`student`, `program_outcome`) | Öğrencinin PO profili; upsert'in çakışma anahtarı |
| `StudentPOSnapshot` | (`program_outcome`, `score`) | "PO3'te 60'ın altındakiler, en düşükten başlayarak" |
| `Enrollment` | unique (`student`, `course`) ve (`course`, `student`) | Öğrencinin dersleri / dersin öğrencileri |
| LO ve PO eşlemeleri | İki yönde bileşik | Hesaplama ve etkilenen öğrencileri bulma |
| `User` | (`role`) | Öğrenci listesi |

### Ön hesaplama ve materialized view

- **`StudentPOSnapshot`**: her öğrencinin 11 PO puanı hazır durur; yalnızca etkilenen öğrenciler yeniden hesaplanır.
- **`outcomes_course_po_summary`**: ders × PO ortalamaları, PostgreSQL materialized view. Not kaydeden transaction commit olunca `REFRESH MATERIALIZED VIEW CONCURRENTLY` ile bir kez yenilenir; yenilenirken okunabilir.

506 öğrenci, 8 ders ve 6871 notla ölçüm (yerel PostgreSQL 16, 20 çalıştırmanın ortalaması; yenileme 5):

| İşlem | Süre |
|---|--:|
| Isı haritası sorgusu, canlı hesap | 19,51 ms |
| Aynı sonuç, materialized view'dan | 0,14 ms |
| View'ın yenilenmesi | 19,67 ms |

Bölüm ortalamaları ayrıca Redis'te en çok 60 saniye tutulur ve not değişince silinir.

### Replikasyon

Bir primary ve bir okuma replikası vardır (PostgreSQL streaming replication, asenkron). Yazmalar primary'ye, panel sayfaları replikaya gider. Bu, hem okuma yükünü böler hem de primary kapalıyken panelleri açık tutar.

Asenkron seçildi: senkron replikasyonda replika kapanınca not girişi de dururdu. Bedeli, replikanın kısa süre geride kalabilmesidir; bölüm 5 bunun nasıl ele alındığını anlatır.

### Partitioning

Kullanılmadı. En büyük tablo 6871 satır ve 0,5 MB; tek bir index bu boyutta yeterlidir, partition yalnızca karmaşıklık eklerdi. Sistem birçok bölüme ve yıla yayılırsa `StudentGrade` döneme göre bölünebilir: eski dönemler nadiren okunur.

### Hatalara dayanıklılık

| Ne bozulur? | Sistem ne yapar? |
|---|---|
| Replika çöker | Paneller primary'den açılır; replika dönünce kaçırdığı WAL'ı alır ve okumalar ona döner |
| Primary çöker | Paneller replikadan açılır; kayıt denemesi "hiçbiri kaydedilmedi" mesajıyla 503 alır |
| Primary geri gelmez | Replika `pg_promote()` ile primary olur (elle, `docs/replication.md`) |
| Redis çöker | Değerler veritabanından hesaplanır |
| Notlar yanlışlıkla silinir | Gece yedeğinden geri yüklenir (`docs/backup.md`); en çok son bir günün notu kaybolur |
| Hesaplama yarıda kalır | Transaction geri alınır; not ve snapshot birlikte eski hâlinde kalır |
| Snapshot bozulur ya da silinir | `refresh_summaries --rebuild` notlardan yeniden kurar |

Replika yedeğin yerini tutmaz: yanlışlıkla silinen kayıt replikadan da silinir. Bu yüzden her gece `pg_dump` ile ayrı yedek alınır ve son 7 gün saklanır. Yedek replikadan alındığı için primary'ye yük bindirmez.

Bu senaryolar gerçek sunucularla denenir: `ops/replication_test.py` sunucuları durdurur, `ops/backup_test.sh` bütün notları silip yedekten geri getirir. GitHub Actions ikisini de Docker Compose üzerinde her push'ta çalıştırır.

Bilinen sınır: yedekler uygulamayla aynı bilgisayardadır. Gerçek kullanımda başka bir yere de kopyalanmalıdır.
