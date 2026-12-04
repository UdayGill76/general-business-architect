// Vendor categories — what the money bought (a separate color namespace from the
// agent hues in agents.js, which mean who did the work).
//
// The order is fixed and is also the stacking order of every spend bar. It was
// picked with the dataviz palette validator against the dark card surface (#16131c):
// this sequence keeps every *adjacent* pair of segments ≥14 ΔE apart under
// deuteranopia/protanopia. Venue-first orders put photography's green next to
// catering's coral or entertainment's gold, which collapse for red-green colorblind
// readers. Don't reorder without re-running the validator.
export const CATEGORY_ORDER = [
  "photography", "venue", "catering", "decor", "entertainment",
  // Event-specific categories (conference, fest, puja, birthday), re-validated as one 10-step order.
  "av_sound", "cake", "security", "pandit", "printing",
];

export const CATEGORY_COLOR = {
  venue: "var(--category-venue)",
  catering: "var(--category-catering)",
  decor: "var(--category-decor)",
  photography: "var(--category-photography)",
  entertainment: "var(--category-entertainment)",
  av_sound: "var(--category-av_sound)",
  cake: "var(--category-cake)",
  security: "var(--category-security)",
  pandit: "var(--category-pandit)",
  printing: "var(--category-printing)",
  compliance: "var(--category-compliance)",
  buffer: "var(--category-buffer)",
};

const SPECIAL_LABELS = {
  compliance: "Permits & fees",
  buffer: "Buffer",
  av_sound: "Sound & AV",
  pandit: "Pandit & samagri",
  printing: "Printing & kits",
};

// A stop on the route is a category ("venue") or, when the event has several functions, a
// category at one function ("venue@sangeet"; backend app/planning/slots.py).
export const stopCategory = (key) => (key || "").split("@")[0];
export const stopFunctionId = (key) => (key || "").split("@")[1] || null;
export const stopFunctionName = (key, taskSpec) => {
  const id = stopFunctionId(key);
  return id ? (taskSpec?.functions || []).find((f) => f.id === id)?.name || null : null;
};
// The stop a booked line item fills (vendor items only).
export const lineItemStop = (item) => (item.function_id ? `${item.category}@${item.function_id}` : item.category);

export const categoryLabel = (key) => {
  const c = stopCategory(key);
  if (!c) return "";
  if (SPECIAL_LABELS[c]) return SPECIAL_LABELS[c];
  const text = c.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const lineItemGroup = (item) => item.category || item.kind;
export const lineItemName = (item) => item.vendor_name || item.label;

// Groups line items by category in CATEGORY_ORDER, carrying the vendor name(s) so a
// segment or ledger row can say who the money went to, not just how much.
export function spendByCategory(lineItems = []) {
  const groups = {};
  for (const item of lineItems) {
    const key = lineItemGroup(item);
    const g = (groups[key] ||= { category: key, amount: 0, vendors: [] });
    g.amount += item.subtotal;
    g.vendors.push(lineItemName(item));
  }
  const known = CATEGORY_ORDER.filter((c) => groups[c]).map((c) => groups[c]);
  const other = Object.keys(groups)
    .filter((c) => !CATEGORY_ORDER.includes(c))
    .map((c) => groups[c]);
  return [...known, ...other];
}

// How a vendor choice is named to the person picking: "Pick a venue", "Ask about these
// caterers". Categories without a natural singular read as a service ("Pick security").
const CHOICE_NOUN = {
  venue: ["a venue", "venues"],
  catering: ["a caterer", "caterers"],
  photography: ["a photographer", "photographers"],
  decor: ["a decorator", "decorators"],
  entertainment: ["entertainment", "options"],
  av_sound: ["sound and AV", "options"],
  cake: ["a cake", "cakes"],
  pandit: ["a pandit", "pandits"],
  security: ["security", "options"],
  printing: ["printing and kits", "options"],
};
export const choiceTitle = (key) => {
  const c = stopCategory(key);
  return `Pick ${(CHOICE_NOUN[c] || [`a ${categoryLabel(c).toLowerCase()}`])[0]}`;
};
export const choicePlural = (key) => (CHOICE_NOUN[stopCategory(key)] || [null, "options"])[1];
export const choiceShort = (key) => {
  const c = stopCategory(key);
  return (CHOICE_NOUN[c] || [categoryLabel(c).toLowerCase()])[0].replace(/^an? /, "");
};
