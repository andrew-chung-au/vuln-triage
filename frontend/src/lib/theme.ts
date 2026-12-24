import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";

// index.html repeats the key and the rule below in an inline script, so the
// right theme is set before the first paint. Keep the two in step.
export const THEME_KEY = "vulntriage-theme";
const SYSTEM_DARK = "(prefers-color-scheme: dark)";

const listeners = new Set<() => void>();

/** The user's stored choice; anything but "light" or "dark" counts as no choice. */
function readChoice(): Theme | null {
  try {
    const stored = window.localStorage.getItem(THEME_KEY);
    return stored === "light" || stored === "dark" ? stored : null;
  } catch {
    return null;
  }
}

let choice = readChoice();

/** The user's choice, or the system setting until there is one. */
export function getTheme(): Theme {
  return choice ?? (window.matchMedia(SYSTEM_DARK).matches ? "dark" : "light");
}

function apply() {
  document.documentElement.classList.toggle("dark", getTheme() === "dark");
  listeners.forEach((listener) => listener());
}

export function setTheme(theme: Theme) {
  choice = theme;
  try {
    window.localStorage.setItem(THEME_KEY, theme);
  } catch {
    // Storage can be unavailable; the choice then lasts until the page is reloaded.
  }
  apply();
}

window.matchMedia(SYSTEM_DARK).addEventListener("change", apply);
apply();

export function useTheme(): Theme {
  return useSyncExternalStore((listener) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }, getTheme);
}
