# apiyakala

[![CI](https://github.com/crndrn16/apiyakala/actions/workflows/test.yml/badge.svg)](https://github.com/crndrn16/apiyakala/actions/workflows/test.yml)

[English](README.en.md) · MIT · Python 3.10+

<p align="center"><img src="docs/demo.gif" width="300" alt="apiyakala demo: örnek siteden tek komutla çalışan istemci"></p>

Bir web sitesinden **tek komutla çalışan API istemcisi**. Siteyi başsız tarayıcıyla gezer, arka planda
giden istekleri ve HTML'e gömülü veriyi yakalar, gürültüyü eler, gizli değerleri maskeler, istemciyi
bir modele yazdırır, **çalıştırıp doğrular**, çalışmazsa hatayı gösterip düzelttirir.

```bash
apiyakala https://test.canerduran.com/kirpi/ "ilanların başlığı, fiyatı, ili ve satıcı puanı, tüm sayfalar"
# → ~/apiyakala-ciktilar/test.canerduran.com-…/istemci.py  (çalıştı ✓, ~1,5 dk)
```

[Kirpi Pazar](https://test.canerduran.com/kirpi/), aracı denemek için hazırlanmış kurgusal bir demo sitedir:
ilanlar oturum anahtarı isteyen bir uçtan gelir. apiyakala anahtarı modele göstermeden bulur, üretilen istemci
anahtarı her çalıştırmada siteden kendisi alır.

## Gereksinimler

- **API anahtarı gerekmez.** Bilgisayarında **Claude Code** (Claude Pro/Max aboneliği) ya da **Codex CLI**
  (ChatGPT aboneliği) kurulu ve girişli olsun; kullanım aboneliğinden düşer, ayrıca token parası ödenmez.
  `--model yok` ile hiç yapay zekâ kullanmadan basit bir iskelet de üretilebilir (sayfalama ve oturum
  anahtarı gibi işleri çözmez).
- **Windows, macOS ve Linux.** Üretilen kodu çalıştırıp test etme koruması platforma göre değişir:
  - **Linux:** tam kum havuzu (bubblewrap): ev klasörü yok, ayrı ağ, tek çıkış denetleyen vekil.
  - **Windows ve macOS:** "hafif koruma", yalnız `--hafif` verirsen ya da sorulduğunda "e" dersen açılır;
    açmazsan kod üretilir ama bu bilgisayarda çalıştırılmaz. Python istemcisi önce sıkı bir izin listesinden geçer (dosya, komut,
    doğrudan bağlantı, vekili kapatma, ortam değişkeni değiştirme yasak), sonra ortamı sıfırdan kurulmuş bir
    süreçte bütün trafiği vekilden geçerek çalışır. Gizli değerler yine yalnız vekilde kalır. Kum havuzu kadar
    güçlü değildir: kod senin kullanıcı yetkinle çalışır.
  - JS istemcileri (`--dil js`) ve Codex modeli yalnız Linux'ta test edilir; Windows/macOS'ta Python ve
    `--model claude` kullan.
  - Denendiği sistemler: Ubuntu 24.04 (Python 3.12) ve Windows (Python 3.13, WSL'siz). macOS henüz gerçek makinede denenmedi.
- Python 3.10+ ve Playwright Chromium (kurulum adımları aşağıda).

## Neden

Elle yapılan iş: DevTools'u aç, ağ sekmesinde yüzlerce isteğin arasında veriyi taşıyanı bul, başlıkları
kopyala, sayfalamayı çöz, istemciyi yaz, dene. apiyakala bunu tek komuta indirir ve şunlara dikkat eder:

- **Gizli değerler modele gitmez.** Çerez, `Authorization`, token, oturum, API anahtarı gibi değerler
  `{{GIZLI_N}}` yer tutucusuna çevrilir. Gerçek değerler yalnız yerel `gizli.env` dosyasında (600 izinli)
  kalır; üretilen kod onları ortam değişkeninden okur.
- **Model araç kullanamaz.** Claude `--tools ""` ile çağrılır. Codex hem araçsız (kabuk, exec, uygulama,
  tarayıcı, görsel, MCP ve web araması kapalı) hem kafeste çalışır: kök boş, ev klasörü yok (yalnız
  `auth.json` kopyalı geçici bir `CODEX_HOME`), ağ ayrı, dışarı tek yol yalnız `*.openai.com` ve
  `*.chatgpt.com`'a izin veren vekil. Yenilenen jeton asıl dizine güvenle geri yazılır.
- **Üretilen kod güvenilmez sayılır.** Site içeriği modele "şunu da yap" diye talimat sızdırabilir.
  Önce statik denetim yapılır (`denetim.py`): Python AST ile **izin listesine** göre (yalnız requests/json/re
  gibi modüller; eval/exec/open/getattr, `os.system`, dunder, öznitelik zinciriyle modüle erişim yok);
  JavaScript tüm metin üzerinden taranır (çok satıra bölünerek atlatılamaz). Bulunursa kod çalıştırılmaz,
  model düzeltir. Asıl sınır kum havuzudur: kod **bubblewrap** içinde çalışır. Kök boştur; yalnız `/usr`,
  `/lib*`, `/bin`, sertifikalar ve dinamik bağlayıcı dosyaları salt okunur bağlanır (`/home`, `/etc/passwd`,
  `/var`, `/run`, `/srv`, `/root` yok). Venv/nvm gibi yorumlayıcı kurulumları ayrıca bağlanır; ev klasörü,
  `~/.local` gibi genel dizinler ve çıktı klasörü asla bağlanmaz. Tek yazılabilir yer her çalıştırmada
  sıfırdan kurulan `_calisma`; kayıtlar onun dışına, sembolik bağ izlenmeden yazılır. Ortam komut satırında
  değil süreç ortamıyla verilir. bubblewrap yoksa **kod çalıştırılmaz** (istemci yine üretilir, test edilmez).
- **Kod gerçek sırları hiç görmez.** Kum havuzundaki ortamda her gizli değer yerine rastgele bir yer tutucu
  vardır. Vekil, yer tutucuyu gerçek değerle yalnız o değerin tarayıcıda gönderildiği uca giden istekte
  değiştirir: aynı yöntem + aynı host + aynı yol öneki (ör. `POST api.example.com/v1/search/`). Başka bir
  uca, başka bir yönteme ya da başka bir yola giden istekte yer tutucu ya da gerçek değer geçerse istek
  reddedilir ve model bunu geri bildirim olarak görür. Değer kodun elinde olmadığı için kodlayarak
  (base64, ters çevirme) kaçırılamaz. Site değeri yanıtta geri yollarsa vekil onu koda ulaşmadan yer
  tutucuya çevirir. Kodun çıktısı (stdout/stderr) modele, kayıtlara ve `ornek_cikti.txt`'ye gitmeden önce
  ham, URL/JSON kodlu, base64 ve hex biçimleriyle bir kez daha maskelenir.
- **Ağ izin listeli ve her istek denetlenir.** Kum havuzunun ağ ad alanı ayrıdır (`--unshare-net`). Dışarı tek
  yol, ana makinedeki vekildir (`vekil.py` + `mitm.py`, salt okunur bağlanmış bir Unix soketi üzerinden),
  yalnız 80/443. Vekil TLS'i, her çalıştırmada yeniden üretilen ve yalnız bellekte duran bir CA ile açar.
  CA ad kısıtlıdır (NameConstraints), yalnız izinli adlara sertifika verebilir; kum havuzuna yalnız genel
  sertifikası verilir. Her istekte iç Host = TLS SNI = CONNECT adı olmalıdır (domain fronting yok); istek
  sıkı ayrıştırılır (çoklu Content-Length, katlanmış başlık, chunked istek reddedilir) ve bağlantı başına tek
  istek geçer. Asıl siteye bağlanırken gerçek sertifika doğrulaması yapılır (certifi). İzin verilen adlar:
  - Sitenin adları ve aynı kayıtlı alandaki uçlar. Gizli değer yoksa kayıtlı alanın tüm alt alanları da
    (ör. `*.example.com`; `github.io` gibi ortak barındırma alanlarında hiç genişletilmez).
  - Üçüncü taraf uçlar (ör. sitenin kullandığı arama servisi) yalnız sitenin kendi betiğinin attığı xhr/fetch isteklerinden gelir;
    resim/belge gibi, site içeriğine saldırganca eklenebilen kaynaklar sayılmaz. `--yalniz-site` hepsini kapatır.

  Vekil adı kendisi çözer ve denetlediği IP'ye bağlanır (DNS rebinding yok).
- **Yerel ağa gidilmez.** Tarayıcı da vekilden geçer (yakalamada TLS açılmaz, yalnız adres denetlenir);
  yönlendirmeler, alt kaynaklar ve websocket dahil localhost, 127/8, 10/8, 172.16/12, 192.168/16,
  169.254/16 (bulut meta verisi), 100.64/10, ::1, fc00::/7, fe80::/10 ve IPv4 taşıyan IPv6 biçimleri
  reddedilir. Yerel adresle başlatılan iş hiç açılmaz (çıkış 2). Modele giden özette URL'lerin kullanıcı
  bilgisi atılır; gizli yol parçaları (JWT dahil), sorgu değerleri, referer/origin maskelenir.
- **Çıktılar özel.** Çıktı klasörü 700, `kayit.json`/`gizli.env` dahil tüm dosyalar 600 izinle yazılır
  (var olan dosyada da); üst dizinler sembolik bağ izlenmeden açılır, sabit bağlı dosyanın üstüne yazılmaz.
  `tekrar` yalnız çıktı kökünün (`--cikti`, varsayılan `~/apiyakala-ciktilar`) doğrudan altındaki, size ait,
  bağ olmayan klasörleri kabul eder. `gizli.env` değerleri tek tırnaklıdır, `source` edilmesi kabukta güvenlidir.
- **API'si olmayan siteler de olur.** Veri ayrı bir JSON isteğinde değil sayfanın içindeyse
  (Next.js `__NEXT_DATA__`, `window.__STATE__ = …`, `application/json` script'leri, `data-*` öznitelikleri)
  onu da bulur. JSON içine metin olarak gömülmüş JSON'u açar, büyük veride asıl listenin yolunu gösterir.
- **Çalıştığı ve hedefi karşıladığı kanıtlanır.** Üretilen dosya gerçek isteği atar. Hata varsa, çıktı boşsa,
  alanların çoğu `null` ise ya da hızlı bir denetçi model (Haiku) "hedef karşılanmadı" derse gerekçe modele
  geri verilir (varsayılan 3 deneme). Her denemenin kaydı `deneme_N.log`, son başarılı çıktı `ornek_cikti.txt`.
- **Abonelikle çalışır.** Varsayılan model yerel Claude Code CLI'dir (`claude -p`), ayrı API anahtarı gerekmez.
  `--model codex` ile Codex CLI, `--model yok` ile modelsiz iskelet.

## SSS

**Mac'te çalışır mı?** Evet; macOS desteklenir ancak henüz gerçek bir Mac'te denenmedi. Tam kum havuzu Linux'a özgüdür; macOS'ta Python istemcileri hafif korumayla test edilir.

**Windows'ta (WSL2) kullanabilir miyim?** Evet. Windows kurulumu vardır; WSL2'de Linux kurulum adımlarını izleyebilirsiniz.

**Ücretli mi, API anahtarı gerekiyor mu?** Ayrı bir API anahtarı gerekmez; Claude Code veya Codex CLI kullanımı kendi aboneliğinizden düşer. `--model yok` yapay zekâsız basit bir iskelet üretir.

**Giriş isteyen sitelerde çalışır mı?** Tarayıcınızda oturum açtıktan sonra HAR dışa aktarın ve `--har` ile verin; oturum çerezleri yerel `gizli.env` dosyasında tutulur.

**Cloudflare veya bot korumalı siteler neden çalışmayabilir?** Başsız tarayıcı, Cloudflare challenge veya benzeri ağır bot korumaları tarafından durdurulabilir; araç bu korumaları aşmaz.

**Veriler nereye kaydedilir?** Varsayılan olarak `~/apiyakala-ciktilar/<alan>-<zaman>/` içine kaydedilir; `--cikti` ile başka bir çıktı kökü seçebilirsiniz.

## Sorumlu kullanım

apiyakala yalnız tarayıcının zaten gördüğü trafiği okur; giriş, CAPTCHA ya da ödeme duvarını aşmaz.
Yalnız erişim izniniz olan sitelerde kullanın, sitenin kullanım koşullarına ve hız sınırlarına uyun,
kişisel veri topluyorsanız ilgili mevzuata (KVKK, GDPR) dikkat edin.

## Kurulum

Linux ve macOS:

```bash
git clone https://github.com/crndrn16/apiyakala ~/apiyakala && cd ~/apiyakala
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/playwright install chromium     # tarayıcı yoksa
ln -s ~/apiyakala/.venv/bin/apiyakala ~/.local/bin/apiyakala
sudo apt install bubblewrap               # yalnız Linux: tam kum havuzu
```

Windows (PowerShell):

```powershell
git clone https://github.com/crndrn16/apiyakala; cd apiyakala
py -m venv .venv; .venv\Scripts\pip install -e .
.venv\Scripts\playwright install chromium
.venv\Scripts\apiyakala doktor
```

Model için `claude` (Claude Code) ya da `codex` CLI'nin kurulu ve girişli olması yeter. Eksik bir şey olup
olmadığını `apiyakala doktor` gösterir.

## Kullanım

```bash
apiyakala <url> "<hedef>"                        # gez + ayıkla + yaz + dene
apiyakala <url> "<hedef>" --ara "kelime"          # arama kutusuna yazarak gez
apiyakala <url> "<hedef>" --tikla "Filtrele"      # düğmeye bastır (birden çok verilebilir)
apiyakala --har kayit.har "<hedef>"               # giriş gereken site: kendi tarayıcından HAR
apiyakala tekrar <klasör> --model codex           # aynı kayıttan yeniden üret
apiyakala liste                                   # önceki işler
apiyakala doktor                                  # çalışma ortamını denetle
```

| Seçenek | Varsayılan | Açıklama |
|---|---|---|
| `--model` | `claude` | `claude`, `claude:opus`, `codex`, `codex:gpt-6-luna`, `yok` |
| `--dil` | `python` | `python` (requests) ya da `js` (Node 18+, fetch) |
| `--sure` | `20` | otomatik gezme süresi (sn): kaydırma + "daha fazla" düğmeleri |
| `--deneme` | `3` | çalışmazsa kaç kez düzeltilsin |
| `--en-cok` | `8` | modele gösterilecek en fazla uç |
| `--cerez` | | Playwright biçiminde çerez JSON'u |
| `--test-etme` | | üretilen kodu çalıştırma |
| `--denetimsiz` | | yasak yapı taramasını kapat (önerilmez) |
| `--yalniz-site` | | üretilen kod yalnız sitenin kendi alanına çıksın (üçüncü taraf uçlar kapalı) |
| `--yargicsiz` | | çıktının hedefi karşıladığını ayrıca denetletme |
| `--json` | | sonucu tek satır JSON yaz (ajanlar için) |

Çıkış kodları: `0` çalışan istemci hazır, `1` üretildi ama doğrulanamadı, `2` eksik argüman,
`3` veri taşıyan uç bulunamadı (`--ara`, `--tikla`, `--sure` ya da `--har` dene).

### Giriş gerektiren siteler

Tarayıcında siteye gir, DevTools > Network > sayfada istediğin işlemi yap > sağ tık > "Save all as HAR",
sonra `apiyakala --har dosya.har "<hedef>"`. Oturum çerezleri `gizli.env`'e gider, modele gitmez.

## Çıktı klasörü

```
~/apiyakala-ciktilar/<alan>-<zaman>/
  istemci.py         üretilen istemci (ya da istemci.mjs)
  ornek_cikti.txt    son başarılı çalıştırmanın çıktısı
  README.md          bulunan uçlar, çalıştırma komutu, gizli değerlerin ne olduğu
  ozet.json          modele giden maskeli özet
  gizli.env          gerçek gizli değerler (paylaşma)
  kayit.json         ham trafik (gizli değer içerebilir, paylaşma)
  istemci_iskelet.py modelsiz yedek iskelet
```

## Nasıl çalışır

1. **yakala.py**: Playwright/Chromium ile sayfayı açar, çerez penceresini kapatır, isterse arama yapar ve
   düğmelere basar, kaydırır. XHR/fetch yanıtlarını ve ana sayfa HTML'ini kaydeder.
2. **ayikla.py**: analitik/reklam/statik dosyaları eler, URL'leri kalıba çevirir (`/urun/123` → `/urun/{id}`),
   aynı uçları gruplar, hedefe ve veri büyüklüğüne göre puanlar, gizli değerleri maskeler, yanıtları kırpar,
   büyük dizilerin yollarını çıkarır. **gomulu.py** HTML'deki gömülü JSON'u bulur.
3. **uret.py**: maskeli özeti modele verir, gelen kodu denetler (**denetim.py**), kum havuzunda çalıştırır,
   hatayı geri besler. **vekil.py** izin listeli çıkış vekili, **mitm.py** TLS'i açıp her isteği denetleyen
   ve yer tutucuları yalnız bağlı uçta gerçeğe çeviren katman, **kopru.py** kum havuzunun içinde kodu bu
   vekile bağlayan küçük başlatıcıdır.

## Sınırlar

- Protobuf gibi ikili yanıtlar çözülmez, yalnız listelenir.
- Ağır bot korumalı siteler (Akamai, Cloudflare challenge) başsız tarayıcıyı durdurabilir: HAR kullan.
- Sitenin kullanım şartlarına ve hız sınırlarına uymak kullanıcının sorumluluğundadır.

## Kalan risk

Bilinen, kapatılmamış bir açık yok. Teorik olarak kalanlar:

- Kum havuzunun dayandığı Linux çekirdeği, kullanıcı ad alanları ve bubblewrap'teki bir açık kaçışa izin
  verebilir. Çekirdeği ve bubblewrap'i güncel tutun.
- Üretilen kod, izin verilen uçlara sitenin kendi kullanıcısı gibi istek atabilir (amaç da budur). Gizli
  değerler yalnız yakalandıkları yöntem/uçta kullanılır; yakaladığınız oturum yazma yetkili bir uçtaysa
  (ör. `POST /api/sepet/`) kod da oraya istek atabilir. Böyle kayıtlarda `--test-etme` ile önce okuyun.
- Statik denetim (`denetim.py`) erken eleme katmanıdır, tam olamaz. Sınır kum havuzu ve vekildir.
- `--har` ile verilen kayıt, tarayıcınızda ne açtıysanız onu içerir: paylaşmadan önce bakın.
- Tam kum havuzu Linux + bubblewrap ister. Windows/macOS'taki hafif koruma statik denetime ve vekile dayanır;
  denetimi atlatan bir Python yapısı bulunursa kod kullanıcı yetkisiyle dosyalara erişebilir. Güvenmediğin
  sitelerde Linux kullan ya da `--test-etme` ile kodu önce oku.

## Test

```bash
.venv/bin/pip install -e .[test] && .venv/bin/python -m pytest -q
```

Lisans: MIT.
