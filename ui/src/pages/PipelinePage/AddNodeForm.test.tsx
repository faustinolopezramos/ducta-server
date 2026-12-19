import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AddNodeForm } from "./AddNodeForm";

vi.mock("../../hooks/useWorkMode", () => ({ useWorkMode: () => ({ mode: "engineering", canEngineer: true }) }));

const open = (props: Partial<Parameters<typeof AddNodeForm>[0]> = {}) => {
  const onAdd = vi.fn();
  render(<AddNodeForm onAdd={onAdd} onCancel={() => {}} datasets={["sources.orders", "silver.orders.clean"]} {...props} />);
  return onAdd;
};
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("AddNodeForm", () => {
  it("names an input's parameter after its dataset as it is typed, until the alias is written by hand", () => {
    open();
    type("Input dataset 1", "s");
    type("Input dataset 1", "sources.orders");
    expect((screen.getByLabelText("Input parameter alias 1") as HTMLInputElement).value).toBe("orders");
    type("Input parameter alias 1", "df");
    type("Input dataset 1", "sources.customers");
    expect((screen.getByLabelText("Input parameter alias 1") as HTMLInputElement).value).toBe("df");
  });

  it("refuses a new output the catalog could not place, and says what name would do", () => {
    const onAdd = open();
    type("Name*", "silver.clean_orders");
    type("Output dataset 1", "silver.orders_clean");
    expect(screen.getByRole("alert")).toHaveTextContent("A new dataset is named layer.folder.table, e.g. silver.orders.orders_clean");
    expect(screen.queryByText("New dataset, added to the catalog")).toBeNull();
    const add = screen.getByRole("button", { name: "Add node" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);

    type("Output dataset 1", "silver.orders.orders_clean");
    expect(screen.getByText("New dataset, added to the catalog")).toBeInTheDocument();
    fireEvent.click(add);
    expect(onAdd).toHaveBeenCalledTimes(1);
  });

  it("takes an existing dataset as an output whatever its name", () => {
    open({ datasets: ["silver.legacy"] });
    type("Output dataset 1", "silver.legacy");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the server's refusal inside the form", () => {
    open({ error: "silver.x has no 'path'" });
    expect(screen.getByRole("alert")).toHaveTextContent("silver.x has no 'path'");
  });
});
