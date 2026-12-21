"""Kum havuzu vekilinin TLS'i açan katmanı: her istek tek tek görülür ve denetlenir.

- Her çalıştırmada yeni, geçici bir CA üretilir. Özel anahtar yalnız bellekte durur, diske yazılmaz.
  CA, ad kısıtlamasıyla (NameConstraints) yalnız izinli adlar için sertifika verebilir. Kum havuzuna
  yalnız CA sertifikası (genel kısım) verilir.
- İç isteğin Host başlığı = TLS SNI = CONNECT adı olmalıdır (domain fronting yok).
- Üretilen kod gerçek gizli değerleri HİÇ görmez. Ortamında her değer yerine rastgele bir yer tutucu
  vardır. Vekil, yer tutucuyu gerçek değerle yalnız o değerin yakalandığı uca giden istekte değiştirir.
  Uç: aynı yöntem + aynı host + aynı yol öneki. Başka bir uca giden istekte yer tutucu (ya da gerçek
  değer) geçerse istek reddedilir. Yanıtlarda gerçek değer görülürse yer tutucuya çevrilir; kod da
  model de gerçek değeri göremez.
- Asıl siteye giden bağlantıda gerçek sertifika doğrulaması yapılır (certifi, yoksa sistem deposu).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import secrets
import socket
import ssl
import tempfile
import threading
import time
import zlib
from dataclasses import dataclass, field
from urllib.parse import unquote, quote, quote_plus, urlsplit

AZAMI_YANIT = 30_000_000


class MitmRed(Exception):
    pass


def uc_oneki(yol: str) -> str:
    """Yakalanan yolun, son parça ve ilk değişken parçadan (id, {{GIZLI}}, *, uzun belirteç) öncesi."""
    parcalar = (yol or "/").split("?", 1)[0].split("/")[1:-1]  # son parça atılır
    onek = []
    for p in parcalar:
        if not p or "{" in p or "*" in p or re.fullmatch(r"\d{3,}|[0-9a-f]{12,}|[A-Za-z0-9_-]{24,}", p):
            break
        onek.append(p)
    return "/" + "".join(x + "/" for x in onek)


@dataclass
class GizliKural:
    ad: str
    gercek: str
    yer_tutucu: str = ""
    baglar: set = field(default_factory=set)  # {(YÖNTEM, şema, host, port, yol_öneki)}

    def __post_init__(self):
        if not self.yer_tutucu:
            # yalnız harf/rakam: URL, başlık, JSON ve form içinde kodlanmadan aynen kalır
            self.yer_tutucu = "apiyakalaYT" + secrets.token_hex(12) + self.ad.replace("_", "")

    def izinli(self, yontem: str, sema: str, host: str, port: int, yol: str) -> bool:
        """Yöntem, şema (https değeri düz http'ye inmez), host, port ve yol öneki (parça sınırında) aynı olmalı.
        Yol normalleştirmeye açık biçimler (.., %2e, %2f, %5c, \\, //) hiç kabul edilmez."""
        yol = yol.split("?", 1)[0] or "/"
        if not yol_guvenli(yol):
            return False
        return any(yontem == y and sema == s and host == h and port == p and yol.startswith(o)
                   for y, s, h, p, o in self.baglar)

    def bicimler(self) -> list[str]:
        """Gerçek değerin istekte/yanıtta görülebileceği biçimler: ham, URL/form kodlu (büyük/küçük onaltılık),
        JSON kaçışlı, base64 ve base64url (dolgulu/dolgusuz), hex (büyük/küçük)."""
        import base64
        v = self.gercek
        ham = v.encode("utf-8")
        adaylar = [v, quote(v, safe=""), quote_plus(v), json.dumps(v)[1:-1], ham.hex(), ham.hex().upper()]
        adaylar += [re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), x) for x in adaylar[1:3]]
        for b64 in (base64.b64encode(ham).decode(), base64.urlsafe_b64encode(ham).decode()):
            adaylar += [b64, b64.rstrip("=")]
        return [b for b in dict.fromkeys(adaylar) if b and len(b) >= 3]


def yol_guvenli(yol: str) -> bool:
    """Bağlı uç denetimi için yol hilelerini reddeder; çok katmanlı kodlama (%252e…) her katmanda denetlenir."""
    katman = yol
    for _ in range(4):
        kucuk = katman.lower()
        if any(x in kucuk for x in ("%2e", "%2f", "%5c", "%00", "\\", "//", "\x00")):
            return False
        if any(p in (".", "..") for p in katman.split("/")):
            return False
        cozulmus = unquote(katman)
        if cozulmus == katman:
            return True
        katman = cozulmus
    return False  # dörtten fazla kodlama katmanı: meşru değil


