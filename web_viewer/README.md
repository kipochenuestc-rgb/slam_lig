# 点云与卫星地图查看器

双击 `start.cmd`，自动启动本地服务并打开 `http://localhost:8765/?view=satellite`。窗口保持打开，Ctrl+C 停止服务。重复启动会打开现有服务，不重复占用端口。

启动脚本先查找已安装的 Node.js，再查找本机 Codex 附带的 Node.js；不需要 npm install 或编译。手动启动：`node server.mjs --open`。

- `public/index.html`、`app.js`、`style.css` 是网页源码。
- `public/data/` 是本地地图数据：metadata.json、points.bin、colors.bin、tracks.json、pointcloud_2d.geojson。
- 当前显示 SAM 3 全量强清理地图的 400,000 个均匀抽样点，完整来源为 13,315,896 点。colors.bin 为逐点 uint8 RGB，长度为 pointCount×3；旧数据没有 colorFile 字段时继续按高度着色。
- 地图数据受上级 `.gitignore` 排除，不随源码上传；新电脑需要另外复制或导出上述数据文件。

高德配置在 `config/amap.local.json`：`key` 是 Web JS API Key，`securityJsCode` 是对应安全密钥。修改后重启服务生效。按仓库所有者要求，实际配置随源码提交，新电脑克隆后即可使用；另保留 `config/amap.example.json` 空白模板供替换配置。

服务代理不会把安全密钥返回页面。也支持环境变量覆盖配置，或在网页入口按浏览器会话填写。没有高德配置时仍可查看本地点云。

`node server.mjs --check` 检查 Node 和地图数据长度；`--port 8766` 可更换端口。

使用 ?view=local 可直接进入本地坐标视图。当前查看地址为 http://localhost:8766/?view=local，服务采用 --port 8766 --no-open 启动。Web 是二维俯视与卫星图叠加，完整三维测点保存在 runs/sam3_full_outlier_strong_20261127/sam3_full_clean_rgb.ply。旧网页数据备份在 runs/web_viewer_data_before_sam3。

建图页的「停止建图」结束回放，有效地图保存至运行目录的 map/GlobalMap.pcd。「保存地图」可导出实时快照或已完成的地图，目标为本次运行的 exports/地图名称。Autoware 格式依赖本次 GNSS 对齐，生成 LocalCartesian/WGS84 点云、map_projector_info.yaml 和 pointcloud_map_metadata.yaml。本地 PCD 格式保留 SLAM 坐标。道路矢量图 lanelet2_map.osm 需要独立制作。

离线建图自动识别新版录制的 `/sensing/point_cloud_hasco_4lidars`、`/sensing/Data_IMU` 和 `/sensing/gnss/fix_fixed`。`scripts/bag_tf.py` 根据元数据识别输入，并读取消息 frame_id 与静态 TF。`scripts/fusion_node.py` 将合并点云直接转换为滤波所需布局，逐点 `timestamp` 按 uint32 微秒处理，保留消息时间戳，并依据 TF 转换到 base_link。`scripts/run_slam.py` 使用实际话题组装回放和 IMU/GNSS 桥接命令。合并点云复用已有的俯仰角分箱生成 ring，`lidar_id=0` 表示原始雷达来源未知，滤波统计保留该类别。四路独立点云仍使用原有同步拼接流程。

## 桌面版（Windows）

首次使用请在本目录执行 `python -m pip install -r requirements.txt`。双击项目根目录的 `start_desktop.cmd` 即可打开 pywebview 窗口。Windows 使用 Edge WebView2。桌面服务默认选择可用的本地端口，也可运行 `python desktop.py --web --port 8770` 在浏览器中使用。

- **离线建图**沿用原有 ROS 2 / WSL 建图服务，桌面和原 Web 页面操作同一个任务。关闭窗口后建图服务继续运行。
- **高德投影**可切换已有的点云数据集，包括工作区中 `gnss-map-web/web/data` 下的原始投影和本项目的 `public/data`。
- 建图结束后点击 **在高德上查看建图结果**。程序读取该次运行的 PCD、GNSS 对齐和轨迹文件，首次查看时在运行目录的 `atlas_preview` 中生成抽样预览。卫星底图使用现有高德配置。

