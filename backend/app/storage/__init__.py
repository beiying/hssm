from app.core.config import get_settings
from app.storage.local import LocalFileStorage


def get_storage() -> LocalFileStorage:
    backend = get_settings().storage_backend
    if backend != "local":
        raise NotImplementedError(f"存储后端 {backend} 尚未接入（当前仅 local）")
    return LocalFileStorage()
