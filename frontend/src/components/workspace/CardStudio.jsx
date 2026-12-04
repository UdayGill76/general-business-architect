import { useEffect, useState } from "react";
import { approveCard, cardPreviewUrl, cardThumbnailUrl, documentUrl, getCardTemplates, saveCard } from "../../api";
import { panelClick, useDocumentViewer } from "../../documentViewer";
import { eventDateBounds } from "../../utils";

const WEDDING_FIELDS = [
  ["bride_name", "Bride's name", true],
  ["groom_name", "Groom's name", true],
  ["bride_name_hi", "Bride's name in Hindi (optional)"],
  ["groom_name_hi", "Groom's name in Hindi (optional)"],
  ["bride_parents", "Bride's parents, e.g. Shri Harjeet Singh & Smt. Manpreet Kaur"],
  ["groom_parents", "Groom's parents"],
  ["bride_parents_hi", "Bride's parents in Hindi (optional)"],
  ["groom_parents_hi", "Groom's parents in Hindi (optional)"],
  ["venue_name", "Venue name (defaults to the venue you picked)"],
  ["venue_address", "Venue address"],
  ["rsvp", "RSVP contact"],
  ["invocation", "Opening blessing line (optional)"],
];

// Every other event names itself and its host. The labels change with the kind of
// event so a conference is never asked about a couple, and a birthday names the person.
const EVENT_LABELS = {
  conference: {
    title: "Conference title, e.g. IEEE Convention on Agentic AI 2027",
    host_line: "Organised by, e.g. IEEE Student Branch, TIET",
    tagline: "Theme or subtitle (optional)",
    featuring: "Chief guest or keynote speaker (optional)",
    highlights: "Programme highlights, separated by commas (optional)",
    rsvp: "Registration link or contact",
  },
  college_fest: {
    title: "Fest name, e.g. Spectrum 2027",
    host_line: "Presented by, e.g. the Student Council",
    tagline: "Tagline (optional)",
    featuring: "Headline act or chief guest (optional)",
    highlights: "Events, separated by commas (optional)",
    rsvp: "Passes or registration contact",
  },
  concert: {
    title: "Show name",
    host_line: "Presented by (optional)",
    tagline: "Tagline (optional)",
    featuring: "Performing artist(s)",
    highlights: "Line-up or notes, separated by commas (optional)",
    rsvp: "Tickets or entry contact",
  },
  birthday: {
    featuring: "Whose birthday, e.g. Aarav",
    title: "Card heading, e.g. First Birthday",
    host_line: "Hosted by, e.g. Neha & Rohit (optional)",
    tagline: "A short line (optional)",
    rsvp: "RSVP contact",
  },
  religious: {
    title: "Occasion, e.g. Shri Satyanarayan Katha",
    title_hi: "Occasion in Hindi (optional)",
    host_line: "Hosted by, e.g. the Mehta family",
    featuring: "Conducted by, e.g. a pandit's name (optional)",
    tagline: "A short line (optional)",
    rsvp: "RSVP contact",
    invocation: "Opening blessing line, e.g. ॐ श्री गणेशाय नमः (optional)",
  },
  private_party: {
    title: "Party name, e.g. Diwali Get-together",
    host_line: "Hosted by",
    tagline: "A short line (optional)",
    rsvp: "RSVP contact",
  },
  other: {
    title: "Event title",
    host_line: "Organised by",
    tagline: "Subtitle (optional)",
    featuring: "Chief guest or speaker (optional)",
    highlights: "Highlights, separated by commas (optional)",
    rsvp: "RSVP contact",
  },
};
const VENUE_FIELDS = [
  ["venue_name", "Venue name (defaults to the venue you picked)"],
  ["venue_address", "Venue address"],
];

// The kind the card is for; an older plan with only event_type "wedding" still counts.
function cardKind(plan) {
  const kind = plan.task_spec?.event_kind;
  if ((!kind || kind === "other") && plan.task_spec?.event_type === "wedding") return "wedding";
  return kind || "other";
}

function fieldsFor(kind) {
  if (kind === "wedding") return WEDDING_FIELDS;
  const labels = EVENT_LABELS[kind] || EVENT_LABELS.other;
  const required = kind === "birthday" ? "featuring" : "title";
  const main = Object.entries(labels)
    .filter(([key]) => key !== "rsvp")
    .map(([key, label]) => [key, label, key === required]);
  return [...main, ...VENUE_FIELDS, ["rsvp", labels.rsvp]];
}

