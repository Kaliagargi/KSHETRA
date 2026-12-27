"""Private file storage. Files are only ever read through the API, never by a public link."""
from pathlib import Path

from .config import settings


class LocalStore:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("bad storage key")
        return path

    def put(self, key: str, data: bytes):
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        part.write_bytes(data)
        part.replace(path)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str):
        self._path(key).unlink(missing_ok=True)


class S3Store:
    def __init__(self, bucket: str, endpoint: str):
        import boto3
        self.bucket, self.s3 = bucket, boto3.client("s3", endpoint_url=endpoint or None)

    def put(self, key: str, data: bytes):
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data)

    def get(self, key: str) -> bytes:
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key: str):
        self.s3.delete_object(Bucket=self.bucket, Key=key)


store = S3Store(settings.s3_bucket, settings.s3_endpoint) if settings.storage == "s3" else LocalStore(
    settings.media_dir)
