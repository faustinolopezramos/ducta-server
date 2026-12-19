import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

let permissions: string[] = ["*"];
const calls: { method: string; url: string; body?: unknown }[] = [];
const org = {
  id: "c1", slug: "erp", name: "ERP", scope: "organization", owner: "admin", kind: "postgresql", config: {},
  credential_mode: "shared", status: "registered", last_test: { ok: true }, access: "manage",
};

vi.mock("../../api/client", () => {
  const client = {
    get: (url: string) => {
      if (url === "/auth/me") return Promise.resolve({ data: { id: "u", username: "ana", permissions } });
      if (url === "/connections") return Promise.resolve({ data: [org] });
      if (url.endsWith("/grants")) return Promise.resolve({ data: [{ username: "eva", permission: "use", granted_by: "admin" }] });
      return Promise.resolve({ data: {} });
    },
    post: (url: string, body: unknown) => { calls.push({ method: "post", url, body }); return Promise.resolve({ data: { ok: true } }); },
    put: (url: string, body: unknown) => { calls.push({ method: "put", url, body }); return Promise.resolve({ data: {} }); },
    delete: (url: string) => { calls.push({ method: "delete", url }); return Promise.resolve({ data: {} }); },
  };
  return { default: client, executionClient: client };
});

const { ConnectionsPanel } = await import("./ConnectionsPanel");

const renderPanel = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ConnectionsPanel projectId="demo" /></MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => { permissions = ["*"]; calls.length = 0; });

describe("ConnectionsPanel", () => {
  it("lists a connection, its grants, and binds it to the project within a scope", async () => {
    renderPanel();
    expect(await screen.findByText("ERP")).toBeTruthy();
    expect(await screen.findByText(/eva: Use in projects/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Only these tables/), { target: { value: "public.orders, public.customers" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Use in this project" }).at(-1)!);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/sources/bind"))).toBe(true));
    expect(calls.find((c) => c.url.endsWith("/sources/bind"))!.body).toEqual({
      connection_id: "c1", name: "erp", scope: { tables: ["public.orders", "public.customers"] },
    });
  });

  it("creates a connection with its secrets sent once", async () => {
    renderPanel();
    await screen.findByText("ERP");
    // The form waits behind its button.
    expect(screen.queryByLabelText("Name")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Add connection" }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Sales DB" } });
    fireEvent.change(screen.getByLabelText("Host"), { target: { value: "db.corp" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "pw" } });
    fireEvent.click(screen.getByRole("button", { name: "Test and save" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/connections")).toBe(true));
    const body = calls.find((c) => c.url === "/connections")!.body as any;
    expect(body.config).toEqual({ host: "db.corp" }) ;
    expect(body.credentials).toEqual({ password: "pw" });
    expect(body.scope).toBe("personal");
  });

  it("suspends and grants only for whoever manages it", async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Suspend" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/connections/c1/suspend")).toBe(true));
  });
});
