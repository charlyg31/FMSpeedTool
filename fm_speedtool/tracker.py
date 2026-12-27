"""Machine d'etat : transforme les images successives en evenements de run.

Tout vient de l'image : HUD du duel (LP, cartes restantes, joueur actif),
gabarits integres (titre, Free Duel, YOU WIN / YOU LOSE, adversaires, pose
face cachee, SAVE / LOAD COMPLETE...).
"""

import os
import sys
import time

import cv2

import fmlogic
import opponents
import routes
import starchips
import vision
from i18n import N_, _

STAT_ACTIONS = ("fusion", "equip", "magic", "trap", "eff_atk", "def_win", "facedown")

HUD_ON_FRAMES = 3        # images consecutives pour valider l'apparition du HUD
DUEL_GONE_SECONDS = 8.0  # HUD absent aussi longtemps, resultat connu : fin du duel
# Ecrans jamais affiches pendant qu'un duel montre son panneau des LP.
OFF_DUEL_ACTIONS = frozenset({"new_run", "title_newgame", "opponent", "game_menu", "deck_screen",
                              "chest_screen", "password_screen"})
RESTART_GAP = 1.0        # HUD absent au moins aussi longtemps : peut etre un nouveau duel
RESULT_WAIT = 30.0       # resultat inconnu : attente de RESULTS OF DUEL (WINNER) avant d'abandonner
EDGE_COOLDOWN = 1.5      # anti-rebond des gabarits
FADE_WINDOW = 0.8        # NEW GAME valide : l'ecran titre s'assombrit dans ce delai
NAME_ENTRY_GRACE = 30.0  # l'ecran du nom ne relance pas une run deja demarree
POST_DUEL_IGNORE = 20.0  # portrait du vaincu dans le dialogue d'apres-duel
FLASH_GAP = 0.3          # images blanches plus espacees : nouveau flash (video a 4 img/s : 0,25 s)
GLOW_WITH_FLASH = 0.12   # halo d'equipement : commence avec son propre flash blanc
CHAIN_GAP = 3.0          # = audio.BEFORE : son d'une action precedente dans la fenetre
STARS_BY_RANK = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}   # etoiles gagnees selon la lettre du rang
STARS_STABLE = 0.4       # total de l'ecran PASSWORD : affiche au moins 0,4 s (il defile pendant un achat)
STARS_WAIT = 15.0        # victoire : delai pour lire les etoiles sur RESULTS OF DUEL, sinon rang estime
REVEAL_WATCH = 0.6      # duree d'observation de la grande carte (ATK qui defile = equipement)
ORIENT_END_WINDOW = 0.2  # pose face cachee : dos de carte vu juste avant de valider
FACE_UP_BACK = 0.45      # score du dos de carte sous lequel la carte est face visible (0,25-0,31)
HAND_BACK = 0.6          # dos de carte dans la main pendant le choix de la case : face cachee (0,83-0,87 / 0,24-0,36)
HAND_FACE_UP = 0.45      # sous ce score, la carte de la main est face visible
LOW_RATE = 0.1           # images plus espacees : capture lente, flash d'equipement manquable
DEF_WIN_WAIT = 4.0       # victoire en defense : les LP du COM baissent dans ce delai apres le combat
PLACE_CONFIRM = 1.2      # la camera zoome sur le terrain dans ce delai si la pose est validee
DECK_FRAMING_WAIT = 1.0  # ecran du deck pas encore cale : lecture retenue au plus aussi longtemps
PORTRAIT_VALID = 600.0  # portrait de campagne vu au plus tot aussi longtemps avant le duel (deck refait entre)
PORTRAIT_AFTER = 60.0   # portrait du vaincu dans le dialogue d'apres-duel : ignore aussi longtemps
MAGIC_HOLD = 0.5         # magie activee : ni flash ni revelation tant qu'elle est a l'ecran, et 0,5 s apres
WATCH_SAME = 6           # grande carte vue fixe sur autant d'images (cadence normale) : fusion sans demander au son
PLACE_CANCEL = 1.0       # choix de la case annule : l'ecran d'orientation revient dans ce delai (~0,3 s)
# Types de split (transmis au script LiveSplit, qui filtre selon ses reglages)
SPLIT_WIN, SPLIT_FIRST_LOSS, SPLIT_FARM, SPLIT_OTHER = 1, 2, 3, 4
# All Duelists : adversaires battus en Free Duel dans la route (1re victoire = split)
ALL_DUELISTS_FREE = ("Duel Master K", "Heishin")
FREE_ONLY = ("Duel Master K",)   # adversaires qui n'existent qu'en Free Duel
SAME_SPLIT_GAP = 60.0
UNKNOWN_WIN_WAIT = 15.0          # victoire sans adversaire connu : Free Duel rate ? on attend            # deux victoires contre le meme adversaire : jamais si vite


