"""Kum havuzunun İÇİNDE, üretilen koddan önce çalışan güvenilir başlatıcı.

Kum havuzunun ağ ad alanı ayrıdır (yalnız lo). Bu betik 127.0.0.1:KOPRU_PORT'u dinler ve her
bağlantıyı ana makinedeki denetimli vekilin Unix soketine aktarır; sonra üretilen kodu
HTTP(S)_PROXY bu adrese ayarlı olarak çalıştırır. Kod vekili atlayamaz: başka ağ yolu yoktur.
Yalnız standart kütüphane; `python -I` ile çalışır.

  python -I kopru.py <unix_soket> -- <komut...>
"""
import os
import select
import socket
import subprocess
import sys
import threading

KOPRU_PORT = 18080


def _aktar(a, b):
    try:
        while True:
            hazir, _, _ = select.select([a, b], [], [], 120)
            if not hazir:
                return
            for s in hazir:
                parca = s.recv(65536)
                if not parca:
                    return
                (b if s is a else a).sendall(parca)
    except OSError:
        return
    finally:
        a.close()
        b.close()


def _dinle(dinleyici, soket_yolu):
    while True:
        try:
            istemci, _ = dinleyici.accept()
        except OSError:
            return
        try:
            ust = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            ust.connect(soket_yolu)
        except OSError:
            istemci.close()
            continue
        threading.Thread(target=_aktar, args=(istemci, ust), daemon=True).start()


def main():
    soket_yolu, ayrac, *komut = sys.argv[1:]
    if ayrac != "--" or not komut:
        sys.exit("kullanım: kopru.py <soket> -- <komut>")
    dinleyici = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    dinleyici.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    dinleyici.bind(("127.0.0.1", KOPRU_PORT))
    dinleyici.listen(64)
    threading.Thread(target=_dinle, args=(dinleyici, soket_yolu), daemon=True).start()
    vekil = f"http://127.0.0.1:{KOPRU_PORT}"
    ortam = dict(os.environ, HTTP_PROXY=vekil, HTTPS_PROXY=vekil, http_proxy=vekil, https_proxy=vekil,
                 ALL_PROXY=vekil, NO_PROXY="", no_proxy="", NODE_USE_ENV_PROXY="1",
                 NODE_NO_WARNINGS="1")
    sys.exit(subprocess.run(komut, env=ortam).returncode)


if __name__ == "__main__":
    main()
