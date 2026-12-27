"""Capture de l'image de la fenetre du jeu : ePSXe, DuckStation, ou pour la PS2 la
fenetre qui affiche la carte d'acquisition (projecteur OBS...). Aucune lecture memoire."""

import ctypes
import ctypes.wintypes as wt
import os
import time

import numpy as np

import devices

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
kernel32.CloseHandle.argtypes = [wt.HANDLE]

try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
except (AttributeError, OSError):
    pass

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.EnumChildWindows.argtypes = [wt.HWND, WNDENUMPROC, wt.LPARAM]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.GetWindowDC.argtypes = [wt.HWND]
user32.GetWindowDC.restype = wt.HDC
user32.GetDC.argtypes = [wt.HWND]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.IsIconic.argtypes = [wt.HWND]
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD]
gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p,
                            ctypes.c_void_p, wt.UINT]
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]

SRCCOPY = 0x00CC0020
PW_CLIENTONLY = 0x1
PW_RENDERFULLCONTENT = 0x2


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


EMULATORS = {"epsxe": "epsxe", "duckstation": "duckstation"}   # source -> debut du nom du .exe
_exe_cache = {}


def process_exe(hwnd):
    """Nom du programme (en minuscules) qui possede la fenetre, ex. 'epsxe.exe'."""
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    pid = pid.value
    if pid in _exe_cache:
        return _exe_cache[pid]
    name = ""
    h = kernel32.OpenProcess(0x1000, False, pid)           # PROCESS_QUERY_LIMITED_INFORMATION
    if h:
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wt.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                name = os.path.basename(buf.value).lower()
        finally:
            kernel32.CloseHandle(h)
    if len(_exe_cache) > 500:
        _exe_cache.clear()
    _exe_cache[pid] = name
    return name


def _client_area(hwnd):
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    return r.right * r.bottom


def _render_child(top):
    """DuckStation (Qt) : l'image du jeu est dans une sous-fenetre, entre la barre d'outils et
    la barre d'etat ; c'est la plus grande sous-fenetre visible. Sans elle : la fenetre."""
    best = [0, top]

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            a = _client_area(hwnd)
            if a > best[0]:
                best[0], best[1] = a, hwnd
        return True

    user32.EnumChildWindows(top, WNDENUMPROC(cb), 0)
    return best[1] if best[0] >= 0.3 * _client_area(top) else top


def _is_menu(hwnd):
    """Menu deroulant ou petite fenetre d'outil de l'emulateur (pas l'image du jeu) :
    menu Windows (#32768), menu Qt de DuckStation (classe ...Popup...), fenetre d'outil."""
    cls = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, cls, 256)
    ex = user32.GetWindowLongW(hwnd, -20)            # GWL_EXSTYLE
    return cls.value == "#32768" or "Popup" in cls.value or bool(ex & 0x80)   # WS_EX_TOOLWINDOW


