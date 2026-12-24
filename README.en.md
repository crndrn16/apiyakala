# apiyakala

[![CI](https://github.com/crndrn16/apiyakala/actions/workflows/test.yml/badge.svg)](https://github.com/crndrn16/apiyakala/actions/workflows/test.yml)

[Türkçe](README.md) · MIT · Python 3.10+

<p align="center"><img src="docs/demo.gif" width="300" alt="apiyakala demo: a working client from a sample site in one command"></p>

**One command turns a website into a tested API client.** apiyakala ("catch the API" in Turkish) opens the
site in a headless browser, captures the requests the page makes in the background (and data embedded in the
HTML), filters out the noise, masks every secret, has a model write a client, **runs it to prove it works**,
and feeds errors back until it does.

```bash
apiyakala https://test.canerduran.com/kirpi/ "listing title, price, city and seller rating, all pages"
# → ~/apiyakala-ciktilar/test.canerduran.com-…/istemci.py  (works ✓, ~1.5 min)
```

[Kirpi Pazar](https://test.canerduran.com/kirpi/) is a fictional demo marketplace made for trying the tool:
its listings come from an endpoint that requires a session key. apiyakala finds the flow without ever showing
the key to the model, and the generated client fetches a fresh key from the site on every run.

## Requirements

- **No API key needed.** Have **Claude Code** (Claude Pro/Max subscription) or the **Codex CLI** (ChatGPT
  subscription) installed and logged in; usage comes out of your subscription, no per-token billing.
  `--model yok` produces a simple skeleton with no AI at all (it won't solve pagination or session keys).
- **Windows, macOS and Linux.** How generated code is test-run depends on the platform:
  - **Linux:** full sandbox (bubblewrap): no home dir, separate network, one exit through a checking proxy.
  - **Windows and macOS:** "light protection", only when you pass `--hafif` or answer "e" when asked;
    otherwise the client is generated but not run on your machine. The Python client first passes a strict allowlist (no files,
    no commands, no direct sockets, no disabling the proxy, no changing environment variables), then runs in a
    process with a freshly built environment where all traffic goes through the proxy. Secrets still live only
    in the proxy. It is weaker than the sandbox: the code runs with your user's rights.
  - JS clients (`--dil js`) and the Codex model are test-run on Linux only; on Windows/macOS use Python and
    `--model claude`.
  - Tested on: Ubuntu 24.04 (Python 3.12) and Windows (Python 3.13, no WSL). Not yet tried on a real Mac.
- Python 3.10+ and Playwright Chromium (install steps below).

## Why

The manual way: open DevTools, dig through hundreds of requests for the one that carries the data, copy
headers, work out pagination, write the client, try it. apiyakala does that in one command, and it was built
so that pointing an LLM at untrusted web content stays safe:

- **Secrets never reach the model.** Cookies, `Authorization`, tokens, session and API keys, and any custom
  header whose value looks like a credential become `{{GIZLI_N}}` placeholders. Real values stay in a local
  `gizli.env` (mode 600).
- **The model has no tools.** Claude runs with `--tools ""`; Codex runs tool-less inside a jail.
- **Generated code is treated as hostile.** A static check (Python AST allow-list) runs first, then the code
  executes inside **bubblewrap**: empty root, no home directory, an isolated network namespace.
- **The code never sees real secrets either.** Inside the sandbox every secret is a random stand-in. A
  TLS-intercepting proxy swaps in the real value only for the exact method + host + path prefix where the
  browser originally sent it; anything else is rejected. Values echoed back by the site are re-masked.
- **Allow-listed network.** The only way out is the host proxy: site domains only, SNI = CONNECT = Host
  enforced, strict request parsing, real certificate validation upstream.
- **No local network.** localhost, private ranges, cloud metadata (169.254.169.254) and IPv6 equivalents are
  refused, including redirects and websockets.
- **Works without a JSON API too.** Next.js `__NEXT_DATA__`, `window.__STATE__`, JSON script tags and
  JSON-in-a-string are unpacked.
- **Proven, not guessed.** The client makes real requests; empty output, mostly-null fields or a judge model
  saying "goal not met" send it back for another attempt (3 by default).
- **Runs on your subscription.** Default model is the local Claude Code CLI (`claude -p`); `--model codex`
  uses the Codex CLI, `--model yok` produces a model-free skeleton.

## FAQ

**Does it work on Mac?** Yes, macOS is supported, though it has not yet been tested on a real Mac. Full sandboxing is Linux-only; Python clients can be tested with light protection on macOS.

**Can I use it on Windows (WSL2)?** Yes. Windows has native installation instructions, and WSL2 can follow the Linux installation steps.

**Is it paid, and do I need an API key?** No separate API key is needed; Claude Code or Codex CLI usage comes from your subscription. `--model yok` creates a simple skeleton without AI.

**Can it handle sites that require login?** Sign in with your browser, export a HAR file, and pass it with `--har`; session cookies are kept in the local `gizli.env` file.

**Why might Cloudflare or other bot-protected sites fail?** A headless browser can be stopped by a Cloudflare challenge or similar strong bot protection; the tool does not bypass these protections.

**Where are the results saved?** By default, results go to `~/apiyakala-ciktilar/<domain>-<time>/`; use `--cikti` to choose another output root.

## Responsible use

apiyakala only reads traffic your browser already sees; it does not bypass logins, CAPTCHAs or paywalls.
Use it on sites you are allowed to access, respect their terms of service and rate limits, and mind data
protection law (GDPR etc.) when personal data is involved.

## Install

Linux and macOS:

```bash
git clone https://github.com/crndrn16/apiyakala ~/apiyakala && cd ~/apiyakala
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/playwright install chromium
ln -s ~/apiyakala/.venv/bin/apiyakala ~/.local/bin/apiyakala
sudo apt install bubblewrap        # Linux only: full sandbox
```

Windows (PowerShell):

```powershell
git clone https://github.com/crndrn16/apiyakala; cd apiyakala
py -m venv .venv; .venv\Scripts\pip install -e .
.venv\Scripts\playwright install chromium
.venv\Scripts\apiyakala doktor
```

You need either `claude` (Claude Code) or `codex` installed and logged in. `apiyakala doktor` shows anything
missing.

## Usage

```bash
apiyakala <url> "<goal>"                         # browse + extract + write + test
apiyakala <url> "<goal>" --ara "keyword"          # type into the search box while browsing
apiyakala <url> "<goal>" --tikla "Filter"         # click a button (repeatable)
apiyakala --har session.har "<goal>"              # logged-in sites: export a HAR from your browser
apiyakala tekrar <folder> --model codex           # regenerate from the same capture
apiyakala liste                                   # previous runs
apiyakala doktor                                  # check the environment
```

Main options: `--model claude|claude:opus|codex|yok`, `--dil python|js`, `--sure 20` (seconds of
auto-browsing), `--deneme 3` (fix attempts), `--yalniz-site` (block third-party endpoints), `--json`.

Exit codes: `0` working client, `1` generated but not verified, `2` bad arguments, `3` no data endpoint found.

The CLI messages and option names are Turkish; the generated code and its README are plain Python/JS.

## Output

```
~/apiyakala-ciktilar/<domain>-<time>/
  istemci.py         generated client (or istemci.mjs)
  ornek_cikti.txt    output of the last successful run
  README.md          endpoints found, how to run, what each secret is
  ozet.json          masked summary that was sent to the model
  gizli.env          real secrets (do not share)
  kayit.json         raw traffic (may contain secrets, do not share)
```

## Claude Code skill

`skills/apiyakala/SKILL.md` lets Claude Code call the tool when you ask things like "extract this site's API".

## Tests

```bash
.venv/bin/pip install -e '.[test]' && .venv/bin/python -m pytest -q
```

## License

MIT
