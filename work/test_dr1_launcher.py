import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('launcher',ROOT/'Start-DR1.py')
launcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(launcher)
sys.path.insert(0,str(ROOT/'outputs/dirtforever'))
from tests.test_dr1_version_probe import capture_directory


class LauncherTests(unittest.TestCase):
    def test_diagnostic_copy_changes_only_class_restriction(self):
        source = ROOT/'outputs/dirtforever/data/dr1/second-daily.json'
        original = source.read_bytes()
        expected = json.loads(original)
        expected['Restrictions']['VehicleClassIDs'] = []
        with capture_directory() as directory:
            destination = launcher.unrestricted_copy(source, directory/'diagnostic.json')
            self.assertEqual(json.loads(destination.read_text()), expected)
        self.assertEqual(source.read_bytes(), original)

    def test_arguments_preserve_paths_and_default_profile(self):
        server,capture=launcher.commands(Path('folder with spaces'),14400)
        self.assertIn('--extra-event-file',server)
        self.assertIn('--observe-restrictions',capture)
        self.assertIn('--single-event-delta',capture)
        self.assertIn(str(Path('folder with spaces')/'server-key.pem'),server)
        self.assertNotIn('--stop-with-game',server)  # parent owns lifecycle here
        server,capture=launcher.commands(Path('certs'),600,False,False)
        self.assertNotIn('--extra-event-file',server)
        self.assertNotIn('--single-event-delta',capture)
        server,_=launcher.commands(Path('certs'),600,weekly=True)
        self.assertIn('data/dr1/weekly-test.json',server)
        self.assertIn('data/dr1/second-daily.json',server)
        server,capture=launcher.commands(Path('certs'),600,monthly=True)
        self.assertIn('data/dr1/monthly-test.json',server)
        self.assertIn('data/dr1/weekly-test.json',server)
        self.assertIn('--observe-stage-ids',capture)
        server,_=launcher.commands(Path('certs'),600,special=True)
        self.assertIn('data/dr1/special-test.json',server)
        server,_=launcher.commands(Path('certs'),600)
        self.assertNotIn('data/dr1/special-test.json',server)
        server,_=launcher.commands(Path('certs'),600,monthly=True,special=True,service_test=True)
        self.assertEqual(server.count('data/dr1/service-test.json'),1)
        self.assertNotIn('data/dr1/weekly-test.json',server)
        self.assertIn('data/dr1/monthly-test.json',server)
        _,capture=launcher.commands(Path('certs'),600,game=Path(r'D:\Games\DiRT Rally\drt.exe'))
        self.assertIn('--game',capture)
        self.assertIn(str(Path(r'D:\Games\DiRT Rally\drt.exe')),capture)

    @unittest.skipUnless(sys.platform=='win32','Windows launcher')
    def test_lifecycle_and_failure_cleanup(self):
        for fail_capture,persistent in [(False,False),(True,False),(False,True),(True,True)]:
            with self.subTest(fail_capture=fail_capture,persistent=persistent),capture_directory() as directory:
                root=Path(directory).resolve();game_file=root/'drt.exe';game_file.touch()
                for name in ['issuer.der','server-cert.pem','server-key.pem']:(root/name).touch()
                events=[]
                class Game:
                    def exited(self):return True
                    def close(self):events.append('game handle closed')
                class Child:
                    def __init__(self,name,*args):
                        self.name=name;self.process=SimpleNamespace(poll=lambda:None)
                        events.append('start '+name)
                    def wait_for(self,marker,**kwargs):
                        events.append('wait '+self.name)
                        if fail_capture and self.name=='capture':raise RuntimeError('capture failure')
                    def stop(self):events.append('stop '+self.name)
                args=SimpleNamespace(certificate_dir=root,previous_workspace=root,seconds=600,
                                     single_daily=False,no_single_event_hook=False,persistent_server=persistent,generated=None)
                with patch.object(launcher,'ROOT',root),patch.object(launcher,'GAME',game_file), \
                     patch.object(launcher,'Child',Child), \
                     patch('dr1server.lifecycle.find_game',side_effect=[None,Game()]), \
                     patch.object(launcher.socket,'create_connection',side_effect=ConnectionRefusedError), \
                     patch.object(launcher.subprocess,'run') as preflight, \
                     patch.object(launcher.os,'startfile',side_effect=lambda _:events.append('Steam')), \
                     patch('urllib.request.urlopen') as health:
                    import io
                    health.return_value.__enter__.return_value=io.BytesIO(b'{"service":"dr1-persistent","ready":true}')
                    if fail_capture:
                        with self.assertRaises(RuntimeError):launcher.run(args)
                        self.assertNotIn('Steam',events)
                    else:
                        launcher.run(args)
                        self.assertLess(events.index('wait capture'),events.index('Steam'))
                        self.assertIn('game handle closed',events)
                    preflight.assert_called_once()
                    if persistent:
                        self.assertNotIn('start server',events);self.assertNotIn('stop server',events)
                        self.assertEqual(events[-1],'stop capture')
                    else:self.assertEqual(events[-2:],['stop capture','stop server'])
                # Remove the non-JSON fixture files before the helper removes its directory.
                for name in ['drt.exe', 'issuer.der', 'server-cert.pem', 'server-key.pem']:
                    (root/name).unlink()
                for folder in sorted((p for p in root.rglob('*') if p.is_dir()),
                                     key=lambda p:len(p.parts), reverse=True):
                    folder.rmdir()

    @unittest.skipUnless(sys.platform=='win32','Windows launcher')
    def test_persistent_server_preserves_single_event_delta_when_enabled(self):
        for delta_enabled, no_hook, expected in [(True, False, True), (False, False, False), (True, True, False)]:
            with self.subTest(delta_enabled=delta_enabled, no_hook=no_hook), capture_directory() as directory:
                root=Path(directory).resolve();game_file=root/'drt.exe';game_file.touch()
                for name in ['issuer.der','server-cert.pem','server-key.pem']:(root/name).touch()
                seen_commands=[]
                class Game:
                    def exited(self):return True
                    def close(self):pass
                class Child:
                    def __init__(self,name,command,*args):
                        self.name=name;self.process=SimpleNamespace(poll=lambda:None)
                        seen_commands.append((name,list(command)))
                    def wait_for(self,marker,**kwargs):pass
                    def stop(self):pass
                args=SimpleNamespace(certificate_dir=root,previous_workspace=root,seconds=600,
                                     single_daily=False,no_single_event_hook=no_hook,
                                     persistent_server=True,generated=None)
                payload=json.dumps({'service':'dr1-persistent','ready':True,'delta_enabled':delta_enabled}).encode()
                with patch.object(launcher,'ROOT',root),patch.object(launcher,'GAME',game_file), \
                     patch.object(launcher,'Child',Child), \
                     patch('dr1server.lifecycle.find_game',side_effect=[None,Game()]), \
                     patch.object(launcher.subprocess,'run'), \
                     patch.object(launcher.os,'startfile'), \
                     patch('urllib.request.urlopen') as health:
                    import io
                    health.return_value.__enter__.return_value=io.BytesIO(payload)
                    launcher.run(args)
                capture_cmd=dict(seen_commands)['capture']
                self.assertEqual('--single-event-delta' in capture_cmd, expected)
                for name in ['drt.exe', 'issuer.der', 'server-cert.pem', 'server-key.pem']:
                    (root/name).unlink()
                for folder in sorted((p for p in root.rglob('*') if p.is_dir()),
                                     key=lambda p:len(p.parts), reverse=True):
                    folder.rmdir()


if __name__=='__main__':unittest.main()
