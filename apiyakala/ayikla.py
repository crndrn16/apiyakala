"""Yakalanan trafikten işe yarar uç noktaları seçer, gizli değerleri maskeler.

Modele giden her şey bu modülden geçer: çerez, token, oturum ve anahtar değerleri
{{GIZLI_N}} yer tutucusuna çevrilir; gerçek değerler yalnız yerel gizli.env dosyasında kalır.
"""
from __future__ import annotations

import json
import re
import shlex
from collections import OrderedDict
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .gomulu import gomulu_json

GURULTU_ALAN = (
    "google-analytics", "googletagmanager", "doubleclick", "googlesyndication", "googleadservices",
    "google.com/ccm", "gstatic", "facebook.", "fbcdn", "connect.facebook", "hotjar", "clarity.ms",
    "sentry", "segment.", "mixpanel", "amplitude", "newrelic", "nr-data", "cloudflareinsights",
    "tiktok", "yandex", "criteo", "taboola", "outbrain", "adnxs", "bing.com", "linkedin",
    "twitter", "x.com/i/", "intercom", "zendesk", "onesignal", "pushwoosh", "datadoghq",
    "fullstory", "optimizely", "cookielaw", "onetrust", "cookiebot", "recaptcha", "hcaptcha",
    "insider", "useinsider", "telemetry.", "stats.", "metrics.", "adjust", "appsflyer", "branch.io", "pinterest", "snapchat",
)
GURULTU_YOL = (
    "/collect", "/analytics", "/track", "/pixel", "/beacon", "/log", "/metrics", "/telemetry",
    "/events", "/rum", "/gtag", "/ping", "/heartbeat", "/sockjs", "/favicon", "/isalive", "/health",
    "/healthz", "/status",
)
MAKS_PUAN_METIN = 300_000
STATIK_UZANTI = re.compile(r"\.(png|jpe?g|gif|webp|avif|svg|ico|css|woff2?|ttf|otf|mp4|webm|mp3|map|js)(\?|$)", re.I)
GUCLU = {"token", "auth", "authorization", "authentication", "session", "sess", "sid", "cookie", "secret",
         "password", "passwd", "pwd", "sig", "signature", "csrf", "xsrf", "bearer", "jwt", "otp", "apikey",
         "credential", "credentials", "nonce", "hmac", "ticket",
         # Türkçe ve yaygın diğer diller (ör. X-Kirpi-Anahtar, jeton, oturum)
         "anahtar", "jeton", "oturum", "sifre", "parola", "kimlik", "schluessel", "cle", "clave", "chiave"}
BIRLESIK = ("sessid", "sessionid", "sesskey", "sessiontoken", "csrftoken", "xsrftoken", "authtoken", "authkey",
            "accesstoken", "accesskey", "refreshtoken", "idtoken", "apitoken", "usertoken", "apikey", "apisecret",
            "clientsecret", "password", "passwd", "pwd", "secret", "bearer", "jwt", "credential", "privatekey")
# Eski geniş kalıp yedek olarak kalır; yalnız bilinen zararsız kelimeler ondan çıkarılır.
GENIS = re.compile(r"(auth|token|session|sess|cookie|secret|passw|pwd|sig|signature|csrf|xsrf|bearer|"
                   r"api[-_]?key|apikey|access[-_]?key|client[-_]?secret|jwt|otp)", re.I)
ZARARSIZ = re.compile(r"(authors?|authored|authority|authorities|authoring|design\w*|signals?|signage|"
                      r"assign\w*|consign\w*|resign\w*|insignia|signup|signin|signout|significant\w*|"
                      r"keywords?|monkeys?|hotkeys?|turkey|jockey|passengers?|passages?|compass|bypass\w*|"
                      r"passport|passive|output\w*|footprint|potpourri|hotpot|despot|spotify|"
                      r"essays?|sessile|obsession|possession\w*|tokenizer)", re.I)
