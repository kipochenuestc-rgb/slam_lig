from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from desktop_lifecycle import CloseController
from desktop_shutdown import ROOT, members, owned


class CloseTests(unittest.TestCase):
    def test_cancel_keeps_tasks_and_window(self):
        window=Mock()
        window.create_confirmation_dialog.return_value=False
        cleanup=Mock()
        control=CloseController(window,cleanup)
        self.assertFalse(control.closing())
        cleanup.assert_not_called()
        window.destroy.assert_not_called()

    def test_confirm_cleans_before_destroy_and_does_not_ask_twice(self):
        window=Mock()
        window.create_confirmation_dialog.return_value=True
        order=[]
        control=CloseController(window,lambda:order.append('cleanup'),lambda:order.append('children'))
        window.destroy.side_effect=lambda:order.append('destroy')
        with patch('desktop_lifecycle.threading.Thread') as thread:
            self.assertFalse(control.closing())
            thread.return_value.start.assert_called_once()
        self.assertFalse(control.closing())
        control.finish()
        self.assertEqual(order,['cleanup','children','destroy'])
        self.assertTrue(control.closing())
        self.assertEqual(window.create_confirmation_dialog.call_count,1)

    def test_failure_keeps_app_open_for_retry(self):
        window=Mock()
        control=CloseController(window,Mock(side_effect=RuntimeError('nodes remain')))
        control.busy=True
        control.finish()
        self.assertFalse(control.finished)
        self.assertFalse(control.busy)
        window.destroy.assert_not_called()

    def test_owned_tree_includes_children_without_killing_other_ros_tasks(self):
        def process(pid,ppid,command,run=None):
            return dict(pid=pid,ppid=ppid,command=command,run=run)
        root=process(80001,1,['bash',str(ROOT/'scripts/run_web_localization.sh'),str(ROOT/'runs/localization/test')])
        child=process(80002,80001,['ros2','bag','play','/other/data'])
        unrelated=process(80003,1,['ros2','bag','play','/other/data'])
        self.assertEqual({p['pid'] for p in members([root,child,unrelated])},{80001,80002})
        self.assertFalse(owned(unrelated))
