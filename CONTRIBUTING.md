# Katkıda bulunma

Hata bildirimleri, iyileştirme önerileri ve kod katkıları memnuniyetle karşılanır.

## Kurulum

Python 3.10 veya üstünü kullanın. Depoyu klonlayıp test bağımlılıklarıyla kurun:

```bash
git clone https://github.com/crndrn16/apiyakala.git
cd apiyakala
python3 -m venv .venv
.venv/bin/pip install -e '.[test]'
```

## Testler

Testleri depo kökünden çalıştırın:

```bash
.venv/bin/python -m pytest -q
```

## Güvenlik açıkları

Güvenlik açıklarını herkese açık bir issue'da bildirmeyin. GitHub deposundaki **Security → Advisories → Report a vulnerability** yoluyla özel bir güvenlik bildirimi oluşturun. Ayrıntılar için [SECURITY.md](SECURITY.md) dosyasına bakın.

## English

Contributions are welcome. Use Python 3.10+, install with `python3 -m venv .venv` and `.venv/bin/pip install -e '.[test]'`, then run `.venv/bin/python -m pytest -q`. Do not report security vulnerabilities in public issues; use GitHub **Security → Advisories → Report a vulnerability**. See [SECURITY.md](SECURITY.md).
