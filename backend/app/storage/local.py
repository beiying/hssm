"""本地文件系统存储实现（开发/演示用；生产替换为 S3 兼容实现）。"""
from collections.abc import Buffer
from pathlib import Path

from app.core.config import get_settings
from app.storage.base import StorageError


class LocalFileStorage:
    def __init__(self, root: str | Path | None = None) -> None:
        self._root = Path(root if root is not None else get_settings().storage_local_root)

    def _resolve(self, key: str) -> Path:
        # 防路径穿越：key 必须落在 root 内
        target = (self._root / key).resolve()
        if not target.is_relative_to(self._root.resolve()):
            raise StorageError(f"非法存储键：{key}")
        return target

    def save(self, key: str, data: Buffer) -> None:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(bytes(data))

    def read(self, key: str) -> bytes:
        target = self._resolve(key)
        if not target.is_file():
            raise StorageError(f"对象不存在：{key}")
        return target.read_bytes()

    def size(self, key: str) -> int:
        target = self._resolve(key)
        if not target.is_file():
            raise StorageError(f"对象不存在：{key}")
        return target.stat().st_size

    def delete(self, key: str) -> None:
        """删除对象字节（不存在视为已清理，幂等）。"""
        target = self._resolve(key)
        if target.is_file():
            target.unlink()

    def root_path(self) -> Path:
        return self._root
