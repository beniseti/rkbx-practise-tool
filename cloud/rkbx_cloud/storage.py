"""Almacenamiento de los archivos de cada sesión (audio, forma de onda, registro del mezclador).

- `LocalStorage`: una carpeta del servidor (desarrollo, pruebas o un servidor pequeño). Las
  subidas y descargas pasan por el propio servidor con URLs firmadas (HMAC) que caducan.
- `S3Storage`: cualquier almacenamiento compatible con S3 (Cloudflare R2 recomendado: no cobra
  la descarga). La app sube directamente al almacenamiento con URLs prefirmadas y el navegador
  escucha el audio desde ahí: el servidor no mueve los archivos grandes.
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from urllib.parse import quote, urlencode

from .security import check_sign, sign

log = logging.getLogger(__name__)

KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/_.-]{0,250}$")


def valid_key(key: str) -> bool:
    return bool(KEY_RE.match(key)) and ".." not in key and not key.endswith("/")


class Storage:
    def upload_target(self, key: str, content_type: str, size: int, ttl_s: int) -> dict:
        """Adónde y cómo debe subir el cliente el archivo: {url, method, headers}."""
        raise NotImplementedError

    def download_url(self, key: str, ttl_s: int, content_type: str | None = None,
                     filename: str | None = None) -> str:
        raise NotImplementedError

    def size(self, key: str) -> int | None:
        raise NotImplementedError

    def read(self, key: str, start: int = 0, end: int | None = None) -> bytes:
        """Bytes [start, end] (ambos incluidos; end=None hasta el final)."""
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError

    def delete_prefix(self, prefix: str) -> None:
        raise NotImplementedError


class LocalStorage(Storage):
    def __init__(self, root: str | Path, base_url: str, secret: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.base_url = base_url.rstrip("/")
        self.secret = secret

    def path(self, key: str) -> Path:
        if not valid_key(key):
            raise ValueError(f"clave no válida: {key!r}")
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("clave fuera del almacenamiento")
        return p

    # URLs firmadas que atiende app.py (/storage/…)
    def signed_query(self, method: str, key: str, ttl_s: int, extra: str = "") -> str:
        exp = str(int(time.time()) + ttl_s)
        return urlencode({"exp": exp, "x": extra, "sig": sign(self.secret, method, key, exp, extra)})

    def check(self, method: str, key: str, exp: str, extra: str, sig: str) -> bool:
        try:
            if int(exp) < time.time():
                return False
        except ValueError:
            return False
        return check_sign(self.secret, sig, method, key, exp, extra)

    def upload_target(self, key, content_type, size, ttl_s):
        q = self.signed_query("PUT", key, ttl_s, f"{size}:{content_type}")
        return {"url": f"{self.base_url}/storage/{quote(key)}?{q}", "method": "PUT",
                "headers": {"Content-Type": content_type}}

    def download_url(self, key, ttl_s, content_type=None, filename=None):
        q = self.signed_query("GET", key, ttl_s, f"{content_type or ''}:{filename or ''}")
        return f"{self.base_url}/storage/{quote(key)}?{q}"

    def size(self, key):
        p = self.path(key)
        return p.stat().st_size if p.is_file() else None

    def read(self, key, start=0, end=None):
        with self.path(key).open("rb") as f:
            f.seek(start)
            return f.read() if end is None else f.read(end - start + 1)

    def delete(self, key):
        try:
            self.path(key).unlink(missing_ok=True)
        except ValueError:
            pass

    def delete_prefix(self, prefix):
        import shutil
        p = (self.root / prefix).resolve()
        if self.root in p.parents and p.is_dir():
            shutil.rmtree(p, ignore_errors=True)


class S3Storage(Storage):
    def __init__(self, endpoint: str | None, bucket: str, region: str, access_key: str | None,
                 secret_key: str | None, client=None):
        if client is None:
            import boto3
            from botocore.config import Config
            # boto3 ≥ 1.36 añade a las URLs prefirmadas una suma CRC32 (del cuerpo vacío) que
            # Cloudflare R2 y otros S3 rechazan con 400 al subir el archivo de verdad: solo
            # cuando la operación la exige.
            try:
                cfg = Config(signature_version="s3v4", request_checksum_calculation="when_required",
                             response_checksum_validation="when_required")
            except TypeError:                       # botocore anterior: no añade la suma
                cfg = Config(signature_version="s3v4")
            client = boto3.client("s3", endpoint_url=endpoint, region_name=region,
                                  aws_access_key_id=access_key, aws_secret_access_key=secret_key,
                                  config=cfg)
        self.s3 = client
        self.bucket = bucket

    def upload_target(self, key, content_type, size, ttl_s):
        url = self.s3.generate_presigned_url(
            "put_object", Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=ttl_s)
        return {"url": url, "method": "PUT", "headers": {"Content-Type": content_type}}

    def download_url(self, key, ttl_s, content_type=None, filename=None):
        params = {"Bucket": self.bucket, "Key": key}
        if content_type:
            params["ResponseContentType"] = content_type
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return self.s3.generate_presigned_url("get_object", Params=params, ExpiresIn=ttl_s)

    def size(self, key):
        try:
            return int(self.s3.head_object(Bucket=self.bucket, Key=key)["ContentLength"])
        except Exception:  # noqa: BLE001  (404 u otro error: no está)
            return None

    def read(self, key, start=0, end=None):
        rng = f"bytes={start}-" + ("" if end is None else str(end))
        return self.s3.get_object(Bucket=self.bucket, Key=key, Range=rng)["Body"].read()

    def delete(self, key):
        try:
            self.s3.delete_object(Bucket=self.bucket, Key=key)
        except Exception:  # noqa: BLE001
            log.exception("No se pudo borrar %s", key)

    def delete_prefix(self, prefix):
        token = None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": prefix}
            if token:
                kw["ContinuationToken"] = token
            res = self.s3.list_objects_v2(**kw)
            keys = [{"Key": o["Key"]} for o in res.get("Contents", [])]
            if keys:
                self.s3.delete_objects(Bucket=self.bucket, Delete={"Objects": keys})
            if not res.get("IsTruncated"):
                break
            token = res.get("NextContinuationToken")


def make_storage(settings) -> Storage:
    if settings.storage == "s3":
        if not settings.s3_bucket:
            raise RuntimeError("STORAGE=s3 necesita S3_BUCKET (y S3_ENDPOINT para R2/MinIO)")
        return S3Storage(settings.s3_endpoint, settings.s3_bucket, settings.s3_region,
                         settings.s3_access_key, settings.s3_secret_key)
    return LocalStorage(settings.local_storage_dir, settings.base_url, settings.secret_key)
