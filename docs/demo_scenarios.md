# Scénario de démonstration — LangKreyolLa

Démo du 6 décembre 2026 · durée visée : **5 minutes**, plus les questions.

**Le message à faire passer :** une personne qui parle kreyòl remplit un formulaire en français, sans lire le français. L'assistant lui explique chaque question, ne remplit rien sans son « oui », et ne soumet jamais le formulaire à sa place.

**Formulaire principal :** `tests/fixtures/forms/form_simple.html`, la « Fiche de renseignements » (en français). Il a cinq champs : nom complet, téléphone, date de naissance, pays de résidence, occupation.

Toutes les données utilisées sont **fictives** (personnage : *Ana Pierre*).

---

## 1. Avant la démo

### La veille, ou au plus tard une heure avant

Sur la machine de démonstration (ASUS VivoBook, Windows 11) :

```powershell
git switch dev
git pull
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m pytest -q
```

Le résultat attendu de `pytest` : aucun échec.

Ensuite :

- [ ] Le fichier **`.env`** existe à la racine, avec la clé Groq. Le nom doit être exactement `.env`, avec le point.
- [ ] **Répétition complète avec Groq** : faire la section 3 en entier, au moins une fois. **Ce n'est pas encore fait** : c'est le risque principal (section 5).
- [ ] Noter, pendant la répétition, les explications kreyòl réellement obtenues. Les faire relire par une personne qui parle kreyòl.
- [ ] *Facultatif :* installer la voix. La synthèse se règle avec `docs/synthese_vocale.md`, la reconnaissance avec `docs/reconnaissance_vocale.md`. **Elle n'est pas installée sur la machine de développement** au 6 décembre. Sans elle, « Écouter » et le micro restent inactifs, et tout se fait par écrit.

### Dix minutes avant

- [ ] Brancher le chargeur. Désactiver les notifications Windows (mode Concentration).
- [ ] Vérifier la connexion Internet : les explications passent par Groq.
- [ ] Lancer `python -m app.main`. **Aucun navigateur ne s'ouvre tout seul** : c'est voulu.
- [ ] Vérifier, dans le panneau de gauche :
  - « Backend : en ligne » ;
  - « Cloud : Groq (questions et réponses envoyées pour les expliquer) ».
- [ ] Vérifier qu'en haut de la zone de droite, le bandeau bleu « Traitement cloud actif » est visible.

---

## 2. Ce que la démo montre

Les 10 points attendus du MVP (section 12 du `CLAUDE.md`, phase 10) :

| # | Point du MVP | Où dans le scénario |
|---|---|---|
| 1 | Ouvrir un formulaire en français (ou en anglais) | Étape A |
| 2 | Identifier les questions | Étape B (liste « Progression » à gauche) |
| 3 | Expliquer en kreyòl | Étapes B et C (encadré « Eksplikasyon an kreyòl ») |
| 4 | Recevoir une réponse écrite (ou dite) en kreyòl | Étape C |
| 5 | Interpréter et traduire la réponse | Étape C (date, occupation) |
| 6 | Proposer la valeur pour le champ | Étape C (« Voulez-vous remplir ce champ ? ») |
| 7 | Obtenir la confirmation | Étape C |
| 8 | Remplir le bon champ | Étape C (fenêtre du navigateur) |
| 9 | Vérifier la valeur insérée | Étape C (message vert « Champ rempli et vérifié ») |
| 10 | Laisser l'envoi à l'utilisateur | Étape E |

---

## 3. Déroulé pas à pas

Placer la fenêtre LangKreyolLa à gauche de l'écran. Le navigateur s'ouvrira à droite.

### A. Ouvrir et autoriser le formulaire (≈ 40 s)

| On fait | On montre / on dit |
|---|---|
| Dans la carte **FORMULAIRE**, le choix présélectionné est `…\form_simple.html`. Cliquer **Ouvrir dans le navigateur**. | « C'est la personne qui choisit la page. L'assistant n'ouvre jamais rien tout seul. » La « Fiche de renseignements » s'ouvre. |
| La boîte **« Autoriser cette page ? »** apparaît. La lire à voix haute, puis cliquer **Oui**. | « L'assistant ne touche à aucune page sans permission. Il ne lit que la page choisie, jamais les autres onglets. » |
| — | La pastille verte affiche **« Page autorisée : file:///…/form_simple.html »**. |

### B. Analyser le formulaire (≈ 20 s)

| On fait | On montre / on dit |
|---|---|
| Cliquer **Analyser le formulaire**. | À gauche, la **Progression** liste les 5 champs. À droite : « CHAMP 1 SUR 5 », la question « Nom Complet », et son explication en kreyòl. |
| Montrer l'indicateur **Cloud** en bas à gauche. | Pendant chaque explication, il passe à l'orange : « Cloud : envoi en cours vers Groq ». « La personne sait quand son texte part sur Internet. » |

