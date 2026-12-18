"""Carte d'acquisition lue directement (Windows), sans fenetre a l'ecran.

- Image : peripherique video DirectShow (comme la source "Peripherique de capture video"
  d'OBS), lu avec OpenCV dans un fil a part ; on garde la derniere image.
  Beaucoup de cartes ne s'ouvrent que dans un seul programme a la fois : si OBS l'utilise
  deja, l'ouverture echoue (sauf cartes "Multi App" d'Elgato : HD60 S, HD60 Pro, 4K60 Pro...).
- Son : le son de la carte est un peripherique d'enregistrement de Windows ; il se lit en
  mode partage, donc en meme temps qu'OBS (voir audio.py).

L'outil ne bloque jamais OBS : tant qu'un logiciel de stream tourne depuis peu, il n'ouvre pas
la carte ; s'il la tient quand OBS se lance, il la relache aussitot (OBS met plusieurs secondes
a charger ses sources), puis ne la rouvre que si elle se partage (cartes Multi App, option de
Windows 11 "Autoriser plusieurs applications a utiliser la camera").

Le nom du peripherique est garde dans la config (son numero change quand on branche une
autre camera)."""

import ctypes
import threading
import time

import numpy as np

PREFIX = "device:"            # config ps2_window = "device:<nom du peripherique video>"


def is_device(title):
    return isinstance(title, str) and title.startswith(PREFIX)


def device_name(title):
    return title[len(PREFIX):] if is_device(title) else None


# --- liste des peripheriques ---------------------------------------------------------------

def _com():
    import comtypes
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError:
        pass                       # deja initialise dans ce fil (autre mode)
    return comtypes


def list_video_devices():
    """Noms des cameras / cartes d'acquisition, dans l'ordre de DirectShow (= numero OpenCV)."""
    try:
        return _video_names()
    except Exception:
        return []


def _video_names():
    comtypes = _com()
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    class IPropertyBag(IUnknown):
        _iid_ = GUID("{55272A00-42CB-11CE-8135-00AA004BB851}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Read", (["in"], ctypes.c_wchar_p), (["in"], ctypes.c_void_p),
                      (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "Write", (["in"], ctypes.c_wchar_p), (["in"], ctypes.c_void_p)),
        ]

    class IMoniker(IUnknown):
        _iid_ = GUID("{0000000F-0000-0000-C000-000000000046}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetClassID", (["in"], ctypes.c_void_p)),      # IPersist
            COMMETHOD([], HRESULT, "IsDirty"),                                    # IPersistStream
            COMMETHOD([], HRESULT, "Load", (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "Save", (["in"], ctypes.c_void_p), (["in"], ctypes.c_int)),
            COMMETHOD([], HRESULT, "GetSizeMax", (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "BindToObject", (["in"], ctypes.c_void_p), (["in"], ctypes.c_void_p),
                      (["in"], ctypes.POINTER(GUID)), (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "BindToStorage", (["in"], ctypes.c_void_p), (["in"], ctypes.c_void_p),
                      (["in"], ctypes.POINTER(GUID)), (["out"], ctypes.POINTER(ctypes.POINTER(IPropertyBag)))),
        ]

    class IEnumMoniker(IUnknown):
        _iid_ = GUID("{00000102-0000-0000-C000-000000000046}")
        _methods_ = [
            COMMETHOD([], HRESULT, "Next", (["in"], ctypes.c_ulong),
                      (["in"], ctypes.POINTER(ctypes.POINTER(IMoniker))), (["in"], ctypes.POINTER(ctypes.c_ulong))),
        ]

    class ICreateDevEnum(IUnknown):
        _iid_ = GUID("{29840822-5B84-11D0-BD3B-00A0C911CE86}")
        _methods_ = [
            COMMETHOD([], HRESULT, "CreateClassEnumerator", (["in"], ctypes.POINTER(GUID)),
                      (["out"], ctypes.POINTER(ctypes.POINTER(IEnumMoniker))), (["in"], ctypes.c_ulong)),
        ]

    class VARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                    ("r3", ctypes.c_ushort), ("val", ctypes.c_void_p), ("pad", ctypes.c_void_p)]

    clsid_enum = GUID("{62BE5D10-60EB-11D0-BD3B-00A0C911CE86}")       # CLSID_SystemDeviceEnum
    video_cat = GUID("{860BB310-5D01-11D0-BD3B-00A0C911CE86}")        # CLSID_VideoInputDeviceCategory
    devenum = comtypes.CoCreateInstance(clsid_enum, ICreateDevEnum)
    enum = devenum.CreateClassEnumerator(ctypes.byref(video_cat), 0)
    names = []
    if not enum:                    # S_FALSE : aucun peripherique
        return names
    oleaut = ctypes.windll.oleaut32
    while True:
        mon = ctypes.POINTER(IMoniker)()
        got = ctypes.c_ulong()
        if enum.Next(1, ctypes.byref(mon), ctypes.byref(got)) != 0 or not got.value:
            break
        bag = mon.BindToStorage(None, None, ctypes.byref(IPropertyBag._iid_))
        var = VARIANT()
        name = "?"
        try:
            bag.Read("FriendlyName", ctypes.byref(var), None)
            if var.vt == 8 and var.val:                             # VT_BSTR
                name = ctypes.wstring_at(var.val)
        except OSError:
            pass
        finally:
            oleaut.VariantClear(ctypes.byref(var))
        names.append(name)
    return names


# --- logiciels de stream : prioritaires sur la carte -----------------------------------------

STREAM_APPS = {"obs64.exe", "obs32.exe", "obs.exe", "streamlabs obs.exe", "streamlabs desktop.exe",
               "xsplit.core.exe", "twitchstudio.exe", "meld studio.exe"}
SETTLE = 15.0                 # OBS lance depuis moins de 15 s : ses sources ne sont pas encore ouvertes


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_ulong), ("cntUsage", ctypes.c_ulong), ("th32ProcessID", ctypes.c_ulong),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_ulong),
                ("cntThreads", ctypes.c_ulong), ("th32ParentProcessID", ctypes.c_ulong),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", ctypes.c_ulong), ("szExeFile", ctypes.c_wchar * 260)]


