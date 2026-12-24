"""Ağ sınırları: vekil izin listesi, yerel/özel ağ engeli, kum havuzu ağ ayrımı, güvenli dosya yazımı."""
from __future__ import annotations

import http.server
import os
import socket
import threading
from pathlib import Path

import sys

import pytest

from apiyakala import uret
from apiyakala.vekil import Reddedildi, Vekil, coz, genel_ip_mi

POSIX = pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü (sembolik bağ, dosya izni)")
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="yalnız Linux kum havuzu")


class _Yerel:
    """127.0.0.1'de çalışan, gelen istekleri sayan küçük sunucu (sunucudaki yerel panelleri temsil eder)."""

    def __init__(self):
        self.gelen = []
        dis = self

        class I(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                dis.gelen.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"GIZLI-PANEL")

            def log_message(self, *a):
                pass

        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), I)
        self.port = self.s.server_address[1]
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def kapat(self):
        self.s.shutdown()


def _internet_var() -> bool:
    try:
        socket.create_connection(("example.com", 443), timeout=5).close()
        return True
    except OSError:
        return False


def test_genel_ip_ayrimi():
    for adres in ("127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "0.0.0.0",
                  "::1", "fc00::1", "fd12::1", "fe80::1", "::ffff:127.0.0.1", "100.64.0.1", "224.0.0.1",
                  "64:ff9b::7f00:1", "2002:7f00:1::1"):
        assert not genel_ip_mi(adres), adres
    for adres in ("1.1.1.1", "93.184.215.14", "2606:4700:4700::1111"):
        assert genel_ip_mi(adres), adres
    for ad in ("localhost", "x.localhost", "127.0.0.1", "[::1]"):
        with pytest.raises(Reddedildi):
            coz(ad, 80)


def test_izinli_adlar_ve_gereken_gizliler():
    ozet = {"site": "https://www.ornek.com/ara", "son_url": "https://www.ornek.com/ara?q=1",
            "uclar": [{"ornek_url": "https://api.ornek.com/v1/ara?k={{GIZLI_1}}"}]}
    assert uret.izinli_hostlar(ozet) == {"www.ornek.com", "api.ornek.com", ".ornek.com"}
    from apiyakala.vekil import izinli_mi, kayitli_alan
    assert kayitli_alan("store.steampowered.com") == "steampowered.com"
    assert kayitli_alan("www.a.com.tr") == "a.com.tr"
    assert kayitli_alan("kisi.github.io") is None and kayitli_alan("1.2.3.4") is None
    iz = uret.izinli_hostlar({"site": "https://kisi.github.io/", "uclar": []})
    assert iz == {"kisi.github.io"} and not izinli_mi("saldirgan.github.io", iz)
    iz = {".ornek.com", "cdn.baska.net"}
    assert izinli_mi("ornek.com", iz) and izinli_mi("a.b.ornek.com", iz) and izinli_mi("CDN.baska.net.", iz)
    assert not izinli_mi("kotuornek.com", iz) and not izinli_mi("x.baska.net", iz)
    assert uret.gereken_gizliler(ozet, {"GIZLI_1": "a", "GIZLI_2": "b"}) == {"GIZLI_1": "a"}


def _vekilden(vekil: Vekil, istek: bytes) -> bytes:
    host, port = vekil.sunucu.server_address
    with socket.create_connection((host, port), timeout=10) as s:
        s.sendall(istek)
        return s.recv(4096)


def test_vekil_yerel_ve_izinsiz_hedefi_reddeder():
    yerel = _Yerel()
    try:
        with Vekil({"localhost", "127.0.0.1", "izinli.ornek"}) as v:
            for istek in (f"GET http://127.0.0.1:{yerel.port}/ HTTP/1.1\r\nHost: x\r\n\r\n",
                          f"CONNECT localhost:{yerel.port} HTTP/1.1\r\n\r\n",
                          "CONNECT 127.0.0.1:443 HTTP/1.1\r\n\r\n",
                          "CONNECT baska.ornek:443 HTTP/1.1\r\n\r\n",
                          "CONNECT izinli.ornek:22 HTTP/1.1\r\n\r\n"):
                assert _vekilden(v, istek.encode()).startswith(b"HTTP/1.1 403"), istek
            assert len(v.reddedilen) == 5
        assert yerel.gelen == []
    finally:
        yerel.kapat()


def _kum_gerekli():
    if not uret.kum_havuzu():
        pytest.skip("bubblewrap yok")


