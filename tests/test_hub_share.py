"""Hub access rules: this computer never needs the token; other machines need it; share links are for this computer only."""
import support
support.require_full()  # slow end-to-end: set AXONLOOP_FULL_TESTS=1 to run
import sys, unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from axonloop.dashboard.hub import Handler


def make(client, host, token=None, port=8765, query='/', cookie=''):
    h = Handler.__new__(Handler)
    h.client_address = (client, 50000)
    h.headers = {'Host': host, 'Cookie': cookie}
    h.path = query
    h.server = SimpleNamespace(token=token, server_port=port)
    return h


class HubAccess(unittest.TestCase):
    def test_this_computer_needs_no_token_in_network_mode(self):
        self.assertTrue(make('127.0.0.1', '127.0.0.1:8765', token='secret')._host_ok())
        self.assertTrue(make('::1', '[::1]:8765', token='secret')._host_ok())
        self.assertTrue(make('::ffff:127.0.0.1', 'localhost:8765', token='secret')._host_ok())

    def test_other_machine_needs_the_token(self):
        self.assertFalse(make('192.168.1.20', '192.168.1.10:8765', token='secret')._host_ok())
        self.assertTrue(make('192.168.1.20', '192.168.1.10:8765', token='secret', query='/?token=secret')._host_ok())
        self.assertTrue(make('192.168.1.20', '192.168.1.10:8765', token='secret', cookie='fl_hub=secret')._host_ok())
        self.assertFalse(make('192.168.1.20', '192.168.1.10:8765', token='secret', query='/?token=wrong')._host_ok())

    def test_local_only_hub_keeps_host_check(self):
        self.assertTrue(make('127.0.0.1', '127.0.0.1:8765')._host_ok())
        self.assertFalse(make('127.0.0.1', 'evil.example:8765')._host_ok())  # DNS-rebinding guard stays on

    def test_remote_peer_cannot_read_share_info(self):
        # /hub/share answers only to this computer; the route check is the same _is_local() used above.
        self.assertFalse(make('192.168.1.20', '192.168.1.10:8765', token='secret')._is_local())
        self.assertTrue(make('127.0.0.1', '127.0.0.1:8765', token='secret')._is_local())


if __name__ == '__main__':
    unittest.main()
