// Renders why a plan stopped. The backend writes the reason as plain text in a small
// fixed shape (backend/app/agents/compliance.py _infeasible_reason): a line wrapped in
// ** is a section heading, a line starting "- " is a bullet, a blank line separates
// blocks. Older or shorter reasons are just sentences and render as paragraphs.

const AMOUNT = /(₹[\d,]+|INR [\d,]+)/g;

// Rupee figures in the mono face the rest of the app uses for numbers.
function withAmounts(text) {
  return text.split(AMOUNT).map((part, i) =>
    i % 2 === 1 ? (
      <span key={i} className="num">
        {part}
      </span>
    ) : (
      part
    )
  );
}

function toBlocks(text) {
  const blocks = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const heading = line.match(/^\*\*(.+)\*\*$/);
    if (heading) {
      blocks.push({ kind: "heading", text: heading[1] });
    } else if (line.startsWith("- ")) {
      const last = blocks[blocks.length - 1];
      if (last?.kind === "list") last.items.push(line.slice(2));
      else blocks.push({ kind: "list", items: [line.slice(2)] });
    } else {
      blocks.push({ kind: "p", text: line });
    }
  }
  return blocks;
}

export default function FailureReason({ text }) {
  const blocks = toBlocks(text);
  return (
    <div className="failure-reason">
      {blocks.map((b, i) =>
        b.kind === "heading" ? (
          <h4 key={i} className="failure-reason-heading">
            {b.text}
          </h4>
        ) : b.kind === "list" ? (
          <ul key={i} className="failure-reason-list">
            {b.items.map((item, j) => (
              <li key={j}>{withAmounts(item)}</li>
            ))}
          </ul>
        ) : (
          <p key={i} className={i === 1 && /^Minimum budget/.test(b.text) ? "failure-reason-minimum" : "failure-reason-text"}>
            {withAmounts(b.text)}
          </p>
        )
      )}
    </div>
  );
}
