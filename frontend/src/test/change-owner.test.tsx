// #280: a security lead sets, changes or clears an asset's owner from the dashboard.
import { QueryClient } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setUser } from "@/lib/auth";
import { routeTree } from "@/routeTree.gen";
import { ServiceError } from "@/services";
import { DEMO_CREDENTIALS, DEMO_OWNER_CREDENTIALS } from "@/services/mockData";
import { httpServices } from "@/services/httpService";
import { mockServices, resetMockData, resetMockSession } from "@/services/mockService";
import type { Services } from "@/services/types";

vi.mock("@/services", async () => {
  const actual = await vi.importActual<typeof import("@/services")>("@/services");
  const { mockServices } = await vi.importActual<typeof import("@/services/mockService")>("@/services/mockService");
  return { ...actual, services: mockServices };
});

// The services the app is typed against; updateAsset is the method #280 adds.
const svc = mockServices as Services;

async function signInAsLead() {
  resetMockData();
  resetMockSession();
  window.sessionStorage.clear();
  setUser(await mockServices.login(DEMO_CREDENTIALS.username, DEMO_CREDENTIALS.password));
}

async function signInAsOwner() {
  resetMockSession();
  setUser(await mockServices.login(DEMO_OWNER_CREDENTIALS.username, DEMO_OWNER_CREDENTIALS.password));
}

beforeEach(async () => {
  vi.restoreAllMocks();
  await signInAsLead();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderApp(path: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createRouter({ routeTree, context: { queryClient }, history: createMemoryHistory({ initialEntries: [path] }) });
  render(<RouterProvider router={router} />);
  return { router, queryClient };
}

function useCards() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("max-width"), addEventListener: () => {}, removeEventListener: () => {},
  }));
}

const nameField = () => screen.getByLabelText("Owner name") as HTMLInputElement;
const emailField = () => screen.getByLabelText("Owner email") as HTMLInputElement;
const type = (field: HTMLElement, value: string) => fireEvent.change(field, { target: { value } });
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save owner" }));
const ownerOf = async (id: string) => (await mockServices.getAsset(id));

async function openForm(assetId: string) {
  const app = renderApp(`/assets/${assetId}/owner`);
  await screen.findByLabelText("Owner email");
  return app;
}

describe("updateAsset in the services layer", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends PATCH /api/assets/{id} with the CSRF header, the cookie and only the given fields", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    vi.stubGlobal("fetch", (url: string, init: RequestInit = {}) => {
      calls.push({ url, init });
      return Promise.resolve(new Response(JSON.stringify({ id: "a1" }), { status: 200, headers: { "Content-Type": "application/json" } }));
    });
    await httpServices.updateAsset("a1", { ownerEmail: "new@example.com" });
    const call = calls[0]!;
    expect(call.url).toBe("/api/assets/a1");
    expect(call.init.method).toBe("PATCH");
    expect(call.init.credentials).toBe("include");
    expect((call.init.headers as Record<string, string>)["X-Requested-With"]).toBe("XMLHttpRequest");
    expect(JSON.parse(call.init.body as string)).toEqual({ ownerEmail: "new@example.com" });
  });

  it("maps a 403 body to a forbidden ServiceError", async () => {
    vi.stubGlobal("fetch", () =>
      Promise.resolve(new Response(JSON.stringify({ code: "forbidden", message: "Not allowed." }), { status: 403, headers: { "Content-Type": "application/json" } })));
    await expect(httpServices.updateAsset("a1", { ownerName: "X" })).rejects.toMatchObject({ code: "forbidden" });
  });

  it("the mock trims, turns blanks into null and returns the updated asset", async () => {
    const updated = await svc.updateAsset("a1", { ownerName: "  New team  ", ownerEmail: "  new@example.com " });
    expect(updated).toMatchObject({ id: "a1", ownerName: "New team", ownerEmail: "new@example.com" });
    const cleared = await svc.updateAsset("a1", { ownerName: "   ", ownerEmail: null });
    expect(cleared).toMatchObject({ ownerName: null, ownerEmail: null });
    expect(await ownerOf("a1")).toMatchObject({ ownerName: null, ownerEmail: null });
  });

  it("the mock refuses an empty body, an extra field and a bad email with validation, and changes nothing", async () => {
    const before = await ownerOf("a1");
    await expect(svc.updateAsset("a1", {})).rejects.toMatchObject({ code: "validation" });
    await expect(svc.updateAsset("a1", { name: "renamed" } as never)).rejects.toMatchObject({ code: "validation" });
    await expect(svc.updateAsset("a1", { repositoryUrl: "https://github.com/a/b" } as never)).rejects.toMatchObject({ code: "validation" });
    await expect(svc.updateAsset("a1", { ownerEmail: "not an email" })).rejects.toMatchObject({ code: "validation" });
    expect(await ownerOf("a1")).toEqual(before);
  });

  it("the mock checks in the contract order: 401, 404, 403, 422", async () => {
    await expect(svc.updateAsset("nope", { ownerName: "X" })).rejects.toMatchObject({ code: "not_found" });
    await signInAsOwner();
    await expect(svc.updateAsset("nope", { ownerName: "X" })).rejects.toMatchObject({ code: "not_found" });
    await expect(svc.updateAsset("a1", {})).rejects.toMatchObject({ code: "forbidden" });
    await expect(svc.updateAsset("a1", { ownerName: "X" })).rejects.toMatchObject({ code: "forbidden" });
    expect(await ownerOf("a1")).toMatchObject({ ownerName: "Payments team" });
    resetMockSession();
    await expect(svc.updateAsset("a1", { ownerName: "X" })).rejects.toMatchObject({ code: "unauthenticated" });
  });
});

