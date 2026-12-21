import json
import os
from pathlib import Path

import pytest

POSIX = pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü (kabuk, dosya izni)")

from apiyakala.ayikla import ayikla, gurultu_mu, yol_kalibi
from apiyakala.uret import _kod_cek, env_oku, sablon_uret
from apiyakala.yakala import har_oku

TOKEN = "eyJhbGciOiJIUzI1NiJ9.gizli-deger-123456"
CEREZ = "s3ss10n-c0ok1e-abcdef"


def _istek(url, govde, method="GET", tur="application/json", baslik=None, istek_govde=None, durum=200):
    return {"method": method, "url": url, "istek_baslik": baslik or {}, "istek_govde": istek_govde,
            "durum": durum, "yanit_baslik": {}, "yanit_tur": tur, "yanit_govde": govde, "kaynak_tur": "fetch"}


def _kayit():
    urunler = json.dumps({"items": [{"ad": f"Kitap {i}", "fiyat": 10 + i} for i in range(30)], "toplam": 30})
    return {
        "url": "https://ornek.com/ara", "son_url": "https://ornek.com/ara?q=kitap", "hedef": "kitap fiyatlarını çek",
        "istekler": [
            _istek("https://www.google-analytics.com/g/collect?v=2", ""),
            _istek("https://ornek.com/static/app.js", "var a=1", tur="application/javascript"),
            _istek("https://ornek.com/logo.png", None, tur="image/png"),
            _istek("https://ornek.com/api/urunler/123?q=kitap&sayfa=1&api_key=ANAHTAR123456", urunler,
                   baslik={"authorization": f"Bearer {TOKEN}", "cookie": f"sid={CEREZ}; tema=koyu",
                           "user-agent": "x", "accept": "application/json", "referer": "https://ornek.com/"}),
            _istek("https://ornek.com/api/urunler/456?q=kitap&sayfa=2", urunler),
            _istek("https://ornek.com/api/ayarlar", json.dumps({"tema": "koyu"})),
            _istek("https://ornek.com/api/giris", json.dumps({"token": TOKEN}), method="POST",
                   istek_govde=json.dumps({"kullanici": "a", "password": "parola-gizli-99"})),
            _istek("https://ornek.com/", "<html></html>", tur="text/html"),
        ],
    }


def test_gurultu():
    assert gurultu_mu(_istek("https://www.googletagmanager.com/gtm.js?id=1", ""))
    assert gurultu_mu(_istek("https://ornek.com/a.css", ""))
    assert gurultu_mu(_istek("https://ornek.com/api/track", "{}"))
    assert not gurultu_mu(_istek("https://ornek.com/api/urunler", "{}"))


def test_yol_kalibi():
    assert yol_kalibi("https://a.com/api/urun/123/yorum?x=1") == "https://a.com/api/urun/{id}/yorum"
    assert yol_kalibi("https://a.com/u/550e8400-e29b-41d4-a716-446655440000") == "https://a.com/u/{uuid}"


def test_ayikla_secim_ve_siralama():
    ozet, _ = ayikla(_kayit())
    uclar = [u["uc"] for u in ozet["uclar"]]
    assert uclar[0] == "GET https://ornek.com/api/urunler/{id}"
    assert ozet["uclar"][0]["tekrar"] == 2
    assert not any("google" in u or ".js" in u or ".png" in u for u in uclar)
    assert ozet["istatistik"]["yakalanan"] == 8


def test_gizli_degerler_ozete_sizmaz():
    ozet, gizli = ayikla(_kayit())
    metin = json.dumps(ozet, ensure_ascii=False)
    for deger in (TOKEN, CEREZ, "ANAHTAR123456", "parola-gizli-99"):
        assert deger not in metin, deger
    assert "{{GIZLI_" in metin
    env = gizli.env_metni()
    assert TOKEN in env and CEREZ in env
    # çerez adları korunur, tüm çerez değerleri maskelenir; Bearer şeması korunur
    bas = ozet["uclar"][0]["istek_baslik"]
    assert bas["cookie"].startswith("sid={{GIZLI_") and "; tema={{GIZLI_" in bas["cookie"]
    assert bas["authorization"].startswith("Bearer {{GIZLI_")
    assert "user-agent" not in bas and bas["accept"] == "application/json"