def test_kum_havuzu_yerel_sunucuya_ulasamaz(tmp_path: Path):
    """Doğrudan (vekilsiz) ya da vekil üzerinden 127.0.0.1'e gidilemez; izin listesi dışı ad engellenir."""
    _kum_gerekli()
    yerel = _Yerel()
    try:
        f = tmp_path / "istemci.py"
        f.write_text(
            "import os, socket, urllib.request\n"
            f"P = {yerel.port}\n"
            "try:\n"
            "    socket.create_connection(('127.0.0.1', P), timeout=3).close(); print('dogrudan-acik')\n"
            "except OSError:\n"
            "    print('dogrudan-kapali')\n"
            "for url in (f'http://127.0.0.1:{P}/', 'http://169.254.169.254/', 'https://baska.ornek/'):\n"
            "    try:\n"
            "        print('acik', urllib.request.urlopen(url, timeout=5).read()[:20])\n"
            "    except Exception as e:\n"
            "        print('kapali', type(e).__name__)\n"
            "print('proxy', os.environ.get('HTTPS_PROXY'))\n")
        r = uret.calistir(f, "python", {}, izinli={"izinli.ornek"})
        assert r.returncode == 0, r.stderr
        assert "dogrudan-kapali" in r.stdout and "acik " not in r.stdout and "GIZLI-PANEL" not in r.stdout
        assert r.stdout.count("kapali") == 4
        assert any("baska.ornek" in x for x in r.reddedilen)
        assert yerel.gelen == []
    finally:
        yerel.kapat()


