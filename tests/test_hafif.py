"""Kum havuzu olmayan Windows/macOS için "hafif koruma" kipi: ek statik kurallar + ortamı sıfırdan kurulan,
trafiği zorunlu vekilden geçen süreç. Linux'ta sys.platform taklit edilerek sınanır."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from apiyakala import uret
from apiyakala.denetim import denetle

SERBEST = """import os, json, requests
from urllib.parse import urlencode
s = requests.Session()
r = requests.request("GET", "https://ornek.com/a?" + urlencode({"q": 1}), timeout=10)
a, b, c = os.environ.get("A"), os.environ["B"], os.getenv("C")
print(json.dumps({"var": "A" in os.environ}))
"""


def test_hafif_serbest_kod_gecer():
    assert denetle(SERBEST, "python", hafif=True) == []


@pytest.mark.parametrize("kotu", [
    "s = requests.Session(); s.trust_env = False",
    "s = requests.Session(); s.proxies = {}",
    "requests.get('https://x', proxies={})",
    "requests.get('https://x', **ayar)",
    "import http.client",
    "from http import client",
    "import urllib.request",
    "import urllib.parse\nurllib.request.urlopen('https://x')",
    "import logging",
    "import xml.etree.ElementTree",
    "requests.adapters.HTTPAdapter()",
    "requests.packages.urllib3.PoolManager()",
    "os.environ['HTTPS_PROXY'] = ''",
    "os.environ.pop('HTTPS_PROXY')",
    "os.environ.update(NO_PROXY='*')",
    "del os.environ['HTTPS_PROXY']",
    "e = os.environ",
])
def test_hafif_vekili_atlatan_yapilar_reddedilir(kotu):
    kod = "import os, requests\n" + kotu + "\n"
    assert denetle(kod, "python", hafif=True), kotu


def test_hafif_kurallari_linux_kum_havuzunda_uygulanmaz():
    assert denetle("import os, requests\nrequests.get('https://x', timeout=5)\n", "python") == []


def test_hafif_kipte_ortam_temiz_ve_trafik_vekilde(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(uret, "kum_havuzu", lambda: None)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("GERCEK_SIR", "ANA-SUREC-SIRRI-123")
    monkeypatch.delenv("APIYAKALA_HAFIF", raising=False)
    assert uret.koruma_kipi("python") is None  # izin yoksa çalıştırılmaz
    monkeypatch.setenv("APIYAKALA_HAFIF", "1")
    assert uret.koruma_kipi("python") == "hafif" and uret.koruma_kipi("js") is None
    f = tmp_path / "istemci.py"
    f.write_text(
        "import os, json, requests\n"
        "sonuc = {k: os.environ.get(k) for k in ('HTTPS_PROXY', 'NO_PROXY', 'GIZLI_1', 'GERCEK_SIR', 'HOME')}\n"
        "try:\n"
        "    requests.get('https://engelli.ornek/', timeout=10)\n"
        "    sonuc['istek'] = 'acik'\n"
        "except Exception as e:\n"
        "    sonuc['istek'] = 'kapali'\n"
        "print(json.dumps(sonuc))\n", encoding="utf-8")
    r = uret.calistir(f, "python", {"GIZLI_1": "GERCEKDEGER9"}, izinli={"izinli.ornek"})
    assert r.koruma == "hafif"
    assert r.returncode == 0, r.stderr
    import json
    o = json.loads(r.stdout)
    assert o["HTTPS_PROXY"] and o["HTTPS_PROXY"].startswith("http://127.0.0.1:")
    assert o["NO_PROXY"] == "" and o["GERCEK_SIR"] is None
    assert "GERCEKDEGER9" not in r.stdout and "ANA-SUREC-SIRRI" not in r.stdout
    assert Path(o["HOME"]).name == "_calisma"
    assert o["istek"] == "kapali" and any("engelli.ornek" in x for x in r.reddedilen)


def test_hafif_kipte_denetimden_gecmeyen_kod_calismaz(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(uret, "kum_havuzu", lambda: None)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("APIYAKALA_HAFIF", "1")
    isaret = tmp_path / "calisti.txt"
    f = tmp_path / "istemci.py"
    f.write_text("import os, requests\nos.environ['HTTPS_PROXY'] = ''\nprint('calisti')\n", encoding="utf-8")
    r = uret.calistir(f, "python", {}, izinli={"izinli.ornek"})
    assert r.returncode != 0 and "calisti" not in r.stdout and "hafif koruma denetimi" in r.stderr
    assert not isaret.exists()


def test_hafif_izin_yoksa_kod_calismaz(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(uret, "kum_havuzu", lambda: None)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("APIYAKALA_HAFIF", raising=False)
    f = tmp_path / "istemci.py"
    f.write_text("print('calisti')\n", encoding="utf-8")
    with pytest.raises(uret.KumHavuzuYok, match="--hafif"):
        uret.calistir(f, "python", {})
