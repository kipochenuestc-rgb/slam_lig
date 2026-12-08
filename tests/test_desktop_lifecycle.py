from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from desktop_lifecycle import CloseController, stop_tasks
from desktop_shutdown import ROOT, members, owned, stop_docker_tasks
import subprocess
import json


class CloseTests(unittest.TestCase):
    def test_pythonw_cleanup_never_inherits_invalid_stdin(self):
        with patch('desktop_lifecycle.subprocess.run', return_value=Mock(returncode=0)) as run, \
             patch('desktop_lifecycle.urllib.request.urlopen'):
            stop_tasks()
        self.assertEqual(run.call_args.kwargs['stdin'], subprocess.DEVNULL)

    def test_docker_cleanup_checks_project_and_stops_localization(self):
        def run(args, **kwargs):
            self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
            return Mock(returncode=0, stdout='adtoolbox-localization\n', stderr='')
        def docker(*args, **kwargs):
            if args[0] == 'inspect':
                return json.dumps([{'Mounts':[{'Type':'bind','Source':str(ROOT)}]}])
            if args[-1] == 'status':
                return 'stopped\n'
            return ''
        with patch('desktop_shutdown.subprocess.run', side_effect=run), \
             patch('desktop_shutdown.docker_command', side_effect=docker) as call:
            self.assertIn('adtoolbox-localization: nodes stopped',stop_docker_tasks())
        self.assertTrue(any(c.args[-1] == 'stop' for c in call.call_args_list))

    def test_docker_cleanup_refuses_unrelated_checkout(self):
        with patch('desktop_shutdown.subprocess.run',return_value=Mock(returncode=0,stdout='adtoolbox-mapping\n')), \
             patch('desktop_shutdown.docker_command',return_value='[{"Mounts":[]}]') as call:
            with self.assertRaises(RuntimeError):stop_docker_tasks()
        self.assertEqual(call.call_count,1)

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