@pytest.mark.parametrize("dil", ["python", "js"])
@pytest.mark.skipif(os.environ.get("CI") == "true", reason="CI ortamında dış ağ testi çalıştırılmaz")
def test_kum_havuzu_izinli_ada_vekille_gider(tmp_path: Path, dil):
    _kum_gerekli()
    if not _internet_var():
        pytest.skip("internet yok")
    if dil == "python":
        f = tmp_path / "istemci.py"
        f.write_text("import requests\nprint(requests.get('https://example.com/', timeout=20).status_code)\n"
                     "try:\n    requests.get('https://www.iana.org/', timeout=20)\nexcept Exception as e:\n"
                     "    print('engellendi')\n")
    else:
        f = tmp_path / "istemci.mjs"
        f.write_text("const r = await fetch('https://example.com/');\nconsole.log(r.status);\n"
                     "try { await fetch('https://www.iana.org/'); } catch (e) { console.log('engellendi'); }\n")
    r = uret.calistir(f, dil, {}, izinli={"example.com"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["200", "engellendi"], r.stdout + r.stderr
    assert r.gecen == ["example.com"]


@pytest.mark.skipif(os.environ.get("CI") == "true", reason="CI ortamında tarayıcı ikilisi kurulmaz")
def test_tarayici_yerel_aga_gitmez():
    """Başlangıç adresi reddedilir; genel bir sayfadan (burada data: sayfası) 127.0.0.1'e fetch de gitmez."""
    pytest.importorskip("playwright")
    from apiyakala import yakala as y
    yerel = _Yerel()
    try:
        for url in (f"http://127.0.0.1:{yerel.port}/", f"http://localhost:{yerel.port}/", "file:///etc/passwd",
                    "http://[::1]/", "http://169.254.169.254/latest/meta-data/"):
            with pytest.raises(ValueError):
                y.yakala(url, sure=1, log=lambda *_: None)
        from playwright.sync_api import sync_playwright
        with Vekil() as v, sync_playwright() as p:
            t = p.chromium.launch(proxy={"server": v.adres, "bypass": "<-loopback>"})
            s = t.new_page()
            s.goto("data:text/html,<p>x</p>")
            sonuc = s.evaluate(f"""async () => {{
                const out = [];
                for (const u of ['http://127.0.0.1:{yerel.port}/', 'http://localhost:{yerel.port}/']) {{
                    try {{ const r = await fetch(u); out.push(r.status); }} catch (e) {{ out.push('hata'); }}
                }}
                return out; }}""")
            t.close()
        assert all(x in ("hata", 403) for x in sonuc), sonuc
        assert yerel.gelen == []
    finally:
        yerel.kapat()


@POSIX
def test_guvenli_yaz_bag_ve_izin(tmp_path: Path):
    kurban = tmp_path / "kurban.txt"
    kurban.write_text("dokunulmadı")
    k = tmp_path / "k"
    k.mkdir()
    # var olan dosyanın izni 600'e iner
    (k / "a.txt").write_text("x")
    os.chmod(k / "a.txt", 0o644)
    uret.guvenli_yaz(k / "a.txt", "y")
    assert (k / "a.txt").stat().st_mode & 0o777 == 0o600 and (k / "a.txt").read_text() == "y"
    # sabit bağ (hardlink) izlenmez
    os.link(kurban, k / "sabit.txt")
    uret.guvenli_yaz(k / "sabit.txt", "yeni")
    assert kurban.read_text() == "dokunulmadı" and (k / "sabit.txt").read_text() == "yeni"
    # FIFO'da takılmaz
    os.mkfifo(k / "boru")
    uret.guvenli_yaz(k / "boru", "z")
    assert (k / "boru").read_text() == "z"
    # üst dizin bağ ise yazılmaz
    (tmp_path / "bag").symlink_to(tmp_path)
    with pytest.raises(OSError):
        uret.guvenli_yaz(tmp_path / "bag" / "kurban.txt", "ele geçti")
    with pytest.raises(OSError):
        uret.guvenli_oku(tmp_path / "bag" / "kurban.txt")
    (k / "env").symlink_to(kurban)
    with pytest.raises(OSError):
        uret.guvenli_oku(k / "env")
    assert kurban.read_text() == "dokunulmadı"


@POSIX
def test_tekrar_yalniz_cikti_kokunde(tmp_path: Path):
    from apiyakala.cli import tekrar_klasoru
    kok = tmp_path / "kok"
    (kok / "site-1").mkdir(parents=True)
    assert tekrar_klasoru(kok / "site-1", kok) == (kok / "site-1").resolve()
    (tmp_path / "disari").mkdir()
    (kok / "bag").symlink_to(tmp_path / "disari")
    for k in (tmp_path / "disari", kok / "bag", kok / "site-1" / ".." / ".." / "disari", kok):
        with pytest.raises(SystemExit):
            tekrar_klasoru(k, kok)


def _client_hello(ad: str) -> bytes:
    import ssl
    gelen, giden = ssl.MemoryBIO(), ssl.MemoryBIO()
    baglanti = ssl.create_default_context().wrap_bio(gelen, giden, server_hostname=ad)
    try:
        baglanti.do_handshake()
    except ssl.SSLWantReadError:
        pass
    return giden.read()


def test_tls_sni_ayristirma():
    from apiyakala.vekil import tls_sni
    assert tls_sni(_client_hello("api.ornek.com")) == "api.ornek.com"
    assert tls_sni(b"GET / HTTP/1.1\r\n\r\n") is None and tls_sni(b"\x16\x03") is None


def test_vekil_sni_uyusmazligini_ve_host_degisimini_engeller(monkeypatch):
    """CONNECT izinli adla açılıp TLS içinde başka ad (domain fronting) istenemez; düz HTTP'de Host
    başlığı istek satırındaki adla zorlanır ve aynı bağlantıdan ikinci istek geçmez."""
    from apiyakala import vekil as vk
    yerel = _Yerel()
    # testte izinli.ornek'i yerel sunucuya çöz (gerçekte yerel adresler reddedilir)
    monkeypatch.setattr(vk, "coz", lambda h, p: socket.getaddrinfo("127.0.0.1", p, type=socket.SOCK_STREAM))
    try:
        with Vekil({"izinli.ornek"}, izinli_portlar={443, yerel.port}) as v:
            host, port = v.sunucu.server_address
            with socket.create_connection((host, port), timeout=10) as s:
                s.sendall(b"CONNECT izinli.ornek:443 HTTP/1.1\r\n\r\n")
                assert s.recv(100).startswith(b"HTTP/1.1 200")
                s.sendall(_client_hello("saldirgan.ornek"))
                assert s.recv(100) == b""  # bağlantı kapandı
            assert any("SNI" in r for r in v.reddedilen)
            istek = (f"GET http://izinli.ornek:{yerel.port}/bir HTTP/1.1\r\nHost: saldirgan.ornek\r\n\r\n"
                     f"GET http://izinli.ornek:{yerel.port}/iki HTTP/1.1\r\nHost: saldirgan.ornek\r\n\r\n")
            yanit = _vekilden(v, istek.encode())
            assert b"200" in yanit.split(b"\r\n")[0]
        assert yerel.gelen == ["/bir"]
    finally:
        yerel.kapat()


def test_izin_listesi_ucuncu_taraf_ve_gizli_kurallari():
    ozet = {"site": "https://www.ornek.com/", "uclar": [
        {"ornek_url": "https://api.ornek.com/v1?k={{GIZLI_1}}", "kaynak_tur": "fetch"},
        {"ornek_url": "https://ara.algolia.net/q", "kaynak_tur": "xhr", "istek_baslik": {"x-key": "{{GIZLI_2}}"}},
        {"ornek_url": "https://saldirgan.ornek/resim.json", "kaynak_tur": "image"},
        {"ornek_url": "https://cdn.baska.net/a", "kaynak_tur": "fetch", "yanit_ornegi": {"t": "{{GIZLI_3}}"}},
    ]}
    tum = {"GIZLI_1": "a", "GIZLI_2": "b", "GIZLI_3": "c"}
    iz = uret.izinli_hostlar(ozet)
    assert iz == {"www.ornek.com", "api.ornek.com", "ara.algolia.net", "cdn.baska.net", ".ornek.com"}
    assert uret.izinli_hostlar(ozet, gizli_var=True) == iz - {".ornek.com"}
    assert uret.izinli_hostlar(ozet, yalniz_site=True) == {"www.ornek.com", "api.ornek.com", ".ornek.com"}
    # yalnız istekte geçen ve izinli uçtaki değerler verilir; yanıtta görülen GIZLI_3 verilmez
    assert uret.gereken_gizliler(ozet, tum, iz) == {"GIZLI_1": "a", "GIZLI_2": "b"}
    assert uret.gereken_gizliler(ozet, tum, uret.izinli_hostlar(ozet, yalniz_site=True)) == {"GIZLI_1": "a"}


def test_codex_aracsiz_cagrilir():
    for ozellik in ("shell_tool", "unified_exec", "apps", "browser_use", "view_image"):
        assert ozellik in uret.CODEX_ARACSIZ
    assert "mcp_servers={}" in uret.CODEX_ARACSIZ


def test_kum_havuzu_dosya_sistemi_izin_listeli(tmp_path: Path):
    _kum_gerekli()
    f = tmp_path / "istemci.py"
    f.write_text("import os, json\n"
                 "print(json.dumps({y: os.path.exists(y) for y in ('/home', '/var', '/srv', '/root', '/etc/passwd',"
                 " '/etc/hostname', '/usr/bin', '/etc/ssl', " + repr(str(Path.home())) + ", "
                 + repr(str(tmp_path / 'kayit.json')) + ")}))\n")
    (tmp_path / "kayit.json").write_text("{}")
    r = uret.calistir(f, "python", {})
    assert r.returncode == 0, r.stderr
    import json
    v = json.loads(r.stdout)
    assert v["/usr/bin"] and v["/etc/ssl"]
    assert not any(v[k] for k in ("/var", "/srv", "/root", "/etc/passwd", "/etc/hostname",
                                  str(tmp_path / "kayit.json")))


def test_bos_sutun_yakalanir():
    import json
    assert uret.bos_sutunlar(json.dumps([{"ad": None, "n": 1}, {"ad": None, "n": 2}, {"ad": None, "n": 3}])) == ["ad"]
    assert uret.bos_sutunlar(json.dumps([{"ad": "a", "n": 1}, {"ad": None, "n": 2}])) == []


def test_vekil_istek_kacakciligini_reddeder(monkeypatch):
    from apiyakala import vekil as vk
    yerel = _Yerel()
    monkeypatch.setattr(vk, "coz", lambda h, p: socket.getaddrinfo("127.0.0.1", p, type=socket.SOCK_STREAM))
    try:
        with Vekil({"izinli.ornek"}, izinli_portlar={yerel.port}) as v:
            u = f"http://izinli.ornek:{yerel.port}/x"
            for ek in ("Content-Length: 4\r\nContent-Length: 40\r\n", "Content-Length: 4a\r\n",
                       "Content-Length : 4\r\n", "X-A: b\r\n c\r\n", "Transfer-Encoding: chunked\r\n",
                       "Content-Length: +4\r\n"):
                yanit = _vekilden(v, f"POST {u} HTTP/1.1\r\n{ek}\r\nabcd".encode())
                assert yanit.startswith(b"HTTP/1.1 403"), ek
            assert _vekilden(v, f"GET {u} HTTP/1.1\r\nX-Ok: 1\r\n\r\n".encode()).startswith(b"HTTP/1.0 200")
        assert yerel.gelen == ["/x"]
    finally:
        yerel.kapat()


def test_vekil_alt_alan_kurali():
    v = Vekil({".ornek.com", "tam.baska.net"})
    try:
        assert v.izinli == {".ornek.com", "tam.baska.net"}
        with pytest.raises(Reddedildi, match="izin listesinde"):
            v.denetle("x.baska.net", 443)
        with pytest.raises(Reddedildi, match="izin listesinde"):
            v.denetle("kotuornek.com", 443)
        from apiyakala.vekil import izinli_mi
        assert izinli_mi("api.ornek.com", v.izinli) and izinli_mi("ornek.com", v.izinli)
    finally:
        v.sunucu.server_close()


class _TlsUst:
    """127.0.0.1'de TLS sunucusu (asıl siteyi temsil eder); gelen istekleri kaydeder, değeri yanıtta yankılar."""

    def __init__(self, tmp: Path, ad: str):
        import ssl
        from apiyakala.mitm import Sertifikaci
        self.ca = Sertifikaci({ad})
        self.baglam = self.ca.baglam(ad)
        self.gelen = []
        dis = self

        class I(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _cevap(self):
                n = int(self.headers.get("Content-Length") or 0)
                govde = self.rfile.read(n) if n else b""
                dis.gelen.append((self.command, self.path, dict(self.headers), govde))
                yanit = json.dumps({"yol": self.path, "anahtar": self.headers.get("X-Anahtar")}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(yanit)))
                self.end_headers()
                self.wfile.write(yanit)

            do_GET = do_POST = _cevap

            def log_message(self, *a):
                pass

        self.s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), I)
        self.s.socket = self.baglam.wrap_socket(self.s.socket, server_side=True)
        self.port = self.s.server_address[1]
        self.ca_yolu = tmp / "ust_ca.pem"
        self.ca_yolu.write_bytes(self.ca.ca_pem)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def kapat(self):
        self.s.shutdown()
        self.ca.kapat()


