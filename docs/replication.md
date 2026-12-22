# Replikasyon

Bir PostgreSQL **primary** bütün yazmaları alır; bir **okuma replikası** primary'nin WAL akışını izleyerek aynı veriyi salt okunur tutar (streaming replication, asenkron).

```
             yazma (not, matris, yönetim, giriş)
   web ───────────────────────────────▶ db-primary
    │                                       │ WAL akışı
    └──────── okuma (paneller) ─────▶ db-replica
```

## Hangi sayfa nereden okunur?

| Sayfa | Sunucu | Neden |
|---|---|---|
| Öğrenci profili, ders listesi, bölüm özeti, öğrenci listesi ve raporu | Replika | Salt okunur ve en çok açılan sayfalar |
| Not girişi, CSV yükleme, LO→PO matrisi, yönetim paneli, giriş | Primary | Yazar ya da yazılacak veriyi gösterir |

Replikadan okunacak sayfa `@read_from_replica` ile işaretlenir (`outcomes/replication.py`). İşaretsiz her sayfa primary'de kalır. Yanıttaki `X-Database` başlığı sayfanın hangi sunucudan geldiğini gösterir.

## Kendi yazdığını okuma

Replikasyon asenkron olduğu için replika kısa süre geride kalabilir. Hoca notu kaydedince primary'nin WAL konumu bir çereze yazılır. Sonraki sayfada replika bu konuma ulaşmadıysa sayfa primary'den okunur. Diğer kullanıcılar yeni notu replika yetişince görür (eventual consistency).

## Bir sunucu çökerse

| Çöken | Paneller | Not kaydı |
|---|---|---|
| Replika | Primary'den açılır; 15 saniye sonra replika yeniden denenir | Çalışır |
| Primary | Replikadan açılır | Reddedilir: "Şu an kayıt yapılamıyor", hiçbir şey yazılmaz |
| Redis | Ortalamalar veritabanından hesaplanır | Çalışır |
| İkisi birden | 503 sayfası | 503 sayfası |

## Sunumda gösterme

```bash
docker compose up --build --wait
docker compose exec web python manage.py seed_demo --password demo-parola-2026
docker compose exec web python manage.py replication_status
```

1. `baskan` ile girip bölüm özetini açın. Tarayıcının Ağ (Network) sekmesinde `X-Database: replica` görünür.
2. Primary'yi durdurun: `docker compose stop db-primary`
3. Sayfayı yenileyin: hâlâ açılıyor. `hoca.yazilim` ile not kaydetmeyi deneyin: "Şu an kayıt yapılamıyor". Bu adım için hocanın not sayfasını primary'yi durdurmadan önce açık bırakın.
4. Primary'yi başlatın: `docker compose start db-primary`. Kayıt yeniden çalışır.

Bütün senaryoları otomatik denemek için: `python3 ops/replication_test.py`. CI aynı betiği her push'ta çalıştırır.

## Primary geri gelmeyecekse: devralma

Devralma otomatik değildir. Kısa bir ağ sorununda iki sunucunun birden yazma kabul etmesi (split brain), birkaç dakikalık kesintiden daha büyük zarar verir; kararı insan verir.

```bash
docker compose stop db-primary                     # eski primary'nin kapalı olduğundan emin olun
docker compose exec db-replica psql -U waffle -d waffle -c "SELECT pg_promote()"
PRIMARY=db-replica REPLICA= docker compose up -d --no-deps --wait web
```

Asenkron replikasyonda primary'nin çökmeden hemen önce commit ettiği ama replikaya ulaşmamış son kayıtlar kaybolabilir. Eski primary doğrudan yeniden açılmamalıdır; verisi silinip yeni primary'nin replikası olarak kurulur.
