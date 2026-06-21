"""Utilidades compartilhadas: logging, .env, HTTP, ffmpeg, paths."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import requests

APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
ASSETS_DIR = APP_DIR / "assets"

# ----------------------------------------------------------------------------- logging
_COLORS = {"info": "\033[0;36m", "ok": "\033[0;32m", "warn": "\033[0;33m",
           "err": "\033[0;31m", "step": "\033[1;35m"}
_RESET = "\033[0m"


def log(msg: str, level: str = "info") -> None:
    color = _COLORS.get(level, "")
    prefix = {"step": "▶", "ok": "✓", "warn": "!", "err": "✗"}.get(level, "·")
    print(f"{color}{prefix} {msg}{_RESET}", file=sys.stderr, flush=True)


def die(msg: str) -> "NoReturn":  # type: ignore[name-defined]
    log(msg, "err")
    sys.exit(1)


# ----------------------------------------------------------------------------- .env
def load_env(path: Path) -> dict:
    """Carrega .env simples (KEY=VALUE) sem dependência externa. Também popula os.environ."""
    import os
    env: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip(), val.strip()
            # remove comentário inline ( # ...), exceto se o valor estiver entre aspas
            if val[:1] not in ('"', "'"):
                hashpos = val.find("#")
                if hashpos != -1 and (hashpos == 0 or val[hashpos - 1].isspace()):
                    val = val[:hashpos].rstrip()
            val = val.strip().strip('"').strip("'")
            if val:
                env[key] = val
    # variáveis já no ambiente têm prioridade
    for k, v in os.environ.items():
        if v:
            env.setdefault(k, v)
            env[k] = v if v else env.get(k, "")
    for k, v in env.items():
        os.environ.setdefault(k, v)
    return env


# ----------------------------------------------------------------------------- texto
def slugify(name: str) -> str:
    norm = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    norm = re.sub(r"[^\w\s-]", "", norm).strip().lower()
    return re.sub(r"[-\s]+", "-", norm) or "filme"


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------- HTTP
def http_get_json(url: str, params: dict | None = None, headers: dict | None = None,
                  retries: int = 3, timeout: int = 30):
    last = None
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=headers, timeout=timeout)
            if r.status_code == 429:
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET falhou {url}: {last}")


def http_get_bytes(url: str, dest: Path, params: dict | None = None,
                   headers: dict | None = None, retries: int = 3, timeout: int = 60) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=headers, timeout=timeout, stream=True)
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    f.write(chunk)
            return dest
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"download falhou {url}: {last}")


def http_post_json(url: str, payload: dict, headers: dict | None = None,
                   retries: int = 3, timeout: int = 120):
    last = None
    for attempt in range(retries):
        try:
            r = requests.post(url, json=payload, headers=headers, timeout=timeout)
            if r.status_code == 429:
                time.sleep(3 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"POST falhou {url}: {last}")


# ----------------------------------------------------------------------------- ffmpeg
def have_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def run(cmd: list[str], quiet: bool = True) -> None:
    """Roda um comando externo (ex.: ffmpeg). Levanta erro com saída em caso de falha."""
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        tail = (res.stderr or "")[-2000:]
        raise RuntimeError(f"comando falhou ({cmd[0]}):\n{tail}")
    if not quiet and res.stderr:
        log(res.stderr[-500:], "info")


def ffprobe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True,
    )
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def find_font(preferred: str | None = None, bold: bool = True) -> str | None:
    """Encontra um .ttf utilizável (config > assets > fontes do sistema)."""
    candidates: list[Path] = []
    if preferred:
        candidates.append(Path(preferred))
    candidates += list(ASSETS_DIR.glob("fonts/*.ttf")) + list(ASSETS_DIR.glob("fonts/*.otf"))
    sysfonts = [
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/TTF/Arial.ttf",
        "/usr/share/fonts/noto/NotoSans-Bold.ttf",
    ]
    candidates += [Path(p) for p in sysfonts]
    for c in candidates:
        if c and Path(c).exists():
            return str(c)
    # último recurso: qualquer ttf do sistema
    for base in ("/usr/share/fonts", "/usr/local/share/fonts"):
        hits = list(Path(base).rglob("*Bold*.ttf")) or list(Path(base).rglob("*.ttf"))
        if hits:
            return str(hits[0])
    return None
