# FM Speed Tool

Outil de speedrun pour Yu-Gi-Oh! Forbidden Memories (US, 15 Card Mod) sur ePSXe.
**Tout passe par l'analyse de l'image de la fenêtre ePSXe, sans lire la RAM.** Tout est affiché sur une seule page.

<img src="docs/images/main_fr.png" alt="Fenêtre principale pendant un duel">

## Lancer

- Télécharge le zip de la dernière version (page Releases de GitHub), décompresse-le dans un dossier
  (par exemple `C:\FMSpeedTool`) et lance `FMSpeedTool.exe`. Ou bien `python fm_speedtool\app.py`.
- **Jeu : ePSXe, DuckStation ou PS2** (en haut à droite). L'émulateur est reconnu à son programme
  (pas au titre de sa fenêtre) ; avec DuckStation, seule l'image du jeu est lue (sans menus ni barres).
- La fenêtre du jeu doit rester **visible et non recouverte**. Si elle est recouverte, le statut l'indique et rien n'est lu ;
  le logiciel recherche alors la fenêtre du jeu toutes les secondes. **Recaler** repart de zéro : fenêtre, bandes noires et cadrage.
- **Toutes les tailles de fenêtre ePSXe fonctionnent** (testé de 640×480 à 1280×1024, et 640×480 à
  2560×1920 sur images) : l'image est ramenée en 640×512. Si ePSXe garde les proportions, les
  bandes noires autour du jeu sont détectées et retirées automatiquement.
- **Formats d'image de DuckStation** : Auto (4:3), 5:4, 3:2, 16:10, 16:9 et 2:1 sont reconnus, en
  fenêtre ou en plein écran, avec les messages et le texte « Afficher les réglages » de DuckStation
  dans les coins. Avec le rognage « Aucun », passe une fois par l'écran titre ou le deck pour que
  le logiciel règle le cadrage.
- **HDR de Windows** : avec le HDR, la copie rapide de l'écran donne des couleurs délavées (fusions
  et équipements ratés). Le logiciel le voit et passe à une copie plus lente qui garde les vraies
  couleurs (environ 30 images/s au lieu de 60). Couper le HDR (Win+Alt+B) pendant les runs donne
  60 images/s.
- **Cadrage automatique** : si ton réglage d'ePSXe décale, étire ou zoome un peu l'image
  (résolution, recadrage, plugin vidéo), les chiffres du deck ne tombent plus à leur place. Dès
  l'écran titre (NEW GAME / LOAD...), ou le menu du jeu (CAMPAIGN / BUILD DECK...), le logiciel
  repère le logo, le copyright et les hiéroglyphes et corrige l'image tout seul (« Cadrage trouvé »
  dans le journal) ; l'écran du deck sert aussi de repère (mots ORDER et DECK, bas de la liste). Le
  réglage est gardé et surveillé : s'il change, le cadrage suit. Pendant les duels, il se recale
  aussi sur l'encadré FIELD et les étiquettes COM / YOU. Tant qu'il n'est pas fait, la ligne
  d'état affiche « cadrage : écran titre ou deck ». « Recaler » le cherche à nouveau.
- **Fenêtre Cadrage** (bouton « Cadrage... ») : montre l'image analysée avec les zones lues. En
  duel, les cadres verts doivent tomber pile sur les chiffres des LP et les jaunes sur FIELD et
  COM / YOU. Sinon, corrige avec les flèches (gauche / droite, haut / bas, largeur, hauteur) et
  coche « Garder mon réglage » pour que le logiciel n'y touche plus.

  <img src="docs/images/framing_fr.png" alt="Fenêtre Cadrage" width="330">

