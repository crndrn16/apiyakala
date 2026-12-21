"""Çıkış denetimli küçük HTTP/HTTPS vekil sunucusu.

İki yerde kullanılır:
- Tarayıcı (yakala.py): her bağlantı, yönlendirmeler dahil, buradan geçer. Yerel ve özel ağ
  adresleri (localhost, 10/8, 192.168/16, 169.254/16, ::1, fc00::/7 …) reddedilir.
- Kum havuzu (uret.calistir): üretilen kodun ağ ad alanı ayrıdır; dışarı tek yol bu vekildir.
  Ayrıca yalnız kayıttaki sitenin alan adlarına izin verilir.

Ad çözümlemesini vekil yapar ve denetlediği IP'ye bağlanır; denetimle bağlantı arasında DNS
değişse bile (DNS rebinding) yerel adrese gidilmez.
"""
from __future__ import annotations

import ipaddress
import re
import os
import select
import socket
import socketserver
import ssl
import threading
from urllib.parse import urlsplit

AZAMI_BASLIK = 64 * 1024
# RFC 9110 belirteç adı, ':' öncesi boşluk yok; değer yazdırılabilir (katlanmış satır ve denetim karakteri yok)
BASLIK_SATIRI = re.compile(r"([!#$%&'*+.^_`|~0-9A-Za-z-]+):([\t\x20-\x7e\x80-\xff]*)")


class Reddedildi(Exception):
    pass


