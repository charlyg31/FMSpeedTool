"""FM Speed Tool : autosplit LiveSplit, rang A-TEC et Final 6 par analyse d'image.
Tout est sur une seule page."""

import os

# Avant numpy / OpenCV : leurs calculs portent sur de petites images (640x512). Repartis sur
# tous les coeurs, ils coutent plus en coordination qu'ils ne font gagner (mesure : 18,6 ms de
# processeur par image avec 16 fils, 10,9 ms avec 2, meme temps reel) et chaque fil prend de
# la memoire.
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import concurrent.futures  # noqa: E402
import json  # noqa: E402
import queue  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import tkinter as tk  # noqa: E402
from tkinter import messagebox, ttk  # noqa: E402

import cv2  # noqa: E402

import capture
import catedit
import devices
import deckscreen
import extras
import f6calc
import f6window
import fmlogic
import i18n
import livesplit_bridge
import passwords
import routes
import viewers
import tracker
import vision
from i18n import N_, _
from livesplit import LiveSplitClient
from livesplit_one import LiveSplitOneServer

# Reglages : %APPDATA%\FMSpeedTool sous Windows, ~/.config/FMSpeedTool sous Linux.
APP_DIR = os.path.join(os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
                       or os.path.join(os.path.expanduser("~"), ".config"), "FMSpeedTool")
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
BUILTIN_DIR = os.path.join(BASE_DIR, "assets", "builtin")
ART_DIR = os.path.join(BASE_DIR, "assets", "cards")    # images des 722 cartes (NNN.png)
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
FPS_TARGET = 60
IDLE_PERIOD = 0.1           # pas d'image du jeu : une tentative toutes les 0,1 s
OPENCV_THREADS = 2          # au-dela, plus de processeur pour le meme temps (petites images)
cv2.setNumThreads(OPENCV_THREADS)
SOURCES = {"epsxe": "ePSXe", "duckstation": "DuckStation", "ps2": "PS2"}   # source du jeu -> nom affiche
RACE_RESET_GRACE = 60.0            # reset de LiveSplit aussi pres d'un NEW GAME vu : deck et etoiles gardes
VERSION = "1.43"                  # affichee dans le titre de la fenetre

# Fonctions qu'on peut couper (Parametres > Fonctions)
FEATURE_NAMES = {"splitter": N_("Splitter"), "f6_calc": N_("Calculs Final 6"), "history": N_("Historique des duels"),
                 "stars": N_("Etoiles")}

DEFAULT_CONFIG = {
    "host": "localhost", "port": 16834,
    "language": "",               # "" = langue de Windows (francais ou anglais)
    "source": "epsxe",            # "epsxe", "duckstation" (emulateurs) ou "ps2" (carte d'acquisition)
    "ps2_window": "",             # titre de la fenetre qui affiche la PS2 (projecteur OBS...)
                                  # ou "device:<nom>" : carte d'acquisition lue directement
    "ps2_audio": "",              # PS2 : id du peripherique d'enregistrement de la carte ("" : son
                                  # du programme de la fenetre)
    "ps2_framing": None,          # [dy, sy, dx, sx, complet] cadrage PS2 trouve (None : a chercher)
    "epsxe_framing": None,        # idem pour la fenetre ePSXe
    "use_audio": True,            # le son du jeu tranche entre fusion et equipement
    # "script" (FMSpeedTool.asl, Windows), "tcp" (serveur TCP de LiveSplit) ou "one"
    # (LiveSplit One, natif sous Linux : choix par defaut hors Windows)
    "livesplit_mode": "script" if sys.platform == "win32" else "one",
    "one_port": 16835,            # port du serveur WebSocket auquel LiveSplit One se connecte
    "options": {"split_first_loss": True, "auto_reset": True, "auto_start": True, "race": False, "split_farm_v2": False,
                "load_mode": "undo", "all_duelists": False},
    "deck_locked": False,         # deck verrouille (garde au prochain lancement, comme ses compteurs)
    "f6": {f: 0 for f in fmlogic.F6_FIELDS}, "dark_hole": False, "equips": [],
    # Modules affiches (petit ecran : n'afficher que le rang, par exemple)
    "modules": {"rank": True, "f6": True, "log": True},
    # Fonctions activees (Parametres > Fonctions) ; le deck tracker est "deck_auto".
    "features": {"splitter": True, "f6_calc": True, "history": True, "stars": True},
    "f6_window": False, "f6_window_geometry": None,   # fenetre Final 6 en images
    "f6_view": {},                # son apparence (clic droit dans la fenetre)
    # Categories perso du deck tracker (cases de la fenetre Final 6) :
    # [{"id": 1, "name": "Dragons", "cards": [4, 10], "icon": 4}]
    "deck_categories": [],        # ancienne config (avant les listes), reprise dans "deck_lists"
    "deck_lists": [],             # listes du deck tracker (any% n'y est pas : elle est fixe)
    "deck_list": 0,               # liste affichee dans la fenetre Final 6 (0 = any%)
    "check_updates": True,        # nouvelle version cherchee sur GitHub au lancement
    "best_duels": {},             # meilleur temps (s) de chaque duel de campagne gagne, par adversaire
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            saved = json.load(f)
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    except (OSError, ValueError):
        pass
    return cfg


class Worker(threading.Thread):
    """Capture + analyse en continu ; pilote LiveSplit."""

    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.cap = capture.WindowCapture()
        self.events = queue.Queue()
        self.lock = threading.Lock()
        self.window_ok = False
        self.fps = 0.0
        self.running = True
        self.ls_saved_index = None        # TCP : split en cours a la derniere sauvegarde
        self.hwnd = None                  # fenetre du jeu analysee
        self.ls_running = False           # TCP / LiveSplit One : timer lance a la derniere question
        self.ls_poll_at = 0.0

    def on_event(self, kind, msg):
        self.events.put((kind, msg))
        if kind == "framing":
            fr = self.app.tracker.framing
            self.app.cfg[self.app.framing_key] = fr.values() if fr.locked else None
            self.app._save_config()
        if kind not in ("split", "new_run", "save", "undo", "unsplit"):
            return
        if not self.app.feature("splitter"):
            return                        # splitter coupe (Parametres > Fonctions)
        opts = self.app.tracker.options
        if self.app.cfg["livesplit_mode"] == "script":
            # Le script FMSpeedTool.asl lit ces compteurs ; ses cases Start/Split/Reset decident.
            # Sauvegarde : il retient le split en cours ; chargement : il revient a ce split.
            bridge = self.app.bridge
            if bridge is None:
                return
            if kind == "split":
                bridge.split(*self.app.tracker.last_split)
            elif kind == "save":
                bridge.save()
            elif kind == "undo":
                bridge.load()
            elif kind == "unsplit":
                bridge.undo()
            else:
                # Les cases de FM Speed Tool comptent aussi en mode script (avant, seules les
                # cases Start/Reset du script decidaient : timer remis a zero en pleine race
                # alors que "Reset auto" etait decoche).
                if opts["auto_reset"] and not opts.get("race"):
                    bridge.reset()
                if opts["auto_start"] and not opts.get("race"):
                    bridge.start()
            return
        ls = self.app.livesplit_one if self.app.cfg["livesplit_mode"] == "one" else self.app.livesplit
        try:
            if kind == "split":
                ls.split()
            elif kind == "save":
                self.ls_saved_index = ls.split_index()
            elif kind == "unsplit":
                ls.unsplit()
            elif kind == "undo":
                idx = ls.split_index()
                if self.ls_saved_index is not None and idx is not None:
                    for _i in range(idx - self.ls_saved_index):
                        ls.unsplit()
            else:
                self.ls_saved_index = None
                if opts["auto_reset"] and not opts.get("race"):
                    ls.reset()
                if opts["auto_start"] and not opts.get("race"):
                    ls.start()
        except OSError:
            if self.app.cfg["livesplit_mode"] == "one":
                self.events.put(("error", _("LiveSplit One non connecte (Parametres > Connexion au serveur)")))
            else:
                self.events.put(("error", _("LiveSplit injoignable (serveur TCP demarre ?)")))

    def _timer_reset(self):
        """Le joueur vient de remettre le timer de LiveSplit a zero ?"""
        if self.app.cfg["livesplit_mode"] == "script":
            return self.app.bridge is not None and self.app.bridge.timer_was_reset()
        # TCP / LiveSplit One : on demande l'etat du timer, 1 fois/s, en mode race et hors duel.
        now = time.monotonic()
        if not self.app.tracker.options.get("race"):
            self.ls_running = False       # reset fait hors race : ne compte pas quand on coche la case
            return False
        if now < self.ls_poll_at or self.app.tracker.in_duel:
            return False
        self.ls_poll_at = now + 1.0
        ls = self.app.livesplit_one if self.app.cfg["livesplit_mode"] == "one" else self.app.livesplit
        phase = ls.timer_phase() if ls.connected else None
        if phase not in ("NotRunning", "Running", "Paused", "Ended"):
            return False
        was, self.ls_running = self.ls_running, phase != "NotRunning"
        return was and not self.ls_running

    def _follow_timer(self):
        """Mode race : deux courses d'affilee, le reset de LiveSplit fait a la main vaut nouvelle
        run (NEW GAME peut ne pas etre vu). Juste apres un NEW GAME vu, tout est deja a 0 et le
        joueur corrige seulement son timer."""
        tr = self.app.tracker
        if (self._timer_reset() and tr.options.get("race")
                and time.monotonic() - tr.last_new_run > RACE_RESET_GRACE):
            with self.lock:
                tr.manual_new_run(_("Mode race : LiveSplit remis a zero, etoiles, historique et deck aussi"))

    def _grab(self):
        """(image, fenetre) ; appele dans le fil de capture."""
        try:
            return self.cap.grab(), self.cap.hwnd
        except OSError:
            return None, self.cap.hwnd

    def run(self):
        # La capture de l'image suivante se fait pendant l'analyse de celle-ci (fil a part) :
        # la copie GDI (~30 ms quand DXGI est indisponible) ne s'ajoute plus a l'analyse.
        grabber = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="capture")
        pending = grabber.submit(self._grab)
        frames, t0 = 0, time.monotonic()
        while self.running:
            start = time.monotonic()
            frame, hwnd = pending.result()
            try:
                pending = grabber.submit(self._grab)
            except RuntimeError:
                return                    # fin du programme : le fil de capture est arrete

            self.window_ok = frame is not None
            self._follow_timer()
            if frame is not None and hwnd != self.hwnd:
                # Autre fenetre (emulateur relance...) : bandes noires recherchees de nouveau.
                self.hwnd = hwnd
                with self.lock:
                    self.app.tracker.area = vision.GameArea()
            if self.app.tracker.audio is not None and frame is not None:
                self.app.tracker.audio.follow(hwnd)   # son du programme du jeu
            if frame is not None:
                with self.lock:
                    self.app.tracker.process(frame)
                frames += 1
                if self.app.bridge is not None:
                    self.app.bridge.beat()
            else:
                # Jeu masque ou ferme : on ne garde pas un ecran PASSWORD perime.
                self.app.tracker.on_password_screen = False
            if time.monotonic() - t0 >= 1.0:
                self.fps = frames / (time.monotonic() - t0)
                frames, t0 = 0, time.monotonic()
            # Pas d'image (jeu ferme, masque, reduit) : inutile de tourner a 60 par seconde.
            period = 1.0 / FPS_TARGET if frame is not None else IDLE_PERIOD
            time.sleep(max(0.0, period - (time.monotonic() - start)))
        grabber.shutdown(wait=False)


