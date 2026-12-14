import { useEffect, useMemo, useRef, useState } from "react";
import {
  getAvailableBatches,
  getConsumptionRecords,
  getExpiryAlerts,
  getInventory,
  getOpenRedistributionRequests,
  getRedistributionRequests,
  getSurplus,
  getTransfers,
} from "../services/api";

const QUICK_QUESTIONS = [
  "Summarize my inventory",
  "What expires soon?",
  "Any restock risks?",
  "Find partner offers",
  "Show my requests",
];

const STOP_WORDS = new Set([
  "about", "available", "batch", "batches", "does", "expire", "expires",
  "find", "have", "help", "inventory", "medicine", "medicines", "much",
  "need", "offer", "offers", "partner", "partners", "please", "quantity",
  "request", "requests", "show", "stock", "tell", "the", "what", "when",
  "which", "with", "soon", "my", "our", "is", "are", "for", "how",
]);

function normalizeText(value) {
  return String(value || "").trim().toLowerCase().replace(/\s+/g, " ");
}

function findMentionedMedicine(question, data) {
  const medicines = [
    ...data.inventory.map((item) => item.medicine_name),
    ...data.expiryAlerts.map((item) => item.medicine_name),
    ...data.surplusAnalysis.map((item) => item.medicine_name),
    ...data.partnerBatches.map((item) => item.medicine_name),
    ...data.openRequests.map((item) => item.medicine_name),
    ...data.requests.map((item) => item.medicine_name),
  ]
    .filter(Boolean)
    .filter((name, index, list) =>
      list.findIndex((candidate) => normalizeText(candidate) === normalizeText(name)) === index
    )
    .sort((left, right) => right.length - left.length);

  const normalizedQuestion = normalizeText(question);
  const exactPhrase = medicines.find((name) =>
    normalizedQuestion.includes(normalizeText(name))
  );
  if (exactPhrase) return exactPhrase;

  const questionWords = normalizedQuestion
    .split(/[^a-z0-9]+/)
    .filter((word) => word.length >= 3 && !STOP_WORDS.has(word));

  return medicines.find((name) =>
    questionWords.some((word) => normalizeText(name).includes(word))
  ) || "";
}

