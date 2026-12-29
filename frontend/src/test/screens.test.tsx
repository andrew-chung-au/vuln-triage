import { QueryClient } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getUser, setUser } from "@/lib/auth";
import { NO_FILTERS, filterFindings } from "@/lib/findings";
import { routeTree } from "@/routeTree.gen";
import { ServiceError } from "@/services";
import { DEMO_CREDENTIALS, DEMO_OWNER_CREDENTIALS } from "@/services/mockData";
import { mockServices, resetMockData, resetMockSession } from "@/services/mockService";
import type { Asset, FindingStatus, FindingWithAsset } from "@/services/types";

vi.mock("@/services", async () => {
  const actual = await vi.importActual<typeof import("@/services")>("@/services");
  const { mockServices } = await vi.importActual<typeof import("@/services/mockService")>("@/services/mockService");
  return { ...actual, services: mockServices };
});

let base: FindingWithAsset;
let assets: Asset[];

beforeEach(async () => {
  vi.restoreAllMocks();
  resetMockData();
  resetMockSession();
  window.sessionStorage.clear();
  setUser(await mockServices.login(DEMO_CREDENTIALS.username, DEMO_CREDENTIALS.password));
  base = {
    ...(await mockServices.getFinding("f1")),
    status: "open", tier: "P1", stale: false, kevStale: false, epssStale: false, signalsChanged: false,
  };
  assets = await mockServices.listAssets();
});

afterEach(() => vi.unstubAllGlobals());

const owned = (name: string): Asset => ({ ...base.asset, id: name, name, ownerName: "Team", ownerEmail: "team@example.com" });
const ownerless = (name: string): Asset => ({ ...owned(name), ownerName: null, ownerEmail: null });

function finding(id: string, overrides: Partial<FindingWithAsset> = {}): FindingWithAsset {
  const asset = overrides.asset ?? owned("shop");
  return { ...base, id, package: `pkg-${id}`, vulnerabilityId: `GHSA-${id}`, cveId: `CVE-2026-${id}`, aliases: [], asset, assetId: asset.id, ...overrides };
}

function renderApp(path: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createRouter({ routeTree, context: { queryClient }, history: createMemoryHistory({ initialEntries: [path] }) });
  render(<RouterProvider router={router} />);
  return { router, queryClient };
}

const serve = (list: FindingWithAsset[]) => vi.spyOn(mockServices, "listFindings").mockResolvedValue(list);
const failure = () => new ServiceError("not_found", "Request failed (503).");
const ids = () => screen.queryAllByTestId("finding-row").map((r) => r.getAttribute("data-id"));
const search = (text: string) => fireEvent.change(screen.getByRole("searchbox", { name: "Search findings" }), { target: { value: text } });
const choose = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const tile = (label: string) => screen.getByText(label, { selector: "dt" }).parentElement!.querySelector("dd")!;

async function openFindings(list: FindingWithAsset[]) {
  serve(list);
  const app = renderApp("/findings");
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(`Showing ${list.length} of ${list.length} findings`));
  return app;
}

function useCards() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("max-width"), addEventListener: () => {}, removeEventListener: () => {},
  }));
}