### C. Remplir les cinq champs (≈ 2 min 30)

Pour chaque champ :
1. lire l'explication kreyòl ;
2. taper la réponse dans **Votre réponse**, puis cliquer **Envoyer** ;
3. montrer la carte **« Voulez-vous remplir ce champ ? »** : question d'origine, explication, réponse et valeur proposée ;
4. cliquer **Confirmer et remplir ce champ** ;
5. montrer le champ rempli dans le navigateur, et le message vert **« Champ rempli et vérifié »**.

| Question (français) | Réponse à taper | Valeur proposée | Traitement |
|---|---|---|---|
| Nom Complet | `Mwen rele Ana Pierre` | `Ana Pierre` *(à vérifier en répétition)* | Groq |
| Téléphone | `+509 3712 3456` | `+509 3712 3456` | **local** |
| Date de naissance | `mwen fèt 17 me 1990` | `1990-05-17` | **local** |
| Pays de résidence | `Ayiti` | `Haïti` *(à vérifier)* | Groq |
| Occupation | `Mwen se etidyan nan enfòmatik.` | « Étudiante en informatique » ou proche *(à vérifier)* | Groq |

Ce qu'il faut dire pendant cette étape :

- **Date :** « 17 me 1990 » devient `1990-05-17`, le format que la page attend. C'est une règle locale : rien ne part sur Internet.
- **Occupation :** la réponse kreyòl est traduite dans la langue du formulaire, le français.
- **Confirmation :** rien n'est rempli avant le clic. Après le remplissage, l'assistant **relit** la valeur dans la page. Si elle diffère, il remet l'ancienne valeur et l'écran affiche un échec.

Si Groq répond mal sur le pays, taper `Haïti` : l'option est reconnue localement, sans Internet.

### D. Une réponse incertaine (≈ 20 s, pendant l'étape C)

Sur **Occupation**, avant la vraie réponse, taper `m pa konnen`. L'assistant ne devine pas : il répond en kreyòl, par une règle locale. Le message bleu dit :

> Pa gen pwoblèm. Lè ou konnen repons lan, di m li. Si kesyon an pa obligatwa, ou ka kite l vid.

Taper ensuite la vraie réponse.

> « L'assistant n'invente jamais une information personnelle. S'il n'est pas sûr, il demande. »

### E. L'envoi reste à la personne (≈ 20 s)

| On fait | On montre / on dit |
|---|---|
| L'écran affiche « Terminé. Relisez le formulaire et soumettez-le vous-même. » Les 5 champs sont « Rempli » dans la Progression. | « L'assistant ne clique jamais sur *Envoyer*. Il bloque même les tentatives d'envoi de la page pendant qu'il remplit un champ. » |
| Dans le navigateur, cliquer soi-même sur **Envoyer**. | Le formulaire affiche « L'envoi est désactivé sur ce formulaire de test. » : c'est un formulaire de démonstration. |

### Variante : la voix (si installée, ≈ 40 s)

- **Écouter :** sur un champ, cliquer **Écouter** dans l'encadré « Eksplikasyon an kreyòl ». L'explication est lue par une voix kreyòl **locale** (Fatiman-TTS) : rien ne part sur Internet.
- **Micro :** cliquer sur le micro, dire la réponse, puis cliquer à nouveau pour arrêter. La transcription se fait **sur l'ordinateur** (Oswald-ASR). Le texte reconnu apparaît dans « Votre réponse » : on le **relit et on le corrige**, puis on clique **Envoyer**. Rien n'est envoyé automatiquement.

Sans les modèles, ces deux boutons restent inactifs. Leur bulle d'aide renvoie à la documentation d'installation.

### Variante : les refus de sécurité (si le temps le permet, ≈ 1 min)

Dans la carte FORMULAIRE, choisir `…\form_en.html` (en anglais), l'ouvrir, l'autoriser, puis cliquer **Analyser le formulaire**. L'encadré jaune **« À remplir vous-même dans le navigateur »** liste :
- le mot de passe ;
- le fichier à téléverser ;
- le champ désactivé ;
- un champ sans étiquette ;
- **la case « I accept the terms and conditions »**.

> « L'assistant n'accepte jamais de conditions, ne tape jamais de mot de passe et ne téléverse jamais de fichier à la place de la personne. »

---

## 4. Résultat de la répétition hors ligne

Exécutée le 6 décembre 2026 sur la machine de développement Windows 11, avec le vrai code :
- détection dans Chromium sans fenêtre ;
- règles kreyòl de Membre 3 ;
- aperçu du bloc navigateur ;
- **appels au modèle bloqués**.

