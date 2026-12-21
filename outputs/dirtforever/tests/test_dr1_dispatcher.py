"""Transport-independent contracts; HTTP integration coverage lives alongside these."""

import unittest
from types import SimpleNamespace

from dr1server.constants import GAME_ID, PROTOCOL_VERSION
from dr1server.dispatcher import RpcDispatcher
from dr2server.egonet import decode_stream


class DispatcherTests(unittest.TestCase):
    def test_version_and_invalid_game_keep_native_contract(self):
        dispatcher = RpcDispatcher(SimpleNamespace())
        response = dispatcher.dispatch("LoginService.GetCurrentVersion", {"GameId": GAME_ID})
        self.assertEqual(response.status, 200)
        self.assertEqual(decode_stream(response.body)["Version"].value, PROTOCOL_VERSION)
        self.assertEqual(response.headers, {"X-EgoNet-Result": "0"})
        invalid = dispatcher.dispatch("LoginService.GetCurrentVersion", {"GameId": 13})
        self.assertEqual(invalid.status, 400)
        self.assertIsNotNone(invalid.error_reason)
        self.assertEqual(invalid.headers, {})

    def test_unknown_method_is_not_acknowledged(self):
        response = RpcDispatcher(SimpleNamespace()).dispatch("Unknown.RPC", {})
        self.assertEqual(response.status, 501)
        self.assertEqual(response.body, b"")
        self.assertEqual(response.capture["status"], 501)

    def test_login_response_and_capture_do_not_expose_ticket(self):
        app = SimpleNamespace(player_name="Local Driver")
        response = RpcDispatcher(app).dispatch(
            "LoginService.Login", {"Name": "Driver", "SteamTicket": "test-ticket"}
        )
        self.assertEqual(app.player_name, "Driver")
        self.assertIn("X-EgoNet-SessionID", response.headers)
        self.assertNotIn("test-ticket", str(response.capture))
        self.assertEqual(decode_stream(response.body)["Name"], "Driver")


if __name__ == "__main__":
    unittest.main()
