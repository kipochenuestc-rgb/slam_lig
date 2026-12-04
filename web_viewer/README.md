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

选择需要定位的 bag、一路合并点云或四路带单点时间的雷达 topic、IMU 和 NavSatFix，再选择覆盖该区域的 ADToolBox 导出 LocalCartesian 地图。单路合并格式会自动隐藏多余的雷达选项。点击“启动定位节点”，拖动 bag 时间条选择起点，再点击“播放 bag”。暂停时节点继续运行，跳转时重新初始化定位。初始化使用定位 bag 回放起点后五秒内的首条有效 GNSS 作为位置先验并补偿天线杆臂，也可填写车体初始 E/N 坐标与 WGS84 高程。初始朝向由用户填写，东为 0°、北为 90°。`scripts/localization_initial.py` 将其转换到建图本地坐标并生成 NDT 参数，配准使用地图对应运行目录中的 SurfMap。定位启动不读取建图轨迹，也不限制为建图 bag。适配层根据所选消息的 frame_id 和 bag 内的静态 TF 将传感器统一到 base_link，陀螺仪使用原始角速度。

`localization_jobs.py` 校验所选的一路或四路点云及地图来源，`scripts/localization_record.py` 生成对应的 TF、前端和 QoS 配置，`scripts/run_web_localization.sh` 根据实际话题列表连接 IMU 与 GNSS。C++ 前端支持合并点云订阅，`scripts/localization_tf.patch` 在编译时加入变长 TF 读取。单路输入执行一次外参变换，四路输入继续同步拼接。FastAPI 对应用静态资源使用 `Cache-Control: no-cache`，更新后重新校验脚本版本。

定位结果保存在 `runs/localization/<任务编号>/`。其中 `trajectory.csv` 记录 bag 相对秒数、Autoware 地图中的 XYZ 和车体四元数，`quality.jsonl` 保存每次 NDT 配准的质量指标。任务结束后可拖动时间条或播放，并在本地点云和高德卫星底图间切换。对于单独导入的 Autoware 地图，可选 GNSS 天线回放查看天线的地图坐标。
**实车 Session**在 ADToolBox 内统一管理车辆 Wi-Fi、域控 SSH 和 Web 登录。默认域控地址为 `192.168.10.5`，Wi-Fi 为 `@SSID-86F8`。Wi-Fi 密码通过本地请求交给 Windows WLAN 服务，应用不把它写入源码或日志，Windows 会保存为当前用户的 WLAN 配置；SSH 在页面内的交互终端运行，切换工作区时保留连接，单独的状态栏显示局域网和会话状态；Web 登录在当前桌面窗口中保持会话。SSH 需安装 Windows OpenSSH Client。
界面主题源文件为 workspace.pcss。工作区导航使用 Vue 和 Ant Design Vue。在 web_viewer 下运行 npm ci 和 npm run build:ui 可重新生成本地 JS 与 Tailwind CSS，桌面运行时直接使用 public 内的构建产物。

初始化 NDT 搜索配置为 `third_party/localization/config/ndt_initial_search.yaml`，默认整圈搜索、间隔 10°。修改 `initial_search_yaw_step_deg` 后重新启动定位节点生效，默认连续 3 帧确认后才启用 EKF；任意一次 NDT 配准失败立即暂停 EKF 并持续初始化搜索，重新确认后重置并恢复 EKF。拖动 bag 播放条跳转会重新创建节点并执行初始化搜索。

初始搜索还支持平面范围。配置文件中的固定解、其他解和手动先验半径分别默认为 1.5、8、2 米，界面的“搜索半径”可覆盖自动选择。每个任务的 initialization.json 记录 GNSS 质量判定和实际半径。修改配置后重新启动定位节点生效。

初始定位接口为 `POST /api/localization/jobs`，除目录、地图、传感器话题和起点外，可提供 `initial_position: [E, N, WGS84高程]`、`initial_yaw_deg` 和 `search_radius_m`。位置为 base_link 在导出地图中的坐标，方向东为 0°、北为 90°。省略或置空 initial_position 时使用定位 bag 的 GNSS，省略或置空 search_radius_m 时按 GNSS 质量选取范围。

重定位接口为 `POST /api/localization/jobs/{id}/relocalize`，请求体支持 `start`、`initial_position`、`initial_yaw_deg`、`search_radius_m`，返回新的任务 id。省略 start 时使用当前 bag 时钟，其他省略字段继承旧任务；将 initial_position 设为 null 可切回 GNSS 初始化。接口会停止旧任务并启动新任务，待 phase 为 ready 后对新 id 调用 play。界面“按当前先验重定位”使用该接口，原任务播放中时自动恢复播放，暂停中时等待播放。播放条跳转同样重新初始化。

例如将当前任务重定位到 270 秒，使用 GNSS 位置、整圈朝向搜索和 8 米位置范围，可提交以下 JSON。请求需包含与本机服务地址一致的 Origin 头。

