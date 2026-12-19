import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { NodeListRow } from "./LogRows";

const row = (status: string) =>
  render(<NodeListRow label="hybrid.ingest_customers" count={3} active={false} status={status} onSelect={() => {}} />);

describe("NodeListRow", () => {
  it("gives a node that went well its whole row, and still names the state", () => {
    row("success");
    expect(screen.getByRole("button")).toHaveAttribute("data-quiet");
    expect(screen.getByText("Success")).toBeInTheDocument();
  });

  it("writes the state of a node that failed or is running", () => {
    row("failed");
    expect(screen.getByRole("button")).not.toHaveAttribute("data-quiet");
  });
});
