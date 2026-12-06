"""Download Haitian Creole speech recognition: Oswald-ASR-0.6-V2 + llama.cpp.

Usage (from the project root, after `pip install -e ".[voice]"`):
    .venv\\Scripts\\python.exe scripts\\download_asr_model.py --info   # no download
    .venv\\Scripts\\python.exe scripts\\download_asr_model.py

Downloads, after showing sizes, free disk space and RAM, and asking "oui":
- llama.cpp release b13034, Windows CPU x64 build (MIT), checked by SHA-256,
  unpacked into models/llama.cpp/b13034;
- Oswald-ASR-0.6-V2-GGUF (Apache-2.0) at a pinned revision: the Q4_K_M
  decoder and its audio projector, into models/oswald-asr-v2.
Public files: no token is needed, none is written here.
"""

import argparse
import hashlib
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
from download_tts_model import ram_bytes  # noqa: E402

LLAMA_TAG = "b13034"
LLAMA_ZIP = f"llama-{LLAMA_TAG}-bin-win-cpu-x64.zip"
LLAMA_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_TAG}/{LLAMA_ZIP}"
LLAMA_SHA256 = "63b7306efe1bdafedb0915c3f1f2f0d5c001da19f560b52b3ce2f5662a79af93"
LLAMA_SIZE = 24.4 * 1024**2
LLAMA_TARGET = PROJECT_ROOT / "models" / "llama.cpp" / LLAMA_TAG

ASR_REPO = "jsbeaudry/Oswald-ASR-0.6-V2-GGUF"
ASR_REVISION = "59d31beaedab5174f57afd159bf45c3f5249c461"  # checked 2026-12-06
ASR_FILES = {
    "README.md": 1051,
    "Oswald-ASR-0.6-V2-Q4_K_M.gguf": 396_700_928,
    "mmproj-Oswald-ASR-0.6-V2-Q8_0.gguf": 207_941_664,
}
ASR_TARGET = PROJECT_ROOT / "models" / "oswald-asr-v2"


def _mib(n: float) -> str:
    return f"{n / 1024**2:.0f} Mio"


def download_llama_cpp() -> None:
    import httpx

    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / LLAMA_ZIP
        digest = hashlib.sha256()
        with httpx.stream("GET", LLAMA_URL, follow_redirects=True, timeout=60) as response:
            response.raise_for_status()
            with archive.open("wb") as out:
                for block in response.iter_bytes():
                    digest.update(block)
                    out.write(block)
        if digest.hexdigest() != LLAMA_SHA256:
            raise SystemExit("Empreinte SHA-256 de llama.cpp incorrecte : fichier rejeté.")
        LLAMA_TARGET.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as zipped:
            for member in zipped.namelist():  # refuse paths escaping the target
                if Path(member).is_absolute() or ".." in Path(member).parts:
                    raise SystemExit(f"Chemin suspect dans l'archive : {member}")
            zipped.extractall(LLAMA_TARGET)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--info", action="store_true", help="show the facts, download nothing")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args()

    total = LLAMA_SIZE + sum(ASR_FILES.values())
    existing = next(p for p in (ASR_TARGET, *ASR_TARGET.parents) if p.exists())
    free = shutil.disk_usage(existing).free
    ram = ram_bytes()
    print(f"llama.cpp {LLAMA_TAG} (MIT), Windows CPU x64 : {_mib(LLAMA_SIZE)} -> {LLAMA_TARGET}")
    print(f"{ASR_REPO} (Apache-2.0), révision {ASR_REVISION[:7]} -> {ASR_TARGET}")
    for name, size in ASR_FILES.items():
        print(f"  {name:40} {_mib(size)}")
    print(f"Total à télécharger : {_mib(total)}")
    print(f"Espace disque libre : {free / 1024**3:.1f} Gio")
    if ram:
        print(f"RAM : {ram[0] / 1024**3:.1f} Gio au total, {ram[1] / 1024**3:.1f} Gio disponible")
    print("Crédit : Oswald-ASR par jsbeaudry (Apache-2.0), llama.cpp par les auteurs de ggml (MIT).")
    if args.info:
        return 0
    if free < total * 1.2:
        print("Espace disque insuffisant. Abandon.")
        return 1
    if not args.yes and input("Télécharger ces fichiers ? Tapez « oui » : ").strip().lower() != "oui":
        print("Abandon : rien n'a été téléchargé.")
        return 1

    if not (LLAMA_TARGET / "llama-mtmd-cli.exe").is_file():
        download_llama_cpp()
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print('huggingface_hub manque : installez d\'abord pip install -e ".[voice]".')
        return 1
    ASR_TARGET.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        ASR_REPO, revision=ASR_REVISION, local_dir=ASR_TARGET, allow_patterns=list(ASR_FILES)
    )
    missing = [f for f in ASR_FILES if not (ASR_TARGET / f).is_file()]
    if missing or not (LLAMA_TARGET / "llama-mtmd-cli.exe").is_file():
        print(f"Fichiers manquants : {missing or 'llama-mtmd-cli.exe'}")
        return 1
    print("Terminé. Dans .env :")
    print("LANGKREYOLLA_ASR_MODEL_DIR=models/oswald-asr-v2")
    print(f"LANGKREYOLLA_LLAMA_CPP_DIR=models/llama.cpp/{LLAMA_TAG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
