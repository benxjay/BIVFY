"""Jalankan SEKALI untuk mengecilkan gambar kendaraan yang sudah terlanjur besar di Storage.

    python shrink_existing.py            # simulasi: hanya menampilkan ukuran sebelum/sesudah
    python shrink_existing.py --apply    # benar-benar mengganti gambar

Butuh Pillow (pip install Pillow) dan file .env yang sama dengan aplikasi.
Catatan: skrip ini mengunduh tiap gambar besar satu kali (egress sekali saja).
"""
import sys

import requests

from app import STORAGE_BUCKET, cache, get_client, shrink_image

APPLY = "--apply" in sys.argv
MIN_BYTES = 200 * 1024  # gambar di bawah ini dianggap sudah cukup kecil

db = get_client()
prefix = f"{db.url}/storage/v1/object/public/{STORAGE_BUCKET}/"
saved_total = 0

for v in db.select("vehicles", "id,name,image_url"):
    url = v.get("image_url") or ""
    if not url.startswith(prefix):
        print(f"- {v['name']}: lewati (bukan dari bucket {STORAGE_BUCKET})")
        continue
    data = requests.get(url, timeout=30).content
    if len(data) < MIN_BYTES:
        print(f"- {v['name']}: {len(data) // 1024} KB, sudah kecil")
        continue
    ext = url.rsplit(".", 1)[-1].lower()
    if ext not in ("png", "jpg", "jpeg", "webp"):
        print(f"- {v['name']}: lewati (format {ext})")
        continue
    small, new_ext, ctype = shrink_image(data, ext)
    print(f"- {v['name']}: {len(data) // 1024} KB -> {len(small) // 1024} KB")
    if not APPLY or len(small) >= len(data):
        continue
    import secrets

    new_path = f"{secrets.token_hex(12)}.{new_ext}"
    new_url = db.upload(STORAGE_BUCKET, new_path, small, ctype)
    db.update("vehicles", {"image_url": new_url}, eq={"id": v["id"]}, columns="id")
    # pesanan lama menyimpan salinan URL gambar; ikut diganti supaya tidak rusak
    db.update("orders", {"vehicle_image": new_url}, eq={"vehicle_image": url}, columns="id")
    db.remove(STORAGE_BUCKET, [url[len(prefix):]])
    saved_total += len(data) - len(small)

cache.clear()
print(f"\nHemat per unduhan penuh katalog: {saved_total // 1024} KB" if APPLY else "\n(Simulasi saja. Tambah --apply untuk menjalankan.)")
