import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

const get = vi.fn();
vi.mock("./client", () => ({ default: { get: (...a: unknown[]) => get(...a) } }));

const { useQualityScore } = await import("./qualityApi");

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider>
);

describe("useQualityScore", () => {
  it("treats a run with no reports (404) as empty, and tells the client not to toast it", async () => {
    get.mockRejectedValueOnce({ response: { status: 404, data: { detail: "No quality reports for run 'r1'." } } });
    const { result } = renderHook(() => useQualityScore("r1"), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toBeNull();
    expect(get.mock.calls[0][1]).toMatchObject({ expectedStatuses: [404] });
  });

  it("still fails on other errors", async () => {
    get.mockRejectedValueOnce({ response: { status: 500, data: { detail: "boom" } } });
    const { result } = renderHook(() => useQualityScore("r2"), { wrapper });
    await waitFor(() => expect(result.current.isError).toBe(true));
  });
});

describe("useExecutionLogs", () => {
  it("reads a run with no logs on the server (404) as no logs, without a toast", async () => {
    const { useExecutionLogs } = await import("./queries/executions");
    get.mockRejectedValueOnce({ response: { status: 404, data: { detail: "Execution x not found" } } });
    const { result } = renderHook(() => useExecutionLogs("x"), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toEqual([]);
    expect(get.mock.calls.at(-1)?.[1]).toMatchObject({ expectedStatuses: [404] });
  });
});
