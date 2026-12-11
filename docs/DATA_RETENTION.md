# Kuruluş verisi saklama, koruma ve arşiv

XTI 0.197.0 / P08+P12+P04+P11, eski birleşik izleme, normalize telemetri, CTI
analiz ve pasif dark-web kaynak kanıtlarının JSON gövdelerini kuruluş
politikasıyla kayıpsız sıkıştırır. Kayıt kimliği, hash, zaman, alarm, sürüm,
insan kararı ve vaka bağı silinmez. Arşivlenmiş kanıt normal `monitoring.*`,
`telemetry.*`, `cti.run.show`/rapor ve `source.record.show` okumalarında aynı
sonuçla açılır.

Bu paket genel bir “bütün tabloları süre dolunca sil” özelliği değildir.
Açıkça yönetilen aileler `unified_monitoring_runs`, `telemetry_records`,
`cti_analysis_runs` ve `darkweb_source_records` gövdeleridir. Bilinmeyen bir
aile kapalı biçimde reddedilir. Eski `journals.*` belge arşivi kendi mevcut
yaşam döngüsünü korur.

## Güvenli başlangıç

Mevcut veri alanını önce güncel şema 103'e yükselt:

```sh
./xti migrate
./xti retention capabilities
./xti retention catalog
```

`migrate`, eski veri alanını değiştirmeden önce kurtarma yedeği üretir. P12
saklama modeli şema98→99 geçişinde mevcut P08 politika, hold, arşiv ve audit
kimliklerini korur; P11 şema99→100 geçişi bu verileri değiştirmeden yalnız
dark-web kaynak tablolarını, P06 abuse iletişim uzantısı şema100→101 geçişi
ise yeni iletişim tablolarını boş başlatır. P08 CTI ailesi şema101→102
geçişinde yalnız retention hold/arşiv aile CHECK bağını genişletir; mevcut
politika, hold, arşiv, audit ve sequence değerleri korunur. P08 dark-web
kaynak ailesi şema102→103 geçişinde aynı tabloları yalnız dört aileyi kabul
edecek biçimde genişletir; mevcut satırlar korunur.
Politika oluşturmak için kuruluş UUID'si gerekir:

```sh
./xti retention policy-add \
  --name "90 günlük izleme gövdesi" \
  --organization ORGANIZATION_UUID \
  --family unified_monitoring_runs \
  --family telemetry_records \
  --family cti_analysis_runs \
  --family darkweb_source_records \
  --archive-after-days 90 \
  --batch-limit 100 \
  --purpose "Güvenlik izleme kanıtı" \
  --retention-basis "Kuruluşça onaylanan saklama politikası" \
  --actor privacy-operator \
  --reason "Onaylanan yaşam döngüsü politikası" \
  --idempotency-key retention-policy-1
```

`actor` güvenilir kullanıcı kimliği değildir; motorun çağırandan aldığı
denetim değeridir. Üretimde .NET/backend bu alanı oturumdan üretmeli,
kullanıcının serbest metin olarak değiştirmesine izin vermemelidir.

## Önizleme ve uygulama

Önce yazmasız plan al:

```sh
./xti retention plan POLICY_UUID
```

Plan; veri ailesi bazında kesim zamanını, uygun/seçilen/kalan sayısını, vaka veya açık koruma
nedeniyle atlanan kayıtları, ham ve sıkıştırılmış gövde boyutunu ve SHA-256
önizleme kimliğini gösterir. Uygulama aynı politika revision'ı ve token ile
yapılır:

```sh
./xti retention apply POLICY_UUID \
  --expected-revision 1 \
  --token PLAN_SHA256 \
  --actor privacy-operator \
  --reason "Onaylanan arşiv partisi" \
  --idempotency-key retention-batch-2026-11-22-1
```

Plan ile uygulama arasında politika, uygun kayıt, gövde hash'i, koruma veya
vaka bağı değişirse işlem yazmadan durur. Her parti en fazla politikanın
`batch_limit` değeri kadar kayıt işler. Uygulama, gövde değişmeden önce tam
SQLite kurtarma yedeği alır.

## Koruma (hold)

Kuruluşun tamamını, tek izleme çalışmasını, tek telemetri kaydını, tek CTI
analiz çalışmasını veya tek dark-web kaynak kaydını saklama politikasından
koruyabilirsin:

```sh
./xti retention hold-add \
  --organization ORGANIZATION_UUID \
  --family unified_monitoring_runs \
  --record-id MONITORING_RUN_UUID \
  --kind investigation \
  --actor analyst \
  --reason "Aktif inceleme tamamlanmadı" \
  --idempotency-key hold-1

./xti retention hold-release HOLD_UUID \
  --expected-revision 1 \
  --actor analyst \
  --reason "İnceleme tamamlandı" \
  --idempotency-key hold-release-1
```

Türler `legal`, `case`, `investigation` ve `contractual`dır. `case` türünde
geçerli vaka kimliği zorunludur. Ayrıca aktif `unified_monitoring` vaka
kanıtına kaynak olan izleme çalışmaları politika planından otomatik çıkarılır.
Tek kapsam üzerinde birden fazla bağımsız hold aynı anda bulunabilir; birini
kaldırmak diğerinin korumasını kaldırmaz.
Motor bunun hukuken yeterli bir legal-hold süreci olduğunu iddia etmez.

Telemetri için aynı komutta `--family telemetry_records` ve
`--record-id TELEMETRY_RECORD_UUID` kullanılır. Aktif `telemetry` vaka kanıtı
olan kayıtlar da otomatik korunur. Sonradan değişen bir telemetri kaydı yeni
sürüm üretirse eski arşiv bozulmaz; zamanı geldiğinde yeni sıcak sürüm ayrı,
geri alınabilir bir arşiv nesli olur.