const ALL_TEXT_FIELDS = [
  ...WEDDING_FIELDS.map(([k]) => k),
  "title", "title_hi", "host_line", "featuring", "tagline", "highlights",
];

function normalize(value) {
  if (Array.isArray(value)) return value.map(normalize);
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.keys(value)
        .sort()
        .map((k) => [k, normalize(value[k])])
        .filter(([, v]) => v !== null && v !== undefined && v !== "" && !(typeof v === "object" && Object.keys(v).length === 0))
    );
  }
  return typeof value === "string" ? value.trim() : value;
}

function initialDetails(plan, kind) {
  const saved = plan.card?.details;
  if (saved) return saved;
  if (kind === "wedding") {
    return { template_id: "", language: "bilingual", hosted_by: "bride", bride_name: "", groom_name: "", functions: {} };
  }
  // A puja card is usually bilingual; a conference or party card is usually in English.
  const occasion = plan.task_spec?.occasion || "";
  return {
    template_id: "",
    language: kind === "religious" ? "bilingual" : "en",
    title: kind === "birthday" ? "" : occasion.replace(/\b\w/g, (c) => c.toUpperCase()),
    functions: {},
  };
}

export default function CardStudio({ plan, onPlanUpdate }) {
  const openDocument = useDocumentViewer();
  const kind = cardKind(plan);
  const fields = fieldsFor(kind);
  const [templates, setTemplates] = useState([]);
  const [details, setDetails] = useState(() => initialDetails(plan, kind));
  const [stamp, setStamp] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const functions = plan.task_spec?.functions || [];
  const card = plan.card;
  const dirty = !card || JSON.stringify(normalize(details)) !== JSON.stringify(normalize(card.details));

  useEffect(() => {
    getCardTemplates(kind).then(setTemplates).catch((err) => setError(err.message));
  }, [kind]);

  function set(field, value) {
    setDetails((d) => ({ ...d, [field]: value }));
  }

  function setFunction(id, field, value) {
    setDetails((d) => ({ ...d, functions: { ...d.functions, [id]: { ...(d.functions[id] || {}), [field]: value } } }));
  }

  function clean(d) {
    const out = { ...d };
    for (const key of [...ALL_TEXT_FIELDS, "venue_name", "venue_address", "rsvp", "invocation"]) {
      if (!out[key]?.trim?.()) delete out[key];
    }
    out.functions = Object.fromEntries(
      Object.entries(d.functions || {}).map(([id, f]) => [
        id,
        Object.fromEntries(Object.entries(f).filter(([, v]) => v && String(v).trim())),
      ])
    );
    return out;
  }

  async function run(action) {
    setError(null);
    setBusy(true);
    try {
      const result = await action();
      // Take the card back as the server saved it (with its defaults filled in), so the
      // form compares equal to it and the preview shows.
      if (result?.card?.details) setDetails(result.card.details);
      onPlanUpdate(result);
      setStamp(Date.now());
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const canSave =
    details.template_id && fields.filter(([, , required]) => required).every(([key]) => details[key]?.trim?.());

  return (
    <div className="ws-stack">
      <div>
        <p className="ws-callout-title">1. Choose a design</p>
        <p className="ws-faint">
          {kind === "wedding"
            ? "All artwork is original to GEP. You approve the card before anything is exported."
            : "Designs made for this kind of event. All artwork is original to GEP, and you approve the card before anything is exported."}
        </p>
        <div className="card-gallery" role="radiogroup" aria-label="Invitation templates">
          {templates.map((t) => (
            <button
              key={t.id}
              type="button"
              role="radio"
              aria-checked={details.template_id === t.id}
              className={`card-tile ${details.template_id === t.id ? "is-selected" : ""}`}
              onClick={() => set("template_id", t.id)}
            >
              <img src={cardThumbnailUrl(t.id)} alt="" loading="lazy" width="240" height="300" />
              <span className="card-tile-name">{t.name}</span>
              <span className="card-tile-style">{t.style}</span>
              <span className="card-tile-desc">{t.description}</span>
            </button>
          ))}
        </div>
      </div>

      <form
        className="ws-card"
        onSubmit={(e) => {
          e.preventDefault();
          if (canSave) run(() => saveCard(plan.request_id, clean(details)));
        }}
      >
        <p className="ws-callout-title">2. Card details</p>
        <div className="ws-grid">
          <label className="ws-field">
            <span>Language</span>
            <select value={details.language} onChange={(e) => set("language", e.target.value)}>
              <option value="bilingual">Hindi and English</option>
              <option value="en">English</option>
              <option value="hi">Hindi</option>
            </select>
          </label>
          {kind === "wedding" && (
            <label className="ws-field">
              <span>Invitation from</span>
              <select value={details.hosted_by} onChange={(e) => set("hosted_by", e.target.value)}>
                <option value="bride">Bride's family</option>
                <option value="groom">Groom's family</option>
                <option value="both">Both families</option>
              </select>
            </label>
          )}
          {fields.map(([field, label, required]) => (
            <label key={field} className="ws-field">
              <span>{label}</span>
              <input value={details[field] || ""} required={required} onChange={(e) => set(field, e.target.value)} />
            </label>
          ))}
        </div>
        {functions.length > 0 && (
          <>
            <p className="ws-callout-title">Functions</p>
            <div className="ws-grid">
              {functions.map((f) => (
                <fieldset key={f.id} className="ws-fieldset">
                  <legend>{f.name}</legend>
                  <input
                    type="date"
                    value={details.functions[f.id]?.date || f.date || ""}
                    onChange={(e) => setFunction(f.id, "date", e.target.value)}
                    min={eventDateBounds().min}
                    max={eventDateBounds().max}
                    aria-label={`${f.name} date`}
                  />
                  <input
                    placeholder="Time, e.g. 7:00 PM"
                    value={details.functions[f.id]?.time || ""}
                    onChange={(e) => setFunction(f.id, "time", e.target.value)}
                    aria-label={`${f.name} time`}
                  />
                  <input
                    placeholder={kind === "wedding" ? "Name in Hindi, e.g. संगीत" : "Name in Hindi (optional)"}
                    value={details.functions[f.id]?.name_hi || ""}
                    onChange={(e) => setFunction(f.id, "name_hi", e.target.value)}
                    aria-label={`${f.name} name in Hindi`}
                  />
                  <input
                    placeholder="Note, e.g. dress code"
                    value={details.functions[f.id]?.note || ""}
                    onChange={(e) => setFunction(f.id, "note", e.target.value)}
                    aria-label={`${f.name} note`}
                  />
                </fieldset>
              ))}
            </div>
          </>
        )}
        <div className="ws-actions">
          <button type="submit" className="ws-btn" disabled={!canSave || busy}>
            {busy ? "Working…" : "Save and preview"}
          </button>
          {!details.template_id && <span className="ws-faint">Pick a design above first.</span>}
        </div>
      </form>

      {card && !dirty && (
        <div className="ws-card">
          <p className="ws-callout-title">3. Preview and approve</p>
          <div className="card-preview">
            <img
              src={cardPreviewUrl(plan.request_id, "main", null, stamp)}
              alt="Invitation preview"
              width="432"
              height="540"
            />
            {functions.length > 1 && (
              <div className="card-preview-inserts">
                {functions.map((f) => (
                  <img
                    key={f.id}
                    src={cardPreviewUrl(plan.request_id, "insert", f.id, stamp)}
                    alt={`${f.name} insert preview`}
                    width="288"
                    height="204"
                  />
                ))}
              </div>
            )}
          </div>
          <p className="ws-faint">
            The preview shows a blank name line; approved files also include one card per household from your guest list,
            with only the functions they're invited to.
          </p>
          <div className="ws-actions">
            <button type="button" className="btn-approve" disabled={busy} onClick={() => run(() => approveCard(plan.request_id))}>
              {busy ? "Rendering…" : card.approved ? "Re-render approved card" : "Approve card and export"}
            </button>
          </div>
        </div>
      )}

      {card?.approved && card.files.length > 0 && (
        <div className="ws-card">
          <p className="ws-callout-title">Card files</p>
          <ul className="ws-files">
            {card.files.map((name) => (
              <li key={name}>
                <a
                  href={documentUrl(plan.request_id, name)}
                  onClick={panelClick(openDocument, {
                    url: documentUrl(plan.request_id, name),
                    name,
                    title: name.replace(/^card\//, ""),
                  })}
                >
                  {name.replace(/^card\//, "")}
                </a>
              </li>
            ))}
          </ul>
          <p className="ws-faint">Print PDFs include a 3 mm bleed and crop marks. PNGs are sized for WhatsApp. GEP never sends them.</p>
        </div>
      )}
      {error && <p className="ws-error">{error}</p>}
    </div>
  );
}
