"""apiyakala: bir siteden tek komutla çalışan API istemcisi.

  apiyakala https://site.com "ne istiyorsun"          # gez + ayıkla + yaz + dene
  apiyakala https://site.com "..." --ara "kelime"      # arama kutusuna yazarak gez
  apiyakala --har kayit.har "..."                      # kendi tarayıcından aldığın HAR ile
  apiyakala tekrar <klasör> [--model codex]            # aynı kayıttan yeniden üret
  apiyakala liste                                      # önceki çalıştırmalar
  apiyakala doktor                                     # ortamı denetle
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__
from .ayikla import ayikla
from .uret import DILLER, guvenli_oku, guvenli_yaz, sablon_uret, uret
from .yakala import har_oku, yakala

VARSAYILAN_KOK = Path.home() / "apiyakala-ciktilar"


def _klasor(kok: Path, url: str) -> Path:
    alan = re.sub(r"[^a-z0-9.-]+", "-", urlsplit(url).netloc.lower()).strip("-") or "site"
    kok.mkdir(parents=True, exist_ok=True, mode=0o700)
    kok = kok.resolve()
    yol = kok / f"{alan}-{time.strftime('%Y%m%d-%H%M%S')}"
    yol.mkdir(mode=0o700)  # yeni olmalı: var olan (belki bağ) klasör kullanılmaz
    return yol


def tekrar_klasoru(klasor: Path, kok: Path) -> Path:
    """`tekrar` yalnız çıktı kökünün doğrudan altındaki, bize ait, gerçek (bağ olmayan) klasörü kabul eder."""
    kok = kok.resolve()
    if klasor.is_symlink():
        raise SystemExit(f"apiyakala: sembolik bağ kabul edilmez: {klasor}")
    gercek = klasor.resolve()
    if gercek.parent != kok or not gercek.is_dir():
        raise SystemExit(f"apiyakala: yalnız {kok} altındaki çıktı klasörleri yeniden işlenir: {klasor}")
    st = gercek.lstat()
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        raise SystemExit(f"apiyakala: klasör size ait değil: {gercek}")
    if os.name != "nt":
        os.chmod(gercek, 0o700, follow_symlinks=False)
    return gercek


def _readme(klasor: Path, ozet: dict, sonuc: dict | None, dil: str, model: str) -> None:
    dosya = DILLER[dil]["dosya"]
    calistir = ("python" if os.name == "nt" else "python3") if dil == "python" else "node"
    durum = {True: "çalıştı ✓", False: "denendi, çalışmadı ✗", None: "test edilmedi"}[sonuc and sonuc.get("basarili")]
    satirlar = [
        f"# {urlsplit(ozet['site'] or '').netloc} istemcisi",
        "",
        f"- Hedef: {ozet.get('hedef') or '-'}",
        f"- Site: {ozet.get('site')}",
        f"- Üretim: apiyakala {__version__}, model `{model}`, dil `{dil}`",
        f"- Durum: {durum}" + (f" ({sonuc['deneme']}. denemede)" if sonuc and sonuc.get("basarili") else ""),
        f"- Trafik: {ozet['istatistik']['yakalanan']} yanıt yakalandı, {ozet['istatistik']['elenen']} gürültü elendi, "
        f"{ozet['istatistik']['uc_grubu']} uç grubundan {ozet['istatistik']['secilen']} tanesi modele gösterildi.",
        "",
        "## Çalıştırma",
        "",
        *(["```powershell",
           ("Get-Content gizli.env | ForEach-Object { if ($_ -match '^([^#=]+)=(.*)$') { "
            "Set-Item \"env:$($matches[1])\" ($matches[2].Trim(\"'\")) } }") if ozet["gizli_adlari"] else "# gizli değer yok"]
          if os.name == "nt" else
          ["```bash",
           "set -a; . ./gizli.env; set +a   # değerler tek tırnaklı, kabukta güvenli" if ozet["gizli_adlari"] else "# gizli değer yok"]),
        f"{calistir} {dosya}",
        "```",
        "",
        "## Bulunan uç noktalar",
        "",
        "| Uç | Puan | Görülme |",
        "|---|---|---|",
    ]
    satirlar += [f"| `{u['uc']}` | {u['puan']} | {u['tekrar']} |" for u in ozet["uclar"]]
    if ozet["gizli_adlari"]:
        satirlar += ["", "## Gizli değerler (gizli.env)", "",
                     "Modele gönderilmedi; yalnız bu klasördeki gizli.env dosyasında. Paylaşma.", ""]
        satirlar += [f"- `{ad}`: {nereden}" for ad, nereden in ozet["gizli_adlari"].items()]
    satirlar += ["", "## Dosyalar", "",
                 f"- `{dosya}`: üretilen istemci", "- `ornek_cikti.txt`: son başarılı çalıştırmanın çıktısı",
                 "- `ozet.json`: modele giden maskeli özet", "- `kayit.json`: ham trafik (gizli değer içerebilir, paylaşma)",
                 "- `istemci_iskelet.py`: modelsiz iskelet (yedek)", ""]
    guvenli_yaz(klasor / "README.md", "\n".join(satirlar))


def _isle(kayit: dict, klasor: Path, a, log) -> int:
    guvenli_yaz(klasor / "kayit.json", json.dumps(kayit, ensure_ascii=False))
    ozet, gizli = ayikla(kayit, en_cok=a.en_cok)
    guvenli_yaz(klasor / "ozet.json", json.dumps(ozet, ensure_ascii=False, indent=1))
    env = klasor / "gizli.env"
    guvenli_yaz(env, gizli.env_metni())  # 600, bağ izlemeden
    i = ozet["istatistik"]
    log(f"ayıklandı: {i['yakalanan']} yanıt → {i['uc_grubu']} uç grubu, en iyi {i['secilen']} seçildi; "
        f"{len(ozet['gizli_adlari'])} gizli değer maskelendi")
    for u in ozet["uclar"][:5]:
        log(f"  {u['puan']:>5}  {u['uc']}")
    if not ozet["uclar"]:
        log("Hiç veri uç noktası bulunamadı. Öneri: --ara ile arama yaptır, --tikla ile düğmeye bastır, "
            "--sure'yi artır ya da kendi tarayıcından --har ile kayıt ver.")
        return 3
    sablon_uret(ozet, klasor)
    sonuc = None
    if a.model != "yok" and not a.test_etme:
        _hafif_izni(a, log)
    if a.model != "yok":
        sonuc = uret(ozet, klasor, dil=a.dil, model=a.model, deneme=a.deneme, test=not a.test_etme,
                     denetim=not a.denetimsiz, yargic=not a.yargicsiz, yalniz_site=a.yalniz_site, log=log)
    _readme(klasor, ozet, sonuc, a.dil, a.model)
    if a.json:
        print(json.dumps({"klasor": str(klasor), "ozet": i, "uclar": [u["uc"] for u in ozet["uclar"]],
                          "sonuc": sonuc}, ensure_ascii=False))
    log(f"\nhazır: {klasor}")
    if sonuc and sonuc.get("basarili"):
        log("örnek çıktı:\n" + sonuc["cikti"][:1200])
        return 0
    return 0 if a.model == "yok" or a.test_etme else 1


def _hafif_izni(a, log) -> None:
    """Kum havuzu olmayan Windows/macOS'ta üretilen kodu çalıştırmak açık izin ister: --hafif ya da soruya 'e'."""
    from .uret import HAFIF_PLATFORMLAR, kum_havuzu
    if kum_havuzu() or sys.platform not in HAFIF_PLATFORMLAR or a.dil != "python":
        return
    izin = getattr(a, "hafif", False) or os.environ.get("APIYAKALA_HAFIF") == "1"
    if not izin and sys.stdin.isatty():
        print("Bu bilgisayarda tam kum havuzu yok (yalnız Linux'ta var). Üretilen kod, sitenin içeriğinden\n"
              "etkilenmiş olabilir; hafif korumada statik denetimden ve vekilden geçer ama senin kullanıcı\n"
              "yetkinle çalışır. Güvendiğin sitelerde deneyip düzeltmesine izin verirsen kod daha iyi çıkar.")
        izin = input("Üretilen kodu bu bilgisayarda hafif korumayla deneyeyim mi? [e/H] ").strip().lower() in ("e", "evet", "y", "yes")
    if izin:
        os.environ["APIYAKALA_HAFIF"] = "1"
    else:
        log("hafif koruma kapalı: kod üretilecek ama bu bilgisayarda çalıştırılmayacak (açmak için --hafif)")


