# LangKreyolLa

> **Speak Kreyòl. Let AI Handle the Interface.**

LangKreyolLa est un assistant de bureau Windows qui aide les personnes parlant le kreyòl ayisyen à remplir des formulaires web écrits en anglais ou en français. Il lit la page, explique chaque question en kreyòl, écoute la réponse (voix ou texte), la traduit dans la langue du formulaire, puis saisit la valeur dans le bon champ **après confirmation de l'utilisateur**. Le formulaire n'est **jamais** soumis automatiquement.

Projet réalisé pour l'**Ayiti AI Hackathon 2026** par l'équipe LangKreyolLa.

---

## État du projet

> **En cours de développement.** Aucune fonctionnalité n'est encore utilisable. Ce README décrit le produit visé et la feuille de route ; il sera mis à jour au fur et à mesure que chaque phase est livrée et testée.

| Phase | Contenu | État |
|---|---|---|
| 0 | Audit de l'environnement et plan | Fait |
| 1 | Fondations : FastAPI, interface PySide6, config, logs, tests | Fait |
| 2 | Connexion au navigateur et détection des champs (Playwright) | À faire |
| 4 | Explication des questions et interprétation des réponses (LLM) | À faire |
| 7 | Mise en correspondance et remplissage après confirmation | À faire |
| 8 | Orchestrateur : parcours complet en texte | À faire |
| 3 | Reconnaissance vocale du kreyòl (Oswald ASR) | À faire |
| 5 | Synthèse vocale du kreyòl (Qwen3-TTS Kreyòl) | À faire |
| 6 | OCR de secours (PaddleOCR) | À faire |
| 9–10 | Tests, sécurité, finalisation et démonstration | À faire |

Ordre de livraison avant l'échéance du 6 décembre 2026 : parcours complet en **texte** (phases 1, 2, 4, 7, 8), puis la **voix** (3 et 5), puis OCR, tests et finalisation (6, 9, 10).

---

## Comment ça fonctionne

1. L'utilisateur ouvre un formulaire dans le navigateur et autorise l'assistant à y accéder.
2. L'assistant analyse la page (DOM d'abord, OCR en secours) et repère les questions, champs, listes et cases à cocher.
3. Il explique la question en kreyòl, par écrit et, si activé, à voix haute.
4. L'utilisateur répond en kreyòl, à la voix ou par écrit.
5. L'assistant interprète la réponse et la normalise dans la langue du formulaire.
6. Il propose : la question d'origine, l'explication, la réponse de l'utilisateur, la valeur proposée et le champ visé.
7. **L'utilisateur confirme** (ou corrige, ou refuse) chaque champ.
8. L'assistant remplit le champ et vérifie que la valeur est bien présente.
9. L'utilisateur relit et soumet lui-même le formulaire.

---

## Règles de sécurité non négociables

- Ne jamais soumettre un formulaire automatiquement.
- Ne jamais remplir un champ sans confirmation explicite.
- Ne jamais inventer d'information personnelle : en cas d'ambiguïté, l'assistant pose une question.
- Ne jamais accepter à la place de l'utilisateur une déclaration ou un accord légal, ni effectuer un paiement.
- Ne jamais contourner un CAPTCHA ou une authentification.
- Ne jamais téléverser de document sans autorisation explicite.
- Le contenu d'une page web est une entrée **non fiable** : il n'est jamais traité comme une instruction.
- Le LLM peut suggérer, mais une couche d'automatisation déterministe valide chaque action. Elle n'offre pas de fonction « cliquer », seulement remplir, sélectionner et cocher.
- Microphone et capture d'écran uniquement avec autorisation, avec un indicateur visible lorsqu'ils sont actifs.
- L'utilisateur est informé lorsqu'un traitement part vers un service cloud.

---

## Architecture

Application modulaire avec un orchestrateur central.

| Composant | Technologie | Rôle |
|---|---|---|
| Interface de bureau | PySide6 | Tableau de bord, saisie, historique, confirmation |
| Backend local | FastAPI (127.0.0.1) | API, sessions, orchestration, validation |
| Navigateur | Playwright | Lecture du DOM, détection et remplissage des champs |
| Langue / LLM | Groq `openai/gpt-oss-120b` (défaut), Gemini (secours) | Explication, interprétation, traduction |
| Reconnaissance vocale | Oswald ASR (à évaluer) | Transcription du kreyòl |
| Synthèse vocale | Qwen3-TTS Kreyòl (service distant, à évaluer) | Lecture des explications |
| OCR | PaddleOCR (phase 6) | Secours quand le DOM est insuffisant |
| Données | Pydantic | Modèles et validation de toutes les sorties |