def stream_app_pids():
    """Processus des logiciels de stream ouverts (OBS, Streamlabs, XSplit...)."""
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)                 # TH32CS_SNAPPROCESS
        if not snap or snap == ctypes.c_void_p(-1).value:
            return set()
        e = _PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        out = set()
        ok = k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() in STREAM_APPS:
                out.add(e.th32ProcessID)
            ok = k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(e))
        k32.CloseHandle(ctypes.c_void_p(snap))
        return out
    except (AttributeError, OSError):
        return set()


class StreamWatch:
    """Depuis quand un logiciel de stream tourne (nouveau processus = nouveau depart)."""

    def __init__(self, pids=stream_app_pids):
        self.pids, self.seen, self.since = pids, set(), None

    def poll(self):
        now = time.monotonic()
        cur = self.pids()
        if cur - self.seen:                        # logiciel lance (ou relance)
            self.since = now
        if not cur:
            self.since = None
        self.seen = cur
        return self.since

    def settled(self):
        return self.since is not None and time.monotonic() - self.since >= SETTLE


# --- lecture de l'image ----------------------------------------------------------------------

class VideoReader:
    """Lit un peripherique video en continu ; latest() rend la derniere image (BGR)."""

    def __init__(self, name):
        self.name = name
        self.frame = None
        self.t = 0.0
        self.error = None            # texte quand l'ouverture echoue (carte deja utilisee...)
        self.size = (0, 0)
        self.users = 0
        self.watch = StreamWatch()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="carte")
        self.thread.start()

    def _open(self):
        import cv2
        names = list_video_devices()
        if self.name not in names:
            self.error = "absent"
            return None
        cap = cv2.VideoCapture(names.index(self.name), cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap.release()
            self.error = "occupe"
            return None
        # La plus grande image proposee, a 60 images/s si possible.
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
        cap.set(cv2.CAP_PROP_FPS, 60)
        return cap

    def _run(self):
        cap, fails = None, 0
        shared = False            # ouverte alors qu'OBS tournait deja : la carte se partage
        refused = False           # refusee pendant qu'OBS tourne : on n'insiste plus
        next_poll = 0.0
        while not self.stop.is_set():
            now = time.monotonic()
            if now >= next_poll:
                before = self.watch.since
                since = self.watch.poll()
                next_poll = now + 0.25
                if since is None:
                    refused = False
                elif since != before and cap is not None and not shared:
                    # OBS vient de se lancer : la carte lui revient avant qu'il ouvre ses sources.
                    cap.release()
                    cap, self.frame, self.error = None, None, "obs"
                    continue
            if cap is None:
                if self.watch.since is not None and (refused or not self.watch.settled()):
                    self.error = self.error or "obs"     # OBS se lance ou garde la carte pour lui
                    self.stop.wait(0.5)
                    continue
                cap = self._open()
                if cap is None:
                    refused = self.watch.since is not None
                    self.stop.wait(2.0)              # carte absente ou occupee : on reessaie
                    continue
                shared = self.watch.since is not None
                fails = 0
            ok, img = cap.read()
            if not ok or img is None:
                fails += 1
                if fails > 60:                       # carte debranchee ou prise par un autre
                    cap.release()
                    cap, self.frame, self.error = None, None, "occupe"
                    refused = self.watch.since is not None
                else:
                    time.sleep(0.01)
                continue
            fails = 0
            self.error = None
            self.frame, self.t = img, time.monotonic()
            self.size = (img.shape[1], img.shape[0])
        if cap is not None:
            cap.release()

    def latest(self, max_age=1.0):
        if self.frame is None or time.monotonic() - self.t > max_age:
            return None
        return self.frame


_readers = {}
_lock = threading.Lock()


def reader(name):
    """Lecteur partage d'un peripherique (la carte ne s'ouvre qu'une fois, meme pour
    l'apercu de la fenetre de choix)."""
    with _lock:
        r = _readers.get(name)
        if r is None or not r.thread.is_alive():
            r = _readers[name] = VideoReader(name)
        r.users += 1
        return r


def release(r):
    with _lock:
        r.users -= 1
        if r.users <= 0:
            r.stop.set()
            if _readers.get(r.name) is r:
                del _readers[r.name]


def preview(name):
    """Image du peripherique pour l'apercu (lecteur deja ouvert ou ouvert pour l'occasion)."""
    r = _readers.get(name)
    return None if r is None else r.latest(2.0)


def blank():
    return np.zeros((1, 1, 3), np.uint8)
