"""Read Content-Length or chunked request bodies, including DR1's streamed RPCs."""
from __future__ import annotations

from email.message import Message
from typing import BinaryIO


def read_request_body(stream: BinaryIO, headers: Message, max_bytes: int = 32 * 1024 * 1024) -> bytes:
    transfer = headers.get_all("Transfer-Encoding", [])
    lengths = headers.get_all("Content-Length", [])
    if transfer and lengths:
        raise ValueError("Both Transfer-Encoding and Content-Length supplied")
    if len(lengths) > 1:
        raise ValueError("Duplicate Content-Length")

    def exact(size: int) -> bytes:
        result = bytearray()
        while len(result) < size:
            block = stream.read(size - len(result))
            if not block:
                raise ValueError("Truncated request body")
            result.extend(block)
        return bytes(result)

    def line() -> bytes:
        result = stream.readline(8193)
        if len(result) > 8192 or not result.endswith(b"\r\n"):
            raise ValueError("Invalid chunk framing line")
        return result[:-2]

    if not transfer:
        value = lengths[0].strip() if lengths else "0"
        if not value.isascii() or not value.isdecimal():
            raise ValueError("Invalid Content-Length")
        size = int(value)
        if size > max_bytes:
            raise ValueError("Request body too large")
        return exact(size)

    if len(transfer) != 1 or transfer[0].strip().lower() != "chunked":
        raise ValueError("Unsupported Transfer-Encoding")
    body = bytearray()
    for _ in range(100000):
        token = line().split(b";", 1)[0]
        if not token or any(c not in b"0123456789abcdefABCDEF" for c in token):
            raise ValueError("Invalid chunk size")
        size = int(token, 16)
        if len(body) + size > max_bytes:
            raise ValueError("Request body too large")
        if not size:
            # Consume bounded trailers; they do not override routing/auth headers.
            for _ in range(100):
                trailer = line()
                if not trailer:
                    return bytes(body)
                if b":" not in trailer:
                    raise ValueError("Malformed trailer")
            raise ValueError("Too many trailers")
        body.extend(exact(size))
        if exact(2) != b"\r\n":
            raise ValueError("Missing chunk terminator")
    raise ValueError("Too many chunks")
