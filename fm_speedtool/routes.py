"""Routes : rang vise contre chaque adversaire, en campagne et en Free Duel.

Une route est un dictionnaire {"campaign": {adversaire: rang}, "free": {adversaire: rang}}.
Un adversaire absent n'a pas d'objectif : l'objectif choisi a la main reste.
Les routes sont gardees dans la config ("routes"), la route suivie dans "route".
"""

import json

import fmlogic
import opponents

# Les 39 adversaires, avec les noms affiches par le logiciel (Villager 1...).
OPPONENTS = [opponents.display_name(n) for n in opponents.FREE_DUEL_NAMES]
MODES = ("campaign", "free")


def _all(rank):
    return {name: rank for name in OPPONENTS}


# Routes livrees avec le logiciel, creees au premier lancement.
BUILTIN = {
    # Any% : farm de Pegasus en A-TEC (cartes du rang TEC).
    "Any%": {"campaign": {"Pegasus": "A-TEC"}, "free": {"Pegasus": "A-TEC"}},
    # All Duelists (A-TEC only) : chaque adversaire battu en Free Duel en A-TEC.
    "All Duelists": {"campaign": {"Pegasus": "A-TEC"}, "free": _all("A-TEC")},
    # A remplir soi-meme.
    "Custom": {"campaign": {}, "free": {}},
}
DEFAULT_ROUTE = "Any%"


def copy(route):
    return json.loads(json.dumps(route))


def ensure(cfg):
    """Ajoute a la config les routes livrees qui y manquent et choisit une route valide."""
    routes = cfg.get("routes")
    if not isinstance(routes, dict) or not routes:
        # Premier lancement : routes livrees (ensuite modifiables, renommables, supprimables).
        routes = cfg["routes"] = {name: copy(route) for name, route in BUILTIN.items()}
    for route in routes.values():
        for mode in MODES:
            route.setdefault(mode, {})
    if cfg.get("route") not in routes:
        cfg["route"] = DEFAULT_ROUTE if DEFAULT_ROUTE in routes else next(iter(routes), None)
    return routes


def target(route, opponent, free):
    """Rang vise contre cet adversaire dans cette route, ou None."""
    if not route or not opponent:
        return None
    rank = route.get("free" if free else "campaign", {}).get(opponent)
    return rank if rank in RANKS else None


RANKS = [b[2] for b in fmlogic.BANDS]
