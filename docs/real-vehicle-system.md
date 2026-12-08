# 域控 + 电脑实车系统接入设计

状态：已完成域控只读接口调查，尚未完成双机实车联调。

## 部署职责

| 位置 | 模块 | 说明 |
| --- | --- | --- |
| 域控 `/userdata/a1000_ws/hasco` | 传感器驱动 | 实际节点名、点云/IMU/GNSS 话题、频率和时间戳待调查 |
| 域控 `/userdata/a1000_ws/pvi_drver_autoware` | 底盘驱动 | 实际节点名、控制输入、车辆反馈、使能/急停协议待调查 |
| 电脑 WSL Ubuntu-24.04 | 实时定位 | 复用 localization_frontend、ndt_localizer、EKF 算法；新增 live 启动，不能启动 bag 播放 |
| 电脑 Autoware Docker | 地图与规划 | map_projection_loader、lanelet2_map_loader、pointcloud_map_loader、mission_planner、minimal_lane_trajectory、velocity_smoother |
| 电脑 Autoware Docker | 控制 | controller_node，产生车辆控制请求 |
| 电脑，具体运行环境待接口确认 | 实车接口适配 | 定位/加速度适配、底盘反馈适配、控制使能与超时门控；必要时将底盘侧门控部署在域控 |
| 电脑 | robot_state_publisher、RViz | TF 使用真实标定；RViz 独立手动启动和关闭 |

这是模块部署清单，不是已经测得的完整 ROS 节点清单。驱动、适配器实际节点数接入后确定。

## 数据链路

传感器 → 定位前端 → NDT / EKF → 定位接口适配 → 规划 → 控制 → 实车控制门控 → 底盘驱动。

底盘速度、转角、挡位、控制模式与急停状态反馈到电脑；反馈供控制器和门控使用。

核心 Autoware 接口：

- `/localization/kinematic_state`：nav_msgs/msg/Odometry，坐标与 TF 必须一致。
- `/localization/acceleration`：geometry_msgs/msg/AccelWithCovarianceStamped。
- `/vehicle/status/steering_status`：autoware_vehicle_msgs/msg/SteeringReport。
- `/vehicle/status/velocity_status`：autoware_vehicle_msgs/msg/VelocityReport。
- `/planning/trajectory`：autoware_planning_msgs/msg/Trajectory。
- 控制器的原始输出与最终底盘输入分开命名，避免绕过门控。
- 底盘输入的消息版本、转角/方向盘角转换、速度/加速度/油门制动语义必须以驱动源码为准。

## 与最小仿真的区别

实车启动不能包含 simple_planning_simulator。车辆位置和反馈由真实定位与底盘提供。
不能直接复用 minimal_sim_adapter：它包含仿真起点初始化、模拟模式使能和挡位发布逻辑。
新建实车适配与运行目录，禁止把仿真起点当成真实定位，禁止启动即使能底盘。

已有定位入口 scripts/run_web_localization.sh 使用 bag、use_sim_time=true、ROS_DOMAIN_ID=86，需另建 live 入口。
最小仿真使用 ROS_DOMAIN_ID=77，现有 autoware/cyclonedds.xml 只绑定 lo，两者当前均不构成跨机实车通信配置。

## 组网与时间

1. 先确认域控 ROS 版本（ROS 1 / ROS 2）、发行版、RMW、消息包版本，再决定直接 DDS 或协议桥接。
2. ROS 2 直连时，两端统一 Domain ID；独立于仿真和 bag 回放。
3. WSL、Docker、域控之间验证双向 UDP 可达性。Docker host 网络仅共享 WSL 网络，不代表自动打通 Windows 与局域网。
4. DDS 配置绑定真实网卡并配置发现方式，不能继续只绑定 lo。
5. 实车 use_sim_time=false；确认传感器/域控/电脑时间基准、同步误差和消息延迟。
6. 先订阅验证点云、IMU、底盘反馈，再接入控制链路。

## 实车系统页

新增独立「实车系统」Tab；进入页面不启动节点、不启动 RViz、不发送底盘使能。

每个管理项显示：设备、模块、实际节点全名、配置状态、进程状态、ROS 可见状态、关键输入新鲜度、PID/容器、日志。
一个 ros2 launch 可能创建多个节点，因此分别显示启动单元和实际发现的节点，不能把进程存活等同于节点健康。

提供手动启动、停止、日志；RViz 单独按钮。未确认启动命令的模块明确显示「待配置」，不猜测命令。
远端启动通过 SSH 执行受管理脚本，记录本次会话的进程组；停止只处理本页面所属进程，不按模糊名字全局杀节点。
规划/控制节点启动与底盘控制授权分开。连接丢失时底盘侧必须有本地指令超时机制，不能只依靠电脑发送停止指令。

## 当前接入缺口

域控 192.168.10.5 / root 已完成密码登录验证；凭据仅在 Git 忽略的本机连接配置中，接口不返回密码。

## 2026-12-08 只读调查结果

`/a1000_web_monitor` 已废弃。按用户要求已停止并禁用域控的 `a1000-console.service`，新实车系统不得启动它。

- 域控 Ubuntu 22.04.2 / aarch64 / ROS 2 Humble，现有驱动 Domain 0、Fast DDS。
- 实际节点：/chassis_node、/sensing/lidar_service_4lidars、/sensing/data_cam、/sensing/himu_service、/sensing/hasco_native_tf、/sensing/hasco_ntrip_client；另有 /a1000_web_monitor。
- 当前进程使用旧目录 /userdata/hasco 和 /root/ros2_ws。新目录的 install/setup.sh 仍包含这些旧前缀，不能把复制目录当作已完成迁移的独立安装。
- 新传感器入口 capture.sh start 使用固定 hasco-native-sensors.service，当前这个服务已从旧目录运行；不可从页面自动重启覆盖。
- Autoware 接口 launch 为 chassis_autoware_driver/chassis_autoware.launch.xml，支持 start_chassis_driver 和 enable_cmd_output。
- chassis_autoware_node 订阅 autoware_control_msgs/Control、GearCommand、Engage 和 /chassis_autoware/estop，生成 /cmd_vel。
- 它还把底盘 odom 改 frame_id 为 map 后发布到 /localization/kinematic_state；实车接入必须将这个轮式里程计输出改到独立话题，禁止与真实定位竞争。
- 车辆是差速底盘，接口以等效自行车模型转换转角；域控 wheel_base=0.27 m，而仿真示例为 2.79 m。不能直接使用仿真示例参数控制实车。
- 底盘参数中有未实测的尺寸占位值；需核对几何、转角和速度限制。
- 当前页面可通过手动只读检查展示域控实际节点、驱动进程、话题和网卡；支持提交域控驱动的独立 systemd 单元启停与日志。既有外部节点不会被重复启动或接管停止。
- 新目录 local_setup.bash 的包前缀已只读验证，指向 /userdata/a1000_ws 下对应安装目录。界面不用含旧前缀的 setup.sh，也不用会 pkill 既有驱动的 run_car_native.sh。
- Autoware 接口手动启动命令固定 enable_cmd_output=false，并将轮式位姿输出改到 /vehicle/status/wheel_odometry。它尚不能从页面输出行驶指令。
- 启动/停止仅做模拟 SSH 验证，没有在域控试启停驱动。电脑模块与 RViz 的启动配置尚未接入，按钮保持禁用。

剩余：域控新入口运行验证、跨机传输、Humble/Jazzy 消息兼容检查、live 定位入口与 TF、底盘状态/控制适配、电脑算法手动启停和单独 RViz 启停。

## 批量操作、手动控制与健康检查

实车页提供一键拉起/关闭，逐项显示成功提交、跳过、失败和未接入。当前批量启动覆盖传感器、底盘和只反馈 Autoware 接口；电脑算法与 RViz 尚未配置，会明确列出未接入，不能解读为完整系统启动成功。
全部关闭还会请求停止已确认的旧 hasco-native-sensors.service，以及白名单路径的旧/新 chassis_ros_node；不会启动废弃 a1000-console.service，不会停止其他 inspection 会话。

