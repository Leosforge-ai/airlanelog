/* Applies the reader's colour choice before the first paint, so the page never flashes the wrong theme. It is a file of this site, not inline code (the CSP allows scripts from this origin only).
   It reads one value from localStorage, "airlanelog-theme" ("light" or "dark"), and sets a class on <html>. No cookie, nothing is sent anywhere. Keep in step with src/lib/theme.ts. */
(function () {
  try {
    var choice = window.localStorage.getItem('airlanelog-theme')
    if (choice === 'light' || choice === 'dark') document.documentElement.classList.add('theme-' + choice)
  } catch (e) {
    /* storage blocked: follow the system setting */
  }
})()