function buildAnswer(question, data, analysis) {
  const query = normalizeText(question);
  const medicine = findMentionedMedicine(question, data);
  const medicineMatches = (item) =>
    !medicine || normalizeText(item.medicine_name) === normalizeText(medicine);
  const suffix = medicine ? ` for ${medicine}` : "";

  if (/^(hi|hello|hey|help)\b/.test(query) || query === "what can you do") {
    return (
      "I can search your current inventory, expiry alerts, 30-day forecast, " +
      "partner offers, redistribution requests and transfers. Try a suggested " +
      "question or type a medicine name."
    );
  }

  if (/\b(summary|summarize|overview|everything)\b/.test(query)) {
    const onHand = data.inventory.reduce(
      (total, item) => total + Number(item.quantity || 0),
      0
    );
    const reserved = data.inventory.reduce(
      (total, item) => total + Number(item.reserved_quantity || 0),
      0
    );
    return [
      `Organization: ${data.organizationName}.`,
      `Inventory: ${data.inventory.length} batch(es), ${onHand} units on hand and ${reserved} reserved.`,
      `Expiry alerts: ${analysis.expiryRisks.length} batch(es) expired or expiring within 30 days.`,
      `Forecast restock risks: ${analysis.shortages.length}.`,
      `Eligible partner offers: ${data.partnerBatches.length}.`,
      `Your requests: ${data.requests.length}; open partner needs: ${data.openRequests.length}; transfers: ${data.transfers.length}.`,
    ].join("\n");
  }

  if (/\b(expir|expiry|expire|expired)\b/.test(query)) {
    const alerts = data.expiryAlerts
      .filter(medicineMatches)
      .sort((left, right) => left.days_remaining - right.days_remaining)
      .slice(0, 6);
    if (!alerts.length) {
      return medicine
        ? `I found no expiry alert for ${medicine} in your current data.`
        : "There are no expiry alerts in the current inventory data.";
    }

    return [
      `Expiry alerts${suffix}:`,
      ...alerts.map((item) => {
        const timing = item.days_remaining < 0
          ? `expired ${Math.abs(item.days_remaining)} days ago`
          : `expires in ${item.days_remaining} days`;
        return `• ${item.medicine_name}, batch ${item.batch_number}: ${timing} (${item.risk_level} risk).`;
      }),
      "Expired stock is not recommended for redistribution.",
    ].join("\n");
  }

  if (/\b(forecast|demand|shortage|shortages|restock|low stock)\b/.test(query)) {
    const rows = analysis.medicineTotals.filter((item) =>
      medicine
        ? normalizeText(item.medicineName) === normalizeText(medicine)
        : item.historicalRecords > 0
    );
    if (!rows.length || rows.every((item) => item.historicalRecords === 0)) {
      return medicine
        ? `I don't have consumption history to estimate demand for ${medicine}.`
        : "No consumption history is available for a demand estimate yet.";
    }

    return [
      `30-day historical-baseline forecast${suffix}:`,
      ...rows.slice(0, 8).map((item) => {
        const gap = Math.max(0, item.predictedDemand - item.usableQuantity);
        return `• ${item.medicineName}: estimated demand ${item.predictedDemand}, usable unexpired stock ${item.usableQuantity}${gap ? `, potential gap ${gap}` : ", no estimated gap"}.`;
      }),
      "This is an estimate from recorded history, not a guarantee or clinical recommendation.",
    ].join("\n");
  }

  if (/\b(transfer|transfers|received|delivery)\b/.test(query)) {
    const transferRows = data.transfers.slice(0, 8);
    return transferRows.length
      ? [
        "Recent transfers:",
        ...transferRows.map((item) =>
          `• Transfer #${item.id} for request #${item.request_id}: ${item.status}.`
        ),
      ].join("\n")
      : "There are no transfers recorded for your organization.";
  }

  if (/\b(request|requests|need|needs)\b/.test(query)) {
    const ownRequests = data.requests.filter(medicineMatches);
    const partnerNeeds = data.openRequests.filter(medicineMatches);
    const lines = [
      ...ownRequests.slice(0, 6).map((item) =>
        `• Your request #${item.id}: ${item.medicine_name || "medicine"} × ${item.requested_quantity}, ${item.status}${item.batch_id ? `, batch #${item.batch_id}` : ", awaiting a donor match"}.`
      ),
      ...partnerNeeds.slice(0, 4).map((item) =>
        `• ${item.requesting_organization_name} needs ${item.medicine_name} × ${item.requested_quantity}.`
      ),
    ];
    return lines.length
      ? ["Redistribution requests and open partner needs:", ...lines].join("\n")
      : medicine
        ? `I found no redistribution request for ${medicine}.`
        : "There are no requests or open partner needs in the current data.";
  }

  if (/\b(partner|partners|offer|offers|surplus|donor|available)\b/.test(query)) {
    const offers = data.partnerBatches.filter(medicineMatches).slice(0, 8);
    return offers.length
      ? [
        `Approved partner offers${suffix}:`,
        ...offers.map((item) =>
          `• ${item.medicine_name}, batch ${item.batch_number}: ${item.quantity} units; expires ${item.expiry_date}.`
        ),
      ].join("\n")
      : medicine
        ? `No eligible partner offer for ${medicine} is currently listed. You can submit an open request for verified partners to review.`
        : "No eligible partner offers are currently listed.";
  }

  if (/\b(consumption|history|used)\b/.test(query)) {
    const recent = data.consumption.records.filter((item) =>
      medicine
        ? normalizeText(item.medicine_name) === normalizeText(medicine)
        : true
    );
    const total = data.consumption.total;
    return medicine
      ? `The API reports ${total} consumption records in total. I found ${recent.length} recent loaded record(s)${suffix}; the forecast uses the full matching history on the backend.`
      : `The API reports ${total} consumption records in total. The forecast is based on historical calendar-day averages.`;
  }

  if (/\b(inventory|stock|quantity|batch|batches|how many)\b/.test(query)) {
    const batches = data.inventory.filter(medicineMatches);
    if (!batches.length) {
      return medicine
        ? `No inventory batch for ${medicine} is recorded under your organization.`
        : "Your organization has no inventory batches in the current data.";
    }
    const onHand = batches.reduce(
      (total, item) => total + Number(item.quantity || 0),
      0
    );
    const reserved = batches.reduce(
      (total, item) => total + Number(item.reserved_quantity || 0),
      0
    );
    const usable = batches
      .filter((item) => item.expiry_date >= new Date().toISOString().slice(0, 10))
      .reduce(
        (total, item) =>
          total + Math.max(
            0,
            Number(item.quantity || 0) - Number(item.reserved_quantity || 0)
          ),
        0
      );
    return [
      `Inventory${suffix}: ${batches.length} batch(es), ${onHand} units on hand, ${reserved} reserved, ${usable} unexpired and unreserved units.`,
      ...batches.slice(0, 6).map((item) =>
        `• Batch ${item.batch_number}: ${item.quantity} on hand, ${item.reserved_quantity || 0} reserved, expires ${item.expiry_date}.`
      ),
    ].join("\n");
  }

  const searchResults = [
    ...data.inventory
      .filter((item) => medicineMatches(item))
      .map((item) => `Inventory batch ${item.batch_number}: ${item.quantity} units, expires ${item.expiry_date}.`),
    ...data.partnerBatches
      .filter((item) => medicineMatches(item))
      .map((item) => `Partner offer ${item.batch_number}: ${item.quantity} units, expires ${item.expiry_date}.`),
    ...data.expiryAlerts
      .filter((item) => medicineMatches(item))
      .map((item) => `Expiry alert for batch ${item.batch_number}: ${item.days_remaining} days remaining.`),
  ];

  return searchResults.length
    ? ["Matches from your loaded MedConnect data:", ...searchResults.slice(0, 8).map((item) => `• ${item}`)].join("\n")
    : "I couldn't find that in the loaded data. Ask about inventory, expiry, forecast, partner offers, requests or transfers.";
}