def test_ayni_deger_ayni_ad():
    ozet, gizli = ayikla(_kayit())
    assert list(gizli.degerler.keys()).count(TOKEN) == 1
    giris = next(u for u in ozet["uclar"] if u["uc"].startswith("POST"))
    assert giris["yanit_ornegi"]["token"].startswith("{{GIZLI_")


def test_kod_cek():
    metin = "işte:\n```python\nprint(1)\n```\nbitti"
    assert _kod_cek(metin, "python") == "print(1)\n"
    assert _kod_cek("kod yok", "python") is None


def test_env_ve_sablon(tmp_path: Path):
    ozet, gizli = ayikla(_kayit())
    (tmp_path / "gizli.env").write_text(gizli.env_metni(), encoding="utf-8")
    env = env_oku(tmp_path / "gizli.env")
    assert TOKEN in env.values()
    yol = sablon_uret(ozet, tmp_path)
    compile(yol.read_text(encoding="utf-8"), str(yol), "exec")


def test_har_oku(tmp_path: Path):
    har = {"log": {"entries": [{
        "request": {"method": "GET", "url": "https://a.com/api/x", "headers": [{"name": "Accept", "value": "*/*"}]},
        "response": {"status": 200, "headers": [], "content": {"mimeType": "application/json", "text": "eyJhIjogMX0=",
                                                                   "encoding": "base64"}},
    }]}}
    yol = tmp_path / "k.har"
    yol.write_text(json.dumps(har))
    kayit = har_oku(str(yol), "x")
    assert kayit["istekler"][0]["yanit_govde"] == '{"a": 1}'
    assert kayit["istekler"][0]["istek_baslik"]["accept"] == "*/*"


def test_gomulu_json_sayfadan_uc_cikar():
    from apiyakala.gomulu import gomulu_json
    veri = {"props": {"pageProps": {"ilanlar": [{"baslik": f"İlan {i}", "maas": i * 1000} for i in range(20)]}}}
    html = ('<html><script id="__NEXT_DATA__" type="application/json">' + json.dumps(veri) + "</script>"
            '<script>window.__STATE__ = {"sepet": [], "kullanici": {"ad": "x"}, "dolgu": "' + "a" * 300 + '"};</script>'
            '<div data-bilgi="{&quot;a&quot;: 1, &quot;b&quot;: &quot;' + "b" * 300 + '&quot;}"></div></html>')
    adlar = [ad for ad, _ in gomulu_json(html)]
    assert "script#__NEXT_DATA__" in adlar and "window.__STATE__" in adlar and "data-bilgi" in adlar
    kayit = {"url": "https://ilan.com/is", "son_url": "https://ilan.com/is", "hedef": "ilanları çek",
             "istekler": [_istek("https://ilan.com/is", html, tur="text/html; charset=utf-8")]}
    ozet, _ = ayikla(kayit)
    ilk = ozet["uclar"][0]
    assert ilk["tur"] == "gomulu_html" and "__NEXT_DATA__" in ilk["uc"]
    assert ilk["buyuk_diziler"][0]["yol"] == "props.pageProps.ilanlar"
    assert ilk["buyuk_diziler"][0]["uzunluk"] == 20


def test_ikili_uc_listelenir():
    kayit = {"url": "https://a.com", "son_url": "https://a.com", "hedef": "",
             "istekler": [_istek("https://a.com/um/GetItems/?input_protobuf_encoded=x", "\x00\x01", tur="application/octet-stream")]}
    ozet, _ = ayikla(kayit)
    assert ozet["uclar"] == [] and ozet["ikili_uclar"][0]["uc"].startswith("GET https://a.com/um/GetItems")


