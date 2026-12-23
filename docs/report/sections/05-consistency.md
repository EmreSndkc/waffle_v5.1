## 5 Consistency

Kural tektir: PO snapshot'ı her zaman notlardan hesaplanan değere eşittir.

### Transaction'lar nerede kullanılır?

| İşlem | Transaction'ın garantisi |
|---|---|
| Not tablosu ve CSV yükleme (`apply_grade_changes`) | Bütün notlar ya birlikte yazılır ya hiç yazılmaz; PO puanları aynı transaction'da güncellenir |
| LO→PO matrisi (`save_lo_po_weights`) | Bütün ağırlıklar ve etkilenen öğrenciler birlikte güncellenir |
| Her HTTP isteği (`ATOMIC_REQUESTS`) | İstek yarıda hata verirse yazdığı her şey geri alınır |
| Panel sayfaları (`read_from_replica`) | Sayfanın bütün sorguları tek transaction'dadır |

### İzolasyon seviyeleri

`config/settings.py` içinde açıkça yazılıdır:

| Sunucu | Seviye | Neden |
|---|---|---|
| Primary | READ COMMITTED | Yazmalar kısa; çakışma riski satır kilidiyle çözülür |
| Replika | REPEATABLE READ | Rapordaki ortalama, sayı ve liste veritabanının aynı anını gösterir |

SERIALIZABLE seçilmedi: çakışan işlemler hata alıp yeniden denenmek zorunda kalırdı. Burada çakışma tek bir yerde olur (aynı öğrencinin iki notu) ve kilit bunu hatasız çözer.

### Lost update'i önleme

İki hoca aynı öğrencinin farklı notlarını aynı anda kaydederse, READ COMMITTED'da iki hesaplama birbirinin notunu görmeyebilir. Hesaplama bu yüzden önce öğrenci satırını kilitler:

```python
locked = User.objects.select_for_update().filter(pk=student.pk).first()
```

İkinci işlem birincinin commit'ini bekler, sonra iki notu da görür. Toplu işlemlerde notlar ve öğrenciler sabit sırada kilitlenir; böylece iki yükleme birbirini kilitlemez (deadlock).

`ConcurrentGradeTests` bunu iki gerçek PostgreSQL bağlantısıyla dener: ikinci kaydın beklediğini ve sonucun iki notu da içerdiğini doğrular.

CSV önizlemesinde farklı bir yöntem kullanılır. Hoca önizlemeye dakikalarca bakabilir; o süre boyunca satır kilitlemek diğer kayıtları bekletirdi. Bunun yerine önizlemede görülen eski notlar onayla birlikte gelir ve yazmadan hemen önce, satır kilitliyken karşılaştırılır. Biri bile değişmişse hiçbir not yazılmaz (optimistic concurrency control).

### Replika ve kendi yazdığını okuma

Replika asenkrondur, yani diğer kullanıcılar yeni notu kısa bir gecikmeyle görebilir (eventual consistency). Notu giren kişi için bu kabul edilmez: kayıttan sonra primary'nin WAL konumu bir çereze yazılır, replika o konuma yetişmediyse sayfa primary'den okunur.

```sql
SELECT pg_last_wal_replay_lsn() >= '0/32498C0'::pg_lsn
```

Oturum da veritabanında olduğu için aynı kural, yeni giriş yapan kullanıcının replikada "giriş yapmamış" görünmesini önler.

### Veritabanı kısıtları

Uygulamayı atlayan yazmalar da kurallara uyar: unique kısıtlar aynı değerlendirmeden iki notu, `CHECK` kısıtları 0–100 dışı notu ve 1–5 dışı ağırlığı reddeder. Notun değerlendirmenin tam puanını aşmaması iki tabloyu ilgilendirdiği için uygulama katmanında denetlenir.

Materialized view transaction'dan hemen sonra yenilenir. Yenileme başarısız olursa notlar doğru kalır; ısı haritası bir sonraki kayda ya da `refresh_summaries` komutuna kadar eski ortalamayı gösterir.