ANAHTAR_ONU = {"api", "access", "secret", "private", "client", "auth", "subscription", "app", "license", "x"}


def _parcalar(ad: str) -> list[str]:
    return [p.lower() for p in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", ad or "")]


class _GizliAd:
    """Alan adı gizli bir değer taşıyor mu? Önce parça bazlı kontrol, sonra eski geniş kalıp
    (yalnız 'author', 'design' gibi bilinen zararsız kelimeler çıkarılarak). Şüphede maskele."""

    @staticmethod
    def search(ad: str) -> bool:
        p = _parcalar(ad)
        if not p:
            return False
        if any(x in GUCLU for x in p) or "".join(p) in GUCLU:
            return True
        duz = re.sub(r"[^a-z0-9]", "", ad.lower())
        if any(b in duz for b in BIRLESIK):
            return True
        if "key" in p and (len(p) == 1 or any(x in ANAHTAR_ONU for x in p)):
            return True
        # yedek: geniş kalıp, bilinen zararsız kelimeler silindikten sonra hâlâ eşleşiyorsa gizli say
        return bool(GENIS.search(ZARARSIZ.sub(" ", ad)))


GIZLI_AD = _GizliAd()
TASINAN_BASLIK = ("accept", "content-type", "accept-language", "origin", "referer", "x-requested-with")
ATILAN_BASLIK = ("user-agent", "sec-", "accept-encoding", "connection", "host", "content-length",
                 "priority", "upgrade-insecure", "cache-control", "pragma", "dnt", "te", ":")
KIMLIK = [
    (re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I), "{uuid}"),
    (re.compile(r"^\d+$"), "{id}"),
    (re.compile(r"^[0-9a-f]{16,}$", re.I), "{hex}"),
    (re.compile(r"^[A-Za-z0-9_-]{24,}$"), "{anahtar}"),
]


class Gizli:
    """Gizli değerleri yer tutucuya çevirir, aynı değer hep aynı adı alır."""

    def __init__(self):
        self.degerler: "OrderedDict[str, str]" = OrderedDict()  # değer -> ad
        self.aciklama: dict[str, str] = {}

    def maskele(self, deger: str, nereden: str) -> str:
        if not deger:
            return deger
        if deger not in self.degerler:
            ad = f"GIZLI_{len(self.degerler) + 1}"
            self.degerler[deger] = ad
            self.aciklama[ad] = nereden
        return "{{" + self.degerler[deger] + "}}"

    def metinde_maskele(self, metin: str | None) -> str | None:
        if not metin:
            return metin
        for deger, ad in sorted(self.degerler.items(), key=lambda kv: -len(kv[0])):
            if len(deger) >= 6:
                metin = metin.replace(deger, "{{" + ad + "}}")
        return metin

    def env_metni(self) -> str:
        satirlar = ["# apiyakala gizli değerleri: PAYLAŞMA, commit etme."]
        for deger, ad in self.degerler.items():
            aciklama = re.sub(r"[\x00-\x1f\x7f]+", " ", self.aciklama[ad])
            satirlar.append(f"# {aciklama}")
            temiz = re.sub(r"[\r\n]", "", deger)
            satirlar.append(f"{ad}={shlex.quote(temiz)}")
        return "\n".join(satirlar) + "\n"


def gurultu_mu(istek: dict) -> bool:
    url = istek["url"].lower()
    if not url.startswith("http"):
        return True
    alan_yol = url.split("?", 1)[0]
    if any(g in alan_yol for g in GURULTU_ALAN):
        return True
    yol = urlsplit(url).path
    if any(yol.endswith(g) or (g + "/") in yol for g in GURULTU_YOL):
        return True
    if STATIK_UZANTI.search(url):
        return True
    if istek.get("method") == "OPTIONS":
        return True
    return False


