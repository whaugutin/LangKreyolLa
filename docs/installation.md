# Installation (Windows 10/11)

Prérequis : Windows 10 ou 11, Git, [uv](https://docs.astral.sh/uv/) et Python 3.12 (64 bits).
Python 3.14 n'est pas recommandé : PySide6 et les autres paquets sont fixés pour 3.12.

```powershell
git clone https://github.com/whaugutin/LangKreyolLa.git
cd LangKreyolLa
uv python install 3.12
uv venv --python 3.12 .venv
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt
copy .env.example .env    # optionnel : les valeurs par défaut suffisent
python -m app.main
python -m pytest -q
```

Procédure validée avec uv sous Windows (Python 3.12.12). La variante `py -3.12 -m venv`
+ `pip install -r requirements.txt` n'a pas été testée.

## Remarques

- Le backend écoute uniquement sur `127.0.0.1` (port 8765 par défaut).
- Si le téléchargement tombe en timeout : `$env:UV_HTTP_TIMEOUT = "300"` puis relancer.
- On installe `PySide6-Essentials` (et non `PySide6`) : le paquet complet est beaucoup plus lourd.
- Playwright n'est pas encore dans `requirements.txt` (bloc navigateur, à demander à Membre 1).
- Les clés API (Groq, Gemini) vont uniquement dans `.env`, jamais dans Git.