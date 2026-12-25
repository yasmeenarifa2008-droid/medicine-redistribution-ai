import { useCallback, useEffect, useState } from "react";
import {
  acceptAllocationV2,
  acceptCounterAllocationV2,
  cancelAllocationV2,
  confirmTransferReceiptV2,
  counterAllocationV2,
  createMedicineRequirement,
  dispatchTransferV2,
  getInventory,
  getMyAllocationsV2,
  getMyRequirementsV2,
  getOpenRequirementsV2,
  getStockMovementsV2,
  getTransfersV2,
  rejectAllocationV2,
  submitOfferForRequestV2,
} from "../services/api";
import RequestThread from "./RequestThread";

function RedistributionV2Panel({ organization }) {
  const [tab, setTab] = useState("open");
  const [openReqs, setOpenReqs] = useState([]);
  const [myReqs, setMyReqs] = useState([]);
  const [allocations, setAllocations] = useState([]);
  const [transfers, setTransfers] = useState([]);
  const [movements, setMovements] = useState([]);
  const [ownBatches, setOwnBatches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [activeThreadId, setActiveThreadId] = useState(null);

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
  const [dispatchDraft, setDispatchDraft] = useState({});
  const [receiptDraft, setReceiptDraft] = useState({});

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

  const handleCreateReq = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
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
      setNotice(`Published requirement #${res.id} for ${res.requested_quantity} units of ${res.medicine_name}.`);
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
      setTab("mine");
      await refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleOffer = async (reqId) => {
    const draft = offerDraft[reqId] || {};
    setError("");
    setNotice("");
    try {
      const res = await submitOfferForRequestV2(reqId, {
        batch_id: Number(draft.batch_id),
        offered_quantity: Number(draft.qty),
        notes: draft.notes || null,
      });
      setNotice(res.message);
      setOfferDraft((prev) => ({ ...prev, [reqId]: {} }));
      await refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const runAction = async (fn, successMsg) => {
    setError("");
    setNotice("");
    try {
      const res = await fn();
      setNotice(res?.message || successMsg);
      await refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleCounter = async (allocId) => {
    const draft = counterDraft[allocId] || {};
    await runAction(
      () => counterAllocationV2(allocId, { counter_quantity: Number(draft.qty), notes: draft.notes || null }),
      `Counter-offer submitted for allocation #${allocId}.`
    );
  };

  const handleDispatch = async (transferId) => {
    const draft = dispatchDraft[transferId] || {};
    await runAction(
      () =>
        dispatchTransferV2(transferId, {
          dispatched_quantity: Number(draft.qty),
          carrier_info: draft.carrier || null,
          tracking_reference: draft.ref || null,
        }),
      `Transfer #${transferId} dispatched.`
    );
  };

  const handleReceipt = async (transferId) => {
    const draft = receiptDraft[transferId] || {};
    await runAction(
      () =>
        confirmTransferReceiptV2(transferId, {
          received_quantity: Number(draft.received || 0),
          damaged_quantity: Number(draft.damaged || 0),
          missing_quantity: Number(draft.missing || 0),
          discrepancy_notes: draft.notes || null,
        }),
      `Receipt confirmed for transfer #${transferId}.`
    );
  };

  return (
    <section className="card mb-4 shadow-sm">
      <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
        <div>
          <h4 className="mb-0">Multi-Pharmacy Partial Fulfilment &amp; Transfers</h4>
          <small className="text-muted">
            Verified organizations publish requirements, submit partial offers, reserve atomically, track dispatch, and confirm actual receipt.
          </small>
        </div>
        <button type="button" className="btn btn-sm btn-outline-success" onClick={refresh} disabled={loading}>
          Refresh
        </button>
      </div>

      <div className="card-body">
        {error && <div className="alert alert-danger py-2">{error}</div>}
        {notice && <div className="alert alert-success py-2">{notice}</div>}

        <ul className="nav nav-tabs mb-3">
          {[
            ["open", `Open Requests (${openReqs.length})`],
            ["mine", `My Requests (${myReqs.length})`],
            ["new", "+ Publish Requirement"],
            ["allocations", `Offers & Allocations (${allocations.length})`],
            ["transfers", `Dispatch & Receipt (${transfers.length})`],
            ["ledger", `Stock Movements (${movements.length})`],
          ].map(([key, label]) => (
            <li className="nav-item" key={key}>
              <button
                type="button"
                className={`nav-link ${tab === key ? "active" : ""}`}
                onClick={() => setTab(key)}
              >
                {label}
              </button>
            </li>
          ))}
        </ul>

        {tab === "new" && (
          <form onSubmit={handleCreateReq} className="row g-2">
            <div className="col-md-4">
              <label className="form-label small">Medicine name *</label>
              <input className="form-control form-control-sm" required value={reqForm.medicine_name} onChange={(e) => setReqForm((p) => ({ ...p, medicine_name: e.target.value }))} placeholder="e.g. Paracetamol" />
            </div>
            <div className="col-md-4">
              <label className="form-label small">Composition</label>
              <input className="form-control form-control-sm" value={reqForm.composition} onChange={(e) => setReqForm((p) => ({ ...p, composition: e.target.value }))} placeholder="e.g. Paracetamol IP" />
            </div>
            <div className="col-md-2">
              <label className="form-label small">Strength</label>
              <input className="form-control form-control-sm" value={reqForm.strength} onChange={(e) => setReqForm((p) => ({ ...p, strength: e.target.value }))} placeholder="500mg" />
            </div>
            <div className="col-md-2">
              <label className="form-label small">Dosage Form</label>
              <input className="form-control form-control-sm" value={reqForm.dosage_form} onChange={(e) => setReqForm((p) => ({ ...p, dosage_form: e.target.value }))} placeholder="Tablet" />
            </div>
            <div className="col-md-3">
              <label className="form-label small">Packaging</label>
              <input className="form-control form-control-sm" value={reqForm.packaging} onChange={(e) => setReqForm((p) => ({ ...p, packaging: e.target.value }))} placeholder="Strip of 10" />
            </div>
            <div className="col-md-2">
              <label className="form-label small">Quantity *</label>
              <input type="number" min="1" required className="form-control form-control-sm" value={reqForm.requested_quantity} onChange={(e) => setReqForm((p) => ({ ...p, requested_quantity: e.target.value }))} />
            </div>
            <div className="col-md-2">
              <label className="form-label small">Required by</label>
              <input type="date" className="form-control form-control-sm" value={reqForm.required_by_date} onChange={(e) => setReqForm((p) => ({ ...p, required_by_date: e.target.value }))} />
            </div>
            <div className="col-md-2">
              <label className="form-label small">Urgency</label>
              <select className="form-select form-select-sm" value={reqForm.urgency} onChange={(e) => setReqForm((p) => ({ ...p, urgency: e.target.value }))}>
                <option value="LOW">LOW</option>
                <option value="NORMAL">NORMAL</option>
                <option value="HIGH">HIGH</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </div>
            <div className="col-md-3">
              <label className="form-label small">Notes</label>
              <input className="form-control form-control-sm" value={reqForm.notes} onChange={(e) => setReqForm((p) => ({ ...p, notes: e.target.value }))} placeholder="Delivery instructions" />
            </div>
            <div className="col-12">
              <button type="submit" className="btn btn-sm btn-success" disabled={!organization?.is_verified}>
                Publish Requirement
              </button>
              {!organization?.is_verified && (
                <span className="small text-warning ms-2">Verification required before publishing.</span>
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
                  <th>Medicine &amp; Specs</th>
                  <th>Requester</th>
                  <th>Requested / Allocated / Remaining</th>
                  <th>Urgency</th>
                  <th>Submit Partial/Full Offer</th>
                </tr>
              </thead>
              <tbody>
                {openReqs.length === 0 ? (
                  <tr><td colSpan="6" className="text-center text-muted">No open partner requirements available.</td></tr>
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
                    return (
                      <tr key={r.id}>
                        <td>#{r.id}</td>
                        <td>
                          <strong>{r.medicine_name}</strong>
                          <div className="small text-muted">
                            {[r.composition, r.strength, r.dosage_form, r.packaging].filter(Boolean).join(" · ") || "Standard spec"}
                          </div>
                        </td>
                        <td>
                          {r.requesting_organization_name}
                          <div className="small text-muted">{r.city || r.location}</div>
                        </td>
                        <td>
                          <span className="badge bg-secondary me-1">Req: {r.requested_quantity}</span>
                          <span className="badge bg-info text-dark me-1">Alloc: {r.allocated_quantity}</span>
                          <span className="badge bg-warning text-dark">Rem: {r.remaining_quantity}</span>
                        </td>
                        <td><span className="badge bg-light text-dark border">{r.urgency}</span></td>
                        <td>
                          <div className="d-flex gap-1 align-items-center">
                            <select
                              className="form-select form-select-sm"
                              style={{ maxWidth: "160px" }}
                              value={draft.batch_id || ""}
                              onChange={(e) => setOfferDraft((p) => ({ ...p, [r.id]: { ...draft, batch_id: e.target.value } }))}
                            >
                              <option value="">Select batch</option>
                              {matching.map((b) => (
                                <option key={b.id} value={b.id}>
                                  {b.batch_number} ({b.quantity - (b.reserved_quantity || 0)} avail)
                                </option>
                              ))}
                            </select>
                            <input
                              type="number"
                              min="1"
                              max={r.remaining_quantity}
                              placeholder="Qty"
                              className="form-control form-control-sm"
                              style={{ width: "75px" }}
                              value={draft.qty || ""}
                              onChange={(e) => setOfferDraft((p) => ({ ...p, [r.id]: { ...draft, qty: e.target.value } }))}
                            />
                            <button
                              type="button"
                              className="btn btn-sm btn-primary"
                              disabled={!draft.batch_id || !draft.qty}
                              onClick={() => handleOffer(r.id)}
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
                  <th>Medicine</th>
                  <th>Requested</th>
                  <th>Allocated</th>
                  <th>Reserved</th>
                  <th>Dispatched</th>
                  <th>Received</th>
                  <th>Remaining</th>
                  <th>Status</th>
                  <th>Chat</th>
                </tr>
              </thead>
              <tbody>
                {myReqs.length === 0 ? (
                  <tr><td colSpan="10" className="text-center text-muted">No requirements published yet.</td></tr>
                ) : (
                  myReqs.map((r) => (
                    <tr key={r.id}>
                      <td>#{r.id}</td>
                      <td>
                        <strong>{r.medicine_name}</strong>
                        <div className="small text-muted">{[r.strength, r.dosage_form].filter(Boolean).join(" · ")}</div>
                      </td>
                      <td>{r.requested_quantity}</td>
                      <td>{r.allocated_quantity}</td>
                      <td>{r.reserved_quantity}</td>
                      <td>{r.dispatched_quantity}</td>
                      <td>{r.received_quantity}</td>
                      <td><strong>{r.remaining_quantity}</strong></td>
                      <td><span className="badge bg-info text-dark">{r.status}</span></td>
                      <td>
                        <button type="button" className="btn btn-sm btn-outline-primary" onClick={() => setActiveThreadId(r.id)}>
                          Messages
                        </button>
                      </td>
                    </tr>
                  ))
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
                  <th>From → To</th>
                  <th>Qty</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {allocations.length === 0 ? (
                  <tr><td colSpan="7" className="text-center text-muted">No offers or allocations yet.</td></tr>
                ) : (
                  allocations.map((a) => {
                    const isRequester = a.requesting_organization_id === organization?.id;
                    const isSender = a.offering_organization_id === organization?.id;
                    const cd = counterDraft[a.id] || {};
                    return (
                      <tr key={a.id}>
                        <td>#{a.id}</td>
                        <td>
                          <button type="button" className="btn btn-link btn-sm p-0" onClick={() => setActiveThreadId(a.request_id)}>
                            #{a.request_id}
                          </button>
                        </td>
                        <td>
                          {a.medicine_name}
                          <div className="small text-muted">Batch {a.batch_number}</div>
                        </td>
                        <td className="small">{a.offering_organization_name} → {a.requesting_organization_name}</td>
                        <td>
                          {a.allocated_quantity}
                          {a.counter_quantity && <div className="small text-warning">Counter: {a.counter_quantity}</div>}
                        </td>
                        <td>
                          <span className="badge bg-secondary">{a.status}</span>
                          {a.stock_reserved && !a.stock_deducted && <div className="small text-success">Reserved</div>}
                        </td>
                        <td>
                          <div className="d-flex flex-wrap gap-1 align-items-center">
                            {isRequester && ["AWAITING_APPROVAL", "COUNTERED"].includes(a.status) && (
                              <>
                                <button type="button" className="btn btn-sm btn-success" onClick={() => runAction(() => acceptAllocationV2(a.id), "Offer accepted and stock reserved.")}>Accept</button>
                                <button type="button" className="btn btn-sm btn-outline-danger" onClick={() => runAction(() => rejectAllocationV2(a.id), "Offer rejected.")}>Reject</button>
                                <input type="number" min="1" placeholder="Ctr" className="form-control form-control-sm" style={{ width: "60px" }} value={cd.qty || ""} onChange={(e) => setCounterDraft((p) => ({ ...p, [a.id]: { ...cd, qty: e.target.value } }))} />
                                <button type="button" className="btn btn-sm btn-outline-warning" disabled={!cd.qty} onClick={() => handleCounter(a.id)}>Counter</button>
                              </>
                            )}
                            {isSender && a.status === "COUNTERED" && (
                              <button type="button" className="btn btn-sm btn-primary" onClick={() => runAction(() => acceptCounterAllocationV2(a.id), "Counter quantity confirmed.")}>Accept Counter</button>
                            )}
                            {["AWAITING_APPROVAL", "COUNTERED", "APPROVED"].includes(a.status) && (
                              <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => runAction(() => cancelAllocationV2(a.id), "Allocation cancelled and reservation released.")}>Cancel</button>
                            )}
                            <button type="button" className="btn btn-sm btn-outline-info" onClick={() => setActiveThreadId(a.request_id)}>Chat</button>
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
                  <th>Sender → Recipient</th>
                  <th>Allocated / Dispatched / Received</th>
                  <th>Status</th>
                  <th>Dispatch / Receipt Verification</th>
                </tr>
              </thead>
              <tbody>
                {transfers.length === 0 ? (
                  <tr><td colSpan="6" className="text-center text-muted">No transfers created yet.</td></tr>
                ) : (
                  transfers.map((t) => {
                    const isSender = t.sender_organization_id === organization?.id;
                    const isRecipient = t.recipient_organization_id === organization?.id;
                    const dd = dispatchDraft[t.id] || { qty: t.allocated_quantity };
                    const rd = receiptDraft[t.id] || {
                      received: Math.max(0, t.dispatched_quantity - t.received_quantity - t.damaged_quantity - t.missing_quantity),
                      damaged: 0,
                      missing: 0,
                    };
                    return (
                      <tr key={t.id}>
                        <td>#{t.id}</td>
                        <td>
                          Req #{t.request_id} · {t.medicine_name}
                          <div className="small text-muted">Batch {t.batch_number}</div>
                        </td>
                        <td className="small">{t.sender_name} → {t.recipient_name}</td>
                        <td className="small">
                          Alloc: {t.allocated_quantity} | Disp: {t.dispatched_quantity} | Rcv: {t.received_quantity}
                          {(t.damaged_quantity > 0 || t.missing_quantity > 0) && (
                            <div className="text-danger">Dmg: {t.damaged_quantity}, Miss: {t.missing_quantity}</div>
                          )}
                        </td>
                        <td><span className="badge bg-info text-dark">{t.status}</span></td>
                        <td>
                          {isSender && t.status === "APPROVED" && (
                            <div className="d-flex flex-wrap gap-1">
                              <input type="number" min="1" max={t.allocated_quantity} className="form-control form-control-sm" style={{ width: "65px" }} value={dd.qty ?? ""} onChange={(e) => setDispatchDraft((p) => ({ ...p, [t.id]: { ...dd, qty: e.target.value } }))} />
                              <input type="text" placeholder="Carrier" className="form-control form-control-sm" style={{ width: "90px" }} value={dd.carrier || ""} onChange={(e) => setDispatchDraft((p) => ({ ...p, [t.id]: { ...dd, carrier: e.target.value } }))} />
                              <input type="text" placeholder="Tracking Ref" className="form-control form-control-sm" style={{ width: "95px" }} value={dd.ref || ""} onChange={(e) => setDispatchDraft((p) => ({ ...p, [t.id]: { ...dd, ref: e.target.value } }))} />
                              <button type="button" className="btn btn-sm btn-primary" onClick={() => handleDispatch(t.id)}>Record Dispatch</button>
                            </div>
                          )}
                          {isRecipient && ["DISPATCHED", "IN_TRANSIT", "RECEIVED"].includes(t.status) && (
                            <div className="d-flex flex-wrap gap-1">
                              <input type="number" min="0" placeholder="Rcv" title="Received qty" className="form-control form-control-sm" style={{ width: "60px" }} value={rd.received ?? 0} onChange={(e) => setReceiptDraft((p) => ({ ...p, [t.id]: { ...rd, received: e.target.value } }))} />
                              <input type="number" min="0" placeholder="Dmg" title="Damaged qty" className="form-control form-control-sm" style={{ width: "60px" }} value={rd.damaged ?? 0} onChange={(e) => setReceiptDraft((p) => ({ ...p, [t.id]: { ...rd, damaged: e.target.value } }))} />
                              <input type="number" min="0" placeholder="Miss" title="Missing qty" className="form-control form-control-sm" style={{ width: "60px" }} value={rd.missing ?? 0} onChange={(e) => setReceiptDraft((p) => ({ ...p, [t.id]: { ...rd, missing: e.target.value } }))} />
                              <button type="button" className="btn btn-sm btn-success" onClick={() => handleReceipt(t.id)}>Confirm Receipt</button>
                            </div>
                          )}
                          <button type="button" className="btn btn-sm btn-link p-0 ms-1" onClick={() => setActiveThreadId(t.request_id)}>Thread</button>
                        </td>
                      </tr>
                    );
                  })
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
                  <tr><td colSpan="6" className="text-center text-muted">No stock movements recorded yet.</td></tr>
                ) : (
                  movements.map((mv) => (
                    <tr key={mv.id}>
                      <td className="small">{mv.created_at ? new Date(mv.created_at).toLocaleString() : "—"}</td>
                      <td><code>{mv.movement_type}</code></td>
                      <td>#{mv.batch_id}</td>
                      <td>{mv.quantity_delta >= 0 ? `+${mv.quantity_delta}` : mv.quantity_delta}</td>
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
      </div>
    </section>
  );
}

export default RedistributionV2Panel;