class Tracker:
    def __init__(self, digits, builtin, learned, on_event, deck=None):
        self.digits = digits
        self.builtin = builtin
        self.learned = learned            # gabarits en plus (tests) ou None
        self.deck = deck                  # deckscreen.DeckReader (lecture du deck) ou None
        self.on_event = on_event          # callback(type, message)
        self.options = {"split_first_loss": True, "auto_reset": True, "auto_start": True, "race": False,
                        "split_farm_v2": False,
                        # Chargement d'une sauvegarde : "undo" annule dans LiveSplit les splits
                        # faits depuis cette sauvegarde ; "skip" ignore les N prochains.
                        "load_mode": "undo",
                        # All Duelists : 1re victoire en Free Duel contre DMK et contre Heishin
                        # (Heishin 1, perdu en campagne) : split comme une victoire de campagne.
                        "all_duelists": False}
        self.edges = {}
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        self.name_reader, self.portraits = opponents.load(os.path.join(base, "assets"))
        self.route = None                 # route suivie (routes.py) : rang vise par adversaire
        self.star_reader = starchips.TotalReader(os.path.join(base, "assets"))
        self.star_read = None             # (total lu sur l'ecran PASSWORD, depuis quand)
        self.last_split = (SPLIT_OTHER, "")
        self.last_split_at = -1e9
        self.area = vision.GameArea()     # zone de jeu dans la fenetre (bandes noires)
        self.on_password_screen = False   # ecran PASSWORD du jeu affiche
        self.last_frame = None
        self.framing = None               # vision.Framing : cadrage de l'image du jeu
        self.framing_next = 0.0
        self.deck_wait = None             # debut de l'attente du cadrage sur l'ecran du deck (une fois)
        self.audio = None                 # source du son du jeu (audio.LiveSource / FileSource) ou None
        self.audio_clf = None             # audio.Classifier : fusion ou equipement au son
        self.sound_pending = []           # [(instant, choix de l'image)] en attente du son
        self.last_now = 0.0
        self.last_new_run = -1e9
        self.duel_ended_at = -1e9
        self.title_armed = None           # luminosite du titre quand NEW GAME etait surligne
        self.title_left_at = None
        self.reset_run()

    # --- etat ----------------------------------------------------------------

    def reset_run(self):
        self.stars = 0                    # etoiles (starchips) de la run : nouvelle partie = 0
        self.spoils = 0                   # etoiles vues sur l'ecran RESULTS OF DUEL en cours
        self.results_at = -1e9
        self.stars_pending = None         # (etoiles du rang estime, echeance) : victoire non lue
        self.stars_estimated = 0          # etoiles du rang estime deja ajoutees (resultats en retard)
        self.losses = 0
        self.wins = 0
        self.free_wins = 0
        self.history = []                 # un element par duel termine de la run
        self.split_counts = {}            # splits envoyes a LiveSplit pendant la run, par type
        self.skip_splits = {}             # par type : prochains splits a ignorer (duels rejoues)
        # ({type: splits atteints}, victoires, defaites, etoiles, deck) a la sauvegarde
        self.save_point = None
        self.pending_split = None         # (message, echeance) : split au RESULTS OF DUEL
        self.in_duel = False
        self.free_duel = False            # mode du duel en cours / a venir
        self.free_pending = False         # ecran Free Duel vu depuis le dernier duel
        self.opponent = ""
        self.next_opponent = ""
        self.portrait = None              # (adversaire, instant) : dernier portrait de campagne vu
        self.free_counted = set()         # All Duelists : adversaires de Free Duel deja battus
        self.split_log = []               # splits faits : (type, adversaire, compte en All Duelists)
        self.reset_duel()

    def reset_duel(self):
        self.stats = {k: 0 for k in fmlogic.RANK_TABLE}
        self.stats["lp"] = 8000
        self.hud = {"com_lp": None, "you_lp": None, "com_deck": None, "you_deck": None}
        self.prev_values = dict(self.hud)
        self.prev_solid = False
        self.active = None
        self.hud_frames = 0
        self.hud_last_seen = 0.0
        self.decided = None               # 'win' / 'loss'
        self.orient_seen = False
        self.orient_back_at = None    # dernier dos de carte vu sur l'ecran d'orientation
        self.orient_last_at = 0.0
        self.orient_face_up_at = None # carte vue face visible apres le dernier dos
        self.facedown_until = 0.0         # pose face cachee a confirmer (zoom sur le terrain)
        self.facedown_zoom = False        # vue rapprochee (choix de la case) en cours
        self.facedown_confirm_at = None   # fin de la vue rapprochee : compte si pas d'annulation
        self.facedown_sure = False        # dos vu a la fin de l'ecran d'orientation
        self.facedown_hand = None         # meilleur score du dos de carte dans la main pendant la vue rapprochee
        self.facedown_hand_done = False   # premiere vue rapprochee finie : score fige
        self.facedown_taken = None        # case visee deja occupee (derniere vue avec la main)
        self.reveal_until = 0.0           # flash vu : on attend la grande carte
        self.equip_until = 0.0
        self.last_flash = -1e9
        self.flash_start = -1e9
        self.reveal_watch = None          # (debut, carte) : fusion ou equipement a confirmer
        self.reveal_equip_only = False    # carte apparue sans flash vu : equipement ou rien
        self.reveal_same = 0              # images ou la carte observee est restee la meme (ATK fixe)
        self.fe_prev = -1e9               # image precedente vue par _fusion_equip
        self.last_reveal = -1e9           # derniere fusion/equipement compte
        self.magic_until = -1e9           # magie activee a l'ecran : flash et grande carte ignores
        self.battle = None
        self.def_win_pending = None       # (LP du COM avant le combat, limite) : victoire en defense a confirmer
        self.manual = {k: 0 for k in fmlogic.RANK_TABLE}

    def rank_stats(self):
        s = dict(self.stats)
        for k, v in self.manual.items():
            s[k] = max(0, s[k] + v)
        # Paquet du COM vide : il perdra a sa pioche = victoire par epuisement (-40).
        s["victory"] = "attrition" if self.hud["com_deck"] == 0 else "annihilation"
        return s

    @property
    def target(self):
        """Rang vise contre l'adversaire du duel, d'apres la route suivie (ou None)."""
        if self.route is None:
            return "A-TEC" if "pegasus" in self.opponent.lower() else None
        return routes.target(self.route, self.opponent, self.free_duel)

    # --- boucle ----------------------------------------------------------------

    def _calibrate(self, raw):
        """Cadrage sur cette image (non corrigee) ; True s'il vient de changer."""
        fr = self.framing
        if not fr.calibrate(raw):
            return False
        self.on_event("framing", _("Cadrage trouve (decalage {dx:+.0f} / {dy:+.0f}, echelle {sx:.3f} / {sy:.3f})",
                                   dx=fr.dx, dy=fr.dy, sx=fr.sx, sy=fr.sy))
        return True

    def process(self, frame, now=None, normalized=False):
        now = time.monotonic() if now is None else now
        self.last_now = now
        if self.sound_pending:
            self._resolve_sounds(now)
        # Fenetre ePSXe de n'importe quelle taille : bandes noires retirees, puis 640x512.
        if normalized:
            img = frame
        else:
            game = self.area.crop(frame)
            zone = (game.shape[1], game.shape[0], frame.shape[1], frame.shape[0])
            if zone != getattr(self, "zone", None):
                self.zone = zone
                # Dans le journal : utile pour un format d'image (2:1...) mal reconnu.
                self.on_event("info", _("Zone de jeu : {w}x{h} dans une image de {fw}x{fh}",
                                        w=zone[0], h=zone[1], fw=zone[2], fh=zone[3]))
            img = vision.normalize(game)
        if img is None:
            return
        if self.framing is not None:
            # Cale l'image sur l'ecran du deck (ou en attendant, PS2 : menu titre / panneau
            # LP/COM/YOU), 4 fois/s tant que ce n'est pas fait, puis surveille toutes les 2 s.
            raw = img
            if now >= self.framing_next:
                self.framing_next = now + (2.0 if self.framing.done else 0.25)
                self._calibrate(raw)
            img = self.framing.apply(raw)
        self.last_frame = img
        prep = vision.prepare(img)
        hud_now = vision.hud_present(img)
        # Duel en cours, panneau des LP a l'ecran : les ecrans hors duel (titre, deck, menu,
        # choix de l'adversaire...) ne peuvent pas etre la ; on ne les cherche pas (vitesse).
        skip = OFF_DUEL_ACTIONS if self.in_duel and hud_now else ()
        matches = {t.action: t for t in self.builtin.matching(img, prep, skip)}
        if self.learned is not None:
            for t in self.learned.matching(img, prep):
                matches.setdefault(t.action, t)
                if t.action == "opponent":
                    matches["opponent"] = t
        self._title(img, matches, now)
        if self._edge("name_entry", "new_run" in matches, now) and now - self.last_new_run > NAME_ENTRY_GRACE:
            self._new_run(now, _("ecran du nom"))
        if self._edge("free_duel", "free_duel" in matches, now):
            self._free_duel_screen(now)
        # Apres un duel, le portrait du vaincu revient dans le dialogue : on
        # l'ignore 20 s (sauf sur l'ecran Free Duel, ou le nom choisi compte).
        after_duel = now - self.duel_ended_at < POST_DUEL_IGNORE
        name = None
        if self.in_duel:
            pass
        elif "free_duel" in matches and self.name_reader is not None:
            # Ecran Free Duel : nom ecrit sous les portraits (celui du curseur).
            name = self.name_reader.read(img)
        elif not self.free_pending and self.portraits is not None:
            # Campagne : portrait du dialogue avant le duel (le dernier vu compte).
            who = self.portraits.identify(img)
            if who is not None and not (who == self.opponent and now - self.duel_ended_at < PORTRAIT_AFTER):
                self.portrait = (who, now)
        if name is None and "opponent" in matches and not self.in_duel and (self.free_pending or not after_duel):
            name = matches["opponent"].name
        if name is not None:
            if name != self.next_opponent:
                self.next_opponent = name
                self.on_event("info", _("Curseur sur : {name} (pas encore lance)", name=name))
        for a in STAT_ACTIONS:
            if self._edge(f"stat_{a}", a in matches, now) and self.in_duel:
                self.stats[a] += 1
                self.on_event("stat", _(fmlogic.STAT_LABELS[a]) + " +1")
        if self._edge("split", "split" in matches, now):
            self._split(SPLIT_OTHER, _("Split ({name})", name=matches["split"].name))
        if self._edge("save_done", "save_done" in matches, now):
            self._save()
        if self._edge("load_done", "load_done" in matches, now):
            if self.in_duel and not hud_now:
                self._end_duel(self.decided, now)   # duel quitte sans attendre RESULTS
            self._load()
        self._spoils(img, matches, now)
        self._star_total(img, matches, now)

        self.on_password_screen = "password_screen" in matches
        if self.deck is not None:
            screen = ("deck" if "deck_screen" in matches else
                      "chest" if "chest_screen" in matches else None)
            fr = self.framing
            if (screen == "deck" and fr is not None and not fr.full
                    and (self.deck_wait is None or now - self.deck_wait < DECK_FRAMING_WAIT)):
                # Pas encore cale : on cale sur cette image du deck meme, et on ne la lit pas
                # tant que ce n'est pas fait (une lecture decalee ajoute de fausses cartes) ;
                # au plus DECK_FRAMING_WAIT s en tout, si le calage n'aboutit jamais.
                if self.deck_wait is None:
                    self.deck_wait = now
                if self._calibrate(raw):
                    img = fr.apply(raw)
                else:
                    screen = "skip"
        if self.deck is not None and screen != "skip":
            for kind, name in self.deck.frame(screen, img):
                self.on_event("deck", (_("Deck : ajout de {name}", name=name) if kind == "+"
                                        else _("Deck : retrait de {name}", name=name)))

        hud = hud_now
        if hud:
            self._hud_frame(img, now)
        if self.in_duel:
            self._orientation(img, matches, now)
            self._fusion_equip(img, hud, now)
            self._battle(img, hud)
            if "you_win" in matches or "winner_you" in matches:
                self._end_duel("win", now)
            elif "you_lose" in matches or "winner_com" in matches:
                self._end_duel("loss", now)
            elif "results" in matches:
                self._end_duel(self.decided, now)
            elif now - self.hud_last_seen > (DUEL_GONE_SECONDS if self.decided else RESULT_WAIT):
                # Coup fatal : le panneau des LP quitte l'ecran pendant que le compteur
                # descend, le 0 n'est jamais affiche. Le resultat vient alors de
                # RESULTS OF DUEL (WINNER YOU/COM), ~12 s apres.
                self._end_duel(self.decided, now)
        self._fire_pending("results" in matches, now)
        # Fin de farm : retour au menu du jeu apres au moins une victoire en Free Duel.
        if self._edge("game_menu", "game_menu" in matches, now):
            self.free_pending = False     # on a quitte l'ecran Free Duel
            self.next_opponent = ""
            if self.free_wins:
                self.free_wins = 0
                if self.options["split_farm_v2"]:
                    self._split(SPLIT_FARM, _("Fin du farm (retour au menu)"))

    def _free_duel_screen(self, now):
        """Apparition de l'ecran de choix du Free Duel."""
        if self.in_duel:
            # Le duel d'avant est forcement fini, meme si le HUD revient moins de
            # DUEL_GONE_SECONDS apres (resultats passes vite, Free Duel relance aussitot :
            # stats du duel d'avant gardees, rapporte par Aetienne).
            self._end_duel(self.decided, now)
        if not self.free_pending:
            self.on_event("info", _("Ecran Free Duel : prochain duel en Free Duel"))
        self.free_pending = True
        if self._unknown_win():
            # Victoire dont le debut n'a pas ete vu (logiciel lance ou fenetre retrouvee en
            # plein duel) suivie de l'ecran Free Duel : c'etait un Free Duel (DMK...).
            self.pending_split = None
            self.on_event("info", _("Retour a l'ecran Free Duel : la victoire etait un Free Duel, pas de split"))

    def _fire_pending(self, results, now):
        """Le split part a l'apparition de RESULTS OF DUEL (comme a la main), ou au bout du
        delai ; contre un adversaire inconnu, seulement au bout du delai."""
        if self.pending_split and ((results and not self._unknown_win()) or now > self.pending_split[1]):
            msg, _t, kind, opponent = self.pending_split
            self.pending_split = None
            self._split(kind, msg, opponent)

    def _unknown_win(self):
        """Split de victoire en attente contre un adversaire inconnu."""
        return bool(self.pending_split) and self.pending_split[2] == SPLIT_WIN and not self.pending_split[3]

    def _spoils(self, img, matches, now):
        """Etoiles gagnees : icones a droite de SPOILS sur RESULTS OF DUEL (1 en rang D a 5 en S).
        On garde le maximum vu tant que l'ecran est la (un fondu en montre moins), compte a sa
        disparition."""
        if "results" in matches:
            self.spoils = max(self.spoils, vision.spoils_stars(img))
            self.results_at = now
        elif self.spoils and now - self.results_at > 1.0:
            n, self.spoils, self.stars_pending = self.spoils, 0, None
            if self.stars_estimated:
                # Resultats arrives apres le delai (Nitemare : plus de 15 s) : les etoiles lues
                # remplacent celles du rang estime, deja ajoutees.
                n, self.stars_estimated = n - self.stars_estimated, 0
                if n:
                    self.add_stars(n, _("fin de duel, rang estime corrige"))
            else:
                self.add_stars(n, _("fin de duel"))
        if self.stars_pending and now > self.stars_pending[1]:
            n, self.stars_pending = self.stars_pending[0], None
            if n:
                self.stars_estimated = n
                self.add_stars(n, _("rang estime, ecran des resultats non lu"))

    def _star_total(self, img, matches, now):
        """Ecran PASSWORD : le jeu affiche le total d'etoiles ; il fait foi (achats compris)."""
        if "password_screen" not in matches:
            self.star_read = None
            return
        v = self.star_reader.read(img)
        if v is None:
            return
        if self.star_read is None or self.star_read[0] != v:
            self.star_read = (v, now)
            return
        if now - self.star_read[1] < STARS_STABLE or v == self.stars:
            return
        diff, self.stars = v - self.stars, v
        if diff < 0:
            self.on_event("stars", _("Achat : {n} etoiles, total {total}", n=-diff, total=v))
        else:
            self.on_event("stars", _("Etoiles lues (ecran PASSWORD) : total {total}", total=v))

    def add_stars(self, n, why):
        self.stars = max(0, self.stars + n)
        self.on_event("stars", _("Etoiles {n} ({why}) : total {total}", n=f"{n:+d}", why=why, total=self.stars))

    def _split(self, kind, msg, opponent=""):
        """Signale un split ; last_split dit lequel (le script LiveSplit filtre dessus)."""
        if self.skip_splits.get(kind):
            # Duel rejoue apres un chargement : ce split a deja ete fait.
            self.skip_splits[kind] -= 1
            self.on_event("info", _("{msg} : ignore (deja fait avant le chargement, encore {n})",
                                    msg=msg, n=sum(self.skip_splits.values())))
            return
        if (kind == SPLIT_WIN and opponent and self.last_split == (kind, opponent)
                and self.last_now - self.last_split_at < SAME_SPLIT_GAP):
            # Meme victoire signalee deux fois (duel relance aussitot) : un seul split.
            self.on_event("info", _("{msg} : deja fait, ignore", msg=msg))
            return
        self.split_counts[kind] = self.split_counts.get(kind, 0) + 1
        self.last_split = (kind, opponent)
        self.last_split_at = self.last_now
        last = self.history[-1] if self.history else {}
        counted = (kind == SPLIT_WIN and opponent in self.free_counted and last.get("free")
                   and last.get("opponent") == opponent)
        self.split_log.append((kind, opponent, bool(counted)))
        self.on_event("split", msg)

    def reset_stars(self):
        """Bouton "Remettre a 0" des etoiles : un gain encore en attente est oublie aussi."""
        old, self.stars = self.stars, 0
        self.stars_pending, self.spoils, self.stars_estimated = None, 0, 0
        self.on_event("stars", _("Etoiles remises a 0 a la main (avant : {n})", n=old))

    def manual_new_run(self, msg=None):
        """Bouton "Nouvelle run" : comme NEW GAME (etoiles, historique, deck), quand le tracker ne
        l'a pas vu. Evenement "info" : rien n'est envoye a LiveSplit."""
        self.reset_run()
        if self.deck is not None:
            self.deck.reset()
        self.on_event("info", msg or _("Nouvelle run a la main : etoiles, historique et deck remis a 0"))

    def undo_last_split(self):
        """Bouton "Annuler le dernier split" : le split est retire ici (compteurs, All
        Duelists) et dans LiveSplit (evenement "unsplit"). False s'il n'y en a pas."""
        if not self.split_log:
            return False
        kind, opponent, counted = self.split_log.pop()
        self.split_counts[kind] = max(0, self.split_counts.get(kind, 0) - 1)
        if counted:
            self.free_counted.discard(opponent)   # DMK / Heishin pourront splitter de nouveau
        self.last_split, self.last_split_at = None, -1e9
        who = _(" contre {name}", name=opponent) if opponent else ""
        self.on_event("unsplit", _("Dernier split annule a la main{who}", who=who))
        return True

    def _reached(self):
        """Splits par type deja faits dans le jeu (ceux encore a ignorer seront refaits)."""
        return {k: n - self.skip_splits.get(k, 0) for k, n in self.split_counts.items()}

    def _save(self):
        """SAVE COMPLETE! : retient ou en est la run (splits deja faits dans le jeu)."""
        reached = self._reached()
        deck = self.deck.snapshot() if self.deck is not None else None
        self.save_point = (reached, self.wins, self.losses, self.stars, deck, set(self.free_counted),
                           len(self.split_log))
        self.on_event("save", _("Sauvegarde : {n} split(s) faits a ce point", n=sum(reached.values())))

    def _load(self):
        """LOAD COMPLETE! : la run revient a la derniere sauvegarde vue. Les splits faits
        depuis sont annules (undo) ou les prochains sont ignores (skip). Le skip compte par
        type : une defaite qui splittait et n'est pas rejouee ne mange pas une victoire."""
        if self.save_point is None:
            self.on_event("info", _("Chargement : aucune sauvegarde vue pendant cette run, rien a corriger"))
            return
        reached, self.wins, self.losses, stars, deck, counted, logged = self.save_point
        if self.options.get("load_mode", "undo") != "skip":
            del self.split_log[logged:]   # splits annules dans LiveSplit
        # All Duelists : DMK / Heishin battus apres la sauvegarde sont a rebattre.
        self.free_counted = set(counted)
        # Etoiles : celles de la sauvegarde ; un gain encore en attente (victoire juste avant
        # le chargement) ne doit pas s'y ajouter ensuite.
        self.stars_pending, self.spoils, self.stars_estimated = None, 0, 0
        if deck is not None and self.deck is not None and self.deck.locked:
            self.deck.restore(deck)       # retenu, applique au deverrouillage
        elif deck is not None and self.deck is not None:
            # Le jeu revient au deck de la sauvegarde : le deck lu aussi (cartes gagnees,
            # ajoutees ou retirees depuis : oubliees), compteurs du Final 6 compris.
            self.deck.restore(deck)
            n, _complete = self.deck.watcher.summary()
            self.on_event("deck", _("Deck : retour au deck de la sauvegarde ({n}/40)", n=n))
        if stars != self.stars:
            self.stars = stars
            self.on_event("stars", _("Etoiles : {total} (retour a la sauvegarde)", total=stars))
        self.pending_split = None
        extra = {k: n - reached.get(k, 0) for k, n in self.split_counts.items()
                 if n - reached.get(k, 0) > 0}
        total = sum(extra.values())
        if not total:
            self.skip_splits = {}
            self.on_event("info", _("Chargement : aucun split depuis la sauvegarde"))
            return
        if self.options.get("load_mode", "undo") == "skip":
            self.skip_splits = extra
            self.on_event("info", _("Chargement : les {n} prochain(s) split(s) seront ignores", n=total))
        else:
            self.split_counts = dict(reached)
            self.skip_splits = {}
            self.on_event("undo", _("Chargement : {n} split(s) annule(s) dans LiveSplit", n=total))

    def _edge(self, key, active, now):
        """Front montant avec anti-rebond."""
        was, last = self.edges.get(key, (False, -1e9))
        fire = active and not was and now - last > EDGE_COOLDOWN
        self.edges[key] = (active, now if fire else last)
        return fire

    def _title(self, img, matches, now):
        """Depart a l'appui sur NEW GAME : NEW GAME est surligne, puis des l'image
        suivante les boutons du menu (LOAD, 2P DUEL, TRADE, OPTION) quittent leur place
        en glissant. Deplacer le curseur sur LOAD laisse les boutons en place (et
        valider LOAD ne part pas de NEW GAME) : aucun reset. Secours : le fondu au noir
        qui suit."""
        bright = float(sum(cv2.mean(img)[:3]) / 3)        # moyenne de l'image (cv2 : bien plus rapide)
        if "title_newgame" in matches:
            self.title_armed = bright
            self.title_left_at = None
            return
        if self.title_armed is None:
            return
        if self.title_left_at is None:
            self.title_left_at = now
        # Boutons du menu partis (score ~0,2 contre 0,63 a 0,85 menu en place).
        menu_gone = vision.title_menu_score(img) < 0.4
        pressed = now - self.title_left_at <= 0.15 and menu_gone
        # Fondu au noir : le menu doit aussi etre parti. A l'arrivee du menu, la 1re image
        # avec NEW GAME surligne garde un reste du flash blanc du titre (~40 % plus
        # claire) : curseur descendu sur LOAD juste apres = faux fondu sinon (video du 20/10).
        if pressed or (bright < self.title_armed * 0.7 and menu_gone):
            self.title_armed = None
            self._new_run(now, "NEW GAME")
        elif now - self.title_left_at > FADE_WINDOW:
            self.title_armed = None

    def _new_run(self, now, why):
        self.last_new_run = now
        self.reset_run()
        if self.deck is not None:
            self.deck.reset()             # nouveau deck de depart
        self.on_event("new_run", _("Nouvelle partie ({why})", why=why))

    def _new_duel_hud(self, img):
        """HUD revenu apres une longue absence : nouveau duel, ou suite du meme (une suite
        de combats peut cacher le HUD plus de 8 s, verifie sur un stream) ? Le meme duel
        continue seulement si son resultat est inconnu et que les LP lus ne sont pas ceux
        d'un debut de duel (8000 / 8000)."""
        if self.decided:
            return True
        com, you = self.digits.read(img, "com_lp"), self.digits.read(img, "you_lp")
        if com is None and you is None:
            return True
        return com == 8000 and you == 8000

    def _restarted(self, img):
        """HUD revenu apres une courte absence, alors que le duel est deja gagne ou perdu :
        LP du perdant de nouveau au-dessus de 0, c'est un nouveau duel (au debut, les LP
        montent jusqu'a 8000)."""
        # Free Duel seulement : en campagne, le dialogue separe deux duels (et ce test, fragile,
        # pourrait couper un duel a tort).
        if not self.free_duel or self.decided not in ("win", "loss"):
            return False
        loser = "com_lp" if self.decided == "win" else "you_lp"
        lp = self.digits.read(img, loser)
        return lp is not None and lp > 0

    def _hud_frame(self, img, now):
        if self.in_duel and now - self.hud_last_seen > DUEL_GONE_SECONDS and self._new_duel_hud(img):
            # Duel en attente de son resultat, mais un nouveau duel commence (sauvegarde
            # rechargee, reset) : on ferme l'ancien.
            self._end_duel(self.decided, now)
            self.hud_frames = 0
        elif self.in_duel and now - self.hud_last_seen > RESTART_GAP and self._restarted(img):
            self._end_duel(self.decided, now)
            self.hud_frames = 0
        self.hud_last_seen = now
        self.hud_frames += 1
        if not self.in_duel:
            if self.hud_frames < HUD_ON_FRAMES:
                return
            self._start_duel(img, now)
        active = vision.active_player(img)
        solid = vision.hud_solid(img)
        values = {k: self.digits.read(img, k) for k in vision.HUD_CELLS}
        if active and self.active and active != self.active:
            # Au changement de joueur, les LP et le paquet de celui qui finit son
            # tour ne bougent pas (le nouveau joueur, lui, pioche) : on apprend
            # leur nouvelle apparence (panneau allume/eteint) a partir des
            # valeurs lues sur l'image precedente.
            drawing = f"{active}_deck"
            known = {k: v for k, v in self.prev_values.items()
                     if v is not None and values[k] is None and k != drawing}
            # Seulement entre deux images de HUD net : une image en fondu, mal lue,
            # ferait apprendre de faux chiffres.
            if known and solid and self.prev_solid and self.digits.bootstrap(img, known):
                values = {k: self.digits.read(img, k) for k in vision.HUD_CELLS}
            # Le jeu compte les tours termines : verifie sur la video (3 tours
            # affiches pour un duel gagne pendant ton 4e tour).
            if active == "com":
                self.stats["turns"] += 1
        if active:
            self.active = active
        prev, self.prev_values = self.prev_values, values
        self.prev_solid = solid
        for k, v in values.items():
            if v is None:
                continue
            old = self.hud[k]
            # Un paquet ne fait que diminuer, de 5 cartes au plus a la fois :
            # sinon c'est un chiffre des dizaines manque ("2" au lieu de "28").
            if k.endswith("deck") and old is not None and not (old - 5 <= v <= old):
                continue
            # LP : meme valeur sur deux images de suite. Une lecture isolee (image de passage
            # au combat) restait affichee tout le combat, sans HUD pour la corriger : rang qui
            # clignotait A-POW / B-POW (LP lus 8000 au lieu de 6000, video du 02/12).
            if k.endswith("lp") and prev.get(k) != v:
                continue
            self.hud[k] = v
        if self.def_win_pending:
            self._check_def_win(now)
        if self.hud["you_deck"] is not None:
            self.stats["cards"] = 40 - self.hud["you_deck"]
        if self.hud["you_lp"] is not None:
            self.stats["lp"] = self.hud["you_lp"]
        if not self.decided:
            # Deux images de suite : une lecture isolee a 0 en plein duel ferait croire le
            # duel fini (et le retour du HUD a un nouveau duel).
            if values["com_lp"] == 0 and prev.get("com_lp") == 0:
                self.decided = "win"
            elif values["you_lp"] == 0 and prev.get("you_lp") == 0:
                self.decided = "loss"

    def _start_duel(self, img, now):
        self.reset_duel()
        self.in_duel = True
        self.hud_frames = HUD_ON_FRAMES
        self.hud_last_seen = now
        self.free_duel = self.free_pending
        self.free_pending = False
        self.stars_estimated = 0          # resultats d'un nouveau duel : plus de correction
        self.duel_started_at = now
        self.opponent = self.next_opponent
        if not self.free_duel and self.portrait and now - self.portrait[1] < PORTRAIT_VALID:
            self.opponent = self.portrait[0]
        self.opponent = opponents.display_name(self.opponent)
        if self.opponent in FREE_ONLY and not self.free_duel:
            # Duel Master K n'existe qu'en Free Duel (ecran Free Duel manque) : sinon chaque
            # victoire contre lui splittait comme une victoire de campagne.
            self.free_duel = True
        self.next_opponent = ""
        self.portrait = None
        self.active = vision.active_player(img)
        mode = "Free Duel" if self.free_duel else _("Campagne")
        who = _(" contre {name}", name=self.opponent) if self.opponent else ""
        goal = _(" - objectif {rank}", rank=self.target) if self.target else ""
        self.on_event("duel_start", _("Debut de duel ({mode}){who}{goal}", mode=mode, who=who, goal=goal))

    def _end_duel(self, result, now):
        if not self.in_duel:
            return
        if result is None and self.hud["com_deck"] == 0:
            result = "win"
        if result is None and self.hud["you_deck"] == 0:
            result = "loss"
        if self.battle:
            self._resolve_battle()
        if self.def_win_pending:
            self._check_def_win(now)
            self.def_win_pending = None
        if self.reveal_watch:
            self._watch_timeout()
        self._resolve_sounds(now, flush=True)
        s = self.rank_stats()
        total = fmlogic.score(s)
        summary = _("rang estime {band} ({score})", band=fmlogic.band(total), score=total)
        free = self.free_duel
        self.in_duel = False
        self.hud_frames = 0
        self.duel_ended_at = now
        who = _(" contre {name}", name=self.opponent) if self.opponent else ""
        self.history.append({"opponent": self.opponent or "?", "free": free,
                             "result": {"win": N_("Victoire"), "loss": N_("Defaite")}.get(result, "?"),
                             "rank": fmlogic.band(total), "score": max(0, min(99, total)),
                             "stats": s, "time": max(0.0, now - getattr(self, "duel_started_at", now))})
        if result == "win":
            self.wins += 1
            # Etoiles lues sur RESULTS OF DUEL ; s'il n'est pas lu, celles du rang estime.
            self.stars_pending = (STARS_BY_RANK.get(fmlogic.band(total)[:1], 0), now + STARS_WAIT)
            if (free and self.options.get("all_duelists") and self.opponent in ALL_DUELISTS_FREE
                    and self.opponent not in self.free_counted):
                # All Duelists : DMK et Heishin 1 se battent en Free Duel, 1re victoire = split.
                self.free_counted.add(self.opponent)
                self.on_event("info", _("Victoire en Free Duel{who} (All Duelists, compte) - {summary}",
                                        who=who, summary=summary))
                self.pending_split = (_("Split : victoire{who}", who=who), now + 10, SPLIT_WIN, self.opponent)
            elif free:
                self.free_wins += 1
                self.on_event("info", _("Victoire en Free Duel{who} - {summary}", who=who, summary=summary))
            else:
                self.on_event("info", _("Victoire{who} - {summary}", who=who, summary=summary))
                # Adversaire inconnu : debut du duel pas vu, peut-etre un Free Duel ; le split
                # attend de voir si l'ecran Free Duel revient (sans attendre RESULTS OF DUEL).
                wait = 10 if self.opponent else UNKNOWN_WIN_WAIT
                self.pending_split = (_("Split : victoire{who}", who=who), now + wait, SPLIT_WIN, self.opponent)
        elif result == "loss":
            # Seule la 1re defaite de campagne (Heishin 1) compte : une defaite en Free
            # Duel ne la decale pas, et les suivantes (mort puis rechargement) ne
            # splittent pas. Adversaire connu (portrait) : seule une defaite contre
            # Heishin compte (perdre contre Villager 2 avant ne splitte pas).
            heishin = not free and self.opponent in ("", "Heishin")
            if heishin:
                self.losses += 1
            self.on_event("info", _("Defaite{who}", who=who))
            if self.options["split_first_loss"] and self.losses == 1 and heishin:
                self.pending_split = (_("Split : premiere defaite (Heishin 1)"), now + 10,
                                      SPLIT_FIRST_LOSS, self.opponent)
        else:
            self.on_event("info", _("Duel interrompu (resultat illisible)"))

    def _fusion_equip(self, img, hud, now):
        """Fusion : flash blanc puis grande carte revelee. Equipement : halo
        violet-magenta, ou flash dore puis grande carte du monstre equipe dont
        l'ATK/DFD defile (verifie sur la video de run)."""
        if self.battle is not None:
            # Combat en cours : le flash blanc du coup, et une illustration rose ou violette
            # sous ce flash (Twin-headed Thunder Dragon), passaient pour une fusion et un
            # equipement (video d'Aifo0s du 22/11) ; la carte de gauche est alors a la
            # hauteur d'une revelation. Rien a compter avant le retour du HUD.
            self.reveal_watch = None
            self.equip_until = self.reveal_until = 0.0
            return
        if self.reveal_watch:
            t0, ref = self.reveal_watch
            cur = vision.reveal_card(img)
            verdict = vision.card_compare(ref, cur)
            if verdict in ("same", "turning"):
                self.reveal_same += 1         # carte toujours la, ATK fixe
            if verdict == "counting":
                # ATK/DFD qui defile sous les yeux : equipement certain, le son ne le contredit
                # pas (VOD avec la voix du streamer par-dessus : Megamorph entendu "fusion",
                # Heishin 2nd, VOD DuckStation du 03/12).
                self._count_reveal("equip", source="counting")
            elif now - t0 > REVEAL_WATCH:
                self._watch_timeout()
            elif verdict == "turning":
                # La carte finissait de pivoter quand elle a ete prise comme reference (Megamorph
                # juste apres une fusion, video d'Aifo0s du 24/11) : nouvelle reference.
                self.reveal_watch = (t0, cur)
            elif verdict == "other":
                self._watch_timeout()
        # Le flash d'une fusion/d'un equipement peut blanchir l'encadre FIELD (HUD
        # juge absent) : les panneaux COM/YOU suffisent alors, s'ils sont visibles.
        if not (hud or vision.hud_panels(img)) or self.active != "you":
            return
        # Magie revelee par une fusion (Dark Hole + Umi = Eternal Draught, Isis, VOD DuckStation
        # du 03/12) : la grande carte verte suit le flash blanc de la fusion, alors qu'une magie
        # activee s'affiche avant son flash. Le front est suivi meme quand il ne compte pas.
        after_fusion = bool(self.reveal_watch) or now <= self.reveal_until
        magic_shown = hud and vision.magic_card_shown(img)
        if self._edge("magic_card", magic_shown, now) and not after_fusion:
            self.stats["magic"] += 1
            self.on_event("stat", _("Magie pure +1"))
            self.magic_until = now + MAGIC_HOLD
        elif magic_shown and now <= self.magic_until:
            self.magic_until = now + MAGIC_HOLD
        if now <= self.magic_until:
            # Magie activee encore a l'ecran : l'illustration claire de la carte (eclairs de
            # Raigeki) fait un flash blanc, et la grande carte qui pivote passe pour une
            # revelation : ni fusion ni equipement (Shadi, VOD du 09/12 : equipement compte au son).
            self.reveal_watch = None
            self.reveal_until = self.equip_until = 0.0
            return
        flash = vision.white_flash(img) > 3000
        if flash:
            if now - self.last_flash > FLASH_GAP:
                self.flash_start = now          # debut de ce flash
            self.last_flash = now
        # Halo violet = equipement. Apres le flash blanc d'une fusion, du violet est
        # l'illustration de la carte revelee (Curse of Dragon..., 0,5 s apres le debut du
        # flash) : ignore. L'explosion magenta d'un equipement fait elle-meme son flash
        # blanc : halo et flash commencent ensemble.
        glow = (vision.equip_glow(img) > 4000 and not self.reveal_watch
                and (now - self.last_flash > 1.2 or now - self.flash_start <= GLOW_WITH_FLASH))
        if self._edge("equip_glow", glow, now):
            # Un equipement se termine par la grande carte du monstre equipe.
            self.reveal_until = 0.0
            self.equip_until = now + 2.5
        if self._edge("flash", flash, now) and now > self.equip_until:
            self.reveal_until = now + 2.5
        pending_equip = now <= self.equip_until
        slow, self.fe_prev = now - self.fe_prev > LOW_RATE, now
        if not pending_equip and now > self.reveal_until:
            # Capture lente (images espacees de plus de 0,1 s) : le flash blanc d'un equipement
            # ne depasse le seuil que 0,17 s et son halo 0,23 s (Megamorph, Mage Soldier, VOD
            # DuckStation du 03/12), ils passent entre deux images. Une grande carte qui apparait
            # alors sans flash vu est observee : equipement si son ATK defile, rien sinon.
            # A cadence normale, la carte est tenue pour deja la : une saccade isolee ne
            # declenche rien.
            up = self._edge("reveal_card", not slow or vision.reveal_card(img) is not None, now)
            if slow and up and not self.reveal_watch:
                self.reveal_watch = (now, vision.reveal_card(img))
                self.reveal_equip_only = True
                self.reveal_same = 0
            return
        card = vision.reveal_card(img)    # grande carte a la hauteur d une revelation (pas un combat)
        if card is None:
            return
        self.equip_until = self.reveal_until = 0.0
        if pending_equip:
            self._count_reveal("equip", source="glow")
        else:
            # Flash blanc : fusion, sauf si l'ATK de la carte se met a defiler.
            self.reveal_watch = (now, card)
            self.reveal_equip_only = False
            self.reveal_same = 0

    def _watch_timeout(self):
        """Grande carte observee sans ATK qui defile : fusion apres un flash, rien sinon."""
        if self.reveal_equip_only:
            self.reveal_watch = None
            self.reveal_equip_only = False
            return
        # Carte suivie a cadence normale, ATK fixe : un equipement l'aurait fait defiler (13 a 41,
        # seuil 8). Le son n'est pas consulte : sur les VOD DuckStation des 03/12 et 09/12, il
        # entendait un equipement sur 10 fusions sur 11 (combinaisons ratees juste avant, voix,
        # musique). Capture lente (peu d'images) : le son tranche toujours.
        self._count_reveal("fusion", source="watched" if self.reveal_same >= WATCH_SAME else "flash")

    def _count_reveal(self, kind, source="flash"):
        self.reveal_watch = None
        self.reveal_equip_only = False
        # Le son ecoute les CHAIN_GAP s d'avant : une action comptee juste avant (fusion en
        # chaine, equipement puis fusion) y met son propre bruitage, et un decalage de 0,3 s
        # suffit alors a faire entendre un equipement (video d'Aifo0s du 22/11) : l'image
        # decide seule.
        chained = self.last_now - self.last_reveal < CHAIN_GAP
        self.last_reveal = self.last_now
        # Le son tranche apres un flash (fusion ou equipement dore). Un equipement reconnu a
        # son halo violet est sur : le son ne le contredit pas.
        if source == "flash" and not chained and self.audio is not None and self.audio_clf is not None:
            # Le son tranche entre fusion et equipement : on attend d'avoir tout le bruitage.
            self.sound_pending.append((self.last_now, kind))
            return
        self._add_stat(kind)

    def _add_stat(self, kind, note=""):
        self.stats[kind] += 1
        self.on_event("stat", _(fmlogic.STAT_LABELS[kind]) + " +1" + note)

    def _resolve_sounds(self, now, flush=False):
        """Decide chaque fusion/equipement en attente des que le son autour est disponible
        (AFTER s apres la revelation). Son absent ou pas net : le choix de l'image reste."""
        import audio as au
        keep = []
        for t, kind in self.sound_pending:
            if not flush and now < t + au.AFTER + 0.05 and not now > t + 3.0:
                keep.append((t, kind))
                continue
            heard = None
            if self.audio.ready(t + au.AFTER):
                heard = self.audio_clf.decide(self.audio.window(t - au.BEFORE, t + au.AFTER))
            if heard and heard != kind:
                self._add_stat(heard, " " + _("(au son ; l'image disait {kind})",
                                              kind=_(fmlogic.STAT_LABELS[kind]).lower()))
            else:
                self._add_stat(kind)
        self.sound_pending = keep

    def _battle(self, img, hud):
        """Combat : deux grandes cartes (attaquant a gauche). La carte detruite
        brule et disparait ; on regarde qui reste a la fin."""
        if hud:
            if self.battle:
                self._resolve_battle()
            return
        sides = vision.battle_cards(img)
        if self.battle is None:
            if len(sides) == 2:
                self.battle = {"turn": self.active, "hist": [], "trap": False,
                               "right_def": vision.card_in_defense(img, "right"),
                               "com_lp": self.hud["com_lp"]}
            return
        if not self.battle["trap"] and vision.trap_card_right(img):
            # Carte de droite = piege : aucun monstre n'est detruit dans ce combat.
            self.battle["trap"] = True
            if self.battle["turn"] == "com":
                # Le COM attaque et c'est notre piege qui repond.
                self.stats["trap"] += 1
                self.on_event("stat", _("Piege declenche +1"))
            # A ton tour, c'est un piege du COM (Fake Trap...) : pas une attaque efficace.
        b = self.battle
        if sides:
            b["hist"].append(tuple(sorted(sides)))
            if len(sides) == 2:
                # Les deux cartes encore la : la droite n'etait que cachee (eclat, flash du
                # coup qui blanchit les deux cartes), rien n'est encore detruit.
                b["both"], b["right_gone"], b["left_flash"] = True, False, False
        # Defenseur detruit (les deux cartes vues, puis la gauche seule 2 fois de suite) :
        # si la carte de l'attaquant flashe a son tour, elle est detruite aussi (ATK egales).
        if b.get("both") and b["hist"][-2:] == [("left",), ("left",)]:
            b["right_gone"] = True
        if b.get("right_gone") and vision.card_flash(img, "left"):
            b["left_flash"] = True

    def _resolve_battle(self):
        b, self.battle = self.battle, None
        tail = b["hist"][-3:]
        if not tail or b["trap"]:
            return
        final = max(set(tail), key=tail.count)
        # Gauche seule a la fin, mais detruite juste apres la droite : les deux sont detruits.
        right_destroyed = final == ("left",) and not b.get("left_flash")
        if b["turn"] == "you" and right_destroyed and not b["right_def"]:
            self.stats["eff_atk"] += 1
            self.on_event("stat", _("Attaque efficace +1"))
        elif b["turn"] == "com" and b["right_def"] and not right_destroyed:
            # Defense plus forte que l'attaque : le COM perd la difference. A egalite (ATK = DEF),
            # aucun monstre detruit non plus, mais personne ne perd de LP : ce n'est pas une
            # victoire en defense. Confirmee quand les LP du COM baissent apres le combat.
            if b["com_lp"] is None:
                self._count_def_win()
            else:
                self.def_win_pending = (b["com_lp"], self.last_now + DEF_WIN_WAIT)

    def _count_def_win(self):
        self.def_win_pending = None
        self.stats["def_win"] += 1
        self.on_event("stat", _("Victoire en defense +1"))

    def _check_def_win(self, now):
        lp0, limit = self.def_win_pending
        lp = self.hud["com_lp"]
        if lp is not None and lp < lp0:
            self._count_def_win()
        elif now > limit:
            self.def_win_pending = None

    def _orientation(self, img, matches, now):
        """Pose d'une carte : ecran avec les fleches jaunes. Le dos de carte
        apparait aussi au debut de l'animation d'une pose face visible (et
        d'un piege pose) : seule compte la position de la carte a la sortie
        de l'ecran (dos vu dans les ORIENT_END_WINDOW dernieres secondes ;
        il clignote, d'ou une fenetre plutot que la derniere image). Une pose
        annulee (carte remise en main) ne zoome pas sur le terrain."""
        arrows = vision.orient_arrows(img) >= 0.65
        if arrows:
            if not self.orient_seen:
                self.orient_back_at = None
                self.orient_face_up_at = None
            self.orient_seen = True
            self.orient_last_at = now
            back = vision.card_back(img)
            if back >= 0.75:
                self.orient_back_at = now
                self.orient_face_up_at = None
            elif back < FACE_UP_BACK and self.orient_back_at is not None:
                # Retournee face visible apres le dos (le dos peut ne durer que 0,1 s si
                # le joueur appuie vite) : ce n'est plus une pose face cachee.
                self.orient_face_up_at = now
        elif self.orient_seen:
            self.orient_seen = False
            self.facedown_sure = (self.orient_back_at is not None and self.orient_face_up_at is None
                                  and self.orient_last_at - self.orient_back_at <= ORIENT_END_WINDOW)
            # Toute orientation validee est suivie : la fin de l'ecran d'orientation ne dure
            # que 0,1 s et peut tomber entre deux images (capture lente), alors que la carte
            # posee reste dans la main pendant tout le choix de la case (~1 s), de dos si elle
            # est posee face cachee : c'est elle qui decide.
            self.facedown_until = now + PLACE_CONFIRM
            self.facedown_hand = None
            self.facedown_hand_done = False
            self.facedown_taken = None
        # Orientation validee : la camera zoome sur le terrain pour choisir la case
        # (des l'image de sortie, a 4 img/s).
        if self.facedown_until:
            if now > self.facedown_until or arrows:
                self.facedown_until = 0.0
            elif vision.board_zoom(img):
                self.facedown_until = 0.0
                self.facedown_zoom = True
                self.facedown_hand = vision.hand_back(img)
                self.facedown_taken = None
                self.facedown_taken_last = vision.slot_taken(img)
        # Case choisie : la vue rapprochee se termine sur le terrain. Annulee (rond) :
        # l'ecran d'orientation revient juste apres, la carte n'est pas posee.
        if self.facedown_zoom:
            if arrows:
                self.facedown_zoom = False
                self.facedown_confirm_at = None
            elif vision.board_zoom(img):
                self.facedown_confirm_at = None
                if not self.facedown_hand_done:
                    self.facedown_hand = max(self.facedown_hand or 0.0, vision.hand_back(img))
                    # Case sous le curseur au moment de valider : la derniere vue avec la main.
                    # Deux images de suite identiques : l'image ou le terrain glisse sur la
                    # barre (validation) ressemble a du texte (ePSXe du 17/12, 57,53 s).
                    taken = vision.slot_taken(img)
                    if taken is not None and taken == getattr(self, "facedown_taken_last", None):
                        self.facedown_taken = taken
                    self.facedown_taken_last = taken
            elif self.facedown_confirm_at is None:
                # La main n'est lue que pendant la premiere vue rapprochee : l'animation d'une
                # magie activee puis une attaque peuvent faire revenir une vue proche du terrain,
                # sans la main (video du 02/12, 5871 s).
                self.facedown_hand_done = True
                self.facedown_confirm_at = now + PLACE_CANCEL
            elif now >= self.facedown_confirm_at:
                self.facedown_zoom = False
                self.facedown_confirm_at = None
                hand = self.facedown_hand
                # Dos net dans la main : face cachee ; face nette : face visible (la fin de
                # l'ecran d'orientation a pu tomber en plein demi-tour : High Mage Martis, VOD
                # du 03/12). Entre les deux : ce qu'a vu l'ecran d'orientation.
                if hand is not None and hand >= HAND_BACK:
                    down = True
                elif hand is not None and hand < HAND_FACE_UP:
                    down = False
                else:
                    down = self.facedown_sure
                if down and self.facedown_taken:
                    # Jouee sur une carte deja posee : elle arrive face visible (fusion ou
                    # remplacement), le jeu ne la compte pas comme pose face cachee.
                    down = False
                    self.on_event("info", _("Carte jouee sur une carte deja posee : pas une pose face cachee"))
                if down:
                    self.stats["facedown"] += 1
                    self.on_event("stat", _("Pose face cachee +1"))
