"""Suspend EKF processing whenever map registration is not confirmed."""


class FilterControl:
    def __init__(self, node):
        from robot_localization.srv import SetPose, ToggleFilterProcessing
        from std_srvs.srv import Empty
        self.node = node
        self.SetPose, self.Toggle = SetPose, ToggleFilterProcessing
        self.reset = node.create_client(SetPose, '/localization/reset_pose')
        self.toggle = node.create_client(ToggleFilterProcessing, '/localization/toggle_filter')
        self.activate = node.create_client(Empty, '/localization/enable_filter')
        self.Empty = Empty
        self.activated = False
        self.awaiting_first_output = False
        self.enabled = False  # EKF is launched with disabled_at_startup: true.
        self.wanted = False
        self.quality = None
        self.busy = False
        self.reset_needed = True

    def ready(self):
        return self.reset.service_is_ready() and self.toggle.service_is_ready() and self.activate.service_is_ready()

    def observe_output(self):
        if self.awaiting_first_output:
            self.awaiting_first_output = False
            self._pump()

    def update(self, quality):
        self.quality = quality
        self.wanted = bool(quality and quality.get('initialized') and quality.get('accepted'))
        if not self.wanted:
            self.reset_needed = True
        self._pump()

    def _pump(self):
        if self.busy or not self.ready():
            return
        if self.awaiting_first_output and self.wanted:
            return
        if not self.wanted and not self.enabled:
            return
        if self.wanted and self.enabled and not self.reset_needed:
            return
        activating = self.wanted and not self.activated
        resetting = self.wanted and self.reset_needed and not activating
        desired = self.wanted
        if activating:
            future = self.activate.call_async(self.Empty.Request())
        elif resetting:
            request = self.SetPose.Request()
            pose = request.pose
            seconds = self.quality['stamp_s']
            pose.header.stamp.sec = int(seconds)
            pose.header.stamp.nanosec = int((seconds-int(seconds))*1e9)
            pose.header.frame_id = 'localization_odom'
            x,y,z,qx,qy,qz,qw = self.quality['pose']
            pose.pose.pose.position.x, pose.pose.pose.position.y, pose.pose.pose.position.z = x,y,z
            pose.pose.pose.orientation.x, pose.pose.pose.orientation.y = qx,qy
            pose.pose.pose.orientation.z, pose.pose.pose.orientation.w = qz,qw
            for i in range(6):
                pose.pose.covariance[i*7] = .05 if i < 3 else .0012
            future = self.reset.call_async(request)
        else:
            request = self.Toggle.Request()
            request.on = desired
            future = self.toggle.call_async(request)
        self.busy = True

        def complete(reply):
            self.busy = False
            try:
                reply.result()
            except Exception as error:
                self.node.get_logger().error(f'EKF 控制失败：{error}')
                return
            if activating:
                self.activated = True
                self.enabled = True
                self.awaiting_first_output = True
            elif resetting:
                # A rejection received while reset was in flight must cancel reactivation.
                if self.wanted:
                    self.reset_needed = False
            else:
                self.enabled = desired
                self.node.get_logger().info('EKF 已启用：NDT 已确认' if desired else 'EKF 已暂停：等待 NDT 重新确认')
            self._pump()

        future.add_done_callback(complete)
