import { useState } from "react";
import { categoryLabel, choiceShort, choiceTitle, stopCategory, stopFunctionId, stopFunctionName } from "../categories";
import { formatCurrency } from "../utils";

// One vendor choice, drawn as a stop on the Logistics line: a full-size heading saying
// what is being chosen and why, the route of every stop for this event, and the options
// as departure-board rows with what each costs for your guest count and what it leaves.
// The system still does the budget-fitting maths (every option was pre-verified
// server-side to leave the rest of the plan solvable, see backend/app/agents/logistics.py's
// offer_next_category), but the human picks. Essential categories can't be skipped;
// which ones are essential depends on the event, and the backend sends that list.
const DEFAULT_ESSENTIAL = ["venue", "catering"];

function explainer(category, options, taskSpec, proposal, guests, fnName, days) {
  const occasion = (fnName || taskSpec?.occasion || "event").toLowerCase();
  const foodIncluded = options.some((o) => o.vendor.includes_catering);
  switch (category) {
    case "venue":
      return `Where the ${occasion} happens.${foodIncluded ? " These banquets include food, so catering won't be bought separately." : ""}`;
    case "catering": {
      const hall = (proposal?.line_items || []).find((li) => li.category === "venue" && /hall only/.test(li.price_note || ""));
      return `Food for ${guests ? `${guests} guests` : "your guests"}, priced per plate.${hall ? ` ${hall.vendor_name} allows outside catering, so its hall is now planned without food.` : ""}`;
    }
    case "photography":
      return days > 1
        ? `One photographer for all ${days} days; the listed day rate is counted once per day.`
        : "Photos for the day; video and albums only where the listing says so.";
    case "decor":
      return "Flowers, lighting and stage decoration.";
    case "entertainment":
      return "Music for the event. Any loudspeaker permit is already counted in your fees.";
    case "av_sound":
      return "Microphones, speakers and a projector for the talks.";
    case "cake":
      return "The cake, at the listed price.";
    case "pandit":
      return "Conducts the puja; samagri is included unless the listing says otherwise.";
    case "security":
      return "Guards for the entrance and the crowd.";
    case "printing":
      return "Badges, kits and printed material.";
    default:
      return null;
  }
}

function unitFor(vendor) {
  if (vendor.pricing_unit !== "per_guest") return "flat fee";
  return vendor.includes_catering || vendor.category === "catering" ? "per plate" : "per guest";
}

function secondaryFor(vendor) {
  const parts = [];
  if (vendor.rating > 0) parts.push(`${vendor.rating.toFixed(1)} rated`);
  if (vendor.capacity) parts.push(`seats up to ${vendor.capacity}`);
  if (vendor.includes_catering) parts.push("food included");
  if (vendor.price_basis === "listed") {
    if (vendor.price_note) parts.push(vendor.price_note);
    if (vendor.price_source) parts.push(`listed on ${vendor.price_source}${vendor.price_checked_on ? `, checked ${vendor.price_checked_on.replaceAll("-", "‑")}` : ""}`);
  } else if (vendor.price_basis === "range") {
    parts.push(vendor.price_source ? `no published price, range from ${vendor.price_source}` : "no published price, range shown");
  }
  return parts.join(" · ");
}

// What an option costs for this event: per-guest prices times the guest count (the
// same arithmetic the backend's Vendor.cost_for does), flat fees as they are.
function costFor(vendor, guests, days = 1) {
  return (vendor.pricing_unit === "per_guest" ? vendor.unit_cost * (guests || 0) : vendor.unit_cost) * days;
}

