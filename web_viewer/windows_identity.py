"""为 Windows 窗口设置独立的任务栏身份，避免继承 Microsoft Store Python。"""

import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys
import uuid


class GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    def __init__(self, value):
        super().__init__()
        self.data[:] = uuid.UUID(value).bytes_le


class PropertyKey(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class VariantValue(ctypes.Union):
    _fields_ = [("text", ctypes.c_wchar_p), ("storage", ctypes.c_ubyte * 16)]


class PropVariant(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort), ("reserved1", ctypes.c_ushort),
        ("reserved2", ctypes.c_ushort), ("reserved3", ctypes.c_ushort),
        ("value", VariantValue),
    ]


def set_window_identity(hwnd, icon_path):
    """直接覆盖窗口 Shell 属性；Store Python 的进程身份会盖过进程级设置。"""
    shell32 = ctypes.WinDLL("shell32")
    get_store = shell32.SHGetPropertyStoreForWindow
    get_store.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    get_store.restype = ctypes.HRESULT
    store = ctypes.c_void_p()
    iid = GUID("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")
    get_store(hwnd, ctypes.byref(iid), ctypes.byref(store))
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    set_value = ctypes.WINFUNCTYPE(
        ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(PropertyKey), ctypes.POINTER(PropVariant),
    )(table[6])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
    script = Path(__file__).resolve().with_name("desktop.py")
    properties = {
        2: subprocess.list2cmdline([sys.executable, str(script)]),  # RelaunchCommand
        3: str(Path(icon_path).resolve()) + ",0",  # RelaunchIconResource
        4: "ADToolBox",  # RelaunchDisplayNameResource
        5: "ADToolBox.Desktop",  # AppUserModel.ID
    }
    try:
        for pid, text in properties.items():
            key = PropertyKey(GUID("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), pid)
            value = PropVariant(vt=31)  # VT_LPWSTR
            value.value.text = text
            set_value(store, ctypes.byref(key), ctypes.byref(value))
    finally:
        release(store)
