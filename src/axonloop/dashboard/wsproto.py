"""Minimal RFC 6455 WebSocket helpers (standard library only): handshake, text frames, ping/pong, close.

Server frames are unmasked; client frames (used by tests and tools) must be masked.
"""
import base64, hashlib, os, struct

GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA
MAX_PAYLOAD = 1 << 20  # frames we accept from a client; the dashboard only receives tiny control messages


def accept_key(key):
    return base64.b64encode(hashlib.sha1((key.strip() + GUID).encode('ascii')).digest()).decode('ascii')


def new_key():
    return base64.b64encode(os.urandom(16)).decode('ascii')


def is_upgrade(headers):
    conn = [t.strip().lower() for t in headers.get('Connection', '').split(',')]
    return headers.get('Upgrade', '').lower() == 'websocket' and 'upgrade' in conn


def handshake_response(key):
    return ('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
            f'Sec-WebSocket-Accept: {accept_key(key)}\r\n\r\n').encode('ascii')


def encode_frame(opcode, payload=b'', mask=False, fin=True):
    if isinstance(payload, str):
        payload = payload.encode('utf-8')
    head = bytearray([(0x80 if fin else 0) | opcode])
    n = len(payload)
    bit = 0x80 if mask else 0
    if n < 126:
        head.append(bit | n)
    elif n < 1 << 16:
        head.append(bit | 126); head += struct.pack('!H', n)
    else:
        head.append(bit | 127); head += struct.pack('!Q', n)
    if mask:
        m = os.urandom(4)
        return bytes(head) + m + bytes(b ^ m[i % 4] for i, b in enumerate(payload))
    return bytes(head) + payload


def read_frame(recv_exact):
    """Read one frame via recv_exact(n) -> bytes (raises EOFError on close). Returns (opcode, payload, fin)."""
    b1, b2 = recv_exact(2)
    fin, opcode, masked, n = bool(b1 & 0x80), b1 & 0x0F, bool(b2 & 0x80), b2 & 0x7F
    if n == 126:
        n = struct.unpack('!H', recv_exact(2))[0]
    elif n == 127:
        n = struct.unpack('!Q', recv_exact(8))[0]
    if n > MAX_PAYLOAD:
        raise ValueError('frame too large')
    m = recv_exact(4) if masked else None
    data = recv_exact(n) if n else b''
    if m:
        data = bytes(b ^ m[i % 4] for i, b in enumerate(data))
    return opcode, data, fin


class Reader:
    """Incremental frame reader over a socket that may deliver partial frames (used with select())."""

    def __init__(self, sock):
        self.sock, self.buf, self.msg_op, self.parts = sock, b'', None, []

    def feed(self):
        """Receive available bytes; returns False when the peer closed."""
        chunk = self.sock.recv(65536)
        if not chunk:
            return False
        self.buf += chunk
        return True

    def frames(self):
        """Yield complete (opcode, payload) messages from the buffer; fragmented text is reassembled."""
        while True:
            snapshot = self.buf

            def take(n):
                if len(self.buf) < n:
                    raise _Short
                out, self.buf = self.buf[:n], self.buf[n:]
                return out
            try:
                op, data, fin = read_frame(take)
            except _Short:
                self.buf = snapshot
                return
            if op in (OP_PING, OP_PONG, OP_CLOSE):
                yield op, data
            elif op == OP_CONT:
                self.parts.append(data)
                if fin:
                    out, self.parts = (self.msg_op, b''.join(self.parts)), []
                    yield out
            elif fin:
                yield op, data
            else:
                self.msg_op, self.parts = op, [data]


class _Short(Exception):
    pass


def close_frame(code=1000, reason=''):
    return encode_frame(OP_CLOSE, struct.pack('!H', code) + reason.encode('utf-8')[:100])
