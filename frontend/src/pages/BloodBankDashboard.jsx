import { useCallback, useEffect, useState } from "react";
import ActionConfirmationCard from "../components/ActionConfirmationCard";
import {
  getBloodBankReference,
  getBloodRequests,
  removeBloodAvailability,
  respondToBloodRequest,
  searchBloodAvailability,
  upsertBloodAvailability,
} from "../services/api";

const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];
const COMPONENTS = [
  "WHOLE_BLOOD",
  "PACKED_RED_CELLS",
  "FRESH_FROZEN_PLASMA",
  "PLATELETS",
  "CRYOPRECIPITATE",
];

function BloodBankDashboard({ organization }) {
  const [availability, setAvailability] = useState([]);
  const [requests, setRequests] = useState([]);
  const [ref, setRef] = useState(null);
  const [form, setForm] = useState({
    blood_group: "O+",
    component_type: "WHOLE_BLOOD",
    available_units: 0,
    notes: "",
  });
  const [respDraft, setRespDraft] = useState({});
  const [error, setError] = useState("");
  const [confirmation, setConfirmation] = useState(null);
  const [busy, setBusy] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [avail, reqs, r] = await Promise.all([
        searchBloodAvailability({ include_synthetic: true }),
        getBloodRequests(),
        getBloodBankReference(),
      ]);
      setAvailability(avail.records || []);
      setRequests(reqs.requests || []);
      setRef(r);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      searchBloodAvailability({ include_synthetic: true }),
      getBloodRequests(),
      getBloodBankReference(),
    ])
      .then(([avail, reqs, r]) => {
        if (!active) return;
        setAvailability(avail.records || []);
        setRequests(reqs.requests || []);
        setRef(r);
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await upsertBloodAvailability({
        ...form,
        available_units: Number(form.available_units),
      });
      setConfirmation({
        title: `Confirmed Availability Published`,
        subtitle: "Verified hospitals and NGOs can now view this timestamped availability.",
        details: [
          { label: "Blood Group", value: res.blood_group },
          { label: "Component", value: res.component_type },
          { label: "Units", value: res.available_units },
          { label: "Freshness", value: res.freshness },
        ],
      });
      await loadData();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRemove = async (id) => {
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      await removeBloodAvailability(id);
      setConfirmation({ title: `Availability Record #${id} Removed`, subtitle: "No longer shown to hospitals or NGOs.", details: [] });
      await loadData();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRespond = async (requestId) => {
    if (busy) return;
    const draft = respDraft[requestId] || { status: "CAN_SUPPLY", units: 1 };
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await respondToBloodRequest(requestId, {
        response_status: draft.status || "CAN_SUPPLY",
        offered_units: Number(draft.units || 0),
        notes: draft.notes || null,
      });
      setConfirmation({
        title: `Response Sent for Emergency Request #${requestId}`,
        subtitle: "The requesting hospital has been notified.",
        details: [
          { label: "Request ID", value: `#${requestId}` },
          { label: "Response", value: res.response_status },
          { label: "Offered Units", value: res.offered_units },
          { label: "Request Status", value: res.request_status },
        ],
      });
      await loadData();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="reports-page">
      <div className="page-heading">
        <div>
          <h2>Blood Bank Coordination Dashboard</h2>
          <p>Publish verified blood availability with timestamps and respond to emergency hospital requests.</p>
        </div>
        <button className="btn btn-outline-success" onClick={loadData}>Refresh</button>
      </div>

      {ref && (
        <div className="alert alert-warning py-2 small">
          <strong>Safety &amp; Official Reference:</strong> {ref.safety_notice}{" "}
          Official portal:{" "}
          <a href={ref.official_portal.url} target="_blank" rel="noreferrer">
            {ref.official_portal.name}
          </a>.
        </div>
      )}

      {!organization?.is_verified && (
        <div className="alert alert-info py-2 small">
          Your blood bank account is pending administrator verification. Verified status is required before publishing confirmed availability.
        </div>
      )}

      {error && <div className="alert alert-danger py-2">{error}</div>}
      {confirmation && <ActionConfirmationCard {...confirmation} onDismiss={() => setConfirmation(null)} />}

      <section className="card mb-3">
        <div className="card-header"><strong>Publish / Update Confirmed Blood Availability</strong></div>
        <form className="card-body row g-2" onSubmit={handleSave}>
          <div className="col-md-2">
            <select className="form-select form-select-sm" value={form.blood_group} onChange={(e) => setForm((p) => ({ ...p, blood_group: e.target.value }))}>
              {BLOOD_GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
            </select>
          </div>
          <div className="col-md-3">
            <select className="form-select form-select-sm" value={form.component_type} onChange={(e) => setForm((p) => ({ ...p, component_type: e.target.value }))}>
              {COMPONENTS.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <div className="col-md-2">
            <input type="number" min="0" className="form-control form-control-sm" value={form.available_units} onChange={(e) => setForm((p) => ({ ...p, available_units: e.target.value }))} />
          </div>
          <div className="col-md-3">
            <input className="form-control form-control-sm" placeholder="Notes (optional)" value={form.notes} onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))} />
          </div>
          <div className="col-md-2">
            <button type="submit" className="btn btn-sm btn-success w-100" disabled={!organization?.is_verified}>
              Publish
            </button>
          </div>
        </form>
      </section>

      <section className="card mb-3">
        <div className="card-header"><strong>My &amp; Network Blood Availability (Live / Recent / Stale / Synthetic)</strong></div>
        <div className="table-responsive">
          <table className="table table-sm mb-0 align-middle">
            <thead><tr><th>Facility</th><th>Group</th><th>Component</th><th>Units</th><th>Freshness</th><th>Updated</th><th>Action</th></tr></thead>
            <tbody>
              {availability.length === 0 ? (
                <tr><td colSpan="7" className="text-center text-muted">No confirmed availability published yet.</td></tr>
              ) : availability.map((r) => (
                <tr key={r.id}>
                  <td>{r.organization_name}</td>
                  <td><strong>{r.blood_group}</strong></td>
                  <td className="small">{r.component_type}</td>
                  <td>{r.available_units}</td>
                  <td>
                    <span className={`badge ${r.freshness === "LIVE" ? "bg-success" : r.freshness === "SYNTHETIC_DEMO" ? "bg-warning text-dark" : "bg-secondary"}`}>
                      {r.freshness}
                    </span>
                  </td>
                  <td className="small">{r.last_updated_at ? new Date(r.last_updated_at).toLocaleString() : "—"}</td>
                  <td>
                    {r.organization_id === organization?.id ? (
                      <button type="button" className="btn btn-sm btn-outline-danger" onClick={() => handleRemove(r.id)}>
                        Remove
                      </button>
                    ) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card">
        <div className="card-header"><strong>Incoming Emergency Blood Requests ({requests.length})</strong></div>
        <div className="table-responsive">
          <table className="table table-sm mb-0 align-middle">
            <thead><tr><th>ID</th><th>Requester</th><th>Group / Component</th><th>Units</th><th>Urgency</th><th>Status</th><th>Respond</th></tr></thead>
            <tbody>
              {requests.length === 0 ? (
                <tr><td colSpan="7" className="text-center text-muted">No emergency blood requests right now.</td></tr>
              ) : requests.map((r) => {
                const d = respDraft[r.id] || { status: "CAN_SUPPLY", units: r.required_units };
                return (
                  <tr key={r.id}>
                    <td>#{r.id}</td>
                    <td>
                      {r.requesting_organization_name}
                      {r.contact_phone && <div className="small text-muted">{r.contact_phone}</div>}
                    </td>
                    <td className="small"><strong>{r.blood_group}</strong> · {r.component_type}</td>
                    <td>{r.required_units}</td>
                    <td><span className="badge bg-danger">{r.urgency}</span></td>
                    <td><span className="badge bg-info text-dark">{r.status}</span></td>
                    <td>
                      <div className="d-flex gap-1 align-items-center">
                        <select className="form-select form-select-sm" style={{ width: "120px" }} value={d.status} onChange={(e) => setRespDraft((p) => ({ ...p, [r.id]: { ...d, status: e.target.value } }))}>
                          <option value="CAN_SUPPLY">CAN_SUPPLY</option>
                          <option value="PARTIAL">PARTIAL</option>
                          <option value="UNAVAILABLE">UNAVAILABLE</option>
                        </select>
                        <input type="number" min="0" className="form-control form-control-sm" style={{ width: "65px" }} value={d.units} onChange={(e) => setRespDraft((p) => ({ ...p, [r.id]: { ...d, units: e.target.value } }))} />
                        <button type="button" className="btn btn-sm btn-primary" disabled={!organization?.is_verified} onClick={() => handleRespond(r.id)}>
                          Send
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export default BloodBankDashboard;