```json
{"start":270,"initial_position":null,"initial_yaw_deg":0,"search_radius_m":8}
```

手动重定位接口为 `POST /api/localization/jobs/{id}/manual-relocalize`，必须提供 `initial_position: [E,N,WGS84高程]`，可同时指定 `initial_yaw_deg`、`search_radius_m` 和 `start`。后端只在当前 GNSS 明确为非固定解时接受请求。固定解返回 HTTP 409，未知或距离当前 bag 时钟超过 3 秒的 GNSS 状态也返回 HTTP 409，等待新观测。普通 relocalize 请求携带或继承手动位置时执行相同检查。拒绝请求不会停止现有定位任务。播放条跳转显式选择 GNSS 初始化，继续执行位置和朝向搜索。

定位状态接口返回 `manual_relocalization`，其中 allowed、fixed、reason 表示当前是否允许手动重定位、GNSS 是否固定及原因。界面显示相同状态，固定解时禁用手动重定位按钮。接口判断使用定位过程中实际收到的 GNSS 消息，和初始解质量判定复用同一配置。

定位页默认以地图为主，bag、地图和初始化参数放在“定位设置”弹窗中。主界面保留播放、时间条、定位状态和质量摘要，“质量详情”弹窗显示实际门限、内点比例、拟合误差、累计通过数、连续拒绝数、处理延迟及拒绝原因。`localization_health.py` 从 NDT 质量与 EKF 位姿判定搜索中、正常跟踪、质量下降或定位丢失；任务播放状态与定位有效状态分别显示。

`localization_record.py` 生成原子更新的 quality_status.json 和 scan.json，`scripts/localization_scan.py` 把 NDT 候选扫描转换到导出地图坐标，预览上限为每帧 2500 点。`/localization/candidate_scan` 提供每次 NDT 配准候选，包括被质量检查拒绝的结果。Web 将其以绿色（已接受）或橙色（未接受）叠加，显示该扫描的 bag 时间。地图页 app.js 接收定位页消息并渲染扫描，localization_quality.js 负责质量摘要与详情。任务状态 API 同时返回 health 和 scan，旧任务日志兼容读取最新完整质量行。

定位设置弹窗采用单列输入布局，GNSS topic 与点云、IMU 统一位于传感器区域。`scripts/localization_covariance.py` 将 EKF Odometry 的完整 6×6 位姿协方差旋转到导出地图坐标，保留位置与姿态交叉项，记录到 pose_covariance.json 并通过 health.covariance 返回。主界面显示水平最大主轴的一倍标准差，质量详情显示 E/N/U 位置方差（m²）与标准差（m）、roll/pitch/yaw 姿态方差（rad²）与标准差（°），可展开完整矩阵。该指标表示滤波器估计的不确定度。无有效数据时显示等待，超过两秒未更新时标记过期。

有效位姿话题为 `/localization/pose`，仅输出已确认且当前 NDT 通过的融合位姿；`/localization/ekf` 和 `ekf_raw.csv` 保留原始滤波诊断数据。NDT 未确认、拒绝或超时期间不更新有效轨迹或蓝色车辆标记。

跟踪时严格配准未通过，可在新鲜固定解 GNSS 与 EKF 一致且协方差正常时短时降级：内点率 >50%、误差 <0.6 m²，最多距最近严格通过 3 秒。XYZ、旋转、收敛和迭代检查不放宽。初始化始终严格检查。参数在 `ndt_initial_search.yaml`，页面显示当前模式。

关闭桌面 APP 会先确认，取消保留所有任务；确认后清理本项目 ROS 节点、bag 播放、RViz 与残留子进程，再停止 worker 并退出。默认 bag 目录为项目 `bags/`，地图目录为 `maps/`；原始 bag、地图与本机凭据不提交到 Git。

GNSS 固定转非固定立即降权；恢复固定解默认需连续 5 个样本，再在 3 秒内逐渐恢复权重。配置中的方差为平方米。GNSS 突变超过 `gnss_max_innovation_m` 时不直接拉动融合位置；仍保留其原始位置用于重新初始化搜索。正常 NDT 跟踪不因 GNSS 状态切换强制重启。质量详情显示 GNSS 确认状态、有效方差与 NDT 降级模式。

Web 回放中的 `map` 与 `localization_odom` 固定为恒等变换。适配层将已确认 NDT 与 GNSS 测量转发为 EKF 世界帧的消息，避免启动时 TF 发现延迟导致首个位置测量丢失；原始 NDT 位姿仍以 map 发布。


定位节点统一在 `/localization` 命名空间下运行，包括前端、NDT、EKF、记录器、bag 播放器及 TF 节点。暂停/继续服务路径为 `/localization/rosbag2_player/pause`、`/localization/rosbag2_player/resume`。ROS domain 仍为 86；全局时钟、TF 和原始传感器话题保持原路径。EKF YAML 通过 `/**/ekf_filter_node` 同时匹配根命名空间与定位命名空间。
