"""ClamAV INSTREAM scanner over a private Unix socket."""

import socket
import struct


class ClamAVScanner:
    def __init__(self, socket_path: str) -> None:
        self.socket_path = socket_path

    def __call__(self, content: bytes) -> bool:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(60)
            connection.connect(self.socket_path)
            connection.sendall(b"zINSTREAM\0")
            for offset in range(0, len(content), 1024 * 1024):
                chunk = content[offset : offset + 1024 * 1024]
                connection.sendall(struct.pack(">I", len(chunk)) + chunk)
            connection.sendall(struct.pack(">I", 0))
            reply = bytearray()
            while b"\0" not in reply and len(reply) < 4096:
                chunk = connection.recv(4096 - len(reply))
                if not chunk:
                    break
                reply.extend(chunk)
        result = bytes(reply).rstrip(b"\0")
        if result == b"stream: OK":
            return True
        if result.startswith(b"stream: ") and result.endswith(b" FOUND"):
            return False
        raise RuntimeError("Scanner returned an invalid response.")
