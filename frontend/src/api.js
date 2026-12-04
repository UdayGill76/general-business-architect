const BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function handle(response) {
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      // response had no JSON body
    }
    throw new Error(detail);
  }
  return response.json();
}

export function createRequest(requestText) {
  return fetch(`${BASE_URL}/api/requests`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ request_text: requestText }),
  }).then(handle);
}

export function getRequest(requestId) {
  return fetch(`${BASE_URL}/api/requests/${requestId}`).then(handle);
}

export function approveRequest(requestId) {
  return fetch(`${BASE_URL}/api/requests/${requestId}/approve`, { method: "POST" }).then(handle);
}

// Both budget-suggestion calls below are single-shot, not streamed — neither
// re-enters the graph (see backend/app/store.py's suggest_budget/
// adjust_budget_suggestion docstrings), so there's no per-node progress to show.
export function suggestBudget(requestId) {
  return fetch(`${BASE_URL}/api/requests/${requestId}/suggest-budget`, { method: "POST" }).then(handle);
}

export function adjustBudget(requestId, direction) {
  return fetch(`${BASE_URL}/api/requests/${requestId}/adjust-budget`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ direction }),
  }).then(handle);
}

// Reads a Server-Sent Events response body as it arrives — fetch's streaming reader,
// not the EventSource API, since EventSource can't send a POST body. `onEvent` fires
// once per `data:` line with the parsed plan snapshot; the promise resolves with the
// last one received (the finished plan) once the backend closes the stream.
async function streamPlan(url, body, onEvent) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok || !response.body) return handle(response);

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let last = null;

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const events = buffer.split("\n\n");
    buffer = events.pop(); // last chunk may be incomplete — keep it for the next read
    for (const raw of events) {
      const dataLine = raw.split("\n").find((line) => line.startsWith("data:"));
      if (!dataLine) continue;
      const parsed = JSON.parse(dataLine.slice(5).trim());
      if (parsed.error) throw new Error(parsed.error);
      last = parsed;
      onEvent(parsed);
    }
  }

  if (!last) throw new Error("The server closed the connection without sending a result.");
  return last;
}

export function createRequestStream(requestText, onEvent) {
  return streamPlan(`${BASE_URL}/api/requests/stream`, { request_text: requestText }, onEvent);
}

// A message typed on the awaiting-approval screen — may reopen one or more
// categories, answer a question about a locked vendor, or (genuinely unclear) ask a
// follow-up instead of guessing. See backend/app/store.py's prepare_revise_message.
export function reviseMessageStream(requestId, message, onEvent) {
  return streamPlan(`${BASE_URL}/api/requests/${requestId}/revise-message/stream`, { message }, onEvent);
}

// The awaiting-approval screen's per-line-item "Change" button — reopens exactly
// one category directly, no message classification involved.
export function changeCategoryStream(requestId, category, onEvent) {
  return streamPlan(`${BASE_URL}/api/requests/${requestId}/change-category/stream`, { category }, onEvent);
}

// A message typed while options are on screen — same three-way outcome as
// reviseMessageStream, scoped to just the category currently being offered. See
// backend/app/store.py's prepare_picker_message.
export function pickerMessageStream(requestId, message, onEvent) {
  return streamPlan(`${BASE_URL}/api/requests/${requestId}/picker-message/stream`, { message }, onEvent);
}

export function continueClarificationStream(requestId, reply, onEvent) {
  return streamPlan(`${BASE_URL}/api/requests/${requestId}/continue/stream`, { reply }, onEvent);
}

// A message after the plan stopped (for example a corrected budget): the backend
// re-reads it together with everything said before, on the same plan.
export function retryAfterFailureStream(requestId, reply, onEvent) {
  return streamPlan(`${BASE_URL}/api/requests/${requestId}/retry/stream`, { reply }, onEvent);
}

export function chooseVendorStream(requestId, category, vendorId, onEvent, applyToAll = false) {
  return streamPlan(`${BASE_URL}/api/requests/${requestId}/choose/stream`,
    { category, vendor_id: vendorId, apply_to_all: applyToAll }, onEvent);
}

export function reportClosedStream(requestId, vendorId, onEvent) {
  return streamPlan(`${BASE_URL}/api/requests/${requestId}/report-closed/stream`, { vendor_id: vendorId }, onEvent);
}

export function skipCategoryStream(requestId, category, onEvent) {
  return streamPlan(`${BASE_URL}/api/requests/${requestId}/skip/stream`, { category }, onEvent);
}

export const API_BASE_URL = BASE_URL;

// A question at any step after the event is understood (also after approval). The
// answer comes back on the plan response as `answer`; see backend/app/qa.
export async function askQuestion(requestId, message) {
  const res = await fetch(`${BASE_URL}/api/requests/${requestId}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
  });
  return handle(res);
}

// Recomputes a quantity answer with the reader's own assumptions (plain arithmetic).
export async function recalculate(calculatorId, values, question = "") {
  const res = await fetch(`${BASE_URL}/api/calculators/${calculatorId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ values, question }),
  });
  return handle(res);
}

function sendJson(method, url, body) {
  return fetch(`${BASE_URL}${url}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).then(handle);
}

export const getGuestTemplateUrl = () => `${BASE_URL}/api/guests/template.csv`;
export const uploadGuestCsv = (requestId, csv) => sendJson("POST", `/api/requests/${requestId}/guests/csv`, { csv });
export const putGiftPlan = (requestId, plan) => sendJson("PUT", `/api/requests/${requestId}/gift-plan`, plan);
export const getDocumentRequirements = (requestId) =>
  fetch(`${BASE_URL}/api/requests/${requestId}/documents/requirements`).then(handle);
export const saveProfile = (requestId, values) => sendJson("POST", `/api/requests/${requestId}/profile`, { values });
export function deleteProfile(requestId) {
  return fetch(`${BASE_URL}/api/requests/${requestId}/profile`, { method: "DELETE" }).then((r) => {
    if (!r.ok) throw new Error(r.statusText);
  });
}
export const getCardTemplates = (kind) =>
  fetch(`${BASE_URL}/api/cards/templates${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`).then(handle);
export const cardThumbnailUrl = (templateId) => `${BASE_URL}/api/cards/templates/${templateId}/thumbnail.png`;
export const saveCard = (requestId, details) => sendJson("PUT", `/api/requests/${requestId}/card`, details);
export const approveCard = (requestId) => sendJson("POST", `/api/requests/${requestId}/card/approve`);
export const cardPreviewUrl = (requestId, kind, functionId, stamp) =>
  `${BASE_URL}/api/requests/${requestId}/card/preview.png?kind=${kind}${functionId ? `&function=${encodeURIComponent(functionId)}` : ""}&t=${stamp}`;
export const documentUrl = (requestId, name) =>
  `${BASE_URL}/api/requests/${requestId}/documents/file?name=${encodeURIComponent(name)}`;
export const documentsZipUrl = (requestId) => `${BASE_URL}/api/requests/${requestId}/documents.zip`;
export const generateDocuments = (requestId) => sendJson("POST", `/api/requests/${requestId}/documents`);

export function submitDetailsStream(requestId, answers, guestsCsv, onEvent, functions = null) {
  return streamPlan(`${BASE_URL}/api/requests/${requestId}/details/stream`,
    { answers, guests_csv: guestsCsv || null, functions }, onEvent);
}
export const getGuestSampleUrl = () => `${BASE_URL}/api/guests/sample.csv`;
