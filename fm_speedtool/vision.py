"""Analyse d'image de Yu-Gi-Oh! Forbidden Memories.

Toutes les coordonnees sont dans une image normalisee 640x512 (sortie 4:3/5:4
d'ePSXe redimensionnee), quelle que soit la taille de la fenetre.
"""

import json
import os
import sys

import cv2
import numpy as np

W, H = 640, 512

# Cases des chiffres du HUD (x, y, largeur, hauteur), droite = unites.
HUD_CELLS = {
    "com_lp":   [(556 + 16 * i, 33, 14, 16) for i in range(4)],
    "com_deck": [(590 + 16 * i, 50, 14, 16) for i in range(2)],
    "you_deck": [(590 + 16 * i, 71, 14, 16) for i in range(2)],
    "you_lp":   [(556 + 16 * i, 88, 14, 16) for i in range(4)],
}
COM_PANEL = (562, 36, 56, 26)   # fond bleu du panneau COM
YOU_PANEL = (562, 74, 56, 28)   # fond rouge du panneau YOU
GLYPH = (10, 12)


class GameArea:
    """Zone de jeu dans la fenetre ePSXe, sans les bandes noires.

    Toutes les tailles de fenetre fonctionnent deja (l'image est ramenee en
    640x512). Mais si ePSXe garde les proportions, des bandes noires entourent
    le jeu : il faut les retirer, sinon tout est decale. Une zone candidate
    (4:3 ou 5:4, centree) n'est retenue que si son exterieur est TOUJOURS reste
    noir et que du contenu a deja touche ses deux bords opposes ; sinon on
    garde la fenetre entiere (les bords du jeu sont souvent noirs en duel).
    Preuve des bandes : des images ou le jeu touche les deux bords de la zone alors que
    l'exterieur reste tout noir. Apres 120 de ces images, un petit element clair dans les
    bandes (messages de DuckStation, curseur) ne compte plus ; seul un contenu qui couvre
    une bonne partie des bandes montre qu'il n'y en a pas. Une zone abandonnee (demarrage
    de l'emulateur, autre format d'image) revient apres 120 de ces images de suite.
    Formats d'image de DuckStation : 4:3 (Auto), 5:4, 3:2, 16:10, 16:9 et 2:1 (image etiree,
    ramenee en 640x512 comme les autres). Une zone plus grande que le jeu n'est jamais
    prouvee (ses bords restent noirs) ; une plus petite voit du jeu dehors.
    Les coins de la fenetre ne comptent pas : DuckStation y ecrit ses messages et, en bas a
    droite, ses reglages (obligatoires en run sur speedrun.com), dans les bandes en plein
    ecran ; du jeu hors de la zone se voit ailleurs, sur toute la longueur des bandes."""

    ASPECTS = (4 / 3, 5 / 4, 3 / 2, 16 / 10, 16 / 9, 2 / 1)
    CORNER_H = 0.05               # coins ignores : 5 % de la hauteur ...
    CORNER_W = 0.4                # ... sur 40 % de la largeur, de chaque cote
    BLACK = 16
    STEP = 4                      # sous-echantillonnage pour la vitesse
    OVERLAY_MAX = 0.08            # part des bandes allumee : au-dela, ce ne sont pas des bandes
    OVERLAY_SPAN = 0.3            # ... ou allumee sur plus de 30 % de leur longueur
    PROOF_FRAMES = 120            # images-preuves avant de tolerer un message / de revenir

    def __init__(self):
        self.size = None
        self.cands = []

    def _reset(self, w, h):
        self.size = (w, h)
        self.cands = []
        s = self.STEP
        hs, ws = -(-h // s), -(-w // s)
        ch, cw = int(hs * self.CORNER_H), int(ws * self.CORNER_W)
        self.corners = np.zeros((hs, ws), bool)
        for rows in (slice(0, ch), slice(hs - ch, hs)):
            for cols in (slice(0, cw), slice(ws - cw, ws)):
                self.corners[rows, cols] = True
        for aspect in self.ASPECTS:
            if w / h > aspect * 1.02:            # bandes a gauche et a droite
                gw = int(round(h * aspect))
                box = ((w - gw) // 2, 0, gw, h)
            elif w / h < aspect / 1.02:          # bandes en haut et en bas
                gh = int(round(w / aspect))
                box = (0, (h - gh) // 2, w, gh)
            else:
                continue
            self.cands.append({"box": box, "alive": True, "edge_a": False, "edge_b": False,
                               "proof": 0, "streak": 0})

    def _content_outside(self, c, out, inside, side_bars):
        """Du contenu du jeu hors de la zone (pas un petit message ou un curseur) ?
        Tant que les bandes ne sont pas prouvees, tout compte."""
        if c["proof"] < self.PROOF_FRAMES:
            return True
        if out[~inside].mean() > self.OVERLAY_MAX:
            return True
        # Un message tient sur quelques lignes ; le jeu s'etale le long de la bande.
        span = out.any(axis=1) if side_bars else out.any(axis=0)
        return span.mean() > self.OVERLAY_SPAN

    def crop(self, frame):
        h, w = frame.shape[:2]
        if self.size != (w, h):
            self._reset(w, h)
        s = self.STEP
        # Canal le plus clair de chaque pixel, par OpenCV (2 a 3 fois plus rapide que numpy).
        b, g, r = cv2.split(np.ascontiguousarray(frame[::s, ::s]))
        lit = cv2.max(cv2.max(b, g), r) > self.BLACK
        # Messages et reglages de DuckStation dans les coins : ni contenu hors zone, ni bord
        # touche (sinon le texte des reglages seul "prouvait" une zone 4:3 autour d'un jeu 2:1).
        lit &= ~self.corners
        for c in self.cands:
            bx, by, bw, bh = c["box"]
            # Zone en image reduite : debut arrondi en dessous, fin au-dessus (la derniere
            # ligne ou colonne du jeu reste dedans).
            x, y = bx // s, by // s
            gw, gh = -(-(bx + bw) // s) - x, -(-(by + bh) // s) - y
            inside = np.zeros_like(lit)
            inside[y:y + gh, x:x + gw] = True
            out = lit & ~inside
            if x > 0:                            # bandes laterales : bords gauche/droit
                a = bool(lit[y:y + gh, x:x + 2].any())
                b = bool(lit[y:y + gh, x + gw - 2:x + gw].any())
            else:                                # bandes haut/bas
                a = bool(lit[y:y + 2, x:x + gw].any())
                b = bool(lit[y + gh - 2:y + gh, x:x + gw].any())
            if out.any():
                c["streak"] = 0
                if c["alive"] and self._content_outside(c, out, inside, x > 0):
                    c["alive"] = False           # du contenu hors de la zone : pas de bandes
                continue
            if a and b:                          # le jeu touche les deux bords, dehors tout noir
                c["proof"] += 1
                c["streak"] += 1
            if not c["alive"]:
                if c["streak"] >= self.PROOF_FRAMES:     # bandes de nouveau la, de facon sure
                    c.update(alive=True, edge_a=True, edge_b=True, proof=c["streak"])
                continue
            c["edge_a"] |= a
            c["edge_b"] |= b
        proven = [c for c in self.cands if c["alive"] and c["edge_a"] and c["edge_b"]]
        if not proven:
            return frame
        x, y, gw, gh = max(proven, key=lambda c: c["box"][2] * c["box"][3])["box"]
        return frame[y:y + gh, x:x + gw]


class Framing:
    """Cadrage de l'image du jeu (fenetre ePSXe, ou PS2 + carte d'acquisition).

    Selon le reglage d'ePSXe (resolution, recadrage, plugin video), la console, la
    carte d'acquisition et OBS, l'image du jeu est un peu decalee ou etiree par
    rapport aux positions attendues : 4 pixels suffisent a ne plus lire les chiffres
    du deck. On cherche donc la correction (dx, dy, sx, sy) : sortie = s * entree + d.

    Calage complet sur deux ecrans, avec des reperes fixes loin des bords (qu'un zoom
    d'ePSXe peut couper), pris sur des captures directes d'ePSXe :
    - l'ecran titre (NEW GAME / LOAD...), qui passe avant chaque run : le debut et la
      fin du logo FORBIDDEN MEMORIES, le copyright en bas et les hieroglyphes en haut
      (pas les boutons du menu, dont le surlignage suit le curseur) ;
    - l'ecran du deck : le mot ORDER et le mot DECK en haut, le bas du cadre de la
      liste (sous le surlignage du curseur).
    Les positions trouvees donnent la largeur et la hauteur (moindres carres).
    PS2 en attendant : panneau LP/COM/YOU ou menu titre, calage vertical seulement.
    Un reglage n'est retenu qu'apres une mesure tres sure ou plusieurs concordantes, et
    il est garde d'une session a l'autre. Une fois cale, ces ecrans restent surveilles
    (de temps en temps) : si le reglage d'ePSXe change, le cadrage suit."""

    REFS = (("hud_ref.png", (490, 25, 140, 90)), ("title_ref.png", (230, 140, 180, 260)))
    SCALES = [round(0.86 + 0.02 * i, 2) for i in range(15)]       # 0,86 .. 1,14
    OFFSETS = list(range(-40, 41, 2))                              # pixels (image 640x512)
    # Reperes du calage complet : coin haut gauche a leur place attendue.
    SCREENS = (
        ("title", (("title_ref_a.png", (30, 215)), ("title_ref_b.png", (515, 235)),
                   ("title_ref_c.png", (120, 416)), ("title_ref_d.png", (10, 12)),
                   ("title_ref_e.png", (430, 412)), ("title_ref_f.png", (540, 20)), ("title_ref_g.png", (500, 130)))),
        # Reperes repartis sur tout l'ecran : il en reste au moins trois si l'image deborde.
        # "y" : bas du cadre, un trait horizontal (sa position en largeur ne veut rien dire) ;
        # "fin" : repere qui se repete ailleurs (coin, croisements de la grille), seulement
        # pour la verification a +-3 px.
        ("deck", (("deck_ref_a.png", (132, 20)), ("deck_ref_b.png", (486, 10)), ("deck_ref_c.png", (130, 449), "y"),
                  ("deck_ref_d.png", (4, 8)), ("deck_ref_e.png", (1, 124)), ("deck_ref_f.png", (1, 366)),
                  ("deck_ref_g.png", (570, 420), "fin"), ("deck_ref_h.png", (380, 252), "fin"),
                  ("deck_ref_i.png", (467, 393), "fin"), ("deck_ref_j.png", (580, 110), "fin"))),
    )
    DECK_OFF = 64                                                   # recherche a +-64 px
    MIN_REF = 0.7                                                   # repere retenu pour l'ajustement
    SCALE_LIMIT = (0.84, 1.16)
    GOOD = 0.85                                                     # correlation minimale
    SURE = 0.93                                                     # une seule mesure suffit
    DECK_SURE = 0.95
    DEAD_ZONE = 0.4         # correction plus petite (coins) : image laissee telle quelle
    # Image tres etiree : reperes cherches aussi a ces echelles (largeur, hauteur), les plus
    # proches de 1 d'abord. Une seule par mesure en plus de 1 x 1 (~7 ms chacune).
    PAIRS = sorted(((a, b) for a in (1.0, 0.94, 1.06, 0.88, 1.12) for b in (1.0, 0.94, 1.06, 0.88, 1.12)),
                   key=lambda p: abs(p[0] - 1) + abs(p[1] - 1))
    VOTES = 3
    # Alignement fin (sous-pixel) de toute l'image sur une capture de reference de l'ecran,
    # parties mobiles masquees (menu surligne, contenu de la liste du deck).
    # Masque (<nom>_mask.png) : blanc = pixels fixes de l'ecran. Ecran titre : tout sauf le
    # menu ; ecran du deck : cadres, grille de la liste, en-tete et sable (pas le contenu
    # des cases ni les compteurs).
    FULL = {"title": "title_full.png", "deck": "deck_full.png"}
    ECC_MIN = 0.6           # alignement fin : correlation minimale (verifie ensuite par les reperes)
    ECC_SURE = 0.93         # reperes tres nets apres alignement : une seule mesure suffit
    SHEAR_MAX = 0.005       # image ni tournee ni penchee
    # Calage pendant les duels : l'encadre FIELD (haut gauche) et les etiquettes COM / YOU
    # (haut droite) ne bougent jamais et restent a l'ecran presque tout le duel. Ils donnent
    # la position et la largeur (470 px d'ecart), la hauteur reste celle du dernier calage
    # complet. Sans cela, un cadrage faux (fenetre de l'emulateur changee depuis le dernier
    # ecran titre ou deck) restait faux jusqu'au prochain : plus de LP ni de fusions lus.
    DUEL_REFS = (("duel_ref_field.png", (22, 38)), ("duel_ref_labels.png", (492, 40)))
    DUEL_OFF = 40           # recherche a +-40 px
    DUEL_MIN = 0.6          # correlation minimale de chaque repere (0 faux sur 100 images de 3 sources)
    DUEL_VOTES = 3          # mesures concordantes avant de changer un reglage

    def __init__(self, ref_path, dy=0.0, sy=1.0, locked=False, dx=0.0, sx=1.0, full=False,
                 vertical=True):
        folder = os.path.dirname(ref_path)
        self.refs = []
        if vertical:                      # PS2 : calage vertical sur le panneau LP / menu titre
            for name, rect in self.REFS:
                ref = cv2.imread(os.path.join(folder, name), cv2.IMREAD_GRAYSCALE)
                if ref is not None:
                    self.refs.append((rect, ref.astype(np.float32)))
        self.screens = []
        for screen, names in self.SCREENS:
            refs = []
            for name, (x, y), *use in names:
                ref = cv2.imread(os.path.join(folder, name), cv2.IMREAD_GRAYSCALE)
                if ref is not None:
                    refs.append(((x, y), ref.astype(np.float32), use[0] if use else "xy"))
            if len(refs) == len(names):
                self.screens.append((screen, refs))
        self.ref = self.refs[0][1] if self.refs else None
        self.full_refs = {}
        for screen, name in self.FULL.items():
            ref = cv2.imread(os.path.join(folder, name), cv2.IMREAD_GRAYSCALE)
            mask = cv2.imread(os.path.join(folder, name.replace(".png", "_mask.png")), cv2.IMREAD_GRAYSCALE)
            if ref is not None and mask is not None and ref.shape == mask.shape == (H, W):
                self.full_refs[screen] = (ref.astype(np.float32), mask)
        self.duel_refs = []
        for name, pos in self.DUEL_REFS:
            ref = cv2.imread(os.path.join(folder, name), cv2.IMREAD_GRAYSCALE)
            if ref is not None:
                self.duel_refs.append((pos, ref.astype(np.float32)))
        self.duel_votes = []
        self.manual = False               # reglage fait a la main et garde : pas de recalage
        self.source = None                # dernier ecran qui a donne le reglage (affichage)
        self.dx, self.dy, self.sx, self.sy = float(dx), float(dy), float(sx), float(sy)
        self.full = bool(full) and bool(locked) and bool(self.screens)
        self.locked = bool(locked) and bool(self.refs or self.full)
        self.votes = []
        self.full_votes = []
        self.pair_next = 1                # prochaine echelle essayee en plus de 1 x 1
        self.pair_hit = None              # echelle qui a deja donne une mesure : reessayee
        self.last_pair = None
        self.score = 0.0

    @property
    def done(self):
        """Calage complet, ou vertical sans reperes complets : il reste seulement a surveiller."""
        return self.full or (self.locked and not self.screens)

    @staticmethod
    def _shift(m):
        """Deplacement maximal (px) d'un bord de l'image par la correction m (score, dx, dy, sx, sy)."""
        return max([abs((m[3] - 1) * x + m[1]) for x in (0, W)] + [abs((m[4] - 1) * y + m[2]) for y in (0, H)])

    def differs(self, m, tol=1.5):
        """Le reglage mesure m deplace-t-il un bord de l'image de plus de tol px par rapport a l'actuel ?"""
        return (any(abs((m[3] - self.sx) * x + m[1] - self.dx) > tol for x in (0, W))
                or any(abs((m[4] - self.sy) * y + m[2] - self.dy) > tol for y in (0, H)))

    def reset(self):
        self.dx, self.dy, self.sx, self.sy = 0.0, 0.0, 1.0, 1.0
        self.locked = self.full = False
        self.votes, self.full_votes, self.duel_votes, self.score = [], [], [], 0.0
        self.source = None

    def values(self):
        """Pour la configuration : [dy, sy, dx, sx, complet]."""
        return [self.dy, self.sy, self.dx, self.sx, self.full]

    @classmethod
    def from_values(cls, ref_path, saved, vertical=True):
        """Reglage garde dans la configuration ([dy, sy] des versions precedentes accepte)."""
        if not saved:
            return cls(ref_path, vertical=vertical)
        v = list(saved) + [None] * 5
        return cls(ref_path, v[0], v[1], True, v[2] or 0.0, v[3] or 1.0, bool(v[4]), vertical=vertical)

    def apply(self, img):
        if self.dx == 0 and self.dy == 0 and self.sx == 1.0 and self.sy == 1.0:
            return img
        m = np.float32([[self.sx, 0, self.dx], [0, self.sy, self.dy]])
        return cv2.warpAffine(img, m, (W, H), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0))

    # --- calage complet (ecran titre, ecran du deck) ---------------------------------

    @staticmethod
    def _find(gray, x, y, ref, off):
        """Position (score, x, y) du repere cherche autour de (x, y), a +-off pixels."""
        h, w = ref.shape
        pad = cv2.copyMakeBorder(gray, off, off, off, off, cv2.BORDER_CONSTANT, value=0)
        win = pad[y:y + h + 2 * off, x:x + w + 2 * off]
        if win.shape[0] < h or win.shape[1] < w:
            return 0.0, x, y
        r = cv2.matchTemplate(win, ref, cv2.TM_CCOEFF_NORMED)
        _, m, _, loc = cv2.minMaxLoc(r)
        fx, fy = float(loc[0]), float(loc[1])
        # Sommet de la correlation au sous-pixel (parabole sur les voisins).
        cx, cy = loc
        if 0 < cx < r.shape[1] - 1:
            a, b, c = r[cy, cx - 1], r[cy, cx], r[cy, cx + 1]
            if a - 2 * b + c < 0:
                fx += 0.5 * (a - c) / (a - 2 * b + c)
        if 0 < cy < r.shape[0] - 1:
            a, b, c = r[cy - 1, cx], r[cy, cx], r[cy + 1, cx]
            if a - 2 * b + c < 0:
                fy += 0.5 * (a - c) / (a - 2 * b + c)
        return float(m), x - off + fx, y - off + fy

    def _found(self, refs, gray, sx, sy, off):
        found = []
        for (x, y), ref, *_ in refs:
            if (sx, sy) != (1.0, 1.0):
                h, w = ref.shape
                ref = cv2.resize(ref, (max(8, int(round(w / sx))), max(8, int(round(h / sy)))),
                                 interpolation=cv2.INTER_AREA)
                x, y = int(round(x / sx)), int(round(y / sy))
            found.append(self._find(gray, x, y, ref, off))
        return found

    @staticmethod
    def _quality(found):
        """Score du 3e meilleur repere (il en faut au moins trois)."""
        return sorted(f[0] for f in found)[-3]

    def _measure_screen(self, refs, gray0, pairs):
        refs = [r for r in refs if r[2] != "fin"]      # recherche large : reperes uniques
        t = (0.0, 0.0, 1.0, 1.0)
        score = 0.0
        for off in (self.DECK_OFF, 6, 3):
            dx, dy, sx, sy = t
            if off == self.DECK_OFF:
                # Reperes a leur taille, puis (image tres etiree) a d'autres echelles.
                found = pair = None
                for psx, psy in pairs:
                    f = self._found(refs, gray0, psx, psy, off)
                    if found is None or self._quality(f) > self._quality(found):
                        found, pair = f, (psx, psy)
                    if self._quality(found) >= 0.9:
                        break
            else:
                gray = cv2.warpAffine(gray0, np.float32([[sx, 0, dx], [0, sy, dy]]), (W, H),
                                      flags=cv2.INTER_LINEAR)
                found = self._found(refs, gray, 1.0, 1.0, off)
            used = [(p, f, u) for (p, _, u), f in zip(refs, found) if f[0] >= self.MIN_REF]
            if len(used) < 3:
                return None
            score = float(np.mean([f[0] for _, f, _ in used]))   # chacun >= MIN_REF
            fx = np.array([f[1] for _, f, u in used if u == "xy"], np.float64)
            rx = np.array([p[0] for p, _, u in used if u == "xy"], np.float64)
            fy = np.array([f[2] for _, f, _ in used], np.float64)
            ry = np.array([p[1] for p, _, _ in used], np.float64)
            if len(fx) < 2 or np.ptp(fx) < 250 or np.ptp(fy) < 180:
                return None
            # Correction de l'image deja corrigee : u -> k * u + e (moindres carres).
            kx, ex = np.polyfit(fx, rx, 1)
            ky, ey = np.polyfit(fy, ry, 1)
            t = (kx * dx + ex, ky * dy + ey, kx * sx, ky * sy)
        dx, dy, sx, sy = (float(v) for v in t)
        lo, hi = self.SCALE_LIMIT
        if not (lo <= sx <= hi and lo <= sy <= hi):
            return None
        return score, round(dx, 1), round(dy, 1), round(sx, 4), round(sy, 4), pair

    def measure_full(self, img, pairs=None, fine=True):
        """(score, dx, dy, sx, sy) qui ramenent les reperes de l'ecran titre ou de l'ecran
        du deck a leur place, ou None. Puis deux passes sur l'image deja corrigee, pour affiner.
        pairs : echelles essayees pour la premiere recherche (toutes par defaut)."""
        if not self.screens:
            return None
        gray0 = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        best = None
        for screen, refs in self.screens:
            m = self._measure_screen(refs, gray0, self.PAIRS if pairs is None else pairs)
            if m is not None and (best is None or m[0] > best[0]):
                best, where = m, screen
        if best is None:
            return None
        self.last_pair = best[5]
        if not fine:
            return best[:5]
        fine = self._refine(gray0, where, best[1:5])
        # Sans alignement fin reussi (reference absente : mesure grossiere seule).
        if fine is None:
            return None if where in self.full_refs else best[:5]
        return fine

    # --- alignement fin (sous-pixel) ------------------------------------------------

    @staticmethod
    def _ecc(ref, obs, mask, warp, iters):
        """Alignement ECC (reference -> image observee), zones de la reference qui
        tombent hors de l'image ignorees."""
        h, w = obs.shape
        inside = cv2.warpAffine(np.full((h, w), 255, np.uint8), cv2.invertAffineTransform(warp),
                                (ref.shape[1], ref.shape[0]), flags=cv2.INTER_NEAREST, borderValue=0)
        m = cv2.bitwise_and(mask, cv2.erode(inside, np.ones((5, 5), np.uint8)))
        # Contenu absent de l'image (bandes noires quand l'image deborde ou retrecit) :
        # reference claire qui tombe sur du noir complet, ignoree.
        seen = cv2.warpAffine(obs, warp, (ref.shape[1], ref.shape[0]),
                              flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderValue=0)
        gone = ((seen < 8) & (ref > 30)).astype(np.uint8)
        m[cv2.dilate(gone, np.ones((7, 7), np.uint8)) > 0] = 0
        crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, iters, 1e-5)
        return cv2.findTransformECC(ref, obs, warp, cv2.MOTION_AFFINE, crit, m, 5)

    def _refine(self, gray0, screen, guess):
        """(correlation, dx, dy, sx, sy) au dixieme de pixel pres, a partir de la mesure
        grossiere guess (dx, dy, sx, sy) ; None si l'alignement n'est pas sur."""
        if screen not in self.full_refs:
            return None
        ref, mask = self.full_refs[screen]
        dx, dy, sx, sy = guess
        warp = np.float32([[1 / sx, 0, -dx / sx], [0, 1 / sy, -dy / sy]])
        try:
            if abs(sx - 1) + abs(sy - 1) > 0.002 or abs(dx) + abs(dy) > 3:
                # Loin du reglage : d'abord en demi-resolution (plus large bassin).
                half = (W // 2, H // 2)
                w2 = warp.copy()
                w2[:, 2] /= 2
                _, w2 = self._ecc(cv2.resize(ref, half, interpolation=cv2.INTER_AREA),
                                  cv2.resize(gray0, half, interpolation=cv2.INTER_AREA),
                                  cv2.resize(mask, half, interpolation=cv2.INTER_NEAREST), w2, 50)
                w2[:, 2] *= 2
                warp = w2
            cc, warp = self._ecc(ref, gray0, mask, warp, 60)
            cc, warp = self._ecc(ref, gray0, mask, warp, 60)   # masque refait au bon reglage
        except cv2.error:
            return None
        if cc < self.ECC_MIN or max(abs(warp[0, 1]), abs(warp[1, 0])) > self.SHEAR_MAX:
            return None
        sx, sy = 1 / float(warp[0, 0]), 1 / float(warp[1, 1])
        dx, dy = -float(warp[0, 2]) * sx, -float(warp[1, 2]) * sy
        lo, hi = self.SCALE_LIMIT
        if not (lo <= sx <= hi and lo <= sy <= hi):
            return None
        # Verification independante : sur l'image corrigee, les reperes fixes de l'ecran
        # (au moins trois) sont a moins d'un pixel de leur place. Le score de l'alignement
        # seul baisse des que l'image deborde (bandes noires), meme bien alignee.
        refs = dict(self.screens).get(screen, [])
        for last in (False, True):
            fixed = cv2.warpAffine(gray0, np.float32([[sx, 0, dx], [0, sy, dy]]), (W, H), flags=cv2.INTER_LINEAR)
            # Reperes nets et a moins d'un pixel de leur place ; un repere coupe par le bord
            # de l'image (trouve ailleurs) est ecarte. Il en faut trois, bien repartis.
            found = [(f, p, u) for (p, _, u), f in zip(refs, self._found(refs, fixed, 1.0, 1.0, 3))
                     if f[0] >= self.MIN_REF and abs(f[2] - p[1]) <= 1 and (u == "y" or abs(f[1] - p[0]) <= 1)]
            xs = [(f, p) for f, p, u in found if u != "y"]
            if (len(found) < 3 or len(xs) < 2 or np.ptp([f[1] for f, _ in xs]) < 250
                    or np.ptp([f[2] for f, _, _ in found]) < 180):
                return None
            if last:
                break
            # Derniere retouche : reperes au sous-pixel (moindres carres), puis controle.
            fx = np.array([f[1] for f, _ in xs]); rx = np.array([p[0] for _, p in xs], float)
            fy = np.array([f[2] for f, _, _ in found]); ry = np.array([p[1] for _, p, _ in found], float)
            kx, ex = np.polyfit(fx, rx, 1)
            ky, ey = np.polyfit(fy, ry, 1)
            dx, dy, sx, sy = kx * dx + ex, ky * dy + ey, kx * sx, ky * sy
        score = float(np.mean([f[0] for f, _, _ in found]))
        return score, round(float(dx), 2), round(float(dy), 2), round(float(sx), 5), round(float(sy), 5)

    # --- pendant les duels (encadre FIELD, etiquettes COM / YOU) ----------------------

    def measure_duel(self, img):
        """(score, dx, dy, sx, sy) qui remettent FIELD et COM / YOU a leur place, la hauteur
        (sy) gardee ; None si l'un des deux n'est pas net (gros plan d'une carte, menu...)."""
        if len(self.duel_refs) < 2:
            return None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        # Recherche large d'apres le reglage actuel, puis fine (+-4 px) avec les reperes mis
        # a l'echelle trouvee (une image etiree de 3 % les deforme de 2 px).
        m = self._duel_pass(gray, self.dx, self.dy, self.sx, self.DUEL_OFF)
        if m is not None:
            m = self._duel_pass(gray, m[1], m[2], m[3], 4)
        return m

    def _duel_pass(self, gray, dx0, dy0, sx0, off):
        found = []
        for (x, y), ref in self.duel_refs:
            # Place attendue dans l'image non corrigee, d'apres le reglage (dx0, dy0, sx0).
            h, w = ref.shape
            rx, ry = (x - dx0) / sx0, (y - dy0) / self.sy
            r = cv2.resize(ref, (max(8, int(round(w / sx0))), max(8, int(round(h / self.sy)))),
                           interpolation=cv2.INTER_AREA) if (sx0, self.sy) != (1.0, 1.0) else ref
            ix, iy = int(round(rx)), int(round(ry))
            m, fx, fy = self._find(gray, ix, iy, r, off)
            if m < self.DUEL_MIN:
                return None
            found.append((m, fx, fy, x, y))
        (m1, fx1, fy1, x1, y1), (m2, fx2, fy2, x2, y2) = found
        if fx2 - fx1 < 300:
            return None
        sx = (x2 - x1) / (fx2 - fx1)
        dx = x1 - sx * fx1
        sy = self.sy
        dy1, dy2 = y1 - sy * fy1, y2 - sy * fy2
        lo, hi = self.SCALE_LIMIT
        if abs(dy1 - dy2) > 1.5 or not lo <= sx <= hi:
            return None                   # les deux reperes ne disent pas la meme chose
        return min(m1, m2), round(float(dx), 1), round(float((dy1 + dy2) / 2), 1), round(float(sx), 4), sy

    def _calibrate_duel(self, img):
        """Ecran de duel : True si le reglage change (mesures concordantes et ecart net)."""
        m = self.measure_duel(img)
        if m is None:
            return None
        key = (m[1], m[2], m[3] * W)
        close = [k for k in self.duel_votes if max(abs(a - b) for a, b in zip(k, key)) <= 1.0]
        self.duel_votes = (close + [key])[-self.DUEL_VOTES:]
        if len(self.duel_votes) < self.DUEL_VOTES:
            return False
        # Moyenne des mesures concordantes (chacune au pixel pres : la video les brouille).
        dx, dy, sxw = (float(np.mean(v)) for v in zip(*self.duel_votes))
        m = (m[0], round(dx, 1), round(dy, 1), round(sxw / W, 4), self.sy)
        if self.locked and not self.differs(m, 1.5):
            return False                  # reglage actuel deja bon a 1,5 px pres
        if self._shift(m) <= self.DEAD_ZONE:
            m = (m[0], 0.0, 0.0, 1.0, m[4])
        self.dx, self.dy, self.sx = m[1], m[2], m[3]
        self.score, self.locked, self.source = m[0], True, "duel"
        self.duel_votes = []
        return True

    # --- PS2 : calage vertical (panneau LP / menu titre) ----------------------------

    def measure(self, img):
        """Meilleur (score, dy, sy) pour cette image, ou None si pas de panneau."""
        if not self.refs:
            return None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        best = None
        lo, hi = self.OFFSETS[0], self.OFFSETS[-1]
        for (x, y, w, h), ref in self.refs:
            band = gray[:, x:x + w]
            for sy in self.SCALES:
                # image etiree par sy : la ligne source s arrive en s * sy ; avec le
                # decalage dy, la reference (lignes y..y+h) tombe en y - dy. Une seule
                # recherche couvre tous les decalages de lo a hi.
                scaled = cv2.resize(band, (w, int(round(H * sy))), interpolation=cv2.INTER_LINEAR)
                top, bot = max(0, y - hi), min(scaled.shape[0], y + h - lo)
                if bot - top < h:
                    continue
                r = cv2.matchTemplate(scaled[top:bot], ref, cv2.TM_CCOEFF_NORMED)
                _, m, _, loc = cv2.minMaxLoc(r)
                dy = y - (top + loc[1])
                if best is None or m > best[0]:
                    best = (float(m), int(dy), sy)
        return best

    def calibrate(self, img):
        """A appeler de temps en temps sur une image normalisee (non corrigee) ;
        True si le reglage change. Une fois cale : surveillance (ecran titre, ecran du deck)."""
        # Deja cale : mesure rapide (sans recherche d'echelle), un changement doit etre
        # confirme par plusieurs mesures.
        if self.manual:
            return False
        duel = self._calibrate_duel(img)
        if duel is not None:
            return duel                   # ecran de duel : ni titre ni deck a chercher
        pairs = [(1.0, 1.0)]
        if not self.full:
            if self.pair_hit not in (None, (1.0, 1.0)):
                pairs.append(self.pair_hit)
            pairs.append(self.PAIRS[self.pair_next])
            self.pair_next = self.pair_next % (len(self.PAIRS) - 1) + 1
        if self.full:
            # Surveillance : mesure rapide d'abord ; l'alignement fin (plus long) seulement
            # si elle voit le cadrage bouger de plus d'un pixel.
            m = self.measure_full(img, pairs, fine=False)
            if m is None or m[0] < self.GOOD or not self.differs(m, 1.0):
                return False
        m = self.measure_full(img, pairs)
        if m is not None and m[0] >= self.GOOD:
            self.pair_hit = self.last_pair
            key = (m[1], m[2], m[3] * W, m[4] * H)
            close = [k for k in self.full_votes if max(abs(a - b) for a, b in zip(k, key)) <= 0.5]
            self.full_votes = (close + [key])[-self.VOTES:]
            # Premier calage : deux mesures concordantes (l'ecran titre passe vite) ;
            # deja cale : trois, pour ne pas suivre une mesure isolee.
            need = self.VOTES if self.full else 2
            sure = len(self.full_votes) >= need or (m[0] >= self.ECC_SURE and not self.full)
            if sure:
                # Decalage de 2 px ou moins : les lectures le tolerent deja (+-2 px), et
                # corriger ne ferait que retoucher l'image d'un reglage qui marche.
                if self._shift(m) <= self.DEAD_ZONE:
                    m = (m[0], 0.0, 0.0, 1.0, 1.0)
            if sure and (not self.full or self.differs(m, 0.4)):
                self.dx, self.dy, self.sx, self.sy = m[1], m[2], m[3], m[4]
                self.score, self.locked, self.full = m[0], True, True
                self.full_votes, self.source = [], "full"
                return True
            return False
        if self.full:
            return False
        if self.locked or not self.refs:
            return False
        m = self.measure(img)
        if m is None or m[0] < self.GOOD:
            return False
        self.votes = (self.votes + [(m[1], m[2])])[-self.VOTES:]
        # Correspondance tres forte (menu titre, panneau du duel) : une mesure suffit,
        # le menu titre ne reste qu'une a deux secondes a l'ecran.
        if m[0] >= self.SURE or (len(self.votes) == self.VOTES and len(set(self.votes)) == 1):
            self.dy, self.sy = float(m[1]), float(m[2])
            self.score, self.locked, self.source = m[0], True, "panel"
            return True
        return False


_TITLE_REF = None
_ORIENT = None
ORIENT_BOXES = ((217, 250), (390, 250))   # fleches gauche / droite (28x28) de l'ecran d'orientation
CARD_BACK_AT = (282, 197)                 # interieur du dos de carte au centre de cet ecran


def _asset(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return cv2.imread(os.path.join(base, "assets", name))


def _arrow_features(img):
    """Carre vert fonce (+1) et fleche jaune (-1) : ne depend pas de la couleur du terrain."""
    b, g, r = [img[..., k].astype(np.int16) for k in range(3)]
    green = (g > r + 20) & (g > b + 15) & (g > 30) & (g < 170)
    yellow = (r > 140) & (g > 130) & (b < 120)
    return green.astype(np.float32) - yellow.astype(np.float32)


def _orient_refs():
    global _ORIENT
    if _ORIENT is None:
        arrows, back = _asset("orient_arrows.png"), _asset("card_back.png")
        _ORIENT = (_arrow_features(arrows[:, :28]), _arrow_features(arrows[:, 28:]),
                   cv2.cvtColor(back, cv2.COLOR_BGR2GRAY))
    return _ORIENT


def orient_arrows(img, pad=14):
    """Ecran d'orientation d'une carte posee (fleches jaunes sur carres verts de part et
    d'autre de la carte) : plus petit des deux scores. Sur 4 videos : >= 0,7 sur cet
    ecran, <= 0,6 ailleurs (seuil 0,65). Le gabarit gris d'avant tombait a 0,72 sur le terrain DARK
    (Heishin 1, mages...) : les poses face cachee n'y etaient pas comptees."""
    left, right, _back = _orient_refs()
    scores = []
    for (x, y), tpl in zip(ORIENT_BOXES, (left, right)):
        reg = _arrow_features(img[y - pad:y + 28 + pad, x - pad:x + 28 + pad])
        scores.append(float(cv2.matchTemplate(reg, tpl, cv2.TM_CCOEFF_NORMED).max()))
    return min(scores)


def card_back(img, pad=40):
    """Dos de carte sur l'ecran d'orientation (interieur seul, sans le terrain autour) :
    >= 0,8 dos de carte, <= 0,65 carte face visible, sur 4 videos."""
    tpl = _orient_refs()[2]
    x, y = CARD_BACK_AT
    h, w = tpl.shape
    gray = cv2.cvtColor(img[y - pad:y + h + pad, x - pad:x + w + pad], cv2.COLOR_BGR2GRAY)
    return float(cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED).max())


def title_menu_score(img):
    """Correlation des boutons LOAD / 2P DUEL / TRADE / OPTION de l'ecran titre avec
    leur place normale : 0,63 a 0,85 menu en place, ~0,2 des que le menu s'en va
    (appui sur NEW GAME)."""
    global _TITLE_REF
    if _TITLE_REF is None:
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        ref = cv2.imread(os.path.join(base, "assets", "title_ref.png"), cv2.IMREAD_GRAYSCALE)
        _TITLE_REF = ref.astype(np.float32) if ref is not None else False
    if _TITLE_REF is False:
        return 1.0
    gray = cv2.cvtColor(img[140:400, 230:410], cv2.COLOR_BGR2GRAY).astype(np.float32)
    return float(cv2.matchTemplate(gray, _TITLE_REF, cv2.TM_CCOEFF_NORMED)[0, 0])


def normalize(frame):
    if frame is None:
        return None
    return cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)


def crop(img, rect):
    x, y, w, h = rect
    return img[y:y + h, x:x + w]


def _glyph_mask(cell):
    """Chiffres gris sur fond colore : seuil d'Otsu sur la 'grisaille'
    (luminosite x desaturation), donc insensible au panneau allume ou eteint."""
    hsv = cv2.cvtColor(cell, cv2.COLOR_BGR2HSV).astype(np.float32)
    grey = hsv[..., 2] * (1.0 - hsv[..., 1] / 255.0)
    if grey.max() < 35:
        return None
    g8 = np.clip(grey * 255.0 / grey.max(), 0, 255).astype(np.uint8)
    _, m = cv2.threshold(g8, 0, 1, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Retire les bouts du contour du panneau qui depassent sur les bords.
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=4)
    w = m.shape[1]
    for i in range(1, n):
        x, _, cw, _, area = st[i]
        on_edge = x == 0 or x + cw >= w
        if area < 3 or (on_edge and cw <= 3):
            m[lab == i] = 0
    return m


def glyph_vector(cell):
    """Glyphe binarise et recadre, ou None si la case est vide."""
    m = _glyph_mask(cell)
    if m is None or m.sum() < 12:
        return None
    ys, xs = np.nonzero(m)
    m = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return cv2.resize(m.astype(np.float32), GLYPH, interpolation=cv2.INTER_AREA)


def _panel_strength(img, rect, channel):
    """Intensite du canal de couleur du panneau (eclaire = joueur actif)."""
    patch = crop(img, rect).astype(int)
    others = [c for c in range(3) if c != channel]
    dom = patch[..., channel] - patch[..., others].max(axis=-1)
    sel = patch[..., channel][dom > 30]
    return float(np.median(sel)) if sel.size > 40 else 0.0


class DigitReader:
    """Reconnaissance des chiffres du HUD par gabarits appris.

    Part des chiffres integres (captures etiquetees), s'enrichit tout seul aux
    changements de tour, et met de cote les chiffres inconnus pour que
    l'utilisateur les nomme une fois (onglet Chiffres).
    """

    def __init__(self, path, defaults=None):
        self.path = path
        self.defaults = defaults  # chiffres integres, utilises au premier lancement
        self.templates = {}   # chiffre -> liste de vecteurs
        self.unknown = []     # (vecteur, apercu BGR)
        self.load()

    def load(self):
        self._cache_n = -1
        src = self.path if os.path.exists(self.path) else self.defaults
        if src and os.path.exists(src):
            with open(src, encoding="utf-8") as f:
                data = json.load(f)
            self.templates = {d: [np.array(v, dtype=np.float32).reshape(GLYPH[::-1]) for v in vs]
                              for d, vs in data.items()}

    def save(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({d: [v.round(3).ravel().tolist() for v in vs]
                       for d, vs in self.templates.items()}, f)

    def known_digits(self):
        return "".join(sorted(self.templates))

    def add(self, digit, vec):
        vs = self.templates.setdefault(digit, [])
        if all(np.abs(v - vec).mean() > 0.04 for v in vs) and len(vs) < 40:   # place pour d autres sources (console)
            vs.append(vec)
            return True
        return False

    def classify(self, vec):
        # Comparaison a tous les gabarits d'un coup (le cache suit les ajouts).
        n = sum(len(vs) for vs in self.templates.values())
        if not n:
            return None, 1e9
        if getattr(self, "_cache_n", -1) != n:
            self._labels = np.array([d for d, vs in self.templates.items() for _ in vs])
            self._stack = np.stack([v for vs in self.templates.values() for v in vs])
            self._cache_n = n
        dist = np.abs(self._stack - vec).mean(axis=(1, 2))
        i = int(np.argmin(dist))
        best_d, label = float(dist[i]), str(self._labels[i])
        if best_d < 0.10:
            return label, best_d
        # Un peu plus loin (autre eclairage du panneau, image plus floue) : accepte
        # si aucun autre chiffre n'est proche. Pas pour le "1" : toute barre fine
        # (bord du panneau qui glisse) lui ressemble.
        other = dist[self._labels != label]
        second = float(other.min()) if other.size else 1e9
        if best_d < 0.18 and second > best_d * 1.5 and label != "1":
            return label, best_d
        return None, best_d

    def read(self, img, field):
        """Valeur entiere, ou None si un chiffre est inconnu/illisible."""
        text = ""
        for rect in HUD_CELLS[field]:
            cell = crop(img, rect)
            vec = glyph_vector(cell)
            if vec is None:
                if text:
                    return None  # trou au milieu du nombre
                continue
            d, _ = self.classify(vec)
            if d is None:
                if len(self.unknown) < 30 and all(np.abs(u - vec).mean() > 0.06 for u, _ in self.unknown):
                    self.unknown.append((vec, cv2.resize(cell, (42, 48), interpolation=cv2.INTER_NEAREST)))
                return None
            text += d
        return int(text) if text else None

    def bootstrap(self, img, expected):
        """Apprend les chiffres d'un ecran dont les valeurs sont connues."""
        learned = False
        for field, value in expected.items():
            cells = HUD_CELLS[field]
            text = str(value).rjust(len(cells))
            for rect, ch in zip(cells, text):
                if ch == " ":
                    continue
                vec = glyph_vector(crop(img, rect))
                if vec is not None:
                    learned |= self.add(ch, vec)
        if learned:
            self.save()
        return learned


FLASH_RECT = (120, 100, 400, 300)    # zone du flash de fusion / equipement
BATTLE_ART_X = (51, 372)             # fenetres d'illustration en combat (gauche, droite)
ART_Y, ART_SIZE = 140, 214


def equip_glow(img):
    """Halo violet-magenta d'un equipement (5000 a 25000 px selon l'instant ;
    < 3000 sinon avec le HUD affiche)."""
    r = img[60:460, 60:580].astype(np.int16)
    b, g, red = r[..., 0], r[..., 1], r[..., 2]
    return int(((red > 150) & (b > 150) & (g < red - 50) & (g < b - 50)).sum())


SPOILS_RECT = (295, 375, 325, 50)    # etoiles gagnees, a droite de SPOILS (RESULTS OF DUEL)
SPOILS_X0, SPOILS_STEP = 16, 40.33   # position de la 1re etoile dans la zone, pas entre etoiles


def spoils_stars(img):
    """Nombre d'etoiles (starchips) gagnees sur l'ecran RESULTS OF DUEL : 1 (rang D) a 5 (S).
    Icones jaunes de ~26 px a intervalles fixes ; pendant un fondu on en voit moins, jamais plus."""
    hsv = cv2.cvtColor(crop(img, SPOILS_RECT), cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 0] >= 18) & (hsv[..., 0] <= 40) & (hsv[..., 1] > 140) & (hsv[..., 2] > 90)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _, _, st, _ = cv2.connectedComponentsWithStats(m)
    n = 0
    for x, y, w, h, area in st[1:]:
        k = (x - SPOILS_X0) / SPOILS_STEP
        if (220 <= area <= 480 and 20 <= w <= 34 and 20 <= h <= 34 and 6 <= y <= 18
                and abs(k - round(k)) * SPOILS_STEP < 6):
            n += 1
    return min(n, 5)


def white_flash(img):
    """Nombre de pixels quasi blancs au centre (flash de fusion/equipement)."""
    return int((crop(img, FLASH_RECT).min(axis=2) > 225).sum())


def _art_windows(img):
    """Cadres gris des illustrations de grandes cartes : liste (x, y, w, h)."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 1] < 45) & (hsv[..., 2] > 90) & (hsv[..., 2] < 200)).astype(np.uint8)
    m[:120, 450:] = 0  # HUD
    # La compression d'une video/d'un stream coupe parfois le cadre en morceaux : on
    # referme les petites coupures (sans effet sur une capture nette).
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    _, _, st, _ = cv2.connectedComponentsWithStats(m)
    return [tuple(s[:4]) for s in st[1:] if 195 <= s[2] <= 235 and 195 <= s[3] <= 235]


def hand_back(img):
    """Vue rapprochee du choix de la case : la carte qu'on pose reste dans la rangee de la
    main, de dos si elle est posee face cachee (meme taille que sur l'ecran d'orientation).
    VOD DuckStation du 03/12 : 0,83 a 0,87 face cachee, 0,24 a 0,36 face visible, pendant
    toute la vue (~1 s), alors que la fin de l'ecran d'orientation ne dure que 0,1 s."""
    tpl = _orient_refs()[2]
    gray = cv2.cvtColor(img[280:470], cv2.COLOR_BGR2GRAY)
    return float(cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED).max())


def slot_taken(img):
    """Vue rapprochee du choix de la case (main visible en bas) : la barre noire entre le
    terrain et la main affiche le nom de la carte deja posee sous le curseur, et reste vide
    sur une case libre. Une carte jouee sur une case occupee (fusion, remplacement) arrive
    face visible : ce n'est pas une pose face cachee. None hors de cette vue (barre absente).
    ePSXe du 17/12 (pixels > 100) : 0 % sur case vide, 5,2 % pour Umi (nom court), 10,6 % pour
    Skull Knight ; au seuil 180, Umi n'avait que 0,9 % et passait sous le seuil en direct."""
    bar = cv2.cvtColor(img[254:288, 30:610], cv2.COLOR_BGR2GRAY)
    if float(np.median(bar)) > 40:
        return None
    return float((bar > 100).mean()) > 0.01


def board_zoom(img):
    """Vue rapprochee du terrain apres une pose validee : le haut de l'ecran
    (noir pendant le choix de la carte) est rempli par le terrain.
    Video : 0,05 avant, 0,6 a 0,98 apres une pose, 0,06 si la pose est annulee."""
    return float((img[60:150, 100:540].max(axis=2) > 60).mean()) > 0.5


def reveal_card(img):
    """Grande carte revelee apres une fusion/un equipement (a y ~ 127 ; les cartes
    d'un combat sont plus bas, a y ~ 140) : (x, y, illustration, case ATK/DFD) ou None.
    La case ATK/DFD est prise avec 3 px de marge pour la comparer a +-3 px pres."""
    wins = [w for w in _art_windows(img) if 118 <= w[1] <= 134]
    if len(wins) != 1:
        return None
    x, y, w, h = wins[0]
    art = cv2.resize(img[y + 8:y + h - 8, x + 8:x + w - 8], (96, 96),
                     interpolation=cv2.INTER_AREA).astype(np.float32)
    stats = cv2.cvtColor(img[y + 210:y + 264, x + 110:x + 226], cv2.COLOR_BGR2GRAY).astype(np.float32)
    return x, y, art, stats


COUNTING_MIN = 8.0     # ecart de la case ATK/DFD (recalee) au-dela duquel les chiffres defilent


def card_compare(ref, cur):
    """'counting' : meme carte au meme endroit dont l'ATK/DFD defile (equipement) ;
    'same' : meme carte, chiffres fixes ; 'turning' : meme place, carte qui pivote encore ;
    'other' : autre carte ou plus de carte.
    La case ATK/DFD est recalee a +-3 px (une carte bouge parfois d'un pixel, ce qui
    suffirait a faire croire que le texte change). Mesure sur trois videos : meme
    carte fixe <= 2,0 ; ATK qui defile >= 8."""
    if ref is None or cur is None:
        return "other"
    if abs(ref[0] - cur[0]) > 4 or abs(ref[1] - cur[1]) > 4:
        # Reference prise pendant que la carte arrivait (y ~ 120, posee a y ~ 127 : Megamorph sur
        # Stone D., VOD DuckStation du 03/12) : la suite est comparee a sa place finale.
        return "turning"
    if ref[3].shape != (54, 116) or cur[3].shape != (54, 116):
        return "other"
    # Meme illustration : < 1,3 sur une capture nette, jusqu'a 4,1 sur un stream compresse.
    art = float(np.abs(ref[2] - cur[2]).mean())
    if art > 10.0:
        # Meme place, illustration tres differente : la carte finit de pivoter (reference
        # prise penchee ; 17 a 18 sur les Megamorph de la video d'Aifo0s du 24/11).
        return "turning"
    if art > 4.5:
        # Meme place, illustration qui change encore : la carte finit de s'eclaircir apres le
        # flash (Kairyu-Shin, Thunder Dragon, VOD du 09/12 : 7,6 a la 2e image). Nouvelle
        # reference ; "other" seulement quand la carte a disparu.
        return "turning"
    inner = ref[3][3:-3, 3:-3]
    r = cv2.matchTemplate(cur[3], inner, cv2.TM_SQDIFF)
    d = float(np.sqrt(r.min() / inner.size))
    # 5 a 6,3 sur des fusions (carte qui finit de se poser : Flower Wolf, Twin-headed Thunder
    # Dragon), 13,2 a 14,6 sur 15 equipements d'une VOD DuckStation : seuil 8.
    return "counting" if d >= COUNTING_MIN else "same"


def reveal_art(img):
    """Illustration (48x48) de la grande carte revelee apres une fusion ou un
    equipement, ou None."""
    wins = _art_windows(img)
    if len(wins) != 1:
        return None
    x, y, w, h = wins[0]
    return cv2.resize(img[y + 8:y + h - 8, x + 8:x + w - 8], (48, 48),
                      interpolation=cv2.INTER_AREA).astype(np.float32)


def battle_cards(img):
    """En combat (2 grandes cartes a gauche/droite) : liste des cotes presents."""
    sides = []
    for x, y, w, h in _art_windows(img):
        if abs(y - ART_Y) < 12:
            if abs(x - BATTLE_ART_X[0]) < 15:
                sides.append("left")
            elif abs(x - BATTLE_ART_X[1]) < 15:
                sides.append("right")
    return sides


def card_flash(img, side="left"):
    """Illustration de la carte de combat blanchie par le flash d'une destruction."""
    x = BATTLE_ART_X[0 if side == "left" else 1]
    art = img[ART_Y:ART_Y + ART_SIZE, x:x + ART_SIZE]
    return float((art.min(axis=2) > 210).mean()) > 0.2


def card_in_defense(img, side):
    """Le texte de la stat active est noir : DFD plus sombre que ATK = defense."""
    x = BATTLE_ART_X[0 if side == "left" else 1]
    atk = img[378:395, x + 110:x + 213].max(axis=2)
    dfd = img[405:423, x + 110:x + 213].max(axis=2)
    return int((dfd < 70).sum()) > int((atk < 70).sum()) + 20


def _frame_colors(region):
    r = region.astype(int)
    b, g, red = r[..., 0], r[..., 1], r[..., 2]
    green = float(((g > red + 30) & (g > b + 20)).mean())
    magenta = float(((red > g + 50) & (b > g + 20)).mean())
    return green, magenta


def trap_card_right(img):
    """En combat, la carte de droite est un piege (cadre magenta). Le bandeau du nom
    doit etre magenta lui aussi : une illustration violette (Fire Reaper) qui s'illumine
    pendant le coup depasse le seuil sur la carte entiere, jamais sur le bandeau."""
    return (_frame_colors(img[40:470, 345:620])[1] > 0.2
            and _frame_colors(img[48:80, 365:600])[1] > 0.6)


def magic_card_shown(img):
    """Grande carte magie (cadre vert, souvent en rotation) : la zone verte
    forme un bloc plus haut que large. Un terrain Foret/Prairie donne une large
    bande, les cartes de la main sont petites."""
    full = img.astype(np.int16)
    green = (full[..., 1] > full[..., 2] + 30) & (full[..., 1] > full[..., 0] + 20)
    # Sur un terrain vert (Foret, Prairie) la carte se confond avec le terrain :
    # au-dessus du terrain (fond noir), seule la carte est verte, en bloc central,
    # et son illustration (en dessous du cadre vert) ne l'est pas. Camera
    # reculee : le terrain, lui, reste vert jusqu'en bas.
    band = green[60:130]
    if (band[:, 200:440].mean() > 0.5
            and np.r_[band[:, 90:160].ravel(), band[:, 480:550].ravel()].mean() < 0.15
            and green[150:200, 200:440].mean() < 0.35):
        return True
    m = green[120:, 100:540].astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    _, _, st, _ = cv2.connectedComponentsWithStats(m)
    parts = [s for s in st[1:] if s[4] > 2500]
    if not parts:
        return False
    x0 = min(s[0] for s in parts)
    y0 = min(s[1] for s in parts)
    x1 = max(s[0] + s[2] for s in parts)
    y1 = max(s[1] + s[3] for s in parts)
    w, h = x1 - x0, y1 - y0
    return h >= 200 and h >= w and sum(s[4] for s in parts) > 12000


def card_burning(img, side):
    """Flammes (jaune/blanc tres lumineux) sur la carte."""
    x = BATTLE_ART_X[0 if side == "left" else 1]
    region = img[60:470, max(0, x - 40):x + 260]
    hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
    fire = (hsv[..., 2] > 200) & (hsv[..., 0] < 35) & (hsv[..., 1] > 90)
    return float(fire.mean()) > 0.10


# Panneau eteint (joueur pas actif) : bleu 65 a 99, rouge 80 a 82 selon la source
# (ePSXe, stream, PS2). Les seuils de couleur seuls (90 / 80) tombent pile sur ces
# valeurs : un demi-pixel de cadrage suffit a faire disparaitre le HUD. Plus bas, un
# terrain violet (DARK) passe pour les panneaux : un seuil bas n'est donc admis que si
# la forme des etiquettes COM / YOU est reconnue.
PANEL_MIN = 55
_HUD_LABELS = None


def hud_panels(img):
    """Panneaux COM (bleu) et YOU (rouge) visibles, sans regarder l'encadre FIELD."""
    # Panneau YOU eteint (tour du COM) : 80 a 82 sur ePSXe, 78 a 80 sur DuckStation passe par
    # un stream (djrexx76400, 02/12) : a 80, le HUD disparaissait pendant tout le tour du COM
    # (tours non comptes, duels coupes en morceaux).
    return _panel_strength(img, COM_PANEL, 0) > 90 and _panel_strength(img, YOU_PANEL, 2) > 70


def hud_labels(img, pad=5):
    """Forme des etiquettes COM / YOU (lettres et cadres blancs), panneaux eclaires ou non :
    >= 0,85 HUD a sa place, <= 0,3 sinon (sur 7 videos)."""
    global _HUD_LABELS
    if _HUD_LABELS is None:
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        ref = cv2.imread(os.path.join(base, "assets", "hud_labels.png"), cv2.IMREAD_GRAYSCALE)
        _HUD_LABELS = ref.astype(np.float32) if ref is not None else False
    if _HUD_LABELS is False:
        return 0.0
    reg = img[42 - pad:92 + pad, 494 - pad:552 + pad].min(axis=2).astype(np.float32)
    return float(cv2.matchTemplate(reg, _HUD_LABELS, cv2.TM_CCOEFF_NORMED).max())


def hud_solid(img):
    """HUD net : panneaux bien colores et encadre FIELD visible. C'est seulement sur
    un tel HUD que les chiffres sont appris (une image en fondu en apprendrait de faux)."""
    if not hud_panels(img):
        return False
    # Encadre "FIELD" bleu marine en haut a gauche (absent des decors bleu/rouge).
    box = img[40:92, 28:132].astype(int)
    navy = ((box[..., 0] > box[..., 2] + 30) & (box[..., 0] > box[..., 1] + 15)).mean()
    # Peu de bleu marine : il faut aussi le texte blanc "FIELD" (~4 %). Le film d'intro
    # (oeil bleu et orange, joue au demarrage et sur l'ecran titre inactif) n'en a pas.
    return navy > 0.25 and (navy > 0.5 or (box.min(axis=2) > 170).mean() > 0.005)


def hud_present(img):
    """Le panneau LP/cartes du duel est-il a l'ecran ?"""
    if hud_solid(img):
        return True
    # Panneau eteint un peu sombre, encadre FIELD avec un nom de terrain (FOREST, DARK...)
    # ou blanchi par un flash : il faut les etiquettes COM / YOU bien reconnues.
    return (_panel_strength(img, COM_PANEL, 0) > PANEL_MIN and _panel_strength(img, YOU_PANEL, 2) > PANEL_MIN
            and hud_labels(img) >= 0.8)


def active_player(img):
    """'you', 'com' ou None, d'apres le panneau eclaire."""
    blue = _panel_strength(img, COM_PANEL, 0) / 205.0
    red = _panel_strength(img, YOU_PANEL, 2) / 193.0
    if min(blue, red) <= 0:
        return None
    if red > blue * 1.35:
        return "you"
    if blue > red * 1.35:
        return "com"
    return None


# --- Ecrans appris (mode apprentissage) --------------------------------------

class ScreenTemplate:
    def __init__(self, name, action, rect, image, threshold=0.85, pad=6):
        self.name = name
        self.action = action
        self.rect = tuple(rect)
        self.image = image          # BGR, deja recadre dans l'image normalisee
        self.threshold = threshold
        self.pad = pad              # decalage tolere autour de la zone (pixels)
        self.gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        self.mean_color = image.mean((0, 1))
        x, y, w, h = self.rect
        # Grande zone de recherche : on cherche a demi-resolution (4x plus rapide).
        self.half = (w + 2 * pad) * (h + 2 * pad) > 15000 and min(w, h) >= 24
        self.gray_half = cv2.resize(self.gray, (w // 2, h // 2), interpolation=cv2.INTER_AREA)

    def score(self, img, prep=None):
        """prep : prepare(img), pour ne convertir l'image qu'une fois par image."""
        x, y, w, h = self.rect
        pad = self.pad
        # Pre-test tres rapide : couleur moyenne a la place prevue trop differente, ce n'est
        # pas cet ecran (sur 27 000 images de runs, les vrais ecrans restent a 40 au plus).
        if pad <= 20 and max(abs(a - b) for a, b in zip(cv2.mean(img[y:y + h, x:x + w])[:3], self.mean_color)) > 60:
            return 0.0
        gray, gray_half = prep if prep is not None else prepare(img)
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
        if self.half:
            region = gray_half[y0 // 2:y1 // 2, x0 // 2:x1 // 2]
            tpl = self.gray_half
        else:
            region = gray[y0:y1, x0:x1]
            tpl = self.gray
        if region.shape[0] < tpl.shape[0] or region.shape[1] < tpl.shape[1]:
            return 0.0
        res = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
        _, best, _, (bx, by) = cv2.minMaxLoc(res)
        if self.half:
            bx, by = bx * 2 + (x0 % 2), by * 2 + (y0 % 2)
        # Couleur moyenne : evite qu'un ecran de meme forme mais d'une autre teinte matche.
        found = img[y0 + by:y0 + by + h, x0 + bx:x0 + bx + w]
        if found.size == 0:
            return 0.0
        color_ok = np.abs(np.array(cv2.mean(found)[:3]) - self.mean_color).max() < 40   # cv2 : 100x numpy
        return float(best) if color_ok else 0.0

    def matches(self, img, prep=None):
        return self.score(img, prep) >= self.threshold


def prepare(img):
    """Image en gris, pleine et demi-resolution (partagees par tous les gabarits)."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return gray, cv2.resize(gray, (W // 2, H // 2), interpolation=cv2.INTER_AREA)


class TemplateLibrary:
    def __init__(self, folder):
        self.folder = folder
        self.items = []
        self.load()

    def load(self):
        self.items = []
        index = os.path.join(self.folder, "index.json")
        if not os.path.exists(index):
            return
        with open(index, encoding="utf-8") as f:
            for e in json.load(f):
                img = cv2.imread(os.path.join(self.folder, e["file"]))
                if img is not None:
                    self.items.append(ScreenTemplate(e["name"], e["action"], e["rect"], img,
                                                     e.get("threshold", 0.85), e.get("pad", 6)))

    def save(self):
        os.makedirs(self.folder, exist_ok=True)
        entries = []
        for i, t in enumerate(self.items):
            fname = f"t{i:02d}_{t.action}.png"
            cv2.imwrite(os.path.join(self.folder, fname), t.image)
            entries.append({"name": t.name, "action": t.action, "rect": list(t.rect),
                            "file": fname, "threshold": t.threshold, "pad": t.pad})
        with open(os.path.join(self.folder, "index.json"), "w", encoding="utf-8") as f:
            json.dump(entries, f, indent=1, ensure_ascii=False)

    def add(self, name, action, rect, img, threshold=0.85, pad=6):
        t = ScreenTemplate(name, action, rect, crop(img, rect).copy(), threshold, pad)
        self.items.append(t)
        self.save()
        return t

    def remove(self, index):
        del self.items[index]
        for f in os.listdir(self.folder):
            if f.endswith(".png"):
                os.remove(os.path.join(self.folder, f))
        self.save()

    def matching(self, img, prep=None, skip=()):
        """skip : actions a ne pas chercher sur cette image (impossibles a ce moment)."""
        prep = prep if prep is not None else prepare(img)
        return [t for t in self.items if t.action not in skip and t.matches(img, prep)]
