import { fireEvent, render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const list: { atBottom?: (b: boolean) => void } = {};
vi.mock("react-virtuoso", () => ({
  Virtuoso: ({ atBottomStateChange }: { atBottomStateChange: (b: boolean) => void }) => {
    list.atBottom = atBottomStateChange;
    return <div data-testid="rows" />;
  },
}));

import { InlineLogs } from ".";
import { useLogsStore } from "../../../store/logsStore";

const logs = [{ id: "e-0", timestamp: 1, level: "INFO" as const, message: "a" }];

describe("log follow", () => {
  beforeEach(() => useLogsStore.setState({ autoScroll: true }));

  it("keeps following when new lines push the end out of view", () => {
    render(<InlineLogs isRunning logs={logs as never} />);
    list.atBottom!(false);
    expect(useLogsStore.getState().autoScroll).toBe(true);
  });

  it("stops when the reader scrolls up, and follows again at the end", () => {
    const { getByTestId } = render(<InlineLogs isRunning logs={logs as never} />);
    fireEvent.wheel(getByTestId("rows"));
    list.atBottom!(false);
    expect(useLogsStore.getState().autoScroll).toBe(false);
    list.atBottom!(true);
    expect(useLogsStore.getState().autoScroll).toBe(true);
  });
});
