// Before the first paint: with no saved choice, follow the system light or dark setting.
// The toggle in the header saves the choice in the "theme" cookie, which the server then renders directly.
(function () {
  // Scroll-reveal hides blocks only when scripts run, so a page without JS (or with a script error) stays readable.
  document.documentElement.classList.add("js");
  if (/(?:^|; )theme=/.test(document.cookie)) return;
  if (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches) {
    document.documentElement.dataset.theme = "dark";
  }
})();