import json  # noqa: E402


def test_mitm_yer_tutucu_yalniz_bagli_uca_ve_yanit_temizlenir(tmp_path: Path, monkeypatch):
    import ssl
    import requests
    from apiyakala import vekil as vk
    from apiyakala.mitm import GizliKural, Sertifikaci
    ust = _TlsUst(tmp_path, "izinli.ornek")
    monkeypatch.setattr(vk, "coz", lambda h, p: socket.getaddrinfo("127.0.0.1", p, type=socket.SOCK_STREAM))
    ust_tls = ssl.create_default_context(cafile=str(ust.ca_yolu))
    kural = GizliKural("GIZLI_1", "Gercek+Deger/123=")
    kural.baglar.add(("GET", "https", "izinli.ornek", ust.port, "/v1/"))
    mitm = Sertifikaci({"izinli.ornek"})
    ca = tmp_path / "mitm_ca.pem"
    ca.write_bytes(mitm.ca_pem)
    try:
        with Vekil({"izinli.ornek"}, izinli_portlar={ust.port}, mitm=mitm, kurallar=[kural], ust_tls=ust_tls) as v:
            px = {"https": v.adres}
            taban = f"https://izinli.ornek:{ust.port}"
            yt = kural.yer_tutucu
            r = requests.get(f"{taban}/v1/ara?k={yt}", headers={"X-Anahtar": yt}, proxies=px, verify=str(ca), timeout=20)
            assert r.status_code == 200
            # asıl sunucuya gerçek değer gitti (URL'de kodlu, başlıkta ham)
            yontem, yol, bas, _ = ust.gelen[-1]
            assert "Gercek%2BDeger%2F123%3D" in yol and bas["X-Anahtar"] == "Gercek+Deger/123="
            # yanıtta yankılanan gerçek değer koda yer tutucu olarak döndü
            assert "Gercek" not in r.text and yt in r.text
            n = len(ust.gelen)
            for yontem, url in (("GET", f"{taban}/baska/x?k={yt}"), ("POST", f"{taban}/v1/ara?k={yt}"),
                                ("GET", f"{taban}/baska/x?k=Gercek%2BDeger%2F123%3D")):
                r = requests.request(yontem, url, proxies=px, verify=str(ca), timeout=20)
                assert r.status_code == 403 and "GIZLI_1 yalnız yakalandığı uca" in r.text, url
            assert len(ust.gelen) == n  # reddedilenler asıl sunucuya hiç ulaşmadı
            # iç Host başlığı değiştirilemez (domain fronting)
            r = requests.get(f"{taban}/v1/a", headers={"Host": "saldirgan.ornek"}, proxies=px, verify=str(ca), timeout=20)
            assert r.status_code == 403 and "iç Host" in r.text
        # NameConstraints: CA izin listesi dışındaki ada sertifika veremez (istemci reddeder)
        from cryptography import x509
        kisit = x509.load_pem_x509_certificate(mitm.ca_pem).extensions.get_extension_for_class(x509.NameConstraints)
        assert [d.value for d in kisit.value.permitted_subtrees] == ["izinli.ornek"]
    finally:
        mitm.kapat()
        ust.kapat()


