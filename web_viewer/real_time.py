"""互联网 NTP 检查与异步校时；不启动 ROS 节点。"""
import json
import re
import subprocess
import threading
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
mutex=threading.Lock()
job={'state':'idle'}
SERVERS='106.55.184.199'


def run(args,timeout=12):
    p=subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout,
                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    encoding='oem' if __import__('os').name=='nt' else 'utf-8'
    out=p.stdout.decode(encoding,errors='replace');err=p.stderr.decode(encoding,errors='replace')
    if p.returncode:raise RuntimeError(err.strip() or out.strip() or '命令执行失败')
    return out.strip()


def inspect():
    from real_localization import keep_host_alive
    from real_system import connect,remote
    keep_host_alive()
    result={'checked_at':time.time(),'devices':[]}
    try:
        raw=run(['w32tm','/query','/status'])
        synced=bool(re.search(r'^Leap[^:]*:\s*0\b',raw,re.M))
        result['devices'].append({'name':'Windows','synchronized':synced,'details':raw})
    except Exception as e:result['devices'].append({'name':'Windows','error':str(e)})
    try:
        raw=run(['wsl.exe','-d','Ubuntu-24.04','--exec','bash','-c',
                 'LC_ALL=C timedatectl timesync-status; timedatectl show -p NTPSynchronized --value'])
        t0=time.time();epoch=run(['wsl.exe','-d','Ubuntu-24.04','--exec','date','+%s.%N']);t1=time.time()
        result['devices'].append({'name':'WSL / Docker','synchronized':raw.splitlines()[-1]=='yes',
            'offset_ms':round((float(epoch)-(t0+t1)/2)*1000,1),'uncertainty_ms':round((t1-t0)*500,1),'details':raw})
    except Exception as e:result['devices'].append({'name':'WSL / Docker','error':str(e)})
    client=None
    try:
        client=connect();code,raw,err=remote(client,'LC_ALL=C ntpq -pn')
        if code:raise RuntimeError(err or raw)
        t0=time.time();code,epoch,err=remote(client,'date +%s.%N');t1=time.time()
        if code:raise RuntimeError(err)
        result['devices'].append({'name':'域控','synchronized':any(line.startswith('*') for line in raw.splitlines()),
            'offset_ms':round((float(epoch)-(t0+t1)/2)*1000,1),'uncertainty_ms':round((t1-t0)*500,1),'details':raw})
    except Exception as e:result['devices'].append({'name':'域控','error':'无法检查域控 NTP：'+type(e).__name__})
    finally:
        if client:client.close()
    return result


def synchronize():
    from real_system import connect,remote
    from real_localization import keep_host_alive
    steps=[]
    try:
        keep_host_alive()
        # 固定脚本由操作系统 UAC 授权；后台任务不把等待授权误报为完成。
        path=ROOT/'runs/windows-time-sync.json';path.unlink(missing_ok=True)
        script=ROOT/'docker/sync-windows-time.ps1'
        quoted=str(script).replace("'","''")
        run(['powershell.exe','-NoProfile','-Command',
             "Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList "
             "'-NoProfile -ExecutionPolicy Bypass -File \""+quoted+"\"'"],timeout=150)
        if not path.exists():raise RuntimeError('Windows 授权取消或校时脚本未完成')
        report=json.loads(path.read_text(encoding='utf-8-sig'))
        steps.append({'device':'Windows','message':report.get('error') or report.get('resync','已提交校时')})
        config='[Time]\nNTP='+SERVERS+'\nFallbackNTP=\nPollIntervalMinSec=16\nPollIntervalMaxSec=64\n'
        import shlex
        run(['wsl.exe','-d','Ubuntu-24.04','-u','root','--exec','bash','-c',
             'mkdir -p /etc/systemd/timesyncd.conf.d; printf %s '+shlex.quote(config)+
             ' > /etc/systemd/timesyncd.conf.d/adtoolbox.conf; systemctl restart systemd-timesyncd'])
        steps.append({'device':'WSL / Docker','message':'已向互联网 NTP 请求同步'})
        client=connect()
        try:
            code,out,err=remote(client,
                'bash -c '+shlex.quote('set -e; systemctl stop ntp; trap "systemctl start ntp" EXIT; '
                    'cp -n /etc/ntp.conf /etc/ntp.conf.adtoolbox-backup; '
                    "sed -i -E '/^[[:space:]]*(pool|server|peer)[[:space:]]/d' /etc/ntp.conf; "
                    "printf '\\nserver "+SERVERS+" iburst minpoll 4 maxpoll 6\\n' >> /etc/ntp.conf; "
                    'timeout 15 ntpdate -u '+SERVERS))
            if code:raise RuntimeError('域控校时失败：'+(err or out)[-500:])
            steps.append({'device':'域控','message':out.strip()})
        finally:client.close()
        result=None
        for _ in range(3):
            time.sleep(3);result=inspect()
            if all(d.get('synchronized') for d in result['devices']):break
        job.update(state='done',steps=steps,result=result,
                   message='校时流程完成，以各端实际同步状态为准')
    except Exception as e:job.update(state='failed',steps=steps,message=str(e))
    finally:mutex.release()


def start():
    if not mutex.acquire(blocking=False):return dict(job)
    job.clear();job.update(state='running',message='正在校时；Windows 可能请求管理员授权')
    threading.Thread(target=synchronize,daemon=True).start()
    return dict(job)
