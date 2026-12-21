"""HTML içine gömülü JSON verisini bulur (sunucu tarafı çizilen siteler).

Desteklenen: <script type="application/json" id=…> (Next.js __NEXT_DATA__, Valve SSR vb.),
application/ld+json, window.X = {…} / window["X"] = {…} atamaları, Nuxt __NUXT__ JSON,
data-*="{&quot;…}" öznitelikleri.
"""
from __future__ import annotations

import html as _html
import json
import re

SCRIPT_JSON = re.compile(r"<script\b([^>]*)\btype=[\"']application/(ld\+)?json[\"']([^>]*)>(.*?)</script>", re.S | re.I)
ATAMA = re.compile(r"(?:window|self|globalThis)(?:\.|\[\s*[\"'])([A-Za-z_$][\w$]*)(?:[\"']\s*\])?\s*=\s*(?=[\[{\"'])")
JSON_PARSE = re.compile(r"JSON\.parse\(\s*([\"'])")
DATA_OZ = re.compile(r"\bdata-([a-z0-9_-]+)=\"(\{&quot;.*?\}|\[\{&quot;.*?\}\])\"", re.S | re.I)
ID_AL = re.compile(r"\bid=[\"']([^\"']+)[\"']", re.I)
KUCUK = 200  # daha kısa bloklar gürültü sayılır
ATLA_ADI = re.compile(r"(gtm|datalayer|analytics|consent|cookie|i18n|locali[sz]ation|translations?)", re.I)


def _coz(metin: str, bas: int):
    try:
        veri, son = json.JSONDecoder().raw_decode(metin, bas)
        return veri, son
    except Exception:
        return None, bas


def gomulu_json(sayfa: str) -> list[tuple[str, object]]:
    """[(kaynak_adı, veri), …] büyükten küçüğe."""
    bulunan: list[tuple[str, object, int]] = []
    for m in SCRIPT_JSON.finditer(sayfa):
        oz = m.group(1) + m.group(3)
        ad = (ID_AL.search(oz) or [None, None])[1] or ("ld+json" if m.group(2) else "application/json")
        govde = m.group(4).strip()
        if len(govde) < KUCUK or ATLA_ADI.search(ad):
            continue
        try:
            bulunan.append((f"script#{ad}", json.loads(_html.unescape(govde) if govde.startswith("&") else govde), len(govde)))
        except Exception:
            continue
    for m in ATAMA.finditer(sayfa):
        ad = m.group(1)
        if ATLA_ADI.search(ad):
            continue
        bas = m.end()
        if sayfa[bas] in "\"'":  # window.X = "…json…" (string içinde JSON)
            dizgi, son = _coz(sayfa, bas) if sayfa[bas] == '"' else (None, bas)
            if isinstance(dizgi, str) and dizgi[:1] in "[{":
                try:
                    veri = json.loads(dizgi)
                    bulunan.append((f"window.{ad}", veri, len(dizgi)))
                except Exception:
                    pass
            continue
        veri, son = _coz(sayfa, bas)
        if veri is not None and son - bas >= KUCUK:
            bulunan.append((f"window.{ad}", veri, son - bas))
    for m in DATA_OZ.finditer(sayfa):
        ham = _html.unescape(m.group(2))
        if len(ham) < KUCUK or ATLA_ADI.search(m.group(1)):
            continue
        try:
            bulunan.append((f"data-{m.group(1)}", json.loads(ham), len(ham)))
        except Exception:
            continue
    # aynı kaynaktan birden çok varsa en büyüğü
    tekil: dict[str, tuple[object, int]] = {}
    for ad, veri, boy in bulunan:
        if ad not in tekil or boy > tekil[ad][1]:
            tekil[ad] = (veri, boy)
    return [(ad, v) for ad, (v, _) in sorted(tekil.items(), key=lambda kv: -kv[1][1])]
