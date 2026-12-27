"""Lecture des ecrans de construction du deck.

Ecran DECK  : 8 lignes "position (01..40) + numero de carte (001..722)",
              compteur du deck sous le titre DECK, ligne du curseur bordee de blanc.
Ecran CHEST : 8 lignes "numero de carte" + deux cases a droite : exemplaires
              dans le coffre / dans le deck, ligne du curseur bordee d'orange.
"""

import json
import os
import threading
from collections import Counter

import cv2
import numpy as np

ROW_Y0, ROW_STEP, ROWS = 84, 47, 8
CELL_W, CELL_H = 13, 16
DECK_POS_X = (34, 50)
DECK_ID_X = (74, 90, 106)
DECK_COUNT_CELLS = ((522, 51), (538, 51))
CHEST_COUNT_CELLS = ((572, 42), (588, 42))   # cartes dans le deck, en haut a droite du coffre
CHEST_ID_X = (10, 26, 42)
BOX_DY, BOX_IN_CHEST_X, BOX_IN_DECK_X, BOX_W = 16, 558, 596, 14
GLYPH = (8, 12)
DECK_SIZE = 40
DOUBT_READS = 20          # 1 ou 2 lignes differentes, compteur inchange : lectures avant de les croire (~0,35 s)


def row_y(r):
    return ROW_Y0 + ROW_STEP * r


def _norm(mask):
    """Glyphe recadre sur ses pixels allumes, ramene en 8x12 (appels OpenCV : rapide)."""
    if cv2.countNonZero(mask) < 6:
        return None
    x, y, w, h = cv2.boundingRect(mask)
    return cv2.resize(mask[y:y + h, x:x + w].astype(np.float32), GLYPH, interpolation=cv2.INTER_AREA)


def white_glyph(c):
    """Chiffre blanc sur fond sombre : lignes de l'ecran DECK (seuil fixe)."""
    return _white(c.min(axis=2))


def white_glyph_rel(c):
    """Chiffre clair, seuil relatif : compteur du deck et numeros du coffre (la
    ligne sous le curseur du coffre a des chiffres estompes)."""
    return _white_rel(c.min(axis=2))   # le cadre orange du curseur a un canal bleu faible


# Memes calculs a partir du minimum des 3 couleurs, calcule une fois par image.
def _white(g):
    return _norm((g > 140).astype(np.uint8))


def _white_rel(g):
    top = int(g.max())
    if top < 90:
        return None
    return _norm((g > min(140, top * 0.6)).astype(np.uint8))


ON_MIN = {white_glyph: _white, white_glyph_rel: _white_rel}


def dark_glyph(c):
    """Chiffre sombre sur case claire (exemplaires coffre / deck). Sur la ligne
    du curseur, la bordure orange (et le trait sombre dessous) passe en bas de
    la case : on coupe a partir de cette bande."""
    m = (c.max(axis=2) < 100).astype(np.uint8)
    c16 = c.astype(np.int16)
    orange = (c16[..., 2] > 130) & (c16[..., 2] > c16[..., 0] + 50)
    rows = np.nonzero(orange.mean(axis=1) > 0.4)[0]
    if rows.size:
        m[rows[0]:] = 0
    return _norm(m)


# Recherche a +-2 px, les positions les plus proches d'abord (0, 0 compris : seuil plus large).
JITTER = sorted(((dx, dy) for dy in range(-2, 3) for dx in range(-2, 3)),
                key=lambda d: (abs(d[0]) + abs(d[1]), d))
NEAR = 9                  # (0, 0) et les 8 positions a 1 px (dont les diagonales)
# Rien de ressemblant a un chiffre a 1 px pres : on abandonne (ligne qui defile, case vide).
# Sur 4081 chiffres lus apres recherche (videos, captures, defilement R1), le meilleur
# score a 1 px pres n'a jamais depasse 0,31.
GIVE_UP = 0.35


