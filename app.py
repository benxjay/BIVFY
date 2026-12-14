"""Amarpal Rent - aplikasi sewa motor & mobil (Flask + Supabase).

Jalankan:  python app.py   lalu buka http://127.0.0.1:5000
Pengaturan Supabase ada di file .env (lihat .env.example dan README.md).
"""

from __future__ import annotations

import hmac
import io
import logging
import os
import re
import secrets
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlencode

from dotenv import load_dotenv
from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, session
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import safe_join

from admin_panel import register_admin
from supa import Supabase, SupabaseError

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

log = logging.getLogger("amarpal")

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip()
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", "").strip()
# Opsional: kunci publishable, dipakai hanya untuk memverifikasi token login Google.
SUPABASE_PUBLISHABLE_KEY = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
# Opsional: alamat publik situs (mis. https://amarpal.example.com). Kosong = ikut alamat request.
SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")
STORAGE_BUCKET = os.environ.get("SUPABASE_BUCKET", "vehicle-images")
# Bucket PRIVATE untuk foto verifikasi wajah (dibuat lewat supabase_update_v3_selfie.sql).
SELFIE_BUCKET = os.environ.get("SUPABASE_SELFIE_BUCKET", "selfie")

# Akun admin. Ganti lewat file .env.
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@amarpal.id")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "demo123")

IMAGE_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}

MAX_IMAGE_SIDE = 1200  # foto kendaraan diperkecil ke sisi terpanjang segini (px) sebelum disimpan
MAX_SELFIE_BYTES = 2 * 1024 * 1024  # browser sudah mengompres ke ~150 KB; ini hanya batas pengaman
# Foto selfie dihapus dari Storage saat pesanan berstatus ini (hemat kuota & data pribadi tidak menumpuk).
PURGE_SELFIE_ON = ("selesai", "dibatalkan")
SELFIE_PATH_RE = re.compile(r"[0-9a-f\-]{36}/[0-9a-f]{24}\.(?:jpg|png|webp)")

ICONS = {
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
    "x": '<path d="m6 6 12 12M18 6 6 18"/>',
    "moon": '<path d="M20 15.5A8.5 8.5 0 0 1 8.5 4 8.5 8.5 0 1 0 20 15.5Z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.42-1.42M17.66 6.34l1.41-1.41"/>',
    "arrow": '<path d="M5 12h14M14 7l5 5-5 5"/>',
    "users": '<circle cx="9" cy="8" r="3"/><path d="M3 19c0-3 2.7-5 6-5s6 2 6 5M16 6.5a3 3 0 0 1 0 5.8M17 15c2.3.3 4 1.7 4 4"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9 7 7M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1 7 17M17 7l2.1-2.1"/>',
    "fuel": '<path d="M5 21V4a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v17M3 21h15M8 6h5v4H8zM16 7h2l2 3v7a2 2 0 0 1-4 0"/>',
    "filter": '<path d="M4 5h16M7 12h10M10 19h4"/>',
    "chevron": '<path d="m8 10 4 4 4-4"/>',
    "back": '<path d="m15 18-6-6 6-6"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
    "home": '<path d="m3 11 9-8 9 8"/><path d="M5 10v11h14V10M9 21v-7h6v7"/>',
    "bike": '<circle cx="6" cy="17" r="3"/><circle cx="18" cy="17" r="3"/><path d="m6 17 4-8h4l4 8M9 12h7M12 9l-2-3h-2"/>',
    "car": '<path d="m3 14 2-6h14l2 6v5H3zM5 14h14"/><circle cx="7" cy="18" r="1.5"/><circle cx="17" cy="18" r="1.5"/>',
    "chat": '<path d="M21 11.5a8.5 8.5 0 0 1-12.5 7.5L3 21l2-5.5A8.5 8.5 0 1 1 21 11.5Z"/><path d="M8 12h.01M12 12h.01M16 12h.01"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "alert": '<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
}

TERMS = [
    "Penyewa berusia minimal 18 tahun dan membawa KTP serta SIM yang masih berlaku (SIM C untuk motor, SIM A untuk mobil) saat pengambilan unit.",
    "Data yang diisi harus benar. Unit tidak diserahkan jika identitas tidak cocok dengan data pesanan.",
    "Masa sewa dihitung per hari penuh, sejak jam pengambilan unit. Keterlambatan pengembalian dihitung sebagai tambahan hari sewa.",
    "Unit diserahkan dalam kondisi baik dan harus dikembalikan dalam kondisi yang sama. Penyewa menanggung kerusakan, kehilangan, dan denda tilang selama masa sewa.",
    "Unit tidak boleh disewakan kembali, dipakai untuk balapan, atau dipakai untuk kegiatan melanggar hukum.",
    "Bahan bakar menjadi tanggungan penyewa. Unit dikembalikan dengan jumlah bahan bakar yang sama seperti saat diambil.",
    "Pembatalan dan perubahan jadwal disampaikan lewat Customer Support sebelum tanggal mulai sewa.",
]

