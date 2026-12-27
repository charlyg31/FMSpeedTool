"""Fenetres de reglage de la capture :
- Cadrage : l'image analysee, avec les zones lues dessus (chiffres des LP, panneaux,
  reperes du duel), le reglage trouve et des boutons pour le corriger a la main ;
- choix de la fenetre capturee (PS2 : carte d'acquisition, projecteur OBS...), avec un apercu."""

import tkinter as tk
from tkinter import ttk

import cv2
import numpy as np
from PIL import Image, ImageTk

import capture
import devices
import vision
from i18n import _

GREEN, YELLOW, CYAN = (80, 220, 80), (40, 210, 240), (230, 200, 60)   # BGR


def _photo(img_bgr, size=None):
    if size is not None:
        img_bgr = cv2.resize(img_bgr, size, interpolation=cv2.INTER_AREA)
    return ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)))


def draw_zones(img, framing):
    """Image analysee avec les zones lues dessus (chiffres, panneaux, reperes du duel)."""
    img = img.copy()
    for cells in vision.HUD_CELLS.values():
        for x, y, w, h in cells:
            cv2.rectangle(img, (x, y), (x + w - 1, y + h - 1), GREEN, 1)
    for x, y, w, h in (vision.COM_PANEL, vision.YOU_PANEL):
        cv2.rectangle(img, (x, y), (x + w - 1, y + h - 1), CYAN, 1)
    if framing is not None:
        for (x, y), ref in framing.duel_refs:
            h, w = ref.shape
            cv2.rectangle(img, (x, y), (x + w - 1, y + h - 1), YELLOW, 1)
    return img


class FramingWindow:
    """Image analysee (640x512, cadrage applique) et zones lues : si elles ne tombent pas
    sur les chiffres et les panneaux, le cadrage est faux."""

    STEP_PX, STEP_SCALE = 1.0, 0.002
    PERIOD_MS = 15                    # apercu au rythme du jeu (~3 ms par image, hors analyse)

    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title(_("Cadrage de l'image"))
        self.win.resizable(False, False)
        app.framing_window = self.win
        self.canvas = tk.Label(self.win, bg="black")
        self.canvas.pack(padx=6, pady=6)
        ttk.Label(self.win, text=_("Vert : chiffres lus (LP, cartes). Jaune : reperes du duel (FIELD, COM / YOU). "
                                   "Ils doivent tomber pile dessus pendant un duel."),
                  foreground="#555", wraplength=640).pack(padx=6, anchor="w")
        self.info = tk.StringVar()
        ttk.Label(self.win, textvariable=self.info, font=("Segoe UI", 10, "bold")).pack(padx=6, pady=(4, 2), anchor="w")

        box = ttk.Frame(self.win, padding=6)
        box.pack(fill="x")
        for col, (label, key, minus, plus) in enumerate((
                (_("Gauche / droite"), "dx", "<", ">"), (_("Haut / bas"), "dy", "^", "v"),
                (_("Largeur"), "sx", "-", "+"), (_("Hauteur"), "sy", "-", "+"))):
            f = ttk.Frame(box)
            f.grid(row=0, column=col, padx=6)
            ttk.Label(f, text=label).pack()
            b = ttk.Frame(f)
            b.pack()
            # Image corrigee : decalage de l'image vers la gauche ou le haut = valeur negative.
            ttk.Button(b, text=minus, width=3, command=lambda k=key: self._nudge(k, -1)).pack(side="left")
            ttk.Button(b, text=plus, width=3, command=lambda k=key: self._nudge(k, +1)).pack(side="left")
        self.manual = tk.BooleanVar(value=bool(app.cfg.get(app.framing_key + "_manual")))
        ttk.Checkbutton(box, text=_("Garder mon reglage (pas de recalage automatique)"), variable=self.manual,
                        command=self._set_manual).grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Button(box, text=_("Recaler automatiquement"), command=self._auto).grid(row=1, column=3, pady=(6, 0))
        # Une seule image Tk, remplie a chaque nouvelle image du jeu (bien plus rapide que
        # d'en recreer une) ; les zones sont dessinees une fois, puis posees par masque.
        self.photo = ImageTk.PhotoImage(Image.new("RGB", (vision.W, vision.H)))
        self.canvas.configure(image=self.photo)
        self.overlay = self._draw(np.zeros((vision.H, vision.W, 3), np.uint8))
        self.mask = self.overlay.any(axis=2)
        self.shown = None
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self._tick()

    def close(self):
        self.app.framing_window = None
        self.win.destroy()

    def _draw(self, img):
        return draw_zones(img, self.app.tracker.framing)

    def _tick(self):
        if not self.win.winfo_exists():
            return
        tr = self.app.tracker
        img = tr.last_frame
        if img is None or not self.app.worker.window_ok:
            if self.shown is not False:
                img = np.zeros((vision.H, vision.W, 3), np.uint8)
                cv2.putText(img, _("Aucune image du jeu"), (180, 256), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                            (200, 200, 200), 2)
                self._show(img)
                self.shown = False
        elif img is not self.shown and img.shape[:2] == self.mask.shape:
            self._show(img)               # seulement une image neuve
            self.shown = img
        fr = tr.framing
        if fr is not None:
            src = {"full": _("ecran titre / deck"), "duel": _("ecran de duel"), "panel": _("panneau LP"),
                   "manual": _("reglage a la main")}.get(fr.source, _("enregistre") if fr.locked else _("pas encore cale"))
            text = _("Decalage {dx:+.1f} / {dy:+.1f} px   Echelle {sx:.3f} / {sy:.3f}   ({src})",
                     dx=fr.dx, dy=fr.dy, sx=fr.sx, sy=fr.sy, src=src)
            if text != self.info.get():
                self.info.set(text)
        self.win.after(self.PERIOD_MS, self._tick)

    def _show(self, img):
        out = img.copy()
        out[self.mask] = self.overlay[self.mask]
        self.photo.paste(Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB)))

    def _nudge(self, key, sign):
        fr = self.app.tracker.framing
        if fr is None:
            return
        with self.app.worker.lock:
            if key in ("dx", "dy"):
                setattr(fr, key, round(getattr(fr, key) + sign * self.STEP_PX, 1))
            else:
                setattr(fr, key, round(getattr(fr, key) + sign * self.STEP_SCALE, 4))
            fr.locked, fr.source = True, "manual"
            fr.duel_votes, fr.full_votes, fr.votes = [], [], []
        self.app.cfg[self.app.framing_key] = fr.values()
        self.app._save_config()

    def _set_manual(self):
        on = self.manual.get()
        self.app.cfg[self.app.framing_key + "_manual"] = on
        fr = self.app.tracker.framing
        if fr is not None:
            fr.manual = on
        self.app._save_config()

    def _auto(self):
        self.manual.set(False)
        self._set_manual()
        self.app._recalibrate()


