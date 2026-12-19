import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FormDialog } from "./FormDialog";
import { Modal } from "./Modal";
import { hasBlockingDialog } from "./Overlay";

describe("blocking dialogs", () => {
  it("cover the window, outside the page that opened them", () => {
    const { container, unmount } = render(<Modal title="New schedule" onClose={vi.fn()}>x</Modal>);
    expect(container.contains(screen.getByRole("dialog"))).toBe(false);
    expect(hasBlockingDialog()).toBe(true);
    unmount();
    expect(hasBlockingDialog()).toBe(false);
  });

  it("close on the backdrop and Escape, not on a click inside", () => {
    const onClose = vi.fn();
    render(<FormDialog label="Add a node" onClose={onClose}><p>body</p></FormDialog>);
    fireEvent.click(screen.getByText("body"));
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("presentation"));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("leave the focus in the field being typed in when the parent renders again", () => {
    function Parent() {
      const [name, setName] = useState("");
      return (
        <FormDialog label="Add a node" onClose={() => setName("")}>
          {/* eslint-disable-next-line jsx-a11y/no-autofocus -- what is tested */}
          <input aria-label="Name" autoFocus value={name} onChange={(e) => setName(e.target.value)} />
        </FormDialog>
      );
    }
    render(<Parent />);
    const field = screen.getByLabelText("Name");
    expect(document.activeElement).toBe(field);
    fireEvent.change(field, { target: { value: "silver" } });
    expect(document.activeElement).toBe(field);
  });
});