class Digits:
    def __init__(self, path, glyph_fn):
        self.glyph_fn = glyph_fn
        self._stack = None
        self._cache = None
        self._tls = threading.local()
        self.vecs, self.labels = [], []
        if os.path.exists(path):
            data = np.load(path)
            self.vecs = list(data["vecs"].astype(np.float32))
            self.labels = [str(x) for x in data["labels"]]

    def _min_img(self, img):
        """Minimum des 3 couleurs de toute l'image, calcule une fois par image."""
        cache = self._cache       # (image, minimum) : echange d'un bloc, sur entre fils
        if cache is None or cache[0] is not img:
            b, g, r = cv2.split(img)
            cache = self._cache = (img, cv2.min(cv2.min(b, g), r))
        return cache[1]

    def _at(self, img, x, y, w, h, fn):
        """Case (x, y) de l'image : distance au gabarit le plus proche."""
        fast = ON_MIN.get(fn)
        if fast is not None:
            return self._nearest_vec(fast(self._min_img(img)[y:y + h, x:x + w]))
        return self._nearest(img[y:y + h, x:x + w], fn)

    def _nearest(self, c, fn):
        return self._nearest_vec(fn(c))

    def _nearest_vec(self, vec):
        if vec is None or not self.vecs:
            return None, 9.0
        if self._stack is None:
            self._stack = np.ascontiguousarray(np.stack(self.vecs).reshape(len(self.vecs), -1))
        # Distance moyenne a tous les gabarits d'un coup (tampon propre a chaque fil).
        buf = getattr(self._tls, "buf", None)
        if buf is None:
            buf = self._tls.buf = np.empty_like(self._stack)
        d = np.abs(np.subtract(self._stack, vec.reshape(-1), out=buf), out=buf).sum(axis=1)
        d /= self._stack.shape[1]
        i = int(np.argmin(d))
        return self.labels[i], float(d[i])

    def classify(self, c):
        ch, d = self._nearest(c, self.glyph_fn)
        return ch if d < 0.12 else None

    def classify_at(self, img, x, y, w, h):
        """Lecture directe ; si elle echoue (image floue d'un stream, capture d'une
        autre taille), on cherche a +-2 px et avec un seuil relatif, avec un seuil
        un peu plus large. Verifie sur deux videos de stream : 24 lignes sur 24."""
        ch, d = self._at(img, x, y, w, h, self.glyph_fn)
        if d < 0.12:
            return ch
        # Positions les plus proches d'abord ; arret des qu'un chiffre est sur (meme seuil
        # que la lecture directe), ou des que rien n'y ressemble a 1 px pres.
        best = (None, 9.0)
        fns = (self.glyph_fn, white_glyph_rel) if self.glyph_fn is white_glyph else (self.glyph_fn,)
        for offsets in (JITTER[:NEAR], JITTER[NEAR:]):
            for fn in fns:
                for dx, dy in offsets:
                    if y + dy < 0 or x + dx < 0:
                        continue
                    r = self._at(img, x + dx, y + dy, w, h, fn)
                    if r[1] < best[1]:
                        best = r
                        if best[1] < 0.12:
                            return best[0]
            if best[1] > GIVE_UP:
                return None
        return best[0] if best[1] < 0.17 else None

    def read(self, img, cells, w=CELL_W, h=CELL_H):
        text = ""
        for x, y in cells:
            ch = self.classify_at(img, x, y, w, h)
            if ch is None:
                return None
            text += ch
        return int(text)


NAME_X_DECK, NAME_X_CHEST, NAME_DY = 133, 70, 3    # nom de la carte dans une ligne


class NameCheck:
    """Controle du numero lu par le nom ecrit a cote (meme police que l'ecran Free Duel).
    Un chiffre mal lu (Saggi the Dark Clown 034 -> Dark Magician 035 ; 191 LaLa Li-oon ->
    192 Key Mace) donne une carte dont le nom ne correspond pas : on prend alors le
    numero a un chiffre pres dont le nom correspond."""

    OK, BETTER, MARGIN = 0.25, 0.22, 0.12
    CHARS = 12                    # 12 premieres lettres : assez pour departager

    def __init__(self, glyph_path, db):
        import opponents
        self.op = opponents
        self.reader = opponents.NameReader(glyph_path)
        self.db = db
        self._cache = {}

    def _prep_mid(self, line):
        """Seuil a mi-chemin fond / lettres : lettres pales d'un stream ou de la ligne du curseur."""
        line = line.astype(np.float32)
        t = max(60.0, (float(np.median(line)) + float(np.percentile(line, 99.5))) / 2)
        return np.clip((line - 0.6 * t) / (0.4 * t), 0, 1), (line >= t).astype(np.uint8)

    def _cells(self, line):
        out = []
        for prep in (self.op._prepare, self._prep_mid):
            soft, lit = prep(line)
            out.append([[g for g in (self.op._cell(soft, lit, k, dx) for dx in (0, -1, 1)) if g is not None]
                        for k in range(self.CHARS)])
        return out

    def _cost(self, cells, cid):
        name = self.db.name(cid)[:self.CHARS]
        if not name or name.startswith("#"):
            return 9.0
        return min(sum(self.reader._cost(c[k], ch) for k, ch in enumerate(name)) / len(name) for c in cells)

    def fix(self, img, x, y, cid):
        line = img[y:y + self.op.CELL_H, x:x + int(self.op.PITCH * (self.CHARS + 1)) + 2].min(axis=2)
        key = (cid, x, line.tobytes())
        if key in self._cache:
            return self._cache[key]
        # Chemin rapide (presque toujours suffisant) : seuil habituel, case a sa place.
        soft, lit = self.op._prepare(line)
        quick = [[g] if (g := self.op._cell(soft, lit, k)) is not None else [] for k in range(self.CHARS)]
        c0 = self._cost([quick], cid)
        best = cid
        if c0 > self.OK:
            cells = self._cells(line)
            c0 = self._cost(cells, cid)
        if c0 > self.OK:
            s = "%03d" % cid
            alts = [int(s[:p] + ch + s[p + 1:]) for p in range(3) for ch in "0123456789" if ch != s[p]]
            alts = [a for a in alts if 1 <= a <= 722 and a in self.db.cards]
            if alts:
                c1, alt = min((self._cost(cells, a), a) for a in alts)
                if c1 <= self.BETTER and c1 <= c0 - self.MARGIN:
                    best = alt
        if len(self._cache) > 4000:
            self._cache.clear()
        self._cache[key] = best
        return best


