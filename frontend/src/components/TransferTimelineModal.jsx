import { useState } from "react";
import {
  confirmTransferReceiptV2,
  dispatchTransferV2,
} from "../services/api";
import RequestThread from "./RequestThread";

function fmtTime(value) {
  if (!value) return null;
  try {
    return new Date(value).toLocaleString();
  } catch {
    return String(value);
  }
}

function buildTimeline(transfer, request) {
  const status = (transfer?.status || "").toUpperCase();
  const isDisputed = status === "DISPUTED" || (transfer?.damaged_quantity || 0) > 0 || (transfer?.missing_quantity || 0) > 0;
  const acceptedDone = Boolean(transfer?.id);
  const dispatchedDone = Boolean(transfer?.dispatched_at) || ["DISPATCHED", "IN_TRANSIT", "RECEIVED", "COMPLETED", "DISPUTED"].includes(status);
  const receivedDone = (transfer?.received_quantity || 0) > 0 || Boolean(transfer?.received_at) || ["RECEIVED", "COMPLETED", "DISPUTED"].includes(status);
  const completedDone = status === "COMPLETED";

  const stepState = (done, isActive, disputed = false) => {
    if (disputed) return "disputed";
    if (done) return "completed";
    if (isActive) return "active";
    return "pending";
  };

  return [
    {
      title: "Request created",
      state: request?.created_at || transfer ? "completed" : "pending",
      meta: request?.created_at
        ? `${fmtTime(request.created_at)} · Requested ${request.requested_quantity} units`
        : "Recorded when requesting pharmacy submitted the requirement",
    },
    {
      title: "Supplier offer received",
      state: acceptedDone ? "completed" : "pending",
      meta: transfer?.sender_name
        ? `Offer submitted by ${transfer.sender_name}`
        : "Awaiting verified supplier offer",
    },
    {
      title: "Offer accepted",
      state: stepState(acceptedDone, !acceptedDone),
      meta: transfer?.created_at
        ? `${fmtTime(transfer.created_at)} · Accepted ${transfer.allocated_quantity} units`
        : "Awaiting requesting pharmacy approval",
    },
    {
      title: "Medicine reserved",
      state: stepState(acceptedDone, false),
      meta: acceptedDone
        ? `${transfer.allocated_quantity} units atomically reserved on supplier batch ${transfer.batch_number || ""}`
        : "Pending offer acceptance",
    },
    {
      title: "Supplier preparing dispatch",
      state: stepState(dispatchedDone, acceptedDone && !dispatchedDone),
      meta: dispatchedDone
        ? "Prepared for handover"
        : acceptedDone
          ? "Awaiting supplying pharmacy to record dispatch"
          : "Not started",
    },
    {
      title: "Dispatched by supplying pharmacy",
      state: stepState(dispatchedDone, false),
      meta: dispatchedDone
        ? [
            fmtTime(transfer.dispatched_at),
            `${transfer.dispatched_quantity} units dispatched`,
            transfer.carrier_info ? `Carrier: ${transfer.carrier_info}` : null,
            transfer.tracking_reference ? `Ref: ${transfer.tracking_reference}` : null,
          ]
            .filter(Boolean)
            .join(" · ")
        : "Not yet dispatched (no courier or ETA assumed)",
    },
    {
      title: "Awaiting receipt confirmation",
      state: stepState(receivedDone, dispatchedDone && !receivedDone),
      meta: receivedDone
        ? "Delivery acknowledged by requesting pharmacy"
        : dispatchedDone
          ? "Recipient must confirm actual received units"
          : "Pending dispatch",
    },
    {
      title: isDisputed ? "Receipt recorded with discrepancy" : "Received by requesting pharmacy",
      state: stepState(receivedDone && !isDisputed, false, isDisputed),
      meta: receivedDone
        ? `${fmtTime(transfer.received_at) || "Confirmed"} · Received: ${transfer.received_quantity}` +
          (transfer.damaged_quantity > 0 ? `, Damaged: ${transfer.damaged_quantity}` : "") +
          (transfer.missing_quantity > 0 ? `, Missing: ${transfer.missing_quantity}` : "") +
          (transfer.discrepancy_notes ? ` · Note: ${transfer.discrepancy_notes}` : "")
        : "Not yet confirmed",
    },
    {
      title: isDisputed ? "Discrepancy flagged (DISPUTED)" : "Transfer completed",
      state: stepState(completedDone, false, isDisputed),
      meta: completedDone
        ? `${fmtTime(transfer.completed_at) || ""} · Stock movements finalized`
        : isDisputed
          ? "Resolve discrepancy through authorized communication thread below"
          : "Pending full confirmed receipt",
    },
  ];
}

