from io import BytesIO
from pathlib import Path
from typing import Literal

from app.core.config import APP_ROOT, EnvSettings


class StorageSettings(EnvSettings):
    document_storage: Literal["local", "minio"] = "local"
    document_root: Path = APP_ROOT / "data" / "policies"
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = ""
    minio_secret_key: str = ""
    minio_secure: bool = True
    minio_bucket: str = "policylens"


class LocalFiles:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def put(self, key, data):
        self.root.joinpath(key.hex).write_bytes(data)

    def get(self, key):
        return self.root.joinpath(key.hex).read_bytes()

    def remove(self, key):
        self.root.joinpath(key.hex).unlink(missing_ok=True)


class ObjectFiles:
    def __init__(self, cfg):
        from minio import Minio

        self.bucket = cfg.minio_bucket
        if not cfg.minio_access_key or not cfg.minio_secret_key:
            raise ValueError("MinIO credentials required")
        self.client = Minio(
            cfg.minio_endpoint,
            access_key=cfg.minio_access_key,
            secret_key=cfg.minio_secret_key,
            secure=cfg.minio_secure,
        )

    def put(self, key, data):
        self.client.put_object(
            self.bucket,
            key.hex,
            BytesIO(data),
            len(data),
            content_type="application/pdf",
        )

    def get(self, key):
        obj = self.client.get_object(self.bucket, key.hex)
        try:
            return obj.read()
        finally:
            obj.close()
            obj.release_conn()

    def remove(self, key):
        self.client.remove_object(self.bucket, key.hex)


def files():
    cfg = StorageSettings()
    return (
        LocalFiles(cfg.document_root)
        if cfg.document_storage == "local"
        else ObjectFiles(cfg)
    )
