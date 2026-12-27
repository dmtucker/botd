"""Exercise shutdown without connecting to an IRC server."""

from unittest import TestCase
from unittest.mock import Mock, patch

from twisted.internet.testing import MemoryReactorClock, StringTransport

from botd import __main__ as cli
from botd import botd


class ShutdownTests(TestCase):
    def setUp(self):
        self.clock = MemoryReactorClock()
        self.enterContext(patch.object(botd, "reactor", self.clock))
        with patch.object(cli, "reactor", self.clock), patch.object(
            cli.log, "startLogging"
        ):
            cli.main(cli.cli().parse_args(["--nick", "tester", "--key", "test"]))
        self.factory = self.clock.sslClients[0][2]
        self.connector = Mock()

    def connect(self):
        transport = StringTransport()
        self.factory.buildProtocol(None).makeConnection(transport)
        transport.clear()
        return transport

    def shutdown(self):
        trigger, args, kwargs = self.clock.triggers["before"]["shutdown"][0]
        return trigger(*args, **kwargs)

    def test_wait_for_quit_without_reconnecting(self):
        transport = self.connect()
        done = self.shutdown()
        self.assertIs(self.shutdown(), done)
        self.assertEqual(transport.value().splitlines(), [b"QUIT :Shutting down"])
        self.assertTrue(transport.disconnecting)
        self.assertFalse(done.called)
        self.factory.clientConnectionLost(self.connector, "closed")
        self.assertTrue(done.called)
        self.connector.connect.assert_not_called()
        self.assertFalse(self.clock.getDelayedCalls())

    def test_unexpected_disconnect_still_reconnects(self):
        self.connect()
        self.factory.clientConnectionLost(self.connector, "lost")
        self.connector.connect.assert_called_once_with()

    def test_shutdown_while_connecting(self):
        self.assertTrue(self.shutdown().called)
        with patch.object(self.clock, "stop") as stop:
            self.factory.clientConnectionFailed(self.connector, "cancelled")
            stop.assert_not_called()

    def test_shutdown_before_the_transport_is_attached(self):
        self.factory.buildProtocol(None)
        self.assertTrue(self.shutdown().called)
        self.assertFalse(self.clock.getDelayedCalls())

    def test_shutdown_is_bounded_even_if_the_peer_stalls(self):
        self.connect()
        done = self.shutdown()
        results = []
        done.addCallback(results.append)
        self.clock.advance(5)
        self.assertEqual(results, [None])
        self.factory.clientConnectionLost(self.connector, "late close")
        self.connector.connect.assert_not_called()
