"""Categories perso du deck tracker : l'utilisateur cree une categorie (ex. "Dragons"), y met les
numeros de cartes qu'il veut et choisit l'image d'une carte comme icone. Chaque categorie devient
une case de la fenetre Final 6 avec le nombre d'exemplaires de ces cartes dans le deck lu.

Les categories sont gardees dans la config : [{"id": 1, "name": "Dragons", "cards": [4, 10],
"icon": 4}]. Affichage seulement : le calcul du Final 6 n'en tient pas compte."""

import os
import re
import tkinter as tk
from collections import Counter
from tkinter import ttk

from PIL import Image, ImageTk

from i18n import _

N_CARDS = 722

MAX_RESULTS = 300


def clean(categories):
    """Categories de la config, valeurs fausses ecartees."""
    out, ids = [], set()
    for c in categories or []:
        if not isinstance(c, dict):
            continue
        try:
            cid = int(c.get("id"))
        except (TypeError, ValueError):
            continue
        if cid in ids:
            continue
        cards = []
        for n in c.get("cards") or []:
            try:
                n = int(n)
            except (TypeError, ValueError):
                continue
            if 1 <= n <= N_CARDS and n not in cards:
                cards.append(n)
        try:
            icon = int(c.get("icon") or 0)
        except (TypeError, ValueError):
            icon = 0
        if not 1 <= icon <= N_CARDS:
            icon = cards[0] if cards else 0
        ids.add(cid)
        out.append({"id": cid, "name": str(c.get("name") or "")[:40], "cards": cards, "icon": icon})
    return out


def tiles(categories):
    """{cle de case: {"name", "icon"}} pour la fenetre Final 6."""
    return {f"cat:{c['id']}": {"name": c["name"], "icon": c["icon"] or (c["cards"][0] if c["cards"] else 0)}
            for c in categories}


def counts(categories, deck_ids):
    """Nombre d'exemplaires des cartes de chaque categorie dans le deck."""
    deck = Counter(deck_ids)
    return {f"cat:{c['id']}": sum(deck[n] for n in c["cards"]) for c in categories}


def parse_numbers(text):
    """"4, 10-12 25" -> [4, 10, 11, 12, 25] ; None si le texte n'est pas fait que de numeros."""
    parts = [p for p in re.split(r"[\s,;]+", text.strip()) if p]
    if not parts:
        return None
    out = []
    for p in parts:
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", p)
        if not m:
            return None
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if a > b:
            a, b = b, a
        out += [n for n in range(a, min(b, N_CARDS) + 1) if n >= 1]
    return list(dict.fromkeys(out))


