"use client";
// Light / dark theme. The choice ("light", "dark" or "auto" = follow the
// system) is kept in the browser; the effective theme is set as
// data-theme on <html>, which switches the colour tokens of globals.css.
import { useEffect, useState } from "react";
import { THEME_KEY as KEY } from "./themeScript";

export type ThemeMode = "light" | "dark" | "auto";
export type Theme = "light" | "dark";

const EVENT = "quiz-theme-change";

export function storedMode(): ThemeMode {
  if (typeof window === "undefined") return "auto";
  const m = localStorage.getItem(KEY);
  return m === "light" || m === "dark" ? m : "auto";
}

function resolve(mode: ThemeMode): Theme {
  if (mode !== "auto") return mode;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function setMode(mode: ThemeMode) {
  localStorage.setItem(KEY, mode);
  document.documentElement.dataset.theme = resolve(mode);
  window.dispatchEvent(new Event(EVENT));
}

/** The chosen mode, kept in sync across components and with the system setting. */
export function useThemeMode(): [ThemeMode, (m: ThemeMode) => void] {
  const [mode, setState] = useState<ThemeMode>("auto");
  useEffect(() => {
    setState(storedMode());
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const sync = () => {
      const m = storedMode();
      setState(m);
      document.documentElement.dataset.theme = resolve(m);
    };
    window.addEventListener(EVENT, sync);
    media.addEventListener("change", sync);
    return () => {
      window.removeEventListener(EVENT, sync);
      media.removeEventListener("change", sync);
    };
  }, []);
  return [mode, setMode];
}

/** The theme in effect now (light while printing, so charts print on white). */
export function useTheme(): Theme {
  const [theme, setTheme] = useState<Theme>("light");
  useEffect(() => {
    const read = () => setTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
    read();
    const obs = new MutationObserver(read);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    const before = () => setTheme("light");
    window.addEventListener("beforeprint", before);
    window.addEventListener("afterprint", read);
    return () => {
      obs.disconnect();
      window.removeEventListener("beforeprint", before);
      window.removeEventListener("afterprint", read);
    };
  }, []);
  return theme;
}
