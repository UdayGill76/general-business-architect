const KEY = "gba.conversations.v1";

export function loadConversations() {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? JSON.parse(raw).map(migrateQaLog) : [];
  } catch {
    return [];
  }
}

export function saveConversations(conversations) {
  try {
    localStorage.setItem(KEY, JSON.stringify(conversations));
  } catch {
    // storage unavailable (private mode, quota) — conversation just won't survive a reload
  }
}

export function newConversation() {
  return {
    id: crypto.randomUUID(),
    requestId: null,
    title: "New event",
    updatedAt: Date.now(),
    messages: [],
  };
}

const CURRENCY_SYMBOLS = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };

export function formatBudgetShort(amount, currency) {
  const symbol = CURRENCY_SYMBOLS[currency] || `${currency} `;
  if (amount >= 10_000_000) return `${symbol}${(amount / 10_000_000).toFixed(amount % 10_000_000 ? 1 : 0)}Cr`;
  if (amount >= 100_000) return `${symbol}${(amount / 100_000).toFixed(amount % 100_000 ? 1 : 0)}L`;
  if (amount >= 1_000) return `${symbol}${(amount / 1_000).toFixed(amount % 1_000 ? 1 : 0)}k`;
  return `${symbol}${Math.round(amount).toLocaleString("en-IN")}`;
}

export function deriveTitle(plan, text) {
  const spec = plan?.task_spec;
  if (spec) {
    const occasion = spec.occasion.charAt(0).toUpperCase() + spec.occasion.slice(1);
    return `${occasion} · ${spec.guest_count} guests · ${formatBudgetShort(spec.budget, spec.currency)}`;
  }
  return text.length > 42 ? `${text.slice(0, 42)}…` : text;
}

// Before answers had their own cards, a question's answer was stored on the plan it was
// asked about (plan.qa_log). Each one becomes an answer card right after the question.
export function migrateQaLog(conversation) {
  const pending = [];
  const messages = [];
  for (const m of conversation.messages || []) {
    if (m.plan?.qa_log?.length) {
      pending.push(...m.plan.qa_log);
      const { qa_log: _drop, ...plan } = m.plan;
      messages.push({ ...m, plan });
      continue;
    }
    messages.push(m);
    if (m.role === "user") {
      const i = pending.findIndex((e) => e.question === m.text);
      if (i !== -1) {
        const [entry] = pending.splice(i, 1);
        messages.push({
          id: `${m.id}-answer`,
          role: "assistant",
          answer: { question: entry.question, text: entry.answer, agent: "logistics", source_kind: "plan",
            source_label: "From your plan", rows: [], actions: [] },
        });
      }
    }
  }
  return { ...conversation, messages };
}