def deck_rows(img, digits, names=None):
    """{ligne: (position, numero)} coherents (positions consecutives)."""
    rows = {}
    for r in range(ROWS):
        y = row_y(r)
        pos = digits.read(img, [(x, y) for x in DECK_POS_X])
        cid = digits.read(img, [(x, y) for x in DECK_ID_X])
        if pos and cid and 1 <= pos <= DECK_SIZE and 1 <= cid <= 722:
            if names is not None:
                cid = names.fix(img, NAME_X_DECK, y + NAME_DY, cid)
            rows[r] = (pos, cid)
    if not rows:
        return {}
    offsets = [pos - r for r, (pos, _) in rows.items()]
    top = max(set(offsets), key=offsets.count)
    return {r: pc for r, pc in rows.items() if pc[0] - r == top}


SORT_ICONS_X0, SORT_ICONS_STEP, SORT_ICONS_Y = 232, 36.5, (24, 50)   # 7 icones du bouton ORDER


def deck_sort(img):
    """Tri choisi sur l'ecran DECK (bouton ORDER) : indice de l'icone allumee (0 = NO.), ou None.
    Icone allumee ~70-80, eteintes ~15 (minimum des 3 couleurs le plus haut de chaque case)."""
    y0, y1 = SORT_ICONS_Y
    s = [float(img[y0:y1, int(SORT_ICONS_X0 + SORT_ICONS_STEP * k) - 12:int(SORT_ICONS_X0 + SORT_ICONS_STEP * k) + 12]
               .max(axis=2).mean()) for k in range(7)]
    k = int(np.argmax(s))
    second = max(v for i, v in enumerate(s) if i != k)
    return k if s[k] - second >= 25 else None


def deck_count(img, digits):
    return digits.read(img, DECK_COUNT_CELLS)


def chest_count(img, digits):
    return digits.read(img, CHEST_COUNT_CELLS)


def _edge_highlight(img, test, minimum):
    scores = []
    for r in range(ROWS):
        y = row_y(r) - 4
        reg = img[y:y + 38, 600:640].astype(np.int16)
        scores.append(int(test(reg).sum()))
    r = int(np.argmax(scores))
    return r if scores[r] > minimum else None


def deck_highlight(img):
    """Ligne du curseur sur l'ecran DECK (bordure blanc-bleu)."""
    return _edge_highlight(img, lambda g: (g.min(axis=2) > 150) & (g[..., 0] > g[..., 2]), 30)


def chest_highlight(img):
    """Ligne du curseur sur l'ecran CHEST (bordure orange)."""
    return _edge_highlight(img, lambda g: (g[..., 2] > 170) & (g[..., 1] > 70) & (g[..., 1] < 170)
                           & (g[..., 0] < 90), 80)


def chest_rows(img, digits, box_digits, names=None):
    """{ligne: (numero, exemplaires dans le coffre, exemplaires dans le deck)}.
    digits : gabarits des numeros du coffre (police un peu differente du deck)."""
    rows = {}
    for r in range(ROWS):
        y = row_y(r)
        cid = digits.read(img, [(x, y) for x in CHEST_ID_X])
        if not cid or not 1 <= cid <= 722:
            continue
        if names is not None:
            cid = names.fix(img, NAME_X_CHEST, y + NAME_DY, cid)
        in_chest = box_digits.read(img, [(BOX_IN_CHEST_X, y + BOX_DY)], w=BOX_W)
        in_deck = box_digits.read(img, [(BOX_IN_DECK_X, y + BOX_DY)], w=BOX_W)
        rows[r] = (cid, in_chest, in_deck)
    return rows


