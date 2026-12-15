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
