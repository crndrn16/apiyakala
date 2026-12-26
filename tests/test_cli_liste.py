import json

from apiyakala import cli


def _klasor(kok, ad, *, ozet=None, readme=None, cikti=False):
    klasor = kok / ad
    klasor.mkdir()
    if ozet is not None:
        (klasor / "ozet.json").write_text(json.dumps(ozet), encoding="utf-8")
    if readme is not None:
        (klasor / "README.md").write_text(readme, encoding="utf-8")
    if cikti:
        (klasor / "ornek_cikti.txt").write_text("tamam", encoding="utf-8")
    return klasor


def test_liste_hizali_sonuc_ve_bilinmeyen_klasorler(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "VARSAYILAN_KOK", tmp_path)
    _klasor(tmp_path, "uzun-site.example-20261220-153038",
            ozet={"site": "https://uzun-site.example/ara"},
            readme="- Üretim: apiyakala 0.1.0, model `codex:gpt-6`, dil `python`\n"
                   "- Durum: çalıştı ✓\n")
    _klasor(tmp_path, "eski-bicim", ozet={"hedef": "artık kullanılmıyor"})
    _klasor(tmp_path, "basarisiz.example-20261220-120000",
            ozet={"site": "https://basarisiz.example"},
            readme="- Üretim: apiyakala 0.1.0, model `claude`, dil `python`\n"
                   "- Durum: denendi, çalışmadı ✗\n")

    assert cli.main(["liste"]) == 0
    satirlar = capsys.readouterr().out.splitlines()
    assert satirlar[0].startswith("TARİH") and "SONUÇ" in satirlar[0]
    site_sutunu = satirlar[0].index("SİTE")
    model_sutunu = satirlar[0].index("MODEL")
    sonuc_sutunu = satirlar[0].index("SONUÇ")
    assert all(s[site_sutunu:].startswith(("uzun-site.example", "basarisiz.example", "?"))
               for s in satirlar[1:])
    assert all(s[model_sutunu:].startswith(("codex:gpt-6", "claude", "?")) for s in satirlar[1:])
    assert all(s[sonuc_sutunu:].startswith(("çalıştı", "çalışmadı", "?")) for s in satirlar[1:])
    assert satirlar[1][:19] == "2026-12-20 15:30:38"
    assert "basarisiz.example" in "\n".join(s for s in satirlar if "çalışmadı" in s)
    bilinmeyen = next(s for s in satirlar[1:] if s.startswith("?"))
    assert all(bilinmeyen[i] == "?" for i in (site_sutunu, model_sutunu, sonuc_sutunu))


def test_liste_json_ayni_bilgileri_dondurur(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "VARSAYILAN_KOK", tmp_path)
    _klasor(tmp_path, "site.example-20261220-153038", ozet={"site": "https://site.example/x"},
            readme="- Üretim: apiyakala 0.1.0, model `claude`, dil `python`\n- Durum: çalıştı ✓\n")
    _klasor(tmp_path, "eski-bicim")

    assert cli.main(["liste", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"tarih": "2026-12-20 15:30:38", "site": "site.example", "model": "claude", "sonuc": "çalıştı"},
        {"tarih": "?", "site": "?", "model": "?", "sonuc": "?"},
    ]