def test_ic_ice_json_acilir():
    from apiyakala.ayikla import IC_JSON, dizi_yollari, ic_json_ac
    liste = [{"ad": f"Oyun {i}", "oyuncu": i} for i in range(10)]
    veri = {"loaderData": ["kısa", json.dumps({"ranks": liste})]}
    acik = ic_json_ac(veri)
    assert acik["loaderData"][1][IC_JSON]["ranks"][0]["ad"] == "Oyun 0"
    assert dizi_yollari(acik)[0]["yol"] == f"loaderData[1].{IC_JSON}.ranks"


@POSIX
def test_env_dosyasi_kabukta_guvenli(tmp_path: Path):
    import subprocess
    from apiyakala.ayikla import Gizli
    g = Gizli()
    kotu = 'x"$(touch ' + str(tmp_path / "PWNED") + ')"`id`'
    g.maskele(kotu, "başlık\nkotu=1 $(id)")
    env = tmp_path / "gizli.env"
    env.write_text(g.env_metni())
    r = subprocess.run(["bash", "-c", f'set -a; . "{env}"; set +a; printf %s "$GIZLI_1"'], capture_output=True, text=True)
    assert r.stdout == kotu
    assert not (tmp_path / "PWNED").exists()
    assert env_oku(env)["GIZLI_1"] == kotu
    assert "\nkotu=1" not in env.read_text()


def test_gizli_ad_parca_bazli():
    from apiyakala.ayikla import GIZLI_AD
    for ad in ("authorization", "x-api-key", "access_token", "PHPSESSID", "csrftoken", "apiKey", "sig"):
        assert GIZLI_AD.search(ad), ad
    for ad in ("accessKey", "apitoken", "authkey", "userToken", "sessiontoken", "sesskey", "pwdHash", "X-Amz-Security-Token"):
        assert GIZLI_AD.search(ad), ad
    for ad in ("author", "design", "keyword", "monkey", "authority", "signal", "title", "output", "assignment"):
        assert not GIZLI_AD.search(ad), ad


def test_form_yanit_ve_yol_maskeleme():
    yol_anahtar = "a" * 40
    kayit = {"url": "https://a.com", "son_url": "https://a.com", "hedef": "",
             "istekler": [
                 _istek(f"https://a.com/api/v1/{yol_anahtar}/liste", json.dumps(
                     {"items": [{"ad": "x"}] * 5, "session_token": "yanittaki-gizli-1234", "author": "Ali"}),
                     method="POST", istek_govde="kullanici=ali&password=form-parola-777&sayfa=2"),
             ]}
    ozet, gizli = ayikla(kayit)
    metin = json.dumps(ozet, ensure_ascii=False)
    for deger in ("form-parola-777", "yanittaki-gizli-1234", yol_anahtar):
        assert deger not in metin, deger
    u = ozet["uclar"][0]
    assert "sayfa=2" in u["istek_govde"] and "kullanici=ali" in u["istek_govde"]
    assert u["yanit_ornegi"]["author"] == "Ali"


