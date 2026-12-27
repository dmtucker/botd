"""Define Botd and BotdFactory."""

import hashlib

from twisted.internet import protocol, reactor
from twisted.internet.defer import Deferred
from twisted.python import log
from twisted.words.protocols import irc

from botd.commands import Commands as BotdCommands


def _key_hexdigest(key: str):
    return hashlib.sha256(key.encode()).hexdigest()


class Botd(irc.IRCClient):  # pylint: disable=abstract-method
    """Create a Python IRC bot."""

    def __init__(self, nickname, key, identify=None, admins=None):
        """Initialize the object."""
        self.nickname = nickname
        self.key_hash = None
        self.identify = identify
        self.admins = [] if admins is None else admins
        self.set_key(key)

    def set_key(self, key):
        """Set a new bot key."""
        log.msg(f"The key for {self.nickname} is {key}.")
        self.key_hash = _key_hexdigest(key)

    def authorize(self, user, key=None):
        """Determine if a user and/or key grants permission for admin actions."""
        return (
            user.split("!")[0] in self.admins
            if key is None
            else (_key_hexdigest(key) == self.key_hash)
        )

    # Callbacks

    def irc_INVITE(self, prefix, params):  # pylint: disable=invalid-name  # noqa: N802
        """Automatically join channels the bot is invited to."""
        invitee, channel = params
        log.msg(f"{prefix} invites {invitee} to {channel}.")
        self.join(channel)

    # Events

    def joined(self, channel):
        """Log when someone joins a channel the bot is in."""
        log.msg(f"{self.nickname} joins {channel}.")

    def kickedFrom(self, channel, kicker, message):  # noqa: N802
        """Log when someone is kicked from a channel the bot is in."""
        log.msg(f"{kicker} kicks {self.nickname} from {channel}.")

    def left(self, channel):
        """Log when someone leaves a channel the bot is in."""
        log.msg(f"{self.nickname} leaves {channel}.")

    def nickChanged(self, nick):  # noqa: N802
        """Log when someone in a channel the bot is in changes their nickname."""
        log.msg(f"{self.nickname} becomes {nick}.")
        self.nickname = nick

    def noticed(self, user, channel, message):
        """Log notices."""
        log.msg(
            {
                "*": f"SERVER {user}: {message}",
                self.nickname: f"NOTICE {user}: {message}",
            }.get(channel, f"NOTICE {user} -> {channel}: {message}"),
        )

    def privmsg(self, user, channel, message):
        """Process private messages."""
        if channel == self.nickname:
            command = message.split()[0]
            try:
                command_func = getattr(BotdCommands, command)
            except AttributeError:
                log.msg(f"{user}: {message}")
            else:
                command_func(self, user, channel, message)

    def signedOn(self):  # noqa: N802
        """Log when the bot signs in."""
        log.msg(f"{self.nickname} signs on to {self.hostname}.")
        self.join("#botd")
        if self.identify is not None:
            log.msg(f"{self.nickname} identifies to NickServ.")
            self.msg("NickServ", f"IDENTIFY {self.identify}")


class BotdFactory(protocol.ClientFactory):
    """Create Botd bots."""

    protocol = Botd  # type: ignore

    def __init__(self, *args, **kwargs) -> None:
        """Initialize the object."""
        self._args = args
        self._kwargs = kwargs
        self._client: Botd | None = None
        self._shutdown: Deferred[None] | None = None

    def buildProtocol(self, addr):  # noqa: N802
        """Create a client."""
        self._client = Botd(*self._args, **self._kwargs)
        return self._client

    def shutdown(self) -> Deferred[None]:
        """Flush QUIT before the reactor tears down its transports."""
        if self._shutdown is not None:
            return self._shutdown

        self._shutdown = Deferred()
        if self._client is None or self._client.transport is None:
            self._shutdown.callback(None)
        else:
            # A stalled connection must not block shutdown indefinitely.
            self._shutdown.addTimeout(5, reactor, onTimeoutCancel=lambda *_: None)
            self._client.quit("Shutting down")
            self._client.transport.loseConnection()  # type: ignore[misc]
        return self._shutdown

    def clientConnectionLost(self, connector, reason):  # noqa: N802
        """React to a lost connection."""
        log.msg("\n".join(["Connection Lost", str(reason).strip()]))
        self._client = None
        if self._shutdown is None:
            connector.connect()
        elif not self._shutdown.called:
            self._shutdown.callback(None)

    def clientConnectionFailed(self, connector, reason):  # noqa: N802
        """React to a failed connection."""
        log.msg("\n".join(["Connection Failed", str(reason).strip()]))
        if self._shutdown is None:
            reactor.stop()  # pylint: disable=no-member
