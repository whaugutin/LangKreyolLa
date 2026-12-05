# Bloc navigateur : connexion et détection des champs

Responsable : Membre 2. Code : `app/automation/`. Phase 2 terminée ; le remplissage (`fill_field`) arrive en Phase 7.

## Prérequis

```powershell
python -m pip install -r requirements.txt   # playwright==1.65.2
python -m playwright install chromium
```

Un navigateur déjà installé peut servir à la place : `BrowserSession(channel="msedge")` ou `channel="chrome"`.

## Utilisation

```python
from app.automation.browser import BrowserSession

with BrowserSession() as session:              # fenêtre visible par défaut
    session.open("https://exemple.org/formulaire")   # ou un chemin local .html
    # ... l'interface montre l'adresse et l'utilisateur confirme ...
    session.authorize()
    detection = session.detect()
    detection.form_fields()                    # list[FormField] (contrat)
    detection.to_json()                        # sortie JSON complète
```

`detect_fields(page)` reste disponible pour le contrat : il prend une page Playwright et renvoie `list[FormField]`.

## Règles appliquées

- **Une seule page.** L'application lance sa propre fenêtre Chromium avec un profil vierge (sans cookies ni mots de passe de l'utilisateur). Les onglets ouverts par l'utilisateur ne sont jamais lus.
- **Autorisation explicite.** Aucune détection avant `authorize()`. Si la page change d'adresse (hors ancre `#`), l'autorisation est retirée et l'opération échoue avec `PageChangedError`.
- **Lecture seule.** La détection exécute un seul script qui lit le DOM : aucun clic, aucune saisie, aucun focus. Un test le vérifie en écoutant les événements `submit`, `click`, `input`, `change` et `focus`.
- **Fil d'exécution dédié.** L'API synchrone de Playwright doit rester sur un seul fil. `BrowserSession` exécute tout sur son propre fil, donc elle peut être appelée depuis FastAPI.
- **Texte de la page = donnée non fiable.** Les libellés sont nettoyés (espaces, caractères invisibles) et tronqués à 300 caractères. Seul le texte visible est lu : un `<span>` caché dans un libellé est ignoré. Ce texte n'est jamais exécuté.
- **Champs invisibles ignorés** (`display:none`, `visibility:hidden`, opacité 0, hors écran, 1 px, `hidden`, `aria-hidden`, `inert`). Leur texte n'apparaît pas dans la sortie. Une case radio ou à cocher masquée dont l'étiquette est visible reste détectée.
- **Adresses** : seules `http`, `https` et `file` sont acceptées. La sortie retire la requête, l'ancre, les identifiants et les dossiers locaux.

## Résultat de détection

`FormDetection` contient la langue de la page (attribut `lang`, jamais devinée), les champs dans l'ordre du DOM, le nombre de champs cachés ignorés et des avertissements (`captcha_present`, `iframes_not_analysed`, `no_fields_detected`).

Chaque `DetectedField` ajoute au `FormField` :

| Attribut | Rôle |
| --- | --- |
| `resolved`, `unresolved_reason` | `False` si le champ ne peut pas être identifié de façon fiable : `no_label`, `no_stable_selector`, `ambiguous_selector`, `missing_option_label`. L'interface doit demander de l'aide à l'utilisateur. |
| `restriction` | `password`, `file_upload`, `payment`, `captcha` (type `unsupported`) ou `legal_agreement` (la case reste une `checkbox`, mais l'utilisateur la coche lui-même). |
| `disabled`, `readonly` | Champ affiché mais non remplissable. |
| `locator` | Sélecteur stable : `css` (`#id` ou `[name=…]`, unicité vérifiée) ou `label` (texte exact de l'étiquette, unique dans la page). Jamais de coordonnées. |
| `option_values` | Valeurs HTML alignées sur `field.options` (listes, radios, groupes de cases). |
| `hint`, `error_message`, `constraints` | Aide (`aria-describedby`), erreur affichée (`aria-invalid` + `aria-errormessage`), contraintes HTML (`pattern`, `min`, `max`, longueurs). |
| `fillable` | Vrai seulement si le champ est résolu, sans restriction, actif et d'un type pris en charge. |

### Identifiants de champ

`id:<id>` si l'`id` est unique, sinon `name:<name>` si le nom est unique (ou pour un groupe de radios ou de cases), sinon `label:<slug>`. Un champ non identifiable reçoit `unresolved:<n>`.

Les placeholders des listes (option vide ou désactivée, par exemple « -- Choisir -- ») ne sont pas proposés.

## Limites connues (MVP)

- Les `iframe` et le Shadow DOM ne sont pas analysés (avertissement `iframes_not_analysed`).
- Les composants personnalisés sans élément natif (`role="combobox"` fait en `div`, etc.) ne sont pas détectés.
- Non pris en charge : `select multiple` et les types `time`, `datetime-local`, `month`, `week`, `color`, `range`.
- La détection des cases légales et des champs de paiement repose sur des mots-clés anglais et français. Elle peut se tromper dans le sens prudent (par exemple « medical conditions » est traité comme une case légale). Elle n'autorise jamais rien.
- Les messages de validation natifs du navigateur ne sont pas lus. Seuls les messages de la page liés par ARIA le sont.

## Tests

```powershell
python -m pytest tests/unit/test_form_detector.py tests/integration -q
```

Les tests d'intégration lancent Chromium sans fenêtre. Si Chromium est absent, ils sont **ignorés avec la raison affichée**, jamais comptés comme réussis.