class DeckWatcher:
    """Composition du deck et ajouts/retraits, a partir des ecrans DECK et CHEST.

    Trois signaux, croises pour ne jamais compter deux fois un changement :
    - CHEST : la case "dans le deck" de chaque ligne visible donne le nombre
      exact d'exemplaires ; s'il differe de ce qu'on sait du deck -> ajout/retrait.
    - DECK : une page deja vue qui reapparait decalee d'un cran -> la carte
      disparue a ete retiree (ou celle apparue ajoutee).
    - DECK : le compteur baisse de 1 -> la carte sous le curseur est retiree.
    Les positions 1..40 lues (et recalees a chaque changement) fixent le deck.
    Chaque lecture doit etre identique sur 2 images de suite (defilement, clignotement).
    Pendant un defilement (R1 : la liste glisse en continu), la page entiere ne se
    repete jamais : une ligne (position, carte) lue a l'identique sur 2 images de
    suite remplit alors une position encore inconnue (sans ajout ni retrait)."""

    def __init__(self):
        self.deck = Counter()     # numero -> exemplaires (meilleure connaissance)
        self.known = set()        # cartes dont le nombre dans le deck est sur
        self.chest_seen = {}      # numero -> (tic, exemplaires lus sur l'ecran CHEST)
        self.slot_tick = {}       # numero -> tic de sa derniere lecture sur l'ecran DECK
        self.complete = False     # deck entierement lu au moins une fois
        self.added = []
        self.removed = []
        self.count = None         # compteur affiche sur l'ecran DECK
        self.slots = {}           # position -> numero (ecran DECK, recale)
        self.seen_at = {}         # numero -> derniere observation (tic)
        self.tick = 0
        self._prev = None
        self._prev_rows = set()   # lignes (position, carte) de l'image DECK precedente
        self._sort = None         # tri de la liste (bouton ORDER)
        self._deck_hl_card = None
        self._chest_hl_card = None
        self._chest_rows = {}     # lignes du coffre de la derniere lecture stable
        self._chest_low = 0       # lectures stables d'un compteur plus bas (impossible dans le coffre)
        self._chest_count_seen = False   # compteur du coffre deja lu sur cette source
        self._doubt = (None, 0)   # (lignes douteuses, nombre de lectures de suite)

    def reset(self):
        self.__init__()

    def _stable(self, key, value):
        same = self._prev == (key, value)
        self._prev = (key, value)
        if same:
            self.tick += 1
        return same

    def _seen(self, cid):
        self.seen_at[cid] = self.tick

    def _drop_doubtful(self, visible, count):
        """Retire de `visible` une ligne ou deux qui changent seules : compteur du deck inchange et
        reste de la page a sa place, donc ni ajout ni retrait, mais un chiffre mal lu (034 lu 035,
        la carte d'en dessous, comptait un retrait et decalait tout le deck). Si la meme lecture
        dure, c'est l'ancienne qui etait fausse : la carte est remplacee, sans ajout ni retrait."""
        old = {p: self.slots[p] for p in visible if p in self.slots}
        odd = {p: visible[p] for p in old if old[p] != visible[p]}
        if odd and len(odd) <= 2 and len(old) - len(odd) >= 4 and count is None and self.count is not None:
            for p in odd:                 # compteur illisible sur cette image : on attend la suivante
                del visible[p]
            return
        if (not odd or len(odd) > 2 or len(old) - len(odd) < 4
                or count is None or count != self.count):
            self._doubt = (None, 0)
            return
        n = self._doubt[1] + 1 if self._doubt[0] == odd else 1
        self._doubt = (odd, n)
        if n < DOUBT_READS:
            for p in odd:
                del visible[p]
            return
        self._doubt = (None, 0)
        for p, cid in odd.items():
            self.slots[p] = cid
            self.deck[old[p]] = max(0, self.deck[old[p]] - 1)
            self.deck[cid] += 1

    def forget_positions(self):
        """Deck verrouille puis deverrouille : il a pu changer dans le jeu entre-temps. Les cartes
        connues restent, mais positions et compteur sont a relire (comparer avec les anciens
        donnerait de faux ajouts / retraits)."""
        self.slots, self.count, self.complete = {}, None, False
        self._deck_hl_card = self._chest_hl_card = None
        self._chest_rows, self._chest_low = {}, 0
        self._doubt = (None, 0)
        self.other_frame()

    def _apply(self, kind, cid, n=1):
        """Enregistre n ajouts/retraits de cid et met le deck a jour."""
        events = []
        self._seen(cid)
        for _ in range(n):
            if kind == "+":
                self.deck[cid] += 1
                self.added.append(cid)
            else:
                self.deck[cid] = max(0, self.deck[cid] - 1)
                self.removed.append(cid)
            events.append((kind, cid))
        return events

    def _check_complete(self):
        # Toutes les positions de 1 au compteur affiche lues (40, ou moins juste apres
        # un retrait) : composition exacte du deck.
        n = self.count
        if n and 1 <= n <= DECK_SIZE and all(p in self.slots for p in range(1, n + 1)):
            self.slots = {p: c for p, c in self.slots.items() if p <= n}
            self.deck = Counter(self.slots[p] for p in range(1, n + 1))
            self.known = set(self.deck)
            self.complete = True

    def deck_frame(self, img, digits, count_digits, names=None):
        # Tri change (bouton ORDER) : les memes cartes changent de position. Les positions
        # connues ne valent plus rien ; sans ca, les deux ordres se melangeaient (cartes
        # comptees deux fois, d'autres perdues : 4 Oscillo Hero au lieu de 2 sur une video).
        mode = deck_sort(img) if img is not None else None
        if mode is not None:
            if self._sort is not None and mode != self._sort:
                self.slots = {}
                self._prev_rows = set()
            self._sort = mode
        rows = deck_rows(img, digits, names) if names is not None else deck_rows(img, digits)
        count = deck_count(img, count_digits)
        hl = deck_highlight(img)
        lines = set(rows.values())
        prev = self._prev_rows
        confirmed, self._prev_rows = lines & prev, lines
        shown = {pos for pos, _ in lines}
        if (len(prev) == ROWS and len(confirmed) >= ROWS - 2
                and all(line in lines for line in prev if line[0] in shown)):
            # Page entiere affichee une seule image (R1 des l'arrivee sur l'ecran) : l'image
            # suivante, decalee d'1 ou 2 lignes, confirme toutes les lignes encore visibles
            # -> celles qui viennent de sortir de l'ecran sont sures aussi.
            confirmed = prev
        if not self._stable("deck", (tuple(sorted(rows.items())), count, hl)):
            # Defilement : lignes confirmees sur 2 images, positions encore inconnues seulement.
            new = {pos: cid for pos, cid in confirmed if pos not in self.slots}
            if new:
                self.slots.update(new)
                self._note_visible(new)
                self._check_complete()
            return []
        events = []
        visible = dict(rows.values())
        self._drop_doubtful(visible, count)
        # Page deja vue mais decalee d'un cran ?
        for pos in sorted(visible):
            old = self.slots.get(pos)
            if old is None or old == visible[pos]:
                continue
            if self.slots.get(pos + 1) == visible[pos]:
                # Tout est remonte : 'old' a quitte le deck (s'il n'est pas deja compte).
                if not self.known or old not in self.known or self.deck[old] > 0:
                    events += self._apply("-", old)
                self.slots = {p - (p > pos): c for p, c in self.slots.items() if p != pos}
            elif visible.get(pos + 1) == old:
                events += self._apply("+", visible[pos])
                self.slots = {p + (p >= pos): c for p, c in self.slots.items()}
            else:
                self.slots = {}   # liste retriee ou lecture inattendue : on relit
            break
        if count is not None:
            if self.count is not None and count == self.count - 1 and self._deck_hl_card and not events:
                events += self._apply("-", self._deck_hl_card)
            self.count = count
        if hl is not None and hl in rows:
            self._deck_hl_card = rows[hl][1]
        self.slots.update(visible)
        self._note_visible(visible)
        self._check_complete()
        return events

    def _note_visible(self, visible):
        for cid in visible.values():
            self.slot_tick[cid] = self.tick
        for cid in visible.values():
            self._seen(cid)
            if self.deck[cid] == 0:
                self.deck[cid] = 1    # carte vue dans le deck : au moins un exemplaire
        # Exemplaires multiples vus dans une meme lecture de la liste (positions
        # recalees) : 3 positions avec la meme carte = au moins 3 exemplaires.
        for cid, n in Counter(self.slots.values()).items():
            if n > self.deck[cid]:
                self.deck[cid] = n

    def chest_frame(self, img, digits, box_digits, count_digits=None, names=None):
        """Coffre : seuls les AJOUTS comptent (retraits : ecran DECK uniquement).
        Le compteur du deck (en haut a droite) monte de 1 : la carte sous le curseur
        est ajoutee. Elle est lue juste avant, tant que sa ligne est claire : une carte
        dont le dernier exemplaire part dans le deck est grisee, et ses chiffres pales
        se lisent mal (332 -> 333, 203 -> 303, 160 -> 150 sur une video de stream).
        Compteur illisible : repli sur la case "dans le deck" de chaque ligne."""
        rows = chest_rows(img, digits, box_digits, names) if names is not None else chest_rows(img, digits, box_digits)
        hl = chest_highlight(img)
        count = chest_count(img, count_digits) if count_digits is not None else None
        if not self._stable("chest", (tuple(sorted(rows.items())), hl, count)):
            return []
        events = []
        if count is not None and 1 <= count <= DECK_SIZE:
            self._chest_count_seen = True
            if self.count is not None and count == self.count + 1:
                cid = self._added_card(rows, hl)
                if cid is not None:
                    events += self._apply("+", cid)
                    self.slots = {}   # position inconnue : la liste devra etre relue
            elif self.count is not None and count > self.count:
                # Compteur qui saute de plusieurs cartes (ajouts rapides, ou compteur pas lu
                # entre deux) : on ne sait pas quelles cartes ont ete ajoutees. Une video
                # donnait 6 exemplaires de la carte du curseur au lieu de 6 cartes differentes.
                # Seules comptent les lignes visibles dont la case "dans le deck" a monte ;
                # le reste sera retrouve en relisant la liste du deck.
                prev = self._chest_rows
                for i, (cid, _in_chest, in_deck) in rows.items():
                    if (i in prev and prev[i][0] == cid and in_deck is not None and prev[i][2] is not None
                            and in_deck > prev[i][2]):
                        events += self._apply("+", cid, in_deck - prev[i][2])
                self.slots = {}
            # Le compteur ne baisse pas dans le coffre : une baisse isolee est une
            # mauvaise lecture (sinon un ajout serait compte deux fois).
            if self.count is None or count >= self.count:
                self.count, self._chest_low = count, 0
            else:
                self._chest_low += 1
                if self._chest_low >= 10:
                    self.count, self._chest_low = count, 0
        elif not self._chest_count_seen:
            # Compteur jamais lu (autre source) : repli sur les cases. Compteur deja lu
            # mais pas sur cette image (clignotement, defilement) : on attend la suivante.
            for cid, _, in_deck in rows.values():
                if in_deck is None:
                    continue
                if (self.complete or cid in self.known) and in_deck > self.deck[cid]:
                    events += self._apply("+", cid, in_deck - self.deck[cid])
                    self.slots = {}
        if hl is not None and hl in rows:
            cid, in_chest, _ = rows[hl]
            # Seule une ligne claire (au moins un exemplaire dans le coffre) peut etre ajoutee.
            self._chest_hl_card = cid if in_chest != 0 else None
        for cid, _, _ in rows.values():
            self._seen(cid)
        self._chest_rows = rows
        return events

    def _added_card(self, rows, hl):
        """Carte qui vient de passer du coffre au deck, avec son numero lu a la lecture
        d'avant (ligne encore claire) :
        1) la ligne dont les cases ont change (moins dans le coffre ou plus dans le deck) ;
        2) sinon la ligne du curseur (il a pu descendre juste avant l'ajout) ;
        3) sinon la derniere carte vue sous le curseur (curseur qui clignote)."""
        prev = self._chest_rows
        changed = [i for i, (cid, in_chest, in_deck) in rows.items()
                   if i in prev and prev[i][1] != 0
                   and ((in_chest is not None and prev[i][1] is not None and in_chest < prev[i][1])
                        or (in_deck is not None and prev[i][2] is not None and in_deck > prev[i][2]))]
        if len(changed) == 1:
            return prev[changed[0]][0]
        if hl is not None and hl in prev and prev[hl][1] != 0:
            return prev[hl][0]
        return self._chest_hl_card

    def other_frame(self):
        self._prev = None
        self._prev_rows = set()

    def cards(self):
        """Deck estime, 40 cartes au plus. Le premier passage sur le deck (trie par
        type : dragons en haut, guerriers, thunders/eau/plantes, magies et
        equipements en bas) donne la base, exemplaires compris ; ensuite seuls les
        ajouts/retraits la modifient (pages decalees, compteur, cases de l'ecran
        CHEST). Une carte simplement pas revue reste dans le deck. Si on connait plus
        de 40 cartes (retrait jamais vu), on ecarte celles vues il y a le plus longtemps."""
        deck = Counter({c: n for c, n in self.deck.items() if n > 0})
        size = self.count or DECK_SIZE
        for cid in sorted(deck, key=lambda c: self.seen_at.get(c, -1)):
            excess = sum(deck.values()) - size
            if excess <= 0:
                break
            deck[cid] -= min(excess, deck[cid])
        return list(deck.elements())

    def summary(self):
        """(cartes identifiees, deck entierement lu au moins une fois)."""
        return len(self.cards()), self.complete


