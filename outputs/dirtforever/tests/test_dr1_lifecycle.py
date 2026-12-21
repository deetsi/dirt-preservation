import threading
import unittest
from dr1server.lifecycle import monitor


class LifecycleTests(unittest.TestCase):
    def test_wait_for_launch_then_close(self):
        stop=threading.Event();events=[]
        class Game:
            def exited(self):return True
            def close(self):events.append('handle closed')
        candidates=iter([None,None,Game()])
        monitor('game',lambda:events.append('shutdown'),stop,
                finder=lambda _:next(candidates),log=lambda _:None,interval=0)
        self.assertEqual(events,['shutdown','handle closed'])

    def test_no_shutdown_if_access_denied_or_monitor_cancelled(self):
        calls=[];logs=[]
        def denied(_):raise PermissionError('denied')
        monitor('game',lambda:calls.append('shutdown'),threading.Event(),finder=denied,log=logs.append)
        self.assertEqual(calls,[])
        self.assertIn('Server remains running',logs[-1])
        stop=threading.Event();stop.set()
        monitor('game',lambda:calls.append('shutdown'),stop,finder=denied,log=logs.append)
        self.assertEqual(calls,[])
