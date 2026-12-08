# 实车最小规划控制

三个模块已通过 `web_viewer/real_stack.py` 接入实车页面的单项和批量启停：

| 模块 | 容器 | 节点 |
|---|---|---|
| 地图 | adtoolbox-real-map | 投影、Lanelet、1m 点云加载 |
| 规划 | adtoolbox-real-planning | mission_planner、中心线轨迹、速度平滑、real_state_adapter |
| 控制 | adtoolbox-real-control | controller_node、real_control_adapter |

使用已有 Humble 镜像，无额外依赖。共用地图 `maps/map_20261128_164837`。
禁止启动 simple_planning_simulator 或 SimAdapter；不生成虚构的定位和底盘反馈。

状态适配器将原建图 map 中的 EKF 位姿按地图保存的 GNSS 对齐转换到导出地图坐标系，
只有时间新鲜、NDT 已初始化且接受当前匹配时才发布 `/localization/kinematic_state` 和 map→base_link。
速度来自 `/sensing/odom`，转角按同源轮速反算。目标通过 RViz `/goal_pose` 提交，要求已定位且停车。

控制链：`/planning/trajectory` → `controller_node` → `/minimal/controller_cmd`
→ `real_control_adapter` → `/adtoolbox/control/cmd_vel` → Docker 障碍停车 → 域控 `/cmd_vel`。
默认未启用，不创建上游速度发布器，避免与手动控制冲突。
显式启用接口 `/real/set_autonomous_enabled`（std_srvs/SetBool）检查定位、底盘与障碍状态；
失去有效输入或出现其他控制发布者时停止输出。验证期间未调用启用接口。

vehicle.json 使用域控驱动现有尺寸，包括其 TODO 占位尺寸；上车行驶前需要实测校准，不能当作标定结果。
GNSS 为零或时间不同步会导致节点等待，不应放宽校验伪造就绪状态。
应用持有 WSL stdin 会话防止无人终端时 Docker 随 WSL 空闲退出；应用关闭后管道释放。

验证：三组启动描述和控制边界测试；容器实启，地图已加载、规划/控制在等待真实有效定位。
尚未验证实车闭环行驶。没有自动打开 RViz、发送目标或解除停车锁定。

## 实车 RViz

`real.rviz` 以 map 为固定坐标系，同时配置 HD Map、1m 地图点云、实时雷达、
车辆定位、路线、轨迹、初始估计点和目标点。`real_visualization` 位于地图分组。
初始点用 2D Pose Estimate，目标点用 2D Goal Pose；输入本身不启动车辆。
初始位置在 30 秒内提供 NDT 搜索中心，航向仍由 NDT 搜索确认，不支持强制覆盖已有效定位。
2D 初始点缺少高程时从相邻地图车道取高程。
NDT 使用原始建图点云，state_adapter 转换到导出的 HD Map 坐标系，避免重复/错误坐标转换。
没有有效 map→base_link 时，实时雷达无法正确叠加地图，车辆位置不显示；
原始实时雷达层这时可能报告 TF 队列满；另用 `/real/unlocalized_points` 只作原点预览，
有车体外参时使用车体坐标，无外参则使用雷达自身坐标并在文字标记中说明。
预览不发布 map→base_link，不送给定位、规划或控制；收到新鲜定位后停止预览，0.3秒后旧点自动消失。
