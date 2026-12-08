# Docker 障碍停车

实车系统的障碍停车节点在 `adtoolbox-obstacle-stop` 容器运行，使用本机已有
`adtoolbox/autoware-humble:local` 镜像及 host 网络、Humble、Domain 0。
依赖已包含在基础环境，无额外安装；源码从工程挂载读取。

订阅域控实时点云、TF、`/sensing/odom` 和上游速度请求。
发布 `/safety/obstacle_stop/status`、可视化标记及经过门控的 `/cmd_vel`。
启动始终锁定停车，不自动恢复。时间戳、点云、TF、反馈异常均维持停车。

页面启动前先停止域控旧 `adtoolbox-real-obstacle-stop.service`，避免重复控制发布者。
状态文件在 `runs/real-obstacle/status.json`，界面直接显示其新鲜状态。
容器启停入口为 `web_viewer/real_obstacle_docker.py`。

电脑断网或容器退出后不能靠电脑继续发送停车指令，底盘驱动自身的指令超时停车必须保持有效。
