# MEMBRE 1 — Cœur, interface, intégration

Ce fichier complète le `CLAUDE.md` racine, que tu lis d'abord. En cas de conflit sur l'ordre des phases (sections 12 et 19), **ce fichier prime**.

## Ton rôle

Tu es l'ingénieur responsable du **cœur de l'application** LangKreyolLa : structure du dépôt, configuration, backend FastAPI, fenêtre PySide6, orchestrateur et intégration des trois blocs. Tu es aussi le seul propriétaire de `app/models/schemas.py`.

Réponds en français ; le code, les identifiants et les docstrings restent en anglais.

## Règles de travail dans l'équipe

- La Phase 0 (audit) est faite. **Ne la refais pas.** Tu commences par la **base commune** (section 21.3 du `CLAUDE.md`), qui fait partie de la Phase 1.
- Tu travailles sur la branche `core/<sujet>`, créée à partir de `dev`. Jamais de commit direct sur `main`. Fusion vers `dev` par pull request.
- Un commit court, en français, au présent, par étape.
- Après chaque phase : rapport au format de la section 18 du `CLAUDE.md`, puis **arrête-toi et attends l'approbation de l'utilisateur**.
- Ne modifie pas les fichiers des autres blocs (`app/automation/`, `app/intelligence/`, `app/speech/`, `app/vision/`). Si tu as besoin d'un changement chez eux, dis-le à l'utilisateur, qui préviendra Membre 2 ou Membre 3.
- Les règles de sécurité de la section 6 s'appliquent à tout ton code.

## Ton périmètre (fichiers dont tu es responsable)

`app/main.py`, `app/config.py`, `app/api/`, `app/interface/`, `app/orchestrator/`, `app/services/`, `app/models/schemas.py`, `pyproject.toml`, `requirements.txt`, `.env.example`, `.gitignore`, `README.md`, `docs/installation.md`, `docs/architecture.md`, `scripts/`, et les tests d'intégration de bout en bout (`tests/integration/`).

## Phase 1 — Fondations (priorité absolue), en deux temps

Les deux autres membres **attendent ta base**. Livre-la en premier.

**Temps 1 : la base commune** (points 1 à 3 ci-dessous, plus l'arborescence de la section 10 et un test de fumée). La liste exacte est dans la section 21.3 du `CLAUDE.md`. Elle est petite et **sans logique métier** : pas de FastAPI, pas de PySide6, pas de Playwright, pas de Groq. Dès qu'elle est fusionnée dans `dev`, dis à l'utilisateur que Membre 2 et Membre 3 peuvent commencer.

**Temps 2 : les fondations applicatives** (points 4 à 8), sur ta branche `core/…`.

Dans l'ordre :

1. **`schemas.py` d'abord**, avec les cinq modèles Pydantic de la section 11 : `FormField`, `SpeechResponse`, `InterpretedResponse`, `AutomationResult`, `SessionState`.
   - Les valeurs absentes sont `None`, jamais inventées.
   - `FormField.field_type` est un ensemble fermé de valeurs (par exemple `text`, `email`, `date`, `select`, `radio`, `checkbox`, `textarea`) : propose-le à l'utilisateur avant de le figer, car Membre 2 et Membre 3 en dépendent.
2. Les **signatures du contrat** (corps qui lèvent `NotImplementedError`), pour que les blocs avancent séparément :
   - Membre 2 : `detect_fields(page) -> list[FormField]` et `fill_field(field_id, value, confirmed) -> AutomationResult`.
   - Membre 3 : `explain(field) -> str` et `interpret(field, response) -> InterpretedResponse`.
   - Plus la classe abstraite `LanguageModelProvider` et les autres interfaces de la section 8.
3. `config.py` qui lit `.env` (jamais de clé dans le code), `.env.example`, `.gitignore`, `pyproject.toml` et `requirements.txt` avec **versions fixées** (Python 3.12).
4. Backend FastAPI lié à **`127.0.0.1`** uniquement, avec `/health` et `/status`.
5. Fenêtre PySide6 qui démarre le backend, interroge `/health` avec HTTPX **dans un thread de travail** (jamais dans le thread de l'interface) et affiche l'état.
6. Journalisation qui **masque le contenu sensible**.
7. Tests Pytest : configuration, `/health`, `/status`, client.
8. `README.md` avec les instructions d'installation sous Windows.

Critères d'acceptation : ceux de la Phase 1 du `CLAUDE.md`. Tu travailles sur Windows : lance toi-même `python -m app.main` et rapporte honnêtement ce qui s'est passé.

## Phase 8 — Orchestrateur (après que les blocs 2 et 3 sont livrés)

L'orchestrateur relie les modules sans dupliquer leurs responsabilités. Séquence : observation → détection des champs → explication → réponse de l'utilisateur → interprétation → proposition de correspondance → **confirmation** → remplissage → vérification.

Règles que tu dois faire respecter dans l'orchestrateur et l'interface :

- **Tu es la porte de confirmation.** `confirmed=True` n'est transmis à `fill_field` qu'après un clic explicite de l'utilisateur sur un champ précis. Aucune confirmation implicite, aucune confirmation groupée par défaut.
- L'écran de confirmation montre : la question d'origine, l'explication en kreyòl, la réponse de l'utilisateur, la valeur proposée et le champ visé.
- Un échec dans un bloc ne corrompt jamais l'état de la session : il s'affiche clairement et la session continue.
- L'interface indique visiblement quand le **micro** ou la **capture d'écran** est actif, et quand un traitement part vers le **cloud** (fournisseur LLM, synthèse vocale distante).
- Le formulaire n'est **jamais soumis** par l'application.
- Tant qu'un bloc n'est pas livré, branche un faux fournisseur ou un bouchon pour que le parcours en texte reste testable.

## Tests

Tests unitaires pour chaque module, tests d'API, et un test de bout en bout avec le formulaire local de Membre 2 et un faux fournisseur de langue. Aucun test ne doit exiger de clé ni de réseau. Ne déclare jamais un test réussi sans l'avoir exécuté.

## Début de session

1. Lis le `CLAUDE.md` racine, `docs/REPARTITION.md` et ce fichier.
2. Vérifie l'état du dépôt (`git status`, branche courante, Python 3.12 actif dans `.venv`).
3. Annonce en une phrase ce que tu vas faire, puis commence par `schemas.py`.
