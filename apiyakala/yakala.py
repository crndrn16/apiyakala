"""Siteyi başsız tarayıcıyla gezer, XHR/fetch trafiğini kaydeder.

Kayıt biçimi (kayit.json): {"url", "hedef", "zaman", "istekler": [ {method, url, istek_baslik,
istek_govde, durum, yanit_baslik, yanit_tur, yanit_govde, kaynak_tur} ]}
HAR dosyası da aynı biçime çevrilebilir (har_oku).
"""
from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path

MAKS_GOVDE = 400_000  # bayt; daha büyük yanıtlar kırpılır
MAKS_HTML = 4_000_000  # ana sayfa HTML'i (gömülü JSON için)
METIN_TURLERI = ("json", "javascript", "text", "xml", "graphql", "x-www-form-urlencoded")
DAHA_FAZLA = re.compile(r"^\s*(daha fazla( göster| yükle)?|devamını (gör|yükle)|tümünü gör|load more|show more|see more|view more)\s*$", re.I)
ARA_SECICI = (
    "input[type=search]",
    "input[name*=search i]", "input[name*=query i]", "input[name=q]",
    "input[placeholder*=ara i]", "input[placeholder*=search i]", "input[aria-label*=ara i]",
    "input[aria-label*=search i]",
)


def _metin_mi(tur: str) -> bool:
    tur = (tur or "").lower()
    return any(t in tur for t in METIN_TURLERI)


def _kaydet_yanit(yanit, liste: list) -> None:
    istek = yanit.request
    tur = istek.resource_type
    yanit_tur = yanit.headers.get("content-type", "")
    if tur not in ("xhr", "fetch", "document", "other") and not _metin_mi(yanit_tur):
        return
    if tur == "document" and "json" not in yanit_tur:
        govde = None  # alt çerçeveler gövdesiz; ana sayfa HTML'i gömülü JSON için tutulur
        try:
            ana = istek.frame == istek.frame.page.main_frame
        except Exception:
            ana = False
        if "html" in yanit_tur and ana:
            try:
                govde = yanit.body()[:MAKS_HTML].decode("utf-8", "replace")
            except Exception:
                govde = None
    else:
        try:
            ham = yanit.body()
        except Exception:
            ham = b""
        if len(ham) > MAKS_GOVDE:
            ham = ham[:MAKS_GOVDE]
        govde = ham.decode("utf-8", "replace") if _metin_mi(yanit_tur) or not ham else None
    try:
        istek_baslik = istek.all_headers()
    except Exception:
        istek_baslik = dict(istek.headers)
    liste.append({
        "method": istek.method,
        "url": istek.url,
        "istek_baslik": istek_baslik,
        "istek_govde": istek.post_data,
        "durum": yanit.status,
        "yanit_baslik": dict(yanit.headers),
        "yanit_tur": yanit_tur,
        "yanit_govde": govde,
        "kaynak_tur": tur,
    })


def _ara(sayfa, kelime: str, log) -> bool:
    for secici in ARA_SECICI:
        kutu = sayfa.locator(secici).first
        try:
            if kutu.count() and kutu.is_visible():
                kutu.click(timeout=3000)
                kutu.fill(kelime, timeout=3000)
                kutu.press("Enter")
                log(f"  arama kutusuna yazıldı: {kelime!r} ({secici})")
                return True
        except Exception:
            continue
    log("  arama kutusu bulunamadı")
    return False


def _tikla_metin(sayfa, metin: str, log) -> bool:
    try:
        hedef = sayfa.get_by_text(metin, exact=False).first
        if hedef.count() and hedef.is_visible():
            hedef.click(timeout=4000)
            log(f"  tıklandı: {metin!r}")
            return True
    except Exception:
        pass
    return False


def _bekle(sayfa, ms: int) -> None:
    try:
        sayfa.wait_for_load_state("networkidle", timeout=ms)
    except Exception:
        sayfa.wait_for_timeout(min(ms, 1500))


