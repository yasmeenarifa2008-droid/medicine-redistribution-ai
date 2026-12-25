import { useCallback, useEffect, useMemo, useState } from "react";
import ActionConfirmationCard from "./ActionConfirmationCard";
import {
  acceptOxygenOffer,
  confirmOxygenReceipt,
  createOxygenRequest,
  declineOxygenOffer,
  deleteOxygenAvailability,
  dispatchOxygenTransfer,
  getOxygenAvailability,
  getOxygenMatches,
  getOxygenMessages,
  getOxygenOffers,
  getOxygenRequests,
  getOxygenTransfers,
  publishOxygenAvailability,
  sendOxygenMessage,
  submitOxygenOffer,
  updateOxygenAvailability,
  withdrawOxygenOffer,
} from "../services/api";

const CAPACITY_PRESETS = [
  "5L (Type A)",
  "10L (Type B)",
  "46.7L (Type D)",
  "Dura Cylinder (Liquid O2)",
];

const SPEC_PRESETS = [
  "IS 7285 Medical Oxygen Bullnose Valve",
  "IS 7285 Pin Index Medical Oxygen Valve",
  "ISO 5145 Medical Oxygen Cylinder",
];

function fmtTime(value) {
  if (!value) return "—";
  try {
    return new Date(value).toLocaleString();
  } catch {
    return String(value);
  }
}

function freshnessBadgeClass(freshness) {
  if (freshness === "LIVE") return "bg-success";
  if (freshness === "RECENTLY_UPDATED") return "bg-info text-dark";
  if (freshness === "STALE") return "bg-secondary";
  if (freshness === "UNAVAILABLE") return "bg-dark";
  return "bg-warning text-dark";
}

function statusBadgeClass(status) {
  if (["COMPLETED", "APPROVED", "FULLY_ALLOCATED"].includes(status)) return "bg-success";
  if (["DISPUTED", "DECLINED", "CANCELLED"].includes(status)) return "bg-danger";
  if (["PARTIALLY_ALLOCATED", "DISPATCHED", "IN_TRANSIT", "RECEIVED"].includes(status)) {
    return "bg-info text-dark";
  }
  return "bg-secondary";
}

function buildOxygenTimeline(transfer, request) {
  const status = (transfer?.status || "").toUpperCase();
  const isDisputed =
    status === "DISPUTED" ||
    (transfer?.damaged_quantity || 0) > 0 ||
    (transfer?.missing_quantity || 0) > 0;
  const acceptedDone = Boolean(transfer?.id);
  const dispatchedDone =
    Boolean(transfer?.dispatched_at) ||
    ["DISPATCHED", "IN_TRANSIT", "RECEIVED", "COMPLETED", "DISPUTED"].includes(status);
  const receivedDone =
    (transfer?.received_quantity || 0) > 0 ||
    Boolean(transfer?.received_at) ||
    ["RECEIVED", "COMPLETED", "DISPUTED"].includes(status);
  const completedDone = status === "COMPLETED";

  const stepState = (done, active, disputed = false) => {
    if (disputed) return "disputed";
    if (done) return "completed";
    if (active) return "active";
    return "pending";
  };

  return [
    {
      title: "Request created",
      state: request?.created_at || transfer ? "completed" : "pending",
      meta: request?.created_at
        ? `${fmtTime(request.created_at)} · Required ${request.required_quantity} ${request.fill_requirement}`
        : "Recorded when requesting hospital submitted the requirement",
    },
    {
      title: "Matching hospital found",
      state: acceptedDone ? "completed" : "pending",
      meta: transfer?.supplying_hospital_name
        ? `Matched with verified hospital ${transfer.supplying_hospital_name}`
        : "Strict capacity + specification match required",
    },
    {
      title: "Offer received",
      state: acceptedDone ? "completed" : "pending",
      meta: acceptedDone
        ? `Offer #${transfer.offer_id} for ${transfer.accepted_quantity} cylinder(s)`
        : "Awaiting verified hospital offer",
    },
    {
      title: "Offer accepted",
      state: stepState(acceptedDone, !acceptedDone),
      meta: transfer?.created_at
        ? `${fmtTime(transfer.created_at)} · Accepted ${transfer.accepted_quantity} cylinder(s)`
        : "Awaiting requesting hospital approval",
    },
    {
      title: "Quantity reserved",
      state: stepState(acceptedDone, false),
      meta: acceptedDone
        ? `${transfer.accepted_quantity} cylinder(s) atomically reserved on supplier stock`
        : "Reserved only after offer acceptance",
    },
    {
      title: "Preparing transfer",
      state: stepState(dispatchedDone, acceptedDone && !dispatchedDone),
      meta: dispatchedDone
        ? "Prepared for hospital handover"
        : acceptedDone
          ? "Awaiting supplying hospital to record dispatch"
          : "Not started",
    },
    {
      title: "Dispatched",
      state: stepState(dispatchedDone, false),
      meta: dispatchedDone
        ? [
            fmtTime(transfer.dispatched_at),
            `${transfer.dispatched_quantity} dispatched`,
            transfer.handover_reference ? `Ref: ${transfer.handover_reference}` : null,
          ]
            .filter(Boolean)
            .join(" · ")
        : "Not yet dispatched (no vehicle, courier, GPS, or ETA fabricated)",
    },
    {
      title: isDisputed ? "Receipt recorded with discrepancy" : "Received",
      state: stepState(receivedDone && !isDisputed, dispatchedDone && !receivedDone, isDisputed),
      meta: receivedDone
        ? `${fmtTime(transfer.received_at)} · Received: ${transfer.received_quantity}, Damaged: ${transfer.damaged_quantity}, Missing: ${transfer.missing_quantity}` +
          (transfer.discrepancy_notes ? ` · ${transfer.discrepancy_notes}` : "")
        : "Awaiting requesting hospital confirmation",
    },
    {
      title: isDisputed ? "Discrepancy reported (DISPUTED)" : "Completed",
      state: stepState(completedDone, false, isDisputed),
      meta: completedDone
        ? `${fmtTime(transfer.completed_at)} · Stock reservation finalized`
        : isDisputed
          ? "Use the request communication thread below to resolve discrepancy"
          : "Pending confirmed full receipt",
    },
  ];
}