手动控制单独通过 WebSocket + SSH 域控进程发送 /cmd_vel，不需要仿真模型。默认速度/转角为零，速度限 ±0.3 m/s，等效转角限 ±34°，域控以 wheel_base=0.27 m 换算角速度并限幅至 ±0.8 rad/s；零速度不原地转向。
用户按住发送时以 10Hz 心跳更新，松开、失焦或离开页面发送零值。域控要求真实 /odom 接收新鲜度小于 0.5s，心跳大于 0.35s 则归零，大于 1s 结束会话。其他 ROS /cmd_vel 发布器出现时结束会话；底盘驱动本身还有 300ms 指令超时。硬件手柄和 UDP 控制也可能直接操作驱动内部变量，使用网页控制时不要同时使用这些控制源。
手动控制会话期间拒绝节点启停。手动停车并断开后，再执行批量关闭；断开异步完成前可能提示稍候重试。

健康检查为显式点击后 3 秒短时采样，显示逐节点在线状态、点云/IMU/相机/GNSS/底盘反馈实际接收频率及距最后接收的时间。电脑节点在实车运行环境未接入前显示未知。采样结果带时间戳，属于检查时的快照。
验证采用真实只读采样、模拟 SSH 启停与浏览器请求测试，没有通过测试发送实车运动指令或启停域控驱动。

## 激光雷达障碍停车与实车 RViz

实车页新增域控 `/real_obstacle_guard`，部署在 `/userdata/a1000_ws/adtoolbox_safety`。
一键拉起包含此节点；独立启动按钮会同步最新源文件。节点启动时锁定停车。
手动控制改为发布 `/adtoolbox/control/cmd_vel`，由障碍门控唯一输出 `/cmd_vel`；未来自动控制同样必须接入门控输入，不能直接输出到底盘。
旧版电脑自动控制尚未接入，所以此功能目前保护本页面的手动控制链路。

输入为 `/sensing/point_cloud_hasco_4lidars`，按消息时间查询 TF，转换到 `perception_ground`；该地面坐标系在现有标定中位于 base_link 下方 0.14m。
忽略车体包围范围内的点以及地面高度 0.08m 以下的点；检查至 1.5m 高的障碍。
以当前速度和请求速度分别生成前/后向转弯扫掠区域，默认至少向行驶方向检查 1m，车辆半长 0.60m、半宽 0.48m（含余量）。
一个有效障碍点即可锁定停车。检测并非完整地面分割算法：平地高度裁剪会漏掉低于 8cm 的物体，也可能在斜坡上误停；车体边界、盲区和阈值需实车静态摆放障碍验证后调整。

点云消息年龄/接收超时 0.5s、TF 失败、空点云、底盘反馈超时均锁定停车。速度请求超时 0.3s 输出零值。
清除障碍不会自动恢复；松开控制、停稳且数据正常后点击“障碍移除后恢复”。本节点不接管底盘内置手柄、键盘或 UDP 直控通道，使用这些通道不能认为受到此门控保护。

实车专用 RViz 配置 `autoware/real/real.rviz` 使用 base_link 为固定坐标系，开启实时雷达点云、检测区域、障碍点和停车状态文字；灰色地图点云为独立可选图层。
RViz 从实车页单独点击启动，不随批量拉起自动弹出；一键关闭会关闭页面启动的 RViz。
电脑 WSL 的 Fast DDS 初始发现地址使用域控 IP，Domain 0。配置与本机 RViz 可执行文件已检查，但跨机点云接收、图形渲染和真实制动距离尚未完成现场联调，不能把按钮提交成功当作数据已显示。

检测几何测试覆盖地面、自车、非法值过滤、前后向和转弯扫掠；域控隔离 Domain 123 的 observe_only 模式验证了点云解码、停车锁定、人工恢复和超时，不创建 /cmd_vel 发布器。

### 实际链路修正

实际 chassis_node 发布 `/sensing/odom`，手动代理、障碍节点、健康检查及只反馈接口已统一订阅这个话题。
只反馈接口仍会创建 Twist publisher，即便 enable_cmd_output=false，因此将其 topic 改为 `/vehicle/interface/disabled_cmd_vel`，避免占用门控输出或手动控制输入。
Humble 下实际雷达 PointCloud2 包含混合类型字段（XYZ float32、intensity uint8、timestamp uint32）；采用 read_points 后提取 XYZ，避免 read_points_numpy 对全部字段类型相同的限制。
域控实测手动控制 ready + 连续零值心跳连接成功；真实里程计、速度反馈、障碍状态均有数据。验证未发送非零运动指令、未解除障碍停车锁定。RViz 跨机接收和电脑端定位规划仍是未完成项。
