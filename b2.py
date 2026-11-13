"""Penyimpanan foto di Backblaze B2 (lewat API S3-nya).

Method-nya sengaja sama dengan klien Supabase di supa.py (upload_private, signed_url, remove),
jadi app.py bisa memakai salah satunya tanpa mengubah alur. Aktif bila B2_ENDPOINT diisi di env.
"""

from __future__ import annotations

import os
import re


class B2Store:
    def __init__(self, endpoint: str, key_id: str, app_key: str, bucket: str):
        import boto3  # diimpor di sini supaya boto3 hanya dibutuhkan bila B2 dipakai
        from botocore.config import Config

        # Endpoint bentuknya https://s3.us-west-004.backblazeb2.com -> region "us-west-004"
        m = re.search(r"s3\.([a-z0-9-]+)\.backblazeb2\.com", endpoint)
        region = m.group(1) if m else "us-west-004"
        opts = {"signature_version": "s3v4", "retries": {"max_attempts": 3}}
        try:
            # boto3 >= 1.36 menambah header checksum yang belum didukung B2: matikan.
            cfg = Config(
                **opts,
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            )
        except TypeError:  # boto3 lama tidak mengenal opsi ini
            cfg = Config(**opts)
        self.bucket = bucket
        self.s3 = boto3.client(
            "s3",
            endpoint_url=endpoint,
            region_name=region,
            aws_access_key_id=key_id,
            aws_secret_access_key=app_key,
            config=cfg,
        )

        # B2 membalas "Expect: 100-continue" dengan cara yang membuat Python error
        # (BadStatusLine: Strict-Transport-Security ...). Header itu dibuang sebelum dikirim.
        self.s3.meta.events.register("before-send.s3", self._drop_expect)

    @staticmethod
    def _drop_expect(request, **kwargs):
        if "Expect" in request.headers:
            del request.headers["Expect"]

    @classmethod
    def from_env(cls) -> "B2Store":
        env = os.environ
        missing = [k for k in ("B2_ENDPOINT", "B2_KEY_ID", "B2_APP_KEY", "B2_BUCKET") if not env.get(k)]
        if missing:
            raise RuntimeError("Env B2 belum lengkap: " + ", ".join(missing))
        return cls(env["B2_ENDPOINT"].strip(), env["B2_KEY_ID"].strip(), env["B2_APP_KEY"].strip(), env["B2_BUCKET"].strip())

    # Parameter `bucket` ada supaya cocok dengan klien Supabase; B2 selalu memakai bucket dari env.
    def upload_private(self, bucket, path, content: bytes, content_type: str) -> str:
        self.s3.put_object(Bucket=self.bucket, Key=path, Body=content, ContentType=content_type)
        return path

    def signed_url(self, bucket, path, expires_in: int = 300) -> str:
        return self.s3.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": path}, ExpiresIn=expires_in
        )

    def remove(self, bucket, paths) -> None:
        """Hapus PERMANEN. B2 menyimpan semua versi file; delete biasa cuma menyembunyikan
        (storage tetap terpakai), jadi semua versi dan penanda-hapus ikut dihapus."""
        for key in paths:
            res = self.s3.list_object_versions(Bucket=self.bucket, Prefix=key)
            for v in res.get("Versions", []) + res.get("DeleteMarkers", []):
                if v["Key"] == key:
                    self.s3.delete_object(Bucket=self.bucket, Key=key, VersionId=v["VersionId"])