Vue 运行时随程序提供。FastAPI 提供桌面页面、数据集和投影接口，并连接本机 8767 端口的既有 Node 建图服务。启动时会复用或拉起该服务。

新版 HASCO 合并点云默认启用 `solidStateSurfaceOnly` 表面配准，关闭 `useImuOdometryPrediction`，保留陀螺仪去畸变。该格式的点没有物理扫描线，适配器生成的 ring 仅用于兼容点云布局。显式参数文件中指定的这两个参数优先于自动默认值。
- 在高德投影页选择地图并点击 **载入地图**。列表包含已有投影数据、已完成建图结果和保存的 Autoware 地图。也可点击 **打开地图文件夹**，从本机载入含有 `pointcloud_map.pcd` 与 `map_projector_info.yaml` 的 Autoware 地图目录。
**点云视图**可载入当前地图，或者通过“打开 PCD”选择独立文件。地图列表中的大型 PCD 使用后端抽样预览，独立文件在本机解析。左键旋转、中键平移，右键或滚轮缩放。地面网格每格 1 米，屏幕标尺按相机焦点处的距离计算。`public/pointcloud.js` 负责三维渲染和相机控制，`studio_api.py` 的 pointcloud 接口提供地图预览点。

**定位**页支持点云 NDT + EKF 和 GNSS 天线回放。融合定位使用 [localization](https://github.com/kipochenuestc-rgb/localization) 的 C++ 前端和 NDT 节点，以及其 robot_localization EKF 配置。首次安装时，在项目根目录执行以下命令（Windows PowerShell，WSL Ubuntu 24.04 已安装 ROS 2 Jazzy、robot_localization、PCL 和 colcon）。

```powershell
git submodule update --init third_party/localization
wsl -d Ubuntu-24.04 -- bash scripts/build_localization.sh
```

选择建图时的原始 bag、一路合并点云或四路带单点时间的雷达 topic、IMU 和 NavSatFix，再选择同次建图导出的 LocalCartesian 地图。单路合并格式会自动隐藏多余的雷达选项。点击“启动定位节点”，拖动 bag 时间条选择起点，再点击“播放 bag”。暂停时节点继续运行，跳转时重新初始化定位。首帧从建图轨迹初始化，配准使用原运行目录中的 SurfMap。适配层根据所选消息的 frame_id 和 bag 内的静态 TF 将传感器统一到 base_link，陀螺仪使用原始角速度。

`localization_jobs.py` 校验所选的一路或四路点云及地图来源，`scripts/localization_record.py` 生成对应的 TF、前端和 QoS 配置，`scripts/run_web_localization.sh` 根据实际话题列表连接 IMU 与 GNSS。C++ 前端支持合并点云订阅，`scripts/localization_tf.patch` 在编译时加入变长 TF 读取。单路输入执行一次外参变换，四路输入继续同步拼接。FastAPI 对应用静态资源使用 `Cache-Control: no-cache`，更新后重新校验脚本版本。

定位结果保存在 `runs/localization/<任务编号>/`。其中 `trajectory.csv` 记录 bag 相对秒数、Autoware 地图中的 XYZ 和车体四元数，`quality.jsonl` 保存每次 NDT 配准的质量指标。任务结束后可拖动时间条或播放，并在本地点云和高德卫星底图间切换。对于单独导入的 Autoware 地图，可选 GNSS 天线回放查看天线的地图坐标。
界面主题源文件为 workspace.pcss。工作区导航使用 Vue 和 Ant Design Vue。在 web_viewer 下运行 npm ci 和 npm run build:ui 可重新生成本地 JS 与 Tailwind CSS，桌面运行时直接使用 public 内的构建产物。
