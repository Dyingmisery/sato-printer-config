# SPDX-License-Identifier: GPL-3.0-or-later
"""TCP port 9100 transport. One SBPL frame per connection."""

from __future__ import annotations

import socket

from sato_config.sbpl import SBPLError, network_mix_error


class TransportError(OSError):
    """The printer socket could not be used."""


def transact(host: str, port: int, payload: bytes, timeout: float, *, read: bool) -> bytes:
    """Send payload and, when asked, read until ETX or the timeout.

    An empty read is not an error. Status queries often get no answer when
    Bi-Com is not active. The caller decides how to describe that.
    """
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except socket.timeout as exc:
        raise TransportError(f"timed out connecting to {host}:{port}") from exc
    except OSError as exc:
        raise TransportError(f"could not connect to {host}:{port}: {exc}") from exc
    try:
        sock.settimeout(timeout)
        sock.sendall(payload)
        try:
            sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        if not read:
            return b""
        chunks: list[bytes] = []
        while True:
            try:
                data = sock.recv(4096)
            except socket.timeout:
                break
            if not data:
                break
            chunks.append(data)
            if b"\x03" in data:
                break
        return b"".join(chunks)
    except OSError as exc:
        raise TransportError(f"connection to {host}:{port} failed: {exc}") from exc
    finally:
        sock.close()


class Client:
    """Where commands go. Dry-run never opens a socket."""

    def __init__(self, host: str, port: int, model: str, timeout: float, dry_run: bool):
        self.host = host
        self.port = port
        self.model = model
        self.timeout = timeout
        self.dry_run = dry_run

    def send_frames(self, frames: list[bytes], *, read: bool = False) -> list[bytes]:
        for item in frames:
            mixed = network_mix_error(item)
            if mixed:
                raise SBPLError(mixed)
        if self.dry_run:
            return [b"" for _ in frames]
        return [
            transact(self.host, self.port, item, self.timeout, read=read) for item in frames
        ]

    def send_buffer(self, data: bytes, *, split: bool) -> list[bytes]:
        from sato_config.sbpl import split_frames

        frames: list[bytes] | None
        try:
            frames = split_frames(data)
        except SBPLError:
            frames = None
        if frames:
            for item in frames:
                mixed = network_mix_error(item)
                if mixed:
                    raise SBPLError(mixed)
        if split and frames is None:
            raise SBPLError("cannot split this file into ESC A ... ESC Z frames")
        if self.dry_run:
            return frames or [data]
        if split and frames is not None:
            return [
                transact(self.host, self.port, item, self.timeout, read=False) for item in frames
            ]
        return [transact(self.host, self.port, data, self.timeout, read=False)]
