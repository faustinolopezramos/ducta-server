import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const cancel = vi.fn();
vi.mock("../../api/mutations", () => ({ useCancelExecution: () => ({ mutate: cancel, isPending: false }) }));
vi.mock("../../hooks/usePermission", () => ({ usePermission: () => true, requiresPermission: () => "" }));

import { StopStreamButton } from "./StopStreamButton";

describe("StopStreamButton", () => {
  beforeEach(() => cancel.mockClear());

  it("stops the whole stream, after asking", async () => {
    render(<StopStreamButton executionId="e1" name="live" />);
    await userEvent.click(screen.getByRole("button", { name: "Stop stream" }));
    expect(cancel).not.toHaveBeenCalled();
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("Stop live?");
    expect(dialog).toHaveTextContent("resumes each from its checkpoint");
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop stream" }));
    expect(cancel).toHaveBeenCalledWith("e1", expect.anything());
  });

  it("does not stop anything when the question is dismissed", async () => {
    render(<StopStreamButton executionId="e1" name="live" />);
    await userEvent.click(screen.getByRole("button", { name: "Stop stream" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(cancel).not.toHaveBeenCalled();
  });
});
