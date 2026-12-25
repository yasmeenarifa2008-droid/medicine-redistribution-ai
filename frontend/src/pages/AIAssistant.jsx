import { useEffect, useMemo, useRef, useState } from "react";
import { useI18n } from "../i18n/I18nContext";
import {
  getAiStatus,
  getAvailableBatches,
  getConsumptionRecords,
  getExpiryAlerts,
  getInventory,
  getOpenRedistributionRequests,
  getRedistributionRequests,
  getSurplus,
  getTransfers,
  sendAiChat,
} from "../services/api";

const QUICK_QUESTIONS = [
  "Summarize my inventory",
  "What expires soon?",
  "Any restock risks?",
  "Find partner offers",
  "Show my requests",
];

const PHARMACY_AI_SUGGESTIONS = [
  "How does partial fulfilment work?",
  "How do I bulk import CSV or XLSX inventory?",
  "How do I search the public medicine catalogue?",
  "How do I track an incoming medicine transfer?",
];

const HOSPITAL_AI_SUGGESTIONS = [
  "How do I create an oxygen cylinder request?",
  "How do hospitals coordinate blood bank requests?",
  "How does emergency specialist coordination work?",
  "How do I track an oxygen transfer?",
];

const GENERAL_AI_SUGGESTIONS = [
  "How does partial fulfilment work?",
  "How do hospitals coordinate blood bank requests?",
  "How does emergency specialist coordination work?",
  "How do I change my preferred language?",
];

function normalizeText(value) {
  return String(value || "").trim().toLowerCase().replace(/\s+/g, " ");
}

function buildLocalAnswer(question, data, analysis) {
  const query = normalizeText(question);
  if (/\b(summary|summarize|overview|everything)\b/.test(query)) {
    const onHand = data.inventory.reduce((sum, item) => sum + Number(item.quantity || 0), 0);
    const reserved = data.inventory.reduce((sum, item) => sum + Number(item.reserved_quantity || 0), 0);
    return [
      `Organization: ${data.organizationName}.`,
      `Inventory: ${data.inventory.length} batch(es), ${onHand} units on hand, ${reserved} reserved.`,
      `Expiry alerts (<=30d or expired): ${analysis.expiryRisks.length}.`,
      `Forecast restock risks: ${analysis.shortages.length}.`,
      `Eligible partner offers: ${data.partnerBatches.length}.`,
      `Requests: ${data.requests.length}; transfers: ${data.transfers.length}.`,
    ].join("\n");
  }
  if (/\b(expir|expiry|expire|expired)\b/.test(query)) {
    const alerts = data.expiryAlerts.slice().sort((a, b) => a.days_remaining - b.days_remaining).slice(0, 6);
    return alerts.length
      ? ["Expiry alerts:", ...alerts.map((a) => `• ${a.medicine_name} (${a.batch_number}): ${a.days_remaining < 0 ? `expired ${Math.abs(a.days_remaining)}d ago` : `${a.days_remaining}d left`}`)].join("\n")
      : "No expiry alerts in your current inventory.";
  }
  if (/\b(forecast|demand|shortage|restock|low stock)\b/.test(query)) {
    const rows = analysis.medicineTotals.filter((i) => i.historicalRecords > 0).slice(0, 6);
    return rows.length
      ? ["30-day baseline forecast:", ...rows.map((r) => `• ${r.medicineName}: est. ${r.predictedDemand}, usable ${r.usableQuantity}, gap ${r.deficit}`)].join("\n")
      : "No consumption history available yet.";
  }
  if (/\b(partner|offer|surplus)\b/.test(query)) {
    return data.partnerBatches.length
      ? ["Approved partner offers:", ...data.partnerBatches.slice(0, 6).map((b) => `• ${b.medicine_name} (${b.batch_number}): ${b.quantity} units, exp ${b.expiry_date}`)].join("\n")
      : "No eligible partner offers listed right now.";
  }
  if (/\b(request|transfer)\b/.test(query)) {
    return data.requests.length
      ? ["Recent requests:", ...data.requests.slice(0, 6).map((r) => `• Req #${r.id}: ${r.medicine_name || "medicine"} × ${r.requested_quantity} (${r.status})`)].join("\n")
      : "No redistribution requests found.";
  }
  return "Ask about inventory summary, expiry alerts, demand forecast, partner offers, or requests.";
}