function TransferTimelineModal({ transfer, request, currentOrg, onClose, onUpdated }) {
  const isSender = transfer?.sender_organization_id === currentOrg?.id;
  const isRecipient = transfer?.recipient_organization_id === currentOrg?.id;
  const remainingToConfirm = Math.max(
    0,
    (transfer?.dispatched_quantity || 0) -
      (transfer?.received_quantity || 0) -
      (transfer?.damaged_quantity || 0) -
      (transfer?.missing_quantity || 0)
  );

  const [dispQty, setDispQty] = useState(transfer?.allocated_quantity || 1);
  const [carrier, setCarrier] = useState("");
  const [refCode, setRefCode] = useState("");
  const [rcvQty, setRcvQty] = useState(remainingToConfirm);
  const [dmgQty, setDmgQty] = useState(0);
  const [missQty, setMissQty] = useState(0);
  const [discNotes, setDiscNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  if (!transfer) return null;

  const steps = buildTimeline(transfer, request);
  const status = (transfer.status || "").toUpperCase();
  const requestPct = request?.requested_quantity
    ? Math.min(100, Math.round(((request.received_quantity || 0) / request.requested_quantity) * 100))
    : 0;
  const allocPct = request?.requested_quantity
    ? Math.min(100, Math.round(((request.allocated_quantity || 0) / request.requested_quantity) * 100))
    : 0;

  const handleDispatch = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await dispatchTransferV2(transfer.id, {
        dispatched_quantity: Number(dispQty),
        carrier_info: carrier.trim() || null,
        tracking_reference: refCode.trim() || null,
      });
      setNotice(res.message);
      if (onUpdated) await onUpdated();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleReceipt = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await confirmTransferReceiptV2(transfer.id, {
        received_quantity: Number(rcvQty || 0),
        damaged_quantity: Number(dmgQty || 0),
        missing_quantity: Number(missQty || 0),
        discrepancy_notes: discNotes.trim() || null,
      });
      setNotice(res.message);
      if (onUpdated) await onUpdated();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mc-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="mc-transfer-title">
      <div className="mc-modal-panel">
        <div className="p-3 border-bottom d-flex justify-content-between align-items-start bg-light">
          <div>
            <div className="small text-muted fw-semibold">MEDICINE TRANSFER TRACKING</div>
            <h4 id="mc-transfer-title" className="mb-1">
              Transfer #{transfer.id} · {transfer.medicine_name || request?.medicine_name || "Medicine"}
            </h4>
            <div className="small text-muted">
              Request #{transfer.request_id} · Batch {transfer.batch_number || "—"} ·{" "}
              <strong>{transfer.sender_name || `Org #${transfer.sender_organization_id}`}</strong>{" "}
              →{" "}
              <strong>{transfer.recipient_name || `Org #${transfer.recipient_organization_id}`}</strong>
            </div>
          </div>
          <div className="d-flex align-items-center gap-2">
            <span className={`badge ${status === "COMPLETED" ? "bg-success" : status === "DISPUTED" ? "bg-danger" : "bg-info text-dark"}`}>
              {status}
            </span>
            <button type="button" className="btn-close" aria-label="Close tracking modal" onClick={onClose} />
          </div>
        </div>

        <div className="p-3">
          {error && <div className="alert alert-danger py-2 small">{error}</div>}
          {notice && <div className="alert alert-success py-2 small">{notice}</div>}

          <div className="mc-qty-grid mb-3">
            <div className="mc-qty-box">
              <small>Requested (Total)</small>
              <strong>{request?.requested_quantity ?? "—"}</strong>
            </div>
            <div className="mc-qty-box">
              <small>Accepted (This)</small>
              <strong>{transfer.allocated_quantity}</strong>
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
              <strong style={{ color: (transfer.damaged_quantity + transfer.missing_quantity) > 0 ? "#dc2626" : "#64748b" }}>
                {transfer.damaged_quantity} / {transfer.missing_quantity}
              </strong>
            </div>
          </div>

          {request && (
            <div className="mb-3 p-2 border rounded bg-light small">
              <div className="d-flex justify-content-between mb-1">
                <span><strong>Overall Request #{request.id} Progress</strong> (across all suppliers)</span>
                <span>
                  Allocated {request.allocated_quantity}/{request.requested_quantity} · Received {request.received_quantity}/{request.requested_quantity} · Remaining {request.remaining_quantity}
                </span>
              </div>
              <div className="progress" style={{ height: "10px" }}>
                <div className="progress-bar bg-success" style={{ width: `${requestPct}%` }} title={`Received ${requestPct}%`} />
                <div className="progress-bar bg-info" style={{ width: `${Math.max(0, allocPct - requestPct)}%` }} title={`Allocated (awaiting receipt)`} />
              </div>
            </div>
          )}

          <div className="alert alert-light border py-2 small text-muted mb-3">
            <strong>Live Backend Status Notice:</strong> This timeline displays only recorded backend events and timestamps. No GPS location, courier vehicle, or estimated arrival time is fabricated.
          </div>

          <div className="row g-3">
            <div className="col-md-6">
              <h6 className="fw-bold mb-3">Event Timeline</h6>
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
              {isSender && status === "APPROVED" && (
                <form className="card mb-3 border-primary" onSubmit={handleDispatch}>
                  <div className="card-header bg-light"><strong>Record Dispatch (Supplier Action)</strong></div>
                  <div className="card-body row g-2">
                    <div className="col-12">
                      <label className="form-label small mb-0">Dispatched quantity *</label>
                      <input type="number" min="1" max={transfer.allocated_quantity} required className="form-control form-control-sm" value={dispQty} onChange={(e) => setDispQty(e.target.value)} />
                    </div>
                    <div className="col-6">
                      <label className="form-label small mb-0">Carrier / Handover (optional)</label>
                      <input type="text" className="form-control form-control-sm" value={carrier} onChange={(e) => setCarrier(e.target.value)} placeholder="Only if known" />
                    </div>
                    <div className="col-6">
                      <label className="form-label small mb-0">Reference ID (optional)</label>
                      <input type="text" className="form-control form-control-sm" value={refCode} onChange={(e) => setRefCode(e.target.value)} placeholder="Invoice / docket" />
                    </div>
                    <div className="col-12">
                      <button type="submit" className="btn btn-sm btn-primary w-100" disabled={busy}>
                        {busy ? "Recording dispatch..." : "Confirm Dispatch"}
                      </button>
                    </div>
                  </div>
                </form>
              )}

              {isRecipient && ["DISPATCHED", "IN_TRANSIT", "RECEIVED"].includes(status) && remainingToConfirm > 0 && (
                <form className="card mb-3 border-success" onSubmit={handleReceipt}>
                  <div className="card-header bg-light"><strong>Confirm Actual Receipt (Recipient Only)</strong></div>
                  <div className="card-body row g-2">
                    <div className="col-4">
                      <label className="form-label small mb-0">Received</label>
                      <input type="number" min="0" max={remainingToConfirm} required className="form-control form-control-sm" value={rcvQty} onChange={(e) => setRcvQty(e.target.value)} />
                    </div>
                    <div className="col-4">
                      <label className="form-label small mb-0">Damaged</label>
                      <input type="number" min="0" max={remainingToConfirm} className="form-control form-control-sm" value={dmgQty} onChange={(e) => setDmgQty(e.target.value)} />
                    </div>
                    <div className="col-4">
                      <label className="form-label small mb-0">Missing</label>
                      <input type="number" min="0" max={remainingToConfirm} className="form-control form-control-sm" value={missQty} onChange={(e) => setMissQty(e.target.value)} />
                    </div>
                    <div className="col-12">
                      <label className="form-label small mb-0">Discrepancy notes (if damaged/missing)</label>
                      <input type="text" className="form-control form-control-sm" value={discNotes} onChange={(e) => setDiscNotes(e.target.value)} placeholder="Optional notes" />
                    </div>
                    <div className="col-12">
                      <button type="submit" className="btn btn-sm btn-success w-100" disabled={busy}>
                        {busy ? "Saving receipt..." : "Confirm Receipt & Update Inventory"}
                      </button>
                    </div>
                  </div>
                </form>
              )}

              {transfer.receipts?.length > 0 && (
                <div className="card mb-3">
                  <div className="card-header py-2"><strong>Recorded Receipts</strong></div>
                  <ul className="list-group list-group-flush small">
                    {transfer.receipts.map((rc) => (
                      <li className="list-group-item" key={rc.id}>
                        <strong>{fmtTime(rc.created_at)}</strong>: Rcv {rc.received_quantity}, Dmg {rc.damaged_quantity}, Miss {rc.missing_quantity}
                        {rc.discrepancy_notes && <div className="text-danger">{rc.discrepancy_notes}</div>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <RequestThread
                requestId={transfer.request_id}
                currentOrgId={currentOrg?.id}
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default TransferTimelineModal;