class FadeGuard:
    """Ecran en fondu (entree / sortie) : les chiffres palis perdent leur premier chiffre (334 lu 4,
    position 34 lue 4) sur plusieurs lignes, et le deck changeait tout seul. On ne lit que si le
    compteur, toujours affiche en blanc, est a sa pleine clarte."""

    USUAL = 186.0             # clarte normale : 201 a 207 (ePSXe, DuckStation, videos)
    RATIO = 0.93              # chiffres justes jusqu'a ~0,88 de la clarte normale

    def __init__(self):
        self.full = {}        # clarte normale par ecran
        self.last, self.same = None, 0

    def ok(self, screen, img):
        cells = DECK_COUNT_CELLS if screen == "deck" else CHEST_COUNT_CELLS
        y = cells[0][1]
        area = img[y:y + GLYPH[1], cells[0][0]:cells[-1][0] + GLYPH[0]].min(axis=2).ravel()
        bright = float(np.sort(area)[-12:].mean())
        self.same = self.same + 1 if self.last is not None and abs(bright - self.last) < 3 else 0
        self.last = bright
        full = self.full.get(screen)
        # Source plus sombre : clarte stable quelques images. Reglage d'image change en cours de
        # route : clarte plus basse, mais stable 1 s (un fondu ne s'arrete pas en chemin).
        if ((full is None and (bright >= self.USUAL or self.same >= 4))
                or (full is not None and bright > full and self.same >= 4) or self.same >= 60):
            self.full[screen] = full = bright
        return full is not None and bright >= full * self.RATIO