def find_emulator_windows(source):
    """Fenetres visibles de l'emulateur (reconnu a son programme, pas a son titre : un
    explorateur ouvert sur un dossier "EpsxE" a un titre qui commence pareil), les plus
    grandes d'abord. Liste de (fenetre a capturer, fenetre principale)."""
    prefix = EMULATORS[source]
    found = []

    def cb(hwnd, _):
        if (user32.IsWindowVisible(hwnd) and process_exe(hwnd).startswith(prefix)
                and not _is_menu(hwnd)):
            a = _client_area(hwnd)
            if a >= 160 * 120:
                target = _render_child(hwnd) if source == "duckstation" else hwnd
                found.append((a, target, hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    found.sort(key=lambda f: -f[0])
    return [(t, h) for _a, t, h in found]


def find_epsxe_window():
    """Fenetre d'ePSXe a capturer (la plus grande), ou None."""
    wins = find_emulator_windows("epsxe")
    return wins[0][0] if wins else None


def list_windows():
    """Titres des fenetres visibles (pour choisir la source PS2), les plus grandes d'abord."""
    found = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            title = window_title(hwnd)
            r = wt.RECT()
            user32.GetClientRect(hwnd, ctypes.byref(r))
            if title and r.right * r.bottom >= 160 * 120:
                found.append((r.right * r.bottom, title))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    out = []
    for _, t in sorted(found, reverse=True):
        if t not in out:
            out.append(t)
    return out


def list_windows_info():
    """Fenetres visibles assez grandes pour afficher le jeu, les plus grandes d'abord :
    (fenetre, titre, programme, largeur, hauteur). Celles de FM Speed Tool sont ecartees."""
    own = os.getpid()
    found = []
    cls = ctypes.create_unicode_buffer(64)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd) and not _hidden(hwnd):
            title = window_title(hwnd)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd") or title.startswith("FM Speed Tool"):
                return True
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            r = wt.RECT()
            user32.GetClientRect(hwnd, ctypes.byref(r))
            if title and pid.value != own and r.right * r.bottom >= 160 * 120:
                found.append((hwnd, title, process_exe(hwnd), r.right, r.bottom))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    found.sort(key=lambda f: -f[3] * f[4])
    return found


def _hidden(hwnd):
    """Fenetre presente mais pas affichee (applis Windows en veille, fenetres outils)."""
    cloaked = wt.DWORD()
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), 14, ctypes.byref(cloaked), 4)   # DWMWA_CLOAKED
    except (AttributeError, OSError):
        pass
    ex = ctypes.windll.user32.GetWindowLongW(wt.HWND(hwnd), -20)                                # GWL_EXSTYLE
    tool = ex & 0x80 and not ex & 0x40000                                                     # TOOLWINDOW sans APPWINDOW
    return bool(cloaked.value) or bool(tool)


def list_devices_info():
    """Cartes d'acquisition (et cameras) lues directement : (cle, nom, "", 0, 0)."""
    return [(devices.PREFIX + n, devices.PREFIX + n, "", 0, 0) for n in devices.list_video_devices()]


def preview(hwnd):
    """Image de la fenetre (meme recouverte : PrintWindow ; sinon copie de l'ecran), ou None.
    Carte d'acquisition ("device:<nom>") : derniere image de son lecteur."""
    if devices.is_device(hwnd):
        return devices.preview(devices.device_name(hwnd))
    try:
        img = _grab(hwnd, True)
        if img is None or img.max() < 8:          # rendu GPU que PrintWindow ne voit pas
            img = _grab(hwnd, False)
        return img
    except OSError:
        return None


def find_window_titled(title):
    """Fenetre visible dont le titre vaut exactement `title` (sinon le contient)."""
    exact, partial = [], []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            t = window_title(hwnd)
            if t == title:
                exact.append(hwnd)
            elif title and title.lower() in t.lower():
                partial.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return (exact or partial or [None])[0]


