from pathlib import Path
import argparse
import ipaddress
import re
from urllib.parse import urlencode
import ctypes
from ctypes import wintypes
import webbrowser
import socket
import sys
import threading
import time

import uvicorn
from studio_api import app
from desktop_lifecycle import CloseController, stop_tasks
from windows_identity import set_window_identity


def apply_windows_window_icon(icon_path, hwnd):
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
    user32.SendMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    set_class_icon = user32.SetClassLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.SetClassLongW
    set_class_icon.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    set_class_icon.restype = ctypes.c_size_t
    small_icon = user32.LoadImageW(None, str(icon_path), image_icon, 16, 16, load_from_file)
    large_icon = user32.LoadImageW(None, str(icon_path), image_icon, 32, 32, load_from_file)
    if not small_icon or not large_icon:
        error = ctypes.get_last_error()
        raise OSError(error, f"无法加载 ADToolBox 图标：{icon_path}")

    set_window_identity(hwnd, icon_path)
    # Windows 任务栏也可能读取窗口类图标，覆盖 Python 的默认图标。
    set_class_icon(hwnd, -14, large_icon)  # GCLP_HICON
    set_class_icon(hwnd, -34, small_icon)  # GCLP_HICONSM
    user32.SendMessageW(hwnd, wm_seticon, icon_small, small_icon)
    user32.SendMessageW(hwnd, wm_seticon, icon_big, large_icon)
    user32.SendMessageW(hwnd, wm_seticon, 2, small_icon)  # ICON_SMALL2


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
            try:
                server.run(sockets=[sock])
            finally:
                stop_tasks()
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
                def open_terminal_window(self, host, username, profile_login):
                    host = str(ipaddress.IPv4Address(host))
                    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}", username):
                        raise ValueError("SSH 用户名无效")
                    params = dict(host=host, username=username)
                    if profile_login is True:
                        params["auth"] = "profile"
                    webview.create_window(
                        f"SSH · {username}@{host}", url + "vehicle-ssh.html?" + urlencode(params),
                        width=960, height=600, min_size=(420, 240), on_top=True,
                    )
                    return True

                def open_vector_editor(self):
                    return webbrowser.open("https://tools.tier4.jp/vector_map_builder_ll2/", new=2)

                def choose_directory(self, kind='bags'):
                    directory = Path(__file__).resolve().parent.parent / ('maps' if kind == 'maps' else 'bags')
                    directory.mkdir(exist_ok=True)
                    folders = window.create_file_dialog(webview.FileDialog.FOLDER, directory=str(directory))
                    return folders[0] if folders else None

            icon_path = Path(__file__).resolve().parent / "public" / "toolbox.ico"
            window = webview.create_window("ADToolBox", url + "?desktop=1", js_api=MapPicker(), width=1380, height=900, min_size=(800,600))
            def close_children():
                for child in list(webview.windows):
                    if child is not window:
                        child.destroy()
            close_controller = CloseController(window, close_children=close_children)
            window.events.closing += close_controller.closing
            if sys.platform == "win32":
                # 在窗口首次加入任务栏前设置，避免 Shell 缓存 Python 的分组图标。
                window.events.before_show += lambda: apply_windows_window_icon(
                    icon_path, window.native.Handle.ToInt64(),
                )
            webview.start(icon=str(icon_path))
        finally:
            try:
                if 'close_controller' not in locals() or not close_controller.finished:
                    stop_tasks()
            finally:
                server.should_exit = True
                thread.join(5)


if __name__ == "__main__":
    main()