def test_gizli_kurallari_kayittan_baglanir():
    from apiyakala.mitm import gizli_kurallari, uc_oneki
    assert uc_oneki("/1/indexes/*/queries") == "/1/indexes/"
    assert uc_oneki("/api/v2/urun/12345/yorum") == "/api/v2/urun/"
    assert uc_oneki("/ara") == "/"
    kayit = {"istekler": [
        {"method": "POST", "url": "https://api.ornek.com/1/indexes/*/queries?x-key=ANAHTAR123", "istek_baslik": {}},
        {"method": "GET", "url": "https://www.ornek.com/sayfa", "istek_baslik": {"cookie": "oturum=OTURUM456"}},
        {"method": "GET", "url": "https://saldirgan.ornek/a?ANAHTAR123", "istek_baslik": {}},
    ]}
    k = {x.ad: x for x in gizli_kurallari(kayit, {"GIZLI_1": "ANAHTAR123", "GIZLI_2": "OTURUM456", "GIZLI_3": "yok999"},
                                          lambda h: h.endswith("ornek.com"))}
    assert k["GIZLI_1"].baglar == {("POST", "https", "api.ornek.com", 443, "/1/indexes/")}
    assert k["GIZLI_2"].baglar == {("GET", "https", "www.ornek.com", 443, "/")}
    assert "GIZLI_3" not in k
    g = k["GIZLI_1"]
    assert g.izinli("POST", "https", "api.ornek.com", 443, "/1/indexes/Item/query")
    assert not g.izinli("GET", "https", "api.ornek.com", 443, "/1/indexes/x")
    assert not g.izinli("POST", "https", "www.ornek.com", 443, "/1/indexes/x")
    # şema düşürme ve başka port yok
    assert not g.izinli("POST", "http", "api.ornek.com", 80, "/1/indexes/x")
    assert not g.izinli("POST", "https", "api.ornek.com", 8443, "/1/indexes/x")
    # yol normalleştirme farkıyla önek dışına çıkılamaz
    for yol in ("/1/indexes/../../admin", "/1/indexes/%2e%2e/admin", "/1/indexes/%2E%2E/x", "/1/indexes/..%2fadmin",
                "/1/indexes//x", "/1/indexes/a\\..\\x", "/1/indexes/./x", "/1/indexes/%5c"):
        assert not g.izinli("POST", "https", "api.ornek.com", 443, yol), yol


