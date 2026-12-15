// Before the first paint: with no saved choice, follow the system light or dark setting.
// The toggle in the header saves the choice in the "theme" cookie, which the server then renders directly.
(function () {
  if (/(?:^|; )theme=/.test(document.cookie)) return;
  if (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches) {
    document.documentElement.dataset.theme = "dark";
  }
})();