class CategoryEditor:
    def __init__(self, root, cards, categories, art_dir, on_change):
        """cards : base des cartes {numero: infos} ; categories : liste (modifiee sur place) ;
        on_change() : appele a chaque modification (enregistre et met a jour la fenetre)."""
        self.cards = cards
        self.cats = categories
        self.art_dir = art_dir
        self.on_change = on_change
        self.cache = {}
        self.cur = None
        w = self.win = tk.Toplevel(root)
        w.title(_("Categories du deck tracker"))
        w.transient(root)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda e: self.close())
        pad = dict(padx=8, pady=4)

        body = ttk.Frame(w)
        body.pack(fill="both", expand=True, **pad)
        # Liste des categories
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        ttk.Label(left, text=_("Categories")).pack(anchor="w")
        self.cat_list = tk.Listbox(left, width=22, height=16, exportselection=False)
        self.cat_list.pack(fill="y", expand=True)
        self.cat_list.bind("<<ListboxSelect>>", lambda e: self._select_cat())
        b = ttk.Frame(left)
        b.pack(fill="x", pady=(4, 0))
        ttk.Button(b, text=_("Nouvelle"), command=self._new).pack(side="left", fill="x", expand=True)
        ttk.Button(b, text=_("Supprimer"), command=self._delete).pack(side="left", fill="x", expand=True)

        # Categorie choisie
        self.right = right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        top = ttk.Frame(right)
        top.pack(fill="x")
        names = ttk.Frame(top)
        names.pack(side="left", fill="x", expand=True, anchor="n")
        ttk.Label(names, text=_("Nom")).pack(anchor="w")
        self.name = tk.StringVar()
        self.name_entry = ttk.Entry(names, textvariable=self.name, width=30)
        self.name_entry.pack(anchor="w", fill="x")
        self.name.trace_add("write", lambda *a: self._rename())
        ttk.Label(names, text=_("Le nom s'affiche en haut de la case, le nombre en bas a droite."),
                  foreground="#666", wraplength=330).pack(anchor="w", pady=(4, 0))
        icon = ttk.Frame(top)
        icon.pack(side="right", padx=(10, 0))
        self.icon_img = ttk.Label(icon)
        self.icon_img.pack()
        self.icon_text = tk.StringVar()
        ttk.Label(icon, textvariable=self.icon_text).pack()

        lists = ttk.Frame(right)
        lists.pack(fill="both", expand=True, pady=(8, 0))
        # Cartes de la categorie
        mine = ttk.Frame(lists)
        mine.pack(side="left", fill="both", expand=True)
        self.mine_text = tk.StringVar()
        ttk.Label(mine, textvariable=self.mine_text).pack(anchor="w")
        self.mine = tk.Listbox(mine, width=34, height=14, selectmode="extended", exportselection=False)
        self.mine.pack(fill="both", expand=True)
        self.mine.bind("<<ListboxSelect>>", lambda e: self._preview(self.mine, self._mine_ids))
        self.mine.bind("<Delete>", lambda e: self._remove())
        mb = ttk.Frame(mine)
        mb.pack(fill="x", pady=(4, 0))
        ttk.Button(mb, text=_("Retirer"), command=self._remove).pack(side="left", fill="x", expand=True)
        ttk.Button(mb, text=_("Utiliser comme icone"), command=self._use_icon).pack(
            side="left", fill="x", expand=True)
        # Ajout de cartes
        add = ttk.Frame(lists)
        add.pack(side="left", fill="both", expand=True, padx=(10, 0))
        ttk.Label(add, text=_("Ajouter : numero, plage (1-10, 25) ou nom")).pack(anchor="w")
        self.search = tk.StringVar()
        se = ttk.Entry(add, textvariable=self.search)
        se.pack(fill="x")
        se.bind("<Return>", lambda e: self._add())
        self.search.trace_add("write", lambda *a: self._filter())
        self.results = tk.Listbox(add, width=40, height=11, selectmode="extended", exportselection=False)
        self.results.pack(fill="both", expand=True)
        self.results.bind("<<ListboxSelect>>", lambda e: self._preview(self.results, self._result_ids))
        self.results.bind("<Double-Button-1>", lambda e: self._add())
        ttk.Button(add, text=_("Ajouter la selection"), command=self._add).pack(fill="x", pady=(4, 0))
        tp = ttk.Frame(add)
        tp.pack(fill="x", pady=(6, 0))
        ttk.Label(tp, text=_("Tout un type :")).pack(side="left")
        types = sorted({c.get("type") for c in cards.values() if c.get("type")})
        kinds = sorted({c.get("kind") for c in cards.values() if c.get("kind") and not c.get("type")})
        self.type_var = tk.StringVar(value="Dragon" if "Dragon" in types else (types[0] if types else ""))
        ttk.Combobox(tp, textvariable=self.type_var, values=types + kinds, width=13, state="readonly").pack(
            side="left", padx=4)
        ttk.Label(tp, text=_("ATK")).pack(side="left")
        self.atk_min, self.atk_max = tk.StringVar(), tk.StringVar()
        ttk.Entry(tp, textvariable=self.atk_min, width=5).pack(side="left", padx=(2, 0))
        ttk.Label(tp, text="-").pack(side="left")
        ttk.Entry(tp, textvariable=self.atk_max, width=5).pack(side="left")
        ttk.Button(tp, text=_("Ajouter"), command=self._add_type).pack(side="left", padx=(4, 0))
        ttk.Label(add, text=_("ATK vide = pas de limite (ex. 0-1599 pour les dragons sous 1600)."),
                  foreground="#666").pack(anchor="w")
        self.preview_text = tk.StringVar()
        ttk.Label(right, textvariable=self.preview_text, foreground="#444").pack(anchor="w", pady=(4, 0))

        bottom = ttk.Frame(w)
        bottom.pack(fill="x", **pad)
        ttk.Label(bottom, text=_("Chaque categorie est une case de la fenetre Final 6 (on peut la "
                                 "deplacer ou la masquer comme les autres). Le calcul du Final 6 "
                                 "n'en tient pas compte."), foreground="#666", wraplength=520).pack(
            side="left")
        ttk.Button(bottom, text=_("Fermer"), command=self.close).pack(side="right")

        self._mine_ids, self._result_ids = [], []
        self._fill_cats()
        self._filter()
        if self.cats:
            self.cat_list.selection_set(0)
        self._select_cat()

    # --- images -------------------------------------------------------------------------------

    def _art(self, n, size=(102, 96)):
        key = (n, size)
        if key not in self.cache:
            path = os.path.join(self.art_dir, f"{int(n):03d}.png") if n else ""
            img = Image.open(path).convert("RGB") if path and os.path.exists(path) else Image.new(
                "RGB", (102, 96), "#30313a")
            self.cache[key] = ImageTk.PhotoImage(img.resize(size, Image.LANCZOS))
        return self.cache[key]

    # --- categories -----------------------------------------------------------------------------

    def _fill_cats(self):
        sel = self.cat_list.curselection()
        self.cat_list.delete(0, "end")
        for c in self.cats:
            self.cat_list.insert("end", f"{c['name'] or '?'}  ({len(c['cards'])})")
        if sel and sel[0] < len(self.cats):
            self.cat_list.selection_set(sel[0])

    def _select_cat(self):
        sel = self.cat_list.curselection()
        self.cur = self.cats[sel[0]] if sel and sel[0] < len(self.cats) else None
        state = ["!disabled"] if self.cur else ["disabled"]
        self.name_entry.state(state)
        self._loading = True
        self.name.set(self.cur["name"] if self.cur else "")
        self._loading = False
        self._fill_mine()
        self._show_icon()

    def _new(self):
        cid = max([c["id"] for c in self.cats] + [0]) + 1
        self.cats.append({"id": cid, "name": _("Categorie {n}", n=cid), "cards": [], "icon": 0})
        self._fill_cats()
        self.cat_list.selection_clear(0, "end")
        self.cat_list.selection_set(len(self.cats) - 1)
        self._select_cat()
        self.name_entry.focus_set()
        self.name_entry.select_range(0, "end")
        self.on_change()

    def _delete(self):
        if not self.cur:
            return
        self.cats.remove(self.cur)
        self.cur = None
        self._fill_cats()
        if self.cats:
            self.cat_list.selection_set(len(self.cats) - 1)
        self._select_cat()
        self.on_change()

    def _rename(self):
        if self.cur is None or getattr(self, "_loading", False):
            return
        self.cur["name"] = self.name.get()[:40]
        self._fill_cats()
        self.on_change()

    # --- cartes ---------------------------------------------------------------------------------

    def _label(self, n):
        c = self.cards.get(n, {})
        extra = c.get("type") or c.get("kind") or ""
        if "atk" in c:
            extra += f" {c['atk']}/{c.get('defense', 0)}"
        return f"{n:03d}  {c.get('name', '?')}   ({extra.strip()})"

    def _fill_mine(self):
        self.mine.delete(0, "end")
        self._mine_ids = list(self.cur["cards"]) if self.cur else []
        for n in self._mine_ids:
            self.mine.insert("end", self._label(n))
        self.mine_text.set(_("Cartes de la categorie ({n})", n=len(self._mine_ids)))

    def _filter(self):
        text = self.search.get().strip()
        nums = parse_numbers(text)
        if nums is not None:
            ids = nums
        elif text:
            low = text.lower()
            ids = [n for n in sorted(self.cards) if low in self.cards[n].get("name", "").lower()]
        else:
            ids = sorted(self.cards)
        self._result_ids = ids[:MAX_RESULTS]
        self.results.delete(0, "end")
        for n in self._result_ids:
            self.results.insert("end", self._label(n))

    def _add_ids(self, ids):
        if not self.cur:
            return
        new = [n for n in ids if n not in self.cur["cards"]]
        if not new:
            return
        self.cur["cards"] += new
        if not self.cur["icon"]:
            self.cur["icon"] = self.cur["cards"][0]
        self._fill_mine()
        self._fill_cats()
        self._show_icon()
        self.on_change()

    def _add(self):
        sel = self.results.curselection()
        if sel:
            self._add_ids([self._result_ids[i] for i in sel])
        else:                       # rien de choisi : tout ce que donne un numero / une plage
            nums = parse_numbers(self.search.get())
            if nums:
                self._add_ids(nums)

    def _add_type(self):
        def num(v):
            try:
                return int(v.get())
            except ValueError:
                return None
        t, lo, hi = self.type_var.get(), num(self.atk_min), num(self.atk_max)
        ids = []
        for n in sorted(self.cards):
            c = self.cards[n]
            if c.get("type") != t and not (c.get("kind") == t and not c.get("type")):
                continue
            atk = c.get("atk")
            if (lo is not None or hi is not None) and atk is None:
                continue
            if (lo is not None and atk < lo) or (hi is not None and atk > hi):
                continue
            ids.append(n)
        self._add_ids(ids)

    def _remove(self):
        if not self.cur:
            return
        gone = {self._mine_ids[i] for i in self.mine.curselection()}
        if not gone:
            return
        self.cur["cards"] = [n for n in self.cur["cards"] if n not in gone]
        if self.cur["icon"] in gone:
            self.cur["icon"] = self.cur["cards"][0] if self.cur["cards"] else 0
        self._fill_mine()
        self._fill_cats()
        self._show_icon()
        self.on_change()

    def _selected_card(self):
        for lb, ids in ((self.mine, self._mine_ids), (self.results, self._result_ids)):
            sel = lb.curselection()
            if sel:
                return ids[sel[0]]
        return None

    def _use_icon(self):
        n = self._selected_card()
        if self.cur and n:
            self.cur["icon"] = n
            self._show_icon()
            self.on_change()

    def _preview(self, lb, ids):
        other = self.results if lb is self.mine else self.mine
        other.selection_clear(0, "end")
        sel = lb.curselection()
        if sel:
            n = ids[sel[0]]
            self.icon_img.configure(image=self._art(n))
            self.icon_text.set(_("Apercu : n° {n}", n=n))

    def _show_icon(self):
        n = self.cur["icon"] if self.cur else 0
        self.icon_img.configure(image=self._art(n))
        self.icon_text.set(_("Icone : n° {n}", n=n) if n else _("Pas d'icone"))

    def close(self):
        if self.win.winfo_exists():
            self.win.destroy()