class DeckReader:
    """Regroupe les gabarits, la base de cartes et le suivi du deck."""

    def __init__(self, assets):
        self.deck_digits = Digits(os.path.join(assets, "deck_digits.npz"), white_glyph)
        self.count_digits = Digits(os.path.join(assets, "deck_digits.npz"), white_glyph_rel)
        self.chest_digits = Digits(os.path.join(assets, "chest_digits.npz"), white_glyph_rel)
        self.box_digits = Digits(os.path.join(assets, "box_digits.npz"), dark_glyph)
        self.db = CardDB(os.path.join(assets, "cards.json"))
        glyphs = os.path.join(assets, "name_glyphs.npz")
        self.names = NameCheck(glyphs, self.db) if os.path.exists(glyphs) else None
        self.watcher = DeckWatcher()
        self.version = 0          # change a chaque modification du deck connu
        self.locked = False       # deck verrouille : rien ne le change, sauf une nouvelle partie
        self._missed = False      # ecran du deck ou du coffre affiche pendant le verrouillage
        self._loaded = None       # deck d'une sauvegarde chargee pendant le verrouillage
        self.fade = FadeGuard()

    def set_locked(self, on):
        """Bouton "Verrouiller le deck" : fige le deck lu ; au deverrouillage, la lecture reprend."""
        if on == self.locked:
            return
        self.locked = on
        self.watcher.other_frame()
        if not on and self._loaded is not None:
            self.restore(self._loaded)
        if not on and self._missed:
            self.watcher.forget_positions()
        self._missed, self._loaded = False, None

    def frame(self, screen, img):
        """screen : 'deck', 'chest' ou None. Retourne [('+'|'-', nom)]."""
        if self.locked:
            self._missed = self._missed or screen is not None
            return []
        if screen is not None and not self.fade.ok(screen, img):
            screen = None             # fondu : rien n'est lu
        before = Counter(self.watcher.deck)
        if screen == "deck":
            events = self.watcher.deck_frame(img, self.deck_digits, self.count_digits, self.names)
        elif screen == "chest":
            # Coffre : seuls les ajouts de cartes comptent (les retraits se voient sur l'ecran DECK).
            events = self.watcher.chest_frame(img, self.chest_digits, self.box_digits, self.count_digits,
                                              self.names)
        else:
            self.watcher.other_frame()
            events = []
        if self.watcher.deck != before:
            self.version += 1
        return [(k, self.db.name(c)) for k, c in events]

    def f6(self):
        return f6_counts(self.watcher.cards(), self.db)

    def reset(self):
        """Nouvelle partie ou "Relire le deck" : deck oublie, et deverrouille (sinon il resterait vide)."""
        self.locked = self._missed = False
        self._loaded = None
        self.watcher.reset()
        self.version += 1

    def snapshot(self):
        """Copie du deck connu (sauvegarde du jeu)."""
        import copy
        snap = copy.deepcopy(self.watcher if self._loaded is None else self._loaded)
        if self.locked and self._missed:
            snap.forget_positions()       # deck peut-etre change dans le jeu depuis le verrouillage
        return snap

    def restore(self, snap):
        """Remet le deck d'une sauvegarde (chargement de cette sauvegarde dans le jeu).
        Deck verrouille : rien ne change a l'ecran, il sera remis au deverrouillage."""
        import copy
        if self.locked:
            self._loaded, self._missed = copy.deepcopy(snap), False
            return
        self.watcher = copy.deepcopy(snap)
        self.watcher.other_frame()        # pas de comparaison avec une image d'avant le chargement
        self.version += 1


