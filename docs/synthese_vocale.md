# Synthèse vocale en kreyòl (Phase 5)

L'assistant peut lire à voix haute ses explications en kreyòl. La voix est **facultative** : sans elle, tout fonctionne en texte, et le texte reste toujours affiché, même quand la synthèse échoue.

## Modèle et crédit

- **Modèle :** [Fatiman-TTS-v1](https://huggingface.co/jsbeaudry/Fatiman-TTS-v1) par jsbeaudry.
- **Licence :** CC-BY-4.0. La fiche du modèle indique : « CC-BY-4.0, as the base model. Based on Pocket TTS by Kyutai. »
- **Modèle de base :** [kyutai/pocket-tts](https://huggingface.co/kyutai/pocket-tts).
- **Moteur :** le paquet Python `pocket-tts` 3.3.0 de Kyutai.

Le crédit est obligatoire (CC-BY-4.0) : il figure aussi dans le README.

Le modèle tourne **sur le processeur de l'ordinateur** (`is_cloud = False`), à partir de fichiers téléchargés une fois dans `models/fatiman-tts-v1`. Aucun texte n'est envoyé à un service en ligne pour la synthèse : un essai avec `HF_HUB_OFFLINE=1` et toutes les connexions réseau bloquées a chargé le modèle et produit l'audio sans aucune tentative de connexion.

## Installation

1. Installer l'extra `voice`, qui ajoute `pocket-tts==3.3.0` et ses dépendances, dont **torch** (version CPU sous Windows) :

   ```
   .venv\Scripts\python.exe -m pip install -e ".[voice]"
   ```

   Selon PyPI, le 6 décembre 2026, le téléchargement représente environ 174 Mo (dont torch 2.15.0 : 121 Mo), plus quelques petites dépendances secondaires. Une fois installé, torch occupe 552 Mo.

2. Vérifier ce qui va être téléchargé, sans rien télécharger :

   ```
   .venv\Scripts\python.exe scripts\download_tts_model.py --info
   ```

   Le script affiche la licence, la taille des fichiers (environ 1,27 Gio pour le modèle et une voix), l'espace disque libre et la RAM.

3. Télécharger le modèle (le script demande de taper « oui ») :

   ```
   .venv\Scripts\python.exe scripts\download_tts_model.py
   .venv\Scripts\python.exe scripts\download_tts_model.py --voice man3
   .venv\Scripts\python.exe scripts\download_tts_model.py --all-voices
   ```

   Le dépôt du modèle est public : aucun jeton n'est nécessaire. Une révision précise est téléchargée, pour que toute l'équipe ait les mêmes fichiers. Les fichiers restent dans `models/`, qui est ignoré par Git : **aucun modèle ni fichier audio ne doit être commité**.

## Réglages (`.env`)

```
LANGKREYOLLA_TTS_MODEL_DIR=models/fatiman-tts-v1
LANGKREYOLLA_TTS_VOICE=female1
```

- `LANGKREYOLLA_TTS_MODEL_DIR` : dossier du modèle, absolu ou relatif à la racine du projet. Vide : la voix est indisponible.
- `LANGKREYOLLA_TTS_VOICE` : `female1` à `female6`, `man1` à `man3`. La voix choisie doit avoir été téléchargée.

Ces lignes sont facultatives : si `LANGKREYOLLA_TTS_MODEL_DIR` manque et que `models/fatiman-tts-v1` existe, l'application l'utilise d'elle-même. Une valeur écrite dans `.env` l'emporte toujours.

## Utilisation dans le code

```python
from app.speech import player
from app.speech.synthesizer import Speaker, provider_from_settings

speaker = Speaker(provider_from_settings(), player.play_wav, enabled=True,
                  stop_playback=player.stop)
result = speaker.speak("Ki travay ou fè kounye a?")   # dans un fil de travail
if not result.ok:
    show_status(result.message)   # « … Le texte reste affiché. »
```

- `Speaker.speak(text)` ne lève jamais d'exception. Il renvoie `SpeakResult(ok, message)` ; en cas d'échec, `message` est en français et rappelle que le texte reste affiché.
- `Speaker.enabled = False` coupe la voix.
- `Speaker.stop()` arrête la synthèse en cours et la lecture.
- `PocketTtsProvider.synthesize(text, language="ht")` renvoie un fichier WAV (16 bits, mono, 24 kHz). Seul le kreyòl (`"ht"`) est accepté, 2000 caractères au maximum, une seule synthèse à la fois.

### Dans l'interface (fait)

- `app/interface/voice_panel.py` : `VoiceController` fait tourner `Speaker` dans **son propre fil**, séparé du fil du flux de travail et du navigateur, et renvoie le résultat à l'interface par un signal Qt.
- `app/main.py` crée la voix à partir de `.env`. Si elle est disponible, le modèle est **préchargé en arrière-plan** au démarrage (≈ 12 s), pour que le premier « Écouter » parte plus vite. Le journal indique `voice output available` ou `voice output unavailable: <raison>`.
- Le bouton **« Écouter »** de la carte de question lit l'explication affichée. Pendant la lecture, il devient **« Arrêter »**. Toute nouvelle action (envoyer, passer, confirmer) interrompt la lecture.
- Sans modèle installé, le bouton reste grisé, avec l'infobulle « Voix non installée… Le texte reste affiché. » Une erreur de voix s'affiche dans la zone de message, l'explication reste à l'écran.
- Essai réel le 6 décembre 2026 (vue Qt réelle en mode bouchon, vrai modèle, vraie lecture) : préchargement 12,0 s, puis « Écouter » → `ok=True` en 12,6 s (6,6 s de synthèse, 4,6 s d'audio).

## Limites connues

- **Les chiffres sont mal lus.** La fiche du modèle demande d'écrire les nombres en lettres avant la synthèse (`17` → `disèt`). LangKreyolLa ne contient **pas** de convertisseur chiffres → lettres kreyòl : les règles existantes lisent les nombres, elles ne les écrivent pas. Les phrases à lire doivent donc éviter les chiffres, ou ce convertisseur devra être écrit et relu par un locuteur kreyòl.
- **Latence et RAM** (mesurées le 6 décembre 2026 sur le poste de développement de Membre 3, Windows 11, 15,7 Gio de RAM ; **pas** sur la machine de démonstration i3 / 12 Go, à mesurer) :

  | Mesure | Valeur |
  |---|---|
  | Chargement du modèle (premier appel) | 12,5 s |
  | RAM du processus après chargement | ≈ 1,75 Gio (pic : 2,9 Gio) |
  | Premier morceau audio généré | 0,6 à 1,0 s après le début de la synthèse |
  | Synthèse complète | 4,5 s pour 2,4 s d'audio ; 7,3 s pour 4,2 s d'audio |
  | `Speaker.speak` (synthèse + lecture) | 8,1 s pour une question courte |

  Essai de `quantize=True` (int8) de pocket-tts, même poste, même texte : synthèse 2,2 s pour 2,1 s d'audio, contre 4,8 s pour 2,2 s sans quantification. Le gain est donc proche du temps réel. En revanche, le chargement passe de 5,0 s à 9,3 s, et la RAM ne change pas (≈ 1,7 Gio, pic 2,9 Gio). **La qualité de la voix quantifiée n'a pas été écoutée par un humain** : l'option n'est donc pas activée. Les fichiers d'essai sont dans le dossier temporaire de session (`quant0_*.wav`, `quant1_*.wav`).

  La synthèse est **plus lente que le temps réel** sur ce processeur. `Speaker` attend la fin de la synthèse avant de jouer le son : l'utilisateur entend donc la phrase après la synthèse complète, pas après le premier morceau. Une lecture en continu (streaming) serait une amélioration future.
- **Encodage sous Windows :** pocket-tts 3.3.0 ouvre son fichier de configuration YAML sans préciser l'encodage, ce qui échoue sous Windows avec les guillemets typographiques de la configuration Fatiman (`UnicodeDecodeError`). LangKreyolLa contourne le problème en écrivant une configuration en ASCII (`ascii_config`).
- **Un seul gros modèle à la fois :** ne pas charger la synthèse et la reconnaissance vocale en même temps sur une machine à 12 Go de RAM.
- **Lecture audio :** uniquement sous Windows (`winsound`). L'arrêt utilise `PlaySound(None, 0)` ; son effet sur un son lu de façon synchrone dans un autre fil n'est pas encore vérifié.

## Dépannage

| Message ou symptôme | Cause probable | Solution |
|---|---|---|
| « the optional package pocket-tts is not installed » | Extra `voice` non installé | `pip install -e ".[voice]"` |
| « LANGKREYOLLA_TTS_MODEL_DIR is not set » | Réglage absent de `.env` | Ajouter la ligne, relancer l'application |
| « model files missing » / « voice file not found » | Téléchargement incomplet ou autre voix | Relancer `scripts\download_tts_model.py --voice <voix>` |
| « model loading failed (…) » | RAM insuffisante, fichiers corrompus | Fermer d'autres programmes ; supprimer `models/fatiman-tts-v1` et retélécharger |
| Pas de son, `ok=False`, « La lecture audio a échoué » | Pas de sortie audio Windows | Vérifier le périphérique de sortie ; le texte reste affiché |
| L'interface se fige | `speak()` appelé dans le fil de l'interface | Le déplacer dans un fil de travail |

## Tests

```
.venv\Scripts\python.exe -m pytest -q tests/unit/test_synthesizer.py tests/unit/test_player.py
```

Ces tests n'utilisent ni modèle, ni `pocket-tts`, ni son réel, ni réseau : le modèle et `winsound` sont simulés.
