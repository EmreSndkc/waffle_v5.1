# Sistem mimarisi

![Sistem mimarisi](architecture.png)

`architecture.svg`, `python docs/diagrams/_gen_architecture.py` ile üretilir.

| Bileşen | Görevi | Ayar | Tanımlı değilse |
|---|---|---|---|
| Django (gunicorn, WhiteNoise) | Yetki kontrolü, not girişi, PO hesabı, sayfalar | `config/settings.py` | |
| PostgreSQL primary | Bütün yazmalar; notlar, PO snapshot'ları, ders × PO özeti | `POSTGRES_*` ya da `DATABASE_URL` | SQLite |
| PostgreSQL replika | Panellerin okunduğu kopya; primary kapalıyken panelleri açık tutar | `POSTGRES_REPLICA_*` | Her şey primary'den okunur |
| Redis | Bölüm ortalamaları, en çok 60 saniye | `REDIS_URL` | Süreç içi bellek |
| Gece yedeği | 03:00'te replikadan `pg_dump`, son 7 gün | `docker-compose.yml` | Yedek alınmaz |
| GitHub Actions, Render | Test ve canlı yayın | `.github/workflows/`, `render.yaml` | |

Ayrıntılar: [replikasyon](../replication.md), [yedek](../backup.md), [canlı yayın](../deploy.md).
