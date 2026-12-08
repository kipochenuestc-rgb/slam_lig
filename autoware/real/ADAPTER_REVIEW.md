# 阿克曼控制适配检查

已核查域控 `/userdata/a1000_ws/pvi_drver_autoware/src/chassis_ros/src/main.cpp`：
`cmdMsgCallback` 将 `/cmd_vel.linear.x` 赋给 `aim_x_vel`，
将 `/cmd_vel.angular.z` 赋给 `aim_z_omega`。ROS 驱动这一层接收速度和角速度。
这不能证明底盘固件的真实转向接口、转角标定或执行精度。

电脑 `control_adapter.py` 接收 Autoware Control 的速度（m/s）和前轮中心转角（rad），
按 `omega = velocity * tan(steering) / wheel_base` 转成 Twist。
超过角速度限制时降低速度并保持曲率；当前规划仅支持前进。
停车时不会请求原地旋转。未确认车辆尺寸时禁止启用自动控制。

`state_adapter.py` 已改用配置的 wheel_base 反算转角；这个转角来自轮速/角速度估计，
并非真实前轮转角反馈。停止时无法从该公式确定实际车轮朝向，当前发布零值仅为旧接口占位。
完整闭环验证应接入底盘实际转角反馈，确认速度参考点与后轴中心一致。

剩余未完成的实车确认：
- `vehicle.json` 的真实轴距和尺寸仍需实测；`dimensions_verified` 当前为 false。
- 域控 `chassis_autoware_driver/kinematics.hpp` 仍含差速底盘和停车原地旋转逻辑；
  当前该接口设置为只反馈，不启用其指令输出。
- 手动控制尚保留旧 0.27 m 换算，障碍检测尚保留旧车体尺寸，未完成统一参数适配。
- 未进行实车转向/轨迹闭环测试；本次没有发送行驶指令。

验证：Humble 容器中的 test_real_stack.py 三项测试通过，覆盖曲率保持、
数值范围、零速、未确认尺寸禁止启用和分组启动描述。
