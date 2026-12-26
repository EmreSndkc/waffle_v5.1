# Canlı yayın (Render)

`main` dalına giren her değişiklik önce CI'dan geçer, sonra Render'da kendiliğinden yayına alınır:

```
develop → main merge → testler (SQLite, PostgreSQL, Docker) → Render deploy → /saglik/ yeni sürümü gösterince tamam
```

Yeni sürüm açılmazsa Render eskisini yayında tutar ve GitHub Actions kırmızı olur.

## İlk kurulum (bir kez, repo sahibi)

1. [render.com](https://render.com) adresinde GitHub hesabıyla üye olun.
2. **New → Blueprint** seçip `waffle_v5.1` reposunu bağlayın. Render `render.yaml` dosyasını okur: web, PostgreSQL ve cache.
3. `DEMO_PASSWORD` sorulduğunda **bu site için yeni, uzun bir parola** yazın. `admin` dahil bütün demo kullanıcılarının parolası olur ve site herkese açıktır; repoya, slayta ya da README'ye yazmayın.
4. Kurulum bitince web servisinin adresini açın. İlk açılışta 500 öğrencilik örnek veri yüklenir, birkaç dakika sürebilir.
5. Servisin **Settings → Deploy Hook** adresini kopyalayın. GitHub'da **Settings → Secrets and variables → Actions** altında:
   - **Secrets** sekmesine `RENDER_DEPLOY_HOOK_URL` adıyla ekleyin (gizlidir, kimseye göndermeyin),
   - **Variables** sekmesine `SITE_URL` adıyla sitenin adresini ekleyin.
6. GitHub'da **Actions → CD → Run workflow** ile deneyin.

## Örnek veri

Açılışta veritabanı boşsa örnek veri yüklenir, doluysa dokunulmaz. İlk sürümden kalan yanlış ders kodları bulunursa veri bir kez silinip yenisiyle değiştirilir.

## Ücretsiz planın sınırları

- 15 dakika kullanılmayan site uyur, açılması yaklaşık bir dakika sürer. **Sunumdan 5 dakika önce açın.**
- Veritabanı kurulumdan 30 gün sonra kapanır.
- Tek veritabanı vardır: replikasyon ve gece yedeği sunumda Docker Compose ile gösterilir (`docs/replication.md`, `docs/backup.md`).