VEHICLE_FIELDS = (
    "id,name,type,price_per_day,description,image_url,is_available,"
    "category,transmission,capacity,fuel,recommended"
)
REVIEW_FIELDS = "id,customer_name,vehicle_id,rating,comment,status,created_at"
REVIEW_STATUSES = ("pending", "approved", "rejected")

PROFILE_FIELDS = "id,email,full_name,avatar_url,phone"
ORDER_FIELDS = (
    "id,vehicle_id,vehicle_name,vehicle_type,vehicle_image,price_per_day,days,service_fee,"
    "total,start_date,end_date,status,payment_method,renter_name,renter_phone,renter_email,"
    "paid_at,created_at"
)
ORDER_STATUSES = ("menunggu", "siap", "selesai", "dibatalkan")
PAYMENT_METHODS = ("Transfer bank", "QRIS", "Bayar di lokasi")
SERVICE_FEE = 15000  # harus sama dengan SERVICE_FEE di app.js (server yang menentukan total)
MAX_DAYS = 30
MAX_ADVANCE_DAYS = 60  # tanggal mulai sewa maksimal sekian hari dari hari ini (sama dengan app.js)
MAX_OPEN_ORDERS = 5  # batas pesanan "menunggu" per akun (cegah spam)
WIB = timezone(timedelta(hours=7))  # Indonesia (Jawa) tidak memakai DST
PHONE_RE = re.compile(r"\+?[0-9][0-9\s\-]{7,18}")
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


# --------------------------------------------------------------------------- #
# Koneksi Supabase + cache kecil
# --------------------------------------------------------------------------- #

_client: Supabase | None = None
_client_lock = threading.Lock()


def get_client() -> Supabase:
    """Buat koneksi ke Supabase sekali saja, lalu pakai ulang."""
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
                    raise RuntimeError(
                        "SUPABASE_URL dan SUPABASE_SECRET_KEY belum diisi. "
                        "Salin .env.example menjadi .env lalu isi nilainya (lihat README.md)."
                    )
                _client = Supabase(SUPABASE_URL, SUPABASE_SECRET_KEY, SUPABASE_PUBLISHABLE_KEY)
    return _client


class TTLCache:
    """Cache kecil di memori: katalog & ulasan publik jarang berubah tapi sering dibuka.
    Dikosongkan otomatis setiap ada perubahan data, jadi admin langsung melihat hasilnya.

    get_or_load() memastikan hanya SATU thread yang query ke Supabase saat cache kosong;
    thread lain menunggu hasilnya (tanpa ini, 10 pengunjung bersamaan = 10 query sama)."""

    def __init__(self, ttl: float):
        self.ttl = ttl
        self._data: dict = {}
        self._lock = threading.Lock()
        self._key_locks: dict = {}
        self._gen = 0  # naik tiap clear(): hasil query lama tidak boleh menimpa cache baru

    def get(self, key):
        with self._lock:
            hit = self._data.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]
            self._data.pop(key, None)
            return None

    def set(self, key, value):
        with self._lock:
            self._data[key] = (time.monotonic() + self.ttl, value)
        return value

    def get_or_load(self, key, loader):
        value = self.get(key)
        if value is not None:
            return value
        with self._lock:
            key_lock = self._key_locks.setdefault(key, threading.Lock())
        with key_lock:
            value = self.get(key)  # thread lain mungkin sudah mengisi saat kita menunggu
            if value is not None:
                return value
            gen = self._gen
            value = loader()
            with self._lock:
                if gen == self._gen:  # tidak ada perubahan data selama query berjalan
                    self._data[key] = (time.monotonic() + self.ttl, value)
            return value

    def clear(self):
        with self._lock:
            self._data.clear()
            self._gen += 1


class RateLimiter:
    """Batas sederhana per kunci (mis. IP): maksimal `limit` kejadian per `window` detik."""

    def __init__(self, limit: int, window: float):
        self.limit = limit
        self.window = window
        self._hits: dict = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 5000:  # bersihkan kunci lama supaya memori tidak membengkak
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > now - self.window}
            recent = [t for t in self._hits.get(key, []) if t > now - self.window]
            if len(recent) >= self.limit:
                self._hits[key] = recent
                return False
            recent.append(now)
            self._hits[key] = recent
            return True


