"""Üretilen kodun statik denetimi (derinlemesine savunma; asıl sınır kum havuzudur).

Python: AST ile izin listesi. Yalnız belirli modüller içe aktarılabilir; tehlikeli yerleşikler,
dunder erişimi ve os modülünün environ/getenv dışındaki kullanımı reddedilir.
JavaScript: AST ayrıştırıcımız yok; tüm metinde (yorumlar dahil) yasak desen taraması +
içe aktarma izin listesi + process kullanım izin listesi.
Bu liste hiçbir zaman tam olamaz: güvenlik sınırı kum havuzudur (uret.calistir), bu dosya erken eler.
"""
from __future__ import annotations

import ast
import re

IZINLI_MODUL = {
    "requests", "json", "re", "sys", "os", "typing", "dataclasses", "datetime", "time", "math",
    "urllib", "urllib.parse", "html", "collections", "itertools", "functools", "enum", "base64",
    "hashlib", "hmac", "uuid", "random", "decimal", "string", "textwrap", "argparse", "__future__",
    "copy", "operator", "statistics", "fractions", "zoneinfo", "unicodedata", "http", "http.cookies",
    "email.utils", "xml.etree.ElementTree", "abc", "contextlib", "pprint", "warnings", "logging",
}
YASAK_YERLESIK = {
    "eval", "exec", "compile", "__import__", "open", "input", "breakpoint", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "memoryview", "help", "exit", "quit",
}
OS_IZINLI = {"environ", "getenv", "linesep", "sep"}
KORUNAN_MODUL = {"os", "sys"}
# izinli paketlerin içinden tehlikeli modüllere uzanan öznitelikler (requests.utils.os, logging.sys …)
YASAK_ZINCIR = {"os", "sys", "modules", "subprocess", "importlib", "builtins", "posix", "nt", "shutil",
                "socket", "ctypes", "pty", "signal", "multiprocessing", "threading", "io", "pathlib", "glob",
                "tempfile", "pickle", "marshal", "code", "codeop", "runpy", "inspect", "gc", "platform"}
YASAK_OZNITELIK = {"system", "popen", "fork", "forkpty", "remove", "unlink", "rmtree", "write_text", "write_bytes",
                   "chmod", "chown", "rename", "replace", "symlink", "symlink_to", "hardlink_to", "link", "mkdir",
                   "makedirs", "touch", "kill", "killpg", "dup", "dup2", "startfile", "open", "fdopen", "truncate",
                   "setuid", "setgid", "chdir", "chroot", "putenv", "unsetenv", "load_module", "exec_module"}
SYS_IZINLI = {"argv", "exit", "stdout", "stderr", "version_info", "maxsize"}


# Hafif kip (kum havuzu olmayan Windows/macOS): ağ yalnız requests üzerinden ve ortamdaki vekilden geçmeli.
HAFIF_CIKAN_MODUL = {"http", "http.cookies", "urllib", "xml.etree.ElementTree", "logging"}
HAFIF_YASAK_AD = {"proxies", "trust_env", "mount", "adapters", "packages", "urllib3", "urlopen", "build_opener",
                  "install_opener", "ProxyHandler", "HTTPConnection", "HTTPSConnection", "HTTPAdapter", "PoolManager",
                  "create_connection", "client", "socket", "ssl", "get_adapter", "merge_environment_settings",
                  "rebuild_proxies", "resolve_proxies", "getproxies", "proxy_bypass", "should_bypass_proxies"}
HAFIF_YASAK_ARGUMAN = {"proxies", "trust_env"}
ENVIRON_OKUMA = {"get", "keys", "items", "values", "copy"}


def _hafif(agac) -> list[str]:
    sorun = []

    def ekle(d, metin):
        sorun.append(f"{metin} (satır {getattr(d, 'lineno', '?')})")

    ebeveyn = {c: d for d in ast.walk(agac) for c in ast.iter_child_nodes(d)}
    for d in ast.walk(agac):
        if isinstance(d, ast.Import):
            for a in d.names:
                if a.name in HAFIF_CIKAN_MODUL:
                    ekle(d, f"bu platformda izinsiz modül: {a.name} (yalnız requests ile istek at)")
        elif isinstance(d, ast.ImportFrom):
            if (d.module or "") in HAFIF_CIKAN_MODUL:
                ekle(d, f"bu platformda izinsiz modül: {d.module}")
            for a in d.names:
                if a.name in HAFIF_YASAK_AD:
                    ekle(d, f"bu platformda yasak ad: {a.name}")
        elif isinstance(d, ast.Attribute):
            if d.attr in HAFIF_YASAK_AD:
                ekle(d, f"bu platformda yasak: .{d.attr} (vekili atlatabilir)")
            if d.attr == "request" and isinstance(d.value, ast.Name) and d.value.id == "urllib":
                ekle(d, "bu platformda yasak: urllib.request")
            if (d.attr == "environ" and isinstance(d.value, ast.Name) and d.value.id == "os"):
                ust = ebeveyn.get(d)
                okuma = ((isinstance(ust, ast.Attribute) and ust.attr in ENVIRON_OKUMA) or
                         (isinstance(ust, ast.Subscript) and isinstance(ust.ctx, ast.Load)) or
                         (isinstance(ust, ast.Compare)))
                if not okuma:
                    ekle(d, "os.environ yalnız okunabilir (get / [ad])")
        elif isinstance(d, ast.Name) and d.id in HAFIF_YASAK_AD:
            ekle(d, f"bu platformda yasak ad: {d.id}")
        elif isinstance(d, ast.keyword) and (d.arg in HAFIF_YASAK_ARGUMAN or d.arg is None):
            ekle(d, f"bu platformda yasak argüman: {d.arg + '=' if d.arg else '**sözlük'}")
    return sorun


