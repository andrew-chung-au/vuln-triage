import { useSyncExternalStore } from "react";

// Below this width the findings and assets tables do not fit, so they are shown
// as cards. It matches Tailwind's "lg" breakpoint.
const CARD_LAYOUT = "(max-width: 1023px)";

function subscribe(onChange: () => void) {
  const query = window.matchMedia(CARD_LAYOUT);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

/**
 * True when lists are shown as cards instead of tables. The component renders
 * one or the other, so each item is in the page once at any width.
 */
export function useCardLayout(): boolean {
  return useSyncExternalStore(subscribe, () => window.matchMedia(CARD_LAYOUT).matches);
}
