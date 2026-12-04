import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import AnswerCard from "../components/AnswerCard";
import WaitingStrip from "../components/WaitingStrip";
import CategoryChoice from "../components/CategoryChoice";
import { migrateQaLog } from "../storage";

const estimate = {
  question: "how much alcohol for 80 people",
  group: "quantities",
  agent: "logistics",
  text: "For 80 guests over 4 hours…",
  source_kind: "estimate",
  source_label: "GEP estimate, worked out from the assumptions shown",
  rows: [{ label: "Beer", value: "72 bottles", note: "650 ml" }],
  assumptions: [{ key: "guests", label: "Guests", value: 80, unit: "guests", min: 1, max: 20000, step: 1 }],
  calculator: "alcohol",
  actions: [
    { kind: "open_tab", label: "See the liquor permit rules", tab: "permits" },
    { kind: "message", label: "Show cheaper caterer options", message: "Show cheaper caterer options" },
  ],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("AnswerCard", () => {
  it("names the agent and the source, and shows the rows", () => {
    render(<AnswerCard answer={estimate} canOpenTabs={false} />);
    expect(screen.getByText("Logistics")).toBeTruthy();
    expect(screen.getByText(/GEP estimate/)).toBeTruthy();
    expect(screen.getByText("72 bottles")).toBeTruthy();
    // Workspace tabs exist only after approval.
    expect(screen.queryByText("See the liquor permit rules")).toBeNull();
  });

  it("recalculates with the reader's own assumptions", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ ...estimate, rows: [{ label: "Beer", value: "180 bottles" }] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
    render(<AnswerCard answer={estimate} canOpenTabs />);
    fireEvent.change(screen.getByDisplayValue("80"), { target: { value: "200" } });
    fireEvent.click(screen.getByText("Recalculate"));
    await waitFor(() => expect(screen.getByText("180 bottles")).toBeTruthy());
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain("/api/calculators/alcohol");
    expect(JSON.parse(init.body).values.guests).toBe("200");
  });

  it("hands follow-ups to the app instead of changing the plan itself", () => {
    const onAction = vi.fn();
    render(<AnswerCard answer={estimate} canOpenTabs onAction={onAction} />);
    fireEvent.click(screen.getByText("Show cheaper caterer options"));
    expect(onAction).toHaveBeenCalledWith(expect.objectContaining({ kind: "message" }));
  });
});

describe("WaitingStrip", () => {
  it("approves from the strip", () => {
    const onAction = vi.fn();
    render(<WaitingStrip waiting={{ kind: "approve", title: "Plan ready", detail: "₹1,87,700 of ₹2,00,000", onAction }} />);
    fireEvent.click(screen.getByText("Approve plan"));
    expect(onAction).toHaveBeenCalled();
  });
});

describe("CategoryChoice", () => {
  it("says what is being chosen and what each option costs for the guests", () => {
    const vendor = { id: "v1", name: "Glass Palace", category: "venue", unit_cost: 650, pricing_unit: "per_guest",
      price_basis: "listed", includes_catering: true, rating: 0 };
    render(
      <CategoryChoice
        category="venue"
        options={[{ vendor, description: "" }]}
        onChoose={() => {}}
        onSkip={() => {}}
        plannedCategories={["venue", "photography"]}
        taskSpec={{ occasion: "birthday", guest_count: 80, budget: 200000, currency: "INR" }}
        proposal={{ total_cost: 20500, budget: 200000 }}
      />
    );
    expect(screen.getByRole("heading", { name: "Pick a venue" })).toBeTruthy();
    expect(screen.getByText(/Stop 1 of 2/)).toBeTruthy();
    expect(screen.getByText("₹52,000")).toBeTruthy();
    expect(screen.getByText(/leaves ₹1,27,500/)).toBeTruthy();
  });
});

describe("migrateQaLog", () => {
  it("turns answers stored on a plan into answer cards after their question", () => {
    const conversation = {
      id: "c",
      messages: [
        { id: "a", role: "assistant", plan: { status: "choosing_vendor", qa_log: [{ question: "is it outdoor?", answer: "Yes." }] } },
        { id: "u", role: "user", text: "is it outdoor?" },
      ],
    };
    const { messages } = migrateQaLog(conversation);
    expect(messages[0].plan.qa_log).toBeUndefined();
    expect(messages[2].answer.text).toBe("Yes.");
  });
});
