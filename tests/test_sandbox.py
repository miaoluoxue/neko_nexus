import unittest
from unittest.mock import patch
from test_wallpaper import app, decoder, sample

network = app.adapters.public_api
channel = app.sandbox.channel


class Sandbox(unittest.TestCase):
    def test_only_loopback(self):
        with patch.object(channel, 'session', return_value=('test', 9876)), patch.object(network, 'HTTPSConnection') as client:
            network.connection('api.example.org')
            self.assertEqual(client.call_args.args, ('127.0.0.1', 9876))
            client.return_value.set_tunnel.assert_called_once_with('api.example.org', port=443)

    @patch.object(network, 'verify_exit', return_value='test')
    def test_no_retry(self, verify):
        with patch.object(channel, 'session', return_value=('test', 9876)), patch.object(network, 'HTTPSConnection') as client:
            client.return_value.connect.side_effect = ConnectionRefusedError()
            with self.assertRaises(ConnectionRefusedError):
                network.send('api.example.org','/','GET',{},1024)
            client.assert_called_once()
            client.return_value.request.assert_not_called()

    def test_block_links(self):
        with self.assertRaises(ValueError):
            decoder.decode('text', b'https://example.org')

    def test_jpeg(self):
        self.assertTrue(decoder.decode('image',sample()).startswith(b'\xff\xd8'))