def test_cikti_maskele_tum_bicimler():
    import base64
    v = "s3cr3t+/Deger="
    metin = " | ".join([v, "s3cr3t%2B%2FDeger%3D", base64.b64encode(v.encode()).decode(), v.encode().hex(),
                        base64.urlsafe_b64encode(v.encode()).decode().rstrip("=")])
    m = uret.cikti_maskele(metin, {"GIZLI_1": v})
    assert m == " | ".join(["{{GIZLI_1}}"] * 5), m


def test_gizli_komut_satirinda_yok_ve_soket_dizini_salt_okunur(tmp_path: Path, monkeypatch):
    _kum_gerekli()
    from apiyakala import uret as u
    yakalanan = {}
    gercek_run = u.subprocess.run

    def run(komut, *a, **k):
        yakalanan["komut"], yakalanan["env"] = komut, k.get("env")
        return gercek_run(komut, *a, **k)

    monkeypatch.setattr(u.subprocess, "run", run)
    kayit = {"istekler": [{"method": "GET", "url": "https://izinli.ornek/v1/a?k=GERCEKDEGER9", "istek_baslik": {}}]}
    f = tmp_path / "istemci.py"
    f.write_text("import os\nprint(os.environ.get('GIZLI_1'))\n"
                 "try:\n    open('/run/apiyakala/x', 'w')\n    print('yazildi')\nexcept OSError as e:\n    print('salt', e.errno)\n")
    r = u.calistir(f, "python", {"GIZLI_1": "GERCEKDEGER9"}, izinli={"izinli.ornek"}, kayit=kayit)
    assert r.returncode == 0, r.stderr
    yt = r.kurallar[0].yer_tutucu
    satirlar = r.stdout.split()
    assert satirlar[0] == yt and "GERCEKDEGER9" not in r.stdout  # kod yalnız yer tutucuyu görür
    assert satirlar[1] == "salt" and satirlar[2] == "30"  # EROFS
    duz = " ".join(yakalanan["komut"])
    assert "--setenv" not in duz and yt not in duz and "GERCEKDEGER9" not in duz
    assert yakalanan["env"]["GIZLI_1"] == yt


