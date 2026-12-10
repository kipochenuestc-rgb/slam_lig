"""Web 按钮调用现有自动控制服务，不直接发布底盘命令。"""
import json
import sys
import rclpy
from std_srvs.srv import SetBool


def main():
    rclpy.init()
    node=rclpy.create_node('web_set_autonomous')
    try:
        client=node.create_client(SetBool,'/real/set_autonomous_enabled')
        if not client.wait_for_service(timeout_sec=3):
            raise RuntimeError('自动控制服务未就绪，请启动规划模块')
        request=SetBool.Request();request.data=sys.argv[1]=='start'
        future=client.call_async(request)
        rclpy.spin_until_future_complete(node,future,timeout_sec=3)
        if not future.done():raise RuntimeError('自动控制服务响应超时，状态尚未确认')
        result=future.result()
        print(json.dumps({'success':result.success,'message':result.message},ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({'success':False,'message':str(exc)},ensure_ascii=False))
    finally:
        node.destroy_node();rclpy.shutdown()


if __name__=='__main__':main()
