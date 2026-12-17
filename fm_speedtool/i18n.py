"""Traductions de l'interface.

Le texte source (francais) sert de cle : _("Tours") donne "Turns" en anglais.
Chaque langue est un fichier JSON `lang/<code>.json` :

    {"language": "English", "author": "...",
     "strings": {"Tours": "Turns", "Victoire{who} - {summary}": "Win{who} - {summary}"}}

Les {noms} entre accolades sont remplaces par le logiciel : il faut les garder
tels quels dans la traduction. Une chaine absente ou vide reste en francais.

Fichiers lus (le dernier gagne) : ceux livres avec le logiciel, puis le dossier
`lang` a cote de FMSpeedTool.exe, puis %APPDATA%\\FMSpeedTool\\lang.
"""

import ctypes
import glob
import json
import os
import sys

SOURCE = "fr"
SOURCE_NAME = "Français"

BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
EXE_DIR = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
           else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# Reglages : %APPDATA%\FMSpeedTool sous Windows, ~/.config/FMSpeedTool sous Linux.
APP_DIR = os.path.join(os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
                       or os.path.join(os.path.expanduser("~"), ".config"), "FMSpeedTool")
LANG_DIRS = [os.path.join(BASE_DIR, "lang"), os.path.join(EXE_DIR, "lang"),
             os.path.join(APP_DIR, "lang")]

_strings = {}
current = SOURCE


def N_(text):
    """Marque un texte a traduire plus tard (dictionnaires de module)."""
    return text


def _(text, **kw):
    out = _strings.get(text) or text
    if kw:
        try:
            return out.format(**kw)
        except (KeyError, IndexError, ValueError):
            return text.format(**kw)   # traduction mal formee : on garde la source
    return out


def _files():
    found = {}
    for d in LANG_DIRS:
        for path in glob.glob(os.path.join(d, "*.json")):
            code = os.path.splitext(os.path.basename(path))[0]
            if code.startswith("_") or code == "template":
                continue
            found.setdefault(code, []).append(path)
    return found


def _read(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def available():
    """{code: nom affiche} de toutes les langues trouvees."""
    langs = {SOURCE: SOURCE_NAME}
    for code, paths in _files().items():
        name = code
        for p in paths:
            name = _read(p).get("language") or name
        langs[code] = name
    return langs


def system_language():
    """Langue du systeme si elle est traduite (francais, italien, portugais du Bresil), sinon 'en'.
    Sous Linux : variables LC_ALL / LC_MESSAGES / LANG."""
    if sys.platform != "win32":
        lang = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").lower()
        if lang.startswith("fr"):
            return "fr"
        if lang.startswith("it"):
            return "it"
        if lang.startswith("pt"):
            return "pt_BR"
        return "en"
    try:
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        primary = lid & 0x3FF
        if primary == 0x0C:                # LANG_FRENCH
            return "fr"
        if primary == 0x10:                # LANG_ITALIAN
            return "it"
        if primary == 0x16:                # LANG_PORTUGUESE (Bresil comme Portugal : seule traduction)
            return "pt_BR"
    except (AttributeError, OSError):
        pass
    return "en"


def set_language(code):
    global current
    _strings.clear()
    current = code if code in available() else ("en" if "en" in available() else SOURCE)
    if current == SOURCE:
        return current
    for path in _files().get(current, []):
        strings = _read(path).get("strings", {})
        _strings.update({k: v for k, v in strings.items() if isinstance(v, str) and v})
    return current