describe("the Change owner control", () => {
  it("is on every asset for a security lead, with the asset's name in its accessible name", async () => {
    renderApp("/assets");
    const link = await screen.findByRole("link", { name: /Change owner.*payments-api/ });
    expect(link).toHaveAttribute("href", "/assets/a1/owner");
    expect(screen.getAllByRole("link", { name: /^Change owner/ })).toHaveLength((await mockServices.listAssets()).length);
  });

  it("is on every asset card on a narrow screen", async () => {
    useCards();
    renderApp("/assets");
    const list = await screen.findByRole("list", { name: "Assets" });
    expect(within(list).getAllByRole("link", { name: /^Change owner/ })).toHaveLength((await mockServices.listAssets()).length);
  });

  it("is absent for an asset owner", async () => {
    await signInAsOwner();
    renderApp("/assets");
    await screen.findByText("payments-api");
    expect(screen.queryByRole("link", { name: /Change owner/ })).toBeNull();
  });

  it("is not on finding detail, which has no Reassign owner control either", async () => {
    renderApp("/findings/f1");
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByText(/Reassign owner/i)).toBeNull();
    expect(screen.queryByRole("link", { name: /Change owner/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /(Change|Reassign) owner/i })).toBeNull();
  });
});

describe("the owner form", () => {
  it("opens with the current owner name and email filled in", async () => {
    await openForm("a1");
    expect(nameField().value).toBe("Payments team");
    expect(emailField().value).toBe("payments-team@example.com");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("payments-api");
  });

  it("says the change applies to the whole asset and when an asset owner can accept risk", async () => {
    await openForm("a1");
    const page = document.body.textContent ?? "";
    expect(page).toMatch(/applies to the whole asset and every finding on it/);
    expect(page).toMatch(/asset owner can accept risk only while their sign-in email matches the owner email/);
  });

  it("does not say a name releases held notifications or that an email was or will be delivered", async () => {
    await openForm("a4");
    const page = (document.body.textContent ?? "").toLowerCase();
    expect(page).not.toMatch(/releas/);
    expect(page).not.toMatch(/deliver|will be sent|has been sent|will receive/);
  });

  it("sends no request when nothing changed", async () => {
    const update = vi.spyOn(mockServices, "updateAsset");
    await openForm("a1");
    save();
    expect(await screen.findByText("Nothing has changed.")).toBeInTheDocument();
    expect(update).not.toHaveBeenCalled();
  });

  it("sends no request when the only difference is spaces at either end", async () => {
    const update = vi.spyOn(mockServices, "updateAsset");
    await openForm("a1");
    type(nameField(), "  Payments team ");
    save();
    expect(await screen.findByText("Nothing has changed.")).toBeInTheDocument();
    expect(update).not.toHaveBeenCalled();
  });

  it("sends only the owner field that changed, with spaces removed", async () => {
    const update = vi.spyOn(mockServices, "updateAsset");
    await openForm("a1");
    type(emailField(), "  new-team@example.com ");
    save();
    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(update).toHaveBeenCalledWith("a1", { ownerEmail: "new-team@example.com" });
  });

  it("sends a blank field as null", async () => {
    const update = vi.spyOn(mockServices, "updateAsset");
    await openForm("a1");
    type(nameField(), "   ");
    save();
    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(update).toHaveBeenCalledWith("a1", { ownerName: null });
  });

  it("never sends criticality, internetFacing, name or repositoryUrl", async () => {
    const update = vi.spyOn(mockServices, "updateAsset");
    await openForm("a1");
    type(nameField(), "Other team");
    type(emailField(), "other@example.com");
    save();
    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    const body = update.mock.calls[0]![1] as Record<string, unknown>;
    expect(Object.keys(body).sort()).toEqual(["ownerEmail", "ownerName"]);
    for (const key of ["criticality", "internetFacing", "name", "repositoryUrl"]) expect(body).not.toHaveProperty(key);
  });

  it("says the asset becomes ownerless before saving when both fields are cleared, and not when only one is", async () => {
    await openForm("a1");
    expect(screen.queryByText(/ownerless/i)).toBeNull();
    type(nameField(), "");
    expect(screen.queryByText(/ownerless/i)).toBeNull();
    type(emailField(), "");
    expect(await screen.findByText(/Saving makes this asset ownerless/)).toBeInTheDocument();
    type(emailField(), "a@example.com");
    expect(screen.queryByText(/ownerless/i)).toBeNull();
  });

  it("shows the fixed message for an invalid email, sends nothing and keeps what was typed", async () => {
    const update = vi.spyOn(mockServices, "updateAsset");
    await openForm("a1");
    type(nameField(), "Typed name");
    type(emailField(), "not-an-email");
    save();
    expect(await screen.findByRole("alert")).toHaveTextContent("Owner email must be an email address.");
    expect(update).not.toHaveBeenCalled();
    expect(nameField().value).toBe("Typed name");
    expect(emailField().value).toBe("not-an-email");
  });

  it("links the invalid-email message to the email field, and only that message", async () => {
    vi.spyOn(mockServices, "updateAsset").mockRejectedValue(new ServiceError("forbidden", "Only a security lead can do this."));
    await openForm("a1");
    expect(emailField()).not.toHaveAttribute("aria-describedby");
    type(emailField(), "not-an-email");
    save();
    const alert = await screen.findByRole("alert");
    expect(emailField()).toHaveAttribute("aria-invalid", "true");
    expect(emailField()).toHaveAccessibleDescription("Owner email must be an email address.");
    expect(alert.id).toBe(emailField().getAttribute("aria-describedby"));
    // A server error is not about the email field, so it is not linked to it.
    type(emailField(), "fine@example.com");
    expect(emailField()).not.toHaveAttribute("aria-describedby");
    save();
    expect(await screen.findByRole("alert")).toHaveTextContent("Only a security lead can do this.");
    expect(emailField()).not.toHaveAttribute("aria-describedby");
    expect(emailField()).not.toHaveAttribute("aria-invalid", "true");
  });

  it("Cancel returns to Assets and changes nothing", async () => {
    const update = vi.spyOn(mockServices, "updateAsset");
    const { router } = await openForm("a1");
    type(emailField(), "changed@example.com");
    fireEvent.click(screen.getByRole("link", { name: "Cancel" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/assets"));
    expect(update).not.toHaveBeenCalled();
    expect(await ownerOf("a1")).toMatchObject({ ownerEmail: "payments-team@example.com" });
  });

  it("sends one request when Save is pressed twice quickly", async () => {
    let release!: () => void;
    const update = vi.spyOn(mockServices, "updateAsset").mockImplementation(
      () => new Promise((resolve) => { release = () => resolve({} as never); }),
    );
    await openForm("a1");
    type(emailField(), "once@example.com");
    const button = screen.getByRole("button", { name: "Save owner" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(update).toHaveBeenCalledTimes(1);
    await act(async () => release());
  });

  it("has labelled fields and a keyboard-reachable Save button", async () => {
    await openForm("a1");
    for (const el of [nameField(), emailField(), screen.getByRole("button", { name: "Save owner" })]) {
      expect(el.tabIndex).toBeGreaterThanOrEqual(0);
    }
  });
});

describe("a failed save", () => {
  const failures: [string, ServiceError][] = [
    ["401", new ServiceError("unauthenticated", "Your session has expired.")],
    ["403", new ServiceError("forbidden", "Only a security lead can do this.")],
    ["404", new ServiceError("not_found", "Asset not found.")],
    ["422", new ServiceError("validation", "The email is not valid.")],
    ["network", new ServiceError("validation", "Could not reach the server.")],
  ];

  for (const [label, error] of failures) {
    it(`shows the ${label} error, keeps what was typed and leaves the shown owner unchanged`, async () => {
      vi.spyOn(mockServices, "updateAsset").mockRejectedValue(error);
      const { router } = await openForm("a1");
      type(nameField(), "Typed name");
      type(emailField(), "typed@example.com");
      save();
      expect(await screen.findByRole("alert")).toHaveTextContent(error.message);
      expect(nameField().value).toBe("Typed name");
      expect(emailField().value).toBe("typed@example.com");
      expect(router.state.location.pathname).toBe("/assets/a1/owner");
      expect(screen.getByRole("button", { name: "Save owner" })).toBeEnabled();
      expect(await ownerOf("a1")).toMatchObject({ ownerName: "Payments team", ownerEmail: "payments-team@example.com" });
    });
  }
});

describe("after a save", () => {
  it("returns to Assets, which show the new owner, and the banner drops an asset that now has one", async () => {
    renderApp("/assets");
    expect(await screen.findByText(/1 asset has no owner: internal-wiki/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: /Change owner.*internal-wiki/ }));
    await screen.findByLabelText("Owner email");
    type(nameField(), "Docs team");
    type(emailField(), "docs-owner@example.com");
    save();
    const cell = await screen.findByTestId("asset-owner-a4");
    await waitFor(() => expect(cell).toHaveTextContent("docs-owner@example.com"));
    expect(screen.queryByText(/have no owner|has no owner/)).toBeNull();
  });

  it("makes an asset ownerless in the banner when both fields are cleared", async () => {
    renderApp("/assets/a1/owner");
    await screen.findByLabelText("Owner email");
    type(nameField(), "");
    type(emailField(), "");
    save();
    expect(await screen.findByText(/1 asset has no owner|2 assets have no owner/)).toHaveTextContent(/payments-api/);
  });

  it("shows only a name, with the missing email as a dash and no ownerless flag", async () => {
    renderApp("/assets/a1/owner");
    await screen.findByLabelText("Owner email");
    type(emailField(), "");
    save();
    const cell = await screen.findByTestId("asset-owner-a1");
    await waitFor(() => expect(cell).toHaveTextContent("Payments team—"));
    expect(cell).not.toHaveTextContent("ownerless");
  });

  it("shows the new owner on Findings and on finding detail without a reload", async () => {
    const tile = () => screen.getByText("Awaiting owner", { selector: "dt" }).parentElement!.querySelector("dd")!;
    const app = renderApp("/findings");
    await screen.findAllByText("ownerless");
    await waitFor(() => expect(tile()).not.toHaveTextContent(/^0$/));
    await act(async () => { await app.router.navigate({ to: "/assets/$assetId/owner", params: { assetId: "a4" } }); });
    await screen.findByLabelText("Owner email");
    type(emailField(), "wiki@example.com");
    save();
    await waitFor(() => expect(app.router.state.location.pathname).toBe("/assets"));
    await act(async () => { await app.router.navigate({ to: "/findings" }); });
    await waitFor(() => expect(screen.queryAllByText("ownerless")).toHaveLength(0));
    expect(tile()).toHaveTextContent(/^0$/);
    const onWiki = (await mockServices.listFindings()).find((f) => f.assetId === "a4")!;
    await act(async () => { await app.router.navigate({ to: "/findings/$findingId", params: { findingId: onWiki.id } }); });
    expect(await screen.findByText("wiki@example.com")).toBeInTheDocument();
    expect(screen.queryByText("ownerless")).toBeNull();
  });
});

describe("the ownerless banner", () => {
  it("says that notifications are held until an owner email is set", async () => {
    renderApp("/assets");
    const banner = await screen.findByText(/has no owner/);
    expect(banner).toHaveTextContent("Owner notifications are held until an owner email is set.");
  });
});

describe("who may change an owner", () => {
  it("offers an asset owner no form at the form's URL and sends nothing", async () => {
    await signInAsOwner();
    const update = vi.spyOn(mockServices, "updateAsset");
    renderApp("/assets/a1/owner");
    expect(await screen.findByText("Only a security lead can change an asset's owner.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Owner email")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save owner" })).toBeNull();
    expect(update).not.toHaveBeenCalled();
  });

  it("keeps the API refusal in force: a direct update by an asset owner is forbidden and changes nothing", async () => {
    await signInAsOwner();
    await expect(svc.updateAsset("a1", { ownerEmail: "taken@example.com" })).rejects.toMatchObject({ code: "forbidden" });
    expect(await ownerOf("a1")).toMatchObject({ ownerEmail: "payments-team@example.com" });
  });

  it("says when the asset cannot be loaded and offers no form", async () => {
    renderApp("/assets/nope/owner");
    expect(await screen.findByRole("alert")).toHaveTextContent("The asset could not be loaded");
    expect(screen.queryByLabelText("Owner email")).toBeNull();
  });
});
