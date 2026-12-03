export function formatCurrency(amount, currency = "INR") {
  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency,
      maximumFractionDigits: 0,
    }).format(amount);
  } catch {
    return `${currency} ${Math.round(amount).toLocaleString("en-IN")}`;
  }
}

// Event dates: today at the earliest, at most five years out (the backend applies the
// same rule in app/llm/heuristics.py event_date_problem). Local calendar date, not UTC.
const MAX_YEARS_AHEAD = 5;

function isoLocal(d) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function eventDateBounds() {
  const today = new Date();
  const max = new Date(today.getFullYear() + MAX_YEARS_AHEAD, 11, 31);
  return { min: isoLocal(today), max: isoLocal(max) };
}

export function eventDateProblem(value) {
  if (!value) return null;
  const { min, max } = eventDateBounds();
  if (value < min) return "That date has already passed. Choose today or a later date.";
  if (value > max) return `That is more than ${MAX_YEARS_AHEAD} years away. Check the year.`;
  return null;
}
