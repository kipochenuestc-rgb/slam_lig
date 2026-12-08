# Docker 离线建图

页面的 bag 检查、播放、点云拼接/滤波、LIO-SAM、IMU/GNSS、地图保存和可选 RViz 均在 Humble Docker 内执行。
不勾选 RViz 时不会打开图形窗口。回放使用独立 Domain 50，不向实车 Domain 0 发布。

当前镜像 `adtoolbox/autoware-humble:local` 来自已安装依赖的 `adtoolbox-localization` 容器快照，未新增安装依赖。
等效环境记录在工程 `docker/Dockerfile`，需要从基础镜像重建时在工程根目录运行：

```bash
docker build -t adtoolbox/autoware-humble:local -f docker/Dockerfile .
```

此重建命令会安装 Dockerfile 中声明的 GTSAM、robot_localization。
源码通过目录挂载读取，编译产物通过 `adtoolbox-localization-humble:/workspace:ro` 读取，未包含在镜像里。
卷中需已有 `lio_sam` 编译产物；重新编译使用 `autoware/real/build-slam.sh`，不自动安装依赖。

入口 `mapping-docker.sh` 保留原 WSL 绝对路径映射，使状态、日志和输出地图仍写回原工程的 `runs/`、`maps/`。
输入 bag 另外以原路径只读挂载，因此也支持工程目录之外的 bag。
建图容器名 `adtoolbox-mapping`，任务结束自动删除；数据卷、输入 bag 和输出地图保留。
界面停止按钮仍先发停止请求并保存地图，不直接强杀容器。

兼容修复：Humble PCL 不接受空点云文件；固态雷达仅表面特征模式保存时跳过空的角点文件，仍保存 SurfMap 和 GlobalMap。
2026-12-08 已用 session_20261204_100904_98bf64 做无 RViz 的短时回放，验证有效里程计、播放变速、运行中 PCD 导出、停止后最终地图保存及容器自动退出。验证日志位于 `runs/docker_humble_mapping_verified_20261208`。
这不是全量回放精度验证；Dockerfile 已记录环境，但当前验证使用的是现有容器快照，没有执行重新安装依赖的镜像构建。

```bash
bash autoware/mapping-docker.sh inspect /mnt/d/slam/slam_lig/bags/<录制目录>/bag
bash autoware/mapping-docker.sh run /mnt/d/slam/slam_lig/bags/<录制目录>/bag web_<唯一名称> --rate 1
# 要显示 RViz 才额外加 --rviz
```
