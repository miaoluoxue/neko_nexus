import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from test_wallpaper import app, decoder

net = app.adapters.public_api
traffic = app.core.traffic


def reply(body, mime='application/json', **extra):
    response = Mock(status=200)
    response.getheader.side_effect = {'Content-Type': mime, **extra}.get
    response.read.return_value = body
    return response


class Traffic(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'test.json'
        override = patch.object(traffic, 'POLICY', self.path)
        override.start()
        self.addCleanup(override.stop)
        self.path.write_text(json.dumps({'probe': 'probe.example.org', 'expected': '1.1.1.1'}))

    def attempt(self, value, change=False):
        probe, business = Mock(), Mock()
        probe.getresponse.return_value = reply(json.dumps(value).encode())
        business.getresponse.return_value = reply(b'ok', 'text/plain')
        if change:
            business.connect.side_effect = lambda: self.path.write_text('{}')
        with patch.object(net, 'connection', side_effect=[(probe, 't'), (business, 't')]), patch.object(
                net.channel, 'session', return_value=('t', 8080)), patch.object(net.secrets, 'token_hex', return_value='fresh'):
            try:
                return net.send('demo.example.org', '/query', 'GET', {'city': '上海'}, 100)
            finally:
                self.business = business
                self.probe = probe

    def test_success(self):
        self.assertEqual(self.attempt({'nonce': 'fresh', 'ip': '1.1.1.1'}), b'ok')
        self.assertEqual(self.probe.request.call_args.args, ('GET', '/nexus-ip?nonce=fresh'))
        self.business.request.assert_called_once()

    def test_mismatch(self):
        for result in [{'nonce':'fresh','ip':'8.8.8.8'}, {'nonce':'old','ip':'1.1.1.1'}, {}]:
            with self.assertRaises(ConnectionError):
                self.attempt(result)
            self.business.request.assert_not_called()

    def test_changed(self):
        with self.assertRaises(ConnectionError):
            self.attempt({'nonce':'fresh','ip':'1.1.1.1'}, True)
        self.business.request.assert_not_called()

    def test_block_early(self):
        with patch.object(net, 'connection') as connect:
            for params in ({'token':'x'}, {'q':'abc@example.org'}, {'q':'1234567890'}):
                with self.assertRaises(ValueError):
                    net.send('demo.example.org','/query','GET',params,100)
            with self.assertRaises(PermissionError):
                net.execute({'input':'q','query':{},'id':'one'}, 'demo.example.org', '上海', Mock())
            connect.assert_not_called()

    def test_inbound(self):
        for response in [reply(b'{}','text/html'), reply(b'{}', **{'Content-Encoding':'gzip'}),
                         reply(b'{}', **{'Content-Length':'5'}), reply(b'x'*101)]:
            with self.assertRaises(ValueError):
                traffic.inbound(response,100,'json')
        with self.assertRaises(ValueError):
            traffic.inbound(reply(b'not an image','image/png'),100,'image')

    def test_json(self):
        for body in [b'{"k":1,"k":2}', b'[NaN]', b'['*19 + b']'*19]:
            with self.assertRaises(ValueError):
                decoder.decode('json', body)
