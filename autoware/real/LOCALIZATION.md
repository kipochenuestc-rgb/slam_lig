# Humble 容器内定位

镜像：`ghcr.io/autowarefoundation/autoware:universe-devel-humble-2.1.1`。
容器：`adtoolbox-localization`，使用 host 网络，Domain 0、Cyclone DDS 直接接收域控数据。
源码：`third_party/localization/src/ndt_localization`，复制到 `/workspace/src/ndt_localization` 后应用 `scripts/localization_tf.patch`。
编译结果位于 Docker volume `adtoolbox-localization-humble` 的 `/workspace/install`，不与主机 Jazzy 编译产物混用。

```bash
docker exec adtoolbox-localization bash /project/autoware/real/build-localization.sh
docker exec adtoolbox-localization bash /project/autoware/real/run-localization.sh
```

实车系统页面的“实时定位”行已接入这个容器，可启动、停止及查看日志。
页面打开时仅查询状态，不启动节点；“一键全部拉起/关闭”也包含定位。
管理入口是 `manage-localization.sh`，仅结束由此入口创建的定位进程组。
RViz 仍需单独点击启动。页面状态区分进程运行和有效定位输出。

镜像额外安装了 `ros-humble-robot-localization`，用于 EKF。当前容器保留此依赖，删除容器后需重新安装。

运行日志位于 `runs/real-localization/`：

- `prepare.log`：实时话题和 TF 检查。
- `frontend.log`：点云和 IMU 预处理。
- `ndt.log` / `quality.json`：NDT 质量、拒绝原因与是否完成初始化。
- `ekf.log` / `pose.json`：融合输出。
- `input_error.json`：GNSS 距地图原点过远等输入错误。

使用地图 `maps/map_20261128_164837`，从 `localization_source.json` 查找其原始建图目录和 GNSS 对齐信息。
不播放 bag，不发布车辆控制命令。`use_sim_time=false`。
GNSS 初始位置要求是有效经纬高且距地图原点不超过 1km；初始航向由 NDT 搜索。不会用历史轨迹位置替代当前车辆位置。
点云/IMU/GNSS 与 TF 不齐全时直接拒绝启动；NDT 质量未通过时不能声称定位成功。

2026-12-08：两个 C++ 节点已在此镜像编译成功；修复了 Humble 缺少 ApproximateEpsilonTime 的兼容问题。
运行验证已收到点云进入 NDT，但当时 GNSS 先验落在地图之外，无有效定位输出；后续复测时域控传感器已停止，因此尚未完成有效定位验证。
