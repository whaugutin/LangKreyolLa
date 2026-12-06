"""Download Fatiman-TTS-v1 (Haitian Creole TTS) into models/fatiman-tts-v1.

Usage (from the project root, after `pip install -e ".[voice]"`):
    .venv\\Scripts\\python.exe scripts\\download_tts_model.py            # one voice
    .venv\\Scripts\\python.exe scripts\\download_tts_model.py --all-voices
    .venv\\Scripts\\python.exe scripts\\download_tts_model.py --info      # no download

Before downloading, the script shows the model card facts (license, size),
the free disk space and the RAM, then asks for confirmation ("oui").
The repository is public: no token is needed, none is written here.
A pinned revision is downloaded, so every member gets the same files.
"""

import argparse
import ctypes
import json
import shutil
import sys
from pathlib import Path

REPO_ID = "jsbeaudry/Fatiman-TTS-v1"
REVISION = "e8656f693b17a4fd4f7c7f1edd6eef681e4dd8c1"  # checked 2026-12-06
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = PROJECT_ROOT / "models" / "fatiman-tts-v1"
BASE_FILES = ["README.md", "config.template.yaml", "model.safetensors", "tokenizer.json"]
VOICES = ["female1", "female2", "female3", "female4", "female5", "female6", "man1", "man2", "man3"]
API_URL = f"https://huggingface.co/api/models/{REPO_ID}/revision/{REVISION}?blobs=true"


def _gib(n: float) -> str:
    return f"{n / 1024**3:.2f} Gio"


def ram_bytes() -> tuple[int, int] | None:
    """(total, available) physical memory on Windows, else None."""
    if sys.platform != "win32":
        return None

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(MemoryStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.ullTotalPhys, status.ullAvailPhys


def model_card() -> dict:
    """Card data and file sizes from the Hugging Face API (public, no token)."""
    import httpx

    response = httpx.get(API_URL, timeout=20, follow_redirects=True)
    response.raise_for_status()
    data = response.json()
    sizes = {s["rfilename"]: s.get("size") or 0 for s in data.get("siblings", [])}
    return {
        "license": (data.get("cardData") or {}).get("license"),
        "base_model": (data.get("cardData") or {}).get("base_model"),
        "gated": data.get("gated"),
        "sizes": sizes,
    }


def wanted_files(voices: list[str]) -> list[str]:
    return BASE_FILES + [f"voices/{v}.safetensors" for v in voices]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--voice", default="female1", choices=VOICES)
    parser.add_argument("--all-voices", action="store_true")
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    parser.add_argument("--info", action="store_true", help="show the facts, download nothing")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args()

    voices = VOICES if args.all_voices else [args.voice]
    files = wanted_files(voices)
    card = model_card()
    total = sum(card["sizes"].get(f, 0) for f in files)
    target = args.target.resolve()
    existing = next(p for p in (target, *target.parents) if p.exists())
    free = shutil.disk_usage(existing).free
    ram = ram_bytes()

    print(json.dumps({"repo": REPO_ID, "revision": REVISION, **{k: card[k] for k in ("license", "base_model", "gated")}}, indent=2))
    print("Fichiers :")
    for name in files:
        print(f"  {name:32} {_gib(card['sizes'].get(name, 0))}")
    print(f"Total à télécharger : {_gib(total)}")
    print(f"Destination : {target}")
    print(f"Espace disque libre : {_gib(free)}")
    if ram:
        print(f"RAM : {_gib(ram[0])} au total, {_gib(ram[1])} disponible")
    print("Crédit : Fatiman-TTS-v1 par jsbeaudry, CC-BY-4.0, basé sur Pocket TTS par Kyutai.")

    if args.info:
        return 0
    if free < total * 1.2:
        print("Espace disque insuffisant (marge de 20 % requise). Abandon.")
        return 1
    if not args.yes and input("Télécharger ces fichiers ? Tapez « oui » : ").strip().lower() != "oui":
        print("Abandon : rien n'a été téléchargé.")
        return 1

    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print('huggingface_hub manque : installez d\'abord pip install -e ".[voice]".')
        return 1
    target.mkdir(parents=True, exist_ok=True)
    snapshot_download(REPO_ID, revision=REVISION, local_dir=target, allow_patterns=files)
    missing = [f for f in files if not (target / f).is_file()]
    if missing:
        print(f"Fichiers manquants après téléchargement : {missing}")
        return 1
    print("Terminé. Dans .env :")
    print(f"LANGKREYOLLA_TTS_MODEL_DIR={target}")
    print(f"LANGKREYOLLA_TTS_VOICE={voices[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