def _adres_denetle(url: str) -> None:
    """Başlangıç adresi yerel/özel ağa çıkıyorsa tarayıcıyı hiç açma (vekil zaten engeller; erken ve net hata)."""
    from urllib.parse import urlsplit
    from .vekil import Reddedildi, coz
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError(f"yalnız http(s) adresi: {url}")
    try:
        coz(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except Reddedildi as e:
        raise ValueError(f"bu adrese gidilmez ({e})") from None


def yakala(url: str, hedef: str = "", ara: str | None = None, tikla: list[str] | None = None,
           sure: int = 20, cerez_dosyasi: str | None = None, goster: bool = False, log=print) -> dict:
    """URL'yi aç, otomatik gez, trafiği döndür."""
    from playwright.sync_api import sync_playwright
    from .vekil import Vekil

    _adres_denetle(url)
    istekler: list = []
    bas = time.time()
    # Tüm trafik (yönlendirmeler, alt kaynaklar, websocket dahil) yerel/özel ağı reddeden vekilden geçer.
    # Chromium localhost'u varsayılan olarak vekilsiz açar: "<-loopback>" bunu kapatır.
    with Vekil() as vekil, sync_playwright() as p:
        tarayici = p.chromium.launch(
            headless=not goster,
            proxy={"server": vekil.adres, "bypass": "<-loopback>"},
            args=["--disable-blink-features=AutomationControlled",
                  "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                  "--disable-features=WebRtcHideLocalIpsWithMdns"])
        baglam = tarayici.new_context(
            locale="tr-TR",
            viewport={"width": 1366, "height": 900},
            user_agent=("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/146.0.0.0 Safari/537.36"),
        )
        if cerez_dosyasi:
            baglam.add_cookies(json.loads(Path(cerez_dosyasi).read_text(encoding="utf-8")))
        sayfa = baglam.new_page()
        sayfa.on("response", lambda y: _kaydet_yanit(y, istekler))
        log(f"açılıyor: {url}")
        try:
            sayfa.goto(url, wait_until="domcontentloaded", timeout=45000)
        except Exception as e:
            log(f"  uyarı: sayfa tam açılmadı ({e.__class__.__name__}), devam")
        _bekle(sayfa, 8000)
        for metin in ("Kabul", "Tümünü kabul", "Accept all", "Accept", "Tamam", "Anladım"):
            if _tikla_metin(sayfa, metin, lambda *_: None):
                log(f"  çerez penceresi kapatıldı ({metin})")
                break
        if ara:
            if _ara(sayfa, ara, log):
                _bekle(sayfa, 8000)
        for metin in tikla or []:
            if not _tikla_metin(sayfa, metin, log):
                log(f"  bulunamadı: {metin!r}")
            _bekle(sayfa, 5000)
        # kaydırarak tembel yüklenen veriyi tetikle, "daha fazla" düğmelerini dene
        bitis = bas + sure
        tur = 0
        while time.time() < bitis and tur < 12:
            tur += 1
            sayfa.mouse.wheel(0, 2200)
            sayfa.wait_for_timeout(900)
            if tur % 3 == 0:
                for rol in ("button", "link"):
                    try:
                        dugme = sayfa.get_by_role(rol, name=DAHA_FAZLA).first
                        if dugme.count() and dugme.is_visible():
                            dugme.click(timeout=3000)
                            log("  'daha fazla' düğmesine basıldı")
                            break
                    except Exception:
                        continue
            _bekle(sayfa, 2500)
        son_url = sayfa.url
        tarayici.close()
    if vekil.reddedilen:
        log(f"  vekil {len(vekil.reddedilen)} isteği geçirmedi (yerel/özel ağ ya da çözülemeyen ad), "
            f"ör. {vekil.reddedilen[0]}")
    log(f"  {len(istekler)} yanıt yakalandı ({time.time() - bas:.0f} sn)")
    return {"url": url, "son_url": son_url, "hedef": hedef, "zaman": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "istekler": istekler}


def har_oku(yol: str, hedef: str = "") -> dict:
    """Tarayıcıdan dışa aktarılmış HAR dosyasını kayıt biçimine çevirir."""
    har = json.loads(Path(yol).read_text(encoding="utf-8"))
    istekler = []
    for g in har.get("log", {}).get("entries", []):
        rq, rs = g.get("request", {}), g.get("response", {})
        icerik = rs.get("content", {})
        metin = icerik.get("text")
        if metin and icerik.get("encoding") == "base64":
            try:
                metin = base64.b64decode(metin).decode("utf-8", "replace")
            except Exception:
                metin = None
        tur = icerik.get("mimeType", "")
        istekler.append({
            "method": rq.get("method", "GET"),
            "url": rq.get("url", ""),
            "istek_baslik": {h["name"].lower(): h["value"] for h in rq.get("headers", [])},
            "istek_govde": (rq.get("postData") or {}).get("text"),
            "durum": rs.get("status", 0),
            "yanit_baslik": {h["name"].lower(): h["value"] for h in rs.get("headers", [])},
            "yanit_tur": tur,
            "yanit_govde": metin[:MAKS_GOVDE] if metin else None,
            "kaynak_tur": g.get("_resourceType", "xhr"),
        })
    ilk = istekler[0]["url"] if istekler else ""
    return {"url": ilk, "son_url": ilk, "hedef": hedef, "zaman": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "istekler": istekler}