def window_title(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def client_rect_on_screen(hwnd):
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    p = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x, p.y, r.right, r.bottom


def _grab(hwnd, use_printwindow):
    x, y, w, h = client_rect_on_screen(hwnd)
    if w <= 0 or h <= 0:
        return None
    if use_printwindow:
        src = user32.GetDC(hwnd)
    else:
        src = user32.GetDC(None)
    mem = gdi32.CreateCompatibleDC(src)
    bmp = gdi32.CreateCompatibleBitmap(src, w, h)
    old = gdi32.SelectObject(mem, bmp)
    try:
        if use_printwindow:
            user32.PrintWindow(hwnd, mem, PW_CLIENTONLY | PW_RENDERFULLCONTENT)
        else:
            gdi32.BitBlt(mem, 0, 0, w, h, src, x, y, SRCCOPY)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(bmi)
        bmi.biWidth = w
        bmi.biHeight = -h
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        buf = np.empty((h, w, 4), dtype=np.uint8)
        gdi32.GetDIBits(mem, bmp, 0, h, buf.ctypes.data, ctypes.byref(bmi), 0)
        return buf[:, :, :3].copy()  # BGR
    finally:
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(hwnd if use_printwindow else None, src)


user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
GA_ROOT = 2


def is_covered(hwnd):
    """Une autre fenetre recouvre-t-elle la zone de jeu ? (la capture copie l'ecran)
    hwnd peut etre une sous-fenetre (DuckStation) : on compare les fenetres principales."""
    root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    x, y, w, h = client_rect_on_screen(hwnd)
    for fx, fy in ((0.5, 0.5), (0.1, 0.1), (0.9, 0.1), (0.1, 0.9), (0.9, 0.9)):
        top = user32.WindowFromPoint(wt.POINT(int(x + w * fx), int(y + h * fy)))
        if user32.GetAncestor(top, GA_ROOT) != root:
            return True
    return False


class DxgiGrabber:
    """Capture par duplication d'ecran DirectX (dxcam) : ~1 ms par image contre
    ~28 ms pour une copie GDI de 1920x1536, ce qui permet 60 img/s."""

    def __init__(self):
        import dxcam                      # absent -> ImportError, on reste en GDI
        self.dxcam = dxcam
        self.cams = {}
        self.last = None

    def _camera_for(self, x, y, w, h):
        """Ecran qui contient l'essentiel de la fenetre, et la partie visible dessus.
        Une fenetre qui deborde de quelques pixels (bord gauche a -3 apres un
        agrandissement) reste en DXGI : sinon copie GDI, 30 ms, ~29 img/s."""
        for idx in range(8):
            try:
                cam = self.cams.get(idx) or self.dxcam.create(output_idx=idx, output_color="BGR")
            except Exception:
                return None, None
            if cam is None:
                return None, None
            self.cams[idx] = cam
            d = cam._output.desc.DesktopCoordinates
            x0, y0 = max(x, d.left), max(y, d.top)
            x1, y1 = min(x + w, d.right), min(y + h, d.bottom)
            if x1 > x0 and y1 > y0 and (x1 - x0) * (y1 - y0) >= 0.95 * w * h:
                return cam, (x0 - d.left, y0 - d.top, x1 - d.left, y1 - d.top, x0 - x, y0 - y)
        return None, None

    def grab(self, rect):
        cam, region = self._camera_for(*rect)
        if cam is None:
            return None                   # fenetre a cheval sur deux ecrans : GDI
        frame = cam.grab(region=region[:4])
        if frame is not None:
            w, h = rect[2], rect[3]
            if frame.shape[:2] != (h, w):
                # Partie hors ecran : bandes noires (retirees ensuite avec les autres).
                full = np.zeros((h, w, 3), np.uint8)
                ox, oy = region[4], region[5]
                full[oy:oy + frame.shape[0], ox:ox + frame.shape[1]] = frame
                frame = full
            self.last = frame
        # Pas d'image neuve = ecran inchange depuis la derniere capture.
        return self.last if self.last is not None and self.last.shape[:2] == (rect[3], rect[2]) else None


# --- HDR de Windows -----------------------------------------------------------------------
# Ecran en HDR : la copie DXGI (Desktop Duplication, 8 bits) rend l'image delavee (+22 de
# luminosite en moyenne sur un duel DuckStation, 55 % des pixels a plus de 20 d'ecart) : les
# couleurs des fusions, equipements et panneaux ne sont plus reconnues. La copie GDI de
# l'ecran, elle, donne l'image du jeu telle quelle (ecart moyen < 1).

class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wt.DWORD), ("HighPart", ctypes.c_long)]


class _PathSource(ctypes.Structure):
    _fields_ = [("adapterId", _LUID), ("id", ctypes.c_uint32), ("modeInfoIdx", ctypes.c_uint32),
                ("statusFlags", ctypes.c_uint32)]


class _Rational(ctypes.Structure):
    _fields_ = [("n", ctypes.c_uint32), ("d", ctypes.c_uint32)]