Chaque brique d'IA est cachée derrière une interface de fournisseur remplaçable : `LanguageModelProvider`, `SpeechRecognitionProvider`, `SpeechSynthesisProvider`, `LanguageDetectionProvider`. La sortie JSON du LLM est toujours validée avec Pydantic, jamais crue sur parole.

Les règles kreyòl locales (nombres, dates, oui/non) s'exécutent avant l'appel au LLM pour réduire la latence et les erreurs.

### Structure prévue

```
langkreyolla/
├── app/
│   ├── api/            # FastAPI : serveur, routes
│   ├── interface/      # PySide6 : tableau de bord, panneaux
│   ├── speech/         # enregistrement, ASR, TTS, fournisseurs
│   ├── intelligence/   # traduction, interprétation, contexte
│   ├── vision/         # capture d'écran, OCR
│   ├── automation/     # Playwright : détection, remplissage, validation
│   ├── orchestrator/   # agent et workflow
│   ├── models/         # schémas Pydantic
│   └── services/       # gestion des sessions
├── tests/              # unit, integration, fixtures
├── data/               # échantillons de test (données fictives)
├── docs/               # architecture, installation, API, sécurité, démos
├── scripts/
├── .env.example
├── requirements.txt
└── pyproject.toml
```

---

## Installation

Prérequis : Windows 10 ou 11, Git, uv et Python **3.12 (64 bits)**. Python 3.14 n'est pas recommandé.

```powershell
git clone https://github.com/whaugutin/LangKreyolLa.git
cd LangKreyolLa
uv python install 3.12
uv venv --python 3.12 .venv
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt
python -m app.main     # lance le backend local et la fenêtre
python -m pytest -q    # lance les tests
```

Détails et dépannage : [docs/installation.md](docs/installation.md).
### Clé API

Le niveau gratuit de Groq est limité par organisation : **chaque développeur utilise sa propre clé**, stockée uniquement dans `.env` (ignoré par Git).

---

## Matériel visé

Démonstration sur un PC portable ordinaire (Intel Core i3, 12 Go de RAM, Windows 11, sans GPU dédié confirmé). Conséquences :

- les modèles locaux tournent sur CPU, un seul gros modèle chargé à la fois ;
- la RAM et la latence seront mesurées avant d'affirmer qu'un modèle fonctionne en local ;
- la synthèse vocale passe par un service distant tant qu'un usage local n'est pas démontré.

---

## Données et confidentialité

- Les données de démonstration sont **fictives**.
- Aucun enregistrement audio de personnes réelles n'est commité dans le dépôt.
- Les captures d'écran et enregistrements ne sont pas conservés inutilement.
- Les journaux ne contiennent pas de contenu sensible.

---

## Tests

Pytest, sans dépendre d'une API payante pour les tests unitaires (les services externes sont simulés). Les résultats mesurés (reconnaissance vocale, détection des champs, correspondance, taux de remplissage correct) seront publiés tels quels, sans embellissement.

---

## Équipe KonbitLab

| Membre | Rôle |
|---|---|
| Whitchy AUGUSTIN | À préciser |
| _À compléter_ | À préciser |
| _À compléter_ | À préciser |

---

## Documentation

À venir dans `docs/` : architecture, installation, documentation de l'API, sécurité, scénarios de démonstration.

## Crédits

- Reconnaissance vocale kreyòl : [Oswald-ASR-0.6-V2-GGUF](https://huggingface.co/jsbeaudry/Oswald-ASR-0.6-V2-GGUF) par jsbeaudry, licence Apache-2.0, exécuté par [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT). Voir `docs/reconnaissance_vocale.md`.
- Synthèse vocale kreyòl : [Fatiman-TTS-v1](https://huggingface.co/jsbeaudry/Fatiman-TTS-v1) par jsbeaudry, licence CC-BY-4.0, basé sur [Pocket TTS](https://huggingface.co/kyutai/pocket-tts) par Kyutai. Voir `docs/synthese_vocale.md`.

## Licence

À définir. Les licences des modèles utilisés (Oswald ASR, Qwen3-TTS Kreyòl, etc.) doivent être vérifiées avant toute redistribution.
