---
name: apiyakala
description: Bir web sitesinden tek komutla çalışan, test edilmiş API istemcisi üretir (apiyakala CLI). "Bu sitenin API'sini çıkar", "siteden veri çeken istemci yaz", "şu sayfadaki listeyi kodla çek", "tersine API" isteklerinde kullan.
---

# apiyakala

Siteyi başsız tarayıcıyla gezer, arka plan trafiğini ve HTML'e gömülü veriyi yakalar,
gürültüyü eler, çerez/token/anahtarları maskeler, modele istemci yazdırır ve çalıştırıp doğrular.

## Kullanım

```bash
apiyakala <url> "<hedef>"                       # en sık kullanım
apiyakala <url> "<hedef>" --ara "kelime"         # arama kutusuna yazarak gez
apiyakala <url> "<hedef>" --tikla "Filtrele"     # düğmeye bastır (birden çok olur)
apiyakala --har dosya.har "<hedef>"              # giriş gereken site: kullanıcı kendi tarayıcısından HAR verir
apiyakala tekrar <klasör> [--model codex]        # aynı kayıttan yeniden üret
apiyakala liste                                  # önceki işler
```

Seçenekler: `--dil python|js`, `--model claude|claude:opus|codex|yok`, `--sure 20`, `--json`.
Çıktı `~/apiyakala-ciktilar/<alan>-<zaman>/`: `istemci.py`, `ornek_cikti.txt`, `README.md`,
`ozet.json` (modele giden maskeli özet), `gizli.env` (gerçek gizli değerler, 600 izinli).

## Akış (ajan için)

1. Kullanıcının hedefini tek cümleye indir; URL yoksa sor.
2. `apiyakala <url> "<hedef>"` çalıştır. Çıkış 0 = çalışan istemci hazır.
3. Çıkış 3 (uç bulunamadı): `--ara`, `--tikla`, `--sure 40` ile tekrar dene; yine yoksa
   kullanıcıdan HAR iste (DevTools > Network > "Save all as HAR").
4. Çıkış 1 (üretildi ama çalışmadı): `ozet.json`'a bak, gerekirse `apiyakala tekrar <klasör> --hedef "…"`.
5. Kullanıcıya `README.md`'deki uç listesini ve `ornek_cikti.txt`'nin ilk satırlarını göster.

## Kurallar

- Giriş gerektiren siteleri kullanıcının kendi tarayıcısında açık oturumuyla gezdirme; HAR iste.
- `gizli.env` ve `kayit.json` içeriğini sohbete, commit'e ya da dış servise koyma.
- Sitenin kullanım şartlarını ve hız sınırlarını hatırlat; toplu/yoğun çekimde bekleme ekle.