def json_mu(istek: dict):
    govde = istek.get("yanit_govde")
    if not govde:
        return None
    s = govde.lstrip()
    if s.startswith(")]}'"):
        s = s.split("\n", 1)[-1]
    if not s or s[0] not in "[{":
        return None
    try:
        return json.loads(s)
    except Exception:
        return None


ISLEM_PARAM = {"islem", "action", "act", "op", "operation", "method", "cmd", "command", "do", "task", "fn", "func", "route", "endpoint", "q_type", "mode"}


def yol_kalibi(url: str) -> str:
    p = urlsplit(url)
    parcalar = []
    for parca in p.path.split("/"):
        for desen, yerine in KIMLIK:
            if parca and desen.match(parca):
                parca = yerine
                break
        parcalar.append(parca)
    # Tek uçtan iş seçen siteler (api.php?islem=oturum / ?action=list): işlem parametresi ayrı uç sayılır,
    # yoksa oturum açan istek veri isteğiyle aynı gruba düşer ve model onu hiç görmez.
    islem = [f"{k}={v}" for k, v in parse_qsl(p.query) if k.lower() in ISLEM_PARAM and re.fullmatch(r"[\w.-]{1,40}", v)]
    return f"{p.scheme}://{p.netloc}{'/'.join(parcalar)}" + (f"?{islem[0]}" if islem else "")


def _kirp(veri, derinlik=0, dizi=2, metin=140):
    if derinlik > 6:
        return "…"
    if isinstance(veri, dict):
        cikti = {}
        for i, (k, v) in enumerate(veri.items()):
            if i >= 40:
                cikti["…"] = f"{len(veri) - 40} alan daha"
                break
            cikti[k] = _kirp(v, derinlik + 1, dizi, metin)
        return cikti
    if isinstance(veri, list):
        ornek = [_kirp(v, derinlik + 1, dizi, metin) for v in veri[:dizi]]
        if len(veri) > dizi:
            ornek.append(f"… toplam {len(veri)} öğe")
        return ornek
    if isinstance(veri, str) and len(veri) > metin:
        return veri[:metin] + "…"
    return veri


IC_JSON = "__json_dizgisi__"


def ic_json_ac(veri, derinlik=0):
    """JSON içinde metin olarak saklanmış JSON'u açar: {"a": "{\"b\":1}"} → {"a": {IC_JSON: {"b": 1}}}."""
    if derinlik > 12:
        return veri
    if isinstance(veri, dict):
        return {k: ic_json_ac(v, derinlik + 1) for k, v in veri.items()}
    if isinstance(veri, list):
        return [ic_json_ac(v, derinlik + 1) for v in veri]
    if isinstance(veri, str) and len(veri) > 40 and veri.lstrip()[:1] in "[{":
        try:
            return {IC_JSON: ic_json_ac(json.loads(veri), derinlik + 1)}
        except Exception:
            return veri
    return veri


def dizi_yollari(veri, en_cok: int = 8) -> list[dict]:
    """Verideki en büyük nesne dizilerinin yolları: büyük yanıtta modelin yönünü bulması için."""
    bulunan = []

    def gez(v, yol, derinlik):
        if derinlik > 14 or len(bulunan) > 3000:
            return
        if isinstance(v, list):
            if len(v) >= 3 and isinstance(v[0], (dict, list)):
                bulunan.append((len(v), yol))
            # kısa dizilerin (ör. sorgu listesi) her öğesine in; uzun veri dizilerinde ilk ikisi yeter
            for i, x in enumerate(v if len(v) <= 400 and derinlik < 6 else v[:2]):
                gez(x, f"{yol}[{i}]", derinlik + 1)
        elif isinstance(v, dict):
            for k, x in v.items():
                gez(x, f"{yol}.{k}" if yol else k, derinlik + 1)
    gez(veri, "", 0)
    bulunan.sort(key=lambda t: -t[0])
    cikti = []
    for boy, yol in bulunan[:en_cok]:
        hedef = veri
        try:
            for parca in re.findall(r"[^.\[\]]+|\[\d+\]", yol):
                hedef = hedef[int(parca[1:-1])] if parca.startswith("[") else hedef[parca]
            ornek = _kirp(hedef[0], derinlik=3, dizi=2, metin=80)
        except Exception:
            ornek = None
        cikti.append({"yol": yol or "(kök)", "uzunluk": boy, "ilk_oge": ornek})
    return cikti


