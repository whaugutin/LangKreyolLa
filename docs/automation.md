# Bloc navigateur : connexion, détection et remplissage des champs

Responsable : Membre 2. Code : `app/automation/`. Phases 2 (détection) et 7 (remplissage après confirmation).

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
- **Champs invisibles ignorés** (`display:none`, `visibility:hidden`, opacité 0, hors page à gauche, à droite ou très loin en bas, 1 px, coupés par un conteneur `overflow:hidden`, `hidden`, `aria-hidden`, `inert`). Leur texte n'apparaît pas dans la sortie. Une case radio ou à cocher masquée dont l'étiquette est visible reste détectée.
- **Adresses** : seules `http`, `https` et `file` sont acceptées. La sortie retire la requête, l'ancre, les identifiants et les dossiers locaux.

## Résultat de détection

`FormDetection` contient la langue de la page (attribut `lang`, jamais devinée), les champs dans l'ordre du DOM, le nombre de champs cachés ignorés et des avertissements (`captcha_present`, `iframes_not_analysed`, `no_fields_detected`).

Chaque `DetectedField` ajoute au `FormField` :

| Attribut | Rôle |
| --- | --- |
| `resolved`, `unresolved_reason` | `False` si le champ ne peut pas être identifié de façon fiable : `no_label`, `no_stable_selector`, `ambiguous_selector`, `missing_option_label`. L'interface doit demander de l'aide à l'utilisateur. |
| `restriction` | `password`, `file_upload`, `payment` (carte, compte bancaire, numéro de routage), `captcha`, `authentication` (codes de vérification ou à usage unique) : type `unsupported`. `legal_agreement` : case, radio ou liste qui accepte des conditions ou une déclaration, et champ de signature. Le champ garde son type, mais l'utilisateur le remplit lui-même. |
| `disabled`, `readonly` | Champ affiché mais non remplissable. |
| `locator` | Sélecteur stable : `css` (`#id` ou `[name=…]`, unicité vérifiée) ou `label` (texte exact de l'étiquette, unique dans la page). Jamais de coordonnées. |
| `option_values` | Valeurs HTML alignées sur `field.options` (listes, radios, groupes de cases). |
| `hint`, `error_message`, `constraints` | Aide (`aria-describedby`), erreur affichée (`aria-invalid` + `aria-errormessage`), contraintes HTML (`pattern`, `min`, `max`, longueurs). |
| `fillable` | Vrai seulement si le champ est résolu, sans restriction, actif et d'un type pris en charge. |

### Identifiants de champ

`id:<id>` si l'`id` est unique, sinon `name:<name>` si le nom est unique (ou pour un groupe de radios ou de cases), sinon `label:<slug>`. Un champ non identifiable reçoit `unresolved:<n>`.

Les placeholders des listes (option vide ou désactivée, par exemple « -- Choisir -- ») ne sont pas proposés.

## Remplissage après confirmation (Phase 7)

```python
from app.automation.form_filler import fill_field, set_active_session
from app.automation.validator import FillRefused, plan_fill

set_active_session(session)            # la session ouverte et autorisée ci-dessus

# Aperçu pour le panneau de confirmation : ne remplit rien.
try:
    apercu = plan_fill(session.last_detection, "id:country", "haiti")
    apercu.display_value               # "Haiti" : la valeur exacte qui sera insérée
except FillRefused as refus:
    str(refus)                         # raison du refus, à afficher

# Après le « Oui » explicite de l'utilisateur :
result = fill_field("id:country", "haiti", True)   # AutomationResult
```

`fill_field` ne lève jamais d'exception. Il renvoie toujours un `AutomationResult`. En cas d'échec, `error` explique la raison sans jamais citer la valeur de l'utilisateur.

### Format des valeurs

| Type | Valeur attendue |
| --- | --- |
| texte, zone de texte, e-mail, téléphone | Texte. Les espaces aux extrémités sont retirés. Une seule ligne, sauf pour la zone de texte. |
| date | `AAAA-MM-JJ`, avec une date qui existe, dans les bornes `min` et `max` de la page |
| nombre | Chiffres, avec `.` pour les décimales |
| liste, boutons radio | Libellé d'une option (casse et accents ignorés) ou sa valeur HTML. Une valeur qui correspond à plusieurs options est refusée. |
| case seule | Oui ou non : `true` / `false`, `oui` / `non`, `wi` / `non`, `yes` / `no`, `1` / `0` |
| groupe de cases | Liste JSON (`["French", "English"]`) ou libellés séparés par `;`. Exactement ces cases sont cochées, les autres décochées. `[]` décoche tout. |

### Garanties

- **Confirmation** : tout ce qui n'est pas exactement `True` est refusé, y compris `"true"`, `1` ou `None`.
- **Validateur** (`validator.py`) : il refuse, quoi que demande l'appelant, les cas suivants :
  - un champ inconnu, non résolu, désactivé ou en lecture seule ;
  - un mot de passe, un fichier, un paiement ou un CAPTCHA ;
  - une case légale ;
  - une valeur mal typée, ou absente des options proposées.
- **Contrôle en direct** juste avant d'agir : le champ doit toujours avoir le même type d'élément et être visible et actif. Ses options ne doivent pas avoir changé, et une case ne doit pas avoir reçu entre-temps un texte légal. Sinon : « detect the form again ».
- **Aucune fonction « cliquer ».** Les seules actions sont : `fill` (texte), `select_option` (liste) et `check` / `set_checked` (cases et radios). Playwright coche une case par un clic ciblé sur la case elle-même, après avoir vérifié qu'aucun autre élément ne la recouvre. Le bouton Envoyer n'est jamais visé.
- **Garde-fou anti-soumission** : pendant toute l'opération (action, relecture, restauration), tout événement `submit` est annulé, et `form.submit()` et `form.requestSubmit()` sont neutralisés. Si la page tente une soumission, le résultat est un échec et l'ancienne valeur est restaurée.
- **Relecture** : la valeur réellement présente dans la page est comparée à la valeur confirmée. Si elle diffère, si le navigateur la rejette (validation HTML) ou si la page change d'adresse, l'ancienne valeur est restaurée et le résultat est un échec.

## Limites connues (MVP)

- Les `iframe` et le Shadow DOM ne sont pas analysés (avertissement `iframes_not_analysed`).
- Les composants personnalisés sans élément natif (`role="combobox"` fait en `div`, etc.) ne sont pas détectés.
- Non pris en charge : `select multiple` et les types `time`, `datetime-local`, `month`, `week`, `color`, `range`.
- La détection des cases légales et des champs de paiement repose sur des mots-clés anglais et français. Elle peut se tromper dans le sens prudent (par exemple « medical conditions » est traité comme une case légale). Elle n'autorise jamais rien.
- Les messages de validation natifs du navigateur ne sont pas lus. Seuls les messages de la page liés par ARIA le sont.
- Le garde-fou bloque les événements `submit` et neutralise `form.submit()` et `form.requestSubmit()` pendant l'opération. Une page qui aurait gardé une copie de la fonction d'origine avant l'opération pourrait encore soumettre le formulaire : ce cas est détecté par le changement d'adresse et signalé comme un échec.
- Une soumission programmée par la page après la fin de l'opération (par exemple avec `setTimeout`) n'est pas couverte.
- Les champs avec masque de saisie (une page qui reformate « 50937123456 » en « (509) 3712-3456 ») échouent à la relecture, car la valeur relue diffère. L'ancienne valeur est restaurée et l'utilisateur remplit ce champ lui-même.

## Tests

```powershell
python -m pytest tests/unit/test_form_detector.py tests/unit/test_validator.py tests/integration -q
```

Les tests d'intégration lancent Chromium sans fenêtre. Si Chromium est absent, ils sont **ignorés avec la raison affichée**, jamais comptés comme réussis.