def genel_ip_mi(adres: str) -> bool:
    """Yalnız internette yönlendirilebilir tekil adresler: yerel, özel, bağlantı-yerel, çoklu yayın yok."""
    try:
        ip = ipaddress.ip_address(adres.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96"):
            return False  # içinde IPv4 taşıyan biçimler: belirsiz, reddet
    return ip.is_global and not ip.is_multicast


def host_temizle(host: str) -> str:
    return host.strip().strip("[]").rstrip(".").lower()


def coz(host: str, port: int) -> list[tuple]:
    """Adresi çözer; yalnız genel IP'leri döndürür. Hiç yoksa Reddedildi."""
    host = host_temizle(host)
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise Reddedildi(f"yerel ad: {host}")
    try:
        bilgiler = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise Reddedildi(f"çözülemedi: {host} ({e})") from None
    genel = [b for b in bilgiler if genel_ip_mi(b[4][0])]
    if not genel:
        raise Reddedildi(f"yerel/özel ağ adresi: {host} → {bilgiler[0][4][0] if bilgiler else '?'}")
    return genel


# Herkesin alt alan açabildiği ortak barındırma son ekleri: bunlarda kardeş alt alanlara genişletilmez.
ORTAK_BARINDIRMA = {
    "github.io", "gitlab.io", "vercel.app", "netlify.app", "herokuapp.com", "pages.dev", "workers.dev", "web.app",
    "firebaseapp.com", "appspot.com", "blogspot.com", "azurewebsites.net", "cloudfront.net", "amazonaws.com",
    "onrender.com", "fly.dev", "glitch.me", "repl.co", "replit.app", "wordpress.com", "wixsite.com", "tumblr.com",
    "substack.com", "neocities.org", "surge.sh", "ngrok.io", "ngrok-free.app", "trycloudflare.com", "r2.dev",
    "googleusercontent.com", "azureedge.net", "fastly.net", "myshopify.com", "webflow.io", "framer.app",
}
IKINCI_DUZEY = {"com", "co", "org", "net", "gov", "edu", "ac", "gen", "web", "bel", "k12", "biz", "info", "av", "tv"}


def kayitli_alan(host: str) -> str | None:
    """Yaklaşık kayıtlı alan (ör. store.steampowered.com → steampowered.com, a.b.com.tr → b.com.tr).
    IP adresinde ya da ortak barındırma alanında None."""
    host = host_temizle(host)
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    p = host.split(".")
    if len(p) < 2:
        return None
    n = 3 if len(p) >= 3 and len(p[-1]) == 2 and p[-2] in IKINCI_DUZEY else 2
    alan = ".".join(p[-n:])
    if any(host == o or host.endswith("." + o) for o in ORTAK_BARINDIRMA) or alan in ORTAK_BARINDIRMA:
        return None
    return alan


def izinli_mi(host: str, izinli: set[str]) -> bool:
    """izinli içinde "ad" tam eşleşme, ".alan" o alan ve tüm alt alanları demektir."""
    host = host_temizle(host)
    return host in izinli or any(i.startswith(".") and (host == i[1:] or host.endswith(i)) for i in izinli)


class Vekil:
    """izinli_hostlar None ise her genel adrese izin verir (tarayıcı), değilse yalnız bu adlara."""

    def __init__(self, izinli_hostlar: set[str] | None = None, izinli_portlar: set[int] | None = None,
                 unix_yolu: str | None = None, mitm=None, kurallar: list | None = None, ust_tls=None):
        """mitm (mitm.Sertifikaci) verilirse kum havuzu modu: TLS açılır, her istek denetlenir, gizli değerler
        yalnız bağlı uçta yer tutucudan gerçeğe çevrilir. Verilmezse tünel kör geçirilir (tarayıcı, Codex)."""
        self.mitm = mitm
        self.kurallar = kurallar or []
        self.ust_tls = ust_tls
        self.izinli = ({("." if h.startswith(".") else "") + host_temizle(h.lstrip(".")) for h in izinli_hostlar}
                       if izinli_hostlar is not None else None)
        self.portlar = izinli_portlar or {80, 443}
        self.reddedilen: list[str] = []
        self.gecen: set[str] = set()
        vekil = self

        class Isleyici(socketserver.BaseRequestHandler):
            def handle(self):
                vekil._isle(self.request)

        if unix_yolu:
            class Sunucu(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
                daemon_threads = True
            self.sunucu = Sunucu(unix_yolu, Isleyici)
            os.chmod(unix_yolu, 0o600)
            self.adres = unix_yolu
        else:
            class Sunucu(socketserver.ThreadingMixIn, socketserver.TCPServer):
                daemon_threads = True
                allow_reuse_address = True
            self.sunucu = Sunucu(("127.0.0.1", 0), Isleyici)
            self.adres = "http://127.0.0.1:%d" % self.sunucu.server_address[1]
        self._is = threading.Thread(target=self.sunucu.serve_forever, daemon=True)

    def __enter__(self):
        self._is.start()
        return self

    def __exit__(self, *_):
        self.sunucu.shutdown()
        self.sunucu.server_close()

    def denetle(self, host: str, port: int) -> list[tuple]:
        h = host_temizle(host)
        if port not in self.portlar:
            raise Reddedildi(f"izinsiz port: {h}:{port}")
        if self.izinli is not None and not izinli_mi(h, self.izinli):
            raise Reddedildi(f"izin listesinde değil: {h}")
        return coz(h, port)

    def _baglan(self, host: str, port: int) -> socket.socket:
        son = None
        for aile, tur, proto, _, adres in self.denetle(host, port):
            try:
                s = socket.socket(aile, tur, proto)
                s.settimeout(20)
                s.connect(adres)
                s.settimeout(None)
                return s
            except OSError as e:
                son = e
        raise Reddedildi(f"bağlanılamadı: {host}:{port} ({son})")

    def _isle(self, istemci: socket.socket) -> None:
        istemci.settimeout(30)
        veri = b""
        try:
            while b"\r\n\r\n" not in veri:
                parca = istemci.recv(8192)
                if not parca:
                    return
                veri += parca
                if len(veri) > AZAMI_BASLIK:
                    return
        except OSError:
            return
        bas, _, kalan = veri.partition(b"\r\n\r\n")
        satirlar = bas.decode("latin-1").split("\r\n")
        m = re.fullmatch(r"([A-Z]{3,10}) (\S+) (HTTP/1\.[01])", satirlar[0])
        if not m:
            return
        yontem, hedef, surum = m.groups()
        try:
            if yontem.upper() == "CONNECT":
                host, _, port = hedef.rpartition(":")
                port = int(port)
                if self.izinli is None:  # tarayıcı: önce bağlan (yerel ağ denetimi _baglan'da), sonra 200
                    ust = self._baglan(host, port)
                    istemci.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                else:
                    # Kum havuzu: tünelin içi TLS olmalı ve SNI adı CONNECT'teki izinli adla aynı olmalı
                    from .mitm import client_hello_bekle, http_isle
                    h = host_temizle(host)
                    self.denetle(h, port)
                    if kalan:
                        raise Reddedildi("CONNECT ile birlikte erken veri")
                    istemci.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    sni = tls_sni(client_hello_bekle(istemci))
                    if sni is None or host_temizle(sni) != h:
                        try:
                            istemci.recv(70000)  # ön izlenen baytı tüket: kapanış RST değil FIN olsun
                        except OSError:
                            pass
                        istemci.close()
                        self.reddedilen.append(
                            f"tünel içinde TLS yok ({h}): yalnız https:// adreslere gidilebilir"
                            if sni is None else f"TLS SNI uyuşmuyor: CONNECT {h}, SNI {sni}")
                        return
                    if self.mitm is None:  # kör tünel (yalnız ad + SNI denetimi)
                        ust = self._baglan(h, port)
                    else:
                        try:
                            tls = self.mitm.baglam(h).wrap_socket(istemci, server_side=True)
                        except (ssl.SSLError, OSError) as e:
                            self.reddedilen.append(f"TLS el sıkışması başarısız ({h}): {e}")
                            return
                        try:
                            http_isle(tls, h, port, True, self.kurallar, self._baglan, self.ust_tls,
                                      self.reddedilen.append)
                            self.gecen.add(h)
                        finally:
                            tls.close()
                        return
                self.gecen.add(host_temizle(host))
                if kalan:
                    ust.sendall(kalan)
                try:
                    _aktar(istemci, ust)
                finally:
                    ust.close()
                return
            u = urlsplit(hedef)
            if u.scheme != "http" or not u.hostname:
                raise Reddedildi(f"desteklenmeyen istek: {hedef[:80]}")
            if self.mitm is not None:  # kum havuzu: düz HTTP de aynı istek denetiminden geçer
                from .mitm import http_isle
                h = host_temizle(u.hostname)
                self.denetle(h, u.port or 80)
                http_isle(istemci, h, u.port or 80, False, self.kurallar, self._baglan, self.ust_tls,
                          self.reddedilen.append, eldeki=veri, ilk_hedef_mutlak=True)
                self.gecen.add(h)
                return
            # Sıkı ayrıştırma (istek kaçakçılığına karşı): geçersiz ad, katlanmış satır, birden çok ya da
            # sayı olmayan Content-Length, Transfer-Encoding reddedilir; giden başlıklar yeniden kurulur.
            uzunluklar = []
            basliklar = []
            bekle_100 = False
            for satir in satirlar[1:]:
                m = BASLIK_SATIRI.fullmatch(satir)
                if not m:
                    raise Reddedildi("geçersiz başlık satırı")
                ad, deger = m.group(1).lower(), m.group(2).strip()
                if ad == "transfer-encoding":
                    raise Reddedildi("parçalı (chunked) istek gövdesi desteklenmez")
                if ad == "content-length":
                    if not deger.isdigit():
                        raise Reddedildi("geçersiz Content-Length")
                    uzunluklar.append(int(deger))
                    continue
                if ad == "expect":
                    bekle_100 = deger.lower() == "100-continue"
                    continue
                if ad in ("host", "connection", "keep-alive", "upgrade", "te", "trailer") or ad.startswith("proxy-"):
                    continue
                basliklar.append(f"{m.group(1)}: {deger}")
            if len(set(uzunluklar)) > 1 or len(uzunluklar) > 1:
                raise Reddedildi("birden çok Content-Length")
            uzunluk = uzunluklar[0] if uzunluklar else 0
            if uzunluklar:
                basliklar.append(f"Content-Length: {uzunluk}")
            if bekle_100 and uzunluk and len(kalan) < uzunluk:
                istemci.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
            if uzunluk > 50_000_000:
                raise Reddedildi("istek gövdesi çok büyük")
            while len(kalan) < uzunluk:
                parca = istemci.recv(65536)
                if not parca:
                    break
                kalan += parca
            ust = self._baglan(u.hostname, u.port or 80)
            self.gecen.add(host_temizle(u.hostname))
            yol = (u.path or "/") + (f"?{u.query}" if u.query else "")
            host_basligi = u.hostname + (f":{u.port}" if u.port else "")
            # Tek istek: Host istek satırındaki adla zorlanır, gövde Content-Length kadar; fazlası atılır.
            ust.sendall(f"{yontem} {yol} {surum}\r\n".encode("latin-1") +
                        "\r\n".join([f"Host: {host_basligi}"] + basliklar + ["Connection: close"]).encode("latin-1")
                        + b"\r\n\r\n" + kalan[:uzunluk])
            try:
                _tek_yon(ust, istemci)
            finally:
                ust.close()
        except (Reddedildi, ValueError) as e:
            self.reddedilen.append(str(e))
            govde = f"apiyakala vekili izin vermedi: {e}\n".encode()
            try:
                istemci.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain; charset=utf-8\r\n"
                                b"Connection: close\r\nContent-Length: %d\r\n\r\n" % len(govde) + govde)
            except OSError:
                pass


def tls_sni(veri: bytes) -> str | None:
    """TLS ClientHello'dan server_name uzantısını çıkarır; TLS değilse ya da yoksa None."""
    try:
        if veri[0] != 0x16 or veri[5] != 0x01:
            return None
        i = 9 + 2 + 32  # kayıt(5) + el sıkışma başlığı(4) + sürüm(2) + rastgele(32)
        i += 1 + veri[i]  # oturum kimliği
        i += 2 + int.from_bytes(veri[i:i + 2], "big")  # şifre takımları
        i += 1 + veri[i]  # sıkıştırma
        son = i + 2 + int.from_bytes(veri[i:i + 2], "big")
        i += 2
        while i + 4 <= son:
            tur, uz = int.from_bytes(veri[i:i + 2], "big"), int.from_bytes(veri[i + 2:i + 4], "big")
            if tur == 0:
                j = i + 4 + 2
                if veri[j] == 0:
                    n = int.from_bytes(veri[j + 1:j + 3], "big")
                    return veri[j + 3:j + 3 + n].decode("ascii")
                return None
            i += 4 + uz
    except (IndexError, UnicodeDecodeError):
        return None
    return None


def _tek_yon(kaynak: socket.socket, hedef: socket.socket, zaman: int = 120) -> None:
    kaynak.settimeout(zaman)
    while True:
        try:
            parca = kaynak.recv(65536)
        except OSError:
            return
        if not parca:
            return
        try:
            hedef.sendall(parca)
        except OSError:
            return


def _aktar(a: socket.socket, b: socket.socket, zaman: int = 120) -> None:
    a.settimeout(None)
    while True:
        hazir, _, _ = select.select([a, b], [], [], zaman)
        if not hazir:
            return
        for s in hazir:
            try:
                parca = s.recv(65536)
            except OSError:
                return
            if not parca:
                return
            try:
                (b if s is a else a).sendall(parca)
            except OSError:
                return
