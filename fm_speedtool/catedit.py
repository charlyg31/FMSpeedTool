"""Listes du deck tracker : chaque liste dit quelles cases montre la fenetre Final 6.

- "any%" est la liste d'origine (les cases du Final 6 + Raigeki / Dark Hole). Elle ne se modifie
  pas ; on peut la copier dans une nouvelle liste pour partir de son contenu.
- Une liste a soi contient des cases du Final 6 (copiees de any%), des categories (un nom, les
  numeros de cartes a compter, l'image d'une carte comme icone) et des cartes seules.
- Chaque liste dit aussi si la case Raigeki / Dark Hole et la partie boss (boss, taux de victoire,
  recap) sont affichees.

Config : "deck_lists": [{"id": 1, "name": "Dragons", "bosses": true, "items": [{"f6": "raigeki"},
{"cat": 3, "name": "Dragons", "cards": [4, 10], "icon": 4}, {"card": 1}]}] et "deck_list": id de la
liste affichee (0 = any%). Affichage seulement : le calcul du Final 6 n'en tient pas compte."""

import os
import re
import tkinter as tk
from collections import Counter
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

import fmlogic
from i18n import _

N_CARDS = 722
MAX_RESULTS = 300
RAIGEKI = "raigeki"
F6_TILES = fmlogic.F6_FIELDS + [RAIGEKI] + [e for e in fmlogic.F6_EQUIPS if e != "N/A"]
ANY_ID = 0
ANY_NAME = "any%"


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _cards(raw):
    out = []
    for n in raw or []:
        n = _int(n, None)
        if n is not None and 1 <= n <= N_CARDS and n not in out:
            out.append(n)
    return out


def clean(categories):
    """Categories seules (ancienne config, avant les listes), valeurs fausses ecartees."""
    out, ids = [], set()
    for c in categories or []:
        if not isinstance(c, dict):
            continue
        cid = _int(c.get("id"), None)
        if cid is None or cid in ids:
            continue
        cards = _cards(c.get("cards"))
        icon = _int(c.get("icon"))
        if not 1 <= icon <= N_CARDS:
            icon = cards[0] if cards else 0
        ids.add(cid)
        out.append({"id": cid, "name": str(c.get("name") or "")[:40], "cards": cards, "icon": icon})
    return out


def any_list():
    return {"id": ANY_ID, "name": ANY_NAME, "bosses": True, "items": [{"f6": k} for k in F6_TILES]}


def key(item):
    """Cle de la case dans la fenetre Final 6."""
    if "f6" in item:
        return item["f6"]
    if "cat" in item:
        return f"cat:{item['cat']}"
    return f"card:{item['card']}"


def clean_lists(raw):
    """Listes de la config (sans any%), valeurs fausses ecartees ; ids de listes et de
    categories uniques."""
    out, list_ids, cat_ids = [], {ANY_ID}, set()
    for lst in raw or []:
        if not isinstance(lst, dict):
            continue
        lid = _int(lst.get("id"), None)
        if lid is None or lid in list_ids:
            continue
        items, keys = [], set()
        for it in lst.get("items") or []:
            if not isinstance(it, dict):
                continue
            if "f6" in it:
                if it["f6"] not in F6_TILES:
                    continue
                item = {"f6": it["f6"]}
            elif "cat" in it:
                cid = _int(it.get("cat"), None)
                if cid is None or cid in cat_ids:
                    continue
                cards = _cards(it.get("cards"))
                icon = _int(it.get("icon"))
                if not 1 <= icon <= N_CARDS:
                    icon = cards[0] if cards else 0
                cat_ids.add(cid)
                item = {"cat": cid, "name": str(it.get("name") or "")[:40], "cards": cards, "icon": icon}
            elif "card" in it:
                n = _int(it.get("card"))
                if not 1 <= n <= N_CARDS:
                    continue
                item = {"card": n}
            else:
                continue
            if key(item) not in keys:
                keys.add(key(item))
                items.append(item)
        list_ids.add(lid)
        out.append({"id": lid, "name": str(lst.get("name") or "?")[:40], "bosses": bool(lst.get("bosses", True)),
                    "items": items})
    return out


