// Runs before first paint to avoid a theme flash. Light unless the user chose dark, or the OS prefers dark and no choice is saved.
(function () {
  var theme = 'light';
  try {
    var saved = localStorage.getItem('axonloop-theme');
    if (saved === 'light' || saved === 'dark') theme = saved;
    else if (window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches) theme = 'dark';
  } catch (e) { /* storage blocked: keep light */ }
  document.documentElement.setAttribute('data-theme', theme);
})();