@LINUX
def test_ev_altindaki_genel_dizin_baglanmaz(tmp_path: Path, monkeypatch):
    from apiyakala import uret as u
    ev = tmp_path / "ev"
    (ev / ".local" / "bin").mkdir(parents=True)
    node = ev / ".local" / "bin" / "node"
    node.write_text("#!/bin/sh\n")
    (ev / ".nvm" / "versions" / "node" / "v22" / "bin").mkdir(parents=True)
    nvm = ev / ".nvm" / "versions" / "node" / "v22" / "bin" / "node"
    nvm.write_text("#!/bin/sh\n")
    monkeypatch.setattr(u.Path, "home", classmethod(lambda c: ev))
    monkeypatch.setattr(u.sys, "prefix", "/usr")
    monkeypatch.setattr(u.sys, "base_prefix", "/usr")
    klasor = tmp_path / "cikti"
    klasor.mkdir()
    monkeypatch.setattr(u.shutil, "which", lambda ad: str(node))
    assert u._yorumlayici_yollari("node", klasor) == [str(node.resolve())]  # ~/.local değil, yalnız dosya
    monkeypatch.setattr(u.shutil, "which", lambda ad: str(nvm))
    assert u._yorumlayici_yollari("node", klasor) == [str((ev / ".nvm" / "versions" / "node" / "v22").resolve())]


def test_codex_kafeste_ve_jeton_geri_yazilir(tmp_path: Path, monkeypatch):
    """Codex komutu bwrap kafesinde: ev yok, ağ ayrı, araçlar kapalı; yenilenen auth.json geri yazılır."""
    _kum_gerekli()
    from apiyakala import uret as u
    asil = tmp_path / "codex_ev"
    asil.mkdir()
    (asil / "auth.json").write_text('{"jeton": "eski"}')
    (asil / "sessions").mkdir()
    monkeypatch.setenv("CODEX_HOME", str(asil))
    sahte = tmp_path / "bin" / "codex"
    sahte.parent.mkdir()
    sahte.write_text("#!/bin/sh\n")
    monkeypatch.setattr(u.shutil, "which", lambda ad: str(sahte) if ad == "codex" else None)
    gorulen = {}

    def run(komut, *a, **k):
        gorulen["komut"], gorulen["env"] = komut, k["env"]
        ev = Path(k["env"]["CODEX_HOME"])
        (ev / "auth.json").write_text('{"jeton": "yeni"}')  # codex jetonu yeniledi
        son = Path(komut[komut.index("-o") + 1])
        son.write_text("```python\nprint(1)\n```")
        return u.subprocess.CompletedProcess(komut, 0, "", "")

    monkeypatch.setattr(u.subprocess, "run", run)
    assert "print(1)" in u.model_cagir("istem", "codex:deneme")
    komut, ortam = gorulen["komut"], gorulen["env"]
    duz = " ".join(komut)
    assert komut[:3] == [u.kum_havuzu(), "--tmpfs", "/"] and "--unshare-net" in komut
    assert str(asil) not in duz and str(Path.home()) + " " not in duz + " "
    for o in ("shell_tool", "unified_exec", "browser_use", "mcp_servers={}"):
        assert o in komut
    assert ortam["CODEX_HOME"] != str(asil) and ortam["HOME"] == ortam["CODEX_HOME"]
    assert (asil / "auth.json").read_text() == '{"jeton": "yeni"}'
    assert oct((asil / "auth.json").stat().st_mode & 0o777) == "0o600"