def migrate(categories):
    """Anciennes categories (sans listes) : une liste = any% + ces categories, pour garder
    le meme affichage."""
    cats = clean(categories)
    if not cats:
        return []
    items = any_list()["items"] + [{"cat": c["id"], "name": c["name"], "cards": c["cards"], "icon": c["icon"]}
                                   for c in cats]
    return clean_lists([{"id": 1, "name": _("Ma liste"), "bosses": True, "items": items}])


def find(lists, lid):
    """Liste d'id lid (any% si elle n'existe pas)."""
    for lst in lists:
        if lst["id"] == lid:
            return lst
    return any_list()


def spec(lst, lists):
    """Ce qu'il faut a la fenetre Final 6 pour afficher la liste."""
    tiles = {}
    for it in lst["items"]:
        if "cat" in it:
            tiles[key(it)] = {"name": it["name"], "icon": it["icon"] or (it["cards"][0] if it["cards"] else 0)}
        elif "card" in it:
            tiles[key(it)] = {"name": "", "icon": it["card"]}
    return {"id": lst["id"], "keys": [key(it) for it in lst["items"]], "bosses": lst["bosses"], "tiles": tiles,
            "choices": [(ANY_ID, ANY_NAME)] + [(x["id"], x["name"]) for x in lists]}


def counts(lst, deck_ids):
    """Nombre d'exemplaires dans le deck pour chaque categorie et carte seule de la liste."""
    deck = Counter(deck_ids)
    out = {}
    for it in lst["items"]:
        if "cat" in it:
            out[key(it)] = sum(deck[n] for n in it["cards"])
        elif "card" in it:
            out[key(it)] = deck[it["card"]]
    return out


def copy_list(src, lists):
    """Nouvelle liste avec le contenu de src (categories avec de nouveaux ids)."""
    lid = max([x["id"] for x in lists] + [ANY_ID]) + 1
    cid = max([it["cat"] for x in lists for it in x["items"] if "cat" in it] + [0])
    items = []
    for it in src["items"]:
        it = dict(it)
        if "cat" in it:
            cid += 1
            it["cat"], it["cards"] = cid, list(it["cards"])
        items.append(it)
    new = {"id": lid, "name": _("{name} (copie)", name=src["name"])[:40], "bosses": src["bosses"], "items": items}
    lists.append(new)
    return new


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


def f6_label(k):
    if k == RAIGEKI:
        return "Raigeki / Dark Hole"
    return fmlogic.F6_LABELS.get(k, k)


