"""Local FastAPI service for the mapping and Gaode projection desktop."""
import hashlib
import ipaddress
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from xml.sax.saxutils import escape

import httpx
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from rosbags.rosbag2 import ReaderError
from uuid import UUID
from vehicle_terminal import router as vehicle_terminal_router
from real_system import router as real_system_router
from navigation import router as navigation_router
import localization_jobs
from localization_view import bag_info, map_positions
from map_directory import resolve_map_directory
from projection import _pcd_sample, project, project_autoware

HERE = Path(__file__).resolve().parent
PUBLIC = HERE / "public"
RUNS = HERE.parent / "runs"
DEFAULT_BAGS = HERE.parent / "bags"
DEFAULT_MAPS = HERE.parent / "maps"
WORKER = "http://127.0.0.1:8767"
FILES = {"metadata.json", "points.bin", "tracks.json", "colors.bin", "pointcloud_2d.geojson"}


def ensure_worker():
    def ready(client):
        try:
            return client.get(WORKER + "/api/health").json().get("service") == "slam_lig_web_viewer"
        except (httpx.HTTPError, ValueError):
            return False

    with httpx.Client(trust_env=False, timeout=1) as client:
        if ready(client):
            return
        node = shutil.which("node") or next(iter(Path("C:/Program Files/WindowsApps").glob(
            "*CodexPrimaryRuntime*/dependencies/node/bin/node.exe")), None)
        if not node:
            raise RuntimeError("找不到建图服务所需的 Node.js")
        child = subprocess.Popen([str(node), str(HERE / "server.mjs"), "--port", "8767", "--no-open"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(80):
            if ready(client):
                return
            if child.poll() is not None:
                break
            time.sleep(.1)
        raise RuntimeError("建图服务启动失败，请检查端口 8767")


@asynccontextmanager
async def lifespan(app):
    ensure_worker()
    async with httpx.AsyncClient(base_url=WORKER, trust_env=False, timeout=630) as client:
        app.state.worker = client
        yield


app = FastAPI(lifespan=lifespan)
app.include_router(vehicle_terminal_router)
app.include_router(real_system_router)
app.include_router(navigation_router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


external_maps = {}


def connect_vehicle_wifi(ssid: str, password: str):
    """通过 Windows WLAN 配置文件连接 WPA2 车辆网络，并清理临时凭据文件。"""
    if os.name != "nt":
        raise HTTPException(400, "车辆 Wi-Fi 连接仅支持 Windows 桌面版")
    if not ssid or len(ssid.encode("utf-8")) > 32 or any(ord(char) < 32 for char in ssid):
        raise HTTPException(400, "SSID 长度或字符无效")
    if not ((8 <= len(password) <= 63 and password.isascii() and password.isprintable())
            or re.fullmatch(r"[0-9a-fA-F]{64}", password)):
        raise HTTPException(400, "Wi-Fi 密码应为 8–63 位字符或 64 位十六进制密钥")
    netsh = shutil.which("netsh.exe") or shutil.which("netsh")
    if not netsh:
        raise HTTPException(503, "找不到 Windows netsh 工具")
    def wlan(*args, timeout=15):
        try:
            result = subprocess.run([netsh, "wlan", *args], capture_output=True, timeout=timeout,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired as error:
            raise HTTPException(504, "Windows WLAN 服务响应超时") from error
        output = (result.stdout or result.stderr).strip()
        try:
            message = output.decode("utf-8")
        except UnicodeDecodeError:
            message = output.decode("oem", errors="replace")
        if result.returncode:
            raise HTTPException(503, message or f"Windows WLAN 错误 {result.returncode}")
        return message

    def connected_to_vehicle():
        interfaces = wlan("show", "interfaces", timeout=5)
        return ssid in re.findall(r"(?m)^[ \t]*SSID[ \t]*:[ \t]*([^\r\n]+?)[ \t]*\r?$", interfaces)

    if connected_to_vehicle():
        return {"connected": True, "ssid": ssid}
    ssid_xml = escape(ssid)
    password_xml = escape(password)
    key_type = "networkKey" if len(password) == 64 else "passPhrase"
    profile = (
        '<?xml version="1.0"?><WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">'
        f"<name>{ssid_xml}</name><SSIDConfig><SSID><hex>{ssid.encode('utf-8').hex()}</hex>"
        f"<name>{ssid_xml}</name></SSID></SSIDConfig><connectionType>ESS</connectionType>"
        "<connectionMode>auto</connectionMode><MSM><security><authEncryption>"
        "<authentication>WPA2PSK</authentication><encryption>AES</encryption><useOneX>false</useOneX>"
        f"</authEncryption><sharedKey><keyType>{key_type}</keyType><protected>false</protected>"
        f"<keyMaterial>{password_xml}</keyMaterial></sharedKey></security></MSM></WLANProfile>"
    )
    temporary_profile = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".xml", delete=False) as file:
            temporary_profile = Path(file.name)
            file.write(profile)
        wlan("add", "profile", f"filename={temporary_profile}", "user=current")
        wlan("connect", f"name={ssid}")
    finally:
        if temporary_profile:
            temporary_profile.unlink(missing_ok=True)

    for _ in range(25):
        if connected_to_vehicle():
            return {"connected": True, "ssid": ssid}
        time.sleep(1)
    raise HTTPException(504, "已发起 Wi-Fi 连接，但 Windows 尚未确认连接成功")


@app.post("/api/vehicle/default-profile")
def default_vehicle_profile(request: Request):
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "请从本机界面操作")
    try:
        profile = json.loads((HERE / "config/vehicle.local.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError as error:
        raise HTTPException(404, "未找到默认配置，请导入实车 JSON") from error
    except (OSError, ValueError) as error:
        raise HTTPException(400, "无法读取默认实车配置") from error
    if not isinstance(profile, dict):
        raise HTTPException(400, "默认实车配置格式无效")
    public = {k: profile[k] for k in ("host", "username", "ssid", "mode", "scheme") if k in profile}
    return {**public, "useSpacePassword": profile.get("sshPassword") == " "}


@app.post("/api/vehicle/{action}")
def vehicle_login(action: str, request: Request, host: str = "192.168.10.5",
                   username: str = "root", scheme: str = "https", payload: dict | None = Body(None)):
    """校验域控地址，并为实车会话启动对应的客户端入口。"""
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "请从本机界面操作")
    try:
        host = str(ipaddress.IPv4Address(host))
    except ipaddress.AddressValueError as error:
        raise HTTPException(400, "请输入有效的域控 IPv4 地址") from error
    try:
        if action == "wifi":
            payload = payload or {}
            ssid = str(payload.get("ssid", ""))
            password = str(payload.get("password", ""))
            if not password:
                default_file = HERE / "config" / "vehicle.local.json"
                if default_file.is_file():
                    try:
                        profile = json.loads(default_file.read_text(encoding="utf-8-sig"))
                    except ValueError as error:
                        raise HTTPException(400, "本机实车配置 JSON 格式无效") from error
                    if isinstance(profile, dict) and profile.get("ssid") == ssid:
                        password = profile.get("wifiPassword", "")
                if not password:
                    raise HTTPException(400, "请填写车辆 Wi-Fi 密码")
            return connect_vehicle_wifi(ssid, password)
        if action == "web" and scheme in {"http", "https"}:
            return {"url": f"{scheme}://{host}/"}
        else:
            raise HTTPException(400, "当前系统不支持此连接方式")
    except OSError as error:
        raise HTTPException(503, f"无法打开登录界面：{error}") from error
    return {"opened": action}


@app.get('/api/host-network')
def host_network():
    import socket
    addresses = set()
    try:
        import psutil
        for interface, entries in psutil.net_if_addrs().items():
            state = psutil.net_if_stats().get(interface)
            if state and state.isup:
                for entry in entries:
                    if entry.family == socket.AF_INET and not ipaddress.ip_address(entry.address).is_loopback:
                        addresses.add(entry.address)
    except ImportError:
        for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if not ipaddress.ip_address(entry[4][0]).is_loopback:
                addresses.add(entry[4][0])
    return {'addresses': sorted(addresses)}


@app.get('/api/default-paths')
def default_paths():
    return dict(bags=str(DEFAULT_BAGS), maps=str(DEFAULT_MAPS))


def sources():
    local_maps = sorted(folder for folder in DEFAULT_MAPS.glob('*') if
                        (folder/'pointcloud_map.pcd').is_file() and
                        (folder/'map_projector_info.yaml').is_file())
    for folder in local_maps:
        key = 'external_' + hashlib.sha256(str(folder.resolve()).encode()).hexdigest()
        yield key, f'Autoware 地图 · {folder.name}', folder.resolve(), 'autoware'
    for key, folder in tuple(external_maps.items()):
        if folder in local_maps:
            continue
        yield key, f"Autoware 地图 · {folder.name}", folder, "autoware"
    candidates = {
        "original": HERE.parents[1] / "gnss-map-web/web/data",
        "viewer": PUBLIC / "data",
    }
    for key, folder in candidates.items():
        if all((folder / name).is_file() for name in ("metadata.json", "points.bin", "tracks.json")):
            meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
            yield key, meta.get("datasetLabel", key), folder, False
    for run in sorted(RUNS.glob("web_*"), key=lambda p: p.stat().st_mtime, reverse=True):
        if all((run / name).is_file() for name in ("map/GlobalMap.pcd", "gnss_alignment.json", "run_status.json", "quality.json")):
            when = time.strftime("%m-%d %H:%M", time.localtime((run/"run_status.json").stat().st_mtime))
            yield run.name, f"建图结果 · {when} · {run.name[4:12]}", run, "run"
        for folder in (run / "exports").glob("*"):
            if (folder / "pointcloud_map.pcd").is_file() and (folder / "map_projector_info.yaml").is_file():
                yield f"{run.name}__{folder.name}", f"Autoware 地图 · {folder.name}", folder, "autoware"


@app.get("/api/localization/bag")
def localization_bag(directory: str):
    try:
        return bag_info(directory)
    except (ReaderError, ValueError, OSError, RuntimeError) as error:
        raise HTTPException(400, f"bag 读取失败：{error}") from error


@app.get("/api/localization/maps")
def localization_maps():
    return [{"id": key, "label": label} for key, label, _, kind in sources() if kind == "autoware"]


@app.post("/api/localization/jobs", status_code=202)
def start_localization(request: Request, replay: localization_jobs.Replay):
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "请从本机界面操作")
    for key, _, folder, kind in sources():
        if key == replay.dataset and kind == "autoware":
            try:
                return localization_jobs.launch(replay, folder)
            except (ReaderError, ValueError, OSError, KeyError) as error:
                raise HTTPException(400, str(error)) from error
    raise HTTPException(404, "请选择 Autoware 地图")


@app.post("/api/localization/jobs/{identifier}/{action}")
def control_localization(identifier: UUID, action: str, request: Request, position: float = 0,
                         changes: localization_jobs.Relocalize | None = Body(None)):
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "请从本机界面操作")
    job = localization_jobs.JOBS / identifier.hex
    if action in {'relocalize', 'manual-relocalize'}:
        if not (job/'request.json').is_file():
            raise HTTPException(404, '找不到定位任务')
        settings = json.loads((job/'request.json').read_text(encoding='utf-8'))
        if action == 'manual-relocalize' and (changes is None or changes.initial_position is None):
            raise HTTPException(400, '手动重定位需要提供 initial_position [E,N,WGS84高程]')
        for key, _, folder, kind in sources():
            if key == settings['dataset'] and kind == 'autoware':
                try:
                    return localization_jobs.relocalize(identifier, changes or localization_jobs.Relocalize(), folder)
                except (ReaderError, ValueError, OSError, KeyError) as error:
                    raise HTTPException(400, str(error)) from error
        raise HTTPException(404, '找不到任务对应的地图，请重新载入地图')
    if not job.is_dir() or action not in {"play", "pause", "stop"}:
        raise HTTPException(404)
    if action != "stop" and not (job/"ready").exists():
        raise HTTPException(409, "等待节点就绪")
    if action == "play" and not (job/"bag.log").exists():
        if not 0 <= position < 1e10:
            raise HTTPException(400, "bag 时刻无效")
        (job/"offset").write_text(str(position))
    (job/action).touch()
    return {"action": action}


@app.get("/api/localization/jobs/{identifier}")
def localization_status(identifier: UUID):
    return localization_jobs.status(identifier)


@app.get("/api/localization/positions")
def localization_positions(directory: str, topic: str, dataset: str):
    for key, _, folder, kind in sources():
        if key == dataset and kind == "autoware":
            try:
                return map_positions(directory, topic, folder)
            except (ValueError, KeyError, OSError, RuntimeError) as error:
                raise HTTPException(400, f"读取定位数据失败：{error}") from error
    raise HTTPException(404, "请选择已导入的 Autoware 地图")


@app.get("/api/datasets")
def datasets():
    return [{"id": key, "label": label} for key, label, _, _ in sources()]


@app.get("/api/datasets/{dataset}/pointcloud")
def dataset_pointcloud(dataset: str):
    """按地图编号返回 PCD 文件，或为已有网页地图返回 XYZ+I 二进制预览。"""
    for key, _, folder, source_type in sources():
        if key != dataset:
            continue
        if source_type == "run":
            pointcloud = folder / "map/GlobalMap.pcd"
        elif source_type == "autoware":
            pointcloud = folder / "pointcloud_map.pcd"
        else:
            pointcloud = folder / "points.bin"
        if not pointcloud.is_file():
            break
        if pointcloud.suffix.lower() == ".pcd":
            points, count = _pcd_sample(pointcloud)
            return Response(points.tobytes(), media_type="application/octet-stream",
                            headers={"X-Source-Points": str(count)})
        return FileResponse(pointcloud, media_type="application/octet-stream")
    raise HTTPException(404, "所选地图没有可读取的点云文件")


@app.post("/api/datasets/import")
def import_map(request: Request, payload: dict):
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "请从本机界面操作")
    value = payload.get("directory")
    if not isinstance(value, str):
        raise HTTPException(400, "请选择地图文件夹或输入绝对路径")
    try:
        folder = resolve_map_directory(value)
        project_autoware(folder)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        raise HTTPException(400, f"地图读取失败：{error}") from error
    for key, _, existing, kind in sources():
        if kind == "autoware" and existing == folder:
            return {"id": key}
    key = "external_" + hashlib.sha256(str(folder).encode()).hexdigest()
    external_maps[key] = folder
    return {"id": key}