def _kelimeler(metin: str) -> list[str]:
    return [k for k in re.findall(r"[0-9a-zçğıöşü]{3,}", (metin or "").lower().replace("i̇", "i"))]


def _dizi_say(veri, derinlik=0) -> int:
    if derinlik > 5:
        return 0
    if isinstance(veri, list):
        return len(veri) + sum(_dizi_say(v, derinlik + 1) for v in veri[:3])
    if isinstance(veri, dict):
        return sum(_dizi_say(v, derinlik + 1) for v in veri.values())
    return 0


def puanla(istek: dict, veri, hedef: str, site_alani: str) -> float:
    puan = 0.0
    alan = urlsplit(istek["url"]).netloc
    if site_alani and (alan == site_alani or alan.endswith("." + site_alani.split(".", 1)[-1])):
        puan += 2
    puan += min(len(istek.get("yanit_govde") or "") / 4000, 4)
    puan += min(_dizi_say(veri) / 10, 4)
    govde = (istek.get("yanit_govde") or "").lower()
    kelimeler = _kelimeler(hedef)
    puan += 1.5 * sum(1 for k in kelimeler if k in govde or k in istek["url"].lower())
    if "graphql" in istek["url"].lower():
        puan += 1
    if istek.get("durum", 200) >= 400:
        puan -= 5
    return round(puan, 2)


KIMLIK_DEGERI = re.compile(r"^(?:[0-9a-f]{16,}|[A-Za-z0-9+/_=.~-]{20,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]*)?)$", re.I)


def _kimlik_gibi(deger: str) -> bool:
    """Adı ne olursa olsun, değeri anahtar/belirteç gibi duran özel başlık gizli sayılır (şüphede maskele)."""
    d = (deger or "").strip()
    if len(d) < 16 or not KIMLIK_DEGERI.match(d):
        return False
    if re.fullmatch(r"\d+", d):
        return False
    return len(set(d)) >= 8


def _basliklar(baslik: dict, gizli: Gizli) -> dict:
    cikti = {}
    for ad, deger in (baslik or {}).items():
        a = ad.lower()
        gizli_mi = GIZLI_AD.search(ad) or GIZLI_AD.search(a)
        if any(a.startswith(x) for x in ATILAN_BASLIK):
            continue
        if a == "cookie":
            cikti["cookie"] = "; ".join(
                f"{c.split('=', 1)[0].strip()}={gizli.maskele(c.split('=', 1)[1], 'çerez ' + c.split('=', 1)[0].strip())}"
                for c in deger.split(";") if "=" in c)
        elif gizli_mi or a.startswith("x-") or (a not in TASINAN_BASLIK and a not in ("referer", "origin")
                                                 and _kimlik_gibi(deger)):
            gizli_mi = gizli_mi or _kimlik_gibi(deger)
            if not gizli_mi:
                cikti[a] = gizli.metinde_maskele(deger)
                continue
            sema = re.match(r"^(Bearer|Basic|Token|JWT)\s+(.+)$", deger, re.I)
            cikti[a] = (f"{sema.group(1)} {gizli.maskele(sema.group(2), f'başlık {a}')}" if sema
                        else gizli.maskele(deger, f"başlık {a}"))
        elif a in ("referer", "origin"):
            cikti[a] = _url_maskele(deger, gizli) if "://" in deger else gizli.metinde_maskele(deger)
        elif a in TASINAN_BASLIK:
            cikti[a] = gizli.metinde_maskele(deger)
    return cikti