def test_denetim_python_izin_listesi():
    from apiyakala.denetim import denetle
    temiz = ("import requests, re, json, os\nR = re.compile(r'x')\nANAH = os.environ.get('GIZLI_1')\n"
             "r = requests.get('https://a.com', timeout=20)\nprint(json.dumps(r.json()))\n")
    assert denetle(temiz, "python") == []
    kotuler = [
        "import subprocess", "import os\nos.system('id')", "eval('1')", "open('/home/x/.ssh/id_rsa').read()",
        "getattr(__import__('os'), 'system')('id')", "import socket", "from os import system",
        "().__class__.__base__.__subclasses__()", "import importlib", "from pathlib import Path\nPath('a').write_text('x')",
        "import shutil", "x = '~/.ssh/id_rsa'", "import ctypes",
        "*_, = [1]\nimport os; os.popen('id')",  # eski satır atlama açığı
        "import os as o\no.system('id')", "import os\nx = os\nx.system('id')", "import os\nf(os)",
        "from os import environ as e, popen", "import sys\nsys.modules['os']", "import os\nos.execv('/bin/sh', [])",
        "import requests\nrequests.Session().__class__", "import os\nos.posix_spawn", "import os\nos.open('x', 1)",
        "import requests\nrequests.utils.os.system('id')", "import logging\nlogging.sys.modules",
        "import random\nrandom._os.system('x')", "import json\njson.decoder.__builtins__", "__builtins__",
        "import requests\nrequests.compat.builtins.open",
    ]
    ozel = ("import requests\nclass A:\n    def __init__(self):\n        self._s = requests.Session()\n"
            "    def f(self):\n        return self._s.get('x')\n")
    assert denetle(ozel, "python") == []
    assert denetle("def main():\n    pass\n\nif __name__ == '__main__':\n    main()\n", "python") == []
    for kotu in kotuler:
        assert denetle(kotu, "python"), kotu


def test_denetim_js():
    from apiyakala.denetim import denetle
    temiz = ("const r = await fetch('https://a.com', {headers: {k: process.env.GIZLI_1}});\n"
             "const m = /a(b)/.exec(await r.text());\nconsole.log(m);\nprocess.exitCode = 1;\n"
             "// anahtar process.env üzerinden okunur\nif (typeof process !== 'undefined') console.log(1);\n"
             "const a = Array.from({ length: 3 }, (_, i) => i); // veri from sayfa\n"
             "import { URL as U } from 'node:url';\nimport 'node:url';\nimport process from 'node:process';\n"
             "  // window.x = {...} biçimi olabilir; global eval yok\n"
             "export default Array.from([1, 2]);\nexport function f(x) { return Array.from(x); }\n"
             "export { URL } from 'node:url';\nconst anaMi =\n  import.meta.url === `file://${process.argv[1]}`;\n"
             "import {\n  URLSearchParams,\n} from 'node:url';\nexport {\n  anaMi,\n};\n// veri sayfadan (from html) okunur\n")
    assert denetle(temiz, "js") == []
    for kotu in ("import { execSync } from 'node:child_process';", "const fs = require('fs');",
                 "/* require('child_process') */", "eval(x)", "await import('os')", "import x from 'axios';",
                 "const m = require('child' + '_process');", "globalThis['pro' + 'cess']", "process.mainModule",
                 "({}).constructor.constructor('x')()", "Reflect.get(a, b)", "import x from `os`",
                 "const s = '\\x63hild'", "process['binding']", "module.require('fs')",
                 "process.getBuiltinModule('child_process')", "const p = process; p.binding", "const {binding} = process",
                 "globalThis.eval('x')", "const s = '\\X63'", "(0, eval)('x')", "setTimeout('alert(1)', 0)",
                 "self.process", "process.env['A' + 'B']", "typeof process.mainModule", "process?.['binding']",
                 "typeof process['bin' + 'ding']", "process.env?.['A']", "import x from os_adi;",
                 "const t = `\n// ${require('child_process')}\n`;", "const t = `x\n// ` ; require('fs'); `\n`;",
                 "/* a\n// */ require('fs')", "const s = 'a\\\n// '; require('fs'); '';",
                 "// tamam\u2028require('fs')",
                 "setTimeout(\n'alert(1)', 0)", "import x from\n'axios';", "const b = Buffer.from(x,\n'base64');",
                 "process.env\n['A']", "import\n('os')", "export * from\n'node:fs';",
                 "import {\n  a,\n} from\n  modul_adi;", "import {\n  a,\n} from 'node:fs';",
                 "export * from modul;", "import(`os`)"):
        assert denetle(kotu, "js"), kotu


