import { useCallback, useEffect, useMemo, useState } from "react";
import {
  acceptAllocationV2,
  acceptCounterAllocationV2,
  cancelAllocationV2,
  counterAllocationV2,
  createMedicineRequirement,
  getInventory,
  getMyAllocationsV2,
  getMyRequirementsV2,
  getOpenRequirementsV2,
  getStockMovementsV2,
  getTransfersV2,
  rejectAllocationV2,
  submitOfferForRequestV2,
} from "../services/api";
import ActionConfirmationCard from "./ActionConfirmationCard";
import RequestThread from "./RequestThread";
import TransferTimelineModal from "./TransferTimelineModal";

function statusBadgeClass(status) {
  const s = (status || "").toUpperCase();
  if (s === "COMPLETED") return "bg-success";
  if (["DISPUTED", "REJECTED", "CANCELLED"].includes(s)) return "bg-danger";
  if (["APPROVED", "FULLY_ALLOCATED", "DISPATCHED", "IN_TRANSIT", "RECEIVED"].includes(s)) return "bg-primary";
  if (["PARTIALLY_ALLOCATED", "COUNTERED"].includes(s)) return "bg-warning text-dark";
  return "bg-info text-dark";
}

function RedistributionV2Panel({ organization, onOpenConversation }) {
  const [tab, setTab] = useState("open");
  const [openReqs, setOpenReqs] = useState([]);
  const [myReqs, setMyReqs] = useState([]);
  const [allocations, setAllocations] = useState([]);
  const [transfers, setTransfers] = useState([]);
  const [movements, setMovements] = useState([]);
  const [ownBatches, setOwnBatches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmation, setConfirmation] = useState(null);
  const [activeThreadId, setActiveThreadId] = useState(null);
  const [trackedTransferId, setTrackedTransferId] = useState(null);
  const [historySearch, setHistorySearch] = useState("");
  const [historyStatus, setHistoryStatus] = useState("ALL");

  const [reqForm, setReqForm] = useState({
    medicine_name: "",
    composition: "",
    strength: "",
    dosage_form: "",
    packaging: "",
    requested_quantity: "",
    required_by_date: "",
    urgency: "NORMAL",
    notes: "",
  });

  const [offerDraft, setOfferDraft] = useState({});
  const [counterDraft, setCounterDraft] = useState({});

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [o, m, a, t, mv, inv] = await Promise.all([
        getOpenRequirementsV2(),
        getMyRequirementsV2(),
        getMyAllocationsV2(),
        getTransfersV2(),
        getStockMovementsV2(),
        getInventory(),
      ]);
      setOpenReqs(o.requests || []);
      setMyReqs(m.requests || []);
      setAllocations(a.allocations || []);
      setTransfers(t.transfers || []);
      setMovements(mv.movements || []);
      setOwnBatches(inv || []);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      getOpenRequirementsV2(),
      getMyRequirementsV2(),
      getMyAllocationsV2(),
      getTransfersV2(),
      getStockMovementsV2(),
      getInventory(),
    ])
      .then(([o, m, a, t, mv, inv]) => {
        if (!active) return;
        setOpenReqs(o.requests || []);
        setMyReqs(m.requests || []);
        setAllocations(a.allocations || []);
        setTransfers(t.transfers || []);
        setMovements(mv.movements || []);
        setOwnBatches(inv || []);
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
  }, []);

  const trackedTransfer = useMemo(
    () => transfers.find((t) => t.id === trackedTransferId) || null,
    [transfers, trackedTransferId]
  );
  const trackedRequest = useMemo(() => {
    if (!trackedTransfer) return null;
    return (
      myReqs.find((r) => r.id === trackedTransfer.request_id) ||
      openReqs.find((r) => r.id === trackedTransfer.request_id) ||
      null
    );
  }, [trackedTransfer, myReqs, openReqs]);

  const handleCreateReq = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await createMedicineRequirement({
        medicine_name: reqForm.medicine_name.trim(),
        composition: reqForm.composition.trim() || null,
        strength: reqForm.strength.trim() || null,
        dosage_form: reqForm.dosage_form.trim() || null,
        packaging: reqForm.packaging.trim() || null,
        requested_quantity: Number(reqForm.requested_quantity),
        required_by_date: reqForm.required_by_date || null,
        urgency: reqForm.urgency,
        notes: reqForm.notes.trim() || null,
      });
      setConfirmation({
        title: `Medicine Request #${res.id} Published`,
        subtitle: "Verified pharmacies can now view this requirement and submit full or partial offers.",
        details: [
          { label: "Request ID", value: `#${res.id}` },
          { label: "Medicine", value: [res.medicine_name, res.strength, res.dosage_form].filter(Boolean).join(" · ") },
          { label: "Quantity", value: `${res.requested_quantity} units` },
          { label: "Status", value: res.status },
          { label: "Offers Received", value: `${res.pending_offers_count || 0}` },
          { label: "Remaining", value: `${res.remaining_quantity} units` },
        ],
        primaryActionLabel: "View My Requests",
        onPrimaryAction: () => {
          setTab("mine");
          setConfirmation(null);
        },
        secondaryActionLabel: "Open Communication",
        onSecondaryAction: () => setActiveThreadId(res.id),
      });
      setReqForm({
        medicine_name: "",
        composition: "",
        strength: "",
        dosage_form: "",
        packaging: "",
        requested_quantity: "",
        required_by_date: "",
        urgency: "NORMAL",
        notes: "",
      });
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleOffer = async (req) => {
    const draft = offerDraft[req.id] || {};
    if (busy || !draft.batch_id || !draft.qty) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await submitOfferForRequestV2(req.id, {
        batch_id: Number(draft.batch_id),
        offered_quantity: Number(draft.qty),
        notes: draft.notes || null,
      });
      setConfirmation({
        title: `Offer Submitted for Request #${req.id}`,
        subtitle: "Stock is NOT reserved until the requesting pharmacy accepts your offer.",
        details: [
          { label: "Allocation ID", value: `#${res.allocation_id}` },
          { label: "Medicine", value: req.medicine_name },
          { label: "Offered Qty", value: `${res.allocated_quantity} units` },
          { label: "Status", value: res.status },
          { label: "Req Remaining", value: `${res.remaining_quantity} units` },
        ],
        primaryActionLabel: "View Offers & Allocations",
        onPrimaryAction: () => {
          setTab("allocations");
          setConfirmation(null);
        },
      });
      setOfferDraft((prev) => ({ ...prev, [req.id]: {} }));
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleAccept = async (alloc) => {
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await acceptAllocationV2(alloc.id);
      setConfirmation({
        title: `Offer Accepted — Transfer #${res.transfer_id} Created`,
        subtitle: "Medicine is now atomically reserved on the supplier's batch. Next step: awaiting dispatch by supplier.",
        details: [
          { label: "Transfer ID", value: `#${res.transfer_id}` },
          { label: "Supplier", value: alloc.offering_organization_name },
          { label: "Allocated Qty", value: `${res.allocated_quantity} units` },
          { label: "Remaining Need", value: `${res.remaining_quantity} units` },
          { label: "Next Step", value: "Awaiting Dispatch" },
        ],
        primaryActionLabel: "Track Transfer Timeline",
        onPrimaryAction: () => {
          setTrackedTransferId(res.transfer_id);
          setTab("transfers");
        },
        secondaryActionLabel: "View All Transfers",
        onSecondaryAction: () => {
          setTab("transfers");
          setConfirmation(null);
        },
      });
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (fn, title) => {
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      await fn();
      setConfirmation({ title, subtitle: "Updated successfully from backend.", details: [] });
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const matchSearch = (fields) =>
    !historySearch.trim() ||
    fields.filter(Boolean).join(" ").toLowerCase().includes(historySearch.trim().toLowerCase());

  const filteredMyReqs = myReqs.filter(
    (r) =>
      (historyStatus === "ALL" || (r.status || "").toUpperCase() === historyStatus) &&
      matchSearch([`#${r.id}`, r.medicine_name, r.strength, r.status])
  );
  const filteredAllocs = allocations.filter(
    (a) =>
      (historyStatus === "ALL" || (a.status || "").toUpperCase() === historyStatus) &&
      matchSearch([`#${a.id}`, `#${a.request_id}`, a.medicine_name, a.batch_number, a.offering_organization_name, a.requesting_organization_name])
  );
  const filteredTransfers = transfers.filter(
    (t) =>
      (historyStatus === "ALL" || (t.status || "").toUpperCase() === historyStatus) &&
      matchSearch([`#${t.id}`, `#${t.request_id}`, t.medicine_name, t.batch_number, t.sender_name, t.recipient_name])
  );

  return (
    <section className="card mb-4">
      <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
        <div>
          <h4 className="mb-0 fw-bold">Pharmacy Redistribution &amp; Live Transfer Tracking</h4>
          <small className="text-muted">
            Multi-supplier partial fulfilment with atomic reservations, real backend event timelines, and verified receipt confirmation.
          </small>
        </div>
        <button type="button" className="btn btn-sm btn-outline-success" onClick={refresh} disabled={loading}>
          {loading ? "Refreshing..." : "Refresh"}
        </button>
      </div>

      <div className="card-body">
        {error && <div className="alert alert-danger py-2 small">{error}</div>}
        {confirmation && (
          <ActionConfirmationCard
            {...confirmation}
            onDismiss={() => setConfirmation(null)}
          />
        )}

        <ul className="nav nav-tabs mb-3">
          {[
            ["open", `Open Requests (${openReqs.length})`],
            ["mine", `My Requests (${myReqs.length})`],
            ["new", "+ Publish Requirement"],
            ["allocations", `Offers & Allocations (${allocations.length})`],
            ["transfers", `Transfers & Tracking (${transfers.length})`],
            ["ledger", `Stock Movements (${movements.length})`],
          ].map(([key, label]) => (
            <li className="nav-item" key={key}>
              <button
                type="button"
                className={`nav-link ${tab === key ? "active" : ""}`}
                onClick={() => {
                  setTab(key);
                  setHistoryStatus("ALL");
                }}
              >
                {label}
              </button>
            </li>
          ))}
        </ul>

        {["mine", "allocations", "transfers"].includes(tab) && (
          <div className="d-flex flex-wrap gap-2 mb-3">
            <input
              type="search"
              className="form-control form-control-sm"
              style={{ maxWidth: "280px" }}
              placeholder="Search ID, medicine, batch, or pharmacy..."
              value={historySearch}
              onChange={(e) => setHistorySearch(e.target.value)}
            />
            <select
              className="form-select form-select-sm"
              style={{ maxWidth: "200px" }}
              value={historyStatus}
              onChange={(e) => setHistoryStatus(e.target.value)}
            >
              <option value="ALL">All statuses</option>
              <option value="OPEN">OPEN</option>
              <option value="PARTIALLY_ALLOCATED">PARTIALLY_ALLOCATED</option>
              <option value="FULLY_ALLOCATED">FULLY_ALLOCATED</option>
              <option value="AWAITING_APPROVAL">AWAITING_APPROVAL</option>
              <option value="APPROVED">APPROVED</option>
              <option value="DISPATCHED">DISPATCHED</option>
              <option value="RECEIVED">RECEIVED</option>
              <option value="COMPLETED">COMPLETED</option>
              <option value="DISPUTED">DISPUTED</option>
              <option value="REJECTED">REJECTED</option>
              <option value="CANCELLED">CANCELLED</option>
            </select>
          </div>
        )}

        {tab === "new" && (
          <form onSubmit={handleCreateReq} className="row g-3">
            <div className="col-md-4">
              <label className="form-label small fw-semibold">Medicine Name *</label>
              <input className="form-control form-control-sm" required value={reqForm.medicine_name} onChange={(e) => setReqForm((p) => ({ ...p, medicine_name: e.target.value }))} placeholder="e.g. Paracetamol" />
            </div>
            <div className="col-md-4">
              <label className="form-label small fw-semibold">Composition</label>
              <input className="form-control form-control-sm" value={reqForm.composition} onChange={(e) => setReqForm((p) => ({ ...p, composition: e.target.value }))} placeholder="e.g. Paracetamol IP" />
            </div>
            <div className="col-md-2">
              <label className="form-label small fw-semibold">Strength</label>
              <input className="form-control form-control-sm" value={reqForm.strength} onChange={(e) => setReqForm((p) => ({ ...p, strength: e.target.value }))} placeholder="500mg" />
            </div>
            <div className="col-md-2">
              <label className="form-label small fw-semibold">Dosage Form</label>
              <input className="form-control form-control-sm" value={reqForm.dosage_form} onChange={(e) => setReqForm((p) => ({ ...p, dosage_form: e.target.value }))} placeholder="Tablet" />
            </div>
            <div className="col-md-3">
              <label className="form-label small fw-semibold">Packaging</label>
              <input className="form-control form-control-sm" value={reqForm.packaging} onChange={(e) => setReqForm((p) => ({ ...p, packaging: e.target.value }))} placeholder="Strip of 10" />
            </div>
            <div className="col-md-2">
              <label className="form-label small fw-semibold">Quantity *</label>
              <input type="number" min="1" required className="form-control form-control-sm" value={reqForm.requested_quantity} onChange={(e) => setReqForm((p) => ({ ...p, requested_quantity: e.target.value }))} />
            </div>
            <div className="col-md-2">
              <label className="form-label small fw-semibold">Required By</label>
              <input type="date" className="form-control form-control-sm" value={reqForm.required_by_date} onChange={(e) => setReqForm((p) => ({ ...p, required_by_date: e.target.value }))} />
            </div>
            <div className="col-md-2">
              <label className="form-label small fw-semibold">Urgency</label>
              <select className="form-select form-select-sm" value={reqForm.urgency} onChange={(e) => setReqForm((p) => ({ ...p, urgency: e.target.value }))}>
                <option value="LOW">LOW</option>
                <option value="NORMAL">NORMAL</option>
                <option value="HIGH">HIGH</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </div>
            <div className="col-md-3">
              <label className="form-label small fw-semibold">Notes</label>
              <input className="form-control form-control-sm" value={reqForm.notes} onChange={(e) => setReqForm((p) => ({ ...p, notes: e.target.value }))} placeholder="Delivery instructions" />
            </div>
            <div className="col-12">
              <button type="submit" className="btn btn-sm btn-success" disabled={busy || !organization?.is_verified}>
                {busy ? "Publishing..." : "Publish Requirement"}
              </button>
              {!organization?.is_verified && (
                <span className="small text-warning ms-2">Administrator verification required before publishing.</span>
              )}
            </div>
          </form>
        )}

        {tab === "open" && (
          <div className="table-responsive">
            <table className="table table-sm align-middle">
              <thead>
                <tr>
                  <th>Req</th>
                  <th>Medicine &amp; Match</th>
                  <th>Requesting Pharmacy</th>
                  <th>Progress (Req / Alloc / Rem)</th>
                  <th>Urgency</th>
                  <th>Offer Full or Partial Quantity</th>
                </tr>
              </thead>
              <tbody>
                {openReqs.length === 0 ? (
                  <tr><td colSpan="6" className="text-center text-muted py-4">No open partner requirements right now.</td></tr>
                ) : (
                  openReqs.map((r) => {
                    const draft = offerDraft[r.id] || {};
                    const today = new Date().toISOString().slice(0, 10);
                    const matching = ownBatches.filter(
                      (b) =>
                        b.expiry_date >= today &&
                        b.quantity - (b.reserved_quantity || 0) > 0 &&
                        b.medicine_name.toLowerCase().trim() === (r.medicine_name || "").toLowerCase().trim()
                    );
                    const maxAvail = matching.reduce((s, b) => s + (b.quantity - (b.reserved_quantity || 0)), 0);
                    const matchType = matching.length === 0 ? "none" : maxAvail >= r.remaining_quantity ? "exact" : "partial";
                    return (
                      <tr key={r.id}>
                        <td className="fw-semibold">#{r.id}</td>
                        <td>
                          <strong>{r.medicine_name}</strong>{" "}
                          <span className={`mc-match-pill ${matchType}`}>
                            {matchType === "exact" ? "EXACT MATCH" : matchType === "partial" ? "PARTIAL MATCH" : "NO STOCK"}
                          </span>
                          <div className="small text-muted">
                            {[r.composition, r.strength, r.dosage_form, r.packaging].filter(Boolean).join(" · ") || "Standard spec"}
                          </div>
                        </td>
                        <td>
                          {r.requesting_organization_name}
                          <div className="small text-muted">{r.city || r.location}</div>
                        </td>
                        <td>
                          <div className="small mb-1">
                            Req <strong>{r.requested_quantity}</strong> · Alloc {r.allocated_quantity} · Rem <strong>{r.remaining_quantity}</strong>
                          </div>
                          <div className="progress" style={{ height: "6px", maxWidth: "170px" }}>
                            <div
                              className="progress-bar bg-success"
                              style={{ width: `${Math.min(100, Math.round((r.allocated_quantity / r.requested_quantity) * 100))}%` }}
                            />
                          </div>
                        </td>
                        <td><span className={`badge ${r.urgency === "CRITICAL" ? "bg-danger" : "bg-light text-dark border"}`}>{r.urgency}</span></td>
                        <td>
                          <div className="d-flex gap-1 align-items-center">
                            <select
                              className="form-select form-select-sm"
                              style={{ maxWidth: "165px" }}
                              value={draft.batch_id || ""}
                              onChange={(e) => setOfferDraft((p) => ({ ...p, [r.id]: { ...draft, batch_id: e.target.value } }))}
                            >
                              <option value="">Select matching batch</option>
                              {matching.map((b) => (
                                <option key={b.id} value={b.id}>
                                  {b.batch_number} ({b.quantity - (b.reserved_quantity || 0)} avail · exp {b.expiry_date})
                                </option>
                              ))}
                            </select>
                            <input
                              type="number"
                              min="1"
                              max={r.remaining_quantity}
                              placeholder="Qty"
                              className="form-control form-control-sm"
                              style={{ width: "70px" }}
                              value={draft.qty || ""}
                              onChange={(e) => setOfferDraft((p) => ({ ...p, [r.id]: { ...draft, qty: e.target.value } }))}
                            />
                            <button
                              type="button"
                              className="btn btn-sm btn-primary"
                              disabled={busy || !draft.batch_id || !draft.qty}
                              onClick={() => handleOffer(r)}
                            >
                              Offer
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}

        {tab === "mine" && (
          <div className="table-responsive">
            <table className="table table-sm align-middle">
              <thead>
                <tr>
                  <th>Req</th>
                  <th>Medicine &amp; Specs</th>
                  <th>Fulfilment Progress</th>
                  <th>Pending Offers</th>
                  <th>Remaining</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredMyReqs.length === 0 ? (
                  <tr><td colSpan="7" className="text-center text-muted py-4">No matching requirements found.</td></tr>
                ) : (
                  filteredMyReqs.map((r) => {
                    const rcvPct = Math.min(100, Math.round(((r.received_quantity || 0) / r.requested_quantity) * 100));
                    const allocPct = Math.min(100, Math.round(((r.allocated_quantity || 0) / r.requested_quantity) * 100));
                    const linkedTransfer = transfers.find((t) => t.request_id === r.id);
                    return (
                      <tr key={r.id}>
                        <td className="fw-semibold">#{r.id}</td>
                        <td>
                          <strong>{r.medicine_name}</strong>
                          <div className="small text-muted">{[r.strength, r.dosage_form, r.packaging].filter(Boolean).join(" · ")}</div>
                        </td>
                        <td style={{ minWidth: "200px" }}>
                          <div className="small mb-1">
                            Req {r.requested_quantity} · Alloc {r.allocated_quantity} · Disp {r.dispatched_quantity} · Rcv {r.received_quantity}
                          </div>
                          <div className="progress" style={{ height: "7px" }}>
                            <div className="progress-bar bg-success" style={{ width: `${rcvPct}%` }} />
                            <div className="progress-bar bg-info" style={{ width: `${Math.max(0, allocPct - rcvPct)}%` }} />
                          </div>
                        </td>
                        <td>{r.pending_offers_count || 0}</td>
                        <td><strong>{r.remaining_quantity}</strong></td>
                        <td><span className={`badge ${statusBadgeClass(r.status)}`}>{r.status}</span></td>
                        <td>
                          <div className="d-flex gap-1">
                            {linkedTransfer && (
                              <button type="button" className="btn btn-sm btn-success" onClick={() => setTrackedTransferId(linkedTransfer.id)}>
                                Track
                              </button>
                            )}
                            <button type="button" className="btn btn-sm btn-outline-primary" onClick={() => setActiveThreadId(r.id)}>
                              Thread
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}

        {tab === "allocations" && (
          <div className="table-responsive">
            <table className="table table-sm align-middle">
              <thead>
                <tr>
                  <th>Alloc</th>
                  <th>Req</th>
                  <th>Medicine / Batch</th>
                  <th>Supplier → Requester</th>
                  <th>Qty</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredAllocs.length === 0 ? (
                  <tr><td colSpan="7" className="text-center text-muted py-4">No offers or allocations match your filters.</td></tr>
                ) : (
                  filteredAllocs.map((a) => {
                    const isRequester = a.requesting_organization_id === organization?.id;
                    const isSender = a.offering_organization_id === organization?.id;
                    const cd = counterDraft[a.id] || {};
                    return (
                      <tr key={a.id}>
                        <td>#{a.id}</td>
                        <td>#{a.request_id}</td>
                        <td>
                          <strong>{a.medicine_name}</strong>
                          <div className="small text-muted">Batch {a.batch_number} · Exp {a.expiry_date || "—"}</div>
                        </td>
                        <td className="small">{a.offering_organization_name} → {a.requesting_organization_name}</td>
                        <td>
                          <strong>{a.allocated_quantity}</strong>
                          {a.counter_quantity && <div className="small text-warning">Counter: {a.counter_quantity}</div>}
                        </td>
                        <td>
                          <span className={`badge ${statusBadgeClass(a.status)}`}>{a.status}</span>
                          {a.stock_reserved && !a.stock_deducted && <div className="small text-success fw-semibold">Reserved</div>}
                        </td>
                        <td>
                          <div className="d-flex flex-wrap gap-1 align-items-center">
                            {isRequester && ["AWAITING_APPROVAL", "COUNTERED"].includes(a.status) && (
                              <>
                                <button type="button" className="btn btn-sm btn-success" disabled={busy} onClick={() => handleAccept(a)}>Accept</button>
                                <button type="button" className="btn btn-sm btn-outline-danger" disabled={busy} onClick={() => runAction(() => rejectAllocationV2(a.id), `Offer #${a.id} declined`)}>Decline</button>
                                <input type="number" min="1" placeholder="Ctr" className="form-control form-control-sm" style={{ width: "60px" }} value={cd.qty || ""} onChange={(e) => setCounterDraft((p) => ({ ...p, [a.id]: { ...cd, qty: e.target.value } }))} />
                                <button type="button" className="btn btn-sm btn-outline-warning" disabled={busy || !cd.qty} onClick={() => runAction(() => counterAllocationV2(a.id, { counter_quantity: Number(cd.qty) }), `Counter-offer sent for #${a.id}`)}>Counter</button>
                              </>
                            )}
                            {isSender && a.status === "COUNTERED" && (
                              <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => runAction(() => acceptCounterAllocationV2(a.id), `Counter quantity accepted on #${a.id}`)}>Accept Counter</button>
                            )}
                            {["AWAITING_APPROVAL", "COUNTERED", "APPROVED"].includes(a.status) && (
                              <button type="button" className="btn btn-sm btn-outline-secondary" disabled={busy} onClick={() => runAction(() => cancelAllocationV2(a.id), `Allocation #${a.id} cancelled and reservation released`)}>Cancel</button>
                            )}
                            {a.transfer_id && (
                              <button type="button" className="btn btn-sm btn-primary" onClick={() => setTrackedTransferId(a.transfer_id)}>
                                Track #{a.transfer_id}
                              </button>
                            )}
                            <button type="button" className="btn btn-sm btn-outline-info" onClick={() => setActiveThreadId(a.request_id)}>Chat</button>
                            {onOpenConversation && (
                              <button
                                type="button"
                                className="btn btn-sm btn-outline-success"
                                onClick={() =>
                                  onOpenConversation({
                                    recipientOrgId: isRequester
                                      ? a.offering_organization_id
                                      : a.requesting_organization_id,
                                    linkedEntityType: "request",
                                    linkedEntityId: a.request_id,
                                  })
                                }
                              >
                                Message Org
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}

        {tab === "transfers" && (
          <div className="table-responsive">
            <table className="table table-sm align-middle">
              <thead>
                <tr>
                  <th>Transfer</th>
                  <th>Req / Medicine</th>
                  <th>Supplier → Recipient</th>
                  <th>Accepted / Dispatched / Received</th>
                  <th>Status</th>
                  <th>Tracking &amp; Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredTransfers.length === 0 ? (
                  <tr><td colSpan="6" className="text-center text-muted py-4">No transfers match your filters.</td></tr>
                ) : (
                  filteredTransfers.map((t) => (
                    <tr key={t.id}>
                      <td className="fw-semibold">#{t.id}</td>
                      <td>
                        <strong>{t.medicine_name}</strong>
                        <div className="small text-muted">Req #{t.request_id} · Batch {t.batch_number}</div>
                      </td>
                      <td className="small">{t.sender_name} → {t.recipient_name}</td>
                      <td className="small">
                        <strong>{t.allocated_quantity}</strong> / {t.dispatched_quantity} / <strong style={{ color: "#0f766e" }}>{t.received_quantity}</strong>
                        {(t.damaged_quantity > 0 || t.missing_quantity > 0) && (
                          <div className="text-danger">Dmg: {t.damaged_quantity}, Miss: {t.missing_quantity}</div>
                        )}
                      </td>
                      <td><span className={`badge ${statusBadgeClass(t.status)}`}>{t.status}</span></td>
                      <td>
                        <div className="d-flex gap-1 flex-wrap">
                          <button type="button" className="btn btn-sm btn-success" onClick={() => setTrackedTransferId(t.id)}>
                            Open Live Tracking
                          </button>
                          {onOpenConversation && (
                            <button
                              type="button"
                              className="btn btn-sm btn-outline-success"
                              onClick={() =>
                                onOpenConversation({
                                  recipientOrgId:
                                    t.sender_organization_id === organization?.id
                                      ? t.recipient_organization_id
                                      : t.sender_organization_id,
                                  linkedEntityType: "request",
                                  linkedEntityId: t.request_id,
                                })
                              }
                            >
                              Message Org
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}

        {tab === "ledger" && (
          <div className="table-responsive">
            <table className="table table-sm">
              <thead>
                <tr><th>Time</th><th>Type</th><th>Batch</th><th>Qty Delta</th><th>Reserved Delta</th><th>Notes</th></tr>
              </thead>
              <tbody>
                {movements.length === 0 ? (
                  <tr><td colSpan="6" className="text-center text-muted py-4">No stock movements recorded yet.</td></tr>
                ) : (
                  movements.map((mv) => (
                    <tr key={mv.id}>
                      <td className="small">{mv.created_at ? new Date(mv.created_at).toLocaleString() : "—"}</td>
                      <td><code>{mv.movement_type}</code></td>
                      <td>#{mv.batch_id}</td>
                      <td className={mv.quantity_delta < 0 ? "text-danger fw-semibold" : mv.quantity_delta > 0 ? "text-success fw-semibold" : ""}>
                        {mv.quantity_delta >= 0 ? `+${mv.quantity_delta}` : mv.quantity_delta}
                      </td>
                      <td>{mv.reserved_delta >= 0 ? `+${mv.reserved_delta}` : mv.reserved_delta}</td>
                      <td className="small">{mv.notes}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}

        {activeThreadId && (
          <RequestThread
            requestId={activeThreadId}
            currentOrgId={organization?.id}
            onClose={() => setActiveThreadId(null)}
          />
        )}

        {trackedTransfer && (
          <TransferTimelineModal
            transfer={trackedTransfer}
            request={trackedRequest}
            currentOrg={organization}
            onClose={() => setTrackedTransferId(null)}
            onUpdated={refresh}
          />
        )}
      </div>
    </section>
  );
}

export default RedistributionV2Panel;