function formatFriendlyAiError(message) {
  const raw = String(message || "");
  if (/404|not found/i.test(raw)) {
    return "The AI service endpoint or configured Gemini model could not be reached. Confirm the backend server has been restarted with the latest GEMINI_MODEL setting.";
  }
  if (/502|503|504/.test(raw)) {
    return "The AI assistant is temporarily unavailable. Please try again shortly.";
  }
  return raw || "Unable to reach the AI assistant right now.";
}

function AIAssistant({ organization }) {
  const { language, setLanguage, languages, t } = useI18n();
  const isPharmacy = (organization?.role || "PHARMACY").toUpperCase() === "PHARMACY";
  const [inventory, setInventory] = useState([]);
  const [expiryAlerts, setExpiryAlerts] = useState([]);
  const [surplusAnalysis, setSurplusAnalysis] = useState([]);
  const [partnerBatches, setPartnerBatches] = useState([]);
  const [requests, setRequests] = useState([]);
  const [openRequests, setOpenRequests] = useState([]);
  const [transfers, setTransfers] = useState([]);
  const [consumption, setConsumption] = useState({ total: 0, records: [] });
  const [localMessages, setLocalMessages] = useState([
    { id: 1, role: "assistant", content: "Ask me to search your live MedConnect data locally." },
  ]);
  const [localQuery, setLocalQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [dataError, setDataError] = useState("");

  // Gemini / fallback chat state
  const [aiStatus, setAiStatus] = useState(null);
  const [aiMessages, setAiMessages] = useState([]);
  const [aiInput, setAiInput] = useState("");
  const [aiBusy, setAiBusy] = useState(false);
  const [aiError, setAiError] = useState("");
  const [lastFailedInput, setLastFailedInput] = useState("");

  // Voice-to-text state
  const [voiceListening, setVoiceListening] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const speechRef = useRef(null);
  const aiEndRef = useRef(null);
  const nextIdRef = useRef(2);
  const speechSupported =
    typeof window !== "undefined" &&
    Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);

  useEffect(() => {
    let active = true;
    if (!organization?.id || !isPharmacy) {
      return () => {
        active = false;
      };
    }
    Promise.all([
      getInventory(),
      getExpiryAlerts(),
      getSurplus(organization.id, 30),
      getAvailableBatches(),
      getRedistributionRequests(),
      getOpenRedistributionRequests(),
      getTransfers(),
      getConsumptionRecords(),
    ])
      .then(([inv, exp, surp, part, reqs, open, trf, cons]) => {
        if (!active) return;
        setInventory(inv);
        setExpiryAlerts(exp.alerts);
        setSurplusAnalysis(surp.surplus_analysis);
        setPartnerBatches(part.batches);
        setRequests(reqs.requests);
        setOpenRequests(open.requests);
        setTransfers(trf.transfers);
        setConsumption(cons);
      })
      .catch((err) => {
        if (active) setDataError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [organization?.id, isPharmacy]);

  useEffect(() => {
    let active = true;
    getAiStatus()
      .then((status) => {
        if (active) setAiStatus(status);
      })
      .catch((err) => {
        if (active) setAiError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    aiEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [aiMessages]);

  useEffect(() => () => speechRef.current?.abort(), []);

  const analysis = useMemo(() => {
    const today = new Date().toISOString().slice(0, 10);
    const map = new Map();
    inventory.forEach((b) => {
      const k = normalizeText(b.medicine_name);
      const curr = map.get(k) || { medicineName: b.medicine_name, usableQuantity: 0, predictedDemand: 0, historicalRecords: 0 };
      if (b.expiry_date >= today) curr.usableQuantity += Math.max(0, Number(b.quantity) - Number(b.reserved_quantity || 0));
      map.set(k, curr);
    });
    surplusAnalysis.forEach((s) => {
      const k = normalizeText(s.medicine_name);
      const curr = map.get(k) || { medicineName: s.medicine_name, usableQuantity: 0, predictedDemand: 0, historicalRecords: 0 };
      curr.predictedDemand = Math.max(curr.predictedDemand, Number(s.predicted_demand || 0));
      curr.historicalRecords = Math.max(curr.historicalRecords, Number(s.historical_records || 0));
      map.set(k, curr);
    });
    const medicineTotals = [...map.values()].map((i) => ({ ...i, deficit: Math.max(0, i.predictedDemand - i.usableQuantity) }));
    const shortages = medicineTotals.filter((i) => i.historicalRecords > 0 && i.deficit > 0);
    const expiryRisks = expiryAlerts.filter((a) => Number(a.days_remaining) <= 30);
    return { medicineTotals, shortages, expiryRisks };
  }, [inventory, expiryAlerts, surplusAnalysis]);

  const askLocal = (text) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    const answer = buildLocalAnswer(
      trimmed,
      { organizationName: organization?.name || "Organization", inventory, expiryAlerts, partnerBatches, requests, openRequests, transfers, consumption },
      analysis
    );
    setLocalMessages((prev) => [
      ...prev,
      { id: nextIdRef.current++, role: "user", content: trimmed },
      { id: nextIdRef.current++, role: "assistant", content: answer },
    ]);
    setLocalQuery("");
  };

  const sendToGemini = async (overrideText) => {
    const text = (overrideText ?? aiInput).trim();
    if (!text || aiBusy) return;
    const conversation = [...aiMessages, { role: "user", content: text }].slice(-10);
    setAiBusy(true);
    setAiError("");
    setLastFailedInput("");
    try {
      const result = await sendAiChat(conversation, language);
      setAiMessages([
        ...conversation,
        {
          role: "assistant",
          content: result.answer,
          provider: result.provider,
          fallback: result.fallback,
        },
      ]);
      setAiInput("");
    } catch (err) {
      setAiError(formatFriendlyAiError(err.message));
      setLastFailedInput(text);
    } finally {
      setAiBusy(false);
    }
  };

  const startVoice = () => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      setVoiceError("Voice input is unavailable in this browser. You can type instead.");
      return;
    }
    const langMeta = languages.find((l) => l.code === language) || languages[0];
    const recognition = new SR();
    recognition.lang = langMeta.speechCode;
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript?.trim() || "";
      if (transcript) {
        // Put transcript in editable input box — NEVER auto-submit!
        setAiInput((curr) => `${curr}${curr.trim() ? " " : ""}${transcript}`.slice(0, 2000));
      }
      setVoiceError("");
    };
    recognition.onerror = (event) => {
      setVoiceError(
        event.error === "not-allowed"
          ? "Microphone permission denied. Allow mic access or type your message."
          : `Speech recognition error (${event.error}). You can type instead.`
      );
    };
    recognition.onend = () => {
      setVoiceListening(false);
      speechRef.current = null;
    };
    try {
      speechRef.current = recognition;
      recognition.start();
      setVoiceListening(true);
      setVoiceError("");
    } catch {
      setVoiceListening(false);
      setVoiceError("Could not start microphone. Type your message instead.");
    }
  };

  const stopVoice = () => {
    speechRef.current?.stop();
    setVoiceListening(false);
  };

  return (
    <div className="ai-insights-page">
      <div className="page-heading">
        <div>
          <h2>{t("ai.title")}</h2>
          <p>{t("ai.subtitle")}</p>
        </div>
        <span className={`badge ${aiStatus?.configured ? "bg-success" : "bg-warning text-dark"}`}>
          {aiStatus?.configured
            ? `${t("ai.geminiBadge")} (${aiStatus.model})`
            : t("ai.fallbackBadge")}
        </span>
      </div>

      <section className="card mb-4 shadow-sm">
        <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
          <div>
            <strong>Multilingual Assistant (Google Gemini + Safe Fallback)</strong>
            <div className="small text-muted">
              Conversation text only is sent through the backend when GEMINI_API_KEY is configured. Do not enter patient identifiers.
            </div>
          </div>
          <div className="d-flex gap-2 align-items-center">
            <select
              className="form-select form-select-sm"
              value={language}
              onChange={(e) => setLanguage(e.target.value, true)}
              disabled={aiBusy || voiceListening}
            >
              {languages.map((l) => (
                <option key={l.code} value={l.code}>{l.name} ({l.nativeName})</option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-sm btn-outline-secondary"
              disabled={aiMessages.length === 0 || aiBusy}
              onClick={() => { setAiMessages([]); setAiError(""); }}
            >
              Clear
            </button>
          </div>
        </div>
        <div className="card-body">
          <div className="mb-2 d-flex flex-wrap gap-1">
            {(isPharmacy
              ? PHARMACY_AI_SUGGESTIONS
              : (organization?.role || "").toUpperCase() === "HOSPITAL"
                ? HOSPITAL_AI_SUGGESTIONS
                : GENERAL_AI_SUGGESTIONS
            ).map((s) => (
              <button
                key={s}
                type="button"
                className="btn btn-sm btn-outline-info"
                disabled={aiBusy}
                onClick={() => sendToGemini(s)}
              >
                {s}
              </button>
            ))}
          </div>

          <div className="border rounded p-3 mb-2 bg-light" style={{ minHeight: "160px", maxHeight: "340px", overflowY: "auto" }}>
            {aiMessages.length === 0 ? (
              <p className="text-muted small mb-0">Start a conversation or click a suggested question above.</p>
            ) : (
              aiMessages.map((m, idx) => (
                <div key={idx} className={`mb-2 p-2 rounded ${m.role === "user" ? "bg-primary text-white ms-auto" : "bg-white border"}`} style={{ maxWidth: "85%", whiteSpace: "pre-wrap" }}>
                  <div className="small fw-semibold mb-1">
                    {m.role === "user" ? "You" : m.fallback ? "Rule-based Help" : "Gemini Assistant"}
                  </div>
                  <div className="small">{m.content}</div>
                </div>
              ))
            )}
            {aiBusy && <p className="small text-muted mb-0">Assistant is thinking...</p>}
            <div ref={aiEndRef} />
          </div>

          {aiError && (
            <div className="alert alert-danger py-2 d-flex justify-content-between align-items-center small">
              <span>{aiError}</span>
              {lastFailedInput && (
                <button type="button" className="btn btn-sm btn-outline-danger" onClick={() => sendToGemini(lastFailedInput)}>
                  Retry
                </button>
              )}
            </div>
          )}
          {voiceError && <div className="alert alert-warning py-2 small">{voiceError}</div>}

          <form className="d-flex gap-2" onSubmit={(e) => { e.preventDefault(); sendToGemini(); }}>
            <input
              type="text"
              className="form-control form-control-sm"
              placeholder={t("ai.placeholder")}
              value={aiInput}
              onChange={(e) => setAiInput(e.target.value)}
              maxLength={2000}
              disabled={aiBusy}
            />
            <button
              type="button"
              className={`btn btn-sm ${voiceListening ? "btn-danger" : "btn-outline-success"}`}
              disabled={!speechSupported || aiBusy}
              onClick={voiceListening ? stopVoice : startVoice}
              title={!speechSupported ? "Speech recognition unavailable in this browser" : "Voice input (editable before sending)"}
            >
              {voiceListening ? t("ai.stopMic") : t("ai.mic")}
            </button>
            <button type="submit" className="btn btn-sm btn-success" disabled={!aiInput.trim() || aiBusy}>
              {aiBusy ? "..." : t("ai.send")}
            </button>
          </form>
        </div>
      </section>

      {isPharmacy && dataError && <div className="alert alert-danger py-2">{dataError}</div>}

      {isPharmacy && (
      <section className="ai-chat-panel" aria-label="MedConnect local data search">
        <div className="ai-chat-toolbar">
          <div>
            <strong>Local Organization Data Search</strong>
            <small>{loading ? "Loading..." : `${inventory.length} batches · ${expiryAlerts.length} expiry alerts · ${partnerBatches.length} partner offers`}</small>
          </div>
          <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => setLocalMessages([{ id: nextIdRef.current++, role: "assistant", content: "Chat cleared." }])}>
            Clear
          </button>
        </div>
        <div className="ai-chat-messages" aria-live="polite">
          {localMessages.map((m) => (
            <div className={`ai-chat-message ${m.role}`} key={m.id}>
              <span className="ai-chat-avatar">{m.role === "assistant" ? "M" : "You"}</span>
              <p style={{ whiteSpace: "pre-wrap" }}>{m.content}</p>
            </div>
          ))}
        </div>
        <div className="ai-chat-prompts">
          {QUICK_QUESTIONS.map((q) => (
            <button key={q} type="button" onClick={() => askLocal(q)} disabled={loading}>{q}</button>
          ))}
        </div>
        <form className="ai-chat-form" onSubmit={(e) => { e.preventDefault(); askLocal(localQuery); }}>
          <input type="search" value={localQuery} onChange={(e) => setLocalQuery(e.target.value)} placeholder="Search your loaded inventory, expiry, forecast..." />
          <button className="primary-btn" type="submit" disabled={!localQuery.trim()}>Search</button>
        </form>
      </section>
      )}
    </div>
  );
}

export default AIAssistant;
