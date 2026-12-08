"""Native close confirmation and project task cleanup."""
from pathlib import Path
import subprocess
import threading
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def stop_tasks():
    path = '/mnt/'+ROOT.drive[0].lower()+'/'+ '/'.join(ROOT.parts[1:]) if ROOT.drive else str(ROOT)
    command = ['wsl.exe','-d','Ubuntu-24.04','--exec','python3',path+'/scripts/desktop_shutdown.py'] if ROOT.drive else ['python3',path+'/scripts/desktop_shutdown.py']
    # pythonw.exe 没有有效控制台句柄，禁止让 WSL 继承 stdin。
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', errors='replace', timeout=300,
                            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or '停止节点失败')
    try:
        request = urllib.request.Request('http://127.0.0.1:8767/api/shutdown',data=b'{}',
            headers={'Origin':'http://127.0.0.1:8767','Content-Type':'application/json'},method='POST')
        urllib.request.urlopen(request,timeout=5).close()
    except (OSError, TimeoutError):
        pass


class CloseController:
    def __init__(self, window, cleanup=stop_tasks, close_children=lambda:None):
        self.window, self.cleanup, self.close_children = window, cleanup, close_children
        self.busy = False
        self.finished = False

    def closing(self):
        if self.finished:
            return True
        if self.busy:
            return False
        if not self.window.create_confirmation_dialog('退出 ADToolBox',
                '是否退出 APP 并停止所有 ADToolBox 建图、定位、bag 播放及可视化节点？'):
            return False
        self.busy = True
        self.window.set_title('ADToolBox · 正在停止节点，请稍候…')
        threading.Thread(target=self.finish,daemon=True).start()
        return False

    def finish(self):
        try:
            self.cleanup()
        except Exception as error:
            self.busy = False
            self.window.set_title('ADToolBox')
            self.window.create_confirmation_dialog('暂未退出',f'节点清理未完成，APP 保持打开。请重试关闭。\n{error}')
            return
        self.finished = True
        try:
            self.close_children()
        finally:
            self.window.destroy()