def gizli_kurallari(kayit: dict, gizli_env: dict, izinli_mi) -> list[GizliKural]:
    """Her gizli değer için, tarayıcının o değeri İSTEKTE gönderdiği uçlar (yöntem+host+önek)."""
    kurallar = []
    for ad, deger in gizli_env.items():
        if not deger or len(deger) < 3:
            continue
        k = GizliKural(ad, deger)
        bicimler = k.bicimler()
        for istek in kayit.get("istekler", []):
            u = urlsplit(istek.get("url") or "")
            host = (u.hostname or "").lower()
            if not host or not izinli_mi(host):
                continue
            metin = (istek.get("url") or "") + "\n" + json.dumps(istek.get("istek_baslik") or {}, ensure_ascii=False) \
                + "\n" + (istek.get("istek_govde") or "")
            if any(b in metin for b in bicimler):
                sema = (u.scheme or "https").lower()
                port = u.port or (443 if sema == "https" else 80)
                k.baglar.add(((istek.get("method") or "GET").upper(), sema, host, port, uc_oneki(u.path)))
        if k.baglar:
            kurallar.append(k)
    return kurallar


class Sertifikaci:
    """Geçici CA (anahtar bellekte) + istek üzerine ad başına yaprak sertifika."""

    def __init__(self, izinli_adlar: set[str]):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
        self._x509, self._hashes, self._ser, self._ec, self._oid = x509, hashes, serialization, ec, NameOID
        self._anahtar = ec.generate_private_key(ec.SECP256R1())
        simdi = datetime.datetime.now(datetime.timezone.utc)
        ad = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"apiyakala gecici CA {secrets.token_hex(4)}")])
        izin = [x509.DNSName(a.lstrip(".")) for a in sorted(izinli_adlar)]
        self.ca = (x509.CertificateBuilder().subject_name(ad).issuer_name(ad)
                   .public_key(self._anahtar.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(simdi - datetime.timedelta(minutes=5))
                   .not_valid_after(simdi + datetime.timedelta(hours=2))
                   .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                   .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False,
                                                key_encipherment=False, data_encipherment=False, key_agreement=False,
                                                key_cert_sign=True, crl_sign=True, encipher_only=False,
                                                decipher_only=False), critical=True)
                   .add_extension(x509.NameConstraints(permitted_subtrees=izin, excluded_subtrees=None)
                                  if izin else x509.BasicConstraints(ca=True, path_length=0), critical=True)
                   # Python 3.13+ VERIFY_X509_STRICT: SKI/AKI olmadan zincir reddedilir
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(self._anahtar.public_key()),
                                  critical=False)
                   .sign(self._anahtar, hashes.SHA256()))
        self.ca_pem = self.ca.public_bytes(serialization.Encoding.PEM)
        self._dizin = tempfile.mkdtemp(prefix="apiyakala-yaprak-")  # 700; yaprak anahtarları, iş bitince silinir
        self._baglamlar: dict[str, ssl.SSLContext] = {}
        self._kilit = threading.Lock()

    def baglam(self, host: str) -> ssl.SSLContext:
        with self._kilit:
            if host in self._baglamlar:
                return self._baglamlar[host]
            x509, ser = self._x509, self._ser
            anahtar = self._ec.generate_private_key(self._ec.SECP256R1())
            simdi = datetime.datetime.now(datetime.timezone.utc)
            sert = (x509.CertificateBuilder()
                    .subject_name(x509.Name([x509.NameAttribute(self._oid.COMMON_NAME, host)]))
                    .issuer_name(self.ca.subject).public_key(anahtar.public_key())
                    .serial_number(x509.random_serial_number())
                    .not_valid_before(simdi - datetime.timedelta(minutes=5))
                    .not_valid_after(simdi + datetime.timedelta(hours=2))
                    .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
                    .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                    .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                    .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False,
                                                 key_encipherment=False, data_encipherment=False, key_agreement=False,
                                                 key_cert_sign=False, crl_sign=False, encipher_only=False,
                                                 decipher_only=False), critical=True)
                    .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(self._anahtar.public_key()),
                                   critical=False)
                    .add_extension(x509.SubjectKeyIdentifier.from_public_key(anahtar.public_key()), critical=False)
                    .sign(self._anahtar, self._hashes.SHA256()))
            yol = os.path.join(self._dizin, secrets.token_hex(8) + ".pem")
            fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(anahtar.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))
                f.write(sert.public_bytes(ser.Encoding.PEM))
            b = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            b.minimum_version = ssl.TLSVersion.TLSv1_2
            b.load_cert_chain(yol)
            os.unlink(yol)
            b.set_alpn_protocols(["http/1.1"])
            self._baglamlar[host] = b
            return b

    def kapat(self):
        import shutil
        shutil.rmtree(self._dizin, ignore_errors=True)
        self._anahtar = None


