"""Pengaturan gunicorn yang hemat RAM. Jalankan: gunicorn app:app -c gunicorn.conf.py"""
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '5000')}"

# SATU proses saja. Tiap worker = satu salinan Python + Flask di RAM.
# Beban aplikasi ini ringan dan menunggu Supabase (I/O), jadi thread sudah cukup.
workers = 1
threads = 4
worker_class = "gthread"

timeout = 30
graceful_timeout = 20
keepalive = 5

# Restart worker pelan-pelan tiap ~1000 request supaya kebocoran memori kecil tidak menumpuk
max_requests = 1000
max_requests_jitter = 100

# File sementara di RAM (bukan disk) - mencegah worker "macet" di host container
worker_tmp_dir = "/dev/shm" if os.path.isdir("/dev/shm") else None