function OxygenThreadBox({ requestId, currentOrgId }) {
  const [messages, setMessages] = useState([]);
  const [body, setBody] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  const loadMessages = useCallback(async () => {
    try {
      const res = await getOxygenMessages(requestId);
      setMessages(res.messages || []);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [requestId]);

  useEffect(() => {
    let active = true;
    getOxygenMessages(requestId)
      .then((res) => {
        if (active) setMessages(res.messages || []);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [requestId]);

  const handleSend = async (e) => {
    e.preventDefault();
    if (!body.trim() || sending) return;
    setSending(true);
    setError("");
    try {
      await sendOxygenMessage(requestId, { body: body.trim() });
      setBody("");
      await loadMessages();
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="card">
      <div className="card-header py-2 d-flex justify-content-between align-items-center">
        <strong className="small">Request #{requestId} Communication Thread</strong>
        <button type="button" className="btn btn-sm btn-outline-secondary py-0" onClick={loadMessages}>
          Refresh
        </button>
      </div>
      <div className="card-body p-2" style={{ maxHeight: "220px", overflowY: "auto" }}>
        {loading ? (
          <div className="small text-muted">Loading messages...</div>
        ) : error ? (
          <div className="small text-danger">{error}</div>
        ) : messages.length === 0 ? (
          <div className="small text-muted">No messages yet.</div>
        ) : (
          messages.map((m) => {
            const mine = m.sender_hospital_id === currentOrgId;
            return (
              <div
                key={m.id}
                className={`mb-2 p-2 rounded small ${
                  m.message_type !== "CHAT"
                    ? "bg-light text-muted border"
                    : mine
                      ? "bg-success-subtle border border-success-subtle"
                      : "bg-white border"
                }`}
              >
                <div className="d-flex justify-content-between mb-1">
                  <strong>{m.sender_name}</strong>
                  <span className="text-muted" style={{ fontSize: "0.72rem" }}>
                    {fmtTime(m.created_at)}
                  </span>
                </div>
                <div>{m.body}</div>
              </div>
            );
          })
        )}
      </div>
      <form className="card-footer p-2 d-flex gap-2" onSubmit={handleSend}>
        <input
          type="text"
          className="form-control form-control-sm"
          placeholder="Message participating hospital..."
          value={body}
          onChange={(e) => setBody(e.target.value)}
        />
        <button type="submit" className="btn btn-sm btn-success" disabled={sending || !body.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}

function OxygenTransferModal({ transfer, request, currentOrg, onClose, onUpdated }) {
  const isSupplier = transfer.supplying_hospital_id === currentOrg?.id;
  const isRecipient = transfer.requesting_hospital_id === currentOrg?.id;
  const awaitingReceipt = Math.max(
    0,
    (transfer.dispatched_quantity || 0) -
      (transfer.received_quantity || 0) -
      (transfer.damaged_quantity || 0) -
      (transfer.missing_quantity || 0)
  );

  const [dispQty, setDispQty] = useState(transfer.accepted_quantity || 1);
  const [handoverRef, setHandoverRef] = useState("");
  const [rcvQty, setRcvQty] = useState(awaitingReceipt);
  const [dmgQty, setDmgQty] = useState(0);
  const [missQty, setMissQty] = useState(0);
  const [discNotes, setDiscNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const steps = buildOxygenTimeline(transfer, request);
  const status = (transfer.status || "").toUpperCase();

  const handleDispatch = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await dispatchOxygenTransfer(transfer.id, {
        dispatched_quantity: Number(dispQty),
        handover_reference: handoverRef.trim() || null,
      });
      setNotice(`Dispatched ${res.dispatched_quantity} cylinder(s). Awaiting recipient confirmation.`);
      await onUpdated();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleReceipt = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await confirmOxygenReceipt(transfer.id, {
        received_quantity: Number(rcvQty || 0),
        damaged_quantity: Number(dmgQty || 0),
        missing_quantity: Number(missQty || 0),
        discrepancy_notes: discNotes.trim() || null,
      });
      setNotice(`Receipt confirmed. Transfer status: ${res.status}.`);
      await onUpdated();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mc-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="mc-ox-transfer-title">
      <div className="mc-modal-panel">
        <div className="p-3 border-bottom d-flex justify-content-between align-items-start bg-light">
          <div>
            <div className="small text-muted fw-semibold">OXYGEN CYLINDER TRANSFER TRACKING</div>
            <h4 id="mc-ox-transfer-title" className="mb-1">
              Transfer #{transfer.id} · {transfer.cylinder_capacity || "Oxygen Cylinder"}
            </h4>
            <div className="small text-muted">
              Request #{transfer.request_id} · {transfer.fill_requirement || "—"} ·{" "}
              <strong>{transfer.supplying_hospital_name}</strong> →{" "}
              <strong>{transfer.requesting_hospital_name}</strong>
            </div>
          </div>
          <div className="d-flex align-items-center gap-2">
            <span className={`badge ${statusBadgeClass(status)}`}>{status}</span>
            <button type="button" className="btn-close" aria-label="Close" onClick={onClose} />
          </div>
        </div>

        <div className="p-3">
          {error && <div className="alert alert-danger py-2 small">{error}</div>}
          {notice && <div className="alert alert-success py-2 small">{notice}</div>}

          <div className="mc-qty-grid mb-3">
            <div className="mc-qty-box">
              <small>Accepted</small>
              <strong>{transfer.accepted_quantity}</strong>
            </div>
            <div className="mc-qty-box">
              <small>Dispatched</small>
              <strong>{transfer.dispatched_quantity}</strong>
            </div>
            <div className="mc-qty-box">
              <small>Received</small>
              <strong style={{ color: "#0f766e" }}>{transfer.received_quantity}</strong>
            </div>
            <div className="mc-qty-box">
              <small>Damaged / Missing</small>
              <strong
                style={{
                  color:
                    transfer.damaged_quantity + transfer.missing_quantity > 0
                      ? "#dc2626"
                      : "#64748b",
                }}
              >
                {transfer.damaged_quantity} / {transfer.missing_quantity}
              </strong>
            </div>
          </div>

          <div className="alert alert-light border py-2 small text-muted mb-3">
            <strong>Verified Event Notice:</strong> Shows only actual backend timestamps and events.
            No GPS location, courier, vehicle, or ETA is fabricated.
          </div>

          <div className="row g-3">
            <div className="col-md-6">
              <h6 className="fw-bold mb-3">Transfer Timeline</h6>
              <ul className="mc-timeline">
                {steps.map((s) => (
                  <li key={s.title} className={`mc-timeline-step ${s.state}`}>
                    <span className="mc-timeline-dot" aria-hidden="true">
                      {s.state === "completed" ? "✓" : s.state === "disputed" ? "!" : s.state === "active" ? "•" : ""}
                    </span>
                    <div className="mc-timeline-title">{s.title}</div>
                    <div className="mc-timeline-meta">{s.meta}</div>
                  </li>
                ))}
              </ul>
            </div>

            <div className="col-md-6">
              {isSupplier && status === "APPROVED" && (
                <form className="card mb-3 border-primary" onSubmit={handleDispatch}>
                  <div className="card-header bg-light">
                    <strong>Record Dispatch (Supplying Hospital)</strong>
                  </div>
                  <div className="card-body row g-2">
                    <div className="col-6">
                      <label className="form-label small mb-0">Quantity dispatched *</label>
                      <input
                        type="number"
                        min="1"
                        max={transfer.accepted_quantity}
                        required
                        className="form-control form-control-sm"
                        value={dispQty}
                        onChange={(e) => setDispQty(e.target.value)}
                      />
                    </div>
                    <div className="col-6">
                      <label className="form-label small mb-0">Handover ref (optional)</label>
                      <input
                        type="text"
                        className="form-control form-control-sm"
                        placeholder="Gate pass / challan"
                        value={handoverRef}
                        onChange={(e) => setHandoverRef(e.target.value)}
                      />
                    </div>
                    <div className="col-12">
                      <button type="submit" className="btn btn-sm btn-primary w-100" disabled={busy}>
                        {busy ? "Recording dispatch..." : "Confirm Dispatch"}
                      </button>
                    </div>
                  </div>
                </form>
              )}

              {isRecipient &&
                ["DISPATCHED", "IN_TRANSIT", "RECEIVED"].includes(status) &&
                awaitingReceipt > 0 && (
                  <form className="card mb-3 border-success" onSubmit={handleReceipt}>
                    <div className="card-header bg-light">
                      <strong>Confirm Receipt (Requesting Hospital Only)</strong>
                    </div>
                    <div className="card-body row g-2">
                      <div className="col-4">
                        <label className="form-label small mb-0">Received</label>
                        <input
                          type="number"
                          min="0"
                          max={awaitingReceipt}
                          className="form-control form-control-sm"
                          value={rcvQty}
                          onChange={(e) => setRcvQty(e.target.value)}
                        />
                      </div>
                      <div className="col-4">
                        <label className="form-label small mb-0">Damaged</label>
                        <input
                          type="number"
                          min="0"
                          max={awaitingReceipt}
                          className="form-control form-control-sm"
                          value={dmgQty}
                          onChange={(e) => setDmgQty(e.target.value)}
                        />
                      </div>
                      <div className="col-4">
                        <label className="form-label small mb-0">Missing</label>
                        <input
                          type="number"
                          min="0"
                          max={awaitingReceipt}
                          className="form-control form-control-sm"
                          value={missQty}
                          onChange={(e) => setMissQty(e.target.value)}
                        />
                      </div>
                      <div className="col-12">
                        <label className="form-label small mb-0">Discrepancy notes (optional)</label>
                        <input
                          type="text"
                          className="form-control form-control-sm"
                          placeholder="Valve check / missing cylinder note"
                          value={discNotes}
                          onChange={(e) => setDiscNotes(e.target.value)}
                        />
                      </div>
                      <div className="col-12">
                        <button type="submit" className="btn btn-sm btn-success w-100" disabled={busy}>
                          {busy ? "Confirming..." : "Confirm Receipt & Update Stock"}
                        </button>
                      </div>
                    </div>
                  </form>
                )}

              <OxygenThreadBox requestId={transfer.request_id} currentOrgId={currentOrg?.id} />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function OxygenExchangePanel({ organization, onOpenConversation }) {
  const [subTab, setSubTab] = useState("requests");
  const [myAvail, setMyAvail] = useState([]);
  const [nearbyAvail, setNearbyAvail] = useState([]);
  const [myRequests, setMyRequests] = useState([]);
  const [openRequests, setOpenRequests] = useState([]);
  const [offers, setOffers] = useState([]);
  const [transfers, setTransfers] = useState([]);
  const [matchesByReq, setMatchesByReq] = useState({});
  const [activeThreadReqId, setActiveThreadReqId] = useState(null);
  const [activeTransferId, setActiveTransferId] = useState(null);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [searchTerm, setSearchTerm] = useState("");
  const [availFilter, setAvailFilter] = useState({ capacity: "", city: "", include_stale: false });
  const [offerDraft, setOfferDraft] = useState({});

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmation, setConfirmation] = useState(null);

  const [reqForm, setReqForm] = useState({
    cylinder_capacity: "46.7L (Type D)",
    cylinder_specification: "IS 7285 Medical Oxygen Bullnose Valve",
    fill_requirement: "FILLED",
    required_quantity: 10,
    urgency: "HIGH",
    city: organization?.city || "",
    required_by: "",
    transport_preference: "PICKUP",
    notes: "",
  });

  const [availForm, setAvailForm] = useState({
    cylinder_capacity: "46.7L (Type D)",
    cylinder_specification: "IS 7285 Medical Oxygen Bullnose Valve",
    filled_quantity: 10,
    empty_quantity: 0,
    city: organization?.city || "",
    notes: "",
  });

  const loadAll = useCallback(async () => {
    setError("");
    try {
      const [mineA, nearA, mineR, openR, off, tr] = await Promise.all([
        getOxygenAvailability({ mine_only: true }),
        getOxygenAvailability(availFilter),
        getOxygenRequests("mine"),
        getOxygenRequests("open"),
        getOxygenOffers(),
        getOxygenTransfers(),
      ]);
      setMyAvail(mineA.records || []);
      setNearbyAvail(nearA.records || []);
      setMyRequests(mineR.requests || []);
      setOpenRequests(openR.requests || []);
      setOffers(off.offers || []);
      setTransfers(tr.transfers || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [availFilter]);

  useEffect(() => {
    let active = true;
    Promise.all([
      getOxygenAvailability({ mine_only: true }),
      getOxygenAvailability(availFilter),
      getOxygenRequests("mine"),
      getOxygenRequests("open"),
      getOxygenOffers(),
      getOxygenTransfers(),
    ])
      .then(([mineA, nearA, mineR, openR, off, tr]) => {
        if (!active) return;
        setMyAvail(mineA.records || []);
        setNearbyAvail(nearA.records || []);
        setMyRequests(mineR.requests || []);
        setOpenRequests(openR.requests || []);
        setOffers(off.offers || []);
        setTransfers(tr.transfers || []);
        setError("");
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [availFilter]);

  const handleCreateRequest = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const payload = {
        ...reqForm,
        required_quantity: Number(reqForm.required_quantity),
        required_by: reqForm.required_by || null,
        notes: reqForm.notes.trim() || null,
      };
      const res = await createOxygenRequest(payload);
      setConfirmation({
        title: `Oxygen Request #${res.id} Created`,
        subtitle: "Verified hospitals with exact matching cylinder capacity & specification can now submit offers.",
        details: [
          { label: "Request ID", value: `#${res.id}` },
          { label: "Capacity", value: res.cylinder_capacity },
          { label: "Fill Type", value: res.fill_requirement },
          { label: "Quantity", value: `${res.required_quantity} cylinders` },
          { label: "Urgency", value: res.urgency },
          { label: "Status", value: res.status },
        ],
      });
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePublishAvail = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await publishOxygenAvailability({
        ...availForm,
        filled_quantity: Number(availForm.filled_quantity),
        empty_quantity: Number(availForm.empty_quantity),
        notes: availForm.notes.trim() || null,
      });
      setConfirmation({
        title: `Oxygen Availability Published (#${res.id})`,
        subtitle: "Confirmed hospital availability is now visible to verified hospitals searching matching specs.",
        details: [
          { label: "Capacity", value: res.cylinder_capacity },
          { label: "Filled", value: `${res.filled_quantity}` },
          { label: "Empty", value: `${res.empty_quantity}` },
          { label: "Freshness", value: res.freshness },
        ],
      });
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleToggleAvailStatus = async (rec) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const next = rec.availability_status === "AVAILABLE" ? "UNAVAILABLE" : "AVAILABLE";
      await updateOxygenAvailability(rec.id, { availability_status: next });
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveAvail = async (recId) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await deleteOxygenAvailability(recId);
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleFindMatches = async (reqId) => {
    setError("");
    try {
      const res = await getOxygenMatches(reqId);
      setMatchesByReq((prev) => ({ ...prev, [reqId]: res }));
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSubmitOffer = async (req) => {
    const draft = offerDraft[req.id] || {};
    const availId = Number(draft.availability_id || 0);
    const qty = Number(draft.offered_quantity || 0);
    if (!availId || qty <= 0) {
      setError("Select a matching availability record and enter a positive cylinder quantity.");
      return;
    }
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await submitOxygenOffer(req.id, {
        availability_id: availId,
        offered_quantity: qty,
        notes: draft.notes || null,
      });
      setConfirmation({
        title: `Offer #${res.offer_id} Submitted`,
        subtitle: `Offered ${res.offered_quantity} cylinder(s) toward Request #${req.id}. Awaiting requesting hospital approval.`,
        details: [
          { label: "Offer ID", value: `#${res.offer_id}` },
          { label: "Request ID", value: `#${res.request_id}` },
          { label: "Quantity", value: `${res.offered_quantity}` },
          { label: "Status", value: res.status },
        ],
      });
      setOfferDraft((prev) => ({ ...prev, [req.id]: {} }));
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleAcceptOffer = async (offerId) => {
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await acceptOxygenOffer(offerId);
      setConfirmation({
        title: `Offer #${offerId} Accepted — Transfer #${res.transfer_id} Created`,
        subtitle: "Cylinders are atomically reserved. Next step: supplying hospital prepares and records dispatch.",
        details: [
          { label: "Transfer ID", value: `#${res.transfer_id}` },
          { label: "Accepted", value: `${res.accepted_quantity} cylinders` },
          { label: "Remaining Need", value: `${res.remaining_quantity} cylinders` },
          { label: "Status", value: res.status },
        ],
        primaryActionLabel: "Track Transfer",
        onPrimaryAction: () => {
          setActiveTransferId(res.transfer_id);
          setConfirmation(null);
        },
      });
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleOfferAction = async (offerId, action) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if (action === "decline") await declineOxygenOffer(offerId);
      if (action === "withdraw") await withdrawOxygenOffer(offerId);
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const activeTransfer = useMemo(
    () => transfers.find((t) => t.id === activeTransferId) || null,
    [transfers, activeTransferId]
  );

  const activeTransferRequest = useMemo(() => {
    if (!activeTransfer) return null;
    return [...myRequests, ...openRequests].find((r) => r.id === activeTransfer.request_id) || null;
  }, [activeTransfer, myRequests, openRequests]);

  const filteredTransfers = useMemo(
    () =>
      transfers.filter((t) => {
        if (statusFilter !== "ALL" && t.status !== statusFilter) return false;
        if (!searchTerm.trim()) return true;
        const hay = `${t.id} ${t.request_id} ${t.cylinder_capacity} ${t.supplying_hospital_name} ${t.requesting_hospital_name}`.toLowerCase();
        return hay.includes(searchTerm.toLowerCase());
      }),
    [transfers, statusFilter, searchTerm]
  );

  return (
    <div>
      <div className="alert alert-info py-2 small">
        <strong>Oxygen & Medical Resources (Verified Hospitals Only):</strong> Only confirmed,
        hospital-reported cylinder availability is shown. Matches require exact cylinder capacity
        and specification — MedConnect never infers compatibility or determines clinical oxygen flow
        requirements.
      </div>

      {!organization?.is_verified && (
        <div className="alert alert-warning py-2 small">
          Your hospital verification is pending. You can view guidelines, but confirmed availability
          publishing and authorized transfers require admin verification.
        </div>
      )}

      {error && <div className="alert alert-danger py-2 small">{error}</div>}
      {confirmation && (
        <ActionConfirmationCard {...confirmation} onDismiss={() => setConfirmation(null)} />
      )}

      <div className="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div className="btn-group btn-group-sm" role="tablist">
          <button
            type="button"
            className={`btn ${subTab === "requests" ? "btn-success" : "btn-outline-secondary"}`}
            onClick={() => setSubTab("requests")}
          >
            Requests & Matches ({myRequests.length + openRequests.length})
          </button>
          <button
            type="button"
            className={`btn ${subTab === "availability" ? "btn-success" : "btn-outline-secondary"}`}
            onClick={() => setSubTab("availability")}
          >
            Availability ({myAvail.length} mine / {nearbyAvail.length} nearby)
          </button>
          <button
            type="button"
            className={`btn ${subTab === "offers" ? "btn-success" : "btn-outline-secondary"}`}
            onClick={() => setSubTab("offers")}
          >
            Offers ({offers.length})
          </button>
          <button
            type="button"
            className={`btn ${subTab === "transfers" ? "btn-success" : "btn-outline-secondary"}`}
            onClick={() => setSubTab("transfers")}
          >
            Transfers & History ({transfers.length})
          </button>
        </div>
        <button type="button" className="btn btn-sm btn-outline-success" onClick={loadAll}>
          Refresh Oxygen Data
        </button>
      </div>

      {loading ? (
        <div className="text-muted small py-3">Loading oxygen resource exchange...</div>
      ) : null}

      {subTab === "requests" && (
        <>
          <section className="card mb-3">
            <div className="card-header">
              <strong>Create Medical Oxygen Cylinder Request</strong>
            </div>
            <form className="card-body row g-2" onSubmit={handleCreateRequest}>
              <div className="col-md-3">
                <label className="form-label small mb-0">Cylinder Capacity *</label>
                <input
                  list="ox-cap-list"
                  required
                  className="form-control form-control-sm"
                  value={reqForm.cylinder_capacity}
                  onChange={(e) => setReqForm((p) => ({ ...p, cylinder_capacity: e.target.value }))}
                />
                <datalist id="ox-cap-list">
                  {CAPACITY_PRESETS.map((c) => (
                    <option key={c} value={c} />
                  ))}
                </datalist>
              </div>
              <div className="col-md-4">
                <label className="form-label small mb-0">Cylinder Specification *</label>
                <input
                  list="ox-spec-list"
                  required
                  className="form-control form-control-sm"
                  value={reqForm.cylinder_specification}
                  onChange={(e) =>
                    setReqForm((p) => ({ ...p, cylinder_specification: e.target.value }))
                  }
                />
                <datalist id="ox-spec-list">
                  {SPEC_PRESETS.map((s) => (
                    <option key={s} value={s} />
                  ))}
                </datalist>
              </div>
              <div className="col-md-2">
                <label className="form-label small mb-0">Requirement *</label>
                <select
                  className="form-select form-select-sm"
                  value={reqForm.fill_requirement}
                  onChange={(e) => setReqForm((p) => ({ ...p, fill_requirement: e.target.value }))}
                >
                  <option value="FILLED">FILLED</option>
                  <option value="EMPTY">EMPTY</option>
                </select>
              </div>
              <div className="col-md-1">
                <label className="form-label small mb-0">Qty *</label>
                <input
                  type="number"
                  min="1"
                  required
                  className="form-control form-control-sm"
                  value={reqForm.required_quantity}
                  onChange={(e) =>
                    setReqForm((p) => ({ ...p, required_quantity: e.target.value }))
                  }
                />
              </div>
              <div className="col-md-2">
                <label className="form-label small mb-0">Urgency</label>
                <select
                  className="form-select form-select-sm"
                  value={reqForm.urgency}
                  onChange={(e) => setReqForm((p) => ({ ...p, urgency: e.target.value }))}
                >
                  <option value="LOW">LOW</option>
                  <option value="NORMAL">NORMAL</option>
                  <option value="HIGH">HIGH</option>
                  <option value="CRITICAL">CRITICAL</option>
                </select>
              </div>
              <div className="col-md-3">
                <label className="form-label small mb-0">City / Location</label>
                <input
                  className="form-control form-control-sm"
                  value={reqForm.city}
                  onChange={(e) => setReqForm((p) => ({ ...p, city: e.target.value }))}
                />
              </div>
              <div className="col-md-3">
                <label className="form-label small mb-0">Transport Preference</label>
                <select
                  className="form-select form-select-sm"
                  value={reqForm.transport_preference}
                  onChange={(e) =>
                    setReqForm((p) => ({ ...p, transport_preference: e.target.value }))
                  }
                >
                  <option value="PICKUP">Hospital Pickup</option>
                  <option value="TRANSPORT_COORDINATION">Transport Coordination</option>
                </select>
              </div>
              <div className="col-md-4">
                <label className="form-label small mb-0">Notes (optional)</label>
                <input
                  className="form-control form-control-sm"
                  placeholder="Valve/dock notes — no patient data"
                  value={reqForm.notes}
                  onChange={(e) => setReqForm((p) => ({ ...p, notes: e.target.value }))}
                />
              </div>
              <div className="col-md-2 d-flex align-items-end">
                <button type="submit" className="btn btn-sm btn-success w-100" disabled={busy}>
                  {busy ? "Creating..." : "Create Request"}
                </button>
              </div>
            </form>
          </section>

          <section className="card mb-3">
            <div className="card-header">
              <strong>My Oxygen Requests ({myRequests.length})</strong>
            </div>
            <div className="card-body">
              {myRequests.length === 0 ? (
                <div className="small text-muted">No oxygen requests created by your hospital yet.</div>
              ) : (
                myRequests.map((r) => {
                  const mData = matchesByReq[r.id];
                  return (
                    <div key={r.id} className="border rounded p-3 mb-2">
                      <div className="d-flex justify-content-between align-items-start flex-wrap gap-2">
                        <div>
                          <strong>
                            Request #{r.id} · {r.cylinder_capacity} ({r.fill_requirement})
                          </strong>{" "}
                          <span className={`badge ${statusBadgeClass(r.status)}`}>{r.status}</span>{" "}
                          <span className="badge bg-warning text-dark">{r.urgency}</span>
                          <div className="small text-muted mt-1">
                            Spec: {r.cylinder_specification} · Required: {r.required_quantity} ·
                            Allocated: {r.allocated_quantity} · Dispatched: {r.dispatched_quantity} ·
                            Received: {r.received_quantity} ·{" "}
                            <strong className="text-dark">Remaining: {r.remaining_quantity}</strong>
                          </div>
                        </div>
                        <div className="d-flex gap-2">
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-primary"
                            onClick={() => handleFindMatches(r.id)}
                          >
                            Find Matches
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-secondary"
                            onClick={() =>
                              setActiveThreadReqId(activeThreadReqId === r.id ? null : r.id)
                            }
                          >
                            Messages
                          </button>
                        </div>
                      </div>

                      {mData && (
                        <div className="mt-3 pt-2 border-top small">
                          <div className="row g-2">
                            <div className="col-md-6">
                              <strong className="text-success">
                                Exact Matches ({mData.exact_matches.length})
                              </strong>
                              {mData.exact_matches.length === 0 ? (
                                <div className="text-muted">No verified exact-quantity matches reported.</div>
                              ) : (
                                mData.exact_matches.map((m) => (
                                  <div key={m.availability_id} className="p-2 mt-1 rounded border border-success-subtle bg-success-subtle">
                                    <strong>{m.hospital_name}</strong> ({m.city || "—"}) ·{" "}
                                    <span className={`badge ${freshnessBadgeClass(m.freshness)}`}>{m.freshness}</span>
                                    <div>
                                      Available: <strong>{m.available_quantity}</strong> {m.fill_requirement}
                                      {m.distance_km != null ? ` · ${m.distance_km} km` : ""}
                                    </div>
                                    <div className="text-muted" style={{ fontSize: "0.75rem" }}>
                                      {m.match_reasons.join(" · ")}
                                    </div>
                                  </div>
                                ))
                              )}
                            </div>
                            <div className="col-md-6">
                              <strong className="text-primary">
                                Partial Matches ({mData.partial_matches.length})
                              </strong>
                              {mData.partial_matches.length === 0 ? (
                                <div className="text-muted">No partial-quantity matches reported.</div>
                              ) : (
                                mData.partial_matches.map((m) => (
                                  <div key={m.availability_id} className="p-2 mt-1 rounded border bg-light">
                                    <strong>{m.hospital_name}</strong> ({m.city || "—"}) ·{" "}
                                    <span className={`badge ${freshnessBadgeClass(m.freshness)}`}>{m.freshness}</span>
                                    <div>
                                      Available: <strong>{m.available_quantity}</strong> of{" "}
                                      {mData.remaining_quantity} remaining
                                    </div>
                                    <div className="text-muted" style={{ fontSize: "0.75rem" }}>
                                      {m.match_reasons.join(" · ")}
                                    </div>
                                  </div>
                                ))
                              )}
                            </div>
                          </div>
                        </div>
                      )}

                      {activeThreadReqId === r.id && (
                        <div className="mt-3">
                          <OxygenThreadBox requestId={r.id} currentOrgId={organization?.id} />
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </section>

          <section className="card">
            <div className="card-header">
              <strong>Open Requests from Other Verified Hospitals ({openRequests.length})</strong>
            </div>
            <div className="card-body">
              {openRequests.length === 0 ? (
                <div className="small text-muted">No open oxygen requests from other hospitals.</div>
              ) : (
                openRequests.map((r) => {
                  const matchingMine = myAvail.filter(
                    (a) =>
                      a.availability_status === "AVAILABLE" &&
                      a.cylinder_capacity.toLowerCase() === r.cylinder_capacity.toLowerCase() &&
                      a.cylinder_specification.toLowerCase() === r.cylinder_specification.toLowerCase()
                  );
                  const draft = offerDraft[r.id] || {};
                  return (
                    <div key={r.id} className="border rounded p-3 mb-2">
                      <div className="d-flex justify-content-between align-items-start flex-wrap gap-2">
                        <div>
                          <strong>
                            Request #{r.id} · {r.requesting_hospital_name}
                          </strong>{" "}
                          <span className={`badge ${statusBadgeClass(r.status)}`}>{r.status}</span>{" "}
                          <span className="badge bg-warning text-dark">{r.urgency}</span>
                          <div className="small text-muted mt-1">
                            {r.cylinder_capacity} · {r.cylinder_specification} · {r.fill_requirement} ·{" "}
                            <strong>Remaining: {r.remaining_quantity}</strong> / {r.required_quantity}
                          </div>
                        </div>
                      </div>
                      {matchingMine.length === 0 ? (
                        <div className="small text-muted mt-2">
                          Publish matching confirmed availability ({r.cylinder_capacity} /{" "}
                          {r.cylinder_specification}) to submit an offer.
                        </div>
                      ) : (
                        <div className="row g-2 mt-2 align-items-end">
                          <div className="col-md-5">
                            <select
                              className="form-select form-select-sm"
                              value={draft.availability_id || ""}
                              onChange={(e) =>
                                setOfferDraft((p) => ({
                                  ...p,
                                  [r.id]: { ...p[r.id], availability_id: e.target.value },
                                }))
                              }
                            >
                              <option value="">Select matching stock...</option>
                              {matchingMine.map((a) => (
                                <option key={a.id} value={a.id}>
                                  #{a.id} — {r.fill_requirement === "EMPTY" ? a.unreserved_empty : a.unreserved_filled} unreserved {r.fill_requirement}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div className="col-md-2">
                            <input
                              type="number"
                              min="1"
                              max={r.remaining_quantity}
                              className="form-control form-control-sm"
                              placeholder="Qty"
                              value={draft.offered_quantity || ""}
                              onChange={(e) =>
                                setOfferDraft((p) => ({
                                  ...p,
                                  [r.id]: { ...p[r.id], offered_quantity: e.target.value },
                                }))
                              }
                            />
                          </div>
                          <div className="col-md-3">
                            <input
                              type="text"
                              className="form-control form-control-sm"
                              placeholder="Notes (optional)"
                              value={draft.notes || ""}
                              onChange={(e) =>
                                setOfferDraft((p) => ({
                                  ...p,
                                  [r.id]: { ...p[r.id], notes: e.target.value },
                                }))
                              }
                            />
                          </div>
                          <div className="col-md-2">
                            <button
                              type="button"
                              className="btn btn-sm btn-primary w-100"
                              disabled={busy}
                              onClick={() => handleSubmitOffer(r)}
                            >
                              Submit Offer
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </section>
        </>
      )}

      {subTab === "availability" && (
        <>
          <section className="card mb-3">
            <div className="card-header">
              <strong>Publish Confirmed Oxygen Cylinder Availability</strong>
            </div>
            <form className="card-body row g-2" onSubmit={handlePublishAvail}>
              <div className="col-md-3">
                <label className="form-label small mb-0">Capacity *</label>
                <input
                  list="ox-cap-list"
                  required
                  className="form-control form-control-sm"
                  value={availForm.cylinder_capacity}
                  onChange={(e) => setAvailForm((p) => ({ ...p, cylinder_capacity: e.target.value }))}
                />
              </div>
              <div className="col-md-4">
                <label className="form-label small mb-0">Specification *</label>
                <input
                  list="ox-spec-list"
                  required
                  className="form-control form-control-sm"
                  value={availForm.cylinder_specification}
                  onChange={(e) =>
                    setAvailForm((p) => ({ ...p, cylinder_specification: e.target.value }))
                  }
                />
              </div>
              <div className="col-md-1">
                <label className="form-label small mb-0">Filled</label>
                <input
                  type="number"
                  min="0"
                  required
                  className="form-control form-control-sm"
                  value={availForm.filled_quantity}
                  onChange={(e) => setAvailForm((p) => ({ ...p, filled_quantity: e.target.value }))}
                />
              </div>
              <div className="col-md-1">
                <label className="form-label small mb-0">Empty</label>
                <input
                  type="number"
                  min="0"
                  className="form-control form-control-sm"
                  value={availForm.empty_quantity}
                  onChange={(e) => setAvailForm((p) => ({ ...p, empty_quantity: e.target.value }))}
                />
              </div>
              <div className="col-md-3 d-flex align-items-end">
                <button type="submit" className="btn btn-sm btn-success w-100" disabled={busy}>
                  {busy ? "Publishing..." : "Publish Availability"}
                </button>
              </div>
            </form>
          </section>

          <section className="card mb-3">
            <div className="card-header">
              <strong>My Published Cylinder Records ({myAvail.length})</strong>
            </div>
            <div className="table-responsive">
              <table className="table table-sm mb-0">
                <thead>
                  <tr>
                    <th>Capacity</th>
                    <th>Specification</th>
                    <th>Filled (Unres.)</th>
                    <th>Empty (Unres.)</th>
                    <th>Status</th>
                    <th>Updated</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {myAvail.length === 0 ? (
                    <tr>
                      <td colSpan="7" className="text-center text-muted small">
                        No cylinder availability published yet.
                      </td>
                    </tr>
                  ) : (
                    myAvail.map((a) => (
                      <tr key={a.id}>
                        <td>{a.cylinder_capacity}</td>
                        <td className="small">{a.cylinder_specification}</td>
                        <td>
                          {a.filled_quantity} ({a.unreserved_filled})
                        </td>
                        <td>
                          {a.empty_quantity} ({a.unreserved_empty})
                        </td>
                        <td>
                          <span className={`badge ${freshnessBadgeClass(a.freshness)}`}>
                            {a.availability_status} · {a.freshness}
                          </span>
                        </td>
                        <td className="small">{fmtTime(a.last_updated_at)}</td>
                        <td className="d-flex gap-1">
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-secondary py-0"
                            onClick={() => handleToggleAvailStatus(a)}
                          >
                            {a.availability_status === "AVAILABLE" ? "Mark Unavail." : "Re-enable"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-danger py-0"
                            onClick={() => handleRemoveAvail(a.id)}
                          >
                            Remove
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="card">
            <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
              <strong>Verified Nearby Hospital Availability</strong>
              <div className="d-flex gap-2 flex-wrap align-items-center">
                <input
                  className="form-control form-control-sm"
                  style={{ width: "140px" }}
                  placeholder="Capacity"
                  value={availFilter.capacity}
                  onChange={(e) => setAvailFilter((p) => ({ ...p, capacity: e.target.value }))}
                />
                <input
                  className="form-control form-control-sm"
                  style={{ width: "120px" }}
                  placeholder="City"
                  value={availFilter.city}
                  onChange={(e) => setAvailFilter((p) => ({ ...p, city: e.target.value }))}
                />
                <label className="small mb-0">
                  <input
                    type="checkbox"
                    className="me-1"
                    checked={availFilter.include_stale}
                    onChange={(e) =>
                      setAvailFilter((p) => ({ ...p, include_stale: e.target.checked }))
                    }
                  />
                  Include stale
                </label>
              </div>
            </div>
            <div className="table-responsive">
              <table className="table table-sm mb-0">
                <thead>
                  <tr>
                    <th>Hospital</th>
                    <th>Capacity</th>
                    <th>Specification</th>
                    <th>Filled</th>
                    <th>Empty</th>
                    <th>Freshness</th>
                    <th>Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {nearbyAvail.length === 0 ? (
                    <tr>
                      <td colSpan="7" className="text-center text-muted small">
                        No confirmed oxygen cylinder availability matched your criteria.
                      </td>
                    </tr>
                  ) : (
                    nearbyAvail.map((a) => (
                      <tr key={a.id}>
                        <td>
                          <strong>{a.hospital_name}</strong>
                          <div className="small text-muted">
                            {a.city || a.location || "—"}
                            {a.distance_km != null ? ` · ${a.distance_km} km` : ""}
                          </div>
                        </td>
                        <td>{a.cylinder_capacity}</td>
                        <td className="small">{a.cylinder_specification}</td>
                        <td>{a.unreserved_filled}</td>
                        <td>{a.unreserved_empty}</td>
                        <td>
                          <span className={`badge ${freshnessBadgeClass(a.freshness)}`}>
                            {a.freshness}
                          </span>
                        </td>
                        <td className="small">{fmtTime(a.last_updated_at)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      {subTab === "offers" && (
        <section className="card">
          <div className="card-header">
            <strong>Incoming & Outgoing Oxygen Offers ({offers.length})</strong>
          </div>
          <div className="table-responsive">
            <table className="table table-sm mb-0">
              <thead>
                <tr>
                  <th>Offer</th>
                  <th>Request</th>
                  <th>Direction</th>
                  <th>Qty</th>
                  <th>Status</th>
                  <th>Reserved</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {offers.length === 0 ? (
                  <tr>
                    <td colSpan="7" className="text-center text-muted small">
                      No oxygen offers yet.
                    </td>
                  </tr>
                ) : (
                  offers.map((o) => {
                    const incoming = o.requesting_hospital_id === organization?.id;
                    return (
                      <tr key={o.id}>
                        <td>#{o.id}</td>
                        <td className="small">
                          #{o.request_id} · {o.cylinder_capacity} ({o.fill_requirement})
                        </td>
                        <td className="small">
                          {incoming
                            ? `From ${o.supplying_hospital_name}`
                            : `To ${o.requesting_hospital_name}`}
                        </td>
                        <td>{o.offered_quantity}</td>
                        <td>
                          <span className={`badge ${statusBadgeClass(o.status)}`}>{o.status}</span>
                        </td>
                        <td className="small">{o.stock_reserved ? "Reserved" : "—"}</td>
                        <td className="d-flex gap-1">
                          {incoming && o.status === "AWAITING_APPROVAL" && (
                            <>
                              <button
                                type="button"
                                className="btn btn-sm btn-success py-0"
                                disabled={busy}
                                onClick={() => handleAcceptOffer(o.id)}
                              >
                                Accept
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm btn-outline-danger py-0"
                                disabled={busy}
                                onClick={() => handleOfferAction(o.id, "decline")}
                              >
                                Decline
                              </button>
                            </>
                          )}
                          {!incoming && o.status === "AWAITING_APPROVAL" && (
                            <button
                              type="button"
                              className="btn btn-sm btn-outline-secondary py-0"
                              disabled={busy}
                              onClick={() => handleOfferAction(o.id, "withdraw")}
                            >
                              Withdraw
                            </button>
                          )}
                          {o.transfer_id && (
                            <button
                              type="button"
                              className="btn btn-sm btn-outline-primary py-0"
                              onClick={() => setActiveTransferId(o.transfer_id)}
                            >
                              Track #{o.transfer_id}
                            </button>
                          )}
                          {onOpenConversation && (
                            <button
                              type="button"
                              className="btn btn-sm btn-outline-success py-0"
                              onClick={() =>
                                onOpenConversation({
                                  recipientOrgId: incoming
                                    ? o.supplying_hospital_id
                                    : o.requesting_hospital_id,
                                  linkedEntityType: "oxygen_request",
                                  linkedEntityId: o.request_id,
                                })
                              }
                            >
                              Message Hospital
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {subTab === "transfers" && (
        <section className="card">
          <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
            <strong>Oxygen Transfer Tracking & History ({filteredTransfers.length})</strong>
            <div className="d-flex gap-2">
              <input
                type="search"
                className="form-control form-control-sm"
                placeholder="Search hospital / capacity..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
              />
              <select
                className="form-select form-select-sm"
                style={{ width: "160px" }}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="ALL">All Statuses</option>
                <option value="APPROVED">APPROVED</option>
                <option value="DISPATCHED">DISPATCHED</option>
                <option value="RECEIVED">RECEIVED</option>
                <option value="COMPLETED">COMPLETED</option>
                <option value="DISPUTED">DISPUTED</option>
              </select>
            </div>
          </div>
          <div className="table-responsive">
            <table className="table table-sm mb-0">
              <thead>
                <tr>
                  <th>Transfer</th>
                  <th>Cylinder</th>
                  <th>Route</th>
                  <th>Acc / Disp / Rcv</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {filteredTransfers.length === 0 ? (
                  <tr>
                    <td colSpan="6" className="text-center text-muted small">
                      No oxygen transfers recorded yet.
                    </td>
                  </tr>
                ) : (
                  filteredTransfers.map((t) => (
                    <tr key={t.id}>
                      <td>
                        <strong>#{t.id}</strong>{" "}
                        <span className="small text-muted">(Req #{t.request_id})</span>
                      </td>
                      <td className="small">
                        {t.cylinder_capacity} ({t.fill_requirement})
                      </td>
                      <td className="small">
                        {t.supplying_hospital_name} → {t.requesting_hospital_name}
                      </td>
                      <td className="small">
                        {t.accepted_quantity} / {t.dispatched_quantity} / {t.received_quantity}
                        {t.damaged_quantity + t.missing_quantity > 0 && (
                          <span className="text-danger ms-1">
                            (D:{t.damaged_quantity} M:{t.missing_quantity})
                          </span>
                        )}
                      </td>
                      <td>
                        <span className={`badge ${statusBadgeClass(t.status)}`}>{t.status}</span>
                      </td>
                      <td className="d-flex gap-1">
                        <button
                          type="button"
                          className="btn btn-sm btn-outline-primary py-0"
                          onClick={() => setActiveTransferId(t.id)}
                        >
                          Timeline / Actions
                        </button>
                        {onOpenConversation && (
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-success py-0"
                            onClick={() =>
                              onOpenConversation({
                                recipientOrgId:
                                  t.supplying_hospital_id === organization?.id
                                    ? t.requesting_hospital_id
                                    : t.supplying_hospital_id,
                                linkedEntityType: "oxygen_request",
                                linkedEntityId: t.request_id,
                              })
                            }
                          >
                            Message Hospital
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {activeTransfer && (
        <OxygenTransferModal
          transfer={activeTransfer}
          request={activeTransferRequest}
          currentOrg={organization}
          onClose={() => setActiveTransferId(null)}
          onUpdated={loadAll}
        />
      )}
    </div>
  );
}

export default OxygenExchangePanel;
