"""Klien Supabase tipis (REST) pengganti paket `supabase-py`.

Kenapa: paket `supabase` menarik banyak dependensi berat (httpx, pydantic,
websockets, realtime, dst.) yang memakan RAM puluhan MB per proses, padahal
aplikasi ini hanya butuh PostgREST (tabel), Storage (gambar) dan Auth (cek token).
Di sini cukup `requests` + satu koneksi yang dipakai ulang.
"""

from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter


class SupabaseError(Exception):
    def __init__(self, status: int, detail):
        super().__init__(f"Supabase {status}: {detail}")
        self.status = status
        self.detail = detail


def _val(v) -> str:
    return str(v).lower() if isinstance(v, bool) else str(v)


class Supabase:
    def __init__(self, url: str, secret_key: str, publishable_key: str = "", timeout: int = 10):
        self.url = url.rstrip("/")
        self.public_key = publishable_key or secret_key
        self.timeout = timeout
        self.http = requests.Session()
        self.http.mount("https://", HTTPAdapter(pool_connections=2, pool_maxsize=8))
        self.http.mount("http://", HTTPAdapter(pool_connections=2, pool_maxsize=8))
        self.http.headers["apikey"] = secret_key
        # Kunci lama (JWT "eyJ...") perlu juga dikirim sebagai Bearer; kunci baru "sb_secret_..." tidak.
        if secret_key.startswith("eyJ"):
            self.http.headers["Authorization"] = f"Bearer {secret_key}"

    # ---- dasar ---------------------------------------------------------- #

    def _request(self, method, path, *, params=None, json=None, data=None, headers=None):
        res = self.http.request(
            method, f"{self.url}{path}", params=params, json=json, data=data,
            headers=headers, timeout=self.timeout,
        )
        if res.status_code >= 400:
            try:
                detail = res.json()
            except ValueError:
                detail = res.text[:300]
            raise SupabaseError(res.status_code, detail)
        return res

    # ---- tabel (PostgREST) --------------------------------------------- #

    @staticmethod
    def _filters(eq):
        return {k: f"eq.{_val(v)}" for k, v in (eq or {}).items()}

    def select(self, table, columns="*", *, eq=None, order=None, limit=None):
        params = {"select": columns, **self._filters(eq)}
        if order:
            params["order"] = order
        if limit:
            params["limit"] = limit
        return self._request("GET", f"/rest/v1/{table}", params=params).json()

    def insert(self, table, row, *, columns="*", upsert_on=None):
        prefer = "return=representation"
        params = {"select": columns}
        if upsert_on:
            prefer += ",resolution=merge-duplicates"
            params["on_conflict"] = upsert_on
        return self._request(
            "POST", f"/rest/v1/{table}", params=params, json=row, headers={"Prefer": prefer}
        ).json()

    def update(self, table, data, *, eq, columns="*"):
        params = {"select": columns, **self._filters(eq)}
        return self._request(
            "PATCH", f"/rest/v1/{table}", params=params, json=data,
            headers={"Prefer": "return=representation"},
        ).json()

    def delete(self, table, *, eq):
        self._request("DELETE", f"/rest/v1/{table}", params=self._filters(eq))

    # ---- storage -------------------------------------------------------- #

    def upload(self, bucket, path, content: bytes, content_type: str) -> str:
        self._request(
            "POST", f"/storage/v1/object/{bucket}/{path}", data=content,
            # Nama file acak & tidak pernah ditimpa, jadi aman di-cache browser/CDN 1 tahun.
            # Tanpa ini setiap kunjungan mengunduh ulang gambar dari Storage (egress).
            headers={
                "Content-Type": content_type,
                "x-upsert": "false",
                "cache-control": "max-age=31536000",
            },
        )
        return f"{self.url}/storage/v1/object/public/{bucket}/{path}"

    def upload_private(self, bucket, path, content: bytes, content_type: str) -> str:
        """Unggah ke bucket PRIVATE. Mengembalikan path-nya (bukan URL); lihat signed_url()."""
        self._request(
            "POST", f"/storage/v1/object/{bucket}/{path}", data=content,
            headers={"Content-Type": content_type, "x-upsert": "false"},
        )
        return path

    def signed_url(self, bucket, path, expires_in: int = 300) -> str:
        """Link sementara (default 5 menit) untuk melihat file di bucket private."""
        res = self._request(
            "POST", f"/storage/v1/object/sign/{bucket}/{path}", json={"expiresIn": expires_in}
        )
        signed = res.json()["signedURL"]
        if signed.startswith("http"):
            return signed
        if not signed.startswith("/storage/v1"):
            signed = f"/storage/v1{signed}"
        return f"{self.url}{signed}"

    def remove(self, bucket, paths) -> None:
        """Hapus satu atau beberapa file dari Storage."""
        self._request("DELETE", f"/storage/v1/object/{bucket}", json={"prefixes": list(paths)})

    # ---- auth ----------------------------------------------------------- #

    def auth_user(self, access_token: str):
        """Verifikasi token login Google ke Supabase Auth. None bila tidak valid."""
        res = self.http.get(
            f"{self.url}/auth/v1/user",
            headers={"apikey": self.public_key, "Authorization": f"Bearer {access_token}"},
            timeout=self.timeout,
        )
        if res.status_code in (401, 403):
            return None
        if res.status_code >= 400:
            raise SupabaseError(res.status_code, res.text[:300])
        return res.json()