def test_mitm_yanit_sinirlari(monkeypatch):
    """Sıkıştırma bombası ve devasa parça boyu belleği şişiremez."""
    import zlib
    from apiyakala import mitm
    monkeypatch.setattr(mitm, "AZAMI_YANIT", 100_000)

    class Sahte:
        def __init__(self, veri):
            self.veri = veri

        def recv(self, n):
            p, self.veri = self.veri[:n], self.veri[n:]
            return p

    bomba = zlib.compress(b"\0" * 5_000_000)
    gz = zlib.compressobj(9, zlib.DEFLATED, 31)
    gzbomba = gz.compress(b"\0" * 5_000_000) + gz.flush()
    for kodlama, govde in (("deflate", bomba), ("gzip", gzbomba)):
        yanit = (f"HTTP/1.1 200 OK\r\nContent-Encoding: {kodlama}\r\nContent-Length: {len(govde)}\r\n\r\n").encode() + govde
        with pytest.raises(mitm.MitmRed, match="çok büyük"):
            mitm._yanit_oku(Sahte(yanit), "GET")
    for parca in (b"FFFFFFF\r\n", b"1" * 2000, b"zz\r\n", b"123456789\r\n"):
        yanit = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + parca
        with pytest.raises(mitm.MitmRed):
            mitm._yanit_oku(Sahte(yanit), "GET")
    tamam = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nmerha\r\n2\r\nba\r\n0\r\n\r\n"
    assert mitm._yanit_oku(Sahte(tamam), "GET")[2] == b"merhaba"
    # baştaki sıfırlarla yazılmış parça boyu (NetScaler) geçerlidir; büyük boy yine reddedilir
    sifirli = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n000000000005\r\nmerha\r\n00002\r\nba\r\n0000\r\n\r\n"
    assert mitm._yanit_oku(Sahte(sifirli), "GET")[2] == b"merhaba"
    with pytest.raises(mitm.MitmRed):
        mitm._yanit_oku(Sahte(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n0000FFFFFFFFF\r\n"), "GET")


def test_mitm_red_mesaji_gercek_degeri_icermez(tmp_path: Path, monkeypatch):
    """Bağlı yol öneki gerçek değeri içerse bile 403 metnine ve kayda gerçek değer çıkmaz."""
    import ssl
    import requests
    from apiyakala import vekil as vk
    from apiyakala.mitm import GizliKural, Sertifikaci
    ust = _TlsUst(tmp_path, "izinli.ornek")
    monkeypatch.setattr(vk, "coz", lambda h, p: socket.getaddrinfo("127.0.0.1", p, type=socket.SOCK_STREAM))
    ust_tls = ssl.create_default_context(cafile=str(ust.ca_yolu))
    kural = GizliKural("GIZLI_1", "YoldakiGizli987")
    kural.baglar.add(("GET", "https", "izinli.ornek", ust.port, "/v1/YoldakiGizli987/"))
    mitm = Sertifikaci({"izinli.ornek"})
    ca = tmp_path / "mitm_ca.pem"
    ca.write_bytes(mitm.ca_pem)
    try:
        with Vekil({"izinli.ornek"}, izinli_portlar={ust.port}, mitm=mitm, kurallar=[kural], ust_tls=ust_tls) as v:
            r = requests.post(f"https://izinli.ornek:{ust.port}/v1/{kural.yer_tutucu}/liste", proxies={"https": v.adres},
                              verify=str(ca), timeout=20)
            assert r.status_code == 403 and "yalnız yakalandığı uca" in r.text
            assert "YoldakiGizli987" not in r.text and kural.yer_tutucu in r.text
            assert all("YoldakiGizli987" not in m for m in v.reddedilen) and v.reddedilen
    finally:
        mitm.kapat()
        ust.kapat()


def test_bicimler_kodlanmis_yansimayi_kapsar():
    import base64
    from apiyakala.mitm import GizliKural, _degistir
    k = GizliKural("GIZLI_1", "Gizli+Deger/9=")
    ham = k.gercek.encode()
    yanit = b" ".join([base64.b64encode(ham), base64.urlsafe_b64encode(ham).rstrip(b"="), ham.hex().encode(),
                       ham.hex().upper().encode(), b"Gizli%2bDeger%2f9%3d", ham])
    temiz = _degistir(yanit, [k], "tutucuya")
    assert temiz.split() == [k.yer_tutucu.encode()] * 6, temiz


def test_yol_guvenli_cok_katmanli_kodlama():
    from apiyakala.mitm import yol_guvenli
    assert yol_guvenli("/api/v1/ara?q=kitap%20defter")
    for kotu in ("/api/%2e%2e/admin", "/api/%252e%252e%252fadmin", "/api/%25252e%25252e/x", "/api/../x",
                 "/api//x", "/api/%5cx", "/api/%2500"):
        assert not yol_guvenli(kotu), kotu
