"""本机工作区的交互式 OpenSSH 终端。"""
import asyncio
import ipaddress
import re
import shutil
import subprocess
from pathlib import Path
from contextlib import suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Request, HTTPException

router = APIRouter()


@router.get('/api/docker/graph')
def graph_status():
    import docker_graph
    return docker_graph.status()


@router.post('/api/docker/graph/{action}')
def graph_action(action: str, request: Request, profile: str = 'mapping'):
    if request.headers.get('origin') != str(request.base_url).rstrip('/'):
        raise HTTPException(403,'请从本机界面操作')
    if action not in {'start','stop'} or profile not in {'mapping','localization'}:
        raise HTTPException(400,'无效节点图操作')
    import docker_graph
    try:return docker_graph.operate(action,profile)
    except Exception as error:raise HTTPException(502,str(error)) from error


@router.websocket("/api/vehicle/terminal")
async def vehicle_terminal(ws: WebSocket, host: str, username: str):
    await terminal_session(ws, host, username)


@router.websocket('/api/docker/terminal')
async def docker_terminal(ws: WebSocket, profile: str = 'mapping'):
    if profile not in {'mapping', 'localization'}:
        await ws.close(code=1008)
        return
    await terminal_session(ws, docker_profile=profile)


async def terminal_session(ws, host=None, username=None, docker_profile=None):
    if ws.url.hostname not in {"127.0.0.1", "localhost"} or ws.headers.get("origin") != f"http://{ws.url.netloc}":
        await ws.close(code=1008)
        return
    await ws.accept()
    terminal = None
    tasks = []
    try:
        from winpty import PTY
        terminal = PTY(80, 24)
        if docker_profile:
            wsl = shutil.which('wsl.exe')
            if not wsl:
                raise ValueError('找不到 WSL，请检查本机安装')
            directory = str(Path(__file__).resolve().parents[1] / 'docker')
            terminal.spawn(wsl, ' ' + subprocess.list2cmdline([
                '-d', 'Ubuntu-24.04', '--cd', directory, '--exec',
                'bash', './enter-docker.sh', docker_profile]))
        else:
            host = str(ipaddress.IPv4Address(host))
            if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}", username):
                raise ValueError("SSH 用户名无效")
            ssh = shutil.which("ssh.exe")
            if not ssh:
                raise ValueError("请安装 Windows OpenSSH 客户端")
            terminal.spawn(ssh, f" -tt -e none -o ConnectTimeout=10 -l {username} {host}")

        async def output():
            while True:
                try:
                    data = terminal.read(blocking=False)
                except Exception:
                    if terminal.isalive():
                        raise
                    break
                if data:
                    await ws.send_text(data)
                elif not terminal.isalive():
                    break
                else:
                    await asyncio.sleep(.025)

        async def keyboard():
            while True:
                event = await ws.receive_json()
                if event["type"] == "input":
                    terminal.write(event["data"])
                elif event["type"] == "resize":
                    terminal.set_size(max(2, min(500, int(event["cols"]))),
                                      max(1, min(250, int(event["rows"]))))

        tasks = [asyncio.create_task(output()), asyncio.create_task(keyboard())]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
        await ws.close()
    except WebSocketDisconnect:
        pass
    except Exception as error:
        with suppress(RuntimeError, OSError):
            await ws.send_text(f"\r\n终端错误：{error}\r\n")
            await ws.close(code=1011)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        # 释放 Windows 伪控制台，同时关闭该会话的 SSH 客户端。
        terminal = None