def _ortak(p: argparse.ArgumentParser) -> None:
    p.add_argument("--model", default="claude",
                   help="claude (varsayılan, Claude Code aboneliği), claude:opus, codex, codex:<model> ya da yok")
    p.add_argument("--dil", default="python", choices=sorted(DILLER))
    p.add_argument("--deneme", type=int, default=3, help="çalışmazsa kaç kez düzeltilsin")
    p.add_argument("--en-cok", type=int, default=8, help="modele gösterilecek en fazla uç sayısı")
    p.add_argument("--test-etme", action="store_true", help="üretilen kodu çalıştırma")
    p.add_argument("--hafif", action="store_true",
                   help="Windows/macOS: üretilen kodu hafif korumayla (kum havuzu olmadan) bu bilgisayarda deneyerek düzelt")
    p.add_argument("--yargicsiz", action="store_true", help="çıktının hedefi karşıladığını ayrıca denetletme")
    p.add_argument("--denetimsiz", action="store_true",
                   help="yasak yapı denetimini kapat (önerilmez: kod sitenin içeriğinden etkilenmiş olabilir)")
    p.add_argument("--yalniz-site", action="store_true",
                   help="üretilen kod yalnız sitenin kendi alanına çıksın (Algolia gibi üçüncü taraf uçlar kapalı)")
    p.add_argument("--cikti", type=Path, default=VARSAYILAN_KOK, help="çıktı kök klasörü")
    p.add_argument("--json", action="store_true", help="sonucu tek JSON satırı olarak yaz")
    p.add_argument("--sessiz", action="store_true")


