"""Sequential station mission; stop on failure, never auto-resume a safety stop."""
import json,math,time
from pathlib import Path
import rclpy
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Odometry
from std_srvs.srv import SetBool

FOLDER=Path('/project/runs/navigation-mission')

def main():
    rclpy.init();node=rclpy.create_node('navigation_station_mission');state={};index=0;success=False
    mission=json.loads((FOLDER/'input.json').read_text())
    publisher=node.create_publisher(PoseStamped,'/goal_pose',1)
    client=node.create_client(SetBool,'/real/set_autonomous_enabled')
    subscription=node.create_subscription(Odometry,'/localization/kinematic_state',lambda m:state.update(odom=m,received=time.monotonic()),1)
    def report(status,message,**extra):
        data={'task_id':mission['task_id'],'state':status,'message':message,'index':index,'total':len(mission['stations']),'received_at':time.time(),**extra}
        temp=FOLDER/'status.tmp';temp.write_text(json.dumps(data,ensure_ascii=False));temp.replace(FOLDER/'status.json')
    def spin(seconds=.1):
        rclpy.spin_once(node,timeout_sec=seconds)
        if (FOLDER/'stop').exists():raise RuntimeError('用户停止任务')
    def enable(value):
        if not client.wait_for_service(timeout_sec=3):raise RuntimeError('自动控制服务未就绪')
        req=SetBool.Request();req.data=value;future=client.call_async(req)
        rclpy.spin_until_future_complete(node,future,timeout_sec=3)
        if not future.done():raise RuntimeError('自动控制服务超时')
        result=future.result()
        if not result.success:raise RuntimeError(result.message)
    def planning():
        p=json.loads(Path('/project/runs/real-stack/planning.json').read_text())
        if time.time()-p['received_at']>2:raise RuntimeError('规划状态超时')
        return p
    try:
        enable(False)
        for index,station in enumerate(mission['stations']):
            end=time.monotonic()+5
            while time.monotonic()<end and ('odom' not in state or abs(state['odom'].twist.twist.linear.x)>.02):spin()
            if 'odom' not in state or abs(state['odom'].twist.twist.linear.x)>.02:raise RuntimeError('车辆未停稳或没有位置反馈')
            report('planning','正在规划至 '+station['name'],station=station)
            # Allow publisher discovery before the single goal publication.
            for _ in range(10):spin()
            msg=PoseStamped();msg.header.frame_id='map';msg.header.stamp=node.get_clock().now().to_msg()
            msg.pose.position.x=station['x'];msg.pose.position.y=station['y'];msg.pose.position.z=station['z']
            msg.pose.orientation.z=math.sin(station['yaw']/2);msg.pose.orientation.w=math.cos(station['yaw']/2)
            sent=time.time();publisher.publish(msg)
            deadline=time.monotonic()+15
            while True:
                spin();p=planning();feedback=p.get('planning',{});goal=feedback.get('goal') or {}
                matches=abs(goal.get('x',1e9)-station['x'])<.01 and abs(goal.get('y',1e9)-station['y'])<.01
                if p['received_at']>sent and matches:
                    if feedback.get('state') in ('failed','timeout'):raise RuntimeError(feedback['message'])
                    if feedback.get('state')=='success':break
                if time.monotonic()>deadline:raise RuntimeError('目标规划确认超时')
            enable(True);start=time.monotonic();last=0
            while True:
                spin();p=planning()
                goal=p.get('planning',{}).get('goal') or {}
                if abs(goal.get('x',1e9)-station['x'])>.01 or abs(goal.get('y',1e9)-station['y'])>.01:
                    raise RuntimeError('目标被其他操作修改，任务已停止')
                if time.monotonic()-state.get('received',0)>.6:raise RuntimeError('车辆位置反馈超时')
                odom=state['odom'];point=odom.pose.pose.position
                distance=math.hypot(station['x']-point.x,station['y']-point.y)
                if distance<.65 and abs(odom.twist.twist.linear.x)<.02:break
                if not p.get('enabled'):raise RuntimeError('自动控制已退出：'+p.get('disable_reason','请检查障碍和定位状态'))
                if time.monotonic()-start>600:raise RuntimeError('本站行驶超过 10 分钟，任务暂停')
                if time.monotonic()-last>.5:
                    report('running','正在前往 '+station['name'],station=station,distance_m=round(distance,2));last=time.monotonic()
            enable(False);report('arrived','已到达 '+station['name'],station=station)
        success=True
    except Exception as exc:report('paused',str(exc))
    finally:
        try:enable(False)
        except Exception as exc:
            success=False;report('unknown','停车确认失败：'+str(exc))
        if success:report('complete','已依次到达全部站点')
        node.destroy_node();rclpy.shutdown()

if __name__=='__main__':main()