def ust_baglami() -> ssl.SSLContext:
    """Asıl siteye: gerçek sertifika doğrulaması (certifi varsa onunla)."""
    try:
        import certifi
        b = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        b = ssl.create_default_context()
    b.set_alpn_protocols(["http/1.1"])
    return b


# --- HTTP/1.1 ayrıştırma (sıkı) -------------------------------------------------------------------
BASLIK_SATIRI = re.compile(r"([!#$%&'*+.^_`|~0-9A-Za-z-]+):([\t\x20-\x7e\x80-\xff]*)")
ATLA = {"host", "connection", "keep-alive", "upgrade", "te", "trailer", "proxy-connection", "expect",
        "accept-encoding", "content-length", "transfer-encoding", "proxy-authorization"}


def _bas_oku(s, eldeki: bytes, sinir: int = 65536) -> tuple[bytes, bytes]:
    while b"\r\n\r\n" not in eldeki:
        parca = s.recv(65536)
        if not parca:
            raise MitmRed("bağlantı başlık bitmeden kapandı")
        eldeki += parca
        if len(eldeki) > sinir:
            raise MitmRed("başlık çok büyük")
    bas, _, kalan = eldeki.partition(b"\r\n\r\n")
    return bas, kalan


def istek_oku(s, eldeki: bytes = b"") -> tuple[str, str, list[tuple[str, str]], bytes, bool]:
    """(yöntem, hedef, başlıklar, gövde, 100-continue istendi mi)."""
    bas, kalan = _bas_oku(s, eldeki)
    satirlar = bas.decode("latin-1").split("\r\n")
    m = re.fullmatch(r"([A-Z]{3,10}) (\S+) HTTP/1\.[01]", satirlar[0])
    if not m:
        raise MitmRed("geçersiz istek satırı")
    yontem, hedef = m.groups()
    basliklar, uzunluklar, bekle = [], [], False
    for satir in satirlar[1:]:
        b = BASLIK_SATIRI.fullmatch(satir)
        if not b:
            raise MitmRed("geçersiz başlık satırı")
        ad, deger = b.group(1), b.group(2).strip()
        a = ad.lower()
        if a == "transfer-encoding":
            raise MitmRed("parçalı (chunked) istek gövdesi desteklenmez")
        if a == "content-length":
            if not deger.isdigit():
                raise MitmRed("geçersiz Content-Length")
            uzunluklar.append(int(deger))
        if a == "expect" and deger.lower() == "100-continue":
            bekle = True
        basliklar.append((ad, deger))
    if len(uzunluklar) > 1:
        raise MitmRed("birden çok Content-Length")
    uzunluk = uzunluklar[0] if uzunluklar else 0
    if uzunluk > 50_000_000:
        raise MitmRed("istek gövdesi çok büyük")
    if bekle and len(kalan) < uzunluk:
        s.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
    while len(kalan) < uzunluk:
        parca = s.recv(65536)
        if not parca:
            raise MitmRed("gövde eksik")
        kalan += parca
    return yontem, hedef, basliklar, kalan[:uzunluk], bekle