describe("summary tiles", () => {
  const list = () => [
    finding("1"),
    finding("2", { asset: ownerless("orphan") }),
    finding("3", { status: "risk accepted", asset: ownerless("orphan") }),
    finding("4", { tier: "P2" }),
    finding("5", { tier: "P2", status: "withdrawn" }),
    finding("6", { tier: "P2", asset: { ...ownerless("half"), ownerName: "Only a name" } }),
    finding("7", { status: "fixed" }),
  ];

  it("counts status open only, and an asset with one owner field as owned", async () => {
    await openFindings(list());
    expect(tile("Open P1")).toHaveTextContent(/^2$/);
    expect(tile("Open P2")).toHaveTextContent(/^2$/);
    expect(tile("Awaiting owner")).toHaveTextContent(/^1$/);
    expect(tile("Fixed")).toHaveTextContent(/^1$/);
  });

  it("does not change with the filters", async () => {
    await openFindings(list());
    search("pkg-7");
    choose("Filter by tier", "P1");
    expect(ids()).toEqual(["7"]);
    expect(tile("Open P1")).toHaveTextContent(/^2$/);
    expect(tile("Open P2")).toHaveTextContent(/^2$/);
  });

  it("shows a real zero as 0", async () => {
    await openFindings([]);
    for (const label of ["Open P1", "Open P2", "Awaiting owner", "Fixed"]) expect(tile(label)).toHaveTextContent(/^0$/);
  });

  it("shows no number while loading or after a failure", async () => {
    let fail: (error: Error) => void = () => {};
    vi.spyOn(mockServices, "listFindings").mockReturnValue(new Promise((_, reject) => { fail = reject; }));
    renderApp("/findings");
    await screen.findByTestId("skeleton");
    expect(tile("Open P1")).not.toHaveTextContent(/\d/);
    act(() => fail(failure()));
    await screen.findByRole("alert");
    for (const label of ["Open P1", "Open P2", "Awaiting owner", "Fixed"]) expect(tile(label)).not.toHaveTextContent(/\d/);
  });
});

describe("search and filters", () => {
  const odd = () => finding("b", { package: "lib(x).*", vulnerabilityId: "GHSA-odd", cveId: null, aliases: [], asset: owned("wiki") });

  it.each([
    ["package", "LODASH"],
    ["asset name", "check"],
    ["vulnerability ID", "ghsa-zz"],
    ["CVE", "cve-2026-777"],
    ["alias", "pysec-9"],
    ["text with spaces around it", "  lodash  "],
  ])("matches part of the %s, ignoring case", async (_, text) => {
    const target = finding("a", {
      package: "lodash", vulnerabilityId: "GHSA-zzz", cveId: "CVE-2026-7777", aliases: ["PYSEC-99"], asset: owned("checkout"),
    });
    await openFindings([odd(), target]);
    search(text);
    expect(ids()).toEqual(["a"]);
  });

  it("reads pattern characters as plain text", async () => {
    await openFindings([finding("a"), odd()]);
    for (const text of ["(x", ").*", "lib(x).*"]) {
      search(text);
      expect(ids(), text).toEqual(["b"]);
    }
    search(".+");
    expect(ids()).toEqual([]);
    search("   ");
    expect(ids()).toEqual(["a", "b"]);
  });

  it("combines search with the asset, tier and status filters", async () => {
    await openFindings([
      finding("1", { package: "left" }),
      finding("2", { package: "left", tier: "P2" }),
      finding("3", { package: "left", tier: "P2", status: "fixed" }),
      finding("4", { package: "left", tier: "P2", status: "fixed", asset: owned("other") }),
      finding("5", { package: "right", tier: "P2", status: "fixed" }),
    ]);
    choose("Filter by tier", "P2");
    expect(ids()).toEqual(["2", "3", "4", "5"]);
    search("left");
    expect(ids()).toEqual(["2", "3", "4"]);
    choose("Filter by status", "fixed");
    expect(ids()).toEqual(["3", "4"]);
    choose("Filter by asset", "shop");
    expect(ids()).toEqual(["3"]);
  });

  it("keeps the server's order when filtering and grouping", async () => {
    // Deliberately not in tier order: the page must not repair it.
    const list = [
      finding("9", { tier: "P4", asset: owned("zeta") }),
      finding("1", { tier: "P1", asset: owned("alpha") }),
      finding("5", { tier: "P2", asset: owned("zeta") }),
      finding("3", { tier: "P4", asset: owned("alpha") }),
      finding("2", { tier: "P1", asset: owned("zeta") }),
    ];
    expect(filterFindings(list, { ...NO_FILTERS, tier: "P4" }).map((f) => f.id)).toEqual(["9", "3"]);
    await openFindings(list);
    expect(ids()).toEqual(["9", "1", "5", "3", "2"]);
    fireEvent.click(screen.getByLabelText("Group by asset"));
    expect(ids()).toEqual(["9", "5", "2", "1", "3"]);
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["zeta (3)", "alpha (2)"]);
    search("pkg");
    choose("Filter by tier", "P4");
    expect(ids()).toEqual(["9", "3"]);
  });

  it("offers Reset filters on no matches, which clears the filters but not the grouping", async () => {
    await openFindings([finding("1"), finding("2", { tier: "P2" })]);
    fireEvent.click(screen.getByLabelText("Group by asset"));
    choose("Filter by asset", "shop");
    choose("Filter by tier", "P2");
    choose("Filter by status", "open");
    search("no such thing");
    expect(screen.getByText("No matching findings")).toBeInTheDocument();
    expect(screen.queryByText("No findings")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Reset filters" }));
    expect(ids()).toEqual(["1", "2"]);
    expect(screen.getByRole("searchbox")).toHaveValue("");
    expect(screen.getByRole("searchbox")).toHaveFocus();
    for (const label of ["Filter by asset", "Filter by tier", "Filter by status"]) expect(screen.getByLabelText(label)).toHaveValue("all");
    expect(screen.getByLabelText("Group by asset")).toBeChecked();
  });

  it("says No findings, whatever filters are set, when none are loaded", async () => {
    await openFindings([]);
    search("anything");
    choose("Filter by tier", "P1");
    expect(screen.getByText("No findings")).toBeInTheDocument();
    expect(screen.queryByText("No matching findings")).toBeNull();
    expect(screen.queryByRole("button", { name: "Reset filters" })).toBeNull();
    expect(document.body).not.toHaveTextContent(/\bsafe\b|secure/i);
  });
});

