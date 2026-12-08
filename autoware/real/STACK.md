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