class App:
    def __init__(self, root):
        self.root = root
        root.title(f"FM Speed Tool v{VERSION}")
        root.geometry("1440x975")
        root.minsize(320, 300)
        os.makedirs(APP_DIR, exist_ok=True)
        self.cfg = load_config()
        self.version = VERSION
        self.update_tag = self.update_zip = self.update_page = None
        self.check_window = None
        self._seen_game = False           # image du jeu deja vue : sa perte est signalee
        self._lost_since = None
        self._alert_shown = False
        i18n.set_language(self.cfg.get("language") or i18n.system_language())
        root.title(_("FM Speed Tool v{version} - Forbidden Memories (analyse d'image)", version=VERSION))
        try:
            self.bridge = livesplit_bridge.Bridge()
        except OSError:
            self.bridge = None            # memoire partagee indisponible : TCP seulement
        self.livesplit = LiveSplitClient(self.cfg["host"], int(self.cfg["port"]))
        self.livesplit_one = LiveSplitOneServer(int(self.cfg.get("one_port") or 16835))
        # Chiffres du HUD : un jeu par source (la sortie video d'une PS2 les rend un peu
        # differemment d'ePSXe ; ceux appris a la main vont dans le fichier de la source).
        ps2 = self.cfg.get("source") == "ps2"
        self.digits = vision.DigitReader(
            os.path.join(APP_DIR, "digits_ps2.json" if ps2 else "digits.json"),
            os.path.join(BASE_DIR, "assets", "digits_ps2_default.json" if ps2 else "digits_default.json"))
        self.builtin = vision.TemplateLibrary(BUILTIN_DIR)
        self.worker = None
        self.deck = deckscreen.DeckReader(os.path.join(BASE_DIR, "assets"))
        self.deck.locked = bool(self.cfg.get("deck_locked", False))
        self._deck_version = -1
        self.tracker = tracker.Tracker(self.digits, self.builtin, None,
                                       lambda k, m: self.worker.on_event(k, m), deck=self.deck)
        self.tracker.options.update(self.cfg["options"])
        # Route suivie : rang vise contre chaque adversaire (Any%, All Duelists, Custom...).
        routes.ensure(self.cfg)
        self.tracker.route = self.cfg["routes"].get(self.cfg["route"])
        # Etoiles de la run : gardees d'une session a l'autre (une nouvelle partie remet a 0).
        try:
            self.tracker.stars = max(0, int(self.cfg.get("stars", 0)))
        except (TypeError, ValueError):
            self.tracker.stars = 0
        self._stars_shown = None
        # Cadrage de l'image (ePSXe et PS2) : cale sur l'ecran titre ou du deck, garde d'une
        # session a l'autre. En attendant ces ecrans, calage en hauteur sur le panneau
        # LP/COM/YOU ou le menu titre, pour ePSXe aussi (fenetre avec bordures, logiciel
        # lance en pleine run).
        source = self.cfg.get("source", "epsxe")
        if source not in SOURCES:
            source = "epsxe"
        self.framing_key = f"{source}_framing"
        self.tracker.framing = vision.Framing.from_values(os.path.join(BASE_DIR, "assets", "hud_ref.png"),
                                                          self.cfg.get(self.framing_key), vertical=True)
        self.tracker.framing.manual = bool(self.cfg.get(self.framing_key + "_manual"))
        if self.tracker.framing.manual:
            self.tracker.framing.source = "manual"
        self._setup_audio()
        self.worker = Worker(self)
        self.worker.cap.set_source((self.cfg.get("ps2_window") or "?") if ps2 else None,
                                   emulator=source if not ps2 else "epsxe")

        page = self.page = ttk.Frame(root, padding=6)
        page.pack(fill="both", expand=True)
        # Fond de la fenetre = fond des panneaux : une zone qui apparait (fenetre agrandie)
        # n'est plus noire le temps que les panneaux s'y dessinent.
        root.configure(bg=ttk.Style(root).lookup("TFrame", "background") or "#f0f0f0")
        self._frame_background(root)
        page.columnconfigure(0, weight=2)
        page.columnconfigure(1, weight=2)
        page.columnconfigure(2, weight=3)
        page.rowconfigure(1, weight=1)
        page.rowconfigure(2, weight=0)   # options : compactes

        self._build_status(page)
        self.modules = {"rank": self._box(page, _("Duel en cours - rang"), 1, 0),
                        "f6": self._box(page, "Final 6", 1, 1),
                        "log": self._box(page, _("Historique des duels"), 1, 2)}
        self._build_rank(self.modules["rank"])
        self._build_f6(self.modules["f6"])
        self._build_log(self.modules["log"])
        self._build_settings()
        self._build_passwords()
        self._apply_modules(resize=False)
        if not all(self.cfg["modules"].get(k, True) for k in self.modules):
            # Modules masques (reglage garde) : fenetre resserree une fois les panneaux remplis.
            root.after(500, lambda: self._apply_modules(resize="startup"))

        self.worker.start()
        if self.cfg["livesplit_mode"] == "tcp":
            self._connect_livesplit(quiet=True)
        elif self.cfg["livesplit_mode"] == "one":
            self._start_one_server()
        root.protocol("WM_DELETE_WINDOW", self.close)
        if self.cfg.get("check_updates", True):
            extras.check_update(VERSION, lambda *a: root.after(0, self._update_found, *a))
        self._tick()

    COLUMN_WEIGHTS = {"rank": 2, "f6": 2, "log": 3}

    def _apply_modules(self, resize=True):
        """Affiche ou cache les modules choisis ; la fenetre se resserre sur ceux qui restent."""
        self._finish_resize()             # changement precedent pas fini : termine d'abord
        shown = {k: v.get() for k, v in self.module_vars.items()}
        if not any(shown[k] for k in self.COLUMN_WEIGHTS):
            shown["rank"] = True              # au moins un module
            self.module_vars["rank"].set(True)
            return                            # set() rappelle cette fonction
        self.cfg["modules"] = shown
        self._save_config()
        prev, self._modules_prev = getattr(self, "_modules_prev", None), dict(shown)
        if resize == "startup" or (resize and prev is None):
            # Lancement avec des modules masques : taille demandee par ceux qui restent.
            self._grid_modules(shown)
            self.root.update_idletasks()
            boxes = [self.modules[k] for k in self.COLUMN_WEIGHTS if shown[k]]
            w = sum(b.winfo_reqwidth() + 6 for b in boxes) + 12
            h = max(b.winfo_reqheight() for b in boxes) + 120
            self.root.geometry(f"{max(w, 320)}x{max(h, 300)}")
        elif resize and prev != shown:
            # Case cochee / decochee : nouvelle taille calculee avec les tailles demandees par les
            # panneaux (sans attendre leur nouvel affichage), puis panneaux et taille d'un coup. La hauteur
            # ne bouge pas ; la fenetre reste a sa place.
            boxes = [self.modules[k] for k in self.COLUMN_WEIGHTS if shown[k]]
            w = sum(b.winfo_reqwidth() + 6 for b in boxes) + 12
            h = self.root.winfo_height()
            w, h = max(w, 320), max(h, 300)
            # Reste a sa place, sauf si elle depasserait de l'ecran (Windows bloquerait alors
            # l'agrandissement) : elle remonte / se decale juste assez.
            x = max(0, min(self.root.winfo_x(), self.root.winfo_screenwidth() - w))
            y = max(0, min(self.root.winfo_y(), self.root.winfo_screenheight() - h - 48))
            if not self._resize_hidden(shown, w, h, x, y):
                self._grid_modules(shown)
                # Apres le placement des panneaux (sinon Tk remet l'ancienne taille), meme passage.
                self.root.after_idle(lambda: self.root.geometry(f"{w}x{h}+{x}+{y}"))
        else:
            self._grid_modules(shown)

    @staticmethod
    def _frame_background(root):
        """Couleur de fond de la fenetre-cadre de Windows (sans, une zone qui apparait quand
        la fenetre grandit est noire le temps que Tk la dessine) : gris des panneaux."""
        try:
            import ctypes
            root.update_idletasks()
            rgb = [v // 257 for v in root.winfo_rgb(root.cget("bg"))]
            brush = ctypes.windll.gdi32.CreateSolidBrush(rgb[0] | (rgb[1] << 8) | (rgb[2] << 16))
            user32 = ctypes.windll.user32
            user32.SetClassLongPtrW.restype = ctypes.c_void_p
            user32.SetClassLongPtrW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p)
            user32.SetClassLongPtrW(ctypes.c_void_p(int(root.wm_frame(), 16)), -10, brush)  # GCLP_HBRBACKGROUND
        except (AttributeError, OSError, ValueError, tk.TclError):
            pass

    def _resize_hidden(self, shown, w, h, x, y):
        """Panneaux et taille changes en etapes propres (sans panneaux tasses) : la fenetre
        change d'abord de taille quand elle grandit (les panneaux deja visibles prennent la
        place un instant), puis le panneau arrive deja a sa taille ; quand elle rapetisse, le
        panneau part d'abord, puis la fenetre se resserre. La zone qui apparait a la couleur
        des panneaux (fond de la fenetre), et non plus le noir de Windows."""
        grows = w > self.root.winfo_width() or h > self.root.winfo_height()
        if not grows:
            self._grid_modules(shown)
            self.root.update_idletasks()
            self.root.geometry(f"{w}x{h}+{x}+{y}")
            return True
        # Fenetre qui grandit : Windows applique la nouvelle taille un peu apres. On l'attend
        # par la boucle normale (0,1 s au plus) avant de placer le panneau. (Attendue sur place,
        # en laissant passer les evenements, un 2e clic sur une case s'executait au milieu et
        # laissait la fenetre a moitie changee.)
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self._pending_resize = {"shown": shown, "geo": (w, h, x, y), "tries": 0, "job": None}
        self._poll_resize()
        return True

    def _poll_resize(self):
        p = getattr(self, "_pending_resize", None)
        if not p:
            return
        w, h = p["geo"][:2]
        if (self.root.winfo_width() == w and self.root.winfo_height() == h) or p["tries"] >= 20:
            self._finish_resize()
        else:
            p["tries"] += 1
            p["job"] = self.root.after(5, self._poll_resize)

    def _finish_resize(self):
        """Place le panneau qui arrive (taille atteinte, ou nouveau clic sur une case)."""
        p, self._pending_resize = getattr(self, "_pending_resize", None), None
        if not p:
            return
        if p["job"] is not None:
            self.root.after_cancel(p["job"])
        w, h, x, y = p["geo"]
        self._grid_modules(p["shown"])
        self.root.update_idletasks()
        self.root.geometry(f"{w}x{h}+{x}+{y}")       # Tk garde cette taille

    def _grid_modules(self, shown):
        for col, (key, weight) in enumerate(self.COLUMN_WEIGHTS.items()):
            box = self.modules[key]
            if shown[key]:
                box.grid()
            else:
                box.grid_remove()
            self.page.columnconfigure(col, weight=weight if shown[key] else 0)

    @staticmethod
    def _box(parent, title, row, col, colspan=1):
        f = ttk.LabelFrame(parent, text=title, padding=6)
        f.grid(row=row, column=col, columnspan=colspan, sticky="nsew", padx=3, pady=3)
        return f

    # --- statut + LiveSplit + options ---------------------------------------------

    def _build_status(self, page):
        head = ttk.Frame(page)
        head.grid(row=0, column=0, columnspan=3, sticky="ew")
        top = ttk.Frame(head)
        top.pack(fill="x")
        # Image du jeu perdue en pleine run : bandeau rouge (rien n'est lu, pas de split).
        self.alert = tk.Label(head, text="", bg="#c0392b", fg="white", font=("Segoe UI", 11, "bold"),
                              anchor="w", padx=8, pady=3)
        # Nouvelle version sur GitHub.
        self.update_bar = ttk.Frame(head)
        self.update_text = tk.StringVar()
        ttk.Label(self.update_bar, textvariable=self.update_text, foreground="#1a5fb4",
                  font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 8))
        self.update_btn = ttk.Button(self.update_bar, text=_("Installer"), command=self._install_update)
        self.update_btn.pack(side="left")
        ttk.Button(self.update_bar, text=_("Voir les nouveautes"),
                   command=lambda: extras.open_page(self.update_page or extras.RELEASES_URL)).pack(side="left", padx=4)
        ttk.Button(self.update_bar, text=_("Plus tard"),
                   command=self.update_bar.pack_forget).pack(side="left")
        self.status = tk.StringVar()

        # Modules affiches : ligne a part, tout en bas (reste visible dans une fenetre etroite).
        shown = ttk.Frame(page)
        shown.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(2, 0))
        ttk.Label(shown, text=_("Afficher :")).pack(side="left")
        self.module_vars = {}
        # Fenetre Final 6 en images (a part) : affichee ou cachee, comme les panneaux.
        self.f6_window_var = tk.BooleanVar(value=False)
        for key, text in (("rank", _("Rang")), ("f6", "Final 6"), ("log", _("Historique")),
                          ("f6_window", _("Fenetre Final 6"))):
            if key == "f6_window":
                ttk.Checkbutton(shown, text=text, variable=self.f6_window_var).pack(side="left", padx=2)
                continue
            v = tk.BooleanVar(value=self.cfg["modules"].get(key, True))
            v.trace_add("write", lambda *_a: self._apply_modules())
            ttk.Checkbutton(shown, text=text, variable=v).pack(side="left", padx=2)
            self.module_vars[key] = v
        ttk.Button(shown, text=_("Rapport de bug..."), command=self._make_report).pack(side="right", padx=2)
        ttk.Button(shown, text=_("Parametres..."), command=self._open_settings).pack(side="right", padx=2)
        ttk.Button(shown, text=_("Verifier avant la run..."), command=self._open_check).pack(side="right", padx=2)
        ttk.Button(shown, text=_("Annuler le dernier split"), command=self._undo_split).pack(side="right", padx=2)
        ttk.Button(shown, text=_("Nouvelle run..."), command=self._manual_new_run).pack(side="right", padx=2)
        # Source du jeu (en haut a droite) : fenetre ePSXe, ou fenetre qui affiche la
        # PS2 (carte d'acquisition, projecteur OBS...).
        self.source = tk.StringVar(value=self.cfg.get("source", "epsxe"))
        self.ps2_window = tk.StringVar(value=self._ps2_label(self.cfg.get("ps2_window", "")))
        ttk.Button(top, text=_("Cadrage..."), command=self._open_framing).pack(side="right")
        self.ps2_recal = ttk.Button(top, text=_("Recaler"), command=self._recalibrate)
        self.ps2_recal.pack(side="right")
        if self.source.get() == "ps2":
            # Fenetre qui affiche la PS2 : choisie dans une liste avec apercu.
            ttk.Button(top, text=_("Choisir..."), command=self._pick_ps2_window).pack(side="right", padx=(2, 6))
            ttk.Label(top, textvariable=self.ps2_window, width=22, anchor="e").pack(side="right")
            ttk.Label(top, text=_("Fenetre :")).pack(side="right")
            if not self.cfg.get("ps2_window"):
                self.root.after(600, self._pick_ps2_window)   # rien de choisi : on le demande
        for value in ("ps2", "duckstation", "epsxe"):
            ttk.Radiobutton(top, text=SOURCES[value], value=value, variable=self.source,
                            command=self._set_source).pack(side="right", padx=(2, 12) if value == "ps2" else 2)
        ttk.Label(top, text=_("Jeu :")).pack(side="right")
        # La ligne d'etat prend la place restante (placee apres : le choix du jeu reste entier).
        ttk.Label(top, textvariable=self.status, font=("Segoe UI", 10)).pack(side="left")

    def _build_settings(self):
        """Fenetre Parametres (bouton en bas) : creee au lancement et cachee, pour que les reglages
        s'appliquent des le depart. Trois onglets, une option par ligne avec une phrase d'explication."""
        win = self.settings_win = tk.Toplevel(self.root)
        win.withdraw()
        win.title(_("Parametres") + " - FM Speed Tool")
        win.resizable(False, False)
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", win.withdraw)
        win.bind("<Escape>", lambda e: win.withdraw())
        nb = ttk.Notebook(win, padding=8)
        nb.pack(fill="both", expand=True)
        self.opt_vars = {}
        hint_font = ("Segoe UI", 9)

        def tab(title):
            f = ttk.Frame(nb, padding=(12, 8))
            nb.add(f, text=title)
            return f

        def section(parent, title, first=False):
            ttk.Label(parent, text=title, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0 if first else 12, 2))

        def hint(parent, text):
            ttk.Label(parent, text=text, foreground="#666", font=hint_font, wraplength=470,
                      justify="left").pack(anchor="w", padx=(24, 0), pady=(0, 4))

        def option(parent, key, text, why):
            v = tk.BooleanVar(value=self.tracker.options[key])
            v.trace_add("write", lambda *_a, k=key, var=v: self._set_option(k, var.get()))
            ttk.Checkbutton(parent, text=text, variable=v).pack(anchor="w")
            hint(parent, why)
            self.opt_vars[key] = v

        # --- Fonctions : chaque partie de l'outil peut etre coupee ---------------------------
        fn = tab(_("Fonctions"))
        section(fn, _("Fonctions de l'outil"), first=True)
        ttk.Checkbutton(fn, text=_("Deck tracker"), variable=self.deck_auto).pack(anchor="w")
        hint(fn, _("Lit le deck sur les ecrans DECK / CHEST et remplit les compteurs du Final 6."))
        ttk.Button(fn, text=_("Listes du deck tracker..."), command=self._open_categories).pack(
            anchor="w", padx=(20, 0), pady=(2, 0))
        hint(fn, _("Choisis ce que montre la fenetre Final 6 : any% (d'origine) ou tes propres listes de "
                   "categories et de cartes."))
        self.feature_vars = {}
        for key, text, why in (
                ("splitter", _("Splitter"),
                 _("Envoie depart, splits et reset a LiveSplit. Coupe : le timer se gere a la main.")),
                ("f6_calc", _("Calculs Final 6"),
                 _("Chances de victoire contre chaque boss (tableur d'Exarion). Coupe : le tableur n'est pas charge.")),
                ("history", _("Historique des duels"),
                 _("Rang, temps et ecart au record de chaque duel de la run.")),
                ("stars", _("Etoiles"),
                 _("Total d'etoiles (starchips) de la run, dans le panneau et la fenetre Final 6."))):
            v = tk.BooleanVar(value=self.feature(key))
            v.trace_add("write", lambda *_a, k=key, var=v: self._set_feature(k, var.get()))
            ttk.Checkbutton(fn, text=text, variable=v).pack(anchor="w")
            hint(fn, why)
            self.feature_vars[key] = v

        # --- Timer et splits --------------------------------------------------------------
        run = tab(_("Timer et splits"))
        section(run, _("Timer"), first=True)
        option(run, "auto_reset", _("Reset auto (NEW GAME)"),
               _("Remet LiveSplit a zero quand tu valides NEW GAME."))
        option(run, "auto_start", _("Demarrer le timer (NEW GAME)"),
               _("Lance le timer au meme moment."))
        option(run, "race", _("Mode race (ni reset ni depart auto)"),
               _("Pour une course : l'outil n'envoie plus ni reset ni depart, tu les fais toi-meme. "
                 "Remettre LiveSplit a zero remet aussi a 0 les etoiles, l'historique et le deck."))
        section(run, _("Splits"))
        option(run, "split_first_loss", _("Split 1re defaite (Heishin 1)"),
               _("Split sur la defaite forcee contre Heishin, en plus d'un split par victoire de campagne."))
        option(run, "split_farm_v2", _("Split fin de farm"),
               _("Split en quittant le Free Duel (retour au menu)."))
        option(run, "all_duelists", _("All Duelists (DMK + Heishin en Free Duel)"),
               _("La 1re victoire en Free Duel contre Duel Master K et contre Heishin splitte comme une victoire de campagne."))
        # Chargement d'une sauvegarde du jeu (LOAD) : les duels rejoues ne doivent pas splitter une 2e fois.
        section(run, _("LOAD d'une save"))
        hint_top = ttk.Label(run, text=_("Apres un LOAD, les duels deja faits depuis la save vont etre rejoues :"),
                             foreground="#666", font=hint_font)
        hint_top.pack(anchor="w", pady=(0, 2))
        self.load_mode = tk.StringVar(value=self.tracker.options.get("load_mode", "undo"))
        self.load_mode.trace_add("write", lambda *_a: self._set_option("load_mode", self.load_mode.get()))
        ttk.Radiobutton(run, text=_("1 : annuler les splits faits depuis la save (Undo)"),
                        value="undo", variable=self.load_mode).pack(anchor="w")
        ttk.Radiobutton(run, text=_("2 : ne pas compter les splits des duels rejoues"),
                        value="skip", variable=self.load_mode).pack(anchor="w")

        # --- LiveSplit --------------------------------------------------------------------
        ls = tab("LiveSplit")
        self.ls_mode = tk.StringVar(value=self.cfg["livesplit_mode"])
        self.ls_mode.trace_add("write", lambda *_a: self._set_ls_mode())
        self.host = tk.StringVar(value=self.cfg["host"])
        self.port = tk.StringVar(value=str(self.cfg["port"]))
        section(ls, _("Liaison avec LiveSplit"), first=True)
        ttk.Radiobutton(ls, text=_("Script FMSpeedTool.asl (recommande)"), value="script",
                        variable=self.ls_mode).pack(anchor="w")
        hint(ls, _("LiveSplit > Edit Layout > + > Control > Scriptable Auto Splitter, puis choisir FMSpeedTool.asl."))
        ttk.Radiobutton(ls, text="TCP", value="tcp", variable=self.ls_mode).pack(anchor="w")
        hint(ls, _("Solution de secours : clic droit dans LiveSplit > Control > Start TCP Server."))
        tcp = ttk.Frame(ls)
        tcp.pack(anchor="w", padx=(24, 0), pady=(0, 6))
        ttk.Label(tcp, text=_("Adresse :")).pack(side="left")
        self.tcp_widgets = [ttk.Entry(tcp, textvariable=self.host, width=12),
                            ttk.Entry(tcp, textvariable=self.port, width=6),
                            ttk.Button(tcp, text=_("Connecter LiveSplit"), command=self._connect_livesplit)]
        self.tcp_widgets[0].pack(side="left", padx=4)
        self.tcp_widgets[1].pack(side="left")
        self.tcp_widgets[2].pack(side="left", padx=6)
        ttk.Radiobutton(ls, text="LiveSplit One", value="one", variable=self.ls_mode).pack(anchor="w")
        hint(ls, _("Web ou bureau, aussi sur Linux et Mac : Parametres > Connexion au serveur (adresse ecrite dans le journal)."))
        section(ls, _("Essai"))
        ttk.Button(ls, text=_("Tester split"), command=lambda: self._ls_cmd("split")).pack(anchor="w")
        hint(ls, _("Envoie un split a LiveSplit pour verifier la liaison."))
        self._tcp_state()

        # --- General ----------------------------------------------------------------------
        gen = tab(_("General"))
        section(gen, _("Detection"), first=True)
        self.audio_var = tk.BooleanVar(value=self.cfg.get("use_audio", True))
        self.audio_var.trace_add("write", lambda *_a: self._set_audio())
        ttk.Checkbutton(gen, text=_("Son (fusion / equipement)"), variable=self.audio_var).pack(anchor="w")
        hint(gen, _("Le son du jeu tranche entre fusion et equipement. Seul le son de l'emulateur est ecoute."))
        section(gen, _("Logiciel"))
        self.update_var = tk.BooleanVar(value=self.cfg.get("check_updates", True))
        self.update_var.trace_add("write", lambda *_a: self._set_cfg("check_updates", self.update_var.get()))
        ttk.Checkbutton(gen, text=_("Chercher les mises a jour"), variable=self.update_var).pack(anchor="w")
        hint(gen, _("Au lancement, une barre propose la nouvelle version si elle existe."))
        # Langue : fichiers lang/<code>.json (voir i18n.py) ; change au redemarrage.
        self.langs = i18n.available()
        names = sorted(self.langs.values())
        self.lang_var = tk.StringVar(value=self.langs.get(i18n.current, i18n.current))
        lang = ttk.Frame(gen)
        lang.pack(anchor="w", pady=(6, 0))
        ttk.Label(lang, text="Langue / Language :").pack(side="left", padx=(0, 6))
        lang_box = ttk.Combobox(lang, textvariable=self.lang_var, values=names, state="readonly", width=14)
        lang_box.pack(side="left")
        lang_box.bind("<<ComboboxSelected>>", lambda e: self._set_language())
        hint(gen, _("Prise en compte au redemarrage."))
        section(gen, _("Aide"))
        ttk.Button(gen, text=_("Mots de passe utiles"),
                   command=lambda: self._set_pw_manual(True)).pack(anchor="w")

        ttk.Button(win, text=_("Fermer"), command=win.withdraw).pack(side="right", padx=8, pady=(0, 8))

    def feature(self, key):
        """Fonction activee (Parametres > Fonctions) ?"""
        return bool(self.cfg.get("features", {}).get(key, True))

    def _set_feature(self, key, on):
        self.cfg.setdefault("features", {})[key] = on
        self._save_config()
        self._log(_("{name} : {state}", name=_(FEATURE_NAMES.get(key, key)),
                    state=_("active") if on else _("coupe")))
        if key == "f6_calc":
            if not on:
                if isinstance(self.f6, f6calc.F6Process):
                    self.f6.close()
                self.f6, self._f6_result = None, None
                for v in self.f6_each.values():
                    v.set("-")
                self._update_f6_window()
            self._update_f6()
        self._show_features()

    def _show_features(self):
        """Panneaux des fonctions coupees caches (Historique, Etoiles)."""
        if not hasattr(self, "hist_box"):
            return
        for frame, key in ((self.stars_row, "stars"), (self.hist_box, "history")):
            if self.feature(key) and not frame.winfo_manager():
                kw = dict(fill="x", pady=(0, 4)) if key == "stars" else dict(fill="both", expand=True)
                first = self.hist_box if key == "stars" and self.hist_box.winfo_manager() else self.journal_label
                frame.pack(before=first, **kw)
            elif not self.feature(key) and frame.winfo_manager():
                frame.pack_forget()
        if self.f6_window is not None and self.f6_window.stars_enabled != self.feature("stars"):
            self.f6_window.stars_enabled = self.feature("stars")
            self.f6_window.build()

    def _tcp_state(self):
        """Adresse et bouton Connecter : utilisables seulement en mode TCP."""
        state = "normal" if self.ls_mode.get() == "tcp" else "disabled"
        for w in getattr(self, "tcp_widgets", ()):
            w.configure(state=state)

    def _open_settings(self):
        win = self.settings_win
        if win.state() == "withdrawn":
            # Pres du bouton : au centre de la fenetre principale.
            self.root.update_idletasks()
            win.update_idletasks()
            x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_reqwidth()) // 2
            y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_reqheight()) // 2
            win.geometry(f"+{max(0, x)}+{max(0, y)}")
            win.deiconify()
        win.lift()
        win.focus_set()

    def _setup_audio(self):
        """Le son du jeu (ePSXe seul) tranche entre fusion et equipement apres un flash."""
        self.tracker.audio = self.tracker.audio_clf = None
        if not self.cfg.get("use_audio", True) or sys.platform != "win32":
            return                        # capture du son d'un programme : Windows seulement
        try:
            import audio
            self.tracker.audio_clf = audio.Classifier(os.path.join(BASE_DIR, "assets", "audio_templates.npz"))
            # PS2 : son lu sur l'entree audio de la carte d'acquisition si elle est choisie.
            device = self.cfg.get("ps2_audio") if self.cfg.get("source") == "ps2" else None
            self.tracker.audio = audio.LiveSource(device)
        except Exception:
            self.tracker.audio = self.tracker.audio_clf = None

    def _set_audio(self):
        self.cfg["use_audio"] = self.audio_var.get()
        self._save_config()
        with self.worker.lock:
            if self.tracker.audio is not None and self.tracker.audio.capture is not None:
                self.tracker.audio.capture.stop.set()
            self._setup_audio()

    def _set_source(self):
        src = self.source.get()
        old = self.cfg.get("source", "epsxe")
        if src == old:
            return
        if src == "ps2":
            # PS2 : d'abord la fenetre qui affiche le jeu (sinon rien a capturer).
            def picked(title):
                self.cfg["ps2_window"] = title
                self._apply_source(src)
            viewers.WindowPicker(self, picked, on_cancel=lambda: self.source.set(old))
            return
        self._apply_source(src)

    def _apply_source(self, src):
        self.cfg["source"] = src
        self._save_config()
        if messagebox.askyesno("FM Speed Tool", _("Redemarrer maintenant pour changer de source ?")):
            self.restart()

    @staticmethod
    def _ps2_label(title):
        if devices.is_device(title):
            return _("Carte : {name}", name=devices.device_name(title))
        return title or _("(aucune)")

    def _pick_ps2_window(self):
        viewers.WindowPicker(self, self._set_ps2_window)

    def _set_ps2_window(self, title):
        self.cfg["ps2_window"] = title
        self.ps2_window.set(self._ps2_label(title))
        self._save_config()
        self.worker.cap.set_source(title or "?")
        if self.tracker.audio is not None:    # son : peut-etre l'entree audio de la carte
            with self.worker.lock:
                if self.tracker.audio.capture is not None:
                    self.tracker.audio.capture.stop.set()
                self._setup_audio()
        self._recalibrate()               # autre fenetre : bandes noires et cadrage a refaire
        self._log(_("Fenetre PS2 : {title}", title=title))

    def _open_framing(self):
        w = getattr(self, "framing_window", None)
        if w is not None and w.winfo_exists():
            w.lift()
            return
        viewers.FramingWindow(self)

    def _recalibrate(self):
        """Repart de zero : fenetre du jeu recherchee de nouveau (celle trouvee au lancement
        pouvait etre la mauvaise, ou recouverte), bandes noires et cadrage oublies ; le
        cadrage est refait des que l'ecran titre, le deck ou le panneau LP/COM/YOU s'affiche."""
        self.worker.cap.reset()
        fr = self.tracker.framing
        with self.worker.lock:
            self.tracker.area = vision.GameArea()
            if fr is None:
                return
            fr.reset()
            self.tracker.framing_next = 0.0
            self.tracker.deck_wait = None
        self.cfg[self.framing_key] = None
        self._save_config()
        self._log(_("Cadrage : recherche en cours (affiche l'ecran titre ou le deck)"))

    def _set_language(self):
        code = next((c for c, n in self.langs.items() if n == self.lang_var.get()), None)
        if not code or code == i18n.current:
            return
        self.cfg["language"] = code
        self._save_config()
        if messagebox.askyesno("FM Speed Tool", _("Redemarrer maintenant pour changer de langue ?")):
            self.restart()

    def restart(self):
        import subprocess
        args = [sys.executable] + ([] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])])
        # Le nouveau lancement attend la fin de celui-ci (port LiveSplit One, son, memoire
        # partagee encore pris sinon).
        args += ["--after", str(os.getpid())]
        env = dict(os.environ)
        # .exe en un seul fichier : sans cela, le nouveau lancement reprend le dossier
        # temporaire de celui-ci, efface a sa fermeture, et plante ensuite (fichiers et DLL
        # disparus) ; vu en passant de DuckStation a ePSXe.
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        for k in [k for k in env if k.startswith("_PYI") or k == "_MEIPASS2"]:
            del env[k]
        self.close()
        subprocess.Popen(args, close_fds=True, env=env)

    def _set_ls_mode(self):
        self.cfg["livesplit_mode"] = self.ls_mode.get()
        self._save_config()
        self._tcp_state()
        mode = self.cfg["livesplit_mode"]
        if mode == "one":
            self._start_one_server()
        else:
            self.livesplit_one.close()
        if mode == "tcp":
            self._connect_livesplit(quiet=True)
        if mode == "script":
            self._log(_("LiveSplit : script FMSpeedTool.asl"))
        elif mode == "tcp":
            self._log(_("LiveSplit : serveur TCP"))

    def _start_one_server(self):
        # LiveSplit One (web ou bureau) se connecte a ce serveur : Parametres > Connexion au serveur.
        if self.livesplit_one.listening:
            return
        try:
            self.livesplit_one.start_server()
            self._log(_("LiveSplit One : Parametres > Connexion au serveur > {url}", url=self.livesplit_one.url))
        except OSError:
            self._log(_("LiveSplit One : port {port} deja utilise", port=self.livesplit_one.port))

    def _set_cfg(self, key, value):
        self.cfg[key] = value
        self._save_config()

    # --- annulation, verification, rapport, mise a jour ------------------------------

    def _undo_split(self):
        with self.worker.lock:
            done = self.tracker.undo_last_split()
        if not done:
            self._log(_("Aucun split a annuler dans cette run"))
            return
        if self.cfg["livesplit_mode"] == "script" and self.bridge is not None and not self.bridge.script_alive():
            messagebox.showwarning("LiveSplit", _("Le split est annule dans FM Speed Tool, mais le script "
                                                  "FMSpeedTool.asl ne repond pas : LiveSplit ne l'annulera pas.\n\n"
                                                  "Remplacez le script de votre layout par le FMSpeedTool.asl de "
                                                  "cette version (il gere l'annulation)."))

    def _open_check(self):
        if self.check_window is not None:
            self.check_window.win.lift()
            return
        extras.CheckWindow(self)

    def _make_report(self):
        try:
            png = extras.framing_png(self, viewers.draw_zones)
            path = extras.make_report(self, APP_DIR, VERSION, png)
        except OSError as e:
            messagebox.showerror("FM Speed Tool", _("Rapport impossible : {err}", err=e))
            return
        self._log(_("Rapport cree : {path}", path=path))
        messagebox.showinfo("FM Speed Tool", _("Rapport cree :\n{path}\n\nEnvoyez ce fichier avec la "
                                               "description du probleme (GitHub, forum ou Discord).", path=path))
        extras.show_file(path)

    def _update_found(self, tag, zip_url, page):
        self.update_tag, self.update_zip, self.update_page = tag, zip_url, page
        self.update_text.set(_("Nouvelle version {tag} disponible", tag=tag))
        if not (extras.can_self_update() and zip_url):
            self.update_btn.configure(text=_("Telecharger"))
        self.update_bar.pack(fill="x", pady=(2, 0))
        self._log(_("Nouvelle version {tag} disponible", tag=tag))

    def _install_update(self):
        if not (extras.can_self_update() and self.update_zip):
            extras.open_page(self.update_page or extras.RELEASES_URL)
            return
        if not messagebox.askyesno("FM Speed Tool", _("Installer la version {tag} maintenant ?\n\nFM Speed Tool "
                                                      "redemarre ensuite. Le script FMSpeedTool.asl a cote de l'exe "
                                                      "est aussi mis a jour.", tag=self.update_tag)):
            return
        self.update_btn.configure(state="disabled")
        self.update_text.set(_("Telechargement de {tag}...", tag=self.update_tag))

        def progress(f):
            self.root.after(0, self.update_text.set,
                            _("Telechargement de {tag}... {pct} %", tag=self.update_tag, pct=int(f * 100)))

        def run():
            try:
                extras.install_update(self.update_zip, progress)
            except Exception as e:        # reseau, disque, antivirus : on le dit, rien ne change
                self.root.after(0, self._update_failed, str(e))
                return
            self.root.after(0, self._update_done)
        threading.Thread(target=run, daemon=True, name="update-install").start()

    def _update_failed(self, err):
        self.update_btn.configure(state="normal")
        self.update_text.set(_("Mise a jour impossible : {err}", err=err))
        self._log(_("Mise a jour impossible : {err}", err=err))

    def _update_done(self):
        self._log(_("Version {tag} installee, redemarrage", tag=self.update_tag))
        self.restart()

    def _check_image(self):
        """Bandeau rouge si l'image du jeu est perdue alors qu'elle etait lue (pleine run)."""
        w = self.worker
        hdr = w.cap.hdr
        if hdr != getattr(self, "_hdr_logged", False):
            self._hdr_logged = hdr
            self._log(_("HDR de Windows actif sur l'ecran du jeu : capture adaptee (un peu plus lente)")
                      if hdr else _("HDR de Windows coupe : capture normale"))
        ok = w.window_ok and not w.cap.covered
        if ok:
            self._seen_game, self._lost_since = True, None
        elif self._lost_since is None:
            self._lost_since = time.monotonic()
        # 2 s de tolerance : un changement d'ecran du jeu ne fait pas clignoter le bandeau.
        if ok or not self._seen_game or time.monotonic() - self._lost_since < 2.0:
            if self._alert_shown:
                self._alert_shown = False
                self.alert.pack_forget()
                self._log(_("Image du jeu retrouvee"))
            return
        if w.cap.covered:
            why = _("fenetre du jeu RECOUVERTE par une autre fenetre")
        elif getattr(w.cap, "device_error", None) == "occupe":
            why = _("carte d'acquisition deja utilisee par un autre programme (OBS ?)")
        elif getattr(w.cap, "device_error", None) == "obs":
            why = _("carte laissee a OBS : elle ne se partage pas (prends le projecteur OBS pour l'image)")
        elif getattr(w.cap, "device_error", None):
            why = _("carte d'acquisition introuvable")
        else:
            why = _("fenetre du jeu introuvable ou reduite")
        text = "\u26a0 " + _("Image du jeu perdue ({why}) : rien n'est lu, aucun split ne partira.", why=why)
        if self.alert.cget("text") != text:
            self.alert.configure(text=text)
        if not self._alert_shown:
            self._alert_shown = True
            self.alert.pack(fill="x", pady=(2, 0))
            self._log(_("Image du jeu perdue ({why})", why=why))

    def _set_option(self, key, value):
        self.tracker.options[key] = value
        self.cfg["options"][key] = value
        self._save_config()

    def _connect_livesplit(self, quiet=False):
        self.livesplit.close()
        self.livesplit.host = self.host.get().strip() or "localhost"
        try:
            self.livesplit.port = int(self.port.get())
        except ValueError:
            self.livesplit.port = 16834
        self.cfg["host"], self.cfg["port"] = self.livesplit.host, self.livesplit.port
        self._save_config()
        try:
            self.livesplit.connect()
            self._log(_("LiveSplit connecte"))
        except OSError:
            if not quiet:
                messagebox.showwarning("LiveSplit", _("Connexion impossible. Dans LiveSplit : "
                                                     "clic droit > Control > Start TCP Server."))

    def _ls_cmd(self, cmd):
        ls = self.livesplit_one if self.cfg["livesplit_mode"] == "one" else self.livesplit
        try:
            getattr(ls, cmd)()
            self._log(f"LiveSplit : {cmd}")
        except OSError:
            self._log(_("LiveSplit injoignable"))

    # --- journal ---------------------------------------------------------------------

    def _build_log(self, box):
        # Total d'etoiles (starchips) de la run : gagnees en fin de duel, achats deduits ;
        # lu directement sur l'ecran PASSWORD du jeu. + / - pour corriger a la main.
        stars = self.stars_row = ttk.Frame(box)
        stars.pack(fill="x", pady=(0, 4))
        self.stars_text = tk.StringVar(value="")
        ttk.Label(stars, textvariable=self.stars_text, font=("Segoe UI", 13, "bold")).pack(side="left")
        ttk.Button(stars, text=_("Remettre a 0"), command=self._reset_stars).pack(side="right", padx=(4, 0))
        ttk.Button(stars, text="+", width=2, command=lambda: self._adjust_stars(1)).pack(side="right")
        ttk.Button(stars, text="-", width=2, command=lambda: self._adjust_stars(-1)).pack(side="right")
        hist = self.hist_box = ttk.Frame(box)
        hist.pack(fill="both", expand=True)
        ttk.Label(hist, text=_("Rang de chaque duel de la run")).pack(anchor="w")
        cols = ("n", "adv", "mode", "res", "rang", "temps", "best")
        self.hist = ttk.Treeview(hist, columns=cols, show="headings", height=8)
        for c, title, w in zip(cols, ("#", _("Adversaire"), _("Mode"), _("Resultat"), _("Rang"), _("Temps"),
                                      _("Ecart")), (28, 95, 70, 62, 72, 44, 50)):
            self.hist.heading(c, text=title)
            self.hist.column(c, width=w, anchor="w")
        self.hist.pack(fill="both", expand=True)
        self._hist_shown = 0
        self.journal_label = ttk.Label(box, text=_("Journal"))
        self.journal_label.pack(anchor="w", pady=(4, 0))
        self.log = tk.Listbox(box, height=6)
        self.log.pack(fill="both", expand=True)
        self._show_features()

    def _adjust_stars(self, d):
        with self.worker.lock:
            self.tracker.stars = max(0, self.tracker.stars + d)

    def _reset_stars(self):
        with self.worker.lock:
            self.tracker.reset_stars()

    def _manual_new_run(self):
        """Remise a zero a la main (NEW GAME pas vu, deuxieme race...) ; LiveSplit n'est pas touche."""
        if not messagebox.askyesno("FM Speed Tool", _("Remettre a 0 les etoiles, l'historique et le deck ?\n\n"
                                                      "LiveSplit n'est pas touche.")):
            return
        with self.worker.lock:
            self.tracker.manual_new_run()

    def _refresh_stars(self):
        n = self.tracker.stars
        if n == self._stars_shown:
            return
        self._stars_shown = n
        self.stars_text.set("\u2605 " + _("Etoiles : {n}", n=n))
        self.cfg["stars"] = n
        self._save_config()
        if self.f6_window is not None:
            self.f6_window.set_stars(n)

    def _refresh_history(self):
        if not self.feature("history"):
            return                        # rattrape les duels manques quand on le remet
        h = self.tracker.history
        if len(h) < self._hist_shown:   # nouvelle run
            self.hist.delete(*self.hist.get_children())
            self._hist_shown = 0
        campaign = sum(1 for d in h[:self._hist_shown] if not d["free"])
        for i, d in enumerate(h[self._hist_shown:], start=self._hist_shown + 1):
            if not d["free"]:
                campaign += 1
            opp = d["opponent"] if d["opponent"] != "?" else _("Campagne {n}", n=campaign)
            t, vs = d.get("time"), ""
            if t is not None and d["result"] == "Victoire" and not d["free"] and d["opponent"] != "?":
                # Meilleur temps de ce duel (victoires de campagne, garde d'une run a l'autre).
                best = self.cfg["best_duels"].get(d["opponent"])
                if best is None or t < best:
                    vs = _("record") if best is None else "-" + _fmt_time(best - t)
                    self.cfg["best_duels"][d["opponent"]] = round(t, 1)
                    self._save_config()
                else:
                    vs = "+" + _fmt_time(t - best)
            self.hist.insert("", 0, values=(i, opp, "Free Duel" if d["free"] else _("Campagne"),
                                            _(d["result"]), f"{d['rank']} ({d['score']})",
                                            _fmt_time(t) if t is not None else "", vs))
        self._hist_shown = len(h)

    def _log(self, msg):
        self.log.insert(0, time.strftime("%H:%M:%S ") + msg)
        self.log.delete(300, "end")
        # Journal garde aussi dans %APPDATA%\FMSpeedTool\journal.log (pour un retour de bug).
        try:
            path = os.path.join(APP_DIR, "journal.log")
            if os.path.exists(path) and os.path.getsize(path) > 2_000_000:
                os.replace(path, path + ".old")
            with open(path, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
        except OSError:
            pass

    # --- rang ------------------------------------------------------------------------

    def _build_rank(self, box):
        top = ttk.Frame(box)
        top.pack(fill="x")
        self.rank_big = tk.StringVar()
        ttk.Label(top, textvariable=self.rank_big, font=("Segoe UI", 18, "bold")).pack(side="left")
        # Route et objectif sur leur propre ligne : a cote du rang, le libelle "Route" etait coupe.
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(2, 0))
        ttk.Label(row, text=_("Route")).pack(side="left")
        self.route_var = tk.StringVar(value=self.cfg["route"])
        self.route_box = ttk.Combobox(row, textvariable=self.route_var, width=16, state="readonly",
                                      values=list(self.cfg["routes"]))
        self.route_box.pack(side="left", padx=4)
        self.route_box.bind("<<ComboboxSelected>>", lambda _e: self._select_route(self.route_var.get()))
        ttk.Button(row, text="...", width=3, command=self._open_routes).pack(side="left")
        self.target = tk.StringVar(value="A-TEC")
        ttk.Combobox(row, textvariable=self.target, width=7, state="readonly",
                     values=[b[2] for b in fmlogic.BANDS]).pack(side="right")
        ttk.Label(row, text=_("Objectif")).pack(side="right", padx=4)
        self.duel_info = tk.StringVar()
        ttk.Label(box, textvariable=self.duel_info, foreground="#555").pack(anchor="w")

        grid = ttk.Frame(box)
        grid.pack(fill="x", pady=4)
        self.rank_rows = {}
        step = {"lp": 100}
        for r, stat in enumerate(fmlogic.RANK_TABLE):
            ttk.Label(grid, text=_(fmlogic.STAT_LABELS[stat])).grid(row=r, column=0, sticky="w")
            val, pts, nxt = tk.StringVar(), tk.StringVar(), tk.StringVar()
            ttk.Label(grid, textvariable=val, width=7, anchor="e").grid(row=r, column=1)
            d = step.get(stat, 1)
            ttk.Button(grid, text="-", width=2, command=lambda s=stat, d=d: self._adjust(s, -d)).grid(row=r, column=2)
            ttk.Button(grid, text="+", width=2, command=lambda s=stat, d=d: self._adjust(s, d)).grid(row=r, column=3)
            ttk.Label(grid, textvariable=pts, width=5, anchor="e").grid(row=r, column=4)
            ttk.Label(grid, textvariable=nxt, foreground="#777").grid(row=r, column=5, sticky="w", padx=6)
            self.rank_rows[stat] = (val, pts, nxt)
        self.advice = tk.StringVar()
        ttk.Label(box, textvariable=self.advice, justify="left", font=("Consolas", 9)).pack(anchor="w")

    # --- routes ----------------------------------------------------------------------

    def _select_route(self, name):
        """Suit cette route : son rang vise s'applique des le duel en cours."""
        if name not in self.cfg["routes"]:
            return
        self.cfg["route"] = name
        self.route_var.set(name)
        with self.worker.lock:
            self.tracker.route = self.cfg["routes"][name]
        self._last_duel_key = None          # objectif du duel en cours recalcule
        self._save_config()

    def _routes_changed(self):
        self.route_box.configure(values=list(self.cfg["routes"]))
        if self.cfg["route"] not in self.cfg["routes"]:
            routes.ensure(self.cfg)
        self._select_route(self.cfg["route"])

    def _open_routes(self):
        if getattr(self, "routes_window", None) is not None and self.routes_window.winfo_exists():
            self.routes_window.lift()
            return
        RoutesWindow(self)

    def _adjust(self, stat, d):
        with self.worker.lock:
            self.tracker.manual[stat] += d

    def _refresh_rank(self):
        tr = self.tracker
        s = tr.rank_stats()
        for stat, (val, pts, nxt) in self.rank_rows.items():
            m = tr.manual[stat]
            val.set(f"{s[stat]}" + ("*" if m else ""))
            # En soustraction depuis 101 : 0 au meilleur palier, puis des pertes.
            loss = fmlogic.stat_loss(stat, s[stat])
            pts.set(f"{loss:d}")
            n = fmlogic.next_threshold(stat, s[stat])
            if n:
                after = fmlogic.stat_loss(stat, n[0])
                # Palier suivant : ce qu'il fait perdre en plus, et la perte totale de la stat.
                nxt.set(_("a {value} : {step} ({total})", value=n[0], step=f"{after - loss:d}",
                          total=f"{after:d}"))
            else:
                nxt.set("")
        total = fmlogic.score(s)
        duel_key = (tr.in_duel, tr.opponent)
        if duel_key != getattr(self, "_last_duel_key", None):
            self._last_duel_key = duel_key
            if tr.in_duel and tr.target:
                self.target.set(tr.target)   # rang vise par la route contre cet adversaire
        target = self.target.get()
        lo, hi = fmlogic.band_range(target)
        shown = max(0, min(99, total))  # le jeu borne le score a 0..99
        self.rank_big.set(f"{fmlogic.band(total)}  {shown}" + ("  OK" if lo <= total <= hi else ""))
        if self.f6_window is not None:
            self.f6_window.set_rank(fmlogic.band(total), shown, lo <= total <= hi, tr.in_duel)
        mode = "Free Duel" if tr.free_duel else _("Campagne")
        opp = _(" contre {name}", name=tr.opponent) if tr.opponent else ""
        self.duel_info.set((_("Duel en cours") if tr.in_duel else _("Hors duel")) + f"{opp} - {mode}"
                           + "   " + _("(* = corrige a la main)"))
        self.advice.set(fmlogic.advice(s, target))

    # --- Final 6 -----------------------------------------------------------------------

    def _build_f6(self, box):
        self.deck_auto = tk.BooleanVar(value=self.cfg.get("deck_auto", True))
        self.deck_auto.trace_add("write", lambda *_a: self._set_deck_auto())
        ttk.Checkbutton(box, text=_("Deck lu automatiquement (ecrans DECK / CHEST)"),
                        variable=self.deck_auto).pack(anchor="w")
        self.deck_lock = tk.BooleanVar(value=self.deck.locked)
        ttk.Checkbutton(box, text=_("Verrouiller le deck (rien ne le change)"),
                        variable=self.deck_lock, command=self._set_deck_lock).pack(anchor="w")
        self.deck_info = tk.StringVar(value=_("Deck : pas encore vu"))
        info = ttk.Frame(box)
        info.pack(fill="x")
        # Oublie le deck lu : compteurs a 0, puis relus des que la liste du deck defile.
        ttk.Button(info, text=_("Relire le deck"), command=self._reset_deck).pack(side="right")
        ttk.Button(info, text=_("Listes..."), command=self._open_categories).pack(side="right", padx=(0, 4))
        ttk.Label(info, textvariable=self.deck_info, foreground="#555", wraplength=360,
                  justify="left").pack(side="left", anchor="w")
        grid = ttk.Frame(box)
        grid.pack(anchor="w")
        self.f6_vars = {}
        for i, field in enumerate(fmlogic.F6_FIELDS):
            v = tk.IntVar(value=int(self.cfg["f6"].get(field, 0)))
            label = fmlogic.F6_LABELS[field].split(" (")[0]
            col = (i // 9) * 2
            ttk.Label(grid, text=label).grid(row=i % 9, column=col, sticky="w")
            ttk.Spinbox(grid, from_=0, to=40, width=3, textvariable=v).grid(row=i % 9, column=col + 1, padx=(2, 8))
            self.f6_vars[field] = v
        self.dark_hole = tk.BooleanVar(value=self.cfg["dark_hole"])
        ttk.Checkbutton(box, text=_("Dark Hole (au lieu de Raigeki)"), variable=self.dark_hole).pack(anchor="w")
        # Equipements : un compteur par type (plusieurs exemplaires possibles). Le
        # tableur n'a que 6 cases : au-dela, les 6 meilleurs sont gardes.
        eq = ttk.Frame(box)
        eq.pack(anchor="w")
        ttk.Label(eq, text=_("Equipements (Megamorph a part) :")).grid(row=0, column=0, columnspan=6, sticky="w")
        saved = [e for e in self.cfg.get("equips", []) if e != "N/A"]
        self.equip_vars = {}
        for i, name in enumerate(n for n in fmlogic.F6_EQUIPS if n != "N/A"):
            v = tk.IntVar(value=saved.count(name))
            ttk.Label(eq, text=name).grid(row=1 + i // 3, column=(i % 3) * 2, sticky="w")
            ttk.Spinbox(eq, from_=0, to=3, width=2, textvariable=v).grid(
                row=1 + i // 3, column=(i % 3) * 2 + 1, padx=(2, 8))
            self.equip_vars[name] = v
        self.equip_note = tk.StringVar()
        ttk.Label(eq, textvariable=self.equip_note, foreground="#777").grid(row=3, column=0, columnspan=6, sticky="w")

        res = ttk.Frame(box)
        res.pack(fill="x", pady=(2, 4), before=grid)   # resultat en haut du panneau
        self.f6_total = tk.StringVar(value=_("Chargement du tableur d'Exarion..."))
        ttk.Label(res, textvariable=self.f6_total, font=("Segoe UI", 13, "bold")).grid(
            row=0, column=0, columnspan=6, sticky="w")
        self.f6_each = {}
        for i, name in enumerate(f6calc.DUELISTS):
            ttk.Label(res, text=name).grid(row=1 + i // 3, column=(i % 3) * 2, sticky="w")
            v = tk.StringVar(value="-")
            ttk.Label(res, textvariable=v, width=7).grid(row=1 + i // 3, column=(i % 3) * 2 + 1, sticky="w")
            self.f6_each[name] = v
        links = ttk.Frame(box)
        links.pack(fill="x", pady=4)
        self.f6_window_text = tk.StringVar(value=_("Afficher la fenetre Final 6"))
        ttk.Button(links, textvariable=self.f6_window_text,
                   command=lambda: self.f6_window_var.set(not self.f6_window_var.get())).pack(
            side="left", fill="x", expand=True)
        self.deck_only_text = tk.StringVar()
        ttk.Button(links, textvariable=self.deck_only_text, command=self._toggle_deck_only).pack(
            side="left", padx=(4, 0))
        # Ce que montre la fenetre Final 6 : chances contre les boss, etoiles, rang du duel ;
        # "Deck seul" les cache d'un coup (ne reste que le deck).
        self.f6_window = None
        shows = ttk.Frame(box)
        shows.pack(fill="x")
        ttk.Label(shows, text=_("Fenetre :")).pack(side="left")
        self.f6_show_vars = {}
        for key, text in (("show_bosses", _("Chances Final 6")), ("show_stars", _("Etoiles")),
                          ("show_rank", _("Rang du duel"))):
            v = tk.BooleanVar(value=self._f6_view()[key])
            ttk.Checkbutton(shows, text=text, variable=v,
                            command=lambda k=key, var=v: self._set_f6_show({k: var.get()})).pack(side="left", padx=3)
            self.f6_show_vars[key] = v
        self._sync_f6_shows()
        self.f6_window = None
        self._f6_result = None
        self.f6_window_var.trace_add("write", lambda *_a: self._show_f6_window(self.f6_window_var.get()))
        if self.cfg.get("f6_window"):
            self.root.after(300, lambda: self.f6_window_var.set(True))

        for v in list(self.f6_vars.values()) + list(self.equip_vars.values()) + [self.dark_hole]:
            v.trace_add("write", lambda *_a: self._schedule_f6())
        # Tableur d'Exarion dans un processus a part : son chargement (~15 s) figeait
        # l'interface par a-coups. Sinon (processus impossible), dans un thread comme avant.
        # Calcul coupe (Parametres > Fonctions) : le tableur n'est pas charge.
        self.f6 = None
        if self.feature("f6_calc"):
            self._start_f6()
        self._f6_job = None

    def _start_f6(self):
        model = os.path.join(BASE_DIR, "assets", "f6_model.xlsx")
        try:
            self.f6 = f6calc.F6Process(model)
        except Exception:
            self.f6 = f6calc.F6Calculator(model)
            threading.Thread(target=self._load_f6, daemon=True).start()

    def _reset_deck(self):
        """Deck oublie (compteurs du Final 6 a 0) : relu en parcourant la liste du deck.
        Recoche aussi la lecture automatique."""
        with self.worker.lock:
            self.deck.reset()
        self.deck_auto.set(True)
        self._deck_version = -1
        self._log(_("Deck remis a 0 : parcours la liste du deck pour le relire"))

    def _set_deck_lock(self):
        """Verrouille : ni la lecture ni un LOAD ne changent le deck ; les compteurs restent
        modifiables a la main pour essayer un deck. Deverrouille : le deck lu revient."""
        on = self.deck_lock.get()
        with self.worker.lock:
            self.deck.set_locked(on)
        if not on:
            self._deck_version = -1       # essais a la main oublies : deck lu recopie
        self._log(_("Deck verrouille") if on
                  else _("Deck deverrouille : s'il a change dans le jeu, parcours sa liste une fois"))

    def _set_deck_auto(self):
        self.cfg["deck_auto"] = self.deck_auto.get()
        self._save_config()
        self._deck_version = -1

    def _refresh_deck(self):
        """Recopie le deck lu a l'ecran dans les compteurs du Final 6."""
        locked = self.deck.locked
        if locked != self.cfg.get("deck_locked", False):
            self.cfg["deck_locked"] = locked      # case cochee, ou nouvelle partie (deverrouille)
            self._save_config()
        if locked != self.deck_lock.get():
            self.deck_lock.set(locked)
        w = self.deck.watcher
        n, complete = w.summary()
        state = _("complet") if complete else _("pages utiles lues")
        self.deck_info.set(_("Deck : {n}/40 ({state})   Ajouts : {added}   Retraits : {removed}",
                             n=n, state=state, added=len(w.added), removed=len(w.removed))
                           + ("   " + _("VERROUILLE") if locked else ""))
        if not self.deck_auto.get() or self.deck.version == self._deck_version:
            return
        # Deck vide : au lancement (version 0), on garde les compteurs enregistres ; apres un
        # NEW GAME (deck remis a zero, version > 0), on les remet a 0.
        if n == 0 and self.deck.version == 0:
            return
        self._deck_version = self.deck.version
        self._push_categories()           # cases perso : meme une carte hors Final 6 compte
        counts, dark_hole, equips = self.deck.f6()
        for k, v in self.f6_vars.items():
            v.set(counts.get(k, 0))
        self.dark_hole.set(dark_hole)
        for name, v in self.equip_vars.items():
            v.set(equips.count(name))

    def _load_f6(self):
        self.f6.load()
        self.root.after(0, self._update_f6)

    def _schedule_f6(self):
        # Cartes affichees tout de suite dans la fenetre Final 6 ; seuls les % attendent le
        # calcul (avant, la carte ajoutee n'apparaissait qu'avec le resultat du tableur).
        self._update_f6_window()
        if self._f6_job:
            self.root.after_cancel(self._f6_job)
        self._f6_job = self.root.after(250, self._update_f6)

    def _f6_inputs(self):
        counts = {}
        for k, v in self.f6_vars.items():
            try:
                counts[k] = max(0, int(v.get()))
            except (tk.TclError, ValueError):
                counts[k] = 0
        equips = []
        for name, v in self.equip_vars.items():
            try:
                equips += [name] * max(0, int(v.get()))
            except (tk.TclError, ValueError):
                pass
        return counts, self.dark_hole.get(), equips

    def _update_f6(self):
        """Recalcule le % de victoire avec les formules du tableur d'Exarion."""
        self._f6_job = None
        counts, dark_hole, equips = self._f6_inputs()
        self.cfg["f6"], self.cfg["dark_hole"] = counts, dark_hole
        self.cfg["equips"] = equips
        kept = fmlogic.best_equips(equips)
        self.equip_note.set(_("{n} equipements : les 6 meilleurs comptent (limite du tableur)", n=len(equips))
                            if len(equips) > 6 else "")
        equips = kept
        self._save_config()
        if not self.feature("f6_calc"):
            self.f6_total.set(_("Calcul Final 6 coupe (Parametres > Fonctions)"))
            return
        if self.f6 is None:
            self._start_f6()              # recalcule quand le tableur est pret
            return
        if self.f6.error:
            self.f6_total.set(_("Tableur indisponible : utilise le site"))
            if not getattr(self, "_f6_error_logged", False):
                self._f6_error_logged = True
                self._log(_("Tableur Final 6 : {error}", error=self.f6.error))
                try:
                    with open(os.path.join(APP_DIR, "f6_error.txt"), "w", encoding="utf-8") as f:
                        f.write(getattr(self.f6, "traceback", self.f6.error))
                except OSError:
                    pass
            return
        if not self.f6.ready:
            return
        if isinstance(self.f6, f6calc.F6Process):
            self.f6.request(counts, dark_hole, equips)    # resultat lu par _poll_f6
            return
        try:
            r = self.f6.compute(counts, dark_hole, equips)
        except Exception as e:
            self.f6_total.set(_("Calcul impossible ({error})", error=e))
            return
        self._show_f6(r)

    def _poll_f6(self):
        """Messages du processus du tableur : pret (ou erreur), puis chaque resultat."""
        if not isinstance(self.f6, f6calc.F6Process):
            return
        for kind, value, error in self.f6.poll():
            if kind == "ready" and error and not getattr(self, "_f6_retried", False):
                # Echec au chargement (vu une fois : "No module named 'unicodedata'", non
                # reproduit ensuite) : un 2e essai dans un nouveau processus avant d'abandonner.
                self._f6_retried = True
                self._log(_("Tableur Final 6 : {error} - nouvel essai", error=error))
                self.f6.close()
                try:
                    self.f6 = f6calc.F6Process(os.path.join(BASE_DIR, "assets", "f6_model.xlsx"))
                except Exception:
                    pass
                return
            if kind == "ready":
                self._update_f6()
            elif error:
                self.f6_total.set(_("Calcul impossible ({error})", error=error))
            elif value:
                self._show_f6(value)

    def _show_f6(self, r):
        self.f6_total.set(f"Final 6 : {r['Final 6'] * 100:.1f} %")
        for name, v in self.f6_each.items():
            v.set(f"{r[name] * 100:.1f} %")
        self._f6_result = r
        self._update_f6_window()

    # --- categories perso du deck tracker -------------------------------------------------

    def _lists(self):
        """Listes du deck tracker de l'utilisateur ; les anciennes categories (v1.40) deviennent
        une liste "any% + categories", affichee pour garder le meme affichage."""
        if not hasattr(self, "_deck_lists"):
            self._deck_lists = catedit.clean_lists(self.cfg.get("deck_lists"))
            if not self._deck_lists and self.cfg.get("deck_categories"):
                self._deck_lists = catedit.migrate(self.cfg["deck_categories"])
                if self._deck_lists:
                    self.cfg["deck_list"] = self._deck_lists[0]["id"]
                self.cfg["deck_categories"] = []
                self._lists_changed(self.cfg["deck_list"])
        return self._deck_lists

    def _active_list(self):
        return catedit.find(self._lists(), self.cfg.get("deck_list", 0))

    def _list_spec(self):
        return catedit.spec(self._active_list(), self._lists())

    def _push_categories(self):
        if self.f6_window is not None:
            lst = self._active_list()
            deck = self.deck.watcher.cards() if self.deck_auto.get() else []
            self.f6_window.set_list(catedit.spec(lst, self._lists()), catedit.counts(lst, deck))

    def _lists_changed(self, active):
        """Liste modifiee ou autre liste choisie (fenetre des listes ou clic droit du Final 6)."""
        self.cfg["deck_lists"] = [dict(x, items=[dict(it) for it in x["items"]]) for x in self._lists()]
        self.cfg["deck_list"] = int(active)
        self._save_config()
        self._push_categories()

    def _choose_list(self, active):
        """Liste choisie au clic droit dans la fenetre Final 6 (la fenetre des listes suit)."""
        self._lists_changed(active)
        ed = getattr(self, "_cat_editor", None)
        if ed is not None and ed.win.winfo_exists():
            ed.lst = catedit.find(self._lists(), active)
            ed._show_list()

    def _open_categories(self):
        ed = getattr(self, "_cat_editor", None)
        if ed is not None and ed.win.winfo_exists():
            ed.win.deiconify()
            ed.win.lift()
            ed.win.focus_force()
            return
        self._cat_editor = catedit.CategoryEditor(self.root, self.deck.db.cards, self._lists(),
                                                  self.cfg.get("deck_list", 0), ART_DIR, self._lists_changed)

    def _update_f6_window(self):
        if self.f6_window is not None:
            counts, dark_hole, equips = self._f6_inputs()
            self.f6_window.update(counts, dark_hole, equips, self._f6_result)

    def _show_f6_window(self, show):
        """Affiche ou cache la fenetre Final 6 en images (boss, %, cartes du deck)."""
        self.f6_window_text.set(_("Cacher la fenetre Final 6") if show else _("Afficher la fenetre Final 6"))
        if show and self.f6_window is None:
            self.f6_window = f6window.F6Window(
                self.root, os.path.join(BASE_DIR, "assets", "f6"),
                on_dark_hole=lambda: self.dark_hole.set(not self.dark_hole.get()),
                on_close=self._f6_window_closed, geometry=self.cfg.get("f6_window_geometry"),
                view=self.cfg.get("f6_view"), on_view=self._f6_view_changed,
                stars_enabled=self.feature("stars"),
                deck_list=self._list_spec(), art_dir=ART_DIR, on_list=self._choose_list)
            self._push_categories()
            self.f6_window.set_stars(self.tracker.stars)
            self._update_f6_window()
        elif not show and self.f6_window is not None:
            self.f6_window.close()            # rappelle _f6_window_closed
            return
        self.cfg["f6_window"] = show
        self._save_config()

    def _f6_view_changed(self, view):
        self.cfg["f6_view"] = view
        self._save_config()
        self._sync_f6_shows()             # reglage change au clic droit dans la fenetre

    F6_SHOWS = ("show_bosses", "show_stars", "show_rank")

    def _f6_view(self):
        return self.f6_window.view if self.f6_window is not None else f6window.clean_view(self.cfg.get("f6_view"))

    def _set_f6_show(self, changes):
        """Cases montrees par la fenetre Final 6 (ouverte ou non : garde pour la prochaine fois)."""
        if self.f6_window is not None:
            for k, val in changes.items():
                self.f6_window.view[k] = val
            self.f6_window._changed()     # reconstruit puis enregistre (on_view)
        else:
            view = f6window.clean_view(self.cfg.get("f6_view"))
            view.update(changes)
            self.cfg["f6_view"] = view
            self._save_config()
        self._sync_f6_shows(changes)

    def _sync_f6_shows(self, view=None):
        view = {**self._f6_view(), **(view or {})}
        for k, var in self.f6_show_vars.items():
            if var.get() != view[k]:
                var.set(view[k])
        deck_only = not any(view[k] for k in self.F6_SHOWS)
        self.deck_only_text.set(_("Tout afficher") if deck_only else _("Deck seul"))

    def _toggle_deck_only(self):
        deck_only = not any(self._f6_view()[k] for k in self.F6_SHOWS)
        self._set_f6_show({k: deck_only for k in self.F6_SHOWS})

    def _f6_window_closed(self, geometry):
        """Fenetre fermee (croix ou bouton) : sa place est gardee pour la prochaine fois."""
        self.f6_window = None
        self.cfg["f6_window"], self.cfg["f6_window_geometry"] = False, geometry
        self._save_config()
        if self.f6_window_var.get():
            self.f6_window_var.set(False)

    # --- mots de passe (ecran PASSWORD du jeu) ----------------------------------------

    def _build_passwords(self):
        """Vue des codes des cartes utiles achetables. Elle remplace la page normale
        tant que l'ecran PASSWORD du jeu est affiche (ou a la demande)."""
        view = self.pw_view = ttk.Frame(self.root, padding=6)
        top = ttk.Frame(view)
        top.pack(fill="x")
        ttk.Label(top, text=_("Ecran PASSWORD : codes des cartes utiles"),
                  font=("Segoe UI", 16, "bold")).pack(side="left")
        self.pw_back = ttk.Button(top, text=_("Retour"), command=lambda: self._set_pw_manual(False))
        cols = ("carte", "code", "prix", "info")
        ttk.Style(self.root).configure("PW.Treeview", font=("Consolas", 12), rowheight=24)
        tree = ttk.Treeview(view, columns=cols, show="tree headings", style="PW.Treeview")
        tree.column("#0", width=230)
        tree.heading("#0", text=_("Categorie"))
        for c, title, w in zip(cols, (_("Carte"), _("Mot de passe"), _("Etoiles"), _("Info")), (380, 180, 100, 180)):
            tree.heading(c, text=title)
            tree.column(c, width=w, anchor="w")
        sections = {}
        for section, name, pw, cost, info in passwords.useful_passwords(self.deck.db):
            if section not in sections:
                sections[section] = tree.insert("", "end", text=_(section), open=True)
            tree.insert(sections[section], "end", values=(name, passwords.format_password(pw), cost, info))
        tree.pack(fill="both", expand=True, pady=6)
        ttk.Label(view, foreground="#777", text=_("Cette liste remplace la page tant que l'ecran "
                         "PASSWORD du jeu est affiche ; la page normale revient quand tu le quittes.")).pack(anchor="w")
        self._pw_manual = False
        self._pw_seen = -1e9
        self._pw_shown = False

    def _set_pw_manual(self, on):
        self._pw_manual = on

    def _refresh_passwords(self):
        now = time.monotonic()
        if self.tracker.on_password_screen:
            self._pw_seen = now
        show = self._pw_manual or now - self._pw_seen < 1.0
        if show == self._pw_shown:
            return
        self._pw_shown = show
        if show:
            self.page.pack_forget()
            self.pw_view.pack(fill="both", expand=True)
            if self._pw_manual:
                self.pw_back.pack(side="right")
        else:
            self.pw_back.pack_forget()
            self.pw_view.pack_forget()
            self.page.pack(fill="both", expand=True)

    # --- boucle UI --------------------------------------------------------------------

    def _tick(self):
        while not self.worker.events.empty():
            kind, msg = self.worker.events.get()
            if kind == "stars" and not self.feature("stars"):
                continue
            self._log(msg)
        tr = self.tracker
        hud = tr.hud
        if self.worker.cap.covered:
            win = _("RECOUVERTE par une autre fenetre (rien n'est lu)")
        elif getattr(self.worker.cap, "device_error", None) in ("occupe", "obs"):
            win = _("carte deja utilisee par un autre programme (OBS ?)")
        else:
            win = "OK" if self.worker.window_ok else _("introuvable")
        if self.cfg["livesplit_mode"] == "script":
            ls = _("script .asl") if self.bridge is not None else _("script indisponible (utilise TCP)")
        elif self.cfg["livesplit_mode"] == "one":
            if self.livesplit_one.connected:
                ls = _("LiveSplit One connecte")
            elif self.livesplit_one.listening:
                ls = _("LiveSplit One en attente ({url})", url=self.livesplit_one.url)
            else:
                ls = _("LiveSplit One : port {port} deja utilise", port=self.livesplit_one.port)
        else:
            ls = _("TCP connecte") if self.livesplit.connected else _("TCP deconnecte")
        def val(x):
            return "-" if x is None else x
        fr = self.tracker.framing
        src = SOURCES.get(self.cfg.get("source"), "ePSXe")
        if fr is not None and not fr.full:
            src += " " + _("(cadrage : ecran titre ou deck)")
        sound = self.sound_text()
        self.status.set(_("{source} : {win} ({fps} img/s)     LiveSplit : {ls}", source=src, win=win,
                          fps=f"{self.worker.fps:.0f}", ls=ls) + f"     {sound}\n"
                        + _("Tour : {turn}     LP  COM {com_lp} / YOU {you_lp}     Cartes  COM {com_deck} / YOU {you_deck}",
                            turn=tr.active or "-", com_lp=val(hud["com_lp"]), you_lp=val(hud["you_lp"]),
                            com_deck=val(hud["com_deck"]), you_deck=val(hud["you_deck"])))
        self._check_image()
        self._refresh_rank()
        self._refresh_history()
        self._refresh_stars()
        self._refresh_deck()
        self._refresh_passwords()
        self._poll_f6()
        self.root.after(200, self._tick)

    def sound_text(self):
        snd = {"OK": _("son OK"), "silence": _("pas de son du jeu"), "indisponible": _("son indisponible"),
               "en attente du jeu": _("son en attente")}
        return (snd.get(self.tracker.audio.status, self.tracker.audio.status)
                if self.tracker.audio is not None else _("son coupe"))

    def _save_config(self):
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, indent=1)
        except OSError:
            pass

    def close(self):
        if self.f6_window is not None:        # reste ouverte au prochain lancement, a sa place
            self.cfg["f6_window_geometry"] = self.f6_window.geometry()
            self._save_config()
        self.worker.running = False
        self.worker.join(timeout=1.0)     # plus d'analyse pendant la fermeture
        audio_src = self.tracker.audio
        if audio_src is not None and getattr(audio_src, "capture", None) is not None:
            audio_src.capture.stop.set()
        if isinstance(self.f6, f6calc.F6Process):
            self.f6.close()
        self.livesplit.close()
        self.livesplit_one.close()
        if self.bridge is not None:
            try:
                self.bridge.close()
            except (BufferError, OSError, ValueError):
                pass
        self.root.destroy()


class RoutesWindow:
    """Routes : rang vise contre chaque adversaire, en campagne et en Free Duel."""

    NONE = "-"

    def __init__(self, app):
        self.app = app
        self.cfg = app.cfg
        self.win = tk.Toplevel(app.root)
        app.routes_window = self.win
        self.win.title(_("Routes"))
        self.win.transient(app.root)

        top = ttk.Frame(self.win, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text=_("Route")).pack(side="left")
        self.name = tk.StringVar(value=self.cfg["route"])
        self.box = ttk.Combobox(top, textvariable=self.name, width=18, state="readonly")
        self.box.pack(side="left", padx=4)
        self.box.bind("<<ComboboxSelected>>", lambda _e: self._show())
        for text, cmd in ((_("Nouvelle"), self._new), (_("Dupliquer"), self._duplicate),
                          (_("Renommer"), self._rename), (_("Supprimer"), self._delete),
                          (_("Suivre cette route"), self._follow)):
            ttk.Button(top, text=text, command=cmd).pack(side="left", padx=2)

        ttk.Label(self.win, text=_("Rang vise contre chaque adversaire ({none} : pas d'objectif, "
                                   "celui choisi a la main reste).", none=self.NONE),
                  foreground="#555", padding=(6, 0)).pack(anchor="w")
        tools = ttk.Frame(self.win, padding=(6, 4))
        tools.pack(fill="x")
        self.fill_rank = tk.StringVar(value="A-TEC")
        ttk.Label(tools, text=_("Tout mettre a")).pack(side="left")
        ttk.Combobox(tools, textvariable=self.fill_rank, width=7, state="readonly",
                     values=[self.NONE] + routes.RANKS).pack(side="left", padx=4)
        ttk.Button(tools, text=_("en campagne"), command=lambda: self._fill("campaign")).pack(side="left", padx=2)
        ttk.Button(tools, text=_("en Free Duel"), command=lambda: self._fill("free")).pack(side="left", padx=2)

        # Grille des 39 adversaires, dans un cadre qui defile.
        outer = ttk.Frame(self.win)
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, highlightthickness=0, height=480)
        bar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        grid = ttk.Frame(canvas, padding=6)
        grid.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=grid, anchor="nw")
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(-e.delta // 120, "units")
                        if self.win.winfo_exists() and e.widget.winfo_toplevel() is self.win else None)

        ttk.Label(grid, text=_("Adversaire"), font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(grid, text=_("Campagne"), font=("Segoe UI", 9, "bold")).grid(row=0, column=1, padx=6)
        ttk.Label(grid, text="Free Duel", font=("Segoe UI", 9, "bold")).grid(row=0, column=2, padx=6)
        self.vars = {}
        for r, opp in enumerate(routes.OPPONENTS, start=1):
            ttk.Label(grid, text=opp).grid(row=r, column=0, sticky="w")
            for c, mode in enumerate(routes.MODES, start=1):
                v = tk.StringVar()
                cb = ttk.Combobox(grid, textvariable=v, width=7, state="readonly",
                                  values=[self.NONE] + routes.RANKS)
                cb.grid(row=r, column=c, padx=6, pady=1)
                cb.bind("<<ComboboxSelected>>", lambda _e, o=opp, m=mode, v=v: self._set(m, o, v.get()))
                self.vars[(mode, opp)] = v
        self._show()

    def _route(self):
        return self.cfg["routes"].get(self.name.get())

    def _show(self):
        self.box.configure(values=list(self.cfg["routes"]))
        if self.name.get() not in self.cfg["routes"]:
            self.name.set(self.cfg["route"])
        route = self._route() or {}
        for (mode, opp), v in self.vars.items():
            v.set(route.get(mode, {}).get(opp, self.NONE))

    def _set(self, mode, opp, rank):
        route = self._route()
        if route is None:
            return
        table = route.setdefault(mode, {})
        if rank == self.NONE:
            table.pop(opp, None)
        else:
            table[opp] = rank
        self.app._routes_changed()

    def _fill(self, mode):
        route = self._route()
        if route is None:
            return
        rank = self.fill_rank.get()
        route[mode] = {} if rank == self.NONE else {o: rank for o in routes.OPPONENTS}
        self._show()
        self.app._routes_changed()

    def _ask_name(self, title, initial=""):
        from tkinter import simpledialog
        name = simpledialog.askstring(title, _("Nom de la route :"), initialvalue=initial, parent=self.win)
        name = (name or "").strip()
        if not name:
            return None
        if name in self.cfg["routes"]:
            messagebox.showerror(title, _("Une route porte deja ce nom."), parent=self.win)
            return None
        return name

    def _new(self):
        name = self._ask_name(_("Nouvelle route"))
        if name:
            self.cfg["routes"][name] = {"campaign": {}, "free": {}}
            self.name.set(name)
            self._show()
            self.app._routes_changed()

    def _duplicate(self):
        route = self._route()
        name = route is not None and self._ask_name(_("Dupliquer"), self.name.get() + " 2")
        if name:
            self.cfg["routes"][name] = routes.copy(route)
            self.name.set(name)
            self._show()
            self.app._routes_changed()

    def _rename(self):
        old = self.name.get()
        name = old in self.cfg["routes"] and self._ask_name(_("Renommer"), old)
        if name:
            self.cfg["routes"] = {(name if k == old else k): v for k, v in self.cfg["routes"].items()}
            if self.cfg["route"] == old:
                self.cfg["route"] = name
            self.name.set(name)
            self._show()
            self.app._routes_changed()

    def _delete(self):
        old = self.name.get()
        if len(self.cfg["routes"]) <= 1 or old not in self.cfg["routes"]:
            return
        if not messagebox.askyesno(_("Supprimer"), _("Supprimer la route {name} ?", name=old), parent=self.win):
            return
        del self.cfg["routes"][old]
        if self.cfg["route"] == old:
            self.cfg["route"] = next(iter(self.cfg["routes"]))
        self.name.set(self.cfg["route"])
        self._show()
        self.app._routes_changed()

    def _follow(self):
        self.app._select_route(self.name.get())


def _fmt_time(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _crash_log():
    """Erreurs gardees dans %APPDATA%/FMSpeedTool/crash.log (le .exe n'a pas de console) :
    exceptions Python (interface, fils) et plantages du programme (faulthandler)."""
    import faulthandler
    import traceback
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        path = os.path.join(APP_DIR, "crash.log")
        if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
            os.replace(path, path + ".old")
        log = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        return
    log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} FM Speed Tool {VERSION} ===\n")
    faulthandler.enable(log)

    def write(kind, etype, value, tb):
        log.write(f"[{time.strftime('%H:%M:%S')}] {kind}\n" + "".join(traceback.format_exception(etype, value, tb)))

    sys.excepthook = lambda t, v, tb: write("erreur", t, v, tb)
    threading.excepthook = lambda a: write(f"erreur dans le fil {a.thread.name if a.thread else '?'}",
                                           a.exc_type, a.exc_value, a.exc_traceback)
    tk.Tk.report_callback_exception = lambda _self, t, v, tb: write("erreur de l'interface", t, v, tb)


def _wait_previous():
    """Relance (changement de source) : attend la fin du lancement precedent (5 s au plus)."""
    if "--after" not in sys.argv:
        return
    try:
        pid = int(sys.argv[sys.argv.index("--after") + 1])
        if sys.platform != "win32":
            end = time.monotonic() + 5.0
            while time.monotonic() < end:
                os.kill(pid, 0)           # OSError quand le processus est fini
                time.sleep(0.05)
            return
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)      # SYNCHRONIZE
        if h:
            ctypes.windll.kernel32.WaitForSingleObject(h, 5000)
            ctypes.windll.kernel32.CloseHandle(h)
    except (ValueError, IndexError, AttributeError, OSError):
        pass


def main():
    # Processus du tableur (F6Process) : dans le .exe, il relance l'exe, qui s'arrete ici.
    import multiprocessing
    multiprocessing.freeze_support()
    _crash_log()
    _wait_previous()
    # Une seule copie : deux copies ouvertes envoient chaque split deux fois a LiveSplit.
    if not extras.single_instance():
        return
    threading.Thread(target=extras.cleanup_old_exe, daemon=True).start()
    # .exe sans console : stdout/stderr valent None, ce qui casse la barre de
    # progression (tqdm) de la bibliotheque de formules.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    # Minuteur Windows a 1 ms : sans lui, time.sleep arrondit a ~15 ms et la
    # boucle ne tient pas 60 img/s.
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    app = App(root)
    if sys.platform != "win32":
        # Linux : arret par signal (kill, fermeture de session) = fermeture normale, sinon le
        # processus du tableur reste orphelin. La boucle de l'interface tourne toutes les
        # 200 ms : le signal est traite a ce moment-la.
        import signal
        signal.signal(signal.SIGTERM, lambda *_a: root.after(0, app.close))
        signal.signal(signal.SIGHUP, lambda *_a: root.after(0, app.close))
    root.mainloop()


if __name__ == "__main__":
    main()
