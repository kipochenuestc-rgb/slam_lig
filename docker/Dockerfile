FROM ghcr.io/autowarefoundation/autoware:universe-devel-humble-2.1.1

# 记录定位、建图和节点图工具的依赖，供从基础镜像重建。
USER root
RUN apt-get update && apt-get install -y --no-install-recommends \
      ros-humble-gtsam ros-humble-robot-localization ros-humble-rqt-graph \
    && rm -rf /var/lib/apt/lists/*

# 源码由宿主机挂载；编译产物保存在命名数据卷，不打进镜像。
ENV SLAM_IN_DOCKER=1 SLAM_WORKSPACE=/workspace
# 不继承实车固定 IP 配置；建图启动脚本再指定容器内的 DDS 配置路径。
ENV ROS_DOMAIN_ID=50 RMW_IMPLEMENTATION=rmw_cyclonedds_cpp CYCLONEDDS_URI=""
COPY docker/entrypoint.sh /opt/adtoolbox/entrypoint.sh
RUN sed -i 's/\r$//' /opt/adtoolbox/entrypoint.sh
ENTRYPOINT ["bash", "/opt/adtoolbox/entrypoint.sh"]
CMD ["-lc", "sleep infinity"]