class WindowPicker:
    """Liste des fenetres ouvertes, avec un apercu : on choisit celle qui affiche le jeu."""

    def __init__(self, app, on_pick, on_cancel=None):
        self.app, self.on_pick, self.on_cancel = app, on_pick, on_cancel
        self.win = tk.Toplevel(app.root)
        self.win.title(_("Fenetre a capturer (PS2)"))
        self.win.transient(app.root)
        self.win.grab_set()
        ttk.Label(self.win, text=_("Choisis la carte d'acquisition (lue directement, sans fenetre a l'ecran) "
                                   "ou la fenetre qui affiche le jeu (projecteur OBS...)."),
                  padding=6, wraplength=640).pack(anchor="w")
        body = ttk.Frame(self.win, padding=6)
        body.pack(fill="both", expand=True)
        self.list = tk.Listbox(body, width=52, height=16, exportselection=False)
        self.list.pack(side="left", fill="y")
        self.list.bind("<<ListboxSelect>>", lambda _e: self._preview())
        self.list.bind("<Double-Button-1>", lambda _e: self._pick())
        frame = tk.Frame(body, bg="black", width=320, height=256)
        frame.pack(side="left", padx=(8, 0))
        frame.pack_propagate(False)      # taille fixe (une etiquette en texte se compte en lettres)
        self.view = tk.Label(frame, bg="black", fg="white")
        self.view.pack(fill="both", expand=True)
        self.reader = None               # carte ouverte pour l'apercu
        self.status = tk.StringVar()
        ttk.Label(self.win, textvariable=self.status, foreground="#a05a00", padding=(6, 0),
                  wraplength=640).pack(anchor="w")
        # Son : celui du programme de la fenetre (OBS...) ou l'entree audio de la carte, lue
        # en mode partage (en meme temps qu'OBS).
        self.inputs = []
        if hasattr(capture, "list_devices_info"):
            snd = ttk.Frame(self.win, padding=(6, 4))
            snd.pack(fill="x")
            ttk.Label(snd, text=_("Son du jeu :")).pack(side="left")
            try:
                import audio
                self.inputs = audio.list_inputs()
            except Exception:
                self.inputs = []
            self.no_sound = _("son du programme de la fenetre (rien avec une carte lue directement)")
            names = [self.no_sound] + [n for _i, n in self.inputs]
            cur = app.cfg.get("ps2_audio", "")
            self.sound = tk.StringVar(value=next((n for i, n in self.inputs if i == cur), self.no_sound))
            ttk.Combobox(snd, textvariable=self.sound, values=names, state="readonly", width=60).pack(
                side="left", padx=6)
            ttk.Label(self.win, text=_("Pour une carte d'acquisition, choisis son entree audio (ex. \"Game Capture HD60 "
                                       "S+\") : elle s'ecoute en meme temps qu'OBS."),
                      foreground="#666", padding=(6, 0), wraplength=640).pack(anchor="w")
        bar = ttk.Frame(self.win, padding=6)
        bar.pack(fill="x")
        ttk.Button(bar, text=_("Actualiser"), command=self._fill).pack(side="left")
        ttk.Button(bar, text=_("Annuler"), command=self._cancel).pack(side="right")
        ttk.Button(bar, text=_("Utiliser cette fenetre"), command=self._pick).pack(side="right", padx=6)
        self.win.protocol("WM_DELETE_WINDOW", self._cancel)
        self.windows = []
        self.photo = None
        self._fill()
        self._tick()

    def _fill(self):
        cards = capture.list_devices_info() if hasattr(capture, "list_devices_info") else []
        self.windows = cards + capture.list_windows_info()
        self.list.delete(0, "end")
        current = self.app.cfg.get("ps2_window", "")
        for i, (_h, title, exe, w, h) in enumerate(self.windows):
            if devices.is_device(title):
                self.list.insert("end", _("Carte : {name}", name=devices.device_name(title)))
            else:
                self.list.insert("end", f"{title}   [{exe or '?'}, {w}x{h}]")
            if title == current:
                self.list.selection_set(i)
                self.list.see(i)
        if self.windows and not self.list.curselection():
            self.list.selection_set(0)    # la plus grande fenetre d'abord
        self._preview()

    def _selected(self):
        sel = self.list.curselection()
        return self.windows[sel[0]] if sel and sel[0] < len(self.windows) else None

    def _hold(self, title):
        """Apercu d'une carte : son lecteur reste ouvert tant qu'elle est choisie dans la liste."""
        name = devices.device_name(title) if title else None
        if self.reader is not None and self.reader.name != name:
            devices.release(self.reader)
            self.reader = None
        if name and self.reader is None:
            self.reader = devices.reader(name)

    def _preview(self):
        w = self._selected()
        self._hold(w[1] if w else None)
        if self.reader is not None and self.reader.error in ("occupe", "obs"):
            self.status.set(_("Cette carte est utilisee par OBS (ou un autre programme) et ne se partage pas : "
                              "l'outil la lui laisse. Prends le projecteur OBS pour l'image et l'entree audio "
                              "de la carte pour le son."))
        else:
            self.status.set("")
        img = capture.preview(w[0]) if w else None
        if img is None:
            self.view.configure(image="", text=_("Pas d'apercu"))
            self.photo = None
            return
        h, wd = img.shape[:2]
        k = min(320 / wd, 256 / h)
        self.photo = _photo(img, (max(1, int(wd * k)), max(1, int(h * k))))
        self.view.configure(image=self.photo, text="")

    def _tick(self):
        if self.win.winfo_exists():
            self._preview()               # apercu vivant (le jeu bouge)
            self.win.after(700, self._tick)

    def _pick(self):
        w = self._selected()
        if w is None:
            return
        if self.inputs or hasattr(self, "sound"):
            self.app.cfg["ps2_audio"] = next((i for i, n in self.inputs if n == self.sound.get()), "")
        self._hold(None)
        self.win.grab_release()
        self.win.destroy()
        self.on_pick(w[1])

    def _cancel(self):
        self._hold(None)
        self.win.grab_release()
        self.win.destroy()
        if self.on_cancel is not None:
            self.on_cancel()
