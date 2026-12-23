# Yedekleme

Replika yedek değildir: yanlışlıkla silinen bir not replikadan da aynı anda silinir. Bu yüzden `backup` servisi her gece 03:00'te ayrı bir yedek dosyası alır.

- Yedekler proje klasöründeki `backups/` dizinindedir: `waffle-2026-12-23.dump`. `docker compose down -v` onları silmez.
- Son 7 gün saklanır. Yedek alınamazsa eskiler silinmez ve 10 dakikada bir yeniden denenir.
- Yedek replikadan alınır, not girişi yavaşlamaz.
- `docker compose ps` çıktısında `backup` servisinin "healthy" olması, son 25 saatte yedek alındığını gösterir.

**`backups/` öğrenci notlarını içerir; paylaşmayın.** Git'e girmesin diye `.gitignore` dosyasındadır.

```bash
docker compose exec backup /ops/backup.sh once   # beklemeden yedek al (o günkünün yerine geçer)
docker compose logs backup                       # son yedekler ve hatalar
```

## Geri yükleme

Yedek her zaman yeni bir veritabanına yüklenir. Önce kontrol edersiniz, sonra adları değiştirirsiniz; yanlış dosya seçmek çalışan veriyi bozmaz.

```bash
docker compose exec backup /ops/restore.sh waffle-2026-12-23.dump waffle_geri
docker compose stop web
docker compose exec db-primary psql -U waffle -d postgres \
  -c "ALTER DATABASE waffle RENAME TO waffle_bozuk" -c "ALTER DATABASE waffle_geri RENAME TO waffle"
docker compose up --wait web
```

Yedekten sonra girilen notlar geri gelmez: en kötü durumda son bir günün notları yeniden girilir. `waffle_bozuk` hemen silinmez, eksik notlara oradan bakılabilir.

Bu adımların tamamını deneyen betik: `ops/backup_test.sh`. CI her push'ta çalıştırır.