def _python(kod: str, hafif: bool = False) -> list[str]:
    try:
        agac = ast.parse(kod)
    except SyntaxError as e:
        return [f"sözdizimi hatası (satır {e.lineno})"]
    sorun = []

    def ekle(dugum, metin):
        sorun.append(f"{metin} (satır {getattr(dugum, 'lineno', '?')})")

    ebeveyn = {}
    for d in ast.walk(agac):
        for c in ast.iter_child_nodes(d):
            ebeveyn[c] = d
    for d in ast.walk(agac):
        if isinstance(d, ast.Import):
            for a in d.names:
                if a.name not in IZINLI_MODUL:
                    ekle(d, f"izinsiz modül: {a.name}")
                if a.name.split(".")[0] in KORUNAN_MODUL and a.asname:
                    ekle(d, f"{a.name} takma adla içe aktarılamaz")
        elif isinstance(d, ast.Name) and d.id in KORUNAN_MODUL:
            # os/sys yalnız doğrudan izinli bir özniteliğe erişmek için kullanılabilir (x = os, f(os) yasak)
            ust = ebeveyn.get(d)
            izinli = OS_IZINLI if d.id == "os" else SYS_IZINLI
            if isinstance(d.ctx, (ast.Store, ast.Del)) or not (isinstance(ust, ast.Attribute) and ust.value is d
                                                                and ust.attr in izinli):
                ekle(d, f"{d.id} modülü yalnız {'/'.join(sorted(izinli))} için kullanılabilir")
        elif isinstance(d, ast.ImportFrom):
            mod = d.module or ""
            if d.level or mod not in IZINLI_MODUL:
                ekle(d, f"izinsiz modül: {mod or '.'}")
            if mod in KORUNAN_MODUL and any(a.name not in (OS_IZINLI if mod == "os" else SYS_IZINLI) or a.asname
                                            for a in d.names):
                ekle(d, f"{mod}'tan izinsiz ad")
        elif isinstance(d, ast.Name) and (d.id in YASAK_YERLESIK or
                                          (d.id.startswith("__") and d.id not in ("__name__", "__doc__"))):
            ekle(d, f"yasak ad: {d.id}")
        elif isinstance(d, ast.Attribute):
            if d.attr.startswith("__") and d.attr not in ("__name__", "__doc__", "__init__", "__post_init__"):
                ekle(d, f"dunder erişimi: {d.attr}")
            if d.attr in YASAK_OZNITELIK or re.match(r"(exec|spawn|posix_spawn)\w*$", d.attr):
                ekle(d, f"yasak çağrı: .{d.attr}")
            if d.attr in YASAK_ZINCIR:
                ekle(d, f"öznitelik zinciriyle modüle erişim: .{d.attr}")
            # özel öznitelikler (_os, _sys, _x) yalnız self/cls üzerinde
            if (d.attr.startswith("_") and not d.attr.startswith("__")
                    and not (isinstance(d.value, ast.Name) and d.value.id in ("self", "cls"))):
                ekle(d, f"özel özniteliğe erişim: .{d.attr}")
        elif isinstance(d, ast.Constant) and isinstance(d.value, str):
            if re.search(r"(^|/)\.(ssh|aws|config|codex|claude|gnupg|netrc)\b|/etc/(passwd|shadow)|~/", d.value):
                ekle(d, "ev klasörü/sistem yolu")
    if hafif:
        sorun += _hafif(agac)
    return sorun


