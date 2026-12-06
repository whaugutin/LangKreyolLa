# Reconnaissance vocale en kreyòl (Phase 3)

L'utilisateur peut répondre **à voix haute** au lieu de taper. La voix est **facultative** : la saisie au clavier marche toujours.

## Modèle et crédits

- **Modèle :** [Oswald-ASR-0.6-V2-GGUF](https://huggingface.co/jsbeaudry/Oswald-ASR-0.6-V2-GGUF) par jsbeaudry, licence **Apache-2.0**. Sa fiche le décrit comme une version GGUF de `jsbeaudry/Oswald-ASR-0.6-V2`, un ajustement en kreyòl de `Qwen/Qwen3-ASR-0.6B`.
- **Moteur :** [llama.cpp](https://github.com/ggml-org/llama.cpp), version `b13034`, licence **MIT**. LangKreyolLa utilise son programme `llama-mtmd-cli`.
- **Enregistrement :** le paquet Python [sounddevice](https://pypi.org/project/sounddevice/) 0.5.6 (MIT).

Tout tourne **sur le processeur de l'ordinateur** (`is_cloud = False`). L'audio n'est envoyé à aucun service en ligne.

## Installation

```
.venv\Scripts\python.exe -m pip install -e ".[voice]"
.venv\Scripts\python.exe scripts\download_asr_model.py --info
.venv\Scripts\python.exe scripts\download_asr_model.py
```

Le script affiche les tailles, l'espace disque et la RAM, puis demande de taper « oui ». Il télécharge environ **601 Mio** :
- llama.cpp `b13034`, version Windows CPU (24 Mio), dont l'empreinte SHA-256 est vérifiée, dans `models/llama.cpp/b13034` ;
- le décodeur Oswald V2 en Q4_K_M (378 Mio) et son encodeur audio (198 Mio), dans `models/oswald-asr-v2`.

Tout reste dans `models/`, qui est ignoré par Git.

## Réglages (`.env`)

```
LANGKREYOLLA_ASR_MODEL_DIR=models/oswald-asr-v2
LANGKREYOLLA_LLAMA_CPP_DIR=models/llama.cpp/b13034
```

Ces lignes sont facultatives : si elles manquent, l'application utilise d'elle-même les dossiers ci-dessus quand ils existent (ceux du script de téléchargement). Une valeur écrite dans `.env` l'emporte toujours. Sans ces dossiers, le bouton micro reste grisé avec l'infobulle « Reconnaissance vocale non installée… Tapez votre réponse. »

## Utilisation dans l'interface

1. Cliquez sur le **micro** à côté de la zone de réponse. Le micro s'ouvre :
   - le bouton devient rouge et affiche « Arrêter » ;
   - le message « Micro ACTIF » apparaît ;
   - l'état du système affiche « Micro : ACTIF ».
2. Parlez en kreyòl, puis cliquez de nouveau pour arrêter. L'enregistrement s'arrête de lui-même après 30 s.
3. Le texte reconnu apparaît **dans la zone de réponse**, où vous le relisez et le corrigez. Il n'est **jamais envoyé automatiquement** : cliquez sur « Envoyer ».

Comportements de sécurité :
- Ouvrir le micro coupe la voix de l'assistant, pour ne pas enregistrer sa propre voix.
- Toute autre action (envoyer, passer, confirmer) ferme le micro et jette l'audio.
- Rien entendu, enregistrement trop court ou échec : un message en français s'affiche, la zone de réponse n'est pas modifiée, et vous pouvez toujours taper.

## Confidentialité

- Le micro ne s'ouvre que sur un clic. L'indicateur « Micro : ACTIF » de `/status` suit l'état réel du micro.
- L'audio reste en mémoire. Pour la transcription, il est copié dans un fichier temporaire, **supprimé juste après**, même en cas d'erreur.
- Ni l'audio ni le texte reconnu ne sont journalisés : seulement la durée et le nombre de caractères.

## Mesures réelles

Mesures du 6 décembre 2026, sur le poste de développement de Membre 3 (Windows 11, 15,7 Gio de RAM), **pas** sur la machine de démonstration. Comme aucun enregistrement de personne réelle n'entre dans le dépôt, l'audio de test vient de la synthèse Fatiman-TTS.

| Audio (voix Fatiman) | Texte reconnu | Durée |
|---|---|---|
| « Ki travay ou fè kounye a ? » | `ki travay ou fè kounye a` | 2,9 s |
| « Ou gen vennsenk an, epi ou rete nan nimewo douz. » | `ou gen 25 an epi ou rete nan nimewo 12` | 3,1 s |
| « Ou gen 25 an… » (chiffres mal lus par la synthèse) | `ou gen pou mete pou wete nan nimewo epi ja` | 3,4 s |

- Pic de RAM du processus de transcription : **1,15 Gio** avec `-c 2048`. Avec le contexte par défaut de llama.cpp, il montait à 6,5 Gio pour 16,7 s : LangKreyolLa fixe donc `-c 2048`.
- Le modèle est rechargé à chaque réponse, puis la mémoire est libérée. Cela respecte la règle « un seul gros modèle à la fois ».
- Oswald écrit les nombres **en chiffres** (« vennsenk » → `25`), ce qui convient aux règles kreyòl et au garde-fou des champs nombre, date et téléphone.
- La fiche du modèle annonce un WER de 9,1 sur ses jeux de test. **Nous ne l'avons pas mesuré** sur de vrais locuteurs : à faire avec un petit jeu de données enregistré avec consentement (Phase 9).

## Limites connues

- Pas encore testé avec un **vrai micro et une vraie voix humaine** dans l'application : à faire par l'utilisateur.
- `llama-mtmd-cli` affiche « audio input is in experimental stage » : la prise en charge de l'audio par llama.cpp est encore expérimentale.
- Seule la version Windows CPU x64 de llama.cpp est prévue par le script.

## Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| Micro grisé, « non installée » | Réglages ou fichiers absents | Lancer le script de téléchargement, compléter `.env` |
| « Le micro n'est pas disponible » | Pas de micro, ou accès refusé par Windows | Paramètres Windows › Confidentialité › Microphone : autoriser les applications de bureau |
| « Je n'ai rien entendu » | Micro coupé ou trop loin | Vérifier le niveau d'entrée dans Windows, réessayer |
| « La reconnaissance vocale a échoué » | `llama-mtmd-cli` absent, a planté ou a dépassé 120 s | Relancer le script de téléchargement ; fermer d'autres programmes |

## Tests

```
.venv\Scripts\python.exe -m pytest -q tests/unit/test_recorder.py tests/unit/test_transcriber.py tests/unit/test_voice_panel.py
```

Ni micro, ni modèle, ni sous-processus, ni réseau : tout est simulé.
