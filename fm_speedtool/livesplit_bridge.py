"""Pont vers le script LiveSplit (FMSpeedTool.asl) : une petite zone de memoire
partagee Windows, nommee, que le script lit ~60 fois par seconde.

Le script ne lit que cette zone (ecrite par ce logiciel), jamais la memoire du jeu.

Disposition (entiers 32 bits, petit-boutiste) :
  0  magie 'FMST'          4  version
  8  battement (images analysees, prouve que le logiciel tourne)
  12 compteur de departs   16 compteur de splits   20 compteur de resets
  24 type du dernier split (1 victoire, 2 1re defaite, 3 fin de farm, 4 autre)
  28 compteur de resets du timer, ecrit par FMSpeedTool.asl (v1.43 et plus ; 0 avant)
  32..55 nom de l'adversaire du dernier split (ASCII)
  56 compteur de sauvegardes (SAVE COMPLETE!) : le script retient le split en cours
  60 compteur de retours a la sauvegarde (LOAD COMPLETE!) : le script annule les
     splits faits depuis (Undo Split)
  64 compteur d'annulations a la main (bouton "Annuler le dernier split") : Undo Split
  68 battement du script, ecrit par FMSpeedTool.asl (version 3) : le script est charge
"""

import mmap
import struct
import sys
import time

NAME = "FMSpeedTool_LiveSplit"
SIZE = 72
MAGIC = 0x54534D46          # 'FMST' lu en petit-boutiste
VERSION = 3
KIND_WIN, KIND_FIRST_LOSS, KIND_FARM, KIND_OTHER = 1, 2, 3, 4


class Bridge:
    def __init__(self):
        if sys.platform != "win32":
            # Memoire partagee nommee : Windows seulement (le script .asl tourne dans LiveSplit
            # pour Windows). Sous Linux : serveur TCP de LiveSplit.
            raise OSError("script LiveSplit : Windows seulement")
        self.mem = mmap.mmap(-1, SIZE, tagname=NAME)
        self.heartbeat = 0
        self.counts = [0, 0, 0]          # departs, splits, resets
        self.saves = self.loads = self.undos = 0
        self.script_beat, self.script_seen = 0, 0.0
        # Zone deja ouverte par le script (logiciel relance pendant que LiveSplit tourne) :
        # on reprend ses compteurs. Les remettre a 0 faisait changer chaque compteur sous les
        # yeux du script : LiveSplit partait (ou se remettait a zero, ou splittait) tout seul.
        if struct.unpack("<i", self.mem[0:4])[0] == MAGIC:
            self.counts = list(struct.unpack("<iii", self.mem[12:24]))
            if struct.unpack("<i", self.mem[4:8])[0] >= 2:
                self.saves, self.loads = struct.unpack("<ii", self.mem[56:64])
            if struct.unpack("<i", self.mem[4:8])[0] >= 3:
                self.undos = struct.unpack("<i", self.mem[64:68])[0]
        self.timer_resets = struct.unpack("<i", self.mem[28:32])[0]
        self._write_header()

    def _write_header(self):
        self.mem.seek(0)
        self.mem.write(struct.pack("<iiiiiii", MAGIC, VERSION, self.heartbeat, *self.counts,
                                   struct.unpack("<i", self.mem[24:28])[0]))
        self.mem[56:68] = struct.pack("<iii", self.saves, self.loads, self.undos)

    def beat(self):
        self.heartbeat = (self.heartbeat + 1) & 0x7FFFFFFF
        self.mem[8:12] = struct.pack("<i", self.heartbeat)

    def _bump(self, index):
        self.counts[index] += 1
        self.mem[12 + 4 * index:16 + 4 * index] = struct.pack("<i", self.counts[index])

    def start(self):
        self._bump(0)

    def reset(self):
        self._bump(2)

    def split(self, kind, opponent=""):
        # Type et adversaire d'abord : le script les lit quand le compteur change.
        self.mem[24:28] = struct.pack("<i", kind)
        name = opponent.encode("ascii", "replace")[:23]
        self.mem[32:56] = name + b"\0" * (24 - len(name))
        self._bump(1)

    def save(self):
        self.saves += 1
        self.mem[56:60] = struct.pack("<i", self.saves)

    def load(self):
        self.loads += 1
        self.mem[60:64] = struct.pack("<i", self.loads)

    def undo(self):
        self.undos += 1
        self.mem[64:68] = struct.pack("<i", self.undos)

    def timer_was_reset(self):
        """Le timer de LiveSplit a ete remis a zero depuis le dernier appel."""
        n = struct.unpack("<i", self.mem[28:32])[0]
        changed, self.timer_resets = n != self.timer_resets, n
        return changed

    def script_alive(self, within=2.0):
        """FMSpeedTool.asl (version 3 et plus) charge dans LiveSplit : son battement avance."""
        beat = struct.unpack("<i", self.mem[68:72])[0]
        if beat != self.script_beat:
            self.script_beat, self.script_seen = beat, time.monotonic()
        return beat != 0 and time.monotonic() - self.script_seen < within

    def close(self):
        self.mem.close()
