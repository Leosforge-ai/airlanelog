"""One-pass access to byte-split readsb tar archives."""

import gzip
import hashlib
import io
import re
import tarfile
import zlib
from collections import Counter
from pathlib import Path, PurePosixPath
from urllib.request import urlopen

import msgspec

from .traces import decode

BLOCK = 1024 * 1024
MAX_TRACE = 32 * BLOCK


def chunks(parts, info=None):
    """Yield the bytes of every part. ``info`` collects name, size and SHA-256 of each part."""
    for part in parts:
        with (
            part.open("rb") if isinstance(part, Path) else urlopen(part, timeout=90)
        ) as f:
            expected = None
            if not isinstance(part, Path):
                if f.status != 200:
                    raise OSError("incomplete HTTP response")
                expected = f.headers.get("Content-Length")
            size = 0
            digest = hashlib.sha256()
            while block := f.read(BLOCK):
                size += len(block)
                digest.update(block)
                yield block
            if not size or (expected is not None and size != int(expected)):
                raise OSError("empty or incomplete archive part")
            if info is not None:
                name = part.name if isinstance(part, Path) else PurePosixPath(str(part)).name
                info.append({"name": name, "size": size, "sha256": digest.hexdigest()})


class DayStream(io.RawIOBase):
    """Hash every byte exactly once, including padding following the tar EOF."""

    def __init__(self, parts):
        self.assets = []
        self.folders = set()
        self.blocks = chunks(parts, self.assets)
        self.pending = memoryview(b"")
        self.digest = hashlib.sha256()
        self.size = 0
        self.trace_count = 0

    def readable(self):
        return True

    def readinto(self, buffer):
        if not self.pending:
            self.pending = memoryview(next(self.blocks, b""))
            self.digest.update(self.pending)
            self.size += len(self.pending)
        n = min(len(buffer), len(self.pending))
        buffer[:n] = self.pending[:n]
        self.pending = self.pending[n:]
        return n

    def close(self):
        self.blocks.close()
        super().close()


def batches(stream, drops: Counter):
    """One compressed JSON document per trace. Archive/transport errors are fatal."""
    batch = []
    count = 0
    with tarfile.open(fileobj=stream, mode="r|", bufsize=BLOCK) as tar:
        for member in tar:
            tar.members.clear()  # Python 3.12 otherwise caches every member name.
            path = PurePosixPath(member.name)
            if (
                not member.isfile()
                or "heatmap" in path.parts
                or not re.fullmatch(r"trace_[^/]+\.json(?:\.gz)?", path.name)
            ):
                continue
            stream.trace_count += 1
            if len(path.parts) >= 2 and re.fullmatch(r"[0-9a-f]{2}", path.parts[-2]):
                stream.folders.add(path.parts[-2])
            with tar.extractfile(member) as raw:
                try:
                    with gzip.GzipFile(fileobj=raw) as gz:
                        payload = gz.read(MAX_TRACE + 1)
                except (gzip.BadGzipFile, EOFError, zlib.error):
                    drops["corrupt_gzip"] += 1
                    continue
            if len(payload) > MAX_TRACE:
                drops["oversize"] += 1
                continue
            try:
                trace = decode(payload)
            except msgspec.DecodeError:
                drops["corrupt_json"] += 1
                continue
            if not trace.trace:
                drops["empty"] += 1
                continue
            batch.append(trace)
            count += len(trace.trace)
            if count >= 100_000 or len(batch) >= 512:
                yield batch
                batch = []
                count = 0
        # tarfile stops at the first end block and can silently accept EOF.
        # Drain its read-ahead buffer too, rejecting truncated or trailing data.
        if tar.fileobj.read(512) != bytes(512):
            raise tarfile.ReadError("missing tar end marker")
        while padding := tar.fileobj.read(BLOCK):
            if padding.strip(b"\0"):
                raise tarfile.ReadError("unexpected data after end marker")
    if batch:
        yield batch
