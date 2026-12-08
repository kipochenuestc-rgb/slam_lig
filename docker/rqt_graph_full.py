"""以完整图启动官方 rqt_graph；只改变默认显示过滤器。"""
from rqt_graph.ros_graph import RosGraph
from rqt_graph.main import main

original = RosGraph.restore_settings


def restore_full_graph(self, plugin_settings, instance_settings):
    original(self, plugin_settings, instance_settings)
    self._widget.filter_line_edit.setText('/')
    self._widget.topic_filter_line_edit.setText('/')
    # 显示只有发布方/订阅方的连接，包括域控传感器和底盘。
    for name in ('dead_sinks_check_box', 'leaf_topics_check_box',
                 'quiet_check_box', 'unreachable_check_box', 'hide_tf_nodes_check_box'):
        getattr(self._widget, name).setChecked(False)
    self._widget.graph_type_combo_box.setCurrentIndex(1)
    self._refresh_rosgraph()


RosGraph.restore_settings = restore_full_graph
raise SystemExit(main())
