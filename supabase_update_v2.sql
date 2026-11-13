-- =====================================================================
-- Amarpal Rent - UPDATE v2: akun customer (Google), transaksi, riwayat
-- Cara pakai: Supabase Dashboard > SQL Editor > New query > paste SEMUA > Run
-- Jalankan SETELAH SQL lama (vehicles & reviews). Aman dijalankan ulang.
-- =====================================================================

-- 1. Profil customer. id = id akun di Supabase Auth (auth.users), jadi tiap
--    orang yang login dengan Google otomatis punya satu baris di sini
--    (diisi oleh server Flask saat login).
create table if not exists public.profiles (
  id            uuid primary key references auth.users(id) on delete cascade,
  email         text not null default '',
  full_name     text not null default '',
  avatar_url    text not null default '',
  phone         text not null default '',
  created_at    timestamptz not null default now(),
  last_login_at timestamptz not null default now()
);

-- 2. Transaksi / pesanan sewa.
--    Nama, gambar, dan harga kendaraan DISALIN ke baris pesanan (snapshot),
--    supaya riwayat transaksi tetap benar walau harga diubah atau kendaraan dihapus.
create table if not exists public.orders (
  id             text primary key,                         -- kode pesanan, mis. ARP-261113-9F2A
  customer_id    uuid references public.profiles(id) on delete set null,
  vehicle_id     text references public.vehicles(id) on delete set null,
  vehicle_name   text not null,
  vehicle_type   text not null check (vehicle_type in ('motor', 'mobil')),
  vehicle_image  text not null default '',
  price_per_day  integer not null check (price_per_day >= 0),
  days           integer not null check (days between 1 and 30),
  service_fee    integer not null default 0 check (service_fee >= 0),
  total          integer not null check (total >= 0),
  start_date     date not null,
  end_date       date not null,
  status         text not null default 'menunggu'
                 check (status in ('menunggu', 'siap', 'selesai', 'dibatalkan')),
  payment_method text not null,
  renter_name    text not null,
  renter_phone   text not null,
  renter_email   text not null,
  paid_at        timestamptz,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  constraint orders_dates_ok check (end_date >= start_date),
  constraint orders_total_ok check (total = price_per_day * days + service_fee)
);

-- 3. updated_at otomatis ikut berubah setiap pesanan diubah
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists orders_set_updated_at on public.orders;
create trigger orders_set_updated_at
before update on public.orders
for each row execute function public.set_updated_at();

-- 4. Ulasan dikaitkan ke akun customer (kalau saat menulis ulasan dia sudah login)
alter table public.reviews
  add column if not exists customer_id uuid references public.profiles(id) on delete set null;

-- 5. Index supaya riwayat & daftar cepat (penting biar query tetap ringan)
create index if not exists orders_customer_created_idx on public.orders (customer_id, created_at desc);
create index if not exists orders_status_idx           on public.orders (status);
create index if not exists orders_created_idx          on public.orders (created_at desc);
create index if not exists vehicles_pos_idx            on public.vehicles (pos);
create index if not exists reviews_status_pos_idx      on public.reviews (status, pos);

-- 6. Keamanan: sama seperti tabel lain, RLS aktif TANPA policy.
--    Data hanya bisa diakses lewat server Flask (kunci secret); browser tidak bisa
--    membaca/menulis langsung. Server yang memastikan customer hanya melihat
--    pesanannya sendiri.
alter table public.profiles enable row level security;
alter table public.orders   enable row level security;
