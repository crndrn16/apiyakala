from types import SimpleNamespace

from apiyakala import cli, uret


def test_doktor_tum_bilesenler_var(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_chromium_kurulu", lambda: True)
    monkeypatch.setattr(cli.shutil, "which", lambda komut: f"/bin/{komut}")
    monkeypatch.setattr(uret, "kum_havuzu", lambda: "/bin/bwrap")
    monkeypatch.setattr(cli.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0))

    assert cli.main(["doktor"]) == 0
    cikti = capsys.readouterr().out
    assert "Python " in cikti
    assert "Playwright Chromium kurulu" in cikti
    assert "bubblewrap (bwrap) kurulu ve çalışıyor" in cikti
    assert "claude PATH'te" in cikti
    assert "codex PATH'te" in cikti
    assert "İpucu:" not in cikti


def test_doktor_eksik_bilesenler_icin_ipucu(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_chromium_kurulu", lambda: False)
    monkeypatch.setattr(cli.shutil, "which", lambda komut: None)
    monkeypatch.setattr(uret, "kum_havuzu", lambda: None)
    monkeypatch.setattr(cli.sys, "platform", "linux")

    assert cli.main(["doktor"]) == 0
    cikti = capsys.readouterr().out
    assert "Playwright Chromium kurulu değil" in cikti
    assert "playwright install chromium" in cikti
    assert "bwrap) bulunamadı" in cikti
    assert "apt install bubblewrap" in cikti
    assert "claude PATH'te yok" in cikti
    assert "codex PATH'te yok" in cikti
    assert cikti.count("İpucu:") == 4


def test_doktor_bwrap_kurulu_ama_calismiyor(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_chromium_kurulu", lambda: True)
    monkeypatch.setattr(cli.shutil, "which", lambda komut: f"/bin/{komut}")
    monkeypatch.setattr(uret, "kum_havuzu", lambda: "/bin/bwrap")
    monkeypatch.setattr(cli.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=1))

    assert cli.main(["doktor"]) == 0
    cikti = capsys.readouterr().out
    assert "kurulu ama çalışmıyor" in cikti
    assert "kullanıcı ad alanı desteğini kontrol edin" in cikti


def test_doktor_windows_macos_hafif_koruma(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_chromium_kurulu", lambda: True)
    monkeypatch.setattr(cli.shutil, "which", lambda komut: f"/bin/{komut}")
    monkeypatch.setattr(uret, "kum_havuzu", lambda: None)
    monkeypatch.setattr(cli.sys, "platform", "win32")
    assert cli.main(["doktor"]) == 0
    cikti = capsys.readouterr().out
    assert "hafif koruma" in cikti and "bulunamadı" not in cikti
