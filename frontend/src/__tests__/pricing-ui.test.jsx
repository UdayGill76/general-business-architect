import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CATEGORY_COLOR, CATEGORY_ORDER, categoryLabel, spendByCategory } from "../categories";
import CategoryChoice from "../components/CategoryChoice";
import ProposalCard from "../components/ProposalCard";

afterEach(cleanup);

const listedVenue = {
  id: "lv-1",
  name: "Wadhwa Banquets",
  category: "venue",
  price_basis: "listed",
  price_source_url: "https://www.wedmegood.com/wedding-venues/Wadhwa-Banquets-787372",
};
const rangePhoto = { id: "range:2:photography:budget:Lucknow", name: "Budget photographer in Lucknow", category: "photography", price_basis: "range" };

describe("categories", () => {
  it("gives every category a colour and a readable label", () => {
    for (const c of CATEGORY_ORDER) expect(CATEGORY_COLOR[c]).toMatch(/^var\(--category-/);
    expect(categoryLabel("av_sound")).toBe("Sound & AV");
    expect(categoryLabel("pandit")).toBe("Pandit & samagri");
    expect(categoryLabel("cake")).toBe("Cake");
  });

  it("groups spend in the validated stacking order", () => {
    const groups = spendByCategory([
      { kind: "vendor", category: "security", subtotal: 10, vendor_name: "Guards" },
      { kind: "vendor", category: "venue", subtotal: 50, vendor_name: "Hall" },
    ]);
    expect(groups.map((g) => g.category)).toEqual(["venue", "security"]);
  });
});

describe("CategoryChoice", () => {
  const options = [
    { vendor: listedVenue, description: "₹799/plate · listed on WedMeGood" },
    { vendor: { ...rangePhoto, id: "r2", category: "venue" }, description: "₹650–1,000/plate (range)" },
  ];

  it("labels where each price comes from", () => {
    render(<CategoryChoice category="venue" options={options} onChoose={() => {}} onSkip={() => {}} />);
    expect(screen.getByText("Listed price")).toBeTruthy();
    expect(screen.getByText("Price range")).toBeTruthy();
  });

  it("uses the event's essential categories to decide whether skipping is allowed", () => {
    const { rerender } = render(
      <CategoryChoice category="venue" options={options} onChoose={() => {}} onSkip={() => {}} essentialCategories={["pandit"]} />,
    );
    expect(screen.getByText(/skip the venue/)).toBeTruthy();
    rerender(
      <CategoryChoice category="venue" options={options} onChoose={() => {}} onSkip={() => {}} essentialCategories={["venue"]} />,
    );
    expect(screen.queryByText(/skip the venue/)).toBeNull();
  });

  it("reports the chosen vendor", () => {
    const onChoose = vi.fn();
    render(<CategoryChoice category="venue" options={options} onChoose={onChoose} onSkip={() => {}} />);
    fireEvent.click(screen.getByText("Wadhwa Banquets"));
    expect(onChoose).toHaveBeenCalledWith("venue", "lv-1", false);
  });
});

describe("ProposalCard", () => {
  const taskSpec = { occasion: "wedding", guest_count: 300, city: "Lucknow", state: "Uttar Pradesh", budget: 2000000, currency: "INR" };
  const proposal = {
    budget: 2000000,
    total_cost: 182200,
    total_low: 174700,
    total_high: 189700,
    high_end_over_budget: false,
    line_items: [
      { kind: "vendor", category: "venue", vendor_id: "lv-1", vendor_name: "Wadhwa Banquets", subtotal: 149700,
        price_basis: "listed", price_source_url: listedVenue.price_source_url },
      { kind: "vendor", category: "photography", vendor_id: rangePhoto.id, vendor_name: rangePhoto.name, subtotal: 32500,
        subtotal_low: 25000, subtotal_high: 40000, price_basis: "range" },
    ],
  };

  it("links listed prices to their source and shows ranges under range prices", () => {
    render(<ProposalCard taskSpec={taskSpec} proposal={proposal} />);
    expect(screen.getByText(/listed price/).closest("a").getAttribute("href")).toBe(listedVenue.price_source_url);
    expect(screen.getByText(/25,000.*40,000/)).toBeTruthy();
    expect(screen.getByText(/could be/)).toBeTruthy();
    expect(screen.getByText("Lucknow, Uttar Pradesh")).toBeTruthy();
  });

  it("flags a total whose high end would break the budget", () => {
    render(<ProposalCard taskSpec={taskSpec} proposal={{ ...proposal, high_end_over_budget: true }} />);
    expect(screen.getByText(/could be/).className).toContain("is-over");
  });
});
