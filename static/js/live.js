// --- Perbaikan tampilan foto kendaraan ---------------------------------------
// 1) Foto tidak dipotong: seluruh kendaraan tampil (object-fit: contain).
// 2) Kendaraan tanpa foto / foto gagal dimuat: tampilkan gambar pengganti, bukan ikon rusak.
(function () {
  var PH = "data:image/svg+xml;utf8," + encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="#e8e5e6"/>' +
    '<path d="M95 190l16-45q5-14 20-14h138q15 0 22 11l25 36h14q11 0 11 11v26H95z" fill="#b9b2b4"/>' +
    '<circle cx="140" cy="218" r="18" fill="#8d8588"/><circle cx="290" cy="218" r="18" fill="#8d8588"/>' +
    '<text x="200" y="266" text-anchor="middle" font-family="sans-serif" font-size="16" fill="#8d8588">Foto belum tersedia</text></svg>');
  var css = document.createElement("style");
  css.textContent = 'img[src*="/storage/v1/object/public/"]{object-fit:contain!important}';
  document.head.appendChild(css);
  function isVehicleImg(img) {
    var s = img.getAttribute("src");
    return !s || s.indexOf("/storage/v1/object/public/") > -1;
  }
  function fix(img) {
    if (img.dataset.ph || !isVehicleImg(img)) return;
    img.dataset.ph = "1";
    img.src = PH;
    img.style.objectFit = "contain";
  }
  document.addEventListener("error", function (e) {
    if (e.target && e.target.tagName === "IMG") fix(e.target);
  }, true);
  function scan(root) {
    var list = root.tagName === "IMG" ? [root] : (root.querySelectorAll ? root.querySelectorAll("img") : []);
    Array.prototype.forEach.call(list, function (img) {
      if (!img.getAttribute("src") || (img.complete && img.naturalWidth === 0 && img.getAttribute("src"))) fix(img);
    });
  }
  new MutationObserver(function (ms) {
    ms.forEach(function (m) { Array.prototype.forEach.call(m.addedNodes, function (n) { if (n.nodeType === 1) scan(n); }); });
  }).observe(document.documentElement, { childList: true, subtree: true });
  window.addEventListener("load", function () { scan(document.body); });
})();

// Cek perubahan data tiap 15 detik; kalau ada, halaman di-refresh (tanpa intro).
(function () {
  var last = null, dirty = false;
  function typing() {
    var a = document.activeElement;
    return a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName);
  }
  function reload() {
    if (document.hidden || typing()) { dirty = true; return; }
    location.reload();
  }
  function check() {
    if (document.hidden) return; // tab tidak terlihat: jangan nembak server
    fetch("/api/version", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
      if (last === null) last = j.v;
      else if (j.v !== last) { last = j.v; reload(); }
    }).catch(function () {});
  }
  setInterval(check, 15000);
  setInterval(function () { if (dirty && !document.hidden && !typing()) { dirty = false; location.reload(); } }, 2000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) check(); });
  check();
})();