// Where to look a vendor up before choosing: its own listing page (the site the price
// came from, or its OpenStreetMap entry) and a Google Maps search, which also shows
// whether the business is marked as closed. Range options are not businesses, so none.
function linksFor(vendor) {
  if (vendor.id.startsWith("range:")) return [];
  const links = [];
  if (vendor.price_source_url) {
    const osm = /openstreetmap/i.test(vendor.price_source_url);
    links.push({ href: vendor.price_source_url, label: osm ? "OpenStreetMap" : `${vendor.price_source || "Listing"} page` });
  }
  const query = encodeURIComponent(`${vendor.name}, ${vendor.city}`);
  links.push({ href: `https://www.google.com/maps/search/?api=1&query=${query}`, label: "Google Maps" });
  return links;
}

function OptionLinks({ vendor, onReportClosed, disabled }) {
  const [confirming, setConfirming] = useState(false);
  const links = linksFor(vendor);
  if (!links.length) return null;
  return (
    <div className="category-option-links">
      {links.map((l) => (
        <a key={l.href} href={l.href} target="_blank" rel="noopener noreferrer">
          {l.label}
          <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M7 17 17 7M9 7h8v8" />
          </svg>
        </a>
      ))}
      {onReportClosed &&
        (confirming ? (
          <span className="category-option-closed-confirm">
            Remove {vendor.name} from GEP?
            <button type="button" onClick={() => onReportClosed(vendor)} disabled={disabled}>
              Yes, it has closed
            </button>
            <button type="button" onClick={() => setConfirming(false)}>
              Cancel
            </button>
          </span>
        ) : (
          <button type="button" className="category-option-closed" onClick={() => setConfirming(true)} disabled={disabled}>
            Permanently closed?
          </button>
        ))}
    </div>
  );
}

function Route({ planned, chosen, category, taskSpec }) {
  if (!planned?.length) return null;
  const at = planned.indexOf(category);
  return (
    <ol className="choice-route" aria-label="Vendor choices for this event">
      {planned.map((c, i) => {
        const done = chosen[c];
        const state = c === category ? "is-current" : done ? "is-done" : i < at ? "is-skipped" : "is-next";
        // With several functions, the first stop of each function carries its name.
        const fn = stopFunctionName(c, taskSpec);
        const startsFunction = fn && stopFunctionId(planned[i - 1]) !== stopFunctionId(c);
        const label = categoryLabel(c);
        return (
          <li key={c} className={`choice-stop ${state}${startsFunction && i > 0 ? " starts-function" : ""}`}
            aria-current={c === category ? "step" : undefined}>
            <i aria-hidden="true" />
            <span className="choice-stop-name">{startsFunction ? `${fn} · ${label}` : label}</span>
            {done && c !== category && <small>{done}</small>}
            {state === "is-skipped" && <small>skipped</small>}
          </li>
        );
      })}
    </ol>
  );
}

