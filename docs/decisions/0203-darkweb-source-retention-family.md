# ADR0203 — P08 dördüncü ailesi: pasif dark-web kaynak kayıtları

**Tarih:** 10 Aralık 2026
**Durum:** Kabul edildi.

## Bağlam

P08 ikinci ve üçüncü ailelerden sonra doğrudan kuruluş sahipliği taşıyan,
büyük JSON gövdesi olan ve mevcut yaşam döngüsüne ait bir aile arandı.
`darkweb_source_records` P11 normalize kaynak geçmişinde doğrudan
`organization_id` ve `body_json` taşır. Etkin kayıtlar güncel kaynak iddiasını
temsil eder; pasif (`active=0`) kayıtlar önceki snapshot'ta görülüp sonradan
kaynaktan çıkmış tarihî kanıttır.

P11 kaynakları gerçek AIL/Lunar canlı kaynak kabulüne bağlıdır. Bu paket dış
kaynağa bağlanmaz; mevcut yerel kaynak kaydı yaşam döngüsünü test eder.

## Karar

P08'in dördüncü yönetilen ailesi `darkweb_source_records` olur.

- Sahiplik doğrudan `darkweb_source_records.organization_id` üzerinden
  doğrulanır.
- Plan yalnız `active=0` ve kesim zamanından eski kayıtları seçer. Etkin
  kayıtlar, açık hold ve kiracı sınırı arşiv dışında kalır.
- Tek `body_json` gövdesi yedek sonrası kayıpsız sıkıştırılır; arşiv kalemi
  rapor gövdesi alanını kullanır. `source_record_in` ve `source.record.show`
  işaretçiyi şeffaf açar; kanonik JSON/hash doğrulanır.
- Kaynak kaydı sonradan yeniden etkinleşirse eski arşiv geri yüklemesi yeni
  sıcak gövdenin üzerine yazmaz; restore yalnız hâlâ pasif ve işaretçili
  kayıtta çalışır.
- `source_runs`, `source_changes`, kaynak kimliği, hash, ilk/son görülme ve
  kiracı bağı silinmez.
- Şema 102→103 yalnız `retention_holds` ve `retention_archive_items` aile
  CHECK bağını genişletir. Açık `./xti migrate` yedek alır, satır kimliklerini
  ve sequence değerlerini korur; hata halinde rollback yapar.
- Yeni komut ailesi açılmaz; mevcut `retention.*` ve
  `--family darkweb_source_records` kullanılır.
- Dış kaynak, AIL, Tor, ağ isteği, otomatik mantıksal silme, `VACUUM` veya
  scheduler yoktur.

## Sonuçlar

Hedefli testler pasif arşiv/şeffaf okuma/restore, etkin kayıt ve hold
koruması, kiracı izolasyonu ve şema102→103 satır/id korumasını kapsar. İki
kiracılı 150 pasif + 30 yabancı kayıt, 50'lik üç parti kapasite testi 150 arşiv
kalemi üretirken yabancı kayıtları sıcak bırakır. Diğer veri aileleri kendi
migration, provenance, vaka/aktif kayıt, restore ve kapasite kabulü
tamamlanmadan P08 kataloğuna eklenmez.

## Reddedilen alternatifler

Etkin kayıt gövdelerini de arşivlemek güncel kaynak kanıtını sıcak yoldan
çıkaracağı için reddedildi. Paylaşımlı içerik/marka/kod gövdeleri kuruluşlar
arası sahiplik belirsizliği nedeniyle seçilmedi. Bütün dark-web tablolarını
süreyle silen genel temizlik veya otomatik `VACUUM` güvenli kabul edilmedi.
P11 gerçek kaynak canlı kabulü bu ADR'nin kapsamı dışındadır.

## Geri dönüş

Şema 103 geri dönüşü yalnız doğrulanmış yedekten boş alana restore ve ayrı bir
migration ile yapılır; canlı tablolar elle daraltılmaz. Yeni aile eklenmesi
aynı plan/hold/şeffaf okuma/restore/kapasite deseni ve yeni ADR gerektirir.