# TTL panjang aman karena cache dikosongkan setiap admin mengubah data.
# (Bila dijalankan dengan beberapa worker gunicorn, tiap worker punya cache sendiri:
#  turunkan CACHE_TTL di .env, mis. 60.)
cache = TTLCache(ttl=float(os.environ.get("CACHE_TTL", "120")))
# Header untuk data publik: browser memakai ulang 30 dtk, CDN (mis. Vercel) 30 dtk lalu
# menyajikan data lama sambil memperbarui di belakang layar. Dipasang langsung di route
# (tanpa menyentuh session) supaya tidak ada "Vary: Cookie" yang membuat CDN menyimpan
# salinan terpisah per pengunjung. Panel admin sebaiknya memanggil API dengan ?_=<timestamp>.
PUBLIC_CACHE = "public, max-age=30, s-maxage=30, stale-while-revalidate=120"
review_limiter = RateLimiter(limit=5, window=600)  # 5 ulasan / 10 menit / IP
selfie_limiter = RateLimiter(limit=10, window=600)  # 10 unggahan selfie / 10 menit / akun


def cached_vehicles() -> list:
    """Daftar kendaraan dari cache (1 query per TTL, dipakai bersama oleh semua endpoint)."""
    return cache.get_or_load(
        "vehicles", lambda: get_client().select("vehicles", VEHICLE_FIELDS, order="pos.asc")
    )


def next_front_pos(table_name: str) -> int:
    """Posisi baru supaya data terbaru tampil paling depan (seperti versi React)."""
    rows = get_client().select(table_name, "pos", order="pos.asc", limit=1)
    return (rows[0]["pos"] if rows else 1) - 1


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def today_wib() -> date:
    return datetime.now(WIB).date()


def safe_next(value) -> str:
    """Hanya izinkan alamat di situs ini (cegah open redirect)."""
    if isinstance(value, str) and value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value[:200]
    return "/"


_selfie_store = None


def get_selfie_store():
    """Tempat menyimpan foto selfie: Backblaze B2 bila B2_ENDPOINT diisi, selain itu Supabase Storage."""
    global _selfie_store
    if _selfie_store is None:
        if os.environ.get("B2_ENDPOINT"):
            from b2 import B2Store

            _selfie_store = B2Store.from_env()
        else:
            _selfie_store = get_client()
    return _selfie_store


