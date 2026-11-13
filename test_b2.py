"""Cek koneksi ke Backblaze B2 sebelum deploy. Jalankan lokal: python test_b2.py
Butuh: pip install boto3 python-dotenv requests, dan B2_* sudah diisi di .env
(file ini tidak perlu di-commit)."""

import requests
from dotenv import load_dotenv

load_dotenv()

from b2 import B2Store

store = B2Store.from_env()
key = "test/ping.txt"

print("1. Upload ...", end=" ")
store.upload_private("", key, b"halo backblaze", "text/plain")
print("OK")

print("2. Link sementara ...", end=" ")
url = store.signed_url("", key, 60)
res = requests.get(url, timeout=15)
assert res.status_code == 200 and res.content == b"halo backblaze", res.status_code
print("OK (isi file terbaca)")

print("3. Hapus permanen ...", end=" ")
store.remove("", [key])
assert requests.get(url, timeout=15).status_code == 404
print("OK")

print("\nBackblaze siap dipakai.")