- **LiveSplit avec le script `FMSpeedTool.asl` (recommandé)** : voir la partie
  [LiveSplit : installer le script](#livesplit--installer-le-script-fmspeedtoolasl) juste en dessous.
- **LiveSplit en TCP (secours)** : clic droit > Control > Start TCP Server, choisis « TCP » dans
  **Paramètres...** > onglet LiveSplit, puis « Connecter LiveSplit ».
- **LiveSplit One** (web sur one.livesplit.org ou version de bureau ; marche aussi sous Linux et Mac) :
  choisis « LiveSplit One » dans **Paramètres...** > onglet LiveSplit, puis dans LiveSplit One : Paramètres > Connexion
  au serveur > Se connecter, adresse `ws://localhost:16835` (rappelée dans la ligne d'état). Départ,
  splits, reset et retour en arrière au chargement d'une save sont envoyés par l'outil. La première
  fois, Chrome et Firefox demandent si one.livesplit.org peut « accéder à d'autres applis et services
  sur cet appareil » : clique sur Autoriser (dans Chrome, clique ensuite une seconde fois sur Se
  connecter). Ferme les paramètres de LiveSplit One pendant la run : il refuse les commandes tant
  qu'ils sont ouverts.
- **Mode race** (**Paramètres...** > onglet Timer et splits) : le logiciel n'envoie plus ni reset ni départ à LiveSplit ; tu
  lances et remets le timer à zéro toi-même. Les splits restent automatiques.

## LiveSplit : installer le script FMSpeedTool.asl

Le script est le lien le plus fiable avec LiveSplit (Windows). Il ne lit pas la mémoire du jeu :
il lit seulement ce que FM Speed Tool publie (départ, splits, reset). FM Speed Tool doit donc
tourner pendant la run.

**Installation (une seule fois)**

1. Décompresse le zip de FM Speed Tool : `FMSpeedTool.asl` est à côté de `FMSpeedTool.exe`. Tu peux le
   laisser là. **Ne renomme pas `FMSpeedTool.exe`** : le script reconnaît le logiciel à ce nom
   (un `FMSpeedTool (1).exe`, créé par un deuxième téléchargement, n'est pas vu).
2. Dans LiveSplit, prépare tes splits (clic droit > Edit Splits…) : un segment par split automatique,
   c'est-à-dire un par victoire de campagne, plus un pour la 1re défaite contre Heishin si tu gardes ce split.
3. Clic droit sur LiveSplit > **Edit Layout…** > bouton **+** > **Control** > **Scriptable Auto Splitter**.

   <img src="docs/images/asl_1_add.png" alt="Edit Layout > + > Control > Scriptable Auto Splitter" width="520">

4. Toujours dans l'éditeur de layout, sélectionne la ligne « Scriptable Auto Splitter » et clique sur
   **Layout Settings** (ou double-clique dessus). Dans l'onglet **Scriptable Auto Splitter**, clique sur
   **Browse…** à côté de *Script Path* et choisis `FMSpeedTool.asl`.
5. Coche **Start**, **Split** et **Reset**. En dessous (*Advanced*), choisis les splits :
   - *Split on win (campaign)* : à chaque victoire de campagne (coché) ;
   - *Split on first loss (Heishin 1)* : à la défaite obligatoire contre Heishin (coché) ;
   - *Split at end of farm (back to menu)* : en quittant le Free Duel (décoché).

   <img src="docs/images/asl_settings.png" alt="Layout Settings > Scriptable Auto Splitter" width="460">

6. **OK**, puis clic droit > **Save Layout** : sans cela, le script n'est plus là au prochain lancement
   de LiveSplit.

   <img src="docs/images/asl_save.png" alt="Save Layout" width="170">

7. Dans FM Speed Tool, **Paramètres...** > onglet **LiveSplit** : **Script FMSpeedTool.asl** (choix par défaut).
8. Si tu avais activé un autre autosplitter pour Forbidden Memories (bouton *Activate* dans Edit Splits,
   ou un autre Scriptable Auto Splitter dans le layout), désactive-le ou retire-le : sinon chaque
   split compte deux fois.

**Vérifier que ça marche** : lance LiveSplit et FM Speed Tool (dans n'importe quel ordre), puis
appuie sur NEW GAME dans le jeu : le timer démarre. La ligne d'état de FM Speed Tool affiche
« LiveSplit : script .asl ».

**Si rien ne se passe**
- Le timer ne démarre pas : vérifie que `FMSpeedTool.exe` n'a pas été renommé, que Start est coché
  dans le script et que « Script FMSpeedTool.asl » est choisi dans les Paramètres de FM Speed Tool.
  Le mode race empêche aussi le départ automatique.
- Le timer se remet à zéro pendant une race : coche **Mode race** dans FM Speed Tool (ou décoche
  Reset dans le script).
- Chaque victoire splitte deux fois : un autre autosplitter est encore actif (étape 8), ou FM Speed
  Tool est ouvert deux fois (depuis la v1.35, il prévient et propose de fermer l'autre copie).
- Aucun split en Free Duel : c'est normal, seuls les duels de campagne splittent (sauf option
  All Duelists ou « Split fin de farm »).
- Pour voir ce que fait le script : l'outil gratuit DebugView (Microsoft) affiche ses messages
  « [FMSpeedTool] connected to FMSpeedTool.exe » ou « waiting for FMSpeedTool.exe ».

Pas de Windows, ou pas de script possible ? Utilise **LiveSplit One** (voir plus haut).

## Jouer sur PS2 (carte d'acquisition)

En haut à droite, choisis **Jeu : PS2** : une liste des fenêtres ouvertes s'affiche, avec un aperçu
de celle sélectionnée. Choisis la fenêtre qui affiche le jeu, par exemple un projecteur OBS de la
source de la carte d'acquisition (clic droit sur la source > Projecteur fenêtré), puis « Utiliser
cette fenêtre » (le logiciel redémarre). Le bouton « Choisir... » permet d'en changer plus tard.
Cette fenêtre doit rester visible et ne montrer que le jeu, sans incrustation par-dessus.

<img src="docs/images/ps2_window_fr.png" alt="Choix de la fenêtre PS2" width="560">

**Carte d'acquisition lue directement (Windows) :** les cartes et caméras sont en tête de cette liste
(« Carte : ... »). Le logiciel lit alors la carte lui-même, comme OBS, sans fenêtre à l'écran.
- Beaucoup de cartes ne s'ouvrent que dans **un seul programme à la fois**. Le logiciel **ne bloque
  jamais OBS** (ni Streamlabs, XSplit...) : il n'ouvre pas la carte pendant qu'OBS démarre, et si
  OBS se lance alors qu'il tient la carte, il la relâche aussitôt (OBS met quelques secondes à
  charger ses sources). Il ne la rouvre ensuite que si elle se partage : cartes Elgato « Multi
  App » (HD60 S, HD60 Pro, 4K60 Pro, Cam Link Pro...), ou peut-être d'autres avec l'option de
  Windows 11 « Autoriser plusieurs applications à utiliser la caméra ». Les HD60 S+, HD60 X et Cam
  Link 4K n'ont pas Multi App : avec OBS ouvert, prends l'image d'un projecteur OBS.
- **Son du jeu :** choisis l'entrée audio de la carte dans « Son du jeu » (par exemple « Game
  Capture HD60 S+ »). Un périphérique d'enregistrement peut être écouté par plusieurs programmes à
  la fois : ça marche à côté d'OBS, même quand l'image vient d'un projecteur OBS. Sans lui, une
  carte lue directement n'a pas de son et l'image seule tranche entre fusion et équipement.
- **Cadrage automatique** : sur le menu de l'écran titre (NEW GAME / LOAD...) ou au premier duel,
  le logiciel cale tout seul le cadrage complet (largeur et hauteur) propre à ta carte
  d'acquisition, comme pour ePSXe (« Cadrage trouvé » dans le journal). Il est gardé ensuite ; « Recaler » le cherche à nouveau (après un changement de réglage).
- **Chiffres** : la sortie vidéo de la PS2 rend les chiffres un peu différemment. Des chiffres PS2
  sont intégrés.
- Testé sur la run PS2 d'A3r1uS (vidéo YouTube) : run suivie du début à la fin, cadrage trouvé
  dès le premier duel, 60 img/s en direct, rang exact sur 18/27 duels (les autres à une lettre près).

## Automatique

Fenêtre des routes (bouton « ... » à côté de la route) :

<img src="docs/images/routes_fr.png" alt="Routes" width="600">

| Fonction | Signal à l'image |
|---|---|
| Reset + départ | Appui sur NEW GAME : les boutons du menu s'écartent dès l'image suivante (fondu au noir en secours). Déplacer le curseur ou valider LOAD ne démarre et ne reset jamais rien |
| Split victoire (campagne) | YOU WIN! / WINNER — YOU, puis split à l'apparition de RESULTS OF DUEL |
| Split 1re défaite (Heishin 1) | YOU LOSE / WINNER — COM |
| Free Duel | Écran « FREE DUEL / SELECT OPPONENT » : aucun split par duel |
| Free Duel / farm | Aucun split (option « Split fin de farm » désactivée par défaut) |
| LOAD d'une save | SAVE COMPLETE! retient combien de splits sont faits, le deck lu et le total d'étoiles ; LOAD COMPLETE! (après une mort par exemple) ramène la run à cette save, deck et étoiles compris. Option 1 (par défaut) : annuler dans LiveSplit les splits faits depuis la save. Option 2 : ne pas compter les splits des duels rejoués |
| Adversaire | Les 39 adversaires : nom écrit sur l'écran Free Duel (lu lettre par lettre), ou portrait du dialogue juste avant un duel de campagne. Vérifié sur deux runs All Duelists (YouTube et Twitch, deux joueurs) : chaque duel a le bon adversaire |
| All Duelists | Option « All Duelists (DMK + Heishin en Free Duel) » (désactivée par défaut) : la 1re victoire en Free Duel contre Duel Master K et la 1re contre Heishin (Heishin 1, perdu en campagne) splittent comme des victoires de campagne au lieu de compter comme du farm |
| Objectif de rang | Donné par la route choisie (à côté de l'objectif) : Any% (A-TEC contre Pegasus), All Duelists (A-TEC contre chaque adversaire en Free Duel) ou tes propres routes. Le bouton « ... » règle le rang visé contre chaque adversaire, en campagne et en Free Duel |

### Notes du duel en direct

| Stat | Signal |
|---|---|
| Tours | Le panneau YOU s'allume |
| Cartes utilisées / LP restants | Chiffres du HUD (0 à 9, appris sur la vidéo de run) |
| Fusions / Équipements | Flash puis grande carte ; le son du jeu tranche fusion ou équipement (voir plus bas) ; sans son : ATK/DFD qui défile ou halo violet = équipement, sinon fusion |
| Magie pure | Grande carte magie (cadre vert) jouée à ton tour (terrains compris) |
| Piège déclenché | Au tour du COM, la carte de droite du combat est un piège (cadre magenta) |
| Attaques efficaces | À ton tour, le monstre adverse en attaque (ATK en noir) est détruit |
| Victoires en défense | Au tour du COM, ton monstre en défense (DFD en noir) survit |
| Poses face cachée | Dos de carte au moment de valider la pose |

Le score (52 + points, borné à 0..99) et la bande (S-TEC à S-POW) se mettent à jour en direct.
Les boutons +/- corrigent une détection ratée (marquée d'un *).

Un historique sur la page donne le rang final de chaque duel de la run (campagne et Free Duel), avec son adversaire.

Petit écran : les cases « Afficher » en bas de la fenêtre masquent les panneaux inutiles (Rang,
Final 6, Historique, Options). La fenêtre se resserre sur ceux qui restent, et le choix est gardé.

## Validé sur la vidéo du 20/10/2026

Rang estimé comparé au rang affiché par le jeu : exact sur les 34 duels dont le badge de rang est
lisible (34/34, dont les 5 duels A-TEC contre Pegasus).


## Son du jeu (fusion / équipement)

Chaque action a son bruitage : la fusion fait un souffle large puis une note grave tenue,
l'équipement finit par une montée de fréquence très nette. L'image voit qu'il se passe quelque
chose (flash, grande carte) ; le son tranche entre fusion et équipement. Seul le son du programme du
jeu est capté (ePSXe, ou le programme de la fenêtre PS2) : ni Discord, ni la musique, ni le micro.
Le son du jeu doit être activé dans ePSXe (il peut être coupé dans le casque). La case « Son
(fusion / équipement) » le désactive ; la ligne d'état affiche « son OK ». Sans son, ou si le son
n'est pas net, l'image décide comme avant. Testé sur trois vidéos de run (ePSXe, un stream Twitch
avec voix et musique, une run PS2) : il corrige les cas où l'image seule se trompait.

## Lecture du deck

Sur les écrans de construction du deck, le logiciel lit :
- **écran DECK** : la position (01..40) et le numéro de chaque carte, le compteur du deck, la carte sous le curseur ;
- **écran CHEST** : seuls les **ajouts** comptent (une carte dont le nombre « dans le deck »
  augmente) ; les retraits se lisent uniquement sur l'écran DECK.

Le premier check du deck donne la base : fais défiler le deck une fois avec R1, aussi vite que tu
veux ; le deck est complet quand toutes les positions jusqu'au compteur affiché sont lues (40, ou
moins juste après un retrait). Ensuite seuls les ajouts et retraits le modifient. Les exemplaires
multiples sont comptés. Le jeu ne défile pas plus vite qu'environ 0,15 s par page, même en appuyant
sur R1 plus vite : vérifié en direct sur ePSXe, 40/40 cartes à cette vitesse maximale (le logiciel
analyse 58 à 60 images/s sur cet écran), même résultat qu'une lecture lente. Les types et ATK viennent de la base de YGO-FM-FusionCalc,
identique à la liste de yugiohfm.com.

**Verrouiller le deck** (panneau Final 6) : plus rien de ce qui est lu à l'écran ne change le deck, pas
même un chargement de sauvegarde. Les compteurs restent modifiables à la main, pour comparer les chances
et décider où farmer ; déverrouiller remet le deck lu (ou celui de la sauvegarde, si tu en as chargé une). Si tu as changé ton deck dans le jeu entre-temps,
parcours sa liste une fois. Une nouvelle partie déverrouille.

## Final 6

<img src="docs/images/final6_fr.png" alt="Fenêtre Final 6" width="620">

Les cartes utiles se remplissent depuis le deck lu (case « Deck lu automatiquement »), ou à la main : le % de victoire contre chaque adversaire et pour l'ensemble
du Final 6 se recalcule tout seul. Le calcul utilise les formules du tableur
« FM win rate calculator 2.1 » d'Exarion, dont les cellules utiles sont dans
`fm_speedtool/assets/f6_model.xlsx` (mêmes valeurs qu'Excel, au chiffre près).
« Dark Hole » se coche si tu commences avec Dark Hole au lieu de Raigeki ; les Raigeki/Dark Hole
en plus se comptent comme Crush Card (règle du tableur).
Équipements : un compteur par type, plusieurs exemplaires possibles (Megamorph a sa propre case) ;
le tableur a 6 cases d'équipement, donc au-delà de 6 les 6 meilleurs comptent.
Le bouton « Afficher la fenêtre Final 6 » (ou la case « Fenêtre Final 6 » de la ligne « Afficher ») ouvre
ou cache une fenêtre à part qui se remplit toute seule : les 6 boss et le
Final 6 avec leur %, puis les cartes du deck en images avec leur nombre (grisées à 0). Clique sur la case
Raigeki pour passer à Dark Hole. La fenêtre se capture dans OBS ; sa place est gardée et elle se rouvre au
lancement. Sous le bouton, les cases « Chances Final 6 », « Étoiles » et « Rang du duel » montrent ou cachent
ces parties de la fenêtre ; « Deck seul » cache les trois d'un coup pour ne garder que le deck. Clic droit dans la fenêtre pour la personnaliser : disposition (horizontale, large, carrée,
verticale, colonne étroite, boss à gauche), taille de 50 à 150 %, parties affichées (boss, rang du duel en cours,
taux, noms, récap, cartes), cartes à 0 masquées, fond sombre ou vert (à rendre transparent dans OBS avec le filtre « Clé
chromatique »), toujours au premier plan, masquer une case. La zone des cartes garde toujours la même
taille : avec les cartes à 0 masquées, les cartes possédées se regroupent en haut sans que la fenêtre (et
donc la source OBS) change de taille. Glisse une carte sur une autre pour la
déplacer (les boss restent dans l'ordre du jeu). Ces réglages sont gardés.

Le rang du duel en cours peut avoir sa propre fenêtre (panneau du clic droit, « Rang du duel en cours » >
« Dans une fenêtre à part »), à capturer seule dans OBS : fond sombre ou vert (clé chromatique), taille de
50 à 150 %, couleurs du rang, du score et de l'objectif atteint au choix. Fermer cette fenêtre remet le rang
dans la fenêtre Final 6. Avec le fond vert, choisis une couleur d'objectif qui ne soit pas verte. Les illustrations des cartes sont celles du jeu, et les portraits viennent des dialogues d'avant-duel.

## Listes du tracker

**Listes...** (panneau Final 6, ou Paramètres > Fonctions) choisit ce que montre la fenêtre Final 6.

- **any%** est la liste d'origine : les cases du Final 6, Raigeki / Dark Hole et les boss. Elle ne
  se modifie pas ; **Copier** crée une nouvelle liste avec son contenu.
- Tes propres listes contiennent des cases du Final 6 (copiées de any%), des **catégories** (un nom,
  les cartes à compter par numéro, plage « 1-10, 25 », nom, ou tout un type avec une plage d'ATK,
  par ex. Dragon 0-1599, et l'image d'une carte comme icône) et des **cartes seules** (son image et
  le nombre d'exemplaires dans le deck).
- Chaque liste dit aussi si la case Raigeki / Dark Hole et la partie boss (boss, taux de victoire,
  récap) sont affichées.
- La liste affichée se choisit dans cette fenêtre, ou au clic droit dans la fenêtre Final 6 (« Liste »).

Les cases se déplacent ou se masquent comme les autres. Affichage seulement : le calcul du Final 6
n'en tient pas compte. Les images des 722 cartes sont fournies avec l'outil.

## Mots de passe

Sur l'écran PASSWORD du jeu, la page est remplacée par les codes des cartes utiles achetables
(Thunders, dragons < 1600 / 1600+, terrains dont Umi, équipements, autres), avec leur prix en
étoiles ; la page normale revient quand tu quittes l'écran. Bouton « Mots de passe utiles » pour
l'afficher à tout moment.

## Étoiles

Le total d'étoiles de la run s'affiche en haut de l'historique des duels et dans une case de la
fenêtre Final 6 (masquable). Chaque victoire ajoute les étoiles montrées par l'écran RESULTS OF DUEL
(rang D 1, C 2, B 3, A 4, S 5 ; rang estimé s'il n'est pas lu). Sur l'écran PASSWORD, le total
affiché par le jeu fait foi : les achats sont déduits tout seuls. Une nouvelle partie remet à 0,
un chargement revient au total de la sauvegarde ; + / − pour corriger à la main, **Remettre a 0** pour
repartir de zéro.

**Nouvelle run...** (en bas de la fenêtre) remet à 0 les étoiles, l'historique et le deck d'un coup, par
exemple entre deux races si NEW GAME n'a pas été vu. LiveSplit n'est pas touché.
En **mode race**, remettre le timer de LiveSplit à zéro fait la même chose (sauf dans la minute qui suit
un NEW GAME vu par l'outil). En mode script, il faut le `FMSpeedTool.asl` de cette version.

## Langue / traduction

La langue se choisit en bas de la page (« Langue / Language ») et s'applique au redémarrage.
Langues : français, anglais, italien, portugais du Brésil. Par défaut : la langue de Windows si
elle est dans la liste, sinon anglais (version anglaise : `README.md`).

**Italien et portugais du Brésil : traduits avec une IA, ils peuvent comporter des erreurs.**
Les corrections sont les bienvenues (fichiers `it.json` et `pt_BR.json`, voir ci-dessous).

Pour traduire dans une autre langue :
1. crée un dossier `lang` à côté de `FMSpeedTool.exe` ;
2. copies-y `template.json` (ou `en.json`) sous le nom `<code>.json`, par ex. `de.json` ;
3. remplis `"language"` (nom affiché, par ex. « Deutsch ») et chaque valeur de `"strings"` ;
   garde tels quels les `{noms}` entre accolades. Une valeur vide reste en français.
4. relance le logiciel et choisis la langue.

Les fichiers de langue livrés sont dans `fm_speedtool/lang`.

## Paramètres

Le bouton **Paramètres...** (en bas à droite) ouvre la fenêtre des réglages, en quatre onglets, chaque
option avec une ligne d'explication : **Fonctions** (deck tracker, splitter, calculs Final 6, historique
des duels et étoiles, chacun peut être coupé), **Timer et splits** (reset et départ auto, mode race, splits,
choix au LOAD d'une save : annuler ou ne pas compter les duels rejoués), **LiveSplit** (script, TCP ou
LiveSplit One, test de split) et **Général** (son du jeu, mises à jour, langue, mots de passe utiles).
Tes réglages vont dans `%APPDATA%\FMSpeedTool`. Si le logiciel plante, le fichier `crash.log` de ce
dossier dit pourquoi : envoie-le avec ton retour.

## Avant, pendant et après une run

- **Vérifier avant la run...** (en bas à droite) : une ligne par point, en vert quand c'est prêt :
  fenêtre du jeu, images analysées par seconde, cadrage, LiveSplit (avec le script, le logiciel voit
  que `FMSpeedTool.asl` est vraiment chargé), son du jeu et version.
- **Image du jeu perdue** : si la fenêtre du jeu est recouverte, réduite ou introuvable plus de
  2 secondes pendant une run, un bandeau rouge le dit en haut : rien n'est lu, aucun split ne part.
- **Annuler le dernier split** (en bas à droite) : annule le dernier split dans LiveSplit et dans le
  logiciel (Duel Master K ou Heishin peuvent alors resplitter en All Duelists). Avec le script, il
  faut le `FMSpeedTool.asl` de la v1.35 ou plus récent.
- **Une seule copie** : FM Speed Tool refuse d'être ouvert deux fois (deux copies enverraient chaque
  split deux fois) et propose de fermer l'autre.
- **Temps des duels** : l'historique montre la durée de chaque duel et, pour les victoires de
  campagne, l'écart avec ton meilleur temps contre cet adversaire (gardé d'une run à l'autre).
- **Rapport de bug...** : crée un zip sur le Bureau avec le journal (`journal.log`), les erreurs
  (`crash.log`), les réglages, l'historique de la run et une image du cadrage. Envoie-le avec une
  courte description du problème.
- **Mises à jour** : au lancement, le logiciel regarde sur GitHub s'il existe une version plus
  récente (désactivable dans les Options). « Installer » la télécharge, remplace `FMSpeedTool.exe`
  et le `FMSpeedTool.asl` à côté, puis redémarre.

## Code source

```
pip install -r requirements.txt
python fm_speedtool\app.py      # lancer
```

## Remerciements

Merci à Hippochan, Exarion et lukadev pour les informations partagées.

Merci aux joueurs qui ont essayé le logiciel et envoyé leurs retours : AEtienne, Aifo0s.

Licence MIT.