# Yol parçasında anahtar benzeri değer: uzun hex/base64, JWT (eyJ….….…) ya da noktalı uzun belirteç
YOL_GIZLI = re.compile(r"[0-9a-f]{32,}|[A-Za-z0-9_-]{32,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]*)?|"
                       r"[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|[A-Za-z0-9+/=_.~-]{48,}")


def _url_maskele(url: str, gizli: Gizli) -> str:
    """Kullanıcı:parola kısmı atılır, gizli yol parçaları ve sorgu değerleri maskelenir, parça (#) atılır;
    sonunda bilinen gizli değerler metnin her yerinde maskelenir."""
    p = urlsplit(url)
    if p.username or p.password:
        gizli.maskele(p.password or p.username or "", "url kullanıcı bilgisi")
    netloc = (p.hostname or "") + (f":{p.port}" if p.port else "")
    if p.hostname and ":" in p.hostname:
        netloc = f"[{p.hostname}]" + (f":{p.port}" if p.port else "")
    parcalar = []
    for parca in p.path.split("/"):
        if parca and YOL_GIZLI.fullmatch(parca):
            parca = gizli.maskele(parca, "yol parçası")
        parcalar.append(parca)
    sorgu = [(k, gizli.maskele(v, f"sorgu {k}") if GIZLI_AD.search(k) and v else v)
             for k, v in parse_qsl(p.query, keep_blank_values=True)]
    sonuc = urlunsplit((p.scheme, netloc, "/".join(parcalar), urlencode(sorgu, safe="{}"), ""))
    return gizli.metinde_maskele(sonuc)


def _veri_maskele(v, gizli: Gizli, nereden: str, anahtar: str = ""):
    """JSON verisinde adı gizli görünen alanların değerlerini maskeler."""
    if isinstance(v, dict):
        return {k: _veri_maskele(x, gizli, nereden, k) for k, x in v.items()}
    if isinstance(v, list):
        return [_veri_maskele(x, gizli, nereden, anahtar) for x in v]
    if isinstance(v, (str, int)) and not isinstance(v, bool) and anahtar and GIZLI_AD.search(anahtar) and str(v):
        return gizli.maskele(str(v), f"{nereden} alanı {anahtar}")
    return v


def _govde_maskele(govde: str | None, gizli: Gizli) -> str | None:
    if not govde:
        return govde
    try:
        veri = json.loads(govde)
    except Exception:
        if "=" in govde and not govde.lstrip().startswith("<"):  # form-urlencoded
            alanlar = parse_qsl(govde, keep_blank_values=True)
            if alanlar:
                return urlencode([(k, gizli.maskele(v, f"form alanı {k}") if GIZLI_AD.search(k) and v else v)
                                  for k, v in alanlar], safe="{}")[:3000]
        return gizli.metinde_maskele(govde[:3000])
    return json.dumps(_veri_maskele(veri, gizli, "gövde"), ensure_ascii=False)[:3000]


