# 最小车道仿真

在 Web Viewer 的“规划仿真”中选择“最小仿真 · 沿车道行驶”，选择地图后点击“启动仿真”。
地图统一来自项目 `maps` 目录。启动后车辆静止放置在地图内的默认起点。

1. 使用网页的 X、Y、朝向输入和“设置起点”修改起点，或在 RViz 用 `2D Pose Estimate` 拖动设置。
2. 使用网页的终点输入和“设置终点”提交终点，或在 RViz 用 `2D Goal Pose` 拖动设置。
3. Web 页面显示“准备就绪”后，点击“开始行驶”。
4. “停车”使车辆减速停住，停稳后可以恢复行驶或重新选择起点、终点。
5. “关闭仿真”取消启动任务并删除本项目的仿真容器。关闭 RViz 也会结束最小版启动进程。

页面加载、地图选择、起点初始化和轨迹生成都不会使车辆自动行驶。网页输入坐标使用地图本地米制坐标，朝向以东为 0°、北为 90°。

## 组成

共 10 个功能节点，启用 RViz 后为 11 个。ROS 图还包含车辆仿真器和 RViz 内部的 TF 辅助节点，当前实测总数为 13 个。

- 地图投影、Lanelet2 和 PCD 点云地图加载器。
- Autoware Mission Planner，负责生成车道路由。
- `minimal_lane_trajectory`，沿路由串接车道中心线并生成速度上限及终点停车曲线。
- Autoware JerkFiltered Velocity Smoother。
- Autoware Controller，使用 Pure Pursuit 横向控制和 PID 纵向控制。
- Autoware Simple Planning Simulator，使用带转向、加速度延迟和挡位的车辆模型。
- `robot_state_publisher`，发布最小车辆描述。
- `minimal_sim_adapter`，处理初始化、目标请求、控制使能、停车、地图和车辆标记及网页状态。车辆仿真器负责发布位姿 TF。

最小版默认使用独立 ROS 域 77。完整规划仿真模式仍使用原有启动配置。
车辆最高速度为 2 m/s，适用前向车道跟踪和终点停车。未接入障碍物检测、交通灯行为、变道或绕障决策。
RViz 显示点云、矢量地图、车辆和轨迹，继续使用 WSLg GPU 渲染。可在 Displays 中关闭 Pointcloud map 图层。

中心线按左右边界方向统一，接头最大容许间距为 1.5 m，最大接头折角为 45°。
轨迹平滑后检查中心点是否位于路由车道内，并检查最大曲率。
这些检查不包含车辆完整外轮廓或障碍物碰撞验证。
遇到控制指令或车辆状态超时，适配器停止转发行驶指令并发送制动指令。

## 命令行

从 Ubuntu-24.04 中的项目 `autoware` 目录执行。

```bash
bash ./run-map-demo.sh ../maps/map_20261128_164837 minimal
docker compose -f compose.yaml -f minimal.compose.yaml exec -T -u aw planning-simulator bash -c 'source /opt/autoware/setup.bash && python3 /minimal/control.py drive'
docker compose -f compose.yaml -f minimal.compose.yaml exec -T -u aw planning-simulator bash -c 'source /opt/autoware/setup.bash && python3 /minimal/control.py park'
python3 ./stop-simulation.py
```

## 无界面验证

设置 `MINIMAL_RVIZ=false` 可以关闭 RViz。测试时使用独立项目和 ROS 域，例如下面的配置。
此命令会启动无界面节点，完成测试后应使用同一项目名执行 `down`。

```bash
MINIMAL_RVIZ=false MINIMAL_DOMAIN_ID=79 MINIMAL_RUNTIME_DIR=./runtime-check \
docker compose -p autoware-minimal-check -f compose.yaml -f minimal.compose.yaml up -d
docker compose -p autoware-minimal-check -f compose.yaml -f minimal.compose.yaml down --timeout 3
```

几何回归测试位于 `tests/test_minimal_lane_geometry.py`，需要 NumPy。