def _chromium_kurulu() -> bool:
    if importlib.util.find_spec("playwright") is None:
        return False
    from playwright.sync_api import sync_playwright

    try:
        with sync_playwright() as p:
            return Path(p.chromium.executable_path).is_file()
    except Exception:
        return False


def _doktor() -> int:
    if os.name == "nt":
        ipucu_pw = r".venv\Scripts\playwright install chromium"
    else:
        ipucu_pw = ".venv/bin/playwright install chromium"
    print(f"✓ Python {platform.python_version()}" if sys.version_info >= (3, 10)
          else f"✗ Python {platform.python_version()} (3.10+ gerekli)")
    if sys.version_info < (3, 10):
        print("  İpucu: Python 3.10 veya üstünü kurun.")

    if _chromium_kurulu():
        print("✓ Playwright Chromium kurulu")
    else:
        print("✗ Playwright Chromium kurulu değil")
        print(f"  İpucu: {ipucu_pw}")

    from .uret import HAFIF_PLATFORMLAR, kum_havuzu
    bwrap = kum_havuzu()
    if not bwrap and sys.platform in HAFIF_PLATFORMLAR:
        print("✓ hafif koruma (statik denetim + zorunlu vekil); tam kum havuzu yalnız Linux'ta")
    elif not bwrap:
        print("✗ bubblewrap (bwrap) bulunamadı")
        print("  İpucu: Ubuntu/Debian'da sudo apt install bubblewrap")
    else:
        try:
            sonuc = subprocess.run([bwrap, "--die-with-parent", "--unshare-all", "--ro-bind", "/", "/",
                                    "--", "/usr/bin/true"], capture_output=True, timeout=5, check=False)
            calisiyor = sonuc.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            calisiyor = False
        if calisiyor:
            print("✓ bubblewrap (bwrap) kurulu ve çalışıyor")
        else:
            print("✗ bubblewrap (bwrap) kurulu ama çalışmıyor")
            print("  İpucu: bubblewrap kurulumunu ve kullanıcı ad alanı desteğini kontrol edin.")

    for komut in ("claude", "codex"):
        if shutil.which(komut):
            print(f"✓ {komut} PATH'te")
        else:
            print(f"✗ {komut} PATH'te yok")
            print(f"  İpucu: {komut} CLI'yi kurup PATH'e ekleyin.")
    return 0


