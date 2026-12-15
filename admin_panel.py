"""Panel admin (/admin) yang membaca & menulis ke Supabase yang sama dengan web customer."""
import hashlib, json, re, time
from datetime import date, timedelta
from functools import wraps
from werkzeug.security import check_password_hash
from flask import Response, jsonify, redirect, request, send_from_directory, session

EXTRA = ("lateHours", "penalty", "penaltyPay", "completedDate", "returnNote",
         "idNo", "dp", "settled", "settledDate", "settledPay")


def register_admin(app, get_client, cache, purge_selfie, now_iso):
    tpl = app.root_path + "/templates"

    def guard(view):
        @wraps(view)
        def wrapper():
            if not session.get("admin"):
                return jsonify({"message": "Perlu login admin."}), 401
            return view()
        return wrapper

    def load():
        db = get_client()
        vehicles = db.select("vehicles", "*", order="admin_id.asc")
        vmap = {v["id"]: v for v in vehicles}
        store = db.select("admin_store", "*")
        kind = lambda k: [r["data"] for r in store if r["kind"] == k]
        meta = {r["id"]: r["data"]["v"] for r in store if r["kind"] == "setting"}
        orders = []
        for o in db.select("orders", "*", order="created_at.asc"):
            orders.append({
                **(o.get("admin_data") or {}),
                "id": o["id"], "customer": o["renter_name"], "phone": o["renter_phone"],
                "vid": vmap.get(o["vehicle_id"], {}).get("admin_id", 0),
                "start": o["start_date"], "days": o["days"],
                "status": o["status"], "pay": o["payment_method"],
                "hasSelfie": bool(o.get("selfie_path")),
            })
        return {
            "vehicles": [{
                "id": v["admin_id"], "name": v["name"], "type": v["type"].title(),
                "year": v.get("year") or date.today().year,
                "trans": "Manual" if "manual" in (v.get("transmission") or "").lower() else "Otomatis",
                "seats": int((re.findall(r"\d+", str(v.get("capacity") or "")) or [2])[0]),
                "price": v["price_per_day"], "plat": v.get("plat") or "-",
                "active": v["is_available"], "image": v.get("image_url") or "",
            } for v in vehicles],
            "orders": orders,
            "reviews": [{
                "id": r["admin_id"], "name": r["customer_name"], "rating": r["rating"],
                "text": r["comment"],
                "vehicle": vmap.get(r["vehicle_id"], {}).get("name", "-"),
                "status": r["status"],
            } for r in db.select("reviews", "*", order="created_at.desc")],
            "journals": kind("journal"), "maintenance": kind("maintenance"),
            "acYear": meta.get("acYear", ""), "acStart": meta.get("acStart", ""),
            "arsip": meta.get("arsip", {}), "notice": meta.get("notice"),
        }

    def save_vehicle(db, v):
        old = db.select("vehicles", "*", eq={"admin_id": v["id"]}, limit=1)
        old = old[0] if old else {}
        manual = v["trans"] == "Manual"
        trans = old.get("transmission") or ""
        if not trans or ("manual" in trans.lower()) != manual:
            trans = "Manual" if manual else "Matic"
        cap = str(old.get("capacity") or "")
        if (re.findall(r"\d+", cap) or [""])[0] != str(v["seats"]):
            cap = str(v["seats"])
        row = {"name": v["name"], "type": v["type"].lower(), "price_per_day": int(v["price"]),
               "is_available": bool(v["active"]), "plat": v["plat"], "year": int(v["year"]),
               "transmission": trans, "capacity": cap}
        image = v.get("image")
        if old:
            if image is not None and image != (old.get("image_url") or ""):
                row["image_url"] = image
            db.update("vehicles", row, eq={"id": old["id"]})
        else:
            first = db.select("vehicles", "pos", order="pos.asc", limit=1)
            row["pos"] = ((first[0]["pos"] or 0) - 1) if first else 0
            db.insert("vehicles", {**row, "id": str(v["id"]), "admin_id": v["id"],
                                   "description": "", "image_url": image or ""})

    def save_order(db, o):
        old = db.select("orders", "*", eq={"id": o["id"]}, limit=1)
        old = old[0] if old else {}
        days = int(o["days"])
        if not 1 <= days <= 30:
            raise ValueError("Durasi sewa maksimal 30 hari.")
        start = date.fromisoformat(o["start"])
        row = {"renter_name": o["customer"], "renter_phone": o.get("phone") or "",
               "start_date": o["start"], "end_date": str(start + timedelta(days=days)),
               "days": days, "status": o["status"], "payment_method": o["pay"],
               "admin_data": {k: o[k] for k in EXTRA if k in o}}
        price = old.get("price_per_day")
        veh = db.select("vehicles", "*", eq={"admin_id": o["vid"]}, limit=1)
        if veh and veh[0]["id"] != old.get("vehicle_id"):
            price = veh[0]["price_per_day"]
            row.update(vehicle_id=veh[0]["id"], vehicle_name=veh[0]["name"],
                       vehicle_type=veh[0]["type"], vehicle_image=veh[0]["image_url"] or "",
                       price_per_day=price)
        if price is None:
            raise ValueError("Kendaraan pesanan tidak ditemukan.")
        row["total"] = price * days + (old.get("service_fee") or 0)
        if o["status"] == "siap" and old.get("status") != "siap":
            row["paid_at"] = now_iso()
        if old:
            db.update("orders", row, eq={"id": o["id"]})
            if o["status"] in ("selesai", "dibatalkan") and old["status"] != o["status"]:
                purge_selfie(o["id"])
        else:
            db.insert("orders", {**row, "id": o["id"], "service_fee": 0, "renter_email": ""})

    @app.get("/admin")
    def admin_page():
        resp = send_from_directory(tpl, "admin.html" if session.get("admin") else "admin_login.html")
        resp.headers["Cache-Control"] = "no-store"  # selalu ambil versi terbaru
        return resp

    def find_admin(addr):
        rows = get_client().select("admins", "email,password_hash", eq={"email": addr}, limit=1)
        return rows[0] if rows else None

    def check_login(addr, pw):
        addr = str(addr).strip().lower()
        row = find_admin(addr)
        if row and check_password_hash(row["password_hash"], str(pw)):
            session["admin"] = addr
            return True
        return False

    app.extensions["check_admin"] = check_login

    snap = {"t": 0, "v": ""}

    @app.get("/api/version")
    def version():
        """Sidik jari data publik (+ pesanan customer yang login). Berubah = ada perubahan."""
        if time.time() - snap["t"] > 5:  # satu query bersama untuk semua pengunjung
            db = get_client()
            pub = [db.select("vehicles", "id,name,price_per_day,is_available,image_url", order="id.asc"),
                   db.select("reviews", "id,status", eq={"status": "approved"}, order="id.asc")]
            snap.update(t=time.time(), v=json.dumps(pub, sort_keys=True))
        mine = ""
        if session.get("uid"):
            mine = json.dumps(get_client().select("orders", "id,status,total", eq={"customer_id": session["uid"]}, order="id.asc"), sort_keys=True)
        resp = jsonify({"v": hashlib.sha1((snap["v"] + mine).encode()).hexdigest()})
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.after_request
    def inject_live(resp):
        """Sisipkan live.js ke halaman customer (bukan /admin) supaya otomatis refresh."""
        if request.path.startswith(("/admin", "/api", "/static")) or resp.status_code != 200 \
                or resp.mimetype != "text/html":
            return resp
        resp.direct_passthrough = False
        html = resp.get_data(as_text=True)
        if "</body>" in html and "/static/live.js" not in html:
            resp.set_data(html.replace("</body>", '<script src="/static/live.js?v=3" defer></script></body>', 1))
            for h in ("ETag", "Last-Modified"):
                resp.headers.pop(h, None)
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.before_request
    def drop_removed_admin():
        # admin yang sudah dihapus langsung kehilangan akses
        who = session.get("admin")
        if who and not request.path.startswith("/static") and not find_admin(str(who)):
            session.pop("admin", None)

    @app.post("/api/login")
    def admin_panel_login():
        body = request.get_json(silent=True) or {}
        ok = check_login(body.get("username", ""), body.get("password", ""))
        return jsonify({"ok": ok, "message": "" if ok else "Email atau password salah."}), 200 if ok else 401

    @app.get("/api/logout")
    def admin_panel_logout():
        session.pop("admin", None)
        return redirect("/admin")

    @app.get("/api/db")
    @guard
    def admin_load():
        return jsonify(load())

    @app.post("/api/db")
    @guard
    def admin_save():
        """Hanya memproses data yang berubah, jadi pesanan baru dari customer tidak terhapus."""
        ch = request.get_json(silent=True) or {}
        db = get_client()
        up, rm = ch.get("upsert", {}), ch.get("remove", {})
        try:
            for v in up.get("vehicles", []):
                save_vehicle(db, v)
            for o in up.get("orders", []):
                save_order(db, o)
            for kind, key in (("journal", "journals"), ("maintenance", "maintenance")):
                for item in up.get(key, []):
                    db.insert("admin_store", {"kind": kind, "id": str(item["id"]), "data": item}, upsert_on="kind,id")
                for i in rm.get(key, []):
                    db.delete("admin_store", eq={"kind": kind, "id": i})
            for r in up.get("reviews", []):
                if r.get("status") in ("pending", "approved", "rejected"):
                    db.update("reviews", {"status": r["status"]}, eq={"admin_id": r["id"]})
            for i in rm.get("orders", []):
                purge_selfie(i)
                db.delete("orders", eq={"id": i})
            for i in rm.get("reviews", []):
                db.delete("reviews", eq={"admin_id": i})
            for i in rm.get("vehicles", []):
                db.delete("vehicles", eq={"admin_id": i})
            for k, val in ch.get("settings", {}).items():
                db.insert("admin_store", {"kind": "setting", "id": k, "data": {"v": val}}, upsert_on="kind,id")
        except (ValueError, KeyError) as exc:
            return jsonify({"message": str(exc)}), 400
        finally:
            cache.clear()
        return jsonify({"status": "ok"})

    @app.get("/api/backup")
    @guard
    def admin_backup():
        return Response(json.dumps(load()), mimetype="application/json", headers={
            "Content-Disposition": f"attachment; filename=backup_{int(time.time())}.json"})
