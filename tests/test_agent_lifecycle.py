from pathlib import Path
import sys
import unittest
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'agent'))
from runtime import lifecycle


class AgentLifecycleTests(unittest.TestCase):
    def test_disconnect_and_flush_on_error(self):
        calls=[]
        def join():
            calls.append('join');raise RuntimeError('connection lost')
        server=NS(start_up=lambda name:calls.append('start') or True,
                  join=join,shut_down=lambda:calls.append('shutdown'))
        with self.assertRaises(RuntimeError):lifecycle(server,'socket',lambda:calls.append('flush'))
        self.assertEqual(calls,['start','join','shutdown','flush'])

    def test_failed_start_does_not_join_or_shutdown_unstarted_server(self):
        calls=[]
        server=NS(start_up=lambda name:False,join=lambda:calls.append('join'),shut_down=lambda:calls.append('shutdown'))
        with self.assertRaises(RuntimeError):lifecycle(server,'socket',lambda:calls.append('flush'))
        self.assertEqual(calls,['flush'])


if __name__=='__main__':unittest.main()