class CardDB:
    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            self.cards = {int(k): v for k, v in json.load(f).items()}

    def name(self, cid):
        return self.cards.get(cid, {}).get("name", f"#{cid}")


# Numeros des cartes utiles au calcul du Final 6 (base FusionCalc, verifiee).
MBD, SKULL_KNIGHT, DARK_MAGICIAN, ZOA, USHI_ONI = 713, 707, 35, 391, 401
THUNDER_DRAGON, KAMINARI_ATTACK = 425, 458
UMI, MOUNTAIN, FIELDS = 334, 332, (330, 331, 333)
WSR, ATH, DCJ, MEGAMORPH, CRUSH = 686, 685, 329, 657, 661
DARK_HOLE, RAIGEKI = 336, 337
EQUIP_IDS = {668: "Bright Castle", 315: "Dragon Treasure", 303: "Dark Energy",
             308: "Beast Fangs", 324: "Invigoration", 313: "Horn of Light"}


def f6_counts(deck_ids, db):
    """Comptes du tableur d'Exarion a partir des numeros de cartes du deck."""
    c = {k: 0 for k in ("dragonsUnder1600", "dragons1600Plus", "thunderDragons", "thunders", "umi",
                        "wsr", "mm", "mbd", "skullKnight", "darkMagician", "zoa", "ushiOni",
                        "mountain", "fields", "dcj", "ath", "crushCard")}
    equips = []
    kaminari = raigeki = dark_hole = 0
    simple = {UMI: "umi", WSR: "wsr", MEGAMORPH: "mm", MBD: "mbd", SKULL_KNIGHT: "skullKnight",
              DARK_MAGICIAN: "darkMagician", ZOA: "zoa", USHI_ONI: "ushiOni", MOUNTAIN: "mountain",
              DCJ: "dcj", ATH: "ath", CRUSH: "crushCard"}
    for cid in deck_ids:
        card = db.cards.get(cid, {})
        if cid in simple:
            c[simple[cid]] += 1
        if cid in FIELDS:
            c["fields"] += 1
        if cid in EQUIP_IDS:
            equips.append(EQUIP_IDS[cid])
        raigeki += cid == RAIGEKI
        dark_hole += cid == DARK_HOLE
        kaminari += cid == KAMINARI_ATTACK
        if card.get("kind") == "Monster":
            # Regle de la communaute : Thunder Dragon compte aussi comme (gros) Thunder.
            if card.get("type") == "Thunder":
                c["thunders"] += 1
            # Dragon = type Dragon ou type secondaire Dragon (Dragon Statue, Dragon
            # Zombie, Crawling Dragon #2...) ; Thunder Dragon et MBD ont leur case.
            is_dragon = card.get("type") == "Dragon" or "Dragon" in card.get("secondary", [])
            if cid == THUNDER_DRAGON:
                c["thunderDragons"] += 1
            elif is_dragon and cid != MBD:
                c["dragonsUnder1600" if card.get("atk", 0) < 1600 else "dragons1600Plus"] += 1
    # 2 Kaminari Attack comptent comme 3 Thunders (regle du tableur).
    c["thunders"] += kaminari // 2
    # Le tableur suppose un Raigeki ; les Raigeki/Dark Hole en plus sont des Crush Card.
    starts_dark_hole = dark_hole > 0 and raigeki == 0
    c["crushCard"] += max(0, raigeki + dark_hole - 1)
    return c, starts_dark_hole, equips          # tous ; le calcul garde les 6 meilleurs
