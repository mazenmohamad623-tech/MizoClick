"""Windows-only platform adapter. No general command or keystroke injection."""
import ctypes as C
from ctypes import wintypes as W
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import time

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal
from .actions import PolicyError, Scope, no_link
from .config import hotkey

WIN = os.name == 'nt'
SIGNED_PTR = C.c_ssize_t
UNSIGNED_PTR = C.c_size_t
if WIN:
    U = C.WinDLL('user32', use_last_error=True)
    K = C.WinDLL('kernel32', use_last_error=True)

    def bind(lib, name, result, *args):
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, result
        return fn

    fixed_type = bind(K, 'GetDriveTypeW', W.UINT, W.LPCWSTR)
    fore = bind(U, 'GetForegroundWindow', W.HWND)
    tid_of = bind(U, 'GetWindowThreadProcessId', W.DWORD, W.HWND, C.POINTER(W.DWORD))
    window_class = bind(U, 'GetClassNameW', C.c_int, W.HWND, W.LPWSTR, C.c_int)
    style_of = bind(U, 'GetWindowLongW', W.LONG, W.HWND, C.c_int)
    ancestor = bind(U, 'GetAncestor', W.HWND, W.HWND, W.UINT)
    send_t = bind(U, 'SendMessageTimeoutW', SIGNED_PTR, W.HWND, W.UINT, UNSIGNED_PTR, SIGNED_PTR,
                  W.UINT, W.UINT, C.POINTER(UNSIGNED_PTR))

    class GUIINFO(C.Structure):
        _fields_ = [('cbSize', W.DWORD), ('flags', W.DWORD), ('hwndActive', W.HWND), ('hwndFocus', W.HWND),
                    ('hwndCapture', W.HWND), ('hwndMenuOwner', W.HWND), ('hwndMoveSize', W.HWND),
                    ('hwndCaret', W.HWND), ('rcCaret', W.RECT)]

    gui_info = bind(U, 'GetGUIThreadInfo', W.BOOL, W.DWORD, C.POINTER(GUIINFO))


def fixed(path):
    return WIN and bool(path.drive) and fixed_type(path.anchor) == 3  # DRIVE_FIXED, not network/removable


def make_scope(qpaths):
    env = os.environ
    excluded = [env.get(key) for key in ('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial')]
    home = env.get('USERPROFILE')
    if home:
        excluded += [Path(home) / 'OneDrive', *Path(home).glob('OneDrive -*')]
    return Scope(qpaths, fixed, excluded)


class WindowsPlatform:
    def __init__(self, queue_capture):
        self.queue_capture = queue_capture

    def open_folder(self, p):
        self._windows()
        os.startfile(str(p), 'open')

    def app_path(self, name):
        self._windows()
        system = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32'
        if name == 'notepad':
            candidates = [system / 'notepad.exe']
        elif name == 'calculator':
            candidates = [system / 'calc.exe']
        elif name == 'vscode':
            candidates = [Path(base).joinpath(*suffix) for key, suffix in (
                ('LOCALAPPDATA', ('Programs', 'Microsoft VS Code', 'Code.exe')),
                ('ProgramFiles', ('Microsoft VS Code', 'Code.exe')),
                ('ProgramFiles(x86)', ('Microsoft VS Code', 'Code.exe')),
            ) if (base := os.environ.get(key))]
        else:
            raise PolicyError('App is not allowlisted.')
        for exe in candidates:
            if not fixed(exe):
                continue
            try:
                for part in (*reversed(exe.parents), exe):
                    no_link(part)
                if exe.is_file():
                    return exe
            except OSError:
                continue
        raise PolicyError(f'{name} not found in the allowlisted installation paths.')

    def launch(self, exe):
        self._windows()
        subprocess.Popen([str(exe)], cwd=str(exe.parent), shell=False)

    def open_link(self, link):
        self._windows()
        os.startfile(link)

    def move(self, a, b):
        self._windows()
        # On Windows, os.rename fails if target already exists. No copying or replacement fallback.
        os.rename(a, b)

    def trash(self, p):
        self._windows()
        # Import modern implementation directly. No legacy shell or permanent-delete fallback.
        try:
            from send2trash.win.modern import send2trash
        except ImportError as exc:
            raise PolicyError('Modern Recycle Bin support needs pywin32. Nothing was deleted.') from exc
        send2trash(str(p))
        if os.path.lexists(p):
            raise PolicyError('The Recycle Bin operation did not move the file.')

    @staticmethod
    def _windows():
        if not WIN:
            raise PolicyError('This action needs Windows.')

    def _audio(self):
        self._windows()
        from pycaw.pycaw import AudioUtilities
        device = AudioUtilities.GetSpeakers()
        if device is None:
            raise PolicyError('No active Windows audio output.')
        return device.EndpointVolume

    def volume(self, percent):
        self._audio().SetMasterVolumeLevelScalar(percent / 100, None)
        return f'Volume set to {percent}%.'

    def mute(self, muted):
        self._audio().SetMute(int(muted), None)
        return 'Audio muted.' if muted else 'Audio unmuted.'

    def request_capture(self):
        self.queue_capture()
        return 'Screenshot selector opened. Image will not be sent to the model.'


