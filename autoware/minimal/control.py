"""One-shot service client invoked by the local Web Viewer backend."""
import sys
import time
import rclpy
from std_srvs.srv import Trigger
from rcl_interfaces.srv import SetParametersAtomically
from rclpy.parameter import Parameter

rclpy.init()
node = rclpy.create_node('minimal_web_command')
action = sys.argv[1]
if action in ('initial', 'goal'):
    client = node.create_client(SetParametersAtomically, '/minimal/set_pose')
    request = SetParametersAtomically.Request()
    request.parameters = [Parameter('target', value=action).to_parameter_msg()]
    request.parameters += [Parameter(key, value=float(value)).to_parameter_msg()
                           for key, value in zip(('x', 'y', 'yaw'), sys.argv[2:], strict=True)]
else:
    client = node.create_client(Trigger, '/minimal/' + {'drive': 'start', 'park': 'stop'}[action])
    request = Trigger.Request()
try:
    if not client.wait_for_service(timeout_sec=5):
        raise RuntimeError('最小仿真尚未启动')
    future = client.call_async(request)
    rclpy.spin_until_future_complete(node, future, timeout_sec=5)
    if not future.done():
        raise RuntimeError('控制请求超时')
    response = future.result()
    success = response.result.successful if action in ('initial', 'goal') else response.success
    print(response.result.reason if action in ('initial', 'goal') else response.message)
    if not success:
        sys.exit(1)
finally:
    node.destroy_node()
    rclpy.try_shutdown()
