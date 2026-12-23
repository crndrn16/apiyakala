from __future__ import annotations

from apiyakala import cli


def test_gecersiz_url_tarayıcı_acmadan_2_ile_cikar(tmp_path, monkeypatch, capsys):
    def tarayici_acildi(*args, **kwargs):
        raise AssertionError("geçersiz URL tarayıcıya ulaşmamalı")

    monkeypatch.setattr(cli, "yakala", tarayici_acildi)
    cikti = tmp_path / "cikti"

    for url in ("ftp://ornek.com", "http:///yol", "http://[bozuk"):
        assert cli.main([url, "hedef", "--cikti", str(cikti)]) == 2
        assert "URL http:// veya https:// olmalı ve alan adı içermeli" in capsys.readouterr().err

    assert not cikti.exists()


def test_bulunamayan_har_2_ile_cikar(tmp_path, capsys):
    cikti = tmp_path / "cikti"

    assert cli.main(["--har", str(tmp_path / "yok.har"), "hedef", "--cikti", str(cikti)]) == 2
    assert "HAR dosyası bulunamadı" in capsys.readouterr().err
    assert not cikti.exists()


def test_json_olmayan_har_2_ile_cikar(tmp_path, capsys):
    har = tmp_path / "bozuk.har"
    har.write_text("bu JSON değil", encoding="utf-8")
    cikti = tmp_path / "cikti"

    assert cli.main(["--har", str(har), "hedef", "--cikti", str(cikti)]) == 2
    assert "HAR dosyası geçerli JSON değil" in capsys.readouterr().err
    assert not cikti.exists()