describe("stale banner", () => {
  const banner = () => screen.queryByText(/Some findings are stale/);

  it.each(["stale", "kevStale", "epssStale"] as const)("shows when a finding has %s", async (flag) => {
    await openFindings([finding("1"), finding("2", { [flag]: true })]);
    expect(banner()).toHaveTextContent("last known data");
    expect(banner()).not.toHaveTextContent(/feed|KEV|EPSS/);
    expect(screen.queryByRole("button", { name: /retry|try again/i })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("is absent when no finding is stale", async () => {
    await openFindings([finding("1")]);
    expect(banner()).toBeNull();
  });
});

describe("findings request states", () => {
  it("announces loading and shows a skeleton", async () => {
    vi.spyOn(mockServices, "listFindings").mockReturnValue(new Promise(() => {}));
    renderApp("/findings");
    expect(await screen.findByTestId("skeleton")).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByRole("status")).toHaveTextContent("Loading findings");
    expect(screen.queryByText("No findings")).toBeNull();
  });

  it("shows an error, not an empty state, and Try again replaces it with the data", async () => {
    vi.spyOn(mockServices, "listFindings").mockRejectedValueOnce(failure()).mockResolvedValue([finding("1")]);
    renderApp("/findings");
    expect(await screen.findByRole("alert")).toHaveTextContent("Request failed (503).");
    expect(screen.queryByText(/^No (matching )?findings$/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("finding-row")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the findings on screen when a later refresh fails", async () => {
    const { queryClient } = await openFindings([finding("1")]);
    vi.spyOn(mockServices, "listFindings").mockRejectedValue(failure());
    await act(() => queryClient.refetchQueries({ queryKey: ["findings"] }));
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be refreshed");
    expect(ids()).toEqual(["1"]);
    expect(tile("Open P1")).toHaveTextContent(/^1$/);
  });

  it("after an expired session shows the error, and Sign out leads to login", async () => {
    const expired = new ServiceError("unauthenticated", "Not signed in.");
    vi.spyOn(mockServices, "listFindings").mockRejectedValue(expired);
    vi.spyOn(mockServices, "logout").mockRejectedValue(expired);
    const { router } = renderApp("/findings");
    expect(await screen.findByRole("alert")).toHaveTextContent("Not signed in.");
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/login"));
    expect(getUser()).toBeNull();
  });
});

describe("assets page states", () => {
  it("names only the assets with neither owner field in the banner", async () => {
    vi.spyOn(mockServices, "listAssets").mockResolvedValue([
      owned("fine"), ownerless("orphan-1"), { ...ownerless("name-only"), ownerName: "A" }, { ...ownerless("email-only"), ownerEmail: "a@example.com" }, ownerless("orphan-2"),
    ]);
    renderApp("/assets");
    const banner = await screen.findByText(/have no owner/);
    expect(banner).toHaveTextContent("2 assets have no owner: orphan-1, orphan-2.");
  });

  it("shows no banner when every asset has an owner", async () => {
    vi.spyOn(mockServices, "listAssets").mockResolvedValue([owned("fine")]);
    renderApp("/assets");
    await screen.findByText("fine");
    expect(screen.queryByText(/no owner/)).toBeNull();
  });

  it("links to Register asset when there are none", async () => {
    vi.spyOn(mockServices, "listAssets").mockResolvedValue([]);
    renderApp("/assets");
    expect(await screen.findByText("No assets yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Register asset" })).toHaveAttribute("href", "/assets/new");
  });

  it("shows an error when the assets fail, and Try again loads them", async () => {
    vi.spyOn(mockServices, "listAssets").mockRejectedValueOnce(failure()).mockResolvedValue([owned("fine")]);
    renderApp("/assets");
    expect(await screen.findByRole("alert")).toHaveTextContent("The assets could not be loaded");
    expect(screen.queryByText("No assets yet")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("fine")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  describe("a later refresh that fails (#283)", () => {
    // An owned asset with one finding and an ownerless asset with none, loaded successfully.
    async function openAssets() {
      const shop = owned("shop");
      vi.spyOn(mockServices, "listAssets").mockResolvedValue([shop, ownerless("orphan")]);
      vi.spyOn(mockServices, "listFindings").mockResolvedValue([finding("1", { asset: shop })]);
      const app = renderApp("/assets");
      await screen.findByText("1 finding");
      return app;
    }

    function expectLoadedDataOnScreen() {
      expect(screen.getByText("shop")).toBeInTheDocument();
      expect(screen.getAllByText("orphan").length).toBeGreaterThan(0);
      expect(screen.getByText("1 finding")).toBeInTheDocument();
      expect(screen.getByText("none")).toBeInTheDocument();
      expect(screen.queryByText("unavailable")).toBeNull();
      expect(screen.getByText(/1 asset has no owner/)).toHaveTextContent(
        "1 asset has no owner: orphan. Owner notifications are held until an owner email is set.",
      );
    }

    it("keeps the assets, their counts and the banner when the assets refresh fails", async () => {
      const { queryClient } = await openAssets();
      vi.spyOn(mockServices, "listAssets").mockRejectedValue(failure());
      await act(() => queryClient.refetchQueries({ queryKey: ["assets"] }));
      expect(await screen.findByRole("alert")).toHaveTextContent("The assets could not be refreshed");
      expectLoadedDataOnScreen();
    });

    it("keeps the assets and their counts, with no unavailable, when the findings refresh fails", async () => {
      const { queryClient } = await openAssets();
      vi.spyOn(mockServices, "listFindings").mockRejectedValue(failure());
      await act(() => queryClient.refetchQueries({ queryKey: ["findings"] }));
      expect(await screen.findByRole("alert")).toHaveTextContent("The finding counts could not be refreshed");
      expectLoadedDataOnScreen();
    });
  });

  it("still shows the assets, with unavailable counts, when only the findings fail", async () => {
    vi.spyOn(mockServices, "listFindings").mockRejectedValue(failure());
    renderApp("/assets");
    expect(await screen.findAllByText("unavailable")).toHaveLength(assets.length);
    expect(screen.queryByText("none")).toBeNull();
    expect(screen.getByRole("alert")).toHaveTextContent("The finding counts could not be loaded");
  });
});

describe("cards on a narrow screen", () => {
  it("shows each finding once, as a list instead of a table, with every marker", async () => {
    useCards();
    await openFindings([
      finding("1", { signalsChanged: true, stale: true, kev: "KEV: listed", kevStale: true, epss: 0.5, epssStale: true }),
      finding("2", { asset: ownerless("orphan"), epss: null }),
    ]);
    expect(screen.queryByRole("table")).toBeNull();
    const cards = within(screen.getByRole("list", { name: "Findings" })).getAllByRole("listitem");
    expect(cards).toHaveLength(2);
    for (const text of ["KEV: listed (stale)", "EPSS: 0.50 (stale)", "signals changed", "stale", "open", "Owner: Team"]) {
      expect(within(cards[0]!).getByText(text)).toBeInTheDocument();
    }
    expect(within(cards[1]!).getByText("ownerless")).toBeInTheDocument();
    expect(within(cards[1]!).getByText("EPSS: n/a")).toBeInTheDocument();
    expect(screen.getByLabelText("Group by asset")).toBeInTheDocument();
  });

  it("labels every value on an asset card", async () => {
    useCards();
    vi.spyOn(mockServices, "listAssets").mockResolvedValue([owned("shop")]);
    renderApp("/assets");
    const card = (await screen.findByRole("heading", { name: "shop" })).closest("li")!;
    expect(screen.queryByRole("table")).toBeNull();
    expect(within(card).getAllByRole("term").map((t) => t.textContent)).toEqual(["Scan status", "Criticality", "Internet-facing", "Owner", "Findings"]);
    expect(within(card).getByRole("button", { name: "Re-scan shop" })).toBeInTheDocument();
  });

  it("uses tables with column headers on a wide screen", async () => {
    await openFindings([finding("1")]);
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Tier", "Asset", "Package", "Status", "Why it ranks here"]);
  });
});

describe("finding detail", () => {
  const open = async (f: FindingWithAsset) => {
    vi.spyOn(mockServices, "getFinding").mockResolvedValue(f);
    renderApp(`/findings/${f.id}`);
    await screen.findByRole("heading", { name: "Why this rank" });
  };

  const STATUSES: FindingStatus[] = ["open", "risk accepted", "fixed", "withdrawn"];
  const ROLES = { "security lead": DEMO_CREDENTIALS, "asset owner": DEMO_OWNER_CREDENTIALS };
  it.each(STATUSES.flatMap((status) => (Object.keys(ROLES) as (keyof typeof ROLES)[]).map((role) => [status, role] as const)))(
    "has no Mark fixed or Reassign owner control for a finding that is %s, as a %s",
    async (status, role) => {
      const user = await mockServices.login(ROLES[role].username, ROLES[role].password);
      expect(user.role).toBe(role);
      setUser(user);
      await open(finding("1", { status }));
      expect(document.body).not.toHaveTextContent(/mark (as )?fixed|reassign/i);
      const controls = [...screen.getAllByRole("button"), ...screen.getAllByRole("link")];
      for (const c of controls) expect(c).not.toHaveAccessibleName(/fixed|owner/i);
      expect(screen.queryAllByRole("link", { name: "Accept risk" })).toHaveLength(status === "open" ? 1 : 0);
    },
  );

  const signal = (text: string) => screen.getByText(text, { selector: "li span" }).closest("li")!;
  const TICK = "M8 12l3 3 5.5-6";
  const ticked = (text: string) => signal(text).querySelector("path")!.getAttribute("d")!.includes(TICK);

  it("ticks only the values that raise the rank", async () => {
    await open(finding("1", { kev: "KEV: listed", epss: 0.87, asset: { ...owned("a"), criticality: "critical", internetFacing: true } }));
    expect(ticked("KEV: listed")).toBe(true);
    expect(ticked("internet-facing: yes")).toBe(true);
    expect(ticked("criticality: critical")).toBe(true);
  });

  it.each(["KEV: not listed", "KEV: n/a (no CVE)"] as const)("never ticks %s or other negative or missing values", async (kev) => {
    await open(finding("1", { kev, epss: null, asset: { ...owned("a"), criticality: "low", internetFacing: false } }));
    for (const text of [kev, "EPSS: n/a", "internet-facing: no", "criticality: low"]) expect(ticked(text), text).toBe(false);
  });

  it("uses the green fixed version style only when there is a fixed version", async () => {
    const box = () => screen.getByRole("heading", { name: "Fixed version" }).parentElement!;
    await open(finding("1", { fixedVersion: "9.9.9" }));
    expect(box()).toHaveClass("bg-fixed");
    expect(box()).toHaveTextContent("9.9.9");
    cleanup();
    await open(finding("2", { fixedVersion: null }));
    expect(box()).not.toHaveClass("bg-fixed");
    expect(box()).toHaveTextContent("no fixed version");
  });

  it("mutes the labels of the installed and affected versions, but not the one on green", async () => {
    await open(finding("1", { fixedVersion: "9.9.9", affectedRanges: [{ range: "< 9.9.9", fixedVersion: "9.9.9" }] }));
    expect(screen.getByRole("heading", { name: "Installed" })).toHaveClass("text-muted-foreground");
    expect(screen.getByRole("heading", { name: /^Affected range/ })).toHaveClass("text-muted-foreground");
    expect(screen.getByRole("heading", { name: "Fixed version" })).not.toHaveClass("text-muted-foreground");
  });

  it("shows API text as plain text, with the advisory as the only link to another site", async () => {
    const evil = "<img src=x> https://evil.example/ [x](https://evil.example)";
    await open(finding("1", {
      vulnerabilityId: evil, aliases: [evil], rankReason: evil, affectedRanges: [{ range: evil, fixedVersion: null }], briefStatus: "available",
      brief: { summary: evil, impact: evil, remediation: evil, fixVersion: null, referenceLink: "https://osv.dev/vulnerability/X" },
    }));
    expect(screen.getByTestId("rank-reason")).toHaveTextContent(evil);
    expect(document.querySelector('img[src="x"]')).toBeNull();
    const external = screen.getAllByRole("link").map((a) => a.getAttribute("href")!).filter((href) => !href.startsWith("/"));
    expect(external).toEqual(["https://osv.dev/vulnerability/X"]);
  });
});

describe("field labels", () => {
  it("are in the mono font on the register page, each on its own field", async () => {
    renderApp("/assets/new");
    await screen.findByRole("button", { name: "Register" });
    for (const name of ["Name (required)", "Owner name (optional)", "Owner email (optional)", "Criticality", "Internet-facing", "Repository URL"]) {
      expect(screen.getByLabelText(name)).toBeInTheDocument();
      expect(screen.getByText(name), name).toHaveClass("font-mono", "font-medium");
      expect(screen.getByText(name), name).not.toHaveClass("font-semibold");
    }
  });

  it("stay in the body font on the login page", async () => {
    setUser(null);
    renderApp("/login");
    for (const name of ["Username", "Password"]) {
      expect(await screen.findByText(name)).toHaveClass("font-semibold");
      expect(screen.getByText(name)).not.toHaveClass("font-mono");
    }
  });
});

describe("back links", () => {
  it.each([
    ["/findings/f1", "← Findings", "/findings"],
    ["/findings/f1/accept", "← Back to finding", "/findings/f1"],
    ["/assets/new", "← Assets", "/assets"],
  ])("%s has the link %j, with the arrow drawn once, as an icon", async (path, name, href) => {
    renderApp(path);
    const link = await screen.findByRole("link", { name });
    expect(link).toHaveAttribute("href", href);
    expect(link.querySelectorAll('svg[aria-hidden="true"]')).toHaveLength(1);
    // The character is not in the packaged fonts, so it must take no space.
    expect(screen.getByText(name)).toHaveClass("first-letter:text-[0px]");
  });
});

describe("accept risk", () => {
  it("has a static notice and a Cancel link that records nothing", async () => {
    const accept = vi.spyOn(mockServices, "acceptRisk");
    const { router } = renderApp("/findings/f1/accept");
    expect(await screen.findByText(/human decision recorded permanently/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "half-written" } });
    fireEvent.click(screen.getByRole("link", { name: "Cancel" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/findings/f1"));
    expect(accept).not.toHaveBeenCalled();
    expect((await mockServices.getFinding("f1")).status).toBe("open");
  });

  it("sets the notice in the body font and the reason label in the mono font", async () => {
    renderApp("/findings/f1/accept");
    const notice = await screen.findByText(/human decision recorded permanently/);
    expect(notice).toHaveClass("type-small", "font-medium");
    expect(notice).not.toHaveClass("type-mono-sm");
    const label = screen.getByText("Reason (required)");
    expect(label).toHaveClass("font-mono", "font-medium");
    expect(label).not.toHaveClass("font-semibold");
  });

  it("keeps the back link and says what went wrong when the finding cannot be loaded", async () => {
    vi.spyOn(mockServices, "getFinding").mockRejectedValue(failure());
    renderApp("/findings/f1/accept");
    expect(await screen.findByRole("alert")).toHaveTextContent("The finding could not be loaded");
    expect(screen.getByRole("link", { name: "← Back to finding" })).toBeInTheDocument();
    expect(screen.queryByLabelText(/Reason/)).toBeNull();
  });
});

describe("page frame", () => {
  const toggles = () => screen.getAllByRole("switch", { name: "Dark mode" });

  it.each(["/findings", "/findings/f1", "/findings/f1/accept", "/assets", "/assets/new"])(
    "%s has one theme toggle, the logo once, the user's name, Sign out and the page links",
    async (path) => {
      renderApp(path);
      expect(await screen.findByRole("button", { name: "Sign out" })).toBeInTheDocument();
      expect(toggles()).toHaveLength(1);
      expect(screen.getAllByRole("link", { name: "VulnTriage" })).toHaveLength(1);
      expect(screen.queryByRole("img", { name: "VulnTriage" })).toBeNull();
      expect(screen.getByText(getUser()!.displayName)).toBeInTheDocument();
      const nav = within(screen.getByRole("navigation", { name: "Primary" }));
      expect(nav.getByRole("link", { name: "Findings" })).toBeInTheDocument();
      expect(nav.getByRole("link", { name: "Assets" })).toBeInTheDocument();
    },
  );

  it("the login page has one toggle and one logo, and no sample data or role limit", async () => {
    setUser(null);
    renderApp("/login");
    await screen.findByRole("button", { name: "Sign in" });
    expect(toggles()).toHaveLength(1);
    expect(screen.getAllByRole("img", { name: "VulnTriage" })).toHaveLength(1);
    expect(document.body).not.toHaveTextContent(/v3|v2\.14|security lead/i);
  });

  it.each(["/nope", "/assets/nope/nope"])("the not-found page at %s has one toggle", async (path) => {
    renderApp(path);
    await screen.findByRole("heading", { name: "Page not found" });
    expect(toggles()).toHaveLength(1);
  });

  it("the error page has one toggle, and Try again recovers from a malformed response", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.spyOn(console, "warn").mockImplementation(() => {});
    vi.spyOn(mockServices, "listFindings").mockResolvedValueOnce({ nope: 1 } as never).mockResolvedValue([finding("1")]);
    renderApp("/findings");
    await screen.findByRole("heading", { name: "This page didn't load" });
    expect(toggles()).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("finding-row")).toBeInTheDocument();
  });
});
