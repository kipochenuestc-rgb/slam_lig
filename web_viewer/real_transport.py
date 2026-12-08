"""管理只读域控数据桥，不发布任何车辆控制指令。"""
import os
from pathlib import Path
import subprocess
import sys
import threading
import json
import time

ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'runs/real-transport'
lock=threading.Lock()
process=None


def active():
    return (process is not None and process.poll() is None) or health().get('alive',False)


def health():
    try:
        data=json.loads((RUNTIME/'data-status.json').read_text())
        data['alive']=time.time()-data['updated_at']<5
        return data
    except (OSError,ValueError,KeyError):return {'alive':False}


def operate(action):
    global process
    RUNTIME.mkdir(parents=True,exist_ok=True)
    with lock:
        if action=='logs':
            p=RUNTIME/'bridge.log'
            return p.read_text(encoding='utf-8',errors='replace')[-12000:] if p.exists() else '暂无日志'
        if action=='stop':
            (RUNTIME/'stop').touch()
            if process is not None and process.poll() is None:
                try:process.wait(timeout=8)
                except subprocess.TimeoutExpired:raise RuntimeError('数据桥退出未确认')
            deadline=time.monotonic()+8
            while health().get('alive') and time.monotonic()<deadline:time.sleep(.1)
            if health().get('alive'):raise RuntimeError('数据桥退出未确认')
            return '只读数据桥已停止'
        if action!='start':raise ValueError('未知操作')
        raise RuntimeError('数据桥已停用：实车改为 Domain 0 直接 DDS 通信')