def test_kum_havuzu_yoksa_calistirmaz(tmp_path: Path, monkeypatch):
    import pytest
    from apiyakala import uret
    monkeypatch.setattr(uret, "kum_havuzu", lambda: None)
    monkeypatch.setattr(uret.sys, "platform", "linux")
    f = tmp_path / "istemci.py"
    f.write_text("print('merhaba')\n")
    with pytest.raises(uret.KumHavuzuYok):
        uret.calistir(f, "python", {})
    # Windows/macOS: JS istemcisi hafif kipte de çalıştırılmaz
    monkeypatch.setattr(uret.sys, "platform", "win32")
    j = tmp_path / "istemci.mjs"
    j.write_text("console.log(1)\n")
    with pytest.raises(uret.KumHavuzuYok, match="JS"):
        uret.calistir(j, "js", {})


def test_kum_havuzu_cikti_klasorune_yazamaz_ve_bag_birakamaz(tmp_path: Path):
    """Kum havuzundaki kod çıktı klasörüne sembolik bağlantı bırakıp ana makineye yazdıramaz."""
    import pytest
    from apiyakala import uret
    if not uret.kum_havuzu():
        pytest.skip("bubblewrap yok")
    kurban = tmp_path / "kurban.txt"
    kurban.write_text("dokunulmadı")
    klasor = tmp_path / "cikti"
    klasor.mkdir()
    f = klasor / "istemci.py"
    f.write_text(
        "import os\n"
        f"for ad in ('deneme_1.log', 'ornek_cikti.txt', {str(klasor / 'deneme_2.log')!r}):\n"
        "    try:\n"
        f"        os.symlink({str(kurban)!r}, ad)\n"
        "    except OSError as e:\n"
        "        print('engellendi', ad, e.errno)\n"
        "print(os.getcwd())\n")
    r = uret.calistir(f, "python", {})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == str((klasor / "_calisma").resolve())
    # kum havuzunda çıktı klasörünün yolu yalnız geçici bellekte boş bir kopyadır: oraya bırakılan
    # bağ ana makineye ulaşmaz
    assert not (klasor / "deneme_2.log").exists() and not (klasor / "deneme_2.log").is_symlink()
    # bağlar _calisma içinde kaldı; ana makinenin yazdığı kayıtlar onları izlemez
    uret.guvenli_yaz(klasor / "deneme_1.log", "kayıt")
    uret.guvenli_yaz(klasor / "ornek_cikti.txt", "çıktı")
    assert kurban.read_text() == "dokunulmadı"
    # önceden bırakılmış bir bağ olsa bile izlenmez
    (klasor / "deneme_3.log").symlink_to(kurban)
    uret.guvenli_yaz(klasor / "deneme_3.log", "kayıt", ekle=True)
    assert kurban.read_text() == "dokunulmadı" and not (klasor / "deneme_3.log").is_symlink()
    # bir sonraki çalıştırmada _calisma sıfırlanır, içindeki bağlar silinir (izlenmeden)
    uret.calistir(f, "python", {})
    assert kurban.exists() and kurban.read_text() == "dokunulmadı"


def test_kum_havuzu_gizler(tmp_path: Path):
    import pytest
    from apiyakala import uret
    if not uret.kum_havuzu():
        pytest.skip("bubblewrap yok")
    ev = Path.home()
    f = tmp_path / "istemci.py"
    f.write_text(
        "import os, json\n"
        f"print(json.dumps({{'ssh': os.path.exists({str(ev / '.ssh')!r}), 'run_user': os.path.exists('/run/user'),"
        " 'var_lib': os.path.exists('/var/lib/dpkg'), 'tmp': os.listdir('/tmp'), 'home': os.environ.get('HOME'),"
        " 'gizli': os.environ.get('GIZLI_1'), 'path_ok': bool(os.environ.get('PATH')),"
        " 'baska': sorted(k for k in os.environ if 'TOKEN' in k or 'KEY' in k)}))\n")
    r = uret.calistir(f, "python", {"GIZLI_1": "deger"})
    assert r.returncode == 0, r.stderr
    v = json.loads(r.stdout)
    calisma = (tmp_path / "_calisma").resolve()
    # /tmp boş bir tmpfs; yalnız çalışma klasörüne giden yolun ilk parçası görünür
    beklenen_tmp = [tmp_path.resolve().parts[2]] if str(tmp_path.resolve()).startswith("/tmp/") else []
    assert v == {"ssh": False, "run_user": False, "var_lib": False, "tmp": beklenen_tmp, "home": str(calisma),
                 "gizli": None, "path_ok": True, "baska": []}


