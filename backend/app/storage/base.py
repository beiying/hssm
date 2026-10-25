"""对象存储抽象：G2 用本地目录实现，云（S3/OSS/COS）实现待凭据后接入。"""
from typing import Protocol
from collections.abc import Buffer
from pathlib import Path


class StorageError(Exception):
    """存储层错误（写入失败、键不存在等）。"""


class StorageBackend(Protocol):
    def save(self, key: str, data: Buffer) -> None: ...

    def read(self, key: str) -> bytes: ...

    def size(self, key: str) -> int: ...

    def delete(self, key: str) -> None: ...

    def root_path(self) -> Path: ...