def _yanit_oku(s, yontem: str) -> tuple[str, list[tuple[str, str]], bytes]:
    bas, kalan = _bas_oku(s, b"", 262144)
    satirlar = bas.decode("latin-1").split("\r\n")
    durum = satirlar[0]
    basliklar = [(l.split(":", 1)[0].strip(), l.split(":", 1)[1].strip()) for l in satirlar[1:] if ":" in l]
    kod = int(durum.split(" ", 2)[1]) if len(durum.split(" ")) > 1 and durum.split(" ")[1].isdigit() else 0
    adlar = {a.lower(): d for a, d in basliklar}
    if yontem == "HEAD" or kod in (204, 304) or 100 <= kod < 200:
        return durum, basliklar, b""
    if "chunked" in adlar.get("transfer-encoding", "").lower():
        govde = b""
        while True:
            while b"\r\n" not in kalan:
                if len(kalan) > 1024:
                    raise MitmRed("parça boyu satırı çok uzun")
                kalan += _al(s)
            satir, _, kalan = kalan.partition(b"\r\n")
            boy = satir.split(b";")[0].strip()
            # Bazı yük dengeleyiciler (ör. NetScaler) boyu baştaki sıfırlarla yazar: 000000008a25
            if len(satir) > 1024 or not re.fullmatch(rb"0*[0-9a-fA-F]{1,8}", boy):
                raise MitmRed("geçersiz parça boyu")
            n = int(boy, 16)
            if n == 0:
                break
            if n > AZAMI_YANIT - len(govde):  # okumadan önce sınır
                raise MitmRed("yanıt çok büyük")
            while len(kalan) < n + 2:
                kalan += _al(s)
            govde += kalan[:n]
            kalan = kalan[n + 2:]
    elif "content-length" in adlar:
        n = int(adlar["content-length"])
        if n > AZAMI_YANIT:
            raise MitmRed("yanıt çok büyük")
        govde = kalan
        while len(govde) < n:
            govde += _al(s)
        govde = govde[:n]
    else:
        govde = kalan
        while True:
            try:
                parca = s.recv(65536)
            except (OSError, ssl.SSLError):
                break
            if not parca:
                break
            govde += parca
            if len(govde) > AZAMI_YANIT:
                raise MitmRed("yanıt çok büyük")
    kodlama = adlar.get("content-encoding", "").lower().strip()
    if kodlama in ("gzip", "x-gzip", "deflate"):
        govde = _ac(govde, 47 if "gzip" in kodlama else 15) if govde else govde
    elif kodlama not in ("", "identity"):
        raise MitmRed(f"desteklenmeyen yanıt kodlaması: {kodlama}")
    return durum, basliklar, govde


def _ac(veri: bytes, wbits: int) -> bytes:
    """Sınırlı açma: çıktı AZAMI_YANIT'ı geçerse durur (sıkıştırma bombası)."""
    d = zlib.decompressobj(wbits)
    cikti = d.decompress(veri, AZAMI_YANIT + 1)
    if len(cikti) > AZAMI_YANIT or d.unconsumed_tail:
        raise MitmRed("açılmış yanıt çok büyük")
    return cikti


def _al(s) -> bytes:
    parca = s.recv(65536)
    if not parca:
        raise MitmRed("yanıt eksik")
    return parca


def _degistir(metin: bytes, kurallar: list[GizliKural], yon: str, govde_turu: str = "") -> bytes:
    """yon='gerceke': yer tutucu → gerçek (yerine uygun kodlamayla); 'tutucuya': gerçek biçimler → yer tutucu."""
    for k in kurallar:
        if yon == "gerceke":
            if govde_turu == "url":
                hedef = quote(k.gercek, safe="")
            elif govde_turu == "form":
                hedef = quote_plus(k.gercek)
            elif govde_turu == "json":
                hedef = json.dumps(k.gercek)[1:-1]
            else:
                hedef = k.gercek
            metin = metin.replace(k.yer_tutucu.encode(), hedef.encode("utf-8"))
        else:
            for b in sorted(k.bicimler(), key=len, reverse=True):
                metin = metin.replace(b.encode("utf-8"), k.yer_tutucu.encode())
    return metin