class NativeEvents(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, _event, message):
        if WIN:
            msg = W.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam in (31701, 31702, 31703):
                self.callback(int(msg.wParam))
                return True, 0
        return False, 0


class GlobalKeys(QObject):
    radial = Signal()
    command = Signal()
    voice = Signal()

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.reg = []
        self.hook = self.callback = None
        self.down = None
        self.events = NativeEvents(
            lambda i: {31701: self.radial, 31702: self.command, 31703: self.voice}[i].emit())
        if WIN:
            app.installNativeEventFilter(self.events)

    def configure(self, cfg):
        self.clear()
        if not WIN:
            return ['Windows global input hooks are unavailable on this platform.']
        errors = []
        reg = bind(U, 'RegisterHotKey', W.BOOL, W.HWND, C.c_int, W.UINT, W.UINT)
        for i, spec in ((31701, cfg.radial_hotkey), (31702, cfg.command_hotkey),
                        (31703, cfg.voice_hotkey)):
            if reg(None, i, *hotkey(spec)):
                self.reg.append(i)
            else:
                errors.append(f'Hotkey unavailable: {spec}. Use the tray menu or change it in Settings.')
        if cfg.mouse_button != 'Off':
            if not self._install(int(cfg.mouse_button[-1]), cfg.hold_ms):
                errors.append('Mouse side button hook did not start. Use the keyboard or tray.')
        return errors

    def _install(self, button, hold_ms):
        class MouseInfo(C.Structure):
            _fields_ = [('pt', W.POINT), ('mouseData', W.DWORD), ('flags', W.DWORD),
                        ('time', W.DWORD), ('extra', UNSIGNED_PTR)]
        callback_type = C.WINFUNCTYPE(SIGNED_PTR, C.c_int, W.WPARAM, W.LPARAM)
        install = bind(U, 'SetWindowsHookExW', W.HANDLE, C.c_int, callback_type, W.HINSTANCE, W.DWORD)
        next_hook = bind(U, 'CallNextHookEx', SIGNED_PTR, W.HANDLE, C.c_int, W.WPARAM, W.LPARAM)
        module = bind(K, 'GetModuleHandleW', W.HMODULE, W.LPCWSTR)

        @callback_type
        def handler(code, msg, addr):
            if code == 0 and msg in (0x020B, 0x020C):  # WM_XBUTTONDOWN/UP
                data = MouseInfo.from_address(addr)
                if data.mouseData >> 16 == button and not data.flags & 1:  # never injected events
                    if msg == 0x020B:
                        self.down = self.down or time.monotonic()
                    else:
                        started, self.down = self.down, None
                        if started and (time.monotonic() - started)*1000 >= hold_ms:
                            self.radial.emit()
                    # Reserve this button while enabled, even for short taps.
                    return 1
            return next_hook(None, code, msg, addr)

        self.callback = handler
        self.hook = install(14, handler, module(None), 0)  # WH_MOUSE_LL
        return bool(self.hook)

    def clear(self):
        if WIN:
            if self.hook:
                bind(U, 'UnhookWindowsHookEx', W.BOOL, W.HANDLE)(self.hook)
            unregister = bind(U, 'UnregisterHotKey', W.BOOL, W.HWND, C.c_int)
            for i in self.reg:
                unregister(None, i)
        self.reg.clear()
        self.hook = self.callback = self.down = None


