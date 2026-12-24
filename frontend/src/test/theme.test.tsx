import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import indexHtml from "../../index.html?raw";

const KEY = "vulntriage-theme";
const isDark = () => document.documentElement.classList.contains("dark");

/** A system colour setting the test can change. */
function stubSystem(dark: boolean) {
  const listeners = new Set<() => void>();
  const query = {
    matches: dark,
    addEventListener: (_: string, fn: () => void) => listeners.add(fn),
    removeEventListener: (_: string, fn: () => void) => listeners.delete(fn),
  };
  vi.stubGlobal("matchMedia", () => query);
  return (next: boolean) => {
    query.matches = next;
    listeners.forEach((fn) => fn());
  };
}

function blockStorage() {
  const blocked = () => {
    throw new DOMException("blocked", "SecurityError");
  };
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);
}

/** Loads the module again, as a page load does. */
async function openPage() {
  vi.resetModules();
  const { ThemeToggle } = await import("@/components/vt/ThemeToggle");
  return render(<ThemeToggle />);
}

const toggle = () => screen.getByRole("switch", { name: "Dark mode" });

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.classList.remove("dark");
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("theme", () => {
  it("follows the system setting, and keeps following it, until the user chooses", async () => {
    const setSystem = stubSystem(true);
    await openPage();
    expect(isDark()).toBe(true);
    expect(toggle()).toHaveAttribute("aria-checked", "true");

    act(() => setSystem(false));
    expect(isDark()).toBe(false);
    expect(toggle()).toHaveAttribute("aria-checked", "false");
    expect(window.localStorage.getItem(KEY)).toBeNull();
  });

  it("keeps the user's choice over a system change and a reload", async () => {
    const setSystem = stubSystem(false);
    const page = await openPage();
    fireEvent.click(toggle());
    expect(isDark()).toBe(true);
    expect(toggle()).toHaveAttribute("aria-checked", "true");

    act(() => setSystem(true));
    act(() => setSystem(false));
    expect(isDark()).toBe(true);

    page.unmount();
    document.documentElement.classList.remove("dark");
    await openPage();
    expect(isDark()).toBe(true);
  });

  it.each(["", "DARK", "blue", "null"])("treats the stored value %j as no choice", async (stored) => {
    window.localStorage.setItem(KEY, stored);
    const setSystem = stubSystem(true);
    await openPage();
    expect(isDark()).toBe(true);
    act(() => setSystem(false));
    expect(isDark()).toBe(false);
  });

  it("still switches when storage is unavailable", async () => {
    blockStorage();
    stubSystem(false);
    await openPage();
    expect(isDark()).toBe(false);
    fireEvent.click(toggle());
    expect(isDark()).toBe(true);
    fireEvent.click(toggle());
    expect(isDark()).toBe(false);
  });
});

describe("the first-paint script in index.html", () => {
  const script = indexHtml.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? "";
  const run = () => new Function(script)();

  it("runs before the app's module script and uses the app's storage key", () => {
    expect(script).toContain(`"${KEY}"`);
    expect(indexHtml.indexOf("<script>")).toBeLessThan(indexHtml.indexOf('type="module"'));
  });

  it.each([
    ["dark", false, true],
    ["light", true, false],
    [null, true, true],
    [null, false, false],
    ["blue", true, true],
    ["blue", false, false],
  ])("with the stored value %j and system dark %j, dark is %j", (stored, system, expected) => {
    if (stored !== null) window.localStorage.setItem(KEY, stored);
    stubSystem(system);
    run();
    expect(isDark()).toBe(expected);
  });

  it("follows the system setting when storage is unavailable", () => {
    blockStorage();
    stubSystem(true);
    run();
    expect(isDark()).toBe(true);
  });
});

describe("theme tokens", () => {
  const root = resolve(__dirname, "..");
  const files = import.meta.glob(["../routes/**/*.tsx", "../components/**/*.tsx"], { query: "?raw", import: "default", eager: true }) as Record<string, string>;

  it("keeps hard-coded colours out of routes and components, except the SVG artwork", () => {
    expect(Object.keys(files).length).toBeGreaterThan(15);
    const colour = /#[0-9a-f]{3,8}\b|\b(?:rgb|hsl|oklch)a?\(|\b(?:bg|text|border|ring|fill|stroke|outline)-(?:black|white|(?:red|green|blue|yellow|amber|orange|gray|zinc|slate|neutral|stone)-\d+)/i;
    const offenders = Object.entries(files)
      .filter(([path]) => !path.endsWith("/vt/Brand.tsx"))
      .filter(([, source]) => colour.test(source))
      .map(([path]) => path);
    expect(offenders).toEqual([]);
  });

  it("loads the fonts from the app's own packages, not from another site", () => {
    const css = readFileSync(resolve(root, "styles.css"), "utf8");
    expect(css).toContain('@import "@fontsource-variable/inter/wght.css"');
    expect(css).toContain('@import "@fontsource-variable/jetbrains-mono/wght.css"');
    expect(css + indexHtml).not.toMatch(/https?:\/\//);
  });
});