def http_isle(istemci, host: str, port: int, tls: bool, kurallar: list[GizliKural], baglan, ust_tls: ssl.SSLContext,
              kayit_red, eldeki: bytes = b"", ilk_hedef_mutlak: bool = False) -> None:
    """Tek bir isteği okur, denetler, asıl sunucuya iletir, yanıtı temizleyip döndürür, bağlantıyı kapatır."""
    try:
        yontem, hedef, basliklar, govde, _ = istek_oku(istemci, eldeki)
        if ilk_hedef_mutlak:
            u = urlsplit(hedef)
            if u.scheme != "http" or (u.hostname or "").lower() != host:
                raise MitmRed("istek satırındaki ad CONNECT/denetlenen adla uyuşmuyor")
            yol = (u.path or "/") + (f"?{u.query}" if u.query else "")
        else:
            if not hedef.startswith("/"):
                raise MitmRed("TLS içinde yalnız köken biçimli istek (/yol)")
            yol = hedef
        ic_host = next((d for a, d in basliklar if a.lower() == "host"), None)
        if ic_host is not None:
            h = ic_host.strip().lower()
            h = h[:-len(f":{port}")] if h.endswith(f":{port}") else h
            if h.strip("[]").rstrip(".") != host:
                raise MitmRed(f"iç Host ({ic_host}) bağlantı adıyla ({host}) uyuşmuyor")
        # gizli değerler: yer tutucu ya da gerçek değer yalnız bağlı uca
        ham = (yol + "\n" + "\n".join(f"{a}: {d}" for a, d in basliklar)).encode("utf-8", "replace") + b"\n" + govde
        uygulanacak = []
        for k in kurallar:
            if k.yer_tutucu.encode() in ham or any(b.encode() in ham for b in k.bicimler()):
                if not k.izinli(yontem, "https" if tls else "http", host, port, yol):
                    izin = ", ".join(f"{y} {sm}://{h}:{p}{o}*" for y, sm, h, p, o in sorted(k.baglar))
                    raise MitmRed(f"{k.ad} yalnız yakalandığı uca gidebilir ({izin}); istek: {yontem} {host}{yol.split('?')[0]}")
                uygulanacak.append(k)
        tur = next((d.lower() for a, d in basliklar if a.lower() == "content-type"), "")
        govde_turu = "form" if "x-www-form-urlencoded" in tur else "json" if "json" in tur else ""
        yol_b = _degistir(yol.encode("utf-8", "replace"), uygulanacak, "gerceke", "url")
        cikan = [f"{yontem} ".encode() + yol_b + b" HTTP/1.1",
                 f"Host: {host}{'' if port == (443 if tls else 80) else f':{port}'}".encode()]
        for a, d in basliklar:
            if a.lower() not in ATLA:
                cikan.append(a.encode("latin-1") + b": " + _degistir(d.encode("latin-1"), uygulanacak, "gerceke"))
        govde = _degistir(govde, uygulanacak, "gerceke", govde_turu)
        if govde or yontem in ("POST", "PUT", "PATCH"):
            cikan.append(b"Content-Length: %d" % len(govde))
        cikan += [b"Accept-Encoding: identity", b"Connection: close"]
        ust = baglan(host, port)
        ust.settimeout(60)  # asıl sunucu yavaş/asılı kalırsa okuma sonsuza dek beklemesin
        try:
            if tls:
                ust = ust_tls.wrap_socket(ust, server_hostname=host)
            ust.sendall(b"\r\n".join(cikan) + b"\r\n\r\n" + govde)
            durum, ybas, ygovde = _yanit_oku(ust, yontem)
        finally:
            ust.close()
        ygovde = _degistir(ygovde, kurallar, "tutucuya")
        donen = [durum.encode("latin-1")]
        for a, d in ybas:
            if a.lower() not in ("transfer-encoding", "content-length", "connection", "keep-alive", "content-encoding"):
                donen.append(a.encode("latin-1") + b": " + _degistir(d.encode("latin-1"), kurallar, "tutucuya"))
        if not (yontem == "HEAD" or durum.split(" ")[1:2] in (["204"], ["304"])):
            donen.append(b"Content-Length: %d" % len(ygovde))
        donen.append(b"Connection: close")
        istemci.sendall(b"\r\n".join(donen) + b"\r\n\r\n" + ygovde)
    except (MitmRed, ValueError, ssl.SSLError, OSError, zlib.error) as e:
        mesaj = str(e) if isinstance(e, MitmRed) else f"{type(e).__name__}: {e}"
        # red metni koda, kayda ve düzeltme turunda modele gider: içindeki gerçek değerler yer tutucuya çevrilir
        mesaj = _degistir(mesaj.encode("utf-8", "replace"), kurallar, "tutucuya").decode("utf-8", "replace")
        kayit_red(mesaj)
        govde = f"apiyakala vekili izin vermedi: {mesaj}\n".encode()
        try:
            istemci.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain; charset=utf-8\r\n"
                            b"Connection: close\r\nContent-Length: %d\r\n\r\n" % len(govde) + govde)
        except (OSError, ssl.SSLError):
            pass


def client_hello_bekle(s: socket.socket, sure: float = 15) -> bytes:
    """İlk TLS kaydını TÜKETMEDEN (MSG_PEEK) görür; ardından aynı soket TLS'e sarılabilir."""
    bitis = time.time() + sure
    s.settimeout(sure)
    while True:
        veri = s.recv(70000, socket.MSG_PEEK)
        if not veri:
            return b""
        if len(veri) >= 5 and len(veri) >= 5 + int.from_bytes(veri[3:5], "big"):
            return veri
        if time.time() > bitis or len(veri) > 69000:
            return veri
        time.sleep(0.01)
