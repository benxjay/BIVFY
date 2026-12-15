// Cek perubahan data tiap 10 detik; kalau ada, halaman di-refresh (tanpa intro).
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
    fetch("/api/version", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
      if (last === null) last = j.v;
      else if (j.v !== last) { last = j.v; reload(); }
    }).catch(function () {});
  }
  setInterval(check, 10000);
  setInterval(function () { if (dirty && !document.hidden && !typing()) { dirty = false; location.reload(); } }, 2000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) check(); });
  check();
})();