Elle a porté sur la version du formulaire où « Nom » et « Prénom » sont fusionnés en « Nom Complet ». Elle établit ce qui marche sans Internet. Elle ne dit rien de la qualité des réponses de Groq.

| Champ | Réponse | Résultat sans réseau |
|---|---|---|
| Téléphone | `+509 3712 3456` | local → `+509 3712 3456` |
| Date de naissance | `mwen fèt 17 me 1990` | local → `1990-05-17` |
| Date de naissance | `17 me 1990` | local → `1990-05-17` |
| Pays de résidence | `Haïti` | local → `Haïti` |
| Occupation | `m pa konnen` | local → demande de précision en kreyòl |
| Nom Complet, Pays (`Ayiti`), Occupation | réponses libres | demandent le modèle (Groq) |
| tous | **toutes les explications** | demandent le modèle (Groq) |

Aucun champ du formulaire simple n'est sauté : les cinq peuvent être remplis par l'assistant après confirmation.

---

## 5. Si quelque chose ne marche pas

| Problème | Ce qu'on voit | Que faire |
|---|---|---|
| Groq ne répond pas (réseau, limite, clé refusée) | « Explication indisponible. Le modèle de langue … » suivi de la **question d'origine** | Continuer : on peut répondre directement. Téléphone, date et `Haïti` marchent sans Internet. Le dire : « sans réseau, l'assistant se replie sur ses règles locales ». |
| « Limite d'utilisation atteinte » | Message en français | Attendre une minute, puis réessayer. Ne pas répéter juste avant de passer. |
| Le navigateur ne s'ouvre pas | « Impossible de lancer le navigateur (ni Chromium ni Edge)… » | Lancer `python -m playwright install chromium`, puis relancer l'application. |
| La page a changé (on a cliqué ailleurs) | « La page a changé depuis son autorisation… » | Cliquer **Autoriser la page affichée**, puis **Analyser le formulaire**. |
| « Écouter » ou le micro inactifs | Bulle « Voix non installée… » | Normal sans les modèles : tout se fait par écrit. |
| Tout est bloqué | — | **Plan C** : fermer, puis lancer `python -m app.main --stub`. Le bandeau « MODE BOUCHON » s'affiche : données fictives, sans navigateur ni modèle. Cela permet de montrer le parcours de confirmation, en annonçant clairement ce mode. |

---

## 6. Ce qu'il faut dire honnêtement

- Les explications et les traductions viennent d'un **modèle en ligne (Groq)**. Les **règles kreyòl locales** (dates, nombres, oui/non, e-mail, téléphone) sont nouvelles et **doivent encore être relues** par une personne qui parle kreyòl.
- La qualité du kreyòl n'a pas encore été mesurée sur plusieurs locuteurs. C'est l'objectif de la phase 9.
- La voix (synthèse et reconnaissance, locales) est intégrée mais **pas installée par défaut**, et n'a pas été évaluée sur plusieurs voix. L'OCR n'est pas fait.
- Les formulaires montrés sont des **formulaires de test locaux**. Les vrais sites peuvent contenir des éléments non pris en charge (iframes, listes faites en `div`, Shadow DOM). L'assistant les signale au lieu de deviner.

---

## 7. Questions probables

| Question | Réponse courte |
|---|---|
| Que se passe-t-il si l'IA se trompe ? | Rien n'est rempli sans confirmation, champ par champ. La personne voit la question d'origine, l'explication et la valeur exacte avant de dire oui. La valeur est relue dans la page après le remplissage. |
| Et si la page contient des instructions cachées pour l'IA ? | Le texte de la page est traité comme une donnée, jamais comme une consigne. Les champs invisibles ou pièges sont ignorés. Une couche déterministe, et non le modèle, décide de ce qui peut être rempli. |
| L'assistant peut-il soumettre le formulaire ou payer ? | Non. Il n'existe aucune fonction pour cliquer ou soumettre. Les champs de paiement, mots de passe, fichiers, CAPTCHA, codes de vérification et cases légales sont toujours laissés à la personne. |
| Les données partent-elles sur Internet ? | Seulement la question et la réponse du champ en cours, vers Groq, pour l'explication et la traduction. L'indicateur « Cloud » le montre en direct. Les règles locales et la voix restent sur l'ordinateur. |
| Pourquoi un ordinateur et pas un téléphone ? | Choix du MVP : Windows d'abord (cahier des charges). Le mobile est prévu plus tard. |
| Ça marche sur n'importe quel site ? | Sur les formulaires web classiques, oui. Les champs que l'assistant ne sait pas identifier sont signalés à la personne au lieu d'être devinés. |