class _PathTarget(ctypes.Structure):
    _fields_ = [("adapterId", _LUID), ("id", ctypes.c_uint32), ("modeInfoIdx", ctypes.c_uint32),
                ("outputTechnology", ctypes.c_int), ("rotation", ctypes.c_int),
                ("scaling", ctypes.c_int), ("refreshRate", _Rational),
                ("scanLineOrdering", ctypes.c_int), ("targetAvailable", wt.BOOL),
                ("statusFlags", ctypes.c_uint32)]


class _PathInfo(ctypes.Structure):
    _fields_ = [("sourceInfo", _PathSource), ("targetInfo", _PathTarget), ("flags", ctypes.c_uint32)]


class _ModeInfo(ctypes.Structure):
    _fields_ = [("infoType", ctypes.c_int), ("id", ctypes.c_uint32), ("adapterId", _LUID),
                ("data", ctypes.c_byte * 48)]


class _DeviceHeader(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("size", ctypes.c_uint32), ("adapterId", _LUID),
                ("id", ctypes.c_uint32)]


class _SourceName(ctypes.Structure):
    _fields_ = [("header", _DeviceHeader), ("viewGdiDeviceName", ctypes.c_wchar * 32)]


class _AdvancedColor(ctypes.Structure):
    _fields_ = [("header", _DeviceHeader), ("value", ctypes.c_uint32), ("colorEncoding", ctypes.c_int),
                ("bitsPerColorChannel", ctypes.c_uint32)]


class _MonitorInfoEx(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD), ("szDevice", ctypes.c_wchar * 32)]


def hdr_screens():
    """Noms GDI (\\\\.\\DISPLAY1...) des ecrans dont le HDR de Windows est active."""
    found = set()
    try:
        n_paths, n_modes = ctypes.c_uint32(), ctypes.c_uint32()
        if user32.GetDisplayConfigBufferSizes(2, ctypes.byref(n_paths), ctypes.byref(n_modes)):
            return found
        paths, modes = (_PathInfo * n_paths.value)(), (_ModeInfo * n_modes.value)()
        if user32.QueryDisplayConfig(2, ctypes.byref(n_paths), paths, ctypes.byref(n_modes),
                                     modes, None):
            return found
        for p in paths[:n_paths.value]:
            color = _AdvancedColor()
            color.header.type, color.header.size = 9, ctypes.sizeof(_AdvancedColor)
            color.header.adapterId, color.header.id = p.targetInfo.adapterId, p.targetInfo.id
            if user32.DisplayConfigGetDeviceInfo(ctypes.byref(color.header)) or not color.value & 2:
                continue
            name = _SourceName()
            name.header.type, name.header.size = 1, ctypes.sizeof(_SourceName)
            name.header.adapterId, name.header.id = p.sourceInfo.adapterId, p.sourceInfo.id
            if not user32.DisplayConfigGetDeviceInfo(ctypes.byref(name.header)):
                found.add(name.viewGdiDeviceName)
    except Exception:
        pass
    return found


user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
user32.MonitorFromWindow.restype = wt.HANDLE
user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.c_void_p]


def window_in_hdr(hwnd):
    """La fenetre est-elle sur un ecran dont le HDR de Windows est active ?"""
    screens = hdr_screens()
    if not screens:
        return False
    info = _MonitorInfoEx()
    info.cbSize = ctypes.sizeof(_MonitorInfoEx)
    mon = user32.MonitorFromWindow(hwnd, 2)                  # MONITOR_DEFAULTTONEAREST
    if not mon or not user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        return True
    return info.szDevice in screens


