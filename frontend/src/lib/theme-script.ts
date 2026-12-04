// This script runs before React hydration to prevent theme flash
export const themeScript = `
(function() {
  try {
    var stored = JSON.parse(localStorage.getItem('theme-storage') || '{}').state?.theme;
    var effectiveTheme = stored === 'light' ? 'light' : 'dark';
    document.documentElement.classList.remove('light', 'dark');
    document.documentElement.classList.add(effectiveTheme);
    document.documentElement.setAttribute('data-theme', effectiveTheme);
  } catch (e) {
    document.documentElement.classList.add('dark');
    document.documentElement.setAttribute('data-theme', 'dark');
  }
})();
`