export default function CategoryChoice({
  category,
  options,
  onChoose,
  onSkip,
  onReportClosed,
  choosing,
  essentialCategories,
  plannedCategories,
  chosen = {},
  taskSpec,
  proposal,
  guestsHere,
  days = 1,
}) {
  const [picked, setPicked] = useState(null);
  const base = stopCategory(category);
  const fnName = stopFunctionName(category, taskSpec);
  const essential = (essentialCategories?.length ? essentialCategories : DEFAULT_ESSENTIAL).includes(base);
  const planned = plannedCategories?.length ? plannedCategories : null;
  const stop = planned ? planned.indexOf(category) + 1 : null;
  const guests = guestsHere || taskSpec?.guest_count;
  const currency = taskSpec?.currency;
  const budget = proposal?.budget || taskSpec?.budget;
  const spent = proposal?.total_cost || 0;
  const note = explainer(base, options, taskSpec, proposal, guests, fnName, days);
  // "Use this for every function": offered when other functions still need this category.
  const laterFunctions = fnName
    ? (planned || []).filter((k) => k !== category && stopCategory(k) === base && stopFunctionId(k) && !chosen[k])
    : [];
  const [everyFunction, setEveryFunction] = useState(false);

  function choose(vendorId) {
    setPicked(vendorId);
    onChoose(category, vendorId, everyFunction && laterFunctions.length > 0);
  }

  return (
    <div className="category-choice" data-waiting-target>
      <div className="choice-head">
        <p className="choice-kicker">
          <i className="category-choice-line" aria-hidden="true" />
          {stop ? `Stop ${stop} of ${planned.length} · Logistics` : "Logistics"}
          <span className="category-choice-state">
            <i aria-hidden="true" />
            your choice
          </span>
        </p>
        <h3 className="choice-title">{choiceTitle(category)}{fnName ? ` for the ${fnName}` : ""}</h3>
        {note && <p className="choice-note">{note}</p>}
        <Route planned={planned} chosen={chosen} category={category} taskSpec={taskSpec} />
        {laterFunctions.length > 0 && (
          <label className="choice-every">
            <input
              type="checkbox"
              checked={everyFunction}
              onChange={(e) => setEveryFunction(e.target.checked)}
              disabled={choosing}
            />
            <span>
              Use my pick for every function
              <small>
                Booked for {laterFunctions.map((k) => stopFunctionName(k, taskSpec)).join(", ")} too when their turn comes,
                if it still fits the budget and isn't already covered (a venue with food included); otherwise you choose there.
              </small>
            </span>
          </label>
        )}
      </div>
      <div className="category-choice-grid">
        {options.map((opt) => {
          const v = opt.vendor;
          const ranged = v.price_basis === "range" && v.unit_cost_low != null && v.unit_cost_high != null;
          const total = costFor(v, guests, days);
          const left = budget ? budget - spent - total : null;
          const isPicked = picked === v.id;
          return (
            <div key={v.id} className="category-option">
            <button
              type="button"
              className={`category-option-card ${isPicked ? "is-picked" : ""}`}
              onClick={() => choose(v.id)}
              disabled={choosing}
              aria-pressed={isPicked}
              title={opt.description}
            >
              <span className="category-option-name">
                {v.name}
                <small className="category-option-desc">{secondaryFor(v)}</small>
              </span>
              {isPicked ? (
                <span className="price-basis is-picked">Selected ✓</span>
              ) : (
                <>
                  {v.price_basis === "listed" && <span className="price-basis is-listed">Listed price</span>}
                  {v.price_basis === "range" && <span className="price-basis is-range">Price range</span>}
                </>
              )}
              <span className="category-option-price num">
                {v.pricing_unit === "per_guest" && guests ? formatCurrency(total, currency) : null}
                {v.pricing_unit === "per_guest" && guests ? (
                  <small>
                    {ranged
                      ? `${formatCurrency(v.unit_cost_low, currency)}–${formatCurrency(v.unit_cost_high, currency).replace("₹", "")}`
                      : formatCurrency(v.unit_cost, currency)}
                    {` ${unitFor(v)} × ${guests}`}
                  </small>
                ) : (
                  <>
                    {days > 1 && !ranged ? formatCurrency(total, currency) : null}
                    {ranged
                      ? `${formatCurrency(v.unit_cost_low, currency)}–${formatCurrency(v.unit_cost_high, currency).replace("₹", "")}`
                      : days > 1 ? null : formatCurrency(v.unit_cost, currency)}
                    <small>{days > 1 ? `${formatCurrency(v.unit_cost, currency)} a day × ${days} days` : unitFor(v)}</small>
                  </>
                )}
                {left != null && (
                  <small className={left < 0 ? "is-over" : ""}>
                    {left < 0 ? `${formatCurrency(-left, currency)} over` : `leaves ${formatCurrency(left, currency)}`}
                  </small>
                )}
              </span>
              <svg className="category-option-arrow" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M5 12h14M13 6l6 6-6 6" />
              </svg>
            </button>
            <OptionLinks vendor={v} onReportClosed={onReportClosed} disabled={choosing} />
            </div>
          );
        })}
      </div>
      {!essential && (
        <button type="button" className="category-skip-btn" onClick={() => onSkip(category)} disabled={choosing}>
          None of these, skip the {choiceShort(category)}
        </button>
      )}
    </div>
  );
}
