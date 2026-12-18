/* BIFVY Rent - logika halaman. Data diambil dari API Flask (/api/...). */
(() => {
  "use strict";

  // ---------- util ----------
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
  const icon = (name, size = 20) =>
    `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" ` +
    `stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${window.ICONS[name] || ""}</svg>`;
  const formatPrice = (n) => `Rp${Number(n).toLocaleString("id-ID")}`;
  const formatDate = (iso) =>
    new Date(iso).toLocaleDateString("id-ID", { day: "numeric", month: "long", year: "numeric" });

  const SERVICE_FEE = 15000;
  const MAX_DAYS = 30;
  const MAX_ADVANCE_DAYS = 60; // harus sama dengan MAX_ADVANCE_DAYS di app.py
  const pad2 = (n) => String(n).padStart(2, "0");
  const toIso = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
  const parseIso = (iso) => {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d);
  };
  // "Hari ini" mengikuti WIB, sama seperti server, supaya tanggal yang dipilih tidak ditolak.
  const todayWib = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Jakarta" });
  const longDate = (date) =>
    date.toLocaleDateString("id-ID", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  // Tanggal hari ini (zona waktu perangkat) dalam format YYYY-MM-DD
  const todayIso = () => {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  };
  const addDays = (iso, days) => {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d + days);
  };
  const shortDate = (date) =>
    date.toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });

  // Tiga tahap pesanan: menunggu pembayaran -> siap diambil -> selesai
  const ORDER_STATUS = {
    menunggu: {
      label: "Menunggu pembayaran",
      short: "Bayar",
      step: 1,
      hint: "Selesaikan pembayaran agar pesanan bisa diproses.",
    },
    siap: {
      label: "Siap diambil",
      short: "Ambil unit",
      step: 2,
      hint: "Pembayaran diterima. Bawa KTP dan SIM saat mengambil unit.",
    },
    selesai: {
      label: "Selesai",
      short: "Selesai",
      step: 3,
      hint: "Sewa sudah selesai. Terima kasih sudah memilih BIFVY Rent.",
    },
  };
  ORDER_STATUS.dibatalkan = {
    label: "Dibatalkan",
    short: "Batal",
    step: 0,
    hint: "Pesanan ini dibatalkan. Kamu bisa memesan kendaraan lain kapan saja.",
  };
  const ORDER_STEPS = ["menunggu", "siap", "selesai"];

  // Kompres foto di browser sebelum diunggah: sisi terpanjang 900 px, JPEG kualitas 0.7
  // (foto 3-5 MB jadi sekitar 100-200 KB), supaya kuota Storage tidak cepat habis.
  async function compressImage(file, max = 900, quality = 0.7) {
    let src;
    let objectUrl = "";
    if (window.createImageBitmap) {
      src = await createImageBitmap(file);
    } else {
      objectUrl = URL.createObjectURL(file);
      src = await new Promise((ok, no) => {
        const img = new Image();
        img.onload = () => ok(img);
        img.onerror = () => no(new Error("Foto tidak bisa dibaca."));
        img.src = objectUrl;
      });
    }
    const w = src.width || src.naturalWidth;
    const h = src.height || src.naturalHeight;
    const scale = Math.min(1, max / Math.max(w, h));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
    canvas.getContext("2d").drawImage(src, 0, 0, canvas.width, canvas.height);
    if (src.close) src.close();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    const blob = await new Promise((ok) => canvas.toBlob(ok, "image/jpeg", quality));
    if (!blob) throw new Error("Foto tidak bisa diproses.");
    return blob;
  }

  // Seragamkan foto kendaraan (sama seperti panel admin): margin kosong di sekitar unit
  // dipotong otomatis, lalu unit dipusatkan di kanvas 4:3 supaya semua foto sama besar.
  const trimCache = new Map(); // src asli -> data URL hasil (atau null bila gagal)
  function trimImage(src) {
    return new Promise((res) => {
      const im = new Image();
      im.crossOrigin = "anonymous";
      im.onerror = () => res(null);
      im.onload = () => {
        try {
          const w = im.naturalWidth, h = im.naturalHeight;
          if (!w || !h) return res(null);
          const sc = Math.min(1, 600 / Math.max(w, h));
          const cw = Math.round(w * sc), ch = Math.round(h * sc);
          const c = document.createElement("canvas");
          c.width = cw;
          c.height = ch;
          const cx = c.getContext("2d");
          cx.drawImage(im, 0, 0, cw, ch);
          const d = cx.getImageData(0, 0, cw, ch).data;
          let x0 = cw, y0 = ch, x1 = -1, y1 = -1;
          for (let y = 0; y < ch; y++) {
            for (let x = 0; x < cw; x++) {
              const i = (y * cw + x) * 4;
              const bg = d[i + 3] < 16 || (d[i] > 238 && d[i + 1] > 238 && d[i + 2] > 238);
              if (!bg) {
                if (x < x0) x0 = x;
                if (x > x1) x1 = x;
                if (y < y0) y0 = y;
                if (y > y1) y1 = y;
              }
            }
          }
          if (x1 - x0 < 20 || y1 - y0 < 20) return res(null);
          const bw = x1 - x0 + 1, bh = y1 - y0 + 1, OW = 800, OH = 600, pad = 0.05;
          const k = Math.min((OW * (1 - 2 * pad)) / bw, (OH * (1 - 2 * pad)) / bh);
          const out = document.createElement("canvas");
          out.width = OW;
          out.height = OH;
          out.getContext("2d").drawImage(im, x0 / sc, y0 / sc, bw / sc, bh / sc, (OW - bw * k) / 2, (OH - bh * k) / 2, bw * k, bh * k);
          res(out.toDataURL("image/webp", 0.9));
        } catch (e) {
          res(null); // mis. server foto tanpa CORS: biarkan foto asli (tetap object-fit: contain)
        }
      };
      im.src = src;
    });
  }
  const PHOTO_SEL = ".vehicle-image img, .detail-photo img, .summary-vehicle img, .order-card-top img";
  function normalizeImages(root = document) {
    $$(PHOTO_SEL, root).forEach((im) => {
      const src = im.getAttribute("src");
      if (!src || src.startsWith("data:")) return;
      if (trimCache.has(src)) {
        const r = trimCache.get(src);
        if (r) im.src = r;
        return;
      }
      trimCache.set(src, null);
      trimImage(src).then((r) => {
        trimCache.set(src, r);
        if (!r) return;
        $$(PHOTO_SEL).forEach((x) => {
          if (x.getAttribute("src") === src) x.src = r;
        });
      });
    });
  }

  async function api(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      ...options,
    });
    if (!res.ok) {
      // Ambil pesan error dari server (JSON {"error": "..."}) bila ada
      let message = `HTTP ${res.status}`;
      try {
        message = (await res.json()).error || message;
      } catch (e) {
        /* bukan JSON */
      }
      const err = new Error(message);
      err.status = res.status;
      throw err;
    }
    return res.status === 204 ? null : res.json();
  }

  // ---------- state ----------
  const state = {
    vehicles: [],
    vehicleStatus: "loading", // loading | error | ready
    reviews: [],
    reviewStatus: "loading",
    search: "",
    type: "Semua",
    price: "Semua harga",
    sort: "Rekomendasi",
    user: null, // { id, email, name, avatar, phone } bila sudah login
    orders: [],
    ordersStatus: "idle", // idle | loading | error | ready
    ordersOpen: false,
    filterOpen: false,
    menuOpen: false,
    dark: document.documentElement.classList.contains("dark"),
  };
  const overlays = []; // tumpukan modal yang sedang terbuka: { el, close }

  // Baris database -> bentuk yang dipakai tampilan
  const toCard = (v) => ({
    id: v.id,
    name: v.name,
    type: v.type === "motor" ? "Motor" : "Mobil",
    category: v.category,
    price: v.price_per_day,
    image: v.image_url,
    description: v.description,
    transmission: v.transmission,
    capacity: v.capacity,
    fuel: v.fuel,
    available: v.is_available,
    recommended: v.recommended,
  });

  // Baris tabel orders -> bentuk yang dipakai tampilan
  const toOrder = (o) => ({
    id: o.id,
    code: o.id,
    vehicleId: o.vehicle_id,
    name: o.vehicle_name,
    image: o.vehicle_image,
    start: o.start_date,
    days: o.days,
    total: o.total,
    status: o.status,
    payment: o.payment_method,
  });

  const initial = (name) => (String(name || "?").trim()[0] || "?").toUpperCase();
  const avatarHtml = (u, big) =>
    u.avatar
      ? `<img class="avatar${big ? " lg" : ""}" src="${esc(u.avatar)}" alt="" referrerpolicy="no-referrer">`
      : `<span class="avatar${big ? " lg" : ""}">${esc(initial(u.name))}</span>`;
  const goLogin = () => {
    location.href = "/login?next=" + encodeURIComponent(location.pathname || "/");
  };

  // ---------- tema ----------
  function applyTheme() {
    document.documentElement.classList.toggle("dark", state.dark);
    $("#theme-toggle").innerHTML = icon(state.dark ? "sun" : "moon");
    try {
      localStorage.setItem("bivfy_theme", state.dark ? "dark" : "light");
    } catch (e) {
      /* abaikan bila storage diblokir */
    }
  }

  // ---------- scroll lock ----------
  function syncScrollLock() {
    const any =
      overlays.length > 0 || state.ordersOpen || state.filterOpen || state.menuOpen;
    document.body.style.overflow = any ? "hidden" : "";
  }

  // ---------- filter & render katalog ----------
  function filteredVehicles() {
    const q = state.search.toLowerCase();
    const result = state.vehicles.filter((v) => {
      const okSearch = `${v.name} ${v.type} ${v.category}`.toLowerCase().includes(q);
      const okType = state.type === "Semua" || v.type === state.type;
      const okPrice =
        state.price === "Semua harga" ||
        (state.price === "< Rp100 ribu"
          ? v.price < 100000
          : state.price === "Rp100–300 ribu"
            ? v.price >= 100000 && v.price <= 300000
            : v.price > 300000);
      return okSearch && okType && okPrice;
    });
    return result.sort((a, b) =>
      state.sort === "Harga terendah"
        ? a.price - b.price
        : state.sort === "Harga tertinggi"
          ? b.price - a.price
          : Number(b.recommended) - Number(a.recommended),
    );
  }

  function vehicleCardHtml(v) {
    const badge = !v.available
      ? '<span class="badge off">Tidak tersedia</span>'
      : v.recommended
        ? '<span class="badge">Rekomendasi</span>'
        : "";
    return `
      <article class="vehicle-card" data-id="${esc(v.id)}" tabindex="0">
        <div class="vehicle-image"><img src="${esc(v.image)}" alt="${esc(v.name)}" loading="lazy" decoding="async">${badge}</div>
        <div class="vehicle-body">
          <div class="vehicle-title">
            <div><h3>${esc(v.name)}</h3><p>${esc(v.type)} · ${esc(v.category)}</p></div>
            <button class="circle-arrow" type="button" aria-label="Lihat ${esc(v.name)}">${icon("arrow", 18)}</button>
          </div>
          <div class="spec-row">
            <span>${icon("gear", 16)}${esc(v.transmission)}</span>
            <span>${icon("users", 16)}${esc(v.capacity)}</span>
          </div>
          <div class="price"><strong>${formatPrice(v.price)}</strong><span>/ hari</span></div>
        </div>
      </article>`;
  }

  const stateBoxHtml = (ic, title, text, action, actionName) => `
    <div class="empty-state state-box">
      <div class="empty-icon">${icon(ic, 30)}</div>
      <h3>${esc(title)}</h3>
      <p>${esc(text)}</p>
      ${action ? `<button class="primary-btn" type="button" data-action="${actionName}">${esc(action)}</button>` : ""}
    </div>`;

  function renderCatalog() {
    const list = filteredVehicles();
    const counts = {
      Semua: state.vehicles.length,
      Motor: state.vehicles.filter((v) => v.type === "Motor").length,
      Mobil: state.vehicles.filter((v) => v.type === "Mobil").length,
    };

    // kontrol
    $$("[data-set-type]").forEach((el) => {
      const on = el.dataset.setType === state.type;
      if (el.type === "radio") el.checked = on;
      else el.classList.toggle("active", on);
    });
    $$("[data-set-price]").forEach((el) => (el.checked = el.dataset.setPrice === state.price));
    // menu bawah (mobile): tandai yang aktif sesuai jenis kendaraan yang dipilih
    $$(".bottom-nav [data-nav-type]").forEach((el) => {
      const on = el.dataset.navType === state.type;
      el.classList.toggle("active", on);
      if (on) el.setAttribute("aria-current", "page");
      else el.removeAttribute("aria-current");
    });
    $$("[data-count]").forEach((el) => (el.textContent = counts[el.dataset.count]));
    $$("[data-sort]").forEach((el) => (el.value = state.sort));
    $("#hero-label").textContent = `Lihat ${list.length} kendaraan`;
    $("#mobile-count").textContent = `${list.length} unit`;
    $$("[data-filtered-label]").forEach((el) => (el.textContent = `Tampilkan ${list.length} unit`));
    $("#search-clear").hidden = !state.search;
    const footerStatus = $("#footer-status");
    if (footerStatus) {
      const ready = state.vehicles.filter((v) => v.available).length;
      footerStatus.textContent = state.vehicles.length ? `${ready} unit siap disewa` : "Unit siap disewa";
    }

    // chip filter aktif
    const chip = (action, label) =>
      `<button type="button" data-action="${action}">${label}${icon("x", 14)}</button>`;
    const chips = [];
    if (state.type !== "Semua") chips.push(chip("clear-type", esc(state.type)));
    if (state.price !== "Semua harga") chips.push(chip("clear-price", esc(state.price)));
    if (state.search) chips.push(chip("clear-search", `“${esc(state.search)}”`));
    if (chips.length)
      chips.push('<button class="clear-all" type="button" data-action="reset-filters">Hapus semua</button>');
    $("#chips").innerHTML = chips.join("");

    // judul
    $("#catalog-title").textContent = state.type === "Semua" ? "Semua kendaraan" : state.type;
    $("#catalog-sub").textContent =
      state.vehicleStatus === "ready"
        ? `${list.length} unit tersedia untuk disewa`
        : "Memuat daftar kendaraan…";

    // isi
    const box = $("#vehicles");
    if (state.vehicleStatus === "loading") {
      box.innerHTML =
        '<div class="vehicle-grid" aria-busy="true">' +
        Array.from({ length: 6 })
          .map(
            () => `<div class="vehicle-card skeleton"><div class="vehicle-image"></div>
              <div class="vehicle-body"><span class="sk-line w60"></span><span class="sk-line w40"></span>
              <span class="sk-line w50"></span></div></div>`,
          )
          .join("") +
        "</div>";
    } else if (state.vehicleStatus === "error") {
      box.innerHTML = stateBoxHtml(
        "alert",
        "Kendaraan belum bisa dimuat",
        "Terjadi kendala saat mengambil data. Silakan coba lagi.",
        "Coba lagi",
        "reload-vehicles",
      );
    } else if (list.length) {
      box.innerHTML = `<div class="vehicle-grid">${list.map(vehicleCardHtml).join("")}</div>`;
      normalizeImages(box);
    } else {
      box.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">${icon("search", 30)}</div>
          <h3>Tidak ada kendaraan yang cocok</h3>
          <p>Coba ubah kata pencarian atau pilih filter lain.</p>
          <div>
            <button type="button" data-set-type="Motor">Lihat motor</button>
            <button type="button" data-set-type="Mobil">Lihat mobil</button>
          </div>
          <button class="primary-btn" type="button" data-action="reset-filters">Atur ulang filter</button>
        </div>`;
    }
  }

  // ---------- ulasan ----------
  const starsHtml = (n) =>
    `<div class="stars" role="img" aria-label="${n} dari 5 bintang">${"★".repeat(n)}${"☆".repeat(5 - n)}</div>`;

  function renderReviews() {
    const box = $("#reviews");
    if (state.reviewStatus === "loading") {
      box.innerHTML =
        '<div class="review-grid" aria-busy="true">' +
        [0, 1, 2]
          .map(
            () => `<article class="review-card skeleton"><span class="sk-line w40"></span>
              <span class="sk-line"></span><span class="sk-line w60"></span></article>`,
          )
          .join("") +
        "</div>";
    } else if (state.reviewStatus === "error") {
      box.innerHTML = stateBoxHtml(
        "alert",
        "Ulasan belum bisa dimuat",
        "Terjadi kendala saat mengambil ulasan. Silakan coba lagi.",
        "Coba lagi",
        "reload-reviews",
      );
    } else if (!state.reviews.length) {
      box.innerHTML = stateBoxHtml(
        "chat",
        "Belum ada ulasan",
        "Jadilah yang pertama membagikan pengalaman sewa kamu.",
        "Tulis ulasan",
        "open-review",
      );
    } else {
      const names = new Map(state.vehicles.map((v) => [v.id, v.name]));
      box.innerHTML =
        '<div class="review-grid">' +
        state.reviews
          .map((r) => {
            const vName = r.vehicle_id ? names.get(r.vehicle_id) : "";
            return `
            <article class="review-card">
              ${starsHtml(r.rating)}
              <p>“${esc(r.comment)}”</p>
              <div>
                <span>${esc((r.customer_name[0] || "?").toUpperCase())}</span>
                <div><strong>${esc(r.customer_name)}</strong>
                <small>${vName ? esc(vName) + " · " : ""}${esc(formatDate(r.created_at))}</small></div>
              </div>
            </article>`;
          })
          .join("") +
        "</div>";
    }
  }

  async function loadVehicles() {
    state.vehicleStatus = "loading";
    renderCatalog();
    try {
      state.vehicles = (await api("/api/vehicles")).map(toCard);
      state.vehicleStatus = "ready";
    } catch (e) {
      state.vehicleStatus = "error";
    }
    renderCatalog();
    renderReviews(); // nama kendaraan di ulasan bergantung pada daftar kendaraan
  }

  async function loadReviews() {
    state.reviewStatus = "loading";
    renderReviews();
    try {
      state.reviews = await api("/api/reviews?status=approved");
      state.reviewStatus = "ready";
    } catch (e) {
      state.reviewStatus = "error";
    }
    renderReviews();
  }

  // ---------- pesanan ----------
  const ordersMessage = (ic, title, text, btnLabel, action) => `
    <div class="empty-orders">
      <div class="empty-icon">${icon(ic, 30)}</div>
      <h3>${esc(title)}</h3>
      <p>${esc(text)}</p>
      ${btnLabel ? `<button type="button" data-action="${action}" class="primary-btn">${esc(btnLabel)}</button>` : ""}
    </div>`;

  function renderOrders() {
    const count = $("#orders-count");
    count.hidden = !state.user || state.orders.length === 0;
    count.textContent = state.orders.length;

    $("#orders-backdrop").hidden = !state.ordersOpen;
    const drawer = $("#orders-drawer");
    drawer.classList.toggle("open", state.ordersOpen);
    drawer.setAttribute("aria-hidden", String(!state.ordersOpen));

    const orderCard = (o) => {
      const st = ORDER_STATUS[o.status] || ORDER_STATUS.menunggu;
      const track =
        o.status === "dibatalkan"
          ? ""
          : `<ol class="order-track" aria-label="Tahap pesanan">${ORDER_STEPS.map((k, i) => {
              const cls = i < st.step ? (i === st.step - 1 ? "now" : "done") : "";
              return `<li class="${cls}"><span>${i < st.step - 1 ? icon("check", 12) : i + 1}</span>${esc(ORDER_STATUS[k].short)}</li>`;
            }).join("")}</ol>`;
      const extra =
        o.status === "selesai"
          ? `<button type="button" class="order-action" data-action="open-review" data-vehicle-id="${esc(o.vehicleId || "")}">Tulis ulasan ${icon("arrow", 16)}</button>`
          : o.status === "menunggu"
            ? `<button type="button" class="order-action cancel" data-action="cancel-order" data-order-id="${esc(o.id)}">Batalkan pesanan</button>`
            : "";
      return `
        <article class="order-card">
          <div class="order-card-top">
            <img src="${esc(o.image)}" alt="" loading="lazy" decoding="async">
            <div>
              <span class="status ${esc(o.status)}">${esc(st.label)}</span>
              <h3>${esc(o.name)}</h3>
              <small>${esc(o.code)} · ${esc(shortDate(addDays(o.start, 0)))} · ${o.days} hari</small>
            </div>
          </div>
          ${track}
          <p class="order-hint">${esc(st.hint)}</p>
          <div class="order-meta">
            <span>Total<strong>${formatPrice(o.total)}</strong></span>
            <span>Metode<strong>${esc(o.payment)}</strong></span>
          </div>
          ${extra}
          <a href="https://wa.me/6281234567890" target="_blank" rel="noreferrer">Hubungi CS ${icon("arrow", 16)}</a>
        </article>`;
    };

    let html;
    if (!state.user) {
      html = ordersMessage("users", "Masuk untuk melihat pesanan", "Riwayat transaksi tersimpan di akun kamu, jadi bisa dibuka dari perangkat mana pun.", "Masuk dengan Google", "login");
    } else if (state.ordersStatus === "loading" && !state.orders.length) {
      html = ordersMessage("calendar", "Memuat pesanan…", "Sebentar ya.", "", "");
    } else if (state.ordersStatus === "error" && !state.orders.length) {
      html = ordersMessage("alert", "Pesanan belum bisa dimuat", "Terjadi kendala saat mengambil data. Silakan coba lagi.", "Coba lagi", "reload-orders");
    } else if (!state.orders.length) {
      html = ordersMessage("calendar", "Belum ada pesanan", "Pesanan yang kamu buat akan tampil di sini.", "Cari kendaraan", "close-orders");
    } else {
      html = state.orders.map(orderCard).join("");
    }
    $("#orders-body").innerHTML = html;
    normalizeImages($("#orders-body"));
    syncScrollLock();
  }

  async function loadOrders() {
    if (!state.user) return renderOrders();
    if (!state.orders.length) state.ordersStatus = "loading";
    renderOrders();
    try {
      state.orders = (await api("/api/orders")).map(toOrder);
      state.ordersStatus = "ready";
    } catch (e) {
      if (e.status === 401) {
        state.user = null;
        state.orders = [];
        renderAccount();
      }
      state.ordersStatus = "error";
    }
    renderOrders();
  }

  // ---------- akun ----------
  function renderAccount() {
    let btn = $("#account-btn");
    if (!btn) {
      // Disisipkan di sebelah tombol pesanan, jadi index.html tidak perlu diubah
      const ref = $("#orders-count")?.parentElement;
      if (!ref) return;
      btn = document.createElement("button");
      btn.id = "account-btn";
      btn.type = "button";
      btn.className = "account-button";
      btn.dataset.action = "account";
      ref.insertAdjacentElement("beforebegin", btn);
    }
    if (state.user) {
      btn.innerHTML = `${avatarHtml(state.user)}<span>${esc(state.user.name.split(" ")[0])}</span>`;
      btn.setAttribute("aria-label", "Akun saya");
    } else {
      btn.innerHTML = `${icon("user", 18)}<span>Masuk</span>`;
      btn.setAttribute("aria-label", "Masuk");
    }
  }

  async function loadMe() {
    try {
      state.user = (await api("/api/me")).user;
    } catch (e) {
      state.user = null;
    }
    renderAccount();
    await loadOrders();
  }

  async function logout() {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch (e) {
      /* tetap anggap keluar di tampilan */
    }
    state.user = null;
    state.orders = [];
    state.ordersOpen = false;
    renderAccount();
    renderOrders();
  }

  function openAccount() {
    const u = state.user;
    if (!u) return goLogin();
    const m = mount(`
      <div class="overlay sheet-overlay">
        <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="account-title">
          <div class="sheet-head">
            <h2 id="account-title">Akun saya</h2>
            <button class="sheet-close" type="button" aria-label="Tutup">${icon("x")}</button>
          </div>
          <div class="sheet-body">
            <div class="account-card">
              ${avatarHtml(u, true)}
              <div><strong>${esc(u.name)}</strong><small>${esc(u.email)}</small></div>
            </div>
            <div class="account-actions">
              <button type="button" data-my-orders>${icon("calendar", 18)}Pesanan saya</button>
              <button type="button" data-logout>${icon("logout", 18)}Keluar</button>
            </div>
          </div>
        </div>
      </div>`);
    $(".sheet-close", m.el).addEventListener("click", m.close);
    $("[data-my-orders]", m.el).addEventListener("click", () => {
      m.close();
      setOrders(true);
      loadOrders();
    });
    $("[data-logout]", m.el).addEventListener("click", async () => {
      await logout();
      m.close();
    });
  }

  // Setelah kembali dari halaman login, lanjutkan kendaraan yang tadi mau disewa
  function resumePending() {
    let id = null;
    try {
      id = sessionStorage.getItem("bivfy_pending");
      sessionStorage.removeItem("bivfy_pending");
    } catch (e) {
      /* abaikan */
    }
    if (!id || !state.user) return;
    const v = state.vehicles.find((x) => x.id === id);
    if (v && v.available) openCheckout(v);
  }

  // ---------- modal ----------
  function mount(html, { closeOnBackdrop = true } = {}) {
    const wrap = document.createElement("div");
    wrap.innerHTML = html.trim();
    const el = wrap.firstElementChild;
    const entry = {
      el,
      close() {
        const i = overlays.indexOf(entry);
        if (i >= 0) overlays.splice(i, 1);
        el.remove();
        syncScrollLock();
      },
    };
    if (closeOnBackdrop) {
      el.addEventListener("mousedown", (e) => {
        if (e.target === el) entry.close();
      });
    }
    $("#layer").append(el);
    overlays.push(entry);
    syncScrollLock();
    return entry;
  }

  function openDetail(v) {
    const m = mount(`
      <div class="overlay">
        <div class="detail-modal" role="dialog" aria-modal="true">
          <button class="modal-close" type="button" aria-label="Tutup">${icon("x")}</button>
          <div class="detail-photo"><img src="${esc(v.image)}" alt="${esc(v.name)}"></div>
          <div class="detail-copy">
            <span class="eyebrow">${esc(v.type)} · ${esc(v.category)}</span>
            <h2>${esc(v.name)}</h2>
            <p>${esc(v.description)}</p>
            <div class="spec-table">
              <div><span>Transmisi</span><strong>${esc(v.transmission)}</strong></div>
              <div><span>Kapasitas</span><strong>${esc(v.capacity)}</strong></div>
              <div><span>Bahan bakar</span><strong>${esc(v.fuel)}</strong></div>
            </div>
            <div class="detail-action">
              <div><span>Mulai dari</span><strong>${formatPrice(v.price)} <small>per hari</small></strong></div>
              <button class="primary-btn" type="button" data-rent ${v.available ? "" : "disabled"}>
                ${v.available ? "Sewa sekarang" : "Tidak tersedia"}
              </button>
            </div>
          </div>
        </div>
      </div>`);
    normalizeImages(m.el);
    $(".modal-close", m.el).addEventListener("click", m.close);
    $("[data-rent]", m.el).addEventListener("click", () => {
      m.close();
      openCheckout(v);
    });
  }

  function openTerms() {
    const m = mount(`
      <div class="overlay sheet-overlay">
        <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="terms-title">
          <div class="sheet-head">
            <h2 id="terms-title">Syarat &amp; Ketentuan Sewa</h2>
            <button class="sheet-close" type="button" aria-label="Tutup">${icon("x")}</button>
          </div>
          <div class="sheet-body"><ol class="terms-list">${window.TERMS.map((t) => `<li>${esc(t)}</li>`).join("")}</ol></div>
          <div class="sheet-foot"><button class="primary-btn" type="button">Mengerti</button></div>
        </div>
      </div>`);
    $(".sheet-close", m.el).addEventListener("click", m.close);
    $(".sheet-foot button", m.el).addEventListener("click", m.close);
  }

  function openReview(trigger) {
    const presetVehicle = trigger?.dataset?.vehicleId || "";
    const vehicleOptions = state.vehicles
      .map((v) => `<option value="${esc(v.id)}">${esc(v.name)}</option>`)
      .join("");
    const m = mount(`
      <div class="overlay sheet-overlay">
        <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="review-title">
          <div class="sheet-head">
            <h2 id="review-title">Tulis ulasan</h2>
            <button class="sheet-close" type="button" data-close aria-label="Tutup">${icon("x")}</button>
          </div>
          <form novalidate class="sheet-form">
            <div class="sheet-body">
              <label>Nama
                <input name="name" placeholder="Nama kamu" maxlength="60" autocomplete="name" value="${esc((state.user?.name || "").slice(0, 60))}">
                <em data-err="name" hidden></em>
              </label>
              <label>Kendaraan yang disewa <small>(opsional)</small>
                <select name="vehicle"><option value="">Tidak memilih</option>${vehicleOptions}</select>
              </label>
              <fieldset class="rating-input">
                <legend>Penilaian</legend>
                <div>${[1, 2, 3, 4, 5]
                  .map((n) => `<button type="button" data-star="${n}" aria-label="${n} bintang" aria-pressed="false">★</button>`)
                  .join("")}</div>
                <em data-err="rating" hidden></em>
              </fieldset>
              <label>Komentar
                <textarea name="comment" placeholder="Ceritakan pengalaman sewa kamu" rows="4" maxlength="300"></textarea>
                <em data-err="comment" hidden></em>
              </label>
              <p class="form-error" data-form-error hidden></p>
            </div>
            <div class="sheet-foot"><button class="primary-btn" type="submit">Kirim ulasan</button></div>
          </form>
        </div>
      </div>`);

    const form = $("form", m.el);
    if (presetVehicle && state.vehicles.some((v) => v.id === presetVehicle))
      form.elements.vehicle.value = presetVehicle;
    let rating = 0;
    let tried = false;
    let sending = false;
    $("[data-close]", m.el).addEventListener("click", m.close);

    const errorsNow = () => ({
      name: form.elements.name.value.trim() ? "" : "Nama wajib diisi",
      rating: rating ? "" : "Pilih jumlah bintang",
      comment: form.elements.comment.value.trim().length >= 10 ? "" : "Komentar minimal 10 karakter",
    });
    const showErrors = () => {
      const errs = errorsNow();
      $$("[data-err]", m.el).forEach((em) => {
        const msg = tried ? errs[em.dataset.err] : "";
        em.textContent = msg;
        em.hidden = !msg;
      });
      return errs;
    };
    const showStars = () =>
      $$("[data-star]", m.el).forEach((b) => {
        const n = Number(b.dataset.star);
        b.classList.toggle("on", n <= rating);
        b.setAttribute("aria-pressed", String(n === rating));
      });

    $$("[data-star]", m.el).forEach((b) =>
      b.addEventListener("click", () => {
        rating = Number(b.dataset.star);
        showStars();
        showErrors();
      }),
    );
    form.addEventListener("input", showErrors);

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      tried = true;
      const errs = showErrors();
      if (Object.values(errs).some(Boolean) || sending) return;
      sending = true;
      const btn = $("button[type=submit]", form);
      btn.disabled = true;
      btn.textContent = "Mengirim…";
      const fail = $("[data-form-error]", m.el);
      fail.hidden = true;
      try {
        await api("/api/reviews", {
          method: "POST",
          body: JSON.stringify({
            customer_name: form.elements.name.value.trim(),
            vehicle_id: form.elements.vehicle.value || null,
            rating,
            comment: form.elements.comment.value.trim(),
          }),
        });
        $("#review-title", m.el).textContent = "Ulasan terkirim";
        $(".sheet", m.el).insertAdjacentHTML(
          "beforeend",
          `<div class="sheet-body sheet-done">
             <div class="empty-icon">${icon("check", 30)}</div>
             <p>Terima kasih! Ulasan kamu akan tampil setelah diperiksa admin.</p>
           </div>
           <div class="sheet-foot"><button class="primary-btn" type="button" data-done>Tutup</button></div>`,
        );
        form.remove();
        $("[data-done]", m.el).addEventListener("click", m.close);
      } catch (err) {
        fail.textContent = "Ulasan belum terkirim. Silakan coba lagi.";
        fail.hidden = false;
        btn.disabled = false;
        btn.textContent = "Kirim ulasan";
      } finally {
        sending = false;
      }
    });
  }

  function openCheckout(v) {
    if (!state.user) {
      // Sewa butuh akun: simpan kendaraan yang dipilih, lanjutkan setelah login
      try {
        sessionStorage.setItem("bivfy_pending", v.id);
      } catch (e) {
        /* abaikan */
      }
      return goLogin();
    }
    const payments = [
      ["Transfer bank", "BCA, Mandiri, BNI"],
      ["QRIS", "Semua aplikasi pembayaran"],
      ["Bayar di lokasi", "Tunai atau kartu"],
    ];
    const m = mount(
      `
      <div class="checkout-shell">
        <header class="checkout-header">
          <button type="button" data-close aria-label="Kembali">${icon("back")}</button>
          <div><span>Langkah terakhir</span><h2>Sewa kendaraan</h2></div>
          <button type="button" data-close aria-label="Tutup">${icon("x")}</button>
        </header>
        <form class="checkout-layout">
          <div class="checkout-main">
            <section class="form-section">
              <div class="section-number">1</div>
              <div class="section-content">
                <h3>Detail penyewaan</h3>
                <p>Pilih tanggal mulai dan lama sewa (maksimal ${MAX_DAYS} hari).</p>
                <div class="date-field">
                  <label id="start-label">Tanggal mulai</label>
                  <button type="button" class="date-trigger" data-date-trigger aria-haspopup="dialog" aria-expanded="false" aria-labelledby="start-label">
                    ${icon("calendar", 18)}<span data-date-text></span>${icon("chevron", 18)}
                  </button>
                  <input type="hidden" name="start" value="${todayWib()}">
                  <input type="hidden" name="days" value="1">
                  <div class="datepicker" data-datepicker role="dialog" aria-label="Pilih tanggal mulai" hidden>
                    <div class="dp-head">
                      <button type="button" data-dp-nav="-1" aria-label="Bulan sebelumnya">${icon("back", 18)}</button>
                      <strong data-dp-title></strong>
                      <button type="button" data-dp-nav="1" aria-label="Bulan berikutnya" class="next">${icon("back", 18)}</button>
                    </div>
                    <div class="dp-week" aria-hidden="true"><span>Sen</span><span>Sel</span><span>Rab</span><span>Kam</span><span>Jum</span><span>Sab</span><span>Min</span></div>
                    <div class="dp-grid" data-dp-grid></div>
                  </div>
                  <small class="date-hint" data-date-hint></small>
                </div>
                <div class="duration-card">
                  <div class="duration-head">
                    <h4 id="duration-title">Lama sewa</h4>
                    <div class="duration-stepper">
                      <button type="button" data-step="-1" aria-label="Kurangi hari">−</button>
                      <output data-days-label aria-live="polite">1H</output>
                      <button type="button" data-step="1" aria-label="Tambah hari">+</button>
                    </div>
                  </div>
                  <input class="duration-range" type="range" min="1" max="${MAX_DAYS}" step="1" value="1" data-days-range aria-labelledby="duration-title">
                  <div class="duration-ticks" aria-hidden="true">
                    <span>1H</span><span>10H</span><span>20H</span><span>${MAX_DAYS}H</span>
                  </div>
                </div>
              </div>
            </section>
            <section class="form-section">
              <div class="section-number">2</div>
              <div class="section-content">
                <h3>Informasi penyewa</h3>
                <p>Pastikan data sesuai dengan kartu identitas.</p>
                <div class="field-grid">
                  <label>Nama lengkap<input name="name" placeholder="Masukkan nama lengkap" maxlength="100" value="${esc(state.user.name)}"><em data-err="name" hidden>Nama lengkap wajib diisi</em></label>
                  <label>Nomor WhatsApp<input name="phone" type="tel" placeholder="08xxxxxxxxxx" maxlength="20" value="${esc(state.user.phone || "")}"><em data-err="phone" hidden>Nomor WhatsApp wajib diisi</em></label>
                  <label class="wide">Email<input name="email" type="email" placeholder="nama@email.com" maxlength="254" value="${esc(state.user.email)}"><em data-err="email" hidden>Email wajib diisi</em></label>
                </div>
              </div>
            </section>
            <section class="form-section">
              <div class="section-number">3</div>
              <div class="section-content">
                <h3>Verifikasi wajah</h3>
                <p>Cukup foto wajah untuk verifikasi, tanpa perlu foto KTP. Foto dihapus setelah sewa selesai.</p>
                <input type="file" accept="image/*" capture="user" data-selfie-file hidden>
                <input type="hidden" name="selfie" value="">
                <button type="button" class="verify-box" data-selfie-btn>
                  <span class="camera-placeholder" data-selfie-ph></span>
                  <img class="selfie-thumb" data-selfie-preview alt="" hidden>
                  <span><strong data-selfie-title>Ambil foto wajah</strong><small data-selfie-sub>Tanpa masker atau kacamata hitam</small></span>
                  ${icon("arrow")}
                </button>
                <em data-err="selfie" hidden>Foto wajah wajib diambil</em>
                <small class="selfie-msg" data-selfie-msg hidden></small>
              </div>
            </section>
            <section class="form-section">
              <div class="section-number">4</div>
              <div class="section-content">
                <h3>Metode pembayaran</h3>
                <p>Pilih metode yang paling nyaman.</p>
                <div class="payment-list">
                  ${payments
                    .map(
                      ([name, sub], i) => `
                    <label class="${i === 0 ? "selected" : ""}">
                      <input type="radio" name="payment" value="${esc(name)}" ${i === 0 ? "checked" : ""}>
                      <span>${esc(name)}</span><small>${esc(sub)}</small>
                    </label>`,
                    )
                    .join("")}
                </div>
              </div>
            </section>
            <section class="terms">
              <label>
                <input type="checkbox" name="agree">
                <span>Saya telah membaca dan menyetujui <button type="button" class="link-btn" data-terms>Syarat &amp; Ketentuan Sewa</button></span>
              </label>
            </section>
          </div>
          <aside class="order-summary">
            <h3>Ringkasan pesanan</h3>
            <div class="summary-vehicle">
              <img src="${esc(v.image)}" alt="" decoding="async">
              <div><strong>${esc(v.name)}</strong><span>${esc(v.type)} · ${esc(v.transmission)}</span></div>
            </div>
            <dl>
              <div><dt>Harga sewa</dt><dd data-price-line>${formatPrice(v.price)} × 1 hari</dd></div>
              <div><dt>Biaya layanan</dt><dd>${formatPrice(SERVICE_FEE)}</dd></div>
              <div class="total"><dt>Total</dt><dd data-total>${formatPrice(v.price + SERVICE_FEE)}</dd></div>
            </dl>
            <p class="form-error" data-form-error hidden></p>
            <button class="primary-btn" type="submit" disabled>Konfirmasi &amp; bayar</button>
            <p class="summary-terms"><span data-terms-status>Centang persetujuan untuk melanjutkan.</span>
              <button type="button" class="link-btn" data-terms>Baca Syarat &amp; Ketentuan Sewa</button></p>
            <small>Pembayaran aman dan terverifikasi</small>
          </aside>
        </form>
      </div>`,
      { closeOnBackdrop: false },
    );

    normalizeImages(m.el);
    const form = $("form", m.el);
    let submitted = false;
    const showErrors = () =>
      $$("[data-err]", m.el).forEach((em) => {
        em.hidden = !(submitted && !form.elements[em.dataset.err].value.trim());
      });

    // ---- tanggal mulai: kalender pilih tanggal ----
    const startInput = form.elements.start;
    const dpTrigger = $("[data-date-trigger]", m.el);
    const dp = $("[data-datepicker]", m.el);
    const dpGrid = $("[data-dp-grid]", m.el);
    const minDate = parseIso(todayWib());
    const maxDate = new Date(minDate.getFullYear(), minDate.getMonth(), minDate.getDate() + MAX_ADVANCE_DAYS);
    let view = new Date(minDate.getFullYear(), minDate.getMonth(), 1);

    const updateDateText = () => {
      const start = parseIso(startInput.value);
      $("[data-date-text]", m.el).textContent = longDate(start);
      const end = new Date(start.getFullYear(), start.getMonth(), start.getDate() + days);
      $("[data-date-hint]", m.el).textContent = `Kembali: ${longDate(end)}`;
    };
    const renderDatepicker = () => {
      $("[data-dp-title]", m.el).textContent = view.toLocaleDateString("id-ID", { month: "long", year: "numeric" });
      const first = new Date(view.getFullYear(), view.getMonth(), 1);
      const offset = (first.getDay() + 6) % 7; // minggu dimulai Senin
      const total = new Date(view.getFullYear(), view.getMonth() + 1, 0).getDate();
      const todayStr = toIso(minDate);
      let html = "";
      for (let i = 0; i < offset; i++) html += "<span></span>";
      for (let d = 1; d <= total; d++) {
        const cur = new Date(view.getFullYear(), view.getMonth(), d);
        const iso = toIso(cur);
        const off = cur < minDate || cur > maxDate;
        const cls = [iso === startInput.value ? "sel" : "", iso === todayStr ? "today" : ""].join(" ").trim();
        html += `<button type="button" data-dp-day="${iso}" class="${cls}" ${off ? "disabled" : ""} ${iso === startInput.value ? 'aria-pressed="true"' : ""}>${d}</button>`;
      }
      dpGrid.innerHTML = html;
      const prev = $('[data-dp-nav="-1"]', m.el);
      const next = $('[data-dp-nav="1"]', m.el);
      prev.disabled = view <= new Date(minDate.getFullYear(), minDate.getMonth(), 1);
      next.disabled = view >= new Date(maxDate.getFullYear(), maxDate.getMonth(), 1);
    };
    const setDatepicker = (open) => {
      dp.hidden = !open;
      dpTrigger.setAttribute("aria-expanded", String(open));
      if (open) {
        const s = parseIso(startInput.value);
        view = new Date(s.getFullYear(), s.getMonth(), 1);
        renderDatepicker();
      }
    };
    dpTrigger.addEventListener("click", () => setDatepicker(dp.hidden));
    dp.addEventListener("click", (e) => {
      const nav = e.target.closest("[data-dp-nav]");
      if (nav) {
        view = new Date(view.getFullYear(), view.getMonth() + Number(nav.dataset.dpNav), 1);
        renderDatepicker();
        return;
      }
      const day = e.target.closest("[data-dp-day]");
      if (day && !day.disabled) {
        startInput.value = day.dataset.dpDay;
        updateDateText();
        setDatepicker(false);
        dpTrigger.focus();
      }
    });
    m.el.addEventListener("click", (e) => {
      if (!dp.hidden && !e.target.closest(".date-field")) setDatepicker(false);
    });
    m.el.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !dp.hidden) {
        e.stopPropagation();
        setDatepicker(false);
        dpTrigger.focus();
      }
    });

    // ---- lama sewa: slider atau tombol + / − (1–30 hari) ----
    const daysInput = form.elements.days; // input tersembunyi, dibaca saat kirim pesanan
    const range = $("[data-days-range]", m.el);
    let days = 1;
    const updateTotal = () => {
      $("[data-price-line]", m.el).textContent = `${formatPrice(v.price)} × ${days} hari`;
      $("[data-total]", m.el).textContent = formatPrice(v.price * days + SERVICE_FEE);
    };
    const setDays = (n) => {
      days = Math.min(MAX_DAYS, Math.max(1, Math.round(n) || 1));
      daysInput.value = String(days);
      range.value = String(days);
      range.style.setProperty("--p", `${((days - 1) / (MAX_DAYS - 1)) * 100}%`);
      $("[data-days-label]", m.el).textContent = `${days}H`;
      updateTotal();
      updateDateText();
    };
    range.addEventListener("input", () => setDays(Number(range.value)));
    $$("[data-step]", m.el).forEach((b) =>
      b.addEventListener("click", () => setDays(days + Number(b.dataset.step))),
    );
    setDays(1);

    // ---- verifikasi wajah: ambil selfie -> kompres -> unggah ke server ----
    const selfieFile = $("[data-selfie-file]", m.el);
    const selfieBtn = $("[data-selfie-btn]", m.el);
    const selfieThumb = $("[data-selfie-preview]", m.el);
    const selfiePh = $("[data-selfie-ph]", m.el);
    const selfieTitle = $("[data-selfie-title]", m.el);
    const selfieSub = $("[data-selfie-sub]", m.el);
    const selfieMsg = $("[data-selfie-msg]", m.el);
    let uploading = false;
    let thumbUrl = "";
    selfieBtn.addEventListener("click", () => {
      if (!uploading) selfieFile.click();
    });
    selfieFile.addEventListener("change", async () => {
      const file = selfieFile.files[0];
      selfieFile.value = "";
      if (!file || uploading) return;
      uploading = true;
      form.elements.selfie.value = "";
      selfieBtn.disabled = true;
      selfieMsg.hidden = true;
      selfieSub.textContent = "Mengunggah…";
      try {
        const blob = await compressImage(file);
        const fd = new FormData();
        fd.append("file", blob, "selfie.jpg");
        // headers kosong: biarkan browser mengisi Content-Type multipart beserta boundary-nya
        const { path } = await api("/api/upload-selfie", { method: "POST", body: fd, headers: {} });
        form.elements.selfie.value = path;
        if (thumbUrl) URL.revokeObjectURL(thumbUrl);
        thumbUrl = URL.createObjectURL(blob);
        selfieThumb.src = thumbUrl;
        selfieThumb.hidden = false;
        selfiePh.hidden = true;
        selfieTitle.textContent = "Foto wajah siap";
        selfieSub.textContent = "Ketuk untuk ambil ulang";
      } catch (err) {
        selfieSub.textContent = "Tanpa masker atau kacamata hitam";
        selfieMsg.textContent =
          err.status === 401
            ? "Sesi login berakhir. Silakan masuk lagi."
            : err.status && err.status < 500
              ? err.message
              : "Foto belum terunggah. Coba lagi.";
        selfieMsg.hidden = false;
      } finally {
        uploading = false;
        selfieBtn.disabled = false;
        showErrors();
      }
    });

    $$("[data-close]", m.el).forEach((b) => b.addEventListener("click", m.close));
    $$("[data-terms]", m.el).forEach((b) => b.addEventListener("click", openTerms));
    form.addEventListener("input", showErrors);
    form.addEventListener("change", () => {
      const agreed = form.elements.agree.checked;
      $("button[type=submit]", form).disabled = !agreed;
      $("[data-terms-status]", m.el).textContent = agreed
        ? "Syarat sewa sudah disetujui."
        : "Centang persetujuan untuk melanjutkan.";
      $$(".payment-list label", m.el).forEach((l) =>
        l.classList.toggle("selected", $("input", l).checked),
      );
    });
    let sending = false;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      submitted = true;
      showErrors();
      const f = form.elements;
      if (
        !(f.name.value.trim() && f.phone.value.trim() && f.email.value.trim() && f.selfie.value && f.agree.checked) ||
        sending ||
        uploading
      )
        return;
      setDays(Number(daysInput.value));
      sending = true;
      const btn = $("button[type=submit]", form);
      const fail = $("[data-form-error]", m.el);
      btn.disabled = true;
      btn.textContent = "Memproses…";
      fail.hidden = true;
      try {
        // Harga & total dihitung ulang di server; browser hanya mengirim pilihan.
        const order = await api("/api/orders", {
          method: "POST",
          body: JSON.stringify({
            vehicle_id: v.id,
            start_date: startInput.value,
            days,
            payment_method: f.payment.value,
            renter_name: f.name.value.trim(),
            renter_phone: f.phone.value.trim(),
            renter_email: f.email.value.trim(),
            selfie_path: f.selfie.value,
          }),
        });
        state.orders.unshift(toOrder(order));
        state.ordersStatus = "ready";
        state.user.phone = f.phone.value.trim();
        m.close();
        state.ordersOpen = true;
        renderOrders();
      } catch (err) {
        fail.textContent =
          err.status === 401
            ? "Sesi login berakhir. Silakan masuk lagi."
            : err.status && err.status < 500
              ? err.message
              : "Pesanan belum terkirim. Silakan coba lagi.";
        fail.hidden = false;
        btn.disabled = !f.agree.checked;
        btn.textContent = "Konfirmasi & bayar";
      } finally {
        sending = false;
      }
    });
  }

  // ---------- aksi ----------
  const goCatalog = () => $("#kendaraan").scrollIntoView({ behavior: "smooth" });
  function resetFilters() {
    state.type = "Semua";
    state.price = "Semua harga";
    state.search = "";
    $("#search").value = "";
    renderCatalog();
  }
  const setMenu = (open) => {
    state.menuOpen = open;
    $("#menu-wrap").hidden = !open;
    const t = $("#menu-toggle");
    t.innerHTML = icon(open ? "x" : "menu");
    t.setAttribute("aria-label", open ? "Tutup menu" : "Buka menu");
    t.setAttribute("aria-expanded", String(open));
    syncScrollLock();
  };
  const setFilter = (open) => {
    state.filterOpen = open;
    $("#filters").classList.toggle("open", open);
    $("#filter-backdrop").hidden = !open;
    syncScrollLock();
  };
  const setOrders = (open) => {
    state.ordersOpen = open;
    renderOrders();
  };

  const actions = {
    "skip-splash": () => $("#splash")?.remove(),
    "toggle-theme": () => {
      state.dark = !state.dark;
      applyTheme();
    },
    "toggle-menu": () => setMenu(!state.menuOpen),
    "close-menu": () => setMenu(false),
    "menu-terms": () => {
      setMenu(false);
      openTerms();
    },
    "open-orders": () => {
      setOrders(true);
      loadOrders(); // segarkan status terbaru (mis. sudah "Siap diambil")
    },
    account: () => (state.user ? openAccount() : goLogin()),
    login: goLogin,
    "reload-orders": loadOrders,
    "cancel-order": async (el) => {
      if (!confirm("Batalkan pesanan ini?")) return;
      el.disabled = true;
      try {
        const o = toOrder(await api(`/api/orders/${encodeURIComponent(el.dataset.orderId)}/cancel`, { method: "POST" }));
        state.orders = state.orders.map((x) => (x.id === o.id ? o : x));
      } catch (e) {
        alert(e.status && e.status < 500 ? e.message : "Pesanan belum bisa dibatalkan. Coba lagi.");
      }
      renderOrders();
    },
    "close-orders": () => setOrders(false),
    "open-filter": () => setFilter(true),
    "close-filter": () => setFilter(false),
    "open-terms": openTerms,
    "open-review": openReview,
    "go-catalog": goCatalog,
    "reset-filters": resetFilters,
    "clear-type": () => ((state.type = "Semua"), renderCatalog()),
    "clear-price": () => ((state.price = "Semua harga"), renderCatalog()),
    "clear-search": () => {
      state.search = "";
      $("#search").value = "";
      renderCatalog();
    },
    "reload-vehicles": loadVehicles,
    "reload-reviews": loadReviews,
  };

  document.addEventListener("click", (e) => {
    const actionEl = e.target.closest("[data-action]");
    if (actionEl && actions[actionEl.dataset.action]) {
      actions[actionEl.dataset.action](actionEl);
      return;
    }
    const typeEl = e.target.closest("[data-set-type]");
    if (typeEl && typeEl.type !== "radio") {
      state.type = typeEl.dataset.setType;
      renderCatalog();
      return;
    }
    const navEl = e.target.closest("[data-nav-type]");
    if (navEl) {
      e.preventDefault();
      state.type = navEl.dataset.navType;
      renderCatalog();
      // Beranda -> ke paling atas; Motor / Mobil -> ke daftar kendaraan
      if (state.type === "Semua") window.scrollTo({ top: 0, behavior: "smooth" });
      else goCatalog();
      return;
    }
    const card = e.target.closest(".vehicle-card[data-id]");
    if (card) {
      const v = state.vehicles.find((x) => x.id === card.dataset.id);
      if (v) openDetail(v);
    }
  });

  document.addEventListener("change", (e) => {
    const t = e.target;
    if (t.matches("input[data-set-type]")) {
      state.type = t.dataset.setType;
      renderCatalog();
    } else if (t.matches("input[data-set-price]")) {
      state.price = t.dataset.setPrice;
      renderCatalog();
    } else if (t.matches("select[data-sort]")) {
      state.sort = t.value;
      renderCatalog();
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.matches?.(".vehicle-card[data-id]")) {
      const v = state.vehicles.find((x) => x.id === e.target.dataset.id);
      if (v) openDetail(v);
    } else if (e.key === "Escape" && overlays.length) {
      overlays[overlays.length - 1].close();
    }
  });

  $("#search").addEventListener("input", (e) => {
    state.search = e.target.value;
    renderCatalog();
  });

  // ---------- mulai ----------
  applyTheme();
  setMenu(false);
  renderOrders();
  const SPLASH_MS = 3000; // samakan dengan --hold di .splash (style.css)
  setTimeout(() => $("#splash")?.remove(), SPLASH_MS + 600); // +600 ms: tunggu animasi naik selesai
  Promise.all([loadVehicles(), loadMe()]).then(resumePending);
  loadReviews();
})();
