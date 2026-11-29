from pathlib import Path
import argparse
import ctypes
from ctypes import wintypes
import os
import webbrowser
import socket
import sys
import threading
import time

import uvicorn
from studio_api import app


def apply_windows_window_icon(icon_path):
    """Set the native window icons used by the title bar and taskbar."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    image_icon = 1
    load_from_file = 0x0010
    wm_seticon = 0x0080
    icon_small, icon_big = 0, 1
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND, ctypes.POINTER(wintypes.DWORD),
    ]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.SendMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ]
    enum_window_callback = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM,
    )
    user32.EnumWindows.argtypes = [enum_window_callback, wintypes.LPARAM]
    small_icon = user32.LoadImageW(None, str(icon_path), image_icon, 16, 16, load_from_file)
    large_icon = user32.LoadImageW(None, str(icon_path), image_icon, 32, 32, load_from_file)
    if not small_icon or not large_icon:
        error = ctypes.get_last_error()
        raise OSError(error, f"无法加载 ADToolBox 图标：{icon_path}")

    process_id = os.getpid()

    @enum_window_callback
    def set_icon(hwnd, _):
        window_process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_process_id))
        if window_process_id.value != process_id:
            return True

        length = user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, len(title))
        if title.value == "ADToolBox":
            user32.SendMessageW(hwnd, wm_seticon, icon_small, small_icon)
            user32.SendMessageW(hwnd, wm_seticon, icon_big, large_icon)
            return False
        return True

    user32.EnumWindows(set_icon, 0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--web", action="store_true", help="仅启动 Web 服务")
    args = parser.parse_args()
    if sys.platform == "win32" and not args.web:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        set_app_id = shell32.SetCurrentProcessExplicitAppUserModelID
        set_app_id.argtypes = [wintypes.LPCWSTR]
        set_app_id.restype = ctypes.c_long
        result = set_app_id("ADToolBox.Desktop")
        if result:
            raise OSError(result, "Windows 拒绝设置 ADToolBox 应用标识")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", args.port))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, use_colors=False))
        print(url, flush=True)
        if args.web:
            server.run(sockets=[sock])
            return
        import webview
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        try:
            while thread.is_alive() and not server.started:
                time.sleep(.05)
            if not server.started:
                raise RuntimeError("FastAPI 服务启动失败")
            class MapPicker:
                def open_vector_editor(self):
                    return webbrowser.open("https://tools.tier4.jp/vector_map_builder_ll2/", new=2)

                def choose_directory(self):
                    folders = window.create_file_dialog(webview.FileDialog.FOLDER)
                    return folders[0] if folders else None

            icon_path = Path(__file__).resolve().parent / "public" / "toolbox.ico"
            window = webview.create_window("ADToolBox", url, js_api=MapPicker(), width=1380, height=900, min_size=(800,600))
            if sys.platform == "win32":
                window.events.shown += lambda: apply_windows_window_icon(icon_path)
            webview.start(icon=str(icon_path))
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    main()