def sniff_image(data: bytes) -> str | None:
    """Kenali jenis gambar dari isi file (bukan dari nama/Content-Type yang bisa dipalsukan)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def shrink_image(data: bytes, ext: str) -> tuple[bytes, str, str]:
    """Perkecil foto kendaraan sebelum masuk Storage: sisi terpanjang 1200 px, WEBP kualitas 80.
    Foto 3-5 MB biasanya jadi 50-150 KB. Inilah penghemat egress terbesar: tiap pengunjung
    mengunduh gambar ini. GIF dilewati; bila Pillow belum terpasang / gagal, file asli dipakai.
    Mengembalikan (isi, ekstensi, content_type)."""
    original = (data, ext, IMAGE_TYPES[ext])
    if ext == "gif":
        return original
    try:
        from PIL import Image, ImageOps
    except ImportError:
        log.warning("Pillow belum terpasang (pip install Pillow): gambar diunggah tanpa dikompres.")
        return original
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        img = ImageOps.exif_transpose(img)  # hormati rotasi dari kamera HP
        img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
        out = io.BytesIO()
        img.save(out, "WEBP", quality=80, method=4)
        small = out.getvalue()
        if len(small) >= len(data) and ext == "webp":
            return original  # sudah lebih kecil dari hasil kompres
        return small, "webp", "image/webp"
    except Exception:
        log.warning("Gagal mengompres gambar, pakai file asli", exc_info=True)
        return original


def purge_selfie(order_id: str) -> None:
    """Hapus foto verifikasi pesanan dari Storage lalu kosongkan kolomnya.
    Tidak fatal bila gagal: status pesanan sudah tersimpan, kegagalan hanya dicatat di log."""
    try:
        db = get_client()
        rows = db.select("orders", "selfie_path", eq={"id": order_id}, limit=1)
        path = rows[0]["selfie_path"] if rows else ""
        if path:
            get_selfie_store().remove(SELFIE_BUCKET, [path])
            db.update("orders", {"selfie_path": ""}, eq={"id": order_id}, columns="id")
    except Exception:
        log.warning("Gagal menghapus foto verifikasi pesanan %s", order_id, exc_info=True)


# --------------------------------------------------------------------------- #
# Validasi
# --------------------------------------------------------------------------- #

class ValidationError(Exception):
    pass


def _text(data: dict, key: str, *, max_len: int, required: bool = True) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ValidationError(f"Kolom '{key}' harus berupa teks.")
    value = value.strip()
    if required and not value:
        raise ValidationError(f"Kolom '{key}' wajib diisi.")
    if len(value) > max_len:
        raise ValidationError(f"Kolom '{key}' maksimal {max_len} karakter.")
    return value


def _int(data: dict, key: str, *, lo: int, hi: int) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"Kolom '{key}' harus berupa bilangan bulat.")
    if not lo <= value <= hi:
        raise ValidationError(f"Kolom '{key}' harus antara {lo} dan {hi}.")
    return value


def parse_vehicle(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValidationError("Data tidak valid.")
    vtype = data.get("type")
    if vtype not in ("motor", "mobil"):
        raise ValidationError("Jenis kendaraan harus 'motor' atau 'mobil'.")
    return {
        "name": _text(data, "name", max_len=80),
        "type": vtype,
        "price_per_day": _int(data, "price_per_day", lo=0, hi=100_000_000),
        "description": _text(data, "description", max_len=500, required=False),
        "image_url": _text(data, "image_url", max_len=2048, required=False),
        "is_available": bool(data.get("is_available", True)),
        "category": _text(data, "category", max_len=40, required=False),
        "transmission": _text(data, "transmission", max_len=40, required=False),
        "capacity": _text(data, "capacity", max_len=40, required=False),
        "fuel": _text(data, "fuel", max_len=40, required=False),
        "recommended": bool(data.get("recommended", False)),
    }


def parse_review(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValidationError("Data tidak valid.")
    comment = _text(data, "comment", max_len=300)
    if len(comment) < 10:
        raise ValidationError("Komentar minimal 10 karakter.")
    vehicle_id = data.get("vehicle_id") or None
    if vehicle_id is not None:
        if not isinstance(vehicle_id, str) or not any(v["id"] == vehicle_id for v in cached_vehicles()):
            raise ValidationError("Kendaraan tidak ditemukan.")
    return {
        "customer_name": _text(data, "customer_name", max_len=60),
        "vehicle_id": vehicle_id,
        "rating": _int(data, "rating", lo=1, hi=5),
        "comment": comment,
    }


def review_out(row: dict) -> dict:
    """Format ulasan untuk browser (tanpa vehicle_id bila kosong)."""
    out = dict(row)
    if out.get("vehicle_id") is None:
        out.pop("vehicle_id", None)
    return out


def parse_order(data: dict) -> dict:
    """Validasi data pesanan dari browser. Harga & total TIDAK diambil dari browser."""
    if not isinstance(data, dict):
        raise ValidationError("Data tidak valid.")
    vehicle_id = data.get("vehicle_id")
    if not isinstance(vehicle_id, str) or not vehicle_id or len(vehicle_id) > 64:
        raise ValidationError("Kendaraan tidak valid.")
    days = data.get("days")
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MAX_DAYS:
        raise ValidationError(f"Lama sewa harus 1 sampai {MAX_DAYS} hari.")
    today = today_wib()
    start_raw = data.get("start_date") or today.isoformat()
    try:
        start = date.fromisoformat(str(start_raw))
    except ValueError:
        raise ValidationError("Tanggal mulai tidak valid.")
    if not today <= start <= today + timedelta(days=MAX_ADVANCE_DAYS):
        raise ValidationError(f"Tanggal mulai harus antara hari ini dan {MAX_ADVANCE_DAYS} hari ke depan.")
    payment = data.get("payment_method")
    if payment not in PAYMENT_METHODS:
        raise ValidationError("Metode pembayaran tidak valid.")
    name = str(data.get("renter_name") or "").strip()
    phone = str(data.get("renter_phone") or "").strip()
    email = str(data.get("renter_email") or "").strip()
    if not name or len(name) > 100:
        raise ValidationError("Nama lengkap wajib diisi (maksimal 100 karakter).")
    if not PHONE_RE.fullmatch(phone):
        raise ValidationError("Nomor WhatsApp tidak valid. Contoh: 081234567890.")
    if len(email) > 254 or not EMAIL_RE.fullmatch(email):
        raise ValidationError("Email tidak valid.")
    return {
        "vehicle_id": vehicle_id,
        "days": days,
        "start": start,
        "payment_method": payment,
        "renter_name": name,
        "renter_phone": phone,
        "renter_email": email,
    }


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #

def create_app() -> Flask:
    app = Flask(__name__, static_folder=None)  # file statis ditangani route `static` di bawah
    secret = os.environ.get("SECRET_KEY")
    if not secret:
        log.warning(
            "SECRET_KEY belum diisi di .env: semua orang akan ter-logout setiap server restart. "
            "Isi dengan teks acak panjang (lihat .env.example)."
        )
    app.config.update(
        SECRET_KEY=secret or secrets.token_hex(32),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",  # set 1 bila pakai HTTPS
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,  # batas unggahan gambar 5 MB
        JSON_AS_ASCII=False,
    )
    if os.environ.get("TRUST_PROXY") == "1":  # di belakang Nginx / Render / Railway dsb.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    def error(message: str, status: int):
        return jsonify({"error": message}), status

    def admin_required(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not session.get("admin"):
                return error("Perlu login admin.", 401)
            return view(*args, **kwargs)

        return wrapper

    def login_required(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not session.get("uid"):
                return error("Silakan masuk dulu.", 401)
            return view(*args, **kwargs)

        return wrapper

    def current_user():
        if not session.get("uid"):
            return None
        return {
            "id": session["uid"],
            "email": session.get("email", ""),
            "name": session.get("name", ""),
            "avatar": session.get("avatar", ""),
            "phone": session.get("phone", ""),
        }

    @app.errorhandler(ValidationError)
    def handle_validation(exc):
        return error(str(exc), 400)

    @app.errorhandler(413)
    def handle_too_large(_exc):
        return error("Ukuran file maksimal 5 MB.", 413)

    @app.errorhandler(Exception)
    def handle_unexpected(exc):
        """Kesalahan dari Supabase / jaringan: catat di terminal, kirim pesan umum ke browser."""
        if isinstance(exc, HTTPException):
            return exc
        log.exception("Kesalahan tak terduga")
        if request.path.startswith("/api/"):
            return error("Terjadi kendala pada server. Coba lagi nanti.", 500)
        raise exc

    @app.after_request
    def no_store_private(resp):
        # Data akun & pesanan bersifat pribadi: jangan disimpan cache browser / proxy.
        if request.path.startswith(("/api/me", "/api/orders", "/api/auth", "/api/admin")):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---- File statis (CSS / JS) -------------------------------------------- #

    # Di Vercel file statis dilayani CDN dari public/; lokal tetap jalan dari salah satu folder.
    static_root = BASE_DIR / "public" / "static"
    if not static_root.is_dir():
        static_root = BASE_DIR / "static"

    @app.get("/static/<path:filename>", endpoint="static")
    def static_files(filename):
        """Layani /static/... Kalau file tidak ada di path itu, cari juga di static/css dan
        static/js, jadi `style.css` / `app.js` tetap ketemu walau index.html memanggilnya
        dengan /static/style.css atau /static/css/style.css (begitu juga untuk JS)."""
        if safe_join(str(static_root), filename) and (static_root / filename).is_file():
            return send_from_directory(static_root, filename)
        name = Path(filename).name
        for sub in ("css", "js"):
            if (static_root / sub / name).is_file():
                return send_from_directory(static_root / sub, name)
        abort(404)

    @app.get("/favicon.ico")
    def favicon_ico():
        """Beberapa browser selalu meminta /favicon.ico; layani gambar favicon.png untuk itu."""
        if (static_root / "favicon.png").is_file():
            return send_from_directory(static_root, "favicon.png", mimetype="image/png")
        abort(404)

    # ---- Halaman ---------------------------------------------------------- #

    @app.get("/")
    def index():
        return render_template("index.html", icons=ICONS, terms=TERMS)

    @app.get("/login")
    def login_page():
        nxt = safe_next(request.args.get("next"))
        if session.get("uid"):
            return redirect(nxt)
        return render_template(
            "login.html", icons=ICONS, next=nxt, error=request.args.get("error", "")[:200]
        )

    @app.get("/auth/google")
    def auth_google():
        """Mulai login Google lewat Supabase Auth."""
        if not SUPABASE_URL:
            return error("SUPABASE_URL belum diisi.", 500)
        session["next"] = safe_next(request.args.get("next"))
        base = SITE_URL or request.url_root.rstrip("/")
        query = urlencode(
            {
                "provider": "google",
                "redirect_to": f"{base}/auth/callback",
                "prompt": "select_account",  # selalu tawarkan pilihan akun Google
            }
        )
        return redirect(f"{SUPABASE_URL}/auth/v1/authorize?{query}")

    @app.get("/auth/callback")
    def auth_callback():
        # Supabase mengirim token lewat bagian # (fragment) di URL; hanya JavaScript
        # di browser yang bisa membacanya, lalu dikirim ke /api/auth/session.
        return render_template("auth_callback.html")

    # ---- Akun customer ---------------------------------------------------- #

    @app.post("/api/auth/session")
    def auth_session():
        """Tukar token Google (dari Supabase) menjadi sesi login di server ini."""
        body = request.get_json(silent=True) or {}
        token = body.get("access_token")
        if not isinstance(token, str) or not 20 <= len(token) <= 4096:
            return error("Token login tidak valid.", 400)
        db = get_client()
        user = db.auth_user(token)  # server yang memverifikasi, bukan percaya browser
        if not user or not user.get("id"):
            return error("Login Google gagal. Silakan coba lagi.", 401)

        meta = user.get("user_metadata") or {}
        email = user.get("email") or ""
        name = (meta.get("full_name") or meta.get("name") or email.split("@")[0] or "Pelanggan").strip()
        avatar = meta.get("avatar_url") or meta.get("picture") or ""
        rows = db.insert(
            "profiles",
            {
                "id": user["id"],
                "email": email[:254],
                "full_name": name[:100],
                "avatar_url": avatar[:500],
                "last_login_at": now_iso(),
            },
            columns=PROFILE_FIELDS,
            upsert_on="id",  # buat profil baru, atau perbarui bila sudah ada (no. HP tidak ditimpa)
        )
        profile = rows[0]
        session["uid"] = profile["id"]
        session["email"] = profile["email"]
        session["name"] = profile["full_name"]
        session["avatar"] = profile["avatar_url"]
        session["phone"] = profile["phone"]
        session.permanent = True
        return jsonify({"ok": True, "next": safe_next(session.pop("next", "/"))})

    @app.get("/api/me")
    def me():
        return jsonify({"user": current_user()})

    @app.post("/api/auth/logout")
    def customer_logout():
        for key in ("uid", "email", "name", "avatar", "phone", "next"):
            session.pop(key, None)
        return jsonify({"ok": True})

    # ---- Pesanan / transaksi ---------------------------------------------- #

    @app.get("/api/orders")
    @login_required
    def my_orders():
        """Riwayat transaksi milik customer yang sedang login."""
        rows = get_client().select(
            "orders", ORDER_FIELDS, eq={"customer_id": session["uid"]},
            order="created_at.desc", limit=100,
        )
        return jsonify(rows)

    @app.post("/api/orders")
    @login_required
    def create_order():
        body = request.get_json(silent=True)
        data = parse_order(body)
        db = get_client()
        uid = session["uid"]

        # Foto verifikasi wajah wajib; path harus milik akun ini (diunggah lewat /api/upload-selfie).
        selfie = str(body.get("selfie_path") or "")
        if not SELFIE_PATH_RE.fullmatch(selfie) or not selfie.startswith(f"{uid}/"):
            return error("Foto verifikasi wajah wajib diunggah.", 400)

        pending = db.select("orders", "id", eq={"customer_id": uid, "status": "menunggu"}, limit=MAX_OPEN_ORDERS)
        if len(pending) >= MAX_OPEN_ORDERS:
            return error("Masih ada beberapa pesanan yang menunggu pembayaran. Selesaikan atau batalkan dulu.", 429)

        vehicles = db.select(
            "vehicles", "id,name,type,price_per_day,image_url,is_available",
            eq={"id": data["vehicle_id"]}, limit=1,
        )
        if not vehicles:
            return error("Kendaraan tidak ditemukan.", 404)
        veh = vehicles[0]
        if not veh["is_available"]:
            return error("Kendaraan ini sedang tidak tersedia.", 409)

        start = data["start"]
        row = {
            "customer_id": uid,
            "vehicle_id": veh["id"],
            "vehicle_name": veh["name"],
            "vehicle_type": veh["type"],
            "vehicle_image": veh["image_url"],
            "price_per_day": veh["price_per_day"],  # harga dari database, bukan dari browser
            "days": data["days"],
            "service_fee": SERVICE_FEE,
            "total": veh["price_per_day"] * data["days"] + SERVICE_FEE,
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=data["days"])).isoformat(),
            "status": "menunggu",
            "payment_method": data["payment_method"],
            "renter_name": data["renter_name"],
            "renter_phone": data["renter_phone"],
            "renter_email": data["renter_email"],
            "selfie_path": selfie,
        }
        saved = None
        for attempt in range(4):  # kode acak bisa bentrok (sangat jarang): coba lagi
            row["id"] = f"ARP-{start:%y%m%d}-{secrets.token_hex(2).upper()}"
            try:
                saved = db.insert("orders", row, columns=ORDER_FIELDS)[0]
                break
            except SupabaseError as exc:
                if exc.status != 409 or attempt == 3:
                    raise
        # Ingat no. WhatsApp supaya pesanan berikutnya terisi otomatis (tidak fatal bila gagal)
        if data["renter_phone"] != session.get("phone"):
            try:
                db.update("profiles", {"phone": data["renter_phone"]}, eq={"id": uid}, columns="id")
                session["phone"] = data["renter_phone"]
            except SupabaseError:
                log.warning("Gagal menyimpan no. WhatsApp ke profil", exc_info=True)
        return jsonify(saved), 201

    @app.post("/api/orders/<oid>/cancel")
    @login_required
    def cancel_order(oid):
        """Customer hanya boleh membatalkan pesanannya sendiri yang belum dibayar."""
        rows = get_client().update(
            "orders", {"status": "dibatalkan"},
            eq={"id": oid, "customer_id": session["uid"], "status": "menunggu"},
            columns=ORDER_FIELDS,
        )
        if not rows:
            return error("Pesanan tidak ditemukan atau sudah diproses admin.", 409)
        purge_selfie(oid)
        return jsonify(rows[0])

    @app.post("/api/upload-selfie")
    @login_required
    def upload_selfie():
        """Unggah foto verifikasi wajah ke bucket private. Mengembalikan path, bukan URL."""
        uid = session["uid"]
        if not selfie_limiter.allow(uid):
            return error("Terlalu banyak unggahan foto. Coba lagi beberapa menit lagi.", 429)
        file = request.files.get("file")
        if file is None:
            return error("Foto tidak ada.", 400)
        data = file.read(MAX_SELFIE_BYTES + 1)
        if len(data) > MAX_SELFIE_BYTES:
            return error("Ukuran foto terlalu besar.", 413)
        ext = sniff_image(data)
        if not ext:
            return error("Format foto harus JPG, PNG, atau WEBP.", 400)
        path = f"{uid}/{secrets.token_hex(12)}.{ext}"
        get_selfie_store().upload_private(SELFIE_BUCKET, path, data, IMAGE_TYPES[ext])
        return jsonify({"path": path}), 201

    # ---- Kendaraan -------------------------------------------------------- #

    @app.get("/api/vehicles")
    def list_vehicles():
        resp = jsonify(cached_vehicles())
        resp.headers["Cache-Control"] = PUBLIC_CACHE
        return resp

    @app.post("/api/vehicles")
    @admin_required
    def create_vehicle():
        data = parse_vehicle(request.get_json(silent=True))
        row = {**data, "id": f"veh-{int(time.time() * 1000)}", "pos": next_front_pos("vehicles")}
        saved = get_client().insert("vehicles", row, columns=VEHICLE_FIELDS)
        cache.clear()
        return jsonify(saved[0]), 201

    @app.put("/api/vehicles/<vid>")
    @admin_required
    def update_vehicle(vid):
        data = parse_vehicle(request.get_json(silent=True))
        saved = get_client().update("vehicles", data, eq={"id": vid}, columns=VEHICLE_FIELDS)
        if not saved:
            return error("Kendaraan tidak ditemukan.", 404)
        cache.clear()
        return jsonify(saved[0])

    @app.delete("/api/vehicles/<vid>")
    @admin_required
    def delete_vehicle(vid):
        # Ulasan & pesanan terkait otomatis dilepas dari kendaraan (on delete set null di database).
        get_client().delete("vehicles", eq={"id": vid})
        cache.clear()
        return "", 204

    @app.post("/api/upload")
    @admin_required
    def upload_image():
        """Unggah gambar ke Supabase Storage, kembalikan URL publiknya."""
        file = request.files.get("file")
        if file is None or not file.filename:
            return error("File gambar tidak ada.", 400)
        ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
        if ext not in IMAGE_TYPES:
            return error("Format gambar harus PNG, JPG, WEBP, atau GIF.", 400)
        data, ext, ctype = shrink_image(file.read(), ext)
        path = f"{secrets.token_hex(12)}.{ext}"
        url = get_client().upload(STORAGE_BUCKET, path, data, ctype)
        return jsonify({"url": url}), 201

    # ---- Ulasan ----------------------------------------------------------- #

    @app.get("/api/reviews")
    def list_reviews():
        status = request.args.get("status")
        db = get_client()
        if status:
            if status not in REVIEW_STATUSES:
                return error("Status tidak valid.", 400)
            if status != "approved" and not session.get("admin"):
                return error("Perlu login admin.", 401)
            if status == "approved":
                rows = cache.get_or_load(
                    "reviews:approved",
                    lambda: db.select("reviews", REVIEW_FIELDS, eq={"status": "approved"}, order="pos.asc"),
                )
            else:
                rows = db.select("reviews", REVIEW_FIELDS, eq={"status": status}, order="pos.asc")
        elif not session.get("admin"):
            return error("Perlu login admin.", 401)
        else:
            rows = db.select("reviews", REVIEW_FIELDS, order="pos.asc")
        resp = jsonify([review_out(r) for r in rows])
        if status == "approved":
            resp.headers["Cache-Control"] = PUBLIC_CACHE
        return resp

    @app.post("/api/reviews")
    def submit_review():
        """Publik boleh kirim ulasan, tetapi statusnya selalu 'pending'."""
        if not review_limiter.allow(request.remote_addr or "?"):
            return error("Terlalu banyak ulasan dalam waktu singkat. Coba lagi beberapa menit lagi.", 429)
        data = parse_review(request.get_json(silent=True))
        row = {
            **data,
            "id": f"rev-{int(time.time() * 1000)}",
            "pos": next_front_pos("reviews"),
            "status": "pending",
            "created_at": now_iso(),
            "customer_id": session.get("uid"),  # terhubung ke akun bila sudah login
        }
        saved = get_client().insert("reviews", row, columns=REVIEW_FIELDS)
        return jsonify(review_out(saved[0])), 201

    @app.put("/api/reviews/<rid>/status")
    @admin_required
    def set_review_status(rid):
        body = request.get_json(silent=True) or {}
        status = body.get("status")
        if status not in REVIEW_STATUSES:
            return error("Status tidak valid.", 400)
        saved = get_client().update("reviews", {"status": status}, eq={"id": rid}, columns=REVIEW_FIELDS)
        if not saved:
            return error("Ulasan tidak ditemukan.", 404)
        cache.clear()
        return jsonify(review_out(saved[0]))

    @app.put("/api/reviews/<rid>")
    @admin_required
    def edit_review(rid):
        body = request.get_json(silent=True)
        data = parse_review(body)
        status = body.get("status", "pending")
        if status not in REVIEW_STATUSES:
            return error("Status tidak valid.", 400)
        saved = get_client().update(
            "reviews", {**data, "status": status}, eq={"id": rid}, columns=REVIEW_FIELDS
        )
        if not saved:
            return error("Ulasan tidak ditemukan.", 404)
        cache.clear()
        return jsonify(review_out(saved[0]))

    @app.delete("/api/reviews/<rid>")
    @admin_required
    def delete_review(rid):
        get_client().delete("reviews", eq={"id": rid})
        cache.clear()
        return "", 204

    # ---- Admin ------------------------------------------------------------ #

    @app.post("/api/admin/login")
    def admin_login():
        body = request.get_json(silent=True) or {}
        email = str(body.get("email", ""))
        password = str(body.get("password", ""))
        ok = hmac.compare_digest(email.encode(), ADMIN_EMAIL.encode()) & hmac.compare_digest(
            password.encode(), ADMIN_PASSWORD.encode()
        )
        if ok:
            session["admin"] = True
        return jsonify({"ok": bool(ok)}), (200 if ok else 401)

    @app.get("/api/admin/session")
    def admin_session():
        return jsonify({"ok": bool(session.get("admin"))})

    @app.post("/api/admin/logout")
    def admin_logout():
        session.pop("admin", None)
        return jsonify({"ok": True})

    @app.get("/api/admin/orders")
    @admin_required
    def admin_orders():
        """Semua transaksi (terbaru dulu). Filter opsional: ?status=siap"""
        status = request.args.get("status")
        eq = None
        if status:
            if status not in ORDER_STATUSES:
                return error("Status tidak valid.", 400)
            eq = {"status": status}
        rows = get_client().select(
            "orders", f"{ORDER_FIELDS},customer_id,selfie_path,profiles(full_name,email)",
            eq=eq, order="created_at.desc", limit=500,
        )
        return jsonify(rows)

    @app.put("/api/admin/orders/<oid>/status")
    @admin_required
    def admin_set_order_status(oid):
        body = request.get_json(silent=True) or {}
        status = body.get("status")
        if status not in ORDER_STATUSES:
            return error("Status tidak valid.", 400)
        changes = {"status": status}
        if status == "siap":
            changes["paid_at"] = now_iso()  # dicatat saat pembayaran dikonfirmasi
        saved = get_client().update("orders", changes, eq={"id": oid}, columns=ORDER_FIELDS)
        if not saved:
            return error("Pesanan tidak ditemukan.", 404)
        if status in PURGE_SELFIE_ON:
            purge_selfie(oid)
        return jsonify(saved[0])

    @app.get("/api/admin/orders/<oid>/selfie")
    @admin_required
    def admin_order_selfie(oid):
        """Link sementara (5 menit) ke foto verifikasi pesanan. Bucket-nya private."""
        db = get_client()
        rows = db.select("orders", "selfie_path", eq={"id": oid}, limit=1)
        path = rows[0]["selfie_path"] if rows else ""
        if not path:
            return error("Foto tidak ada (dihapus otomatis setelah pesanan selesai/dibatalkan).", 404)
        try:
            url = get_selfie_store().signed_url(SELFIE_BUCKET, path, 300)
        except SupabaseError as exc:
            if exc.status in (400, 404):
                return error("Foto tidak ditemukan di Storage.", 404)
            raise
        return jsonify({"url": url})

    @app.get("/api/admin/customers")
    @admin_required
    def admin_customers():
        rows = get_client().select(
            "profiles", f"{PROFILE_FIELDS},created_at,last_login_at",
            order="created_at.desc", limit=500,
        )
        return jsonify(rows)

    register_admin(app, get_client, cache, purge_selfie, ADMIN_EMAIL, ADMIN_PASSWORD, now_iso)
    return app


app = create_app()


def check_settings() -> None:
    """Hentikan program dengan pesan jelas bila .env belum diisi."""
    if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
        sys.exit(
            "\nSUPABASE_URL dan/atau SUPABASE_SECRET_KEY belum diisi.\n"
            "1. Salin file .env.example menjadi .env\n"
            "2. Isi SUPABASE_URL dan SUPABASE_SECRET_KEY dari dashboard Supabase\n"
            "3. Jalankan lagi: python app.py\n"
            "(Langkah lengkap ada di README.md)\n"
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    check_settings()
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
        use_reloader=False,  # reloader menjalankan 2 proses Python = RAM 2x lipat
        threaded=True,
    )