@dataclass(frozen=True)
class Selection:
    text: str = ''
    editable: object = None


@dataclass(frozen=True)
class EditTarget:
    root: int
    control: int
    pid: int
    start: int
    end: int
    text: str


def foreground():
    return (fore() or 0) if WIN else 0


def _send(hwnd, msg, w=0, l=0):
    out = UNSIGNED_PTR()
    if not send_t(hwnd, msg, w, l, 0x0002 | 0x0020, 90, C.byref(out)):
        raise PolicyError('The selected window stopped responding or denied access.')
    return out.value


def _proc(hwnd):
    pid = W.DWORD()
    tid = tid_of(hwnd, C.byref(pid))
    return tid, pid.value


def _focus(tid):
    g = GUIINFO()
    g.cbSize = C.sizeof(g)
    return g.hwndFocus if gui_info(tid, C.byref(g)) else None


def _classic(root, control=None):
    tid, pid = _proc(root)
    hwnd = control or _focus(tid)
    if not hwnd or root != ancestor(hwnd, 2) or pid != _proc(hwnd)[1]:
        return None
    cls = C.create_unicode_buffer(64)
    window_class(hwnd, cls, 64)
    if cls.value.lower() != 'edit':
        return None
    style = style_of(hwnd, -16)
    if style & 0x20 or _send(hwnd, 0x00D2):  # ES_PASSWORD or EM_GETPASSWORDCHAR
        return Selection()  # Never fall through to another provider for a password field.
    a, b = W.DWORD(), W.DWORD()
    _send(hwnd, 0x00B0, C.addressof(a), C.addressof(b))  # EM_GETSEL
    if b.value <= a.value or b.value - a.value > 4500:
        return Selection()
    length = _send(hwnd, 0x000E)  # WM_GETTEXTLENGTH
    if length > 100_000:
        return None
    buf = C.create_unicode_buffer(length + 1)
    _send(hwnd, 0x000D, length + 1, C.addressof(buf))
    text = buf.value
    utf16 = text.encode('utf-16-le', 'surrogatepass')
    selected = utf16[a.value*2:b.value*2].decode('utf-16-le', 'replace')
    return Selection(selected, None if style & 0x800 else EditTarget(root, hwnd, pid, a.value, b.value, text))


def selection(root):
    if not WIN or not root or foreground() != root or _proc(root)[1] == os.getpid():
        return Selection()
    try:
        classic = _classic(root)
        if classic is not None:
            return classic if foreground() == root else Selection()
    except (PolicyError, OSError):
        return Selection()
    # No clipboard fallback. Use accessibility TextPattern, read only.
    try:
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        try:
            dll = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'UIAutomationCore.dll'
            mod = comtypes.client.GetModule(str(dll))
            automation = comtypes.client.CreateObject(mod.CUIAutomation8, interface=mod.IUIAutomation)
            try:
                fast = automation.QueryInterface(mod.IUIAutomation2)
                fast.ConnectionTimeout = 250
                fast.TransactionTimeout = 350
            except Exception:
                pass
            node = automation.GetFocusedElement()
            if not node or node.CurrentIsPassword or node.CurrentProcessId != _proc(root)[1]:
                return Selection()
            pattern = node.GetCurrentPattern(10014)  # TextPattern
            if not pattern:
                return Selection()
            ranges = pattern.QueryInterface(mod.IUIAutomationTextPattern).GetSelection()
            if ranges.Length != 1 or foreground() != root:
                return Selection()
            text = ranges.GetElement(0).GetText(4501)
            if len(text) > 4500 or foreground() != root:
                return Selection()
            return Selection(text)
        finally:
            comtypes.CoUninitialize()
    except Exception:
        return Selection()


def replace(target, text):
    if not WIN or not isinstance(target, EditTarget) or '\0' in text or len(text) > 4500:
        raise PolicyError('Replace is only available for a supported local Edit control.')
    current = _classic(target.root, target.control)
    if not current or current.editable != target:
        raise PolicyError('The original selection or text changed. Copy and paste manually.')
    buf = C.create_unicode_buffer(text)
    _send(target.control, 0x00C2, 1, C.addressof(buf))  # EM_REPLACESEL, with undo
