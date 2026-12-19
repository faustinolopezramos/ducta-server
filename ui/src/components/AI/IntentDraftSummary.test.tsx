import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { IntentSummary, readIntent } from "./IntentDraftSummary";

const YAML = `
want: Sales per category
from: [raw.orders]
produces: gold.sales
grain: [category]
columns:
  category: {type: string}
  total: {type: double, rule: sum of amount}
examples:
  - name: two orders
    given:
      raw.orders:
        - {id: 1, note: a, channel: web, store: x, category: toys, amount: 10}
    expect:
      - {category: toys, total: 10}
`;

const summary = (yaml: string) => render(<IntentSummary intent={readIntent("intents/x.intent.yaml", yaml)!} />);
const given = () =>
  [...screen.getByRole("table", { name: /given/ }).querySelectorAll("th")].map((th) => th.textContent);

describe("IntentSummary", () => {
  it("keeps the column a result is computed from when only a word of its name is shared", () => {
    summary(`
want: Calculate the average tuition per country and level.
from: [bronze.education.education_costs]
produces: gold.education.average_tuition
grain: [Country, Level]
columns:
  Country: {type: string}
  Level: {type: string}
  Average_Tuition: {type: double}
examples:
  - name: avg
    given:
      bronze.education.education_costs:
        - {Country: USA, City: Boston, University: Harvard, Level: Graduate, Tuition_USD: 50000, Living_Cost_Index: 1.2, Rent_USD: 3000}
    expect: [{Country: USA, Level: Graduate, Average_Tuition: 50000}]
`);
    expect(given()).toEqual(["Country", "Level", "Tuition_USD"]);
    // It says what Ducta knows, not that the rest is unused.
    expect(screen.getByRole("button", { name: "Show 4 more columns the result does not name" })).toBeTruthy();
  });

  it("hides nothing when a result column has no visible origin", () => {
    summary(`
want: Revenue per store
grain: [store]
columns: {store: {type: string}, revenue: {type: double}}
examples:
  - name: one
    given: {raw.sales: [{store: a, qty: 2, price: 5, channel: web, note: x, day: 1}]}
    expect: [{store: a, revenue: 10}]
`);
    expect(given()).toEqual(["store", "qty", "price", "channel", "note", "day"]);
    expect(screen.queryByRole("button", { name: /more columns/ })).toBeNull();
  });

  it("keeps the column whose value the intent filters on", () => {
    summary(`
want: Amount per store; cancelled orders do not count
grain: [store]
columns: {store: {type: string}, amount: {type: double}}
examples:
  - name: one
    given: {raw.sales: [{store: a, amount: 5, status: cancelled, channel: web, note: x, day: 1, hour: 2}]}
    expect: []
`);
    expect(given()).toEqual(["store", "amount", "status"]);
  });

  it("shows the columns the result uses first and folds the rest of a wide source", () => {
    render(<IntentSummary intent={readIntent("intents/gold.sales.intent.yaml", YAML)!} />);
    const heads = () =>
      [...screen.getByRole("table", { name: "two orders: given raw.orders" }).querySelectorAll("th")].map((th) => th.textContent);
    expect(heads()).toEqual(["category", "amount"]);
    fireEvent.click(screen.getByRole("button", { name: /Show 4 more columns/ }));
    expect(heads()).toEqual(["category", "amount", "id", "note", "channel", "store"]);
  });
});
