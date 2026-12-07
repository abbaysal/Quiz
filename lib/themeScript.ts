// Kept apart from lib/theme.ts (a client module) so the root layout, a
// server component, can inline it.
export const THEME_KEY = "quiz-theme";

/** Runs before the page is painted (inline in <head>), so there is no flash. */
export const THEME_SCRIPT = `(function(){try{var m=localStorage.getItem("${THEME_KEY}")||"auto";var d=m==="dark"||(m==="auto"&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.dataset.theme=d?"dark":"light";}catch(e){}})();`;