def _liste_kayitlari(kok: Path) -> list[dict[str, str]]:
    kayitlar = []
    if not kok.is_dir():
        return kayitlar
    for klasor in sorted((p for p in kok.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True):
        tarih = "?"
        m = re.search(r"-(\d{8})-(\d{6})$", klasor.name)
        if m:
            tarih = f"{m[1][:4]}-{m[1][4:6]}-{m[1][6:]} {m[2][:2]}:{m[2][2:4]}:{m[2][4:]}"

        site = model = sonuc = "?"
        ozet_yolu = klasor / "ozet.json"
        try:
            ozet = json.loads(ozet_yolu.read_text(encoding="utf-8"))
            if isinstance(ozet, dict):
                adres = ozet.get("site")
                if isinstance(adres, str):
                    try:
                        site = urlsplit(adres).netloc or "?"
                    except ValueError:
                        pass
        except (OSError, UnicodeError, json.JSONDecodeError):
            pass

        try:
            readme = (klasor / "README.md").read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            readme = ""
        m = re.search(r"^- Üretim:.*?model `([^`]+)`", readme, re.M)
        if m:
            model = m[1]
        m = re.search(r"^- Durum: (.+)$", readme, re.M)
        if m:
            durum = m[1].lower()
            if "çalıştı" in durum and "çalışmadı" not in durum:
                sonuc = "çalıştı"
            elif "çalışmadı" in durum:
                sonuc = "çalışmadı"
        elif (klasor / "ornek_cikti.txt").is_file():
            sonuc = "çalıştı"

        kayitlar.append({"tarih": tarih, "site": site, "model": model, "sonuc": sonuc})
    return kayitlar


def _liste(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="apiyakala liste")
    p.add_argument("--json", action="store_true", help="kayıtları JSON listesi olarak yaz")
    a = p.parse_args(argv)
    kayitlar = _liste_kayitlari(VARSAYILAN_KOK)
    if a.json:
        print(json.dumps(kayitlar, ensure_ascii=False))
        return 0
    basliklar = {"tarih": "TARİH", "site": "SİTE", "model": "MODEL", "sonuc": "SONUÇ"}
    genislik = {alan: max(len(basliklar[alan]), *(len(k[alan]) for k in kayitlar))
                for alan in basliklar}
    print("  ".join(basliklar[alan].ljust(genislik[alan]) for alan in basliklar))
    for kayit in kayitlar:
        print("  ".join(kayit[alan].ljust(genislik[alan]) for alan in basliklar))
    return 0


def main(argv=None) -> int:
    for akis in (sys.stdout, sys.stderr):  # Windows konsolunda ✓ ✗ yazarken çökmesin
        if os.name == "nt" and hasattr(akis, "reconfigure"):
            akis.reconfigure(encoding="utf-8", errors="replace")
    os.umask(0o077)  # kayit.json, gizli.env ve tüm çıktılar yalnız sahibine açık
    argv = list(sys.argv[1:] if argv is None else argv)
    alt = argv[0] if argv else ""
    if alt in ("-V", "--version"):
        print(__version__)
        return 0

    if alt == "liste":
        return _liste(argv[1:])

    if alt == "doktor":
        return _doktor()

    if alt == "tekrar":
        p = argparse.ArgumentParser(prog="apiyakala tekrar")
        p.add_argument("klasor", type=Path)
        p.add_argument("--hedef")
        _ortak(p)
        a = p.parse_args(argv[1:])
        log = (lambda *_: None) if a.sessiz else (lambda m: print(m, file=sys.stderr))
        a.klasor = tekrar_klasoru(a.klasor, a.cikti)
        kayit = json.loads(guvenli_oku(a.klasor / "kayit.json"))
        if a.hedef:
            kayit["hedef"] = a.hedef
        return _isle(kayit, a.klasor, a, log)

    p = argparse.ArgumentParser(prog="apiyakala", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("url", nargs="?", help="sitenin adresi (HAR verdiysen gerekmez)")
    p.add_argument("hedef", nargs="?", default="", help="ne istediğin, ör. 'tüm iş ilanlarını çek'")
    p.add_argument("--har", help="tarayıcıdan dışa aktarılmış HAR dosyası (giriş gereken siteler için)")
    p.add_argument("--ara", help="sitede arama kutusuna yazılacak kelime")
    p.add_argument("--tikla", action="append", default=[], help="tıklanacak düğme/bağlantı metni (birden çok olur)")
    p.add_argument("--sure", type=int, default=20, help="otomatik gezme süresi, sn")
    p.add_argument("--cerez", help="Playwright biçiminde çerez JSON dosyası")
    p.add_argument("--goster", action="store_true", help="tarayıcıyı görünür aç (masaüstünde)")
    p.add_argument("-V", "--version", action="version", version=__version__)
    _ortak(p)
    a = p.parse_args(argv)
    log = (lambda *_: None) if a.sessiz else (lambda m: print(m, file=sys.stderr))
    if a.har and a.url and not a.hedef and not re.match(r"https?://", a.url):
        a.hedef, a.url = a.url, None  # apiyakala --har x.har "hedef"
    if a.har:
        try:
            kayit = har_oku(a.har, a.hedef)
        except FileNotFoundError:
            print(f"apiyakala: HAR dosyası bulunamadı: {a.har}", file=sys.stderr)
            return 2
        except (json.JSONDecodeError, UnicodeError):
            print(f"apiyakala: HAR dosyası geçerli JSON değil: {a.har}", file=sys.stderr)
            return 2
        klasor = _klasor(a.cikti, kayit["url"] or "har")
        log(f"HAR okundu: {len(kayit['istekler'])} istek")
    elif a.url:
        url = a.url if "://" in a.url else "https://" + a.url
        try:
            parsed = urlsplit(url)
            gecersiz = parsed.scheme not in ("http", "https") or not parsed.hostname
        except ValueError:
            gecersiz = True
        if gecersiz:
            print("apiyakala: URL http:// veya https:// olmalı ve alan adı içermeli.", file=sys.stderr)
            return 2
        klasor = _klasor(a.cikti, url)
        try:
            kayit = yakala(url, a.hedef, ara=a.ara, tikla=a.tikla, sure=a.sure, cerez_dosyasi=a.cerez,
                           goster=a.goster, log=log)
        except ValueError as e:  # yerel/özel ağ adresi ya da http(s) olmayan adres
            klasor.rmdir()
            print(f"apiyakala: {e}", file=sys.stderr)
            return 2
    else:
        p.print_help()
        return 2
    return _isle(kayit, klasor, a, log)


if __name__ == "__main__":
    raise SystemExit(main())
