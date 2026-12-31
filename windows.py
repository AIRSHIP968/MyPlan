import ctypes
import subprocess
import sys
import winreg
from pathlib import Path
from ctypes.wintypes import MSG
from PySide6.QtCore import QAbstractNativeEventFilter, QTimer

RUN = r'Software\Microsoft\Windows\CurrentVersion\Run'


def startup(enabled=None):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_READ if enabled is None else winreg.KEY_WRITE) as key:
        if enabled is None:
            try:
                return bool(winreg.QueryValueEx(key, 'ShishiReminder')[0])
            except FileNotFoundError:
                return False
        if enabled:
            args = [sys.executable] if getattr(sys, 'frozen', False) else [
                str(Path(sys.executable).with_name('pythonw.exe')), str(Path(sys.argv[0]).resolve())]
            winreg.SetValueEx(key, 'ShishiReminder', 0, winreg.REG_SZ,
                              subprocess.list2cmdline(args+['--tray']))
        elif startup():
            winreg.DeleteValue(key, 'ShishiReminder')


class Hotkey(QAbstractNativeEventFilter):
    def __init__(self, app, callback):
        super().__init__()
        self.callback = callback
        self.ok = ctypes.windll.user32.RegisterHotKey(None, 712, 0x4003, ord('N'))
        if self.ok:
            app.installNativeEventFilter(self)
            app.aboutToQuit.connect(lambda: ctypes.windll.user32.UnregisterHotKey(None, 712))

    def nativeEventFilter(self, kind, message):
        msg = MSG.from_address(int(message))
        if msg.message == 0x312 and msg.wParam == 712:
            QTimer.singleShot(0, self.callback)
            return True, 0
        return False, 0