CTI analiz çalışmaları için `--family cti_analysis_runs` ve
`--record-id CTI_RUN_UUID` kullanılır. Yalnız tamamlanmış ve kesimden eski
çalışmalar plana girer; `run.show` ve firma raporu arşiv işaretçisini şeffaf
açar. Aktif `cti_analysis` vaka kanıtına bağlı adayın son çalışması ve adayın
değişiklik ürettiği çalışmalar otomatik korunur; aday, review, change ve vaka
kopyası silinmez. Paylaşımlı `content_evidence`, `brand_evidence` ve
`code_evidence` gövdeleri bu aileye dahil değildir.

Dark-web kaynak kayıtları için `--family darkweb_source_records` ve
`--record-id DARKWEB_SOURCE_RECORD_UUID` kullanılır. Yalnız `active=0` eski
kayıtlar plana girer; etkin kayıtlar, hold ve kiracı sınırı korunur.
`body_json` tek gövde olarak arşivlenir; `source.record.show` ve kaynak kaydı
okumaları aynı kanıtı döndürür. Kaynak kaydı yeniden etkinleşirse eski arşiv
geri yüklemesi yeni sıcak gövdenin üzerine yazmaz.

## Geçmiş, denetim, geri yükleme ve kurtarma

```sh
./xti retention policies --organization ORGANIZATION_UUID --limit 20
./xti retention holds --organization ORGANIZATION_UUID --active --limit 20
./xti retention runs --policy-id POLICY_UUID --limit 20
./xti retention run-show RETENTION_RUN_UUID
./xti retention audit --organization ORGANIZATION_UUID --limit 100

./xti retention restore ARCHIVE_RUN_UUID \
  --actor privacy-operator \
  --reason "Kontrollü sıcak geri yükleme" \
  --idempotency-key restore-1

./xti retention recover POLICY_UUID \
  --actor operator \
  --reason "Kesilen süreç açıkça kapatıldı" \
  --idempotency-key recover-1
```

Liste işlemleri `--after` ve `--limit` ile sıralı sayfalanır. Denetim
olayları aktör, gerekçe, kaynak kimliği, ayrıntı hash'i ve önceki olay
hash'iyle zincirlidir; zincir bozulursa okuma/yazma kapalı biçimde durur.
`recover` yarım `running` çalışmaları `interrupted` yapar; kaynak gövdesini
silmez ve işi kendiliğinden tekrar çalıştırmaz.

Geri yükleme sıkıştırılmış gövdeyi kanonik JSON/hash doğrulamasından geçirir,
önce yedek alır ve sıcak satıra koyar. Aynı tamamlanmış arşiv ikinci kez yeni
bir anahtarla boş geri yükleme oluşturamaz.

## Engine ve firma platformu

Salt-okunur engine işlemleri:

- `retention.capabilities`, `retention.catalog`
- `retention.policies`, `retention.policy.show`, `retention.plan`
- `retention.runs`, `retention.run.show`
- `retention.holds`, `retention.hold.show`, `retention.audit`

Firma platformu bunlara ek olarak şunları yazar:

- `retention.policy.add/update/disable`
- `retention.hold.add/release`
- `retention.apply`, `retention.restore`, `retention.recover`

Her platform yazması güncel `expected_workspace_id` ister. Politika ve hold
değişimleri revision, bütün mutasyonlar idempotency anahtarıyla korunur.
Başka firma veri alanındaki kimlik `not_found`, eski workspace
`scope_mismatch` olur. Kimlik doğrulama, RBAC, scheduler ve kullanıcıya
gösterilecek onay ekranı tüketici platformun sorumluluğudur.

## Depolama ve doğruluk sınırları

- Arşiv kayıpsız zlib gövdesidir; her açılışta kanonik JSON ve SHA-256
  doğrulanır. Bu hash dijital imza veya kullanıcı kimliği kanıtı değildir.
- Mantıksal izleme/telemetri/CTI çalışması, CTI adayı, dark-web kaynak kaydı,
  review, change, alarm, sürüm, vaka kanıtı ve provenance silinmez.
- Sıkıştırılmış gövde aynı SQLite veri alanındadır. Serbest SQLite sayfaları
  daha sonra yeniden kullanılabilir; dosyanın fiziksel boyutu `VACUUM`
  olmadan hemen küçülmeyebilir. P08 otomatik `VACUUM` çalıştırmaz.
- Aktif arşiv için koruyucu sınırlar 512 MiB ham ve 256 MiB sıkıştırılmış
  gövdedir; 50.000 arşiv kalemi ve 50.000 audit olayı aşıldığında otomatik
  silme yerine açık kapasite hatası oluşur.
- Bu teknik kontroller GDPR, KVKK, CCPA veya başka bir mevzuata uygunluk
  sertifikası değildir. Amaç/dayanak metni, erişim kararı, saklama süresi,
  legal hold, veri sahibi talebi ve bölgesel yerleşim kuruluşun hukuk ve
  işletim sürecinde tanımlanmalıdır.
- P08 yeni ağ isteği, dış repo, ücretli API veya Python paketi eklemez.

Mimari kararlar: [ADR0193](decisions/0193-organization-retention-and-audit.md),
[ADR0197](decisions/0197-telemetry-retention-generations.md),
[ADR0202](decisions/0202-cti-analysis-retention-family.md) ve
[ADR0203](decisions/0203-darkweb-source-retention-family.md).
Teslim/kapasite kanıtı: [P08 teslim kartı](roadmap/P08_DELIVERY.md).