def ayikla(kayit: dict, en_cok: int = 8) -> tuple[dict, Gizli]:
    """Kayıttan modele gönderilecek maskeli özeti üretir."""
    gizli = Gizli()
    site_alani = urlsplit(kayit.get("son_url") or kayit.get("url") or "").netloc
    gruplar: "OrderedDict[str, dict]" = OrderedDict()
    toplam = elenen = 0
    ikili: dict[str, int] = {}
    for istek in kayit["istekler"]:
        toplam += 1
        if gurultu_mu(istek):
            elenen += 1
            continue
        veri = json_mu(istek)
        if veri is not None:
            veri = ic_json_ac(veri)
        tur = (istek.get("yanit_tur") or "").lower()
        if veri is None and "html" in tur and istek.get("yanit_govde"):
            for kaynak, gveri in gomulu_json(istek["yanit_govde"])[:4]:
                gveri = ic_json_ac(gveri)
                anahtar = f"SAYFA {yol_kalibi(istek['url'])} → {kaynak}"
                sahte = dict(istek, yanit_govde=json.dumps(gveri, ensure_ascii=False)[:MAKS_PUAN_METIN])
                g = gruplar.setdefault(anahtar, {"ornekler": [], "puan": 0.0, "gomulu": kaynak})
                g["ornekler"].append((sahte, gveri))
                g["puan"] = max(g["puan"], puanla(sahte, gveri, kayit.get("hedef", ""), site_alani))
            continue
        if veri is None and ("octet-stream" in tur or "protobuf" in tur):
            ikili.setdefault(f"{istek['method']} {yol_kalibi(istek['url'])}", istek.get("durum"))
            continue
        if veri is None and "graphql" not in istek["url"].lower():
            elenen += 1
            continue
        anahtar = f"{istek['method']} {yol_kalibi(istek['url'])}"
        p = puanla(istek, veri, kayit.get("hedef", ""), site_alani)
        g = gruplar.setdefault(anahtar, {"ornekler": [], "puan": 0.0})
        g["ornekler"].append((istek, veri))
        g["puan"] = max(g["puan"], p)
    sirali = sorted(gruplar.items(), key=lambda kv: -kv[1]["puan"])[:en_cok]
    uclar = []
    for anahtar, g in sirali:
        istek, veri = max(g["ornekler"], key=lambda iv: len(iv[0].get("yanit_govde") or ""))
        sorgu_ornekleri = sorted({tuple(sorted(k for k, _ in parse_qsl(urlsplit(i["url"]).query)))
                                  for i, _ in g["ornekler"]})
        gomulu = g.get("gomulu")
        uclar.append({
            "uc": anahtar,
            "tur": "gomulu_html" if gomulu else "json_api",
            "not": (f"Veri ayrı bir API'den değil, bu sayfanın HTML'indeki {gomulu} bloğundan geliyor: "
                    "sayfayı indirip bloğu ayrıştır." if gomulu else None),
            "puan": g["puan"],
            "tekrar": len(g["ornekler"]),
            "kaynak_tur": istek.get("kaynak_tur"),
            "ornek_url": _url_maskele(istek["url"], gizli),
            "gorulen_sorgu_alanlari": [list(s) for s in sorgu_ornekleri][:5],
            "istek_baslik": _basliklar(istek.get("istek_baslik"), gizli),
            "istek_govde": _govde_maskele(istek.get("istek_govde"), gizli),
            "durum": istek.get("durum"),
            "yanit_ornegi": (_kirp(_veri_maskele(veri, gizli, "yanıt")) if veri is not None
                             else gizli.metinde_maskele((istek.get("yanit_govde") or "")[:1500])),
            "buyuk_diziler": dizi_yollari(_veri_maskele(veri, gizli, "yanıt")) if veri is not None else [],
        })
    # maskelenen değerler yanıt örneklerinde de geçiyorsa onları da gizle
    for u in uclar:
        u["yanit_ornegi"] = json.loads(gizli.metinde_maskele(json.dumps(u["yanit_ornegi"], ensure_ascii=False)) or "null")
    ozet = {
        "site": _url_maskele(kayit.get("url") or "", gizli) or None,
        "son_url": _url_maskele(kayit.get("son_url") or "", gizli) or None,
        "hedef": kayit.get("hedef", ""),
        "istatistik": {"yakalanan": toplam, "elenen": elenen, "uc_grubu": len(gruplar), "secilen": len(uclar)},
        "uclar": uclar,
        "ikili_uclar": [{"uc": k, "durum": v, "not": "ikili/protobuf yanıt; gövde çözülmedi"} for k, v in list(ikili.items())[:6]],
        "gizli_adlari": dict(gizli.aciklama),
    }
    return ozet, gizli
