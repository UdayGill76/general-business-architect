import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { categoryLabel, choiceTitle, lineItemStop, stopCategory, stopFunctionName } from "../categories";
import CategoryChoice from "../components/CategoryChoice";
import { functionsPayload } from "../components/workspace/EventDetailsCard";

afterEach(cleanup);

const taskSpec = {
  guest_count: 300, currency: "INR", budget: 6000000, occasion: "wedding",
  functions: [{ id: "sangeet", name: "Sangeet" }, { id: "wedding", name: "Wedding" }],
};
const caterer = { id: "c1", name: "Shree Caterers", category: "catering", unit_cost: 800, pricing_unit: "per_guest", price_basis: "listed" };
const photographer = { id: "p1", name: "Frames", category: "photography", unit_cost: 30000, pricing_unit: "flat", price_basis: "listed" };

describe("stops for events with several functions", () => {
  it("reads a stop key as a category at a function", () => {
    expect(stopCategory("decor@sangeet")).toBe("decor");
    expect(categoryLabel("decor@sangeet")).toBe("Decor");
    expect(choiceTitle("catering@sangeet")).toBe("Pick a caterer");
    expect(stopFunctionName("decor@sangeet", taskSpec)).toBe("Sangeet");
    expect(stopFunctionName("photography", taskSpec)).toBeNull();
    expect(lineItemStop({ category: "venue", function_id: "wedding" })).toBe("venue@wedding");
    expect(lineItemStop({ category: "photography", function_id: null })).toBe("photography");
  });

  it("names the function, prices for its guests and can book every function", () => {
    const onChoose = vi.fn();
    render(
      <CategoryChoice
        category="catering@sangeet"
        options={[{ vendor: caterer, description: "" }]}
        onChoose={onChoose}
        onSkip={() => {}}
        taskSpec={taskSpec}
        guestsHere={200}
        plannedCategories={["venue@sangeet", "catering@sangeet", "venue@wedding", "catering@wedding", "photography"]}
      />,
    );
    expect(screen.getByText("Pick a caterer for the Sangeet")).toBeTruthy();
    expect(screen.getByText(/× 200/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/Use my pick for every function/));
    fireEvent.click(screen.getByText("Shree Caterers"));
    expect(onChoose).toHaveBeenCalledWith("catering@sangeet", "c1", true);
  });

  it("prices a photographer's day rate for every day", () => {
    render(
      <CategoryChoice category="photography" options={[{ vendor: photographer, description: "" }]}
        onChoose={() => {}} onSkip={() => {}} taskSpec={taskSpec} days={3} />,
    );
    expect(screen.getByText(/a day × 3 days/)).toBeTruthy();
    expect(screen.queryByLabelText(/every function/)).toBeNull();
  });
});

describe("functionsPayload", () => {
  it("sends nothing for one function and dated functions in date order", () => {
    expect(functionsPayload([{ name: "Wedding", date: "", guest_count: 300, at_home: false }])).toBeNull();
    const sent = functionsPayload([
      { name: "Wedding", date: "2027-02-14", guest_count: 300, at_home: false },
      { name: " Haldi ", date: "2027-02-12", guest_count: 60, at_home: true },
    ]);
    expect(sent).toEqual([
      { name: "Haldi", date: "2027-02-12", guest_count: 60, venue_type: "residence" },
      { name: "Wedding", date: "2027-02-14", guest_count: 300 },
    ]);
  });
});
