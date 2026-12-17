"""Outils autour de l'analyse :
- une seule copie de FM Speed Tool ouverte (deux copies font chaque split en double) ;
- rapport de bug : journal, erreurs, reglages et image du cadrage dans un zip ;
- mise a jour : nouvelle version cherchee sur GitHub, installee d'un clic (.exe Windows) ;
- fenetre de verification avant une run (jeu, cadrage, LiveSplit, son, version)."""

import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
import zipfile
from tkinter import messagebox, ttk

import cv2

from i18n import _

REPO = "charlyg31/FMSpeedTool"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
MUTEX_NAME = "FMSpeedTool_single_instance"
ERROR_ALREADY_EXISTS = 183


# --- une seule copie -------------------------------------------------------------------

_mutex = None


def _take_mutex():
    """True si aucune autre copie n'est ouverte (Windows ; ailleurs, toujours True)."""
    global _mutex
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
    except (ImportError, AttributeError):
        return True
    h = k32.CreateMutexW(None, False, MUTEX_NAME)
    if h and k32.GetLastError() == ERROR_ALREADY_EXISTS:
        k32.CloseHandle(h)
        return False
    _mutex = h                            # garde jusqu'a la fin du programme
    return True


def _kill_others():
    """Ferme les autres FMSpeedTool.exe (pas celui-ci ni son lanceur)."""
    me, parent = os.getpid(), os.getppid()
    subprocess.run(["taskkill", "/F", "/IM", "FMSpeedTool.exe", "/FI", f"PID ne {me}", "/FI", f"PID ne {parent}"],
                   capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def single_instance():
    """Au lancement : une autre copie ouverte ? On propose de la fermer (sinon on quitte).
    False : cette copie doit s'arreter."""
    if _take_mutex():
        return True
    if "--after" in sys.argv:
        # Relance (langue, source, mise a jour) : l'ancienne copie finit de se fermer.
        for _i in range(100):
            time.sleep(0.1)
            if _take_mutex():
                return True
    root = tk.Tk()
    root.withdraw()
    frozen = getattr(sys, "frozen", False)
    msg = _("FM Speed Tool est deja ouvert.\n\nDeux copies ouvertes envoient chaque split deux fois "
            "a LiveSplit.")
    if frozen:
        close = messagebox.askyesno("FM Speed Tool", msg + "\n\n" + _("Fermer l'autre copie et continuer ici ?\n"
                                                                     "(Non : on garde l'autre et celle-ci se ferme.)"),
                                    parent=root)
    else:
        close = False
        messagebox.showwarning("FM Speed Tool", msg, parent=root)
    root.destroy()
    if not close:
        return False
    _kill_others()
    for _i in range(50):                  # l'autre copie libere le verrou en se fermant
        if _take_mutex():
            return True
        time.sleep(0.1)
    return True


# --- rapport de bug ----------------------------------------------------------------------

def make_report(app, app_dir, version, framing_png):
    """Zip sur le Bureau (ou dans le dossier des reglages) ; renvoie son chemin."""
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    folder = desktop if os.path.isdir(desktop) else app_dir
    path = os.path.join(folder, time.strftime("FMSpeedTool_rapport_%Y%m%d_%H%M%S.zip"))
    w = app.worker
    tr = app.tracker
    fr = tr.framing
    info = [
        f"FM Speed Tool {version}",
        f"{platform.platform()} - Python {platform.python_version()}",
        f"source: {app.cfg.get('source')}  livesplit: {app.cfg.get('livesplit_mode')}",
        f"window: {'OK' if w.window_ok else 'not found'}  covered: {w.cap.covered}  fps: {w.fps:.1f}",
        f"capture: {getattr(w.cap, 'method', '?')}",
        f"framing: {fr.values() if fr is not None else None} source={getattr(fr, 'source', None)} "
        f"locked={getattr(fr, 'locked', None)}",
        f"audio: {tr.audio.status if tr.audio is not None else 'off'}",
        f"options: {json.dumps(tr.options)}",
        f"splits: {tr.split_log}",
    ]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("info.txt", "\n".join(info) + "\n")
        for name in ("journal.log", "journal.log.old", "crash.log", "crash.log.old", "config.json"):
            p = os.path.join(app_dir, name)
            if os.path.exists(p):
                z.write(p, name)
        z.writestr("history.json", json.dumps(tr.history, indent=1, default=str))
        if framing_png is not None:
            z.writestr("framing.png", framing_png)
    return path


def show_file(path):
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
    except OSError:
        pass


def framing_png(app, draw_zones):
    img = app.tracker.last_frame
    if img is None:
        return None
    ok, buf = cv2.imencode(".png", draw_zones(img, app.tracker.framing))
    return buf.tobytes() if ok else None


# --- mise a jour -------------------------------------------------------------------------

def _version_tuple(v):
    try:
        return tuple(int(x) for x in v.lstrip("vV").split("-")[0].split("."))
    except ValueError:
        return ()


def check_update(current, on_found):
    """Fil a part : on_found(tag, url du zip, page) si GitHub a une version plus recente."""
    def run():
        try:
            req = urllib.request.Request(API_LATEST, headers={"User-Agent": "FMSpeedTool",
                                                              "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.load(r)
        except (OSError, ValueError):
            return
        tag = data.get("tag_name", "")
        if _version_tuple(tag) <= _version_tuple(current):
            return
        zips = [a["browser_download_url"] for a in data.get("assets", [])
                if a.get("name", "").endswith(".zip") and "linux" not in a.get("name", "").lower()]
        page = data.get("html_url") or RELEASES_URL
        if sys.platform != "win32":
            # Linux : la version Linux (pre-version a part, publiee en meme temps).
            page = f"https://github.com/{REPO}/releases/tag/{tag}-linux"
        on_found(tag, zips[0] if zips else None, page)
    threading.Thread(target=run, daemon=True, name="update").start()


def can_self_update():
    return sys.platform == "win32" and getattr(sys, "frozen", False)


def install_update(zip_url, progress):
    """Telecharge le zip et remplace FMSpeedTool.exe (renomme en .old : un .exe lance ne
    peut pas etre efface mais peut etre renomme), le .asl et les langues a cote."""
    exe = sys.executable
    folder = os.path.dirname(exe)
    tmp = os.path.join(tempfile.gettempdir(), "FMSpeedTool_update.zip")
    req = urllib.request.Request(zip_url, headers={"User-Agent": "FMSpeedTool"})
    with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total:
                progress(done / total)
    with zipfile.ZipFile(tmp) as z:
        names = z.namelist()
        if "FMSpeedTool.exe" not in names:
            raise OSError("FMSpeedTool.exe missing in the update")
        new_exe = os.path.join(folder, "FMSpeedTool.new.exe")
        with z.open("FMSpeedTool.exe") as src, open(new_exe, "wb") as dst:
            while True:
                chunk = src.read(1 << 20)
                if not chunk:
                    break
                dst.write(chunk)
        for name in names:
            if name == "FMSpeedTool.exe" or name.endswith("/"):
                continue
            target = os.path.join(folder, *name.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            try:
                with z.open(name) as src, open(target, "wb") as dst:
                    dst.write(src.read())
            except OSError:
                pass                      # fichier ouvert ailleurs : on garde l'ancien
    old = os.path.join(folder, "FMSpeedTool.old.exe")
    if os.path.exists(old):
        os.remove(old)
    os.replace(exe, old)
    os.replace(new_exe, exe)
    try:
        os.remove(tmp)
    except OSError:
        pass


def cleanup_old_exe():
    """Apres une mise a jour : l'ancien .exe (renomme) n'est plus lance, on l'efface."""
    if not can_self_update():
        return
    old = os.path.join(os.path.dirname(sys.executable), "FMSpeedTool.old.exe")
    for _i in range(3):
        try:
            if os.path.exists(old):
                os.remove(old)
            return
        except OSError:
            time.sleep(1)


def open_page(url):
    webbrowser.open(url)


# --- verification avant une run ----------------------------------------------------------

OK, BAD, WAIT = "✔", "✖", "…"


class CheckWindow:
    """Tout en vert : on peut lancer la run."""

    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title(_("Verification avant la run"))
        self.win.resizable(False, False)
        self.rows = {}
        for key, title in (("window", _("Fenetre du jeu")), ("fps", _("Images analysees")),
                           ("framing", _("Cadrage")), ("livesplit", "LiveSplit"),
                           ("sound", _("Son du jeu")), ("instances", _("Une seule copie ouverte")),
                           ("update", _("Version"))):
            f = ttk.Frame(self.win, padding=(10, 3))
            f.pack(fill="x")
            mark = tk.Label(f, text=WAIT, width=2, font=("Segoe UI", 13, "bold"))
            mark.pack(side="left")
            ttk.Label(f, text=title, width=22, font=("Segoe UI", 10, "bold")).pack(side="left")
            detail = ttk.Label(f, text="", wraplength=420, foreground="#444")
            detail.pack(side="left", fill="x")
            self.rows[key] = (mark, detail)
        ttk.Button(self.win, text=_("Fermer"), command=self.close).pack(pady=8)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        app.check_window = self
        self._tick()

    def close(self):
        self.app.check_window = None
        self.win.destroy()

    def _set(self, key, state, text):
        mark, detail = self.rows[key]
        color = {OK: "#1a8a1a", BAD: "#c0392b", WAIT: "#b07d00"}[state]
        mark.configure(text=state, fg=color)
        detail.configure(text=text)

    def _tick(self):
        if not self.win.winfo_exists():
            return
        a = self.app
        w = a.worker
        if w.cap.covered:
            self._set("window", BAD, _("Recouverte par une autre fenetre : rien n'est lu."))
        elif w.window_ok:
            self._set("window", OK, _("Trouvee."))
        else:
            self._set("window", BAD, _("Introuvable : lancez le jeu (ou choisissez la fenetre PS2)."))
        if w.cap.hdr and w.window_ok:
            # Copie GDI (la copie rapide delave l'image en HDR) : ~30 img/s sur un grand ecran.
            self._set("fps", WAIT, _("{fps} img/s : HDR de Windows actif, capture plus lente. "
                                     "Couper le HDR (Win+Alt+B) donne 60 img/s.", fps=f"{w.fps:.0f}"))
        elif w.fps >= 45:
            self._set("fps", OK, _("{fps} img/s", fps=f"{w.fps:.0f}"))
        elif w.window_ok:
            self._set("fps", WAIT, _("{fps} img/s : en dessous de 45, des moments rapides peuvent etre rates.",
                                     fps=f"{w.fps:.0f}"))
        else:
            self._set("fps", BAD, _("Aucune image."))
        fr = a.tracker.framing
        if fr is not None and (fr.locked or fr.manual):
            self._set("framing", OK, _("Cale (bouton Cadrage... pour le voir)."))
        else:
            self._set("framing", WAIT, _("Pas encore cale : passez par l'ecran titre ou le deck."))
        mode = a.cfg["livesplit_mode"]
        if mode == "script":
            if a.bridge is None:
                self._set("livesplit", BAD, _("Script indisponible : utilisez TCP."))
            elif a.bridge.script_alive():
                self._set("livesplit", OK, _("Script FMSpeedTool.asl charge dans LiveSplit."))
            else:
                self._set("livesplit", BAD, _("Le script FMSpeedTool.asl ne repond pas : LiveSplit ferme, script "
                                              "absent du layout, ou ancien script (remplacez-le par celui de "
                                              "cette version)."))
        elif mode == "one":
            if a.livesplit_one.connected:
                self._set("livesplit", OK, _("LiveSplit One connecte."))
            else:
                self._set("livesplit", BAD, _("LiveSplit One non connecte (Parametres > Connexion au serveur)."))
        else:
            if a.livesplit.connected:
                self._set("livesplit", OK, _("Serveur TCP connecte."))
            else:
                self._set("livesplit", BAD, _("TCP deconnecte : clic droit > Control > Start TCP Server, puis "
                                              "Connecter LiveSplit."))
        audio = a.tracker.audio
        if audio is None:
            self._set("sound", WAIT, _("Son coupe dans les options : l'image seule tranche fusion / equipement."))
        elif audio.status == "OK":
            self._set("sound", OK, _("Son du jeu capte."))
        else:
            self._set("sound", WAIT, _("Pas de son du jeu pour l'instant ({status}) : le son est capte des que "
                                       "le jeu en joue un.", status=a.sound_text()))
        self._set("instances", OK, _("Oui."))
        if a.update_tag:
            self._set("update", WAIT, _("Version {tag} disponible (bouton en haut).", tag=a.update_tag))
        else:
            self._set("update", OK, _("v{version}", version=a.version))
        self.win.after(500, self._tick)