class WindowCapture:
    """Capture la zone client d'ePSXe telle qu'affichee a l'ecran : la fenetre doit
    etre visible (PrintWindow rend une image partielle et figee avec le GPU d'ePSXe).
    DXGI si possible (60 img/s), sinon copie GDI."""

    RESEARCH = 1.0                        # fenetre recouverte : nouvelle recherche toutes les 1 s
    MISSING_SEARCH = 0.5                  # aucune fenetre du jeu : recherche toutes les 0,5 s
    HDR_CHECK = 2.0                       # HDR de Windows verifie toutes les 2 s

    def __init__(self):
        self.hwnd = None
        self.title = None                 # None : emulateur ; sinon titre de la fenetre (PS2)
        self.emulator = "epsxe"           # "epsxe" ou "duckstation" (quand title vaut None)
        self.next_search = 0.0
        self.method = "screen"
        self.covered = False
        self.hdr = False                  # ecran du jeu en HDR : copie GDI (DXGI delave l'image)
        self.hdr_checked = -1e9
        self.reader = None                # carte d'acquisition lue directement (devices)
        try:
            self.dxgi = DxgiGrabber()
        except Exception:
            self.dxgi = None

    def _search(self):
        """Fenetre du jeu : parmi celles de l'emulateur, la plus grande non recouverte."""
        if self.title is not None:
            return find_window_titled(self.title)
        wins = find_emulator_windows(self.emulator)
        for target, _top in wins:
            if not is_covered(target):
                return target
        return wins[0][0] if wins else None

    @property
    def device_error(self):
        """Carte lue directement : "occupe" (deja ouverte par un autre programme), "absent"."""
        return self.reader.error if self.reader is not None else None

    def ensure_window(self):
        if self.reader is not None:
            return True
        if self.hwnd and user32.IsWindowVisible(self.hwnd):
            return True
        now = time.monotonic()
        if self.hwnd is None and now < self.next_search:
            return False                  # pas de fenetre : pas une recherche par image
        self.hwnd = self._search()
        self.next_search = now + (self.RESEARCH if self.hwnd is not None else self.MISSING_SEARCH)
        return self.hwnd is not None

    def reset(self):
        """Oublie la fenetre trouvee : elle est recherchee de nouveau (bouton Recaler)."""
        if self.reader is not None:
            return                        # carte lue directement : rien a rechercher
        self.hwnd = None
        self.next_search = 0.0

    def set_source(self, title, emulator="epsxe"):
        """title None = fenetre de l'emulateur (ePSXe ou DuckStation) ; un titre = fenetre
        de la carte d'acquisition (PS2)."""
        if title != self.title or emulator != self.emulator:
            self.title = title
            self.emulator = emulator
            self.hwnd = None
            self.next_search = 0.0
            if self.reader is not None:
                devices.release(self.reader)
                self.reader = None
            if devices.is_device(title):  # carte lue directement : pas de fenetre a l'ecran
                self.reader = devices.reader(devices.device_name(title))
                self.hwnd = title

    def grab(self):
        if self.reader is not None:
            self.covered = self.hdr = False
            self.method = "carte"
            return self.reader.latest()
        if not self.ensure_window() or user32.IsIconic(self.hwnd):
            return None
        self.covered = is_covered(self.hwnd)
        if self.covered and time.monotonic() >= self.next_search:
            # Recouverte : peut-etre une autre fenetre du meme programme (ou une fenetre prise
            # par erreur au lancement) ; on recherche, sans rester bloque sur la premiere.
            self.next_search = time.monotonic() + self.RESEARCH
            other = self._search()
            if other and other != self.hwnd:
                self.hwnd = other
                self.covered = is_covered(other)
        if self.covered:
            return None  # l'image serait celle de la fenetre du dessus
        now = time.monotonic()
        if now - self.hdr_checked >= self.HDR_CHECK:
            self.hdr_checked = now
            self.hdr = window_in_hdr(self.hwnd)
        if self.dxgi is not None and not self.hdr:
            try:
                img = self.dxgi.grab(client_rect_on_screen(self.hwnd))
            except Exception:
                self.dxgi = None          # pilote ou session incompatibles : GDI
                img = None
            if img is not None:
                self.method = "dxgi"
                return img
        if self.hdr:
            self.method = "screen"
        img = _grab(self.hwnd, self.method == "printwindow")
        if img is not None and self.method == "printwindow" and img.max() < 8:
            # Rendu OpenGL/D3D non capture par PrintWindow : on bascule sur l'ecran.
            self.method = "screen"
            img = _grab(self.hwnd, False)
        return img