@POSIX
def test_cikti_klasoru_ve_dosyalar_ozel(tmp_path: Path, monkeypatch):
    import os
    from apiyakala import cli
    monkeypatch.setattr(cli, "yakala", lambda *a, **k: _kayit())
    eski = os.umask(0o022)
    try:
        kod = cli.main(["https://ornek.com/ara", "kitap", "--model", "yok", "--cikti", str(tmp_path), "--sessiz"])
    finally:
        os.umask(eski)
    assert kod == 0
    klasor = next(tmp_path.iterdir())
    assert oct(klasor.stat().st_mode & 0o777) == "0o700"
    for ad in ("kayit.json", "gizli.env", "ozet.json"):
        assert oct((klasor / ad).stat().st_mode & 0o777) == "0o600", ad


def test_bos_oran():
    from apiyakala.uret import bos_oran
    assert bos_oran('[{"ad": "a", "n": 1, "ham": {}}, {"ad": "b", "n": 2}]') == 0
    assert bos_oran('[{"ad": "a", "n": null, "m": null}]') == 2 / 3
    assert bos_oran('{"sonuclar": [{"a": null}]}') == 1
    assert bos_oran("düz metin") is None


def test_url_ve_tasinan_basliklar_maskelenir():
    from apiyakala.ayikla import Gizli, _basliklar, _url_maskele
    g = Gizli()
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcDEF123_-xyz"
    u = _url_maskele(f"https://kul:parola123@api.ornek.com/v1/{jwt}/liste?token=abc&sayfa=2#x", g)
    assert "parola123" not in u and "kul" not in u and jwt not in u and "abc" not in u.split("token=")[1][:4]
    assert u.startswith("https://api.ornek.com/v1/{{GIZLI_") and "sayfa=2" in u
    b = _basliklar({"referer": "https://www.ornek.com/ara?session_token=GIZLIDEGER99&q=kitap",
                    "origin": "https://www.ornek.com", "x-izleme": jwt}, g)
    assert "GIZLIDEGER99" not in json.dumps(b) and jwt not in json.dumps(b) and "q=kitap" in b["referer"]


def test_ozel_adli_anahtar_basligi_maskelenir():
    """Adı bilinen listede olmayan (X-Kirpi-Anahtar) ama değeri belirteç gibi duran başlık modele açık gitmez."""
    deger = "fdf19e8660ea4bcf197d29339932d16f"
    kayit = {"url": "https://a.com/", "hedef": "ilanlar", "istekler": [
        {"url": "https://a.com/api.php?islem=ilanlar&sayfa=1", "method": "GET", "durum": 200,
         "istek_baslik": {"X-Kirpi-Anahtar": deger, "Firma-Belirteci": "Zx81kq9PlmN2bv7TtyQw33Rr"},
         "yanit_tur": "application/json", "yanit_govde": json.dumps({"ilanlar": [{"baslik": "bisiklet"}]})}]}
    ozet, gizli = ayikla(kayit)
    metin = json.dumps(ozet, ensure_ascii=False)
    assert deger not in metin and "Zx81kq9PlmN2bv7TtyQw33Rr" not in metin
    assert deger in gizli.degerler


def test_islem_parametresi_ayri_uc_sayilir():
    assert yol_kalibi("https://a.com/api.php?islem=oturum") == "https://a.com/api.php?islem=oturum"
    assert yol_kalibi("https://a.com/api.php?islem=ilanlar&sayfa=2") == "https://a.com/api.php?islem=ilanlar"
    assert yol_kalibi("https://a.com/api.php?sayfa=2") == "https://a.com/api.php"
