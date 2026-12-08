# Docker 入口

## 节点关系图

双击 `rqt-graph.cmd` 在独立的带 WSLg 显示挂载的工具容器中打开实车 Domain 0 节点图。
查看建图 Domain 50 使用 `rqt-graph.cmd mapping`。不启动算法或 RViz。
工具镜像 `adtoolbox/ros-tools-humble:local` 保存当前容器已有的 rqt_graph 安装。
从 Dockerfile 重建时也包含该组件，可将构建产物命名为同一个工具镜像。

- 双击 `enter-docker.cmd`：进入正在运行的建图容器；建图未运行时复用现有定位容器，但加载本地 Domain 50 环境，不使用实车网络配置。
- `enter-docker.cmd mapping`：指定建图容器，自动加载 Humble、编译产物和 Domain 50。
- `enter-docker.cmd localization`：指定定位容器，使用实车 Domain 0 和直接通信配置。
- 输入 `exit` 离开终端，不会停止容器或节点。此入口不会创建容器或启动算法。建图未运行时节点列表可能为空，这是正常现象。

进入后查看节点：

```bash
ros2 node list --no-daemon --spin-time 2
```

交互入口也为普通 `ros2 node list` 自动添加直接发现和 10 秒超时。
定位容器使用实车网络；若网卡地址与 `autoware/real/direct_cyclone.xml` 不匹配，会报网络配置错误，需要先恢复实车网络。

`entrypoint.sh` 是工程中持久保存的环境入口。当前容器通过已有工程挂载直接读取它；
删除、重建容器不会修改 Windows 上的文件。建图启动脚本也使用同一入口。
`docker exec` 不会自动执行镜像的 ENTRYPOINT，因此进入脚本会显式调用它。

Dockerfile 已移动到此目录。在 `D:\slam\slam_lig` 对应的 WSL 目录执行：

```bash
docker build -t adtoolbox/autoware-humble:local -f docker/Dockerfile .
```

构建会将入口复制到 `/opt/adtoolbox/entrypoint.sh`，并记录已有的 GTSAM、EKF 依赖。
源码及编译数据卷仍需挂载；默认工程路径 `/project`，也可设置 `ADTOOLBOX_PROJECT_DIR`。
本次只整理文件，不执行镜像重建或依赖安装。