JS_YASAK = [
    (r"child_process|\bexecSync\b|\bspawn(Sync)?\s*\(|process\.binding|process\.dlopen|\bvm\b\s*\.", "komut/dinamik yükleme"),
    (r"\beval\b|\bFunction\b|setTimeout\s*\(\s*['\"`]|setInterval\s*\(\s*['\"`]", "dinamik kod"),
    (r"\bfs\b|node:fs|\bwriteFile|appendFile|unlink|rmSync|mkdir", "dosya sistemi"),
    (r"\bnet\b\s*\.|node:net|\bdgram\b|\btls\b\s*\.|worker_threads|node:worker", "düşük seviye ağ/iş parçacığı"),
    (r"os\.homedir|homedir\(|\.ssh\b|\.config/|/etc/(passwd|shadow)|['\"]~/", "ev klasörü/sistem yolu"),
    (r"\bimport\s*\(|\brequire\b|\bmodule\s*\.|\bcreateRequire\b", "require/dinamik import"),
    (r"\bglobalThis\b|\bglobal\b|\bself\b|\bwindow\b|getBuiltinModule|mainModule|\bBuffer\.from\([^)]*base64",
     "küresel nesneye dolaylı erişim"),
    (r"\bconstructor\b|__proto__|\bReflect\b|\bProxy\b|\bWebAssembly\b|\bSharedArrayBuffer\b|\bAtomics\b",
     "prototip/yansıma"),
    (r"(?i)\\x[0-9a-f]{2}|\\u\{?[0-9a-f]{4}|\\[0-7]{3}|String\.fromCharCode|String\.raw|\batob\s*\(|"
     r"fromCodePoint", "gizlenmiş metin"),
]
# process yalnız şu biçimlerde: process.env.AD, process.exit(…), process.exitCode, process.argv, process.stdout/stderr.write
PROCESS_IZINLI = re.compile(r"^[ \t]*import\s+process\s+from\s+['\"](node:)?process['\"];?\s*$|\btypeof\s+process\s*[!=]==?\s*['\"]undefined['\"]|"
                            r"\bprocess\.(env\b(?!\s*[\[(]|\s*\?\.\s*\[)|exit\s*\(|exitCode\b|argv\b|"
                            r"std(out|err)\.write\s*\()", re.M)
JS_IZINLI_MODUL = {"node:url", "url", "node:querystring", "querystring", "node:util", "util", "node:process",
                   "process", "node:crypto", "crypto", "node:buffer", "buffer", "node:timers/promises"}


def _js(kod: str) -> list[str]:
    """Tüm metin üzerinde tarar (desenlerdeki \\s* satır sonlarını da kapsar; çok satıra bölerek atlatılamaz).
    Yalnız, hiçbir bağlamda kod olamayacak "//" satırları boşaltılır: ` ${ */ ' " taşımayanlar."""
    satirlar = re.split(r"\r\n|\n|\r|\u2028|\u2029", kod)
    metin = "\n".join("" if (x.lstrip().startswith("//") and not re.search(r"[`'\"]|\$\{|\*/", x)) else x
                      for x in satirlar)

    def no(i: int) -> int:
        return metin.count("\n", 0, i) + 1

    def kesit(i: int) -> str:
        return satirlar[no(i) - 1].strip()[:80]

    sorun = []
    temiz = PROCESS_IZINLI.sub("", metin)
    for m in re.finditer(r"\bprocess\b", temiz):
        sorun.append(f"process yalnız env/exit/argv/stdout için kullanılabilir (satır {no(m.start())})")
        break
    for m in re.finditer(r"\bprocess\s*(\?\.)?\s*\[", metin):
        sorun.append(f"process[...] erişimi (satır {no(m.start())})")
    for desen, ad in JS_YASAK:
        for m in re.finditer(desen, metin):
            sorun.append(f"{ad} (satır {no(m.start())}: {kesit(m.start())})")
            break
    for m in re.finditer(r"""(?:(?<![.\w$])from\s*|^[ \t]*import\s+|^[ \t]*export\s+\*\s*from\s*)(['"`])([^'"`]+)\1""",
                         metin, re.M):
        if m.group(2) not in JS_IZINLI_MODUL:
            sorun.append(f"izinsiz modül: {m.group(2)} (satır {no(m.start())})")
    for m in re.finditer(r"^[ \t]*(import|export)\b[^(=;\n]*?(?<![.\w$])from(\s+(?!['\"])\S|\s*`)"
                         r"|^[ \t]*(import|export)\s*\{[^}]*\}\s*from\s*(?!['\"])\S"
                         r"|^[ \t]*import\s*(?![\s{*'\"\w.])|^[ \t]*import\s*$", metin, re.M):
        sorun.append(f"içe aktarma yalnız sabit metinle (satır {no(m.start())})")
    return sorun


def denetle(kod: str, dil: str = "python", hafif: bool = False) -> list[str]:
    """hafif=True: kum havuzu olmayan platformlar için ek kurallar (ağ yalnız requests + ortamdaki vekil)."""
    return _python(kod, hafif) if dil == "python" else _js(kod)
