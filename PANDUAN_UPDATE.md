# Panduan update Amarpal Rent (v2)

## 1. Ganti file
Timpa file lama dengan yang baru, **struktur folder tetap sama**:

```
app.py                      (diganti)
supa.py                     (BARU - klien Supabase ringan)
requirements.txt            (diganti - paket `supabase` dihapus)
gunicorn.conf.py            (BARU)
Procfile                    (BARU)
.env.example                (diganti)
supabase_update_v2.sql      (BARU)
static/app.js               (diganti)
static/style.css            (diganti, ada tambahan CSS di paling bawah)
templates/login.html        (BARU)
templates/auth_callback.html(BARU)
templates/index.html        (TIDAK berubah)
```

Lalu:
```
pip uninstall supabase -y
pip install -r requirements.txt
```

## 2. Jalankan SQL
Supabase Dashboard > SQL Editor > New query > paste isi `supabase_update_v2.sql` > Run.
(SQL lama tidak perlu dijalankan ulang; data kendaraan & ulasan lama aman.)

## 3. Aktifkan login Google
1. **Google Cloud Console** (console.cloud.google.com) > APIs & Services > Credentials >
   Create Credentials > OAuth client ID > *Web application*.
   - *Authorized redirect URIs*: `https://<PROJECT-REF>.supabase.co/auth/v1/callback`
     (alamat persisnya ditampilkan di Supabase pada halaman provider Google, langkah berikutnya).
   - Simpan **Client ID** dan **Client Secret**.
   - Kalau diminta, atur *OAuth consent screen* dulu (External, isi nama aplikasi & email).
2. **Supabase** > Authentication > Sign In / Providers > **Google** > aktifkan, isi Client ID & Secret > Save.
3. **Supabase** > Authentication > URL Configuration:
   - *Site URL*: `http://127.0.0.1:5000` (nanti ganti ke domain asli)
   - *Redirect URLs*, tambahkan: `http://127.0.0.1:5000/auth/callback`
     (dan `http://localhost:5000/auth/callback` kalau kadang buka lewat localhost,
     serta `https://domain-kamu/auth/callback` saat sudah online).

> Alamat yang kamu buka di browser harus **sama persis** dengan yang ada di Redirect URLs
> (`127.0.0.1` dan `localhost` dianggap beda).

## 4. Isi `.env`
Salin `.env.example` jadi `.env`, isi `SUPABASE_URL`, `SUPABASE_SECRET_KEY`,
`SUPABASE_PUBLISHABLE_KEY`, dan **`SECRET_KEY`** (acak panjang).

## 5. Jalankan
- Lokal: `python app.py`
- Server / online: `gunicorn app:app -c gunicorn.conf.py`
  (jangan pakai `FLASK_DEBUG=1` di server)

## Cara kerja singkat
- Klik **Masuk** > Google > kembali ke situs, nama & foto muncul di header.
- **Sewa sekarang** butuh login. Kalau belum login, diarahkan ke `/login`, lalu otomatis
  lanjut ke form sewa kendaraan yang tadi dipilih.
- Pesanan disimpan di tabel `orders`. Harga & total dihitung ulang di server.
- Tombol **Pesanan** menampilkan riwayat transaksi milik akun yang sedang login saja.
- Customer bisa membatalkan pesanan yang masih "Menunggu pembayaran".
- Status pesanan diubah admin lewat API (lihat di bawah).

## API baru untuk admin (perlu login admin)
| Method | URL | Fungsi |
|---|---|---|
| GET | `/api/admin/orders?status=menunggu` | semua transaksi (+ nama/email customer) |
| PUT | `/api/admin/orders/<kode>/status` | body `{"status": "siap"}` / `selesai` / `dibatalkan` / `menunggu` |
| GET | `/api/admin/customers` | daftar akun customer |
