// Sends uncaught script errors of the website to /api/v1/client-errors (ADR-0014). No personal data: only the
// message, the stack and the page path without parameters. At most 5 reports per page, duplicates skipped.
(function () {
  var sent = 0, seen = {};
  function report(message, stack) {
    message = String(message || "").slice(0, 1000);
    if (!message || sent >= 5 || seen[message]) return;
    seen[message] = 1; sent += 1;
    var body = JSON.stringify({ source: "web", message: message, stack: String(stack || "").slice(0, 8000),
      page: location.pathname });
    try {
      if (navigator.sendBeacon) navigator.sendBeacon("/api/v1/client-errors", new Blob([body], { type: "application/json" }));
      else fetch("/api/v1/client-errors", { method: "POST", headers: { "Content-Type": "application/json" }, body: body, keepalive: true });
    } catch (e) { /* reporting must never break the page */ }
  }
  window.addEventListener("error", function (e) {
    if (e.filename && e.filename.indexOf(location.origin) !== 0) return; // extensions and foreign scripts
    report(e.message, e.error && e.error.stack);
  });
  window.addEventListener("unhandledrejection", function (e) {
    var r = e.reason || {};
    report(r.message || r, r.stack);
  });
})();
