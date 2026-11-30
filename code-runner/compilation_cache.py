"""Keep completed compiler output in memory, scoped to one interview turn."""

from collections import OrderedDict
from base64 import b64decode, b64encode
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
from stat import S_IMODE, S_ISREG
from threading import Lock
from time import monotonic

CACHE_TTL_SECONDS = 300
MAX_CACHE_BYTES = 64 * 1024 * 1024
MAX_ARTIFACT_BYTES = 8 * 1024 * 1024
MAX_CACHE_ENTRIES = 128
MAX_ARTIFACT_FILES = 128

CacheKey = tuple[str, str, bytes]


def cache_key(scope: str, language: str, code: str) -> CacheKey:
    return scope, language, sha256(code.encode("utf-8")).digest()


@dataclass(frozen=True)
class ArtifactFile:
    name: Path
    content: bytes
    mode: int


@dataclass(frozen=True)
class Artifact:
    files: tuple[ArtifactFile, ...]
    size: int
    expires_at: float


def _capture(directory: Path) -> Artifact | None:
    files: list[ArtifactFile] = []
    size = 0
    for path in directory.rglob("*"):
        if path.is_symlink():
            return None
        stat = path.stat()
        if not S_ISREG(stat.st_mode):
            continue
        if len(files) >= MAX_ARTIFACT_FILES or size + stat.st_size > MAX_ARTIFACT_BYTES:
            return None
        with path.open("rb") as stream:
            content = stream.read(MAX_ARTIFACT_BYTES - size + 1)
        size += len(content)
        if size > MAX_ARTIFACT_BYTES:
            return None
        files.append(ArtifactFile(path.relative_to(directory), content, S_IMODE(stat.st_mode)))
    return Artifact(tuple(files), size, monotonic() + CACHE_TTL_SECONDS) if files else None


class CompilationCache:
    def __init__(self) -> None:
        self._entries: OrderedDict[CacheKey, Artifact] = OrderedDict()
        self._bytes = 0
        self._lock = Lock()

    def get(self, key: CacheKey) -> Artifact | None:
        with self._lock:
            self._expire()
            entry = self._entries.get(key)
            if entry is not None:
                self._entries.move_to_end(key)
            return entry

    def restore(self, key: CacheKey, directory: Path) -> bool:
        entry = self.get(key)
        if entry is None:
            return False
        for file in entry.files:
            path = directory / file.name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(file.content)
            path.chmod(file.mode)
        return True

    def remember(self, key: CacheKey, directory: Path) -> None:
        entry = _capture(directory)
        if entry is not None:
            self.put(key, entry)

    def put(self, key: CacheKey, entry: Artifact) -> None:
        if entry.size > MAX_CACHE_BYTES:
            return
        with self._lock:
            self._expire()
            if key in self._entries:
                self._remove(key)
            while (self._bytes + entry.size > MAX_CACHE_BYTES or len(self._entries) >= MAX_CACHE_ENTRIES):
                self._remove(next(iter(self._entries)))
            self._entries[key] = entry
            self._bytes += entry.size

    def _expire(self) -> None:
        now = monotonic()
        for key, entry in tuple(self._entries.items()):
            if entry.expires_at <= now:
                self._remove(key)

    def _remove(self, key: CacheKey) -> None:
        self._bytes -= self._entries.pop(key).size


def pack_artifact(entry: Artifact | None) -> list[dict]:
    if entry is None:
        return []
    return [{"path": file.name.as_posix(), "mode": file.mode, "data": b64encode(file.content).decode("ascii")}
            for file in entry.files]


def unpack_artifact(records: list[dict]) -> Artifact | None:
    if not records:
        return None
    if len(records) > MAX_ARTIFACT_FILES:
        raise ValueError("Too many sandbox build files")
    files: list[ArtifactFile] = []
    seen: set[str] = set()
    size = 0
    for record in records:
        name = record["path"]
        path = PurePosixPath(name)
        if (not path.parts or path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name
                or "\x00" in name or name in seen or name != path.as_posix()):
            raise ValueError("Invalid sandbox build file path")
        seen.add(name)
        content = b64decode(record["data"], validate=True)
        size += len(content)
        if size > MAX_ARTIFACT_BYTES:
            raise ValueError("Sandbox build files exceed cache limit")
        files.append(ArtifactFile(Path(name), content, int(record["mode"]) & 0o777))
    return Artifact(tuple(files), size, monotonic() + CACHE_TTL_SECONDS)