class CategoryEditor:
    def __init__(self, root, cards, lists, active, art_dir, on_change):
        """cards : base des cartes {numero: infos} ; lists : listes de l'utilisateur (modifiees sur
        place) ; active : id de la liste affichee ; on_change(active) : appele a chaque
        modification (enregistre et met a jour la fenetre Final 6)."""
        self.cards = cards
        self.lists = lists
        self.lst = find(lists, active)
        self.art_dir = art_dir
        self.on_change = on_change
        self.cache = {}
        self.cur = None             # case choisie dans la liste
        self._loading = False
        w = self.win = tk.Toplevel(root)
        w.title(_("Listes du deck tracker"))
        w.transient(root)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda e: self.close())
        pad = dict(padx=8, pady=4)

        # --- liste affichee --------------------------------------------------------------------
        head = ttk.Frame(w)
        head.pack(fill="x", **pad)
        row = ttk.Frame(head)
        row.pack(fill="x")
        ttk.Label(row, text=_("Liste affichee dans la fenetre Final 6 :")).pack(side="left")
        self.list_var = tk.StringVar()
        self.list_box = ttk.Combobox(row, textvariable=self.list_var, state="readonly", width=24)
        self.list_box.pack(side="left", padx=6)
        self.list_box.bind("<<ComboboxSelected>>", lambda e: self._pick_list())
        ttk.Button(row, text=_("Nouvelle liste"), command=self._new_list).pack(side="left")
        ttk.Button(row, text=_("Copier"), command=self._copy_list).pack(side="left", padx=4)
        self.del_list_btn = ttk.Button(row, text=_("Supprimer"), command=self._delete_list)
        self.del_list_btn.pack(side="left")
        row2 = ttk.Frame(head)
        row2.pack(fill="x", pady=(6, 0))
        ttk.Label(row2, text=_("Nom de la liste")).pack(side="left")
        self.list_name = tk.StringVar()
        self.list_name_entry = ttk.Entry(row2, textvariable=self.list_name, width=24)
        self.list_name_entry.pack(side="left", padx=6)
        self.list_name.trace_add("write", lambda *a: self._rename_list())
        self.raigeki_var = tk.BooleanVar()
        self.raigeki_chk = ttk.Checkbutton(row2, text=_("Case Raigeki / Dark Hole"), variable=self.raigeki_var,
                                           command=self._toggle_raigeki)
        self.raigeki_chk.pack(side="left", padx=(10, 0))
        self.bosses_var = tk.BooleanVar()
        self.bosses_chk = ttk.Checkbutton(row2, text=_("Boss et Final 6"), variable=self.bosses_var,
                                          command=self._toggle_bosses)
        self.bosses_chk.pack(side="left", padx=(10, 0))
        self.ro_text = tk.StringVar()
        ttk.Label(head, textvariable=self.ro_text, foreground="#a05a00").pack(anchor="w", pady=(4, 0))
        ttk.Separator(w).pack(fill="x", padx=8)

        body = ttk.Frame(w)
        body.pack(fill="both", expand=True, **pad)
        # --- cases de la liste -----------------------------------------------------------------
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        self.items_text = tk.StringVar()
        ttk.Label(left, textvariable=self.items_text).pack(anchor="w")
        self.item_list = tk.Listbox(left, width=30, height=18, exportselection=False)
        self.item_list.pack(fill="y", expand=True)
        self.item_list.bind("<<ListboxSelect>>", lambda e: self._select_item())
        self.item_list.bind("<Delete>", lambda e: self._delete_item())
        b = ttk.Frame(left)
        b.pack(fill="x", pady=(4, 0))
        self.new_cat_btn = ttk.Button(b, text=_("Nouvelle categorie"), command=self._new_cat)
        self.new_cat_btn.pack(side="left", fill="x", expand=True)
        self.del_item_btn = ttk.Button(b, text=_("Retirer"), command=self._delete_item)
        self.del_item_btn.pack(side="left", fill="x", expand=True)

        # --- categorie choisie -----------------------------------------------------------------
        right = ttk.Frame(body)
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

        lists_f = ttk.Frame(right)
        lists_f.pack(fill="both", expand=True, pady=(8, 0))
        mine = ttk.Frame(lists_f)
        mine.pack(side="left", fill="both", expand=True)
        self.mine_text = tk.StringVar()
        ttk.Label(mine, textvariable=self.mine_text).pack(anchor="w")
        self.mine = tk.Listbox(mine, width=34, height=14, selectmode="extended", exportselection=False)
        self.mine.pack(fill="both", expand=True)
        self.mine.bind("<<ListboxSelect>>", lambda e: self._preview(self.mine, self._mine_ids))
        self.mine.bind("<Delete>", lambda e: self._remove())
        mb = ttk.Frame(mine)
        mb.pack(fill="x", pady=(4, 0))
        self.remove_btn = ttk.Button(mb, text=_("Retirer"), command=self._remove)
        self.remove_btn.pack(side="left", fill="x", expand=True)
        self.icon_btn = ttk.Button(mb, text=_("Utiliser comme icone"), command=self._use_icon)
        self.icon_btn.pack(side="left", fill="x", expand=True)
        add = ttk.Frame(lists_f)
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
        ab = ttk.Frame(add)
        ab.pack(fill="x", pady=(4, 0))
        self.add_btn = ttk.Button(ab, text=_("Ajouter a la categorie"), command=self._add)
        self.add_btn.pack(side="left", fill="x", expand=True)
        self.add_card_btn = ttk.Button(ab, text=_("Ajouter en carte seule"), command=self._add_single)
        self.add_card_btn.pack(side="left", fill="x", expand=True)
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
        self.type_btn = ttk.Button(tp, text=_("Ajouter"), command=self._add_type)
        self.type_btn.pack(side="left", padx=(4, 0))
        ttk.Label(add, text=_("ATK vide = pas de limite (ex. 0-1599 pour les dragons sous 1600)."),
                  foreground="#666").pack(anchor="w")

        bottom = ttk.Frame(w)
        bottom.pack(fill="x", **pad)
        ttk.Label(bottom, text=_("Une categorie compte plusieurs cartes, une carte seule compte ses exemplaires. "
                                 "Chaque case se deplace ou se masque dans la fenetre Final 6. Le calcul "
                                 "du Final 6 n'en tient pas compte."), foreground="#666", wraplength=620).pack(
            side="left")
        ttk.Button(bottom, text=_("Fermer"), command=self.close).pack(side="right")

        self._mine_ids, self._result_ids, self._items = [], [], []
        self._filter()
        self._show_list()

    # --- images -------------------------------------------------------------------------------

    def _art(self, n, size=(102, 96)):
        k = (n, size)
        if k not in self.cache:
            path = os.path.join(self.art_dir, f"{int(n):03d}.png") if n else ""
            img = Image.open(path).convert("RGB") if path and os.path.exists(path) else Image.new(
                "RGB", (102, 96), "#30313a")
            self.cache[k] = ImageTk.PhotoImage(img.resize(size, Image.LANCZOS))
        return self.cache[k]

    # --- listes ---------------------------------------------------------------------------------

    def _ro(self):
        return self.lst["id"] == ANY_ID

    def _all(self):
        return [any_list()] + self.lists

    def _show_list(self):
        """Affiche la liste self.lst (choix, nom, options, cases)."""
        alls = self._all()
        self.list_box.configure(values=[x["name"] or "?" for x in alls])
        self.list_box.current(next(i for i, x in enumerate(alls) if x["id"] == self.lst["id"]))
        ro = self._ro()
        self._loading = True
        self.list_name.set(self.lst["name"])
        self._loading = False
        self.raigeki_var.set(any(it.get("f6") == RAIGEKI for it in self.lst["items"]))
        self.bosses_var.set(self.lst["bosses"])
        st = ["disabled"] if ro else ["!disabled"]
        for wd in (self.list_name_entry, self.raigeki_chk, self.bosses_chk, self.del_list_btn, self.new_cat_btn,
                   self.del_item_btn, self.add_card_btn):
            wd.state(st)
        self.ro_text.set(_("any% est la liste d'origine : elle ne se modifie pas. \"Copier\" cree une nouvelle "
                           "liste avec son contenu.") if ro else "")
        self.cur = None
        self._fill_items()
        self._select_item()

    def _pick_list(self):
        i = self.list_box.current()
        alls = self._all()
        if 0 <= i < len(alls):
            self.lst = alls[i]
            self._show_list()
            self.on_change(self.lst["id"])

    def _new_list(self):
        lid = max([x["id"] for x in self.lists] + [ANY_ID]) + 1
        self.lst = {"id": lid, "name": _("Liste {n}", n=lid), "bosses": True, "items": [{"f6": RAIGEKI}]}
        self.lists.append(self.lst)
        self._show_list()
        self.list_name_entry.focus_set()
        self.list_name_entry.select_range(0, "end")
        self.on_change(self.lst["id"])

    def _copy_list(self):
        self.lst = copy_list(self.lst, self.lists)
        self._show_list()
        self.list_name_entry.focus_set()
        self.list_name_entry.select_range(0, "end")
        self.on_change(self.lst["id"])

    def _delete_list(self):
        if self._ro() or not messagebox.askyesno(
                _("Listes du deck tracker"), _("Supprimer la liste {name} ?", name=self.lst["name"]), parent=self.win):
            return
        self.lists.remove(self.lst)
        self.lst = any_list()
        self._show_list()
        self.on_change(self.lst["id"])

    def _rename_list(self):
        if self._loading or self._ro():
            return
        self.lst["name"] = self.list_name.get()[:40]
        alls = self._all()
        self.list_box.configure(values=[x["name"] or "?" for x in alls])
        self.list_box.current(next(i for i, x in enumerate(alls) if x is self.lst))
        self.on_change(self.lst["id"])

    def _toggle_raigeki(self):
        if self._ro():
            return
        items = self.lst["items"]
        has = any(it.get("f6") == RAIGEKI for it in items)
        if self.raigeki_var.get() and not has:
            # A sa place d'origine : apres les cases du Final 6 qui la precedent dans any%.
            before = set(F6_TILES[:F6_TILES.index(RAIGEKI)])
            pos = max([i + 1 for i, it in enumerate(items) if it.get("f6") in before] + [0])
            items.insert(pos, {"f6": RAIGEKI})
        elif not self.raigeki_var.get() and has:
            self.lst["items"] = [it for it in items if it.get("f6") != RAIGEKI]
        self.cur = None
        self._fill_items()
        self._select_item()
        self.on_change(self.lst["id"])

    def _toggle_bosses(self):
        if not self._ro():
            self.lst["bosses"] = bool(self.bosses_var.get())
            self.on_change(self.lst["id"])

    # --- cases de la liste ----------------------------------------------------------------------

    def _item_label(self, it):
        if "f6" in it:
            return _("Final 6 : {name}", name=f6_label(it["f6"]))
        if "cat" in it:
            return _("Categorie : {name} ({n})", name=it["name"] or "?", n=len(it["cards"]))
        c = self.cards.get(it["card"], {})
        return _("Carte : {n} {name}", n=f"{it['card']:03d}", name=c.get("name", "?"))

    def _fill_items(self):
        self._items = list(self.lst["items"])
        self.item_list.delete(0, "end")
        for it in self._items:
            self.item_list.insert("end", self._item_label(it))
        if self.cur is not None and self.cur in self._items:
            i = self._items.index(self.cur)
            self.item_list.selection_set(i)
            self.item_list.see(i)
        self.items_text.set(_("Cases de la liste ({n})", n=len(self._items)))

    def _select_item(self):
        sel = self.item_list.curselection()
        self.cur = self._items[sel[0]] if sel and sel[0] < len(self._items) else None
        is_cat = bool(self.cur and "cat" in self.cur) and not self._ro()
        st = ["!disabled"] if is_cat else ["disabled"]
        for wd in (self.name_entry, self.remove_btn, self.icon_btn, self.add_btn, self.type_btn):
            wd.state(st)
        self._loading = True
        self.name.set(self.cur["name"] if self.cur and "cat" in self.cur else "")
        self._loading = False
        self._fill_mine()
        self._show_icon()

    def _new_cat(self):
        if self._ro():
            return
        cid = max([it["cat"] for x in self.lists for it in x["items"] if "cat" in it] + [0]) + 1
        self.cur = {"cat": cid, "name": _("Categorie {n}", n=cid), "cards": [], "icon": 0}
        self.lst["items"].append(self.cur)
        self._fill_items()
        self._select_item()
        self.name_entry.focus_set()
        self.name_entry.select_range(0, "end")
        self.on_change(self.lst["id"])

    def _delete_item(self):
        if self._ro() or self.cur is None:
            return
        i = self._items.index(self.cur)
        self.lst["items"].remove(self.cur)
        if self.cur.get("f6") == RAIGEKI:
            self.raigeki_var.set(False)
        self.cur = self.lst["items"][min(i, len(self.lst["items"]) - 1)] if self.lst["items"] else None
        self._fill_items()
        self._select_item()
        self.on_change(self.lst["id"])

    def _rename(self):
        if self.cur is None or "cat" not in self.cur or self._loading:
            return
        self.cur["name"] = self.name.get()[:40]
        self._fill_items()
        self.on_change(self.lst["id"])

    # --- cartes ---------------------------------------------------------------------------------

    def _label(self, n):
        c = self.cards.get(n, {})
        extra = c.get("type") or c.get("kind") or ""
        if "atk" in c:
            extra += f" {c['atk']}/{c.get('defense', 0)}"
        return f"{n:03d}  {c.get('name', '?')}   ({extra.strip()})"

    def _fill_mine(self):
        self.mine.delete(0, "end")
        self._mine_ids = list(self.cur["cards"]) if self.cur and "cat" in self.cur else []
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

    def _chosen(self):
        sel = self.results.curselection()
        if sel:
            return [self._result_ids[i] for i in sel]
        return parse_numbers(self.search.get()) or []     # rien de choisi : numero / plage tape

    def _add_ids(self, ids):
        if self._ro() or not self.cur or "cat" not in self.cur:
            return
        new = [n for n in ids if n not in self.cur["cards"]]
        if not new:
            return
        self.cur["cards"] += new
        if not self.cur["icon"]:
            self.cur["icon"] = self.cur["cards"][0]
        self._fill_mine()
        self._fill_items()
        self._show_icon()
        self.on_change(self.lst["id"])

    def _add(self):
        self._add_ids(self._chosen())

    def _add_single(self):
        """Cartes choisies ajoutees a la liste, chacune dans sa propre case."""
        if self._ro():
            return
        have = {it["card"] for it in self.lst["items"] if "card" in it}
        new = [{"card": n} for n in self._chosen() if n not in have]
        if not new:
            return
        self.lst["items"] += new
        self.cur = new[-1]
        self._fill_items()
        self._select_item()
        self.on_change(self.lst["id"])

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
        if self._ro() or not self.cur or "cat" not in self.cur:
            return
        gone = {self._mine_ids[i] for i in self.mine.curselection()}
        if not gone:
            return
        self.cur["cards"] = [n for n in self.cur["cards"] if n not in gone]
        if self.cur["icon"] in gone:
            self.cur["icon"] = self.cur["cards"][0] if self.cur["cards"] else 0
        self._fill_mine()
        self._fill_items()
        self._show_icon()
        self.on_change(self.lst["id"])

    def _selected_card(self):
        for lb, ids in ((self.mine, self._mine_ids), (self.results, self._result_ids)):
            sel = lb.curselection()
            if sel:
                return ids[sel[0]]
        return None

    def _use_icon(self):
        n = self._selected_card()
        if self.cur and "cat" in self.cur and n and not self._ro():
            self.cur["icon"] = n
            self._show_icon()
            self.on_change(self.lst["id"])

    def _preview(self, lb, ids):
        other = self.results if lb is self.mine else self.mine
        other.selection_clear(0, "end")
        sel = lb.curselection()
        if sel:
            n = ids[sel[0]]
            self.icon_img.configure(image=self._art(n))
            self.icon_text.set(_("Apercu : n° {n}", n=n))

    def _show_icon(self):
        n = 0
        if self.cur and "cat" in self.cur:
            n = self.cur["icon"]
        elif self.cur and "card" in self.cur:
            n = self.cur["card"]
        self.icon_img.configure(image=self._art(n))
        self.icon_text.set(_("Icone : n° {n}", n=n) if n else _("Pas d'icone"))

    def close(self):
        if self.win.winfo_exists():
            self.win.destroy()