@app.get("/atlas/{dataset}/data/{name}")
def dataset_file(dataset: str, name: str):
    if name in FILES:
        for key, _, folder, source_type in sources():
            if key == dataset:
                if source_type == "autoware":
                    base = project_autoware(folder)
                elif source_type == "run":
                    base = project(folder)
                else:
                    base = folder
                path = base / name
                if path.is_file():
                    return FileResponse(path)
    raise HTTPException(404, "找不到投影数据")


@app.get("/atlas/{dataset}/{asset}")
def atlas(dataset: str, asset: str):
    if asset not in ("index.html", "app.js", "style.css"):
        raise HTTPException(404)
    return FileResponse(PUBLIC / asset)


@app.get("/")
def home():
    return FileResponse(PUBLIC / "desktop.html", headers={"cache-control": "no-cache"})


@app.api_route("/api/{route:path}", methods=["GET", "POST"])
@app.get("/_AMapService/{route:path}")
async def existing_service(request: Request, route: str):
    # A single worker owns ROS processes for both the web and desktop clients.
    path = request.url.path
    if path not in {"/api/simulation", "/api/mapping", "/api/mapping/inputs", "/api/mapping/folders", "/api/health",
                    "/api/view-state", "/api/amap-config"} and not path.startswith("/_AMapService/"):
        raise HTTPException(404)
    headers = {}
    if request.method == "POST":
        if request.headers.get("origin") != str(request.base_url).rstrip("/"):
            return JSONResponse({"error":"请从本机界面操作"}, status_code=403)
        headers = {"origin": WORKER, "content-type": request.headers.get("content-type", "")}
    try:
        response = await app.state.worker.request(request.method, path, params=request.query_params.multi_items(),
                                                  content=await request.body(), headers=headers)
    except httpx.HTTPError:
        return JSONResponse({"error":"建图服务连接失败"}, status_code=502)
    if path == "/api/amap-config" and response.is_success:
        return {**response.json(), "serviceHost": str(request.base_url).rstrip("/") + "/_AMapService"}
    return Response(response.content, status_code=response.status_code,
                    headers={"content-type":response.headers.get("content-type","application/json"),
                             "cache-control":"no-store"})


class ApplicationFiles(StaticFiles):
    """每次载入界面时重新校验静态资源，避免更新后沿用旧版定位脚本。"""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers['cache-control'] = 'no-cache'
        return response


app.mount("/", ApplicationFiles(directory=PUBLIC), name="public")
