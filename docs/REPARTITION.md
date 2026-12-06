# LangKreyolLa — Répartition des tâches de l'équipe

4 décembre 2026 · Whitchy AUGUSTIN

## Répartition

Trois membres se partagent les phases 1, 2, 4, 7 et 8 de `CLAUDE.md`, la voix (phases 3 et 5) venant ensuite. L'échéance est le 6 décembre 2026 ; l'heure limite reste à confirmer.

| Membre | Rôle | Phases | Livrables |
| --- | --- | --- | --- |
| Membre 1 | Cœur, interface, intégration | 1 et 8 | Structure du dépôt, configuration, `schemas.py`, API FastAPI `/health`, fenêtre PySide6, orchestrateur, README d'installation |
| Membre 2 | Navigateur et formulaire | 2 et 7 | Playwright, détection des champs, remplissage avec confirmation, validateur de sécurité, formulaires de test en anglais et en français |
| Membre 3 | IA et langue | 4, puis 3 et 5 | `LanguageModelProvider` (Groq, Gemini), explication en kreyòl, interprétation des réponses, règles kreyòl, puis voix |

Les noms sont à renseigner. Les rôles peuvent être échangés selon les forces de chacun, avec un seul responsable par bloc.

## Détail par membre

Chaque membre possède un bloc et peut avancer sans attendre les deux autres, grâce au contrat commun de la section suivante.

### Membre 1 : cœur, interface, intégration

- Écrire `schemas.py` en premier, avec les cinq modèles Pydantic du document (`FormField`, `SpeechResponse`, `InterpretedResponse`, `AutomationResult`, `SessionState`), dans la première heure.
- Mettre en place l'application qui démarre : backend FastAPI sur `127.0.0.1` et fenêtre PySide6 qui affiche l'état.
- Écrire l'orchestrateur qui relie les trois blocs, puis tenir le README et la démo finale.

### Membre 2 : navigateur et formulaire

- Créer un formulaire HTML de test avec champ texte, e-mail, date, liste déroulante, boutons radio, cases à cocher et zone de texte.
- Ne fournir aucune fonction « cliquer » : seulement remplir, sélectionner et cocher. Un test vérifie que le bouton Envoyer n'est jamais touché.
- Refuser tout remplissage sans confirmation explicite, et relire la valeur après insertion.

### Membre 3 : IA et langue

- Écrire un faux fournisseur pour les tests, qui fonctionne sans clé ni réseau.
- Valider toute sortie JSON avec Pydantic : une nouvelle tentative, puis une demande de clarification.
- Faire passer les règles locales (nombres, dates, oui/non) avant le LLM.
- Ajouter la voix seulement si le reste est stable ; la saisie texte doit toujours fonctionner.

## Contrat entre les trois blocs

Membre 2 et Membre 3 exposent chacun deux fonctions, que Membre 1 appelle dans l'orchestrateur. Ces signatures sont une proposition, à valider ensemble avant de coder.

| Fournisseur | Fonction | Retour |
| --- | --- | --- |
| Membre 2 | `detect_fields(page)` | `list[FormField]` |
| Membre 2 | `fill_field(field_id, value, confirmed)` | `AutomationResult` |
| Membre 3 | `explain(field)` | `str` (explication en kreyòl) |
| Membre 3 | `interpret(field, réponse)` | `InterpretedResponse` |

Membre 1 affiche la demande de confirmation à l'utilisateur, puis transmet `confirmed=True` à `fill_field`. Sans confirmation, `fill_field` refuse d'agir.

## Calendrier proposé

Le premier parcours complet en texte est visé samedi après-midi ; la voix n'est ajoutée que si le temps le permet.

| Phase | Responsable | Contenu |
| --- | --- | --- |
| 1 | Membre 1 | Fondations : dépôt, configuration, FastAPI, fenêtre PySide6 |
| 2 | Membre 2 | Connexion au navigateur et détection des champs |
| 4 | Membre 3 | Explication et interprétation en kreyòl |
| 7 | Membre 2 | Correspondance et remplissage après confirmation |
| 8 | Membre 1 | Orchestrateur et parcours complet |

**Jalon : parcours complet en texte (samedi après-midi).** Ensuite, voix (phases 3 et 5) si le temps le permet, puis tests et démonstration avant l'échéance du 6 décembre.

## Règles d'équipe

Six règles gardent le travail en parallèle propre jusqu'à l'intégration.

- Une branche par personne (`core/…`, `browser/…`, `ai/…`), fusionnée dans `dev`. Aucun commit direct sur `main`.
- `schemas.py` appartient à Membre 1 : personne d'autre ne le modifie sans prévenir.
- Chacun crée sa propre clé Groq pour le développement, car les limites gratuites sont partagées par organisation.
- Python 3.12 dans un environnement `.venv` pour tout le monde.
- Aucune clé ni enregistrement audio de personnes réelles dans le dépôt ; les clés vont dans `.env`.
- Un commit court, en français, par étape.