function AIAssistant({ organization }) {
  const [inventory, setInventory] = useState([]);
  const [expiryAlerts, setExpiryAlerts] = useState([]);
  const [surplusAnalysis, setSurplusAnalysis] = useState([]);
  const [partnerBatches, setPartnerBatches] = useState([]);
  const [requests, setRequests] = useState([]);
  const [openRequests, setOpenRequests] = useState([]);
  const [transfers, setTransfers] = useState([]);
  const [consumption, setConsumption] = useState({ total: 0, records: [] });
  const [messages, setMessages] = useState([
    {
      id: 1,
      role: "assistant",
      content: "Hi! Ask me to search your inventory, expiry alerts, forecast, partner offers, requests or transfers.",
    },
  ]);
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refreshVersion, setRefreshVersion] = useState(0);
  const messageEndRef = useRef(null);
  const nextMessageId = useRef(2);

  useEffect(() => {
    let active = true;

    const loadData = async () => {
      if (!organization?.id) {
        setLoading(false);
        setError("Organization details are not available. Sign in again.");
        return;
      }

      setLoading(true);
      setError("");
      try {
        const [
          inventoryResponse,
          expiryResponse,
          surplusResponse,
          partnerResponse,
          requestResponse,
          openRequestResponse,
          transferResponse,
          consumptionResponse,
        ] = await Promise.all([
          getInventory(),
          getExpiryAlerts(),
          getSurplus(organization.id, 30),
          getAvailableBatches(),
          getRedistributionRequests(),
          getOpenRedistributionRequests(),
          getTransfers(),
          getConsumptionRecords(),
        ]);
        if (!active) return;
        setInventory(inventoryResponse);
        setExpiryAlerts(expiryResponse.alerts);
        setSurplusAnalysis(surplusResponse.surplus_analysis);
        setPartnerBatches(partnerResponse.batches);
        setRequests(requestResponse.requests);
        setOpenRequests(openRequestResponse.requests);
        setTransfers(transferResponse.transfers);
        setConsumption(consumptionResponse);
      } catch (loadError) {
        if (active) setError(loadError.message);
      } finally {
        if (active) setLoading(false);
      }
    };

    loadData();
    return () => {
      active = false;
    };
  }, [organization?.id, refreshVersion]);

  const analysis = useMemo(() => {
    const today = new Date().toISOString().slice(0, 10);
    const medicineTotals = new Map();

    inventory.forEach((batch) => {
      const key = normalizeText(batch.medicine_name);
      if (!key) return;
      const current = medicineTotals.get(key) || {
        medicineName: batch.medicine_name,
        usableQuantity: 0,
        predictedDemand: 0,
        historicalRecords: 0,
      };
      if (batch.expiry_date >= today) {
        current.usableQuantity += Math.max(
          0,
          Number(batch.quantity) - Number(batch.reserved_quantity || 0)
        );
      }
      medicineTotals.set(key, current);
    });

    surplusAnalysis.forEach((item) => {
      const key = normalizeText(item.medicine_name);
      if (!key) return;
      const current = medicineTotals.get(key) || {
        medicineName: item.medicine_name,
        usableQuantity: 0,
        predictedDemand: 0,
        historicalRecords: 0,
      };
      current.predictedDemand = Math.max(
        current.predictedDemand,
        Number(item.predicted_demand || 0)
      );
      current.historicalRecords = Math.max(
        current.historicalRecords,
        Number(item.historical_records || 0)
      );
      medicineTotals.set(key, current);
    });

    const medicineSummaries = [...medicineTotals.values()].map((item) => ({
      ...item,
      deficit: Math.max(0, item.predictedDemand - item.usableQuantity),
    }));
    const shortages = medicineSummaries.filter(
      (item) => item.historicalRecords > 0 && item.deficit > 0
    );
    const expiryRisks = expiryAlerts
      .filter((item) => Number(item.days_remaining) <= 30)
      .sort((left, right) => left.days_remaining - right.days_remaining);

    return { medicineTotals: medicineSummaries, shortages, expiryRisks };
  }, [inventory, expiryAlerts, surplusAnalysis]);

  useEffect(() => {
    messageEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const data = {
    organizationName: organization?.name || "your organization",
    inventory,
    expiryAlerts,
    surplusAnalysis,
    partnerBatches,
    requests,
    openRequests,
    transfers,
    consumption,
  };

  const askQuestion = (submittedQuestion) => {
    const trimmedQuestion = submittedQuestion.trim();
    if (!trimmedQuestion) return;

    const answer = loading
      ? "I'm still loading your organization's data. Please try again in a moment."
      : error
        ? "I can't search while the backend data is unavailable. Refresh after the connection is restored."
        : buildAnswer(trimmedQuestion, data, analysis);

    setMessages((previous) => [
      ...previous,
      {
        id: nextMessageId.current++,
        role: "user",
        content: trimmedQuestion,
      },
      {
        id: nextMessageId.current++,
        role: "assistant",
        content: answer,
      },
    ]);
    setQuestion("");
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    askQuestion(question);
  };

  const resetChat = () => {
    setMessages([
      {
        id: nextMessageId.current++,
        role: "assistant",
        content: "Chat cleared. Ask me to search your current MedConnect data.",
      },
    ]);
  };

  return (
    <div className="ai-insights-page">
      <div className="page-heading">
        <div>
          <h2>MedConnect AI Chat</h2>
          <p>Search your organization’s current medicine coordination data.</p>
        </div>
        <button
          className="btn btn-outline-success"
          onClick={() => setRefreshVersion((version) => version + 1)}
          disabled={loading}
        >
          {loading ? "Loading data..." : "Refresh data"}
        </button>
      </div>

      <div className="ai-chat-note">
        <span className="ai-demo-badge">DEMO</span>
        <span>
          Uses data loaded from MedConnect in this browser session. Questions
          are not sent to an external AI service.
        </span>
        <span className={`ai-data-status ${error ? "offline" : loading ? "loading" : ""}`}>
          {error ? "Data unavailable" : loading ? "Loading" : "Data ready"}
        </span>
      </div>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      <section className="ai-chat-panel" aria-label="MedConnect data assistant">
        <div className="ai-chat-toolbar">
          <div>
            <strong>MedConnect Assistant</strong>
            <small>
              {loading
                ? "Loading organization data..."
                : `${inventory.length} batches · ${expiryAlerts.length} expiry alerts · ${partnerBatches.length} partner offers · ${requests.length} requests`}
            </small>
          </div>
          <button
            type="button"
            className="btn btn-sm btn-outline-secondary"
            onClick={resetChat}
          >
            Clear chat
          </button>
        </div>

        <div className="ai-chat-messages" aria-live="polite">
          {messages.map((message) => (
            <div
              className={`ai-chat-message ${message.role}`}
              key={message.id}
            >
              <span className="ai-chat-avatar">
                {message.role === "assistant" ? "M" : "You"}
              </span>
              <p>{message.content}</p>
            </div>
          ))}
          <div ref={messageEndRef} />
        </div>

        <div className="ai-chat-prompts">
          {QUICK_QUESTIONS.map((prompt) => (
            <button
              type="button"
              key={prompt}
              onClick={() => askQuestion(prompt)}
              disabled={loading}
            >
              {prompt}
            </button>
          ))}
        </div>

        <form className="ai-chat-form" onSubmit={handleSubmit}>
          <label className="visually-hidden" htmlFor="ai-chat-question">
            Ask about your MedConnect data
          </label>
          <input
            id="ai-chat-question"
            type="search"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Ask about inventory, expiry, forecast, requests..."
            autoComplete="off"
          />
          <button
            className="primary-btn"
            type="submit"
            disabled={!question.trim()}
          >
            Search
          </button>
        </form>
      </section>
    </div>
  );
}

export default AIAssistant;
