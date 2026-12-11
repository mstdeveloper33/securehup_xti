# ADR0202 — P08 üçüncü ailesi: CTI analiz çalışmaları

**Tarih:** 9 Aralık 2026
**Durum:** Kabul edildi.

## Bağlam

P08, kuruluş kapsamlı saklama politikasını önce P07 birleşik izleme ve P12
normalize telemetri gövdelerine uyguladı. Üçüncü aile seçilirken yalnız büyük
gövde ve talep değil, doğrudan kuruluş sahipliği, vaka kanıtı bağlantısı ve
geri dönülebilir migration da arandı.

Adaylar:

- `content_evidence`: büyük `body_json` taşır, ancak aynı kanıt birden çok
  watch/company tarafından paylaşılabilir; kuruluş sahipliği doğrudan değildir.
- `brand_evidence` ve `code_evidence`: aynı paylaşımlı gövdeler sorunu vardır.
- `darkweb_source_records`: doğrudan `organization_id` ve `body_json` taşır;
  ancak P11 gerçek AIL/kaynak canlı kabulü henüz açıktır.
- `cti_analysis_runs`: profil üzerinden doğrudan kuruluş sahipliği taşır,
  `snapshot_json` ve `report_json` gövdeleri büyüktür ve P04 motoru aktiftir.

## Karar

P08'in üçüncü yönetilen ailesi `cti_analysis_runs` olur.

- Sahiplik `cti_analysis_profiles.organization_id` üzerinden doğrulanır.
- Yalnız tamamlanmış, kesim zamanından eski ve açık hold/vaka koruması olmayan
  çalışmalar plana girer. Mantıksal çalışma, hash, aday, review, change, vaka
  kanıtı ve provenance silinmez.
- `snapshot_json` ve `report_json` yedek sonrası kayıpsız sıkıştırılır.
  `run_in` ve `run_summary_in` arşiv işaretçisini şeffaf açar; bozuk bağlantı
  veya hash fail-closed durur.
- Aktif `cti_analysis` vaka kanıtı, adayın son çalışması ve adayın değişiklik
  ürettiği çalışmalar üzerinden korunur.
- Şema 101→102 yalnız `retention_holds` ve `retention_archive_items` aile
  CHECK bağını genişletir. Açık `./xti migrate` yedek alır, satır kimliklerini
  ve sequence değerlerini korur; hata halinde rollback yapar.
- Terminal, Engine ve Platform için yeni komut ailesi açılmaz; mevcut
  `retention.*` işlemleri ve `--family cti_analysis_runs` kullanılır.
- Otomatik mantıksal silme, `VACUUM`, scheduler, dış depo veya ağ isteği yoktur.

## Sonuçlar

CTI ve komşu P08 testleri; iki kiracılı 150+30 kayıt, 50'lik parti ve şeffaf
okuma/geri yükleme kapasite testi eklendi. Arşiv gövdesi mevcut 16 MiB
kayıpsız paket sınırına tabidir; daha büyük gövdeler arşivlenmez ve hata
üretmek yerine plan dışında kalır. Diğer veri aileleri kendi migration,
provenance, vaka, restore ve kapasite kabulü tamamlanmadan P08 kataloğuna
eklenmez.

## Reddedilen alternatifler

Paylaşımlı içerik/marka/kod gövdeleri, tek bir kuruluşun politikasıyla başka
kuruluşların kanıtını etkileyeceği için seçilmedi. Darkweb kaynak kayıtları
teknik olarak uygun olsa da gerçek kaynak canlı kabulü açık olduğu için bu
paketin kanıtı CTI üzerinden verildi. Bütün tabloları süreyle silen genel bir
temizlik veya otomatik `VACUUM` güvenli kabul edilmedi.

## Geri dönüş ve yeniden değerlendirme

Şema 102 geri dönüşü yalnız doğrulanmış yedekten boş alana restore ve ayrı bir
migration ile yapılır; canlı tablolar elle daraltılmaz. Yeni bir aile
eklenmesi aynı plan/hold/vaka/şeffaf okuma/restore/kapasite deseni ve yeni ADR
gerektirir. Darkweb kaynakları canlı kabul edildiğinde dördüncü aile olarak
ayrıca değerlendirilebilir.
