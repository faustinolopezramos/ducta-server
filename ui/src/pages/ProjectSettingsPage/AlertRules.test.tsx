import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: { url: string; body?: unknown }[] = [];
let rules: unknown[] = [];

vi.mock("../../api/client", () => ({
  default: {
    get: (url: string) => {
      if (url === "/auth/me") return Promise.resolve({ data: { id: "u", username: "u", permissions: ["*"] } });
      if (url.endsWith("/alerts")) return Promise.resolve({ data: { rules } });
      return Promise.reject(new Error(url));
    },
    post: (url: string, body: unknown) => {
      calls.push({ url, body });
      rules = [{ when: ["failure"], pipelines: ["*"], channels: [{ type: "slack", webhook_env: "SLACK_WEBHOOK_URL", to: [], configured: false }] }];
      return Promise.resolve({ data: { index: 0 } });
    },
  },
}));

const { AlertRules } = await import("./AlertRules");

const renderRules = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <AlertRules projectId="demo" />
      </MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => {
  calls.length = 0;
  rules = [];
});

describe("AlertRules", () => {
  it("adds a Slack rule that names the environment variable, never the URL", async () => {
    renderRules();
    const add = await screen.findByRole("button", { name: "Add alert" });
    await waitFor(() => expect((add as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(add);

    const form = screen.getByRole("form", { name: "New alert" });
    expect(screen.getByRole("checkbox", { name: "A run fails" })).toBeChecked();
    fireEvent.click(screen.getByRole("checkbox", { name: "A quality gate blocks a run" }));
    fireEvent.change(screen.getByLabelText(/Environment variable with the URL/), { target: { value: "SLACK_WEBHOOK_URL" } });
    fireEvent.submit(form);

    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0].url).toBe("/projects/demo/alerts");
    expect(calls[0].body).toEqual({
      when: ["failure", "quality_gate"],
      pipelines: ["*"],
      channels: [{ type: "slack", webhook_env: "SLACK_WEBHOOK_URL" }],
    });
    expect(await screen.findByText("SLACK_WEBHOOK_URL")).toBeTruthy();
  });

  it("asks for recipients when the channel is email", async () => {
    renderRules();
    const add = await screen.findByRole("button", { name: "Add alert" });
    await waitFor(() => expect((add as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(add);
    fireEvent.change(screen.getByLabelText("Send to"), { target: { value: "email" } });
    expect(screen.getByLabelText(/Recipients/)).toBeTruthy();
    expect(screen.queryByLabelText(/Environment variable/)).toBeNull();
  });
});
