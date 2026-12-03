// The first screen: a headline and a departure board of ready-made journeys. Each row
// carries the line colour of the agent that does the most work for that kind of event,
// and picking one sends its full sentence exactly as if it had been typed.
const JOURNEYS = [
  {
    title: "Wedding · Patiala",
    detail: "Outdoor venue, vegetarian food, live music",
    guests: "300 guests",
    budget: "₹12,00,000",
    line: "documentation",
    text: "Wedding for 300 guests in Patiala, budget 12 lakhs, outdoor venue, vegetarian catering, live music.",
  },
  {
    title: "IEEE convention · Thapar, Patiala",
    detail: "Hall, sound and delegate kits",
    guests: "100 people",
    budget: "₹4,05,000",
    line: "financial",
    text: "IEEE convention for 100 people at Thapar University, budget 4.05 lakh.",
  },
  {
    title: "Birthday party · Chandigarh",
    detail: "DJ, cake and photography",
    guests: "80 guests",
    budget: "₹2,00,000",
    line: "logistics",
    text: "Birthday party for 80 guests in Chandigarh, budget 2 lakhs, DJ and photography.",
  },
  {
    title: "Satyanarayan puja · Varanasi",
    detail: "Pandit with samagri, prasad for everyone",
    guests: "80 guests",
    budget: "₹1,50,000",
    line: "compliance",
    text: "Satyanarayan puja for 80 guests in Varanasi, budget 1.5 lakh.",
  },
];

export default function EmptyState({ onPick }) {
  const words = "Let's plan your event.".split(" ");
  return (
    <div className="empty-state">
      <h2 className="hello-title">
        {words.map((w, i) => (
          <span key={w} className={`hello-word ${i === words.length - 1 ? "empty-title-accent" : ""}`} style={{ "--i": i }}>
            {w}
          </span>
        ))}
      </h2>
      <p className="empty-subtitle">
        Give the occasion, guest count, budget and city in one message. Five agents take it down the line: they check
        permits, source real vendors, negotiate against your budget, and hand the plan back for you to approve.
      </p>
      <div className="journey-board">
        <div className="journey-board-head">
          <span>Popular journeys</span>
          <span>Tap one to start</span>
        </div>
        {JOURNEYS.map((j, i) => (
          <button
            type="button"
            key={j.title}
            className="journey-row"
            style={{ "--journey-line": `var(--agent-${j.line})`, "--i": i }}
            onClick={() => onPick(j.text)}
          >
            <i className="journey-swatch" aria-hidden="true" />
            <span className="journey-what">
              {j.title}
              <small>{j.detail}</small>
            </span>
            <span className="journey-guests num">{j.guests}</span>
            <span className="journey-budget num">{j.budget}</span>
            <svg className="journey-arrow" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
          </button>
        ))}
      </div>
    </div>
  );
}
