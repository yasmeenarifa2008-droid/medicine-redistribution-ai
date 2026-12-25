import { useCallback, useEffect, useState } from "react";
import ActionConfirmationCard from "../components/ActionConfirmationCard";
import OxygenExchangePanel from "../components/OxygenExchangePanel";
import {
  confirmSpecialistEngagement,
  createBloodRequest,
  createSpecialistRequest,
  getBloodRequests,
  getHospitalSpecialistRequests,
  getSpecialistRequestMatches,
  searchBloodAvailability,
  searchSpecialists,
  updateSpecialistPaymentStatus,
} from "../services/api";

const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];
const COMPONENTS = [
  "WHOLE_BLOOD",
  "PACKED_RED_CELLS",
  "FRESH_FROZEN_PLASMA",
  "PLATELETS",
  "CRYOPRECIPITATE",
];

function HospitalDashboard({ organization, onOpenConversation }) {
  const [tab, setTab] = useState("blood");
  const [bloodAvail, setBloodAvail] = useState([]);
  const [bloodReqs, setBloodReqs] = useState([]);
  const [specReqs, setSpecReqs] = useState([]);
  const [specialists, setSpecialists] = useState([]);
  const [matchesByReq, setMatchesByReq] = useState({});
  const [bloodFilter, setBloodFilter] = useState({ blood_group: "", component_type: "", city: "" });
  const [specFilter, setSpecFilter] = useState({ specialty: "", city: "", mode: "" });
  const [error, setError] = useState("");
  const [confirmation, setConfirmation] = useState(null);
  const [busy, setBusy] = useState(false);

  const [bForm, setBForm] = useState({
    blood_group: "O+",
    component_type: "PACKED_RED_CELLS",
    required_units: 2,
    urgency: "HIGH",
    notes: "",
  });

  const [sForm, setSForm] = useState({
    specialty: "",
    subspecialty: "",
    assistance_type: "Emergency Consultation",
    emergency_level: "HIGH",
    consultation_mode: "EITHER",
    case_context: "",
    patient_consent_confirmed: false,
  });

  const loadAll = useCallback(async () => {
    try {
      const [avail, breq, spDir] = await Promise.all([
        searchBloodAvailability(bloodFilter),
        getBloodRequests(),
        searchSpecialists(specFilter),
      ]);
      setBloodAvail(avail.records || []);
      setBloodReqs(breq.requests || []);
      setSpecialists(spDir.specialists || []);
      if (organization?.role === "HOSPITAL") {
        const sreq = await getHospitalSpecialistRequests();
        setSpecReqs(sreq.requests || []);
      }
      setError("");
    } catch (err) {
      setError(err.message);
    }
  }, [bloodFilter, specFilter, organization]);

  useEffect(() => {
    let active = true;
    Promise.all([
      searchBloodAvailability(),
      getBloodRequests(),
      searchSpecialists(),
      organization?.role === "HOSPITAL" ? getHospitalSpecialistRequests() : Promise.resolve({ requests: [] }),
    ])
      .then(([avail, breq, spDir, sreq]) => {
        if (!active) return;
        setBloodAvail(avail.records || []);
        setBloodReqs(breq.requests || []);
        setSpecialists(spDir.specialists || []);
        setSpecReqs(sreq.requests || []);
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [organization?.role]);

  const handleBloodRequest = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await createBloodRequest({
        ...bForm,
        required_units: Number(bForm.required_units),
      });
      setConfirmation({
        title: `Emergency Blood Request #${res.id} Submitted`,
        subtitle: "Verified blood banks can now review and respond to this requirement.",
        details: [
          { label: "Request ID", value: `#${res.id}` },
          { label: "Blood Group", value: res.blood_group },
          { label: "Component", value: res.component_type },
          { label: "Quantity", value: `${res.required_units} units` },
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

  const handleSpecialistRequest = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await createSpecialistRequest(sForm);
      setConfirmation({
        title: `Emergency Specialist Request #${res.id} Created`,
        subtitle: "Candidate matches are recommendations only. Hospital authorities confirm any engagement.",
        details: [
          { label: "Request ID", value: `#${res.id}` },
          { label: "Specialty", value: res.specialty },
          { label: "Status", value: res.status },
          { label: "Verified Matches", value: `${res.matched_candidates}` },
        ],
      });
      setSForm({
        specialty: "",
        subspecialty: "",
        assistance_type: "Emergency Consultation",
        emergency_level: "HIGH",
        consultation_mode: "EITHER",
        case_context: "",
        patient_consent_confirmed: false,
      });
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const loadMatches = async (reqId) => {
    setError("");
    try {
      const res = await getSpecialistRequestMatches(reqId);
      setMatchesByReq((prev) => ({ ...prev, [reqId]: res.matches || [] }));
    } catch (err) {
      setError(err.message);
    }
  };

  const handleConfirm = async (responseId, fee) => {
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await confirmSpecialistEngagement(responseId, {
        agreed_fee_amount: fee ?? undefined,
        payment_responsibility: "Hospital",
      });
      setConfirmation({
        title: `Specialist Engagement Confirmed`,
        subtitle: "Fee tracking is recorded for reference only; no payment is processed inside MedConnect.",
        details: [
          { label: "Request ID", value: `#${res.request_id}` },
          { label: "Status", value: res.status },
          { label: "Payment Status", value: res.payment_status },
          { label: "Agreed Fee", value: res.agreed_fee_amount != null ? `INR ${res.agreed_fee_amount}` : "Not set" },
        ],
      });
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePaymentStatus = async (responseId, status) => {
    setError("");
    try {
      await updateSpecialistPaymentStatus(responseId, { payment_status: status });
      setConfirmation({
        title: `Payment Status Updated to ${status}`,
        subtitle: "External tracking only — no payment processed by MedConnect.",
        details: [],
      });
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="reports-page">
      <div className="page-heading">
        <div>
          <h2>Hospital Emergency Coordination</h2>
          <p>Coordinate emergency blood requirements and verified specialist support across hospitals.</p>
        </div>
        <button className="btn btn-outline-success" onClick={loadAll}>Refresh</button>
      </div>

      <div className="alert alert-warning py-2 small">
        <strong>Medical Safety Notice:</strong> MedConnect does NOT diagnose, prescribe, determine blood
        compatibility, authorize transfusions, or automatically assign specialists. Qualified hospital
        professionals retain full clinical responsibility.
      </div>

      {error && <div className="alert alert-danger py-2">{error}</div>}
      {confirmation && <ActionConfirmationCard {...confirmation} onDismiss={() => setConfirmation(null)} />}

      <ul className="nav nav-tabs mb-3">
        <li className="nav-item">
          <button className={`nav-link ${tab === "blood" ? "active" : ""}`} onClick={() => setTab("blood")}>
            Blood Coordination
          </button>
        </li>
        <li className="nav-item">
          <button className={`nav-link ${tab === "specialists" ? "active" : ""}`} onClick={() => setTab("specialists")}>
            Emergency Specialists ({specReqs.length})
          </button>
        </li>
        <li className="nav-item">
          <button className={`nav-link ${tab === "directory" ? "active" : ""}`} onClick={() => setTab("directory")}>
            Verified Specialist Directory ({specialists.length})
          </button>
        </li>
        {organization?.role === "HOSPITAL" && (
          <li className="nav-item">
            <button className={`nav-link ${tab === "oxygen" ? "active" : ""}`} onClick={() => setTab("oxygen")}>
              Oxygen & Medical Resources
            </button>
          </li>
        )}
      </ul>

      {tab === "blood" && (
        <>
          <section className="card mb-3">
            <div className="card-header"><strong>Submit Emergency Blood Requirement</strong></div>
            <form className="card-body row g-2" onSubmit={handleBloodRequest}>
              <div className="col-md-2">
                <select className="form-select form-select-sm" value={bForm.blood_group} onChange={(e) => setBForm((p) => ({ ...p, blood_group: e.target.value }))}>
                  {BLOOD_GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
                </select>
              </div>
              <div className="col-md-3">
                <select className="form-select form-select-sm" value={bForm.component_type} onChange={(e) => setBForm((p) => ({ ...p, component_type: e.target.value }))}>
                  {COMPONENTS.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              <div className="col-md-2">
                <input type="number" min="1" className="form-control form-control-sm" value={bForm.required_units} onChange={(e) => setBForm((p) => ({ ...p, required_units: e.target.value }))} />
              </div>
              <div className="col-md-2">
                <select className="form-select form-select-sm" value={bForm.urgency} onChange={(e) => setBForm((p) => ({ ...p, urgency: e.target.value }))}>
                  <option value="NORMAL">NORMAL</option>
                  <option value="HIGH">HIGH</option>
                  <option value="CRITICAL">CRITICAL</option>
                </select>
              </div>
              <div className="col-md-3">
                <button type="submit" className="btn btn-sm btn-danger w-100">Submit Blood Request</button>
              </div>
            </form>
          </section>

          <section className="card mb-3">
            <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
              <strong>Blood Availability Search</strong>
              <div className="d-flex gap-1">
                <select className="form-select form-select-sm" value={bloodFilter.blood_group} onChange={(e) => setBloodFilter((p) => ({ ...p, blood_group: e.target.value }))}>
                  <option value="">All groups</option>
                  {BLOOD_GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
                </select>
                <input className="form-control form-control-sm" placeholder="City" value={bloodFilter.city} onChange={(e) => setBloodFilter((p) => ({ ...p, city: e.target.value }))} />
                <button type="button" className="btn btn-sm btn-outline-primary" onClick={loadAll}>Search</button>
              </div>
            </div>
            <div className="table-responsive">
              <table className="table table-sm mb-0">
                <thead><tr><th>Facility</th><th>Group</th><th>Component</th><th>Units</th><th>Freshness</th><th>Updated</th><th>Contact</th></tr></thead>
                <tbody>
                  {bloodAvail.length === 0 ? (
                    <tr><td colSpan="7" className="text-center text-muted">No matching blood availability records.</td></tr>
                  ) : bloodAvail.map((r) => (
                    <tr key={r.id}>
                      <td>{r.organization_name} <span className="small text-muted">({r.city || r.location})</span></td>
                      <td><strong>{r.blood_group}</strong></td>
                      <td className="small">{r.component_type}</td>
                      <td>{r.available_units}</td>
                      <td><span className={`badge ${r.freshness === "LIVE" ? "bg-success" : r.freshness === "STALE" ? "bg-secondary" : "bg-warning text-dark"}`}>{r.freshness}</span></td>
                      <td className="small">{r.last_updated_at ? new Date(r.last_updated_at).toLocaleString() : "—"}</td>
                      <td className="small">{r.contact_phone || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="card">
            <div className="card-header"><strong>My Hospital Blood Requests</strong></div>
            <div className="table-responsive">
              <table className="table table-sm mb-0">
                <thead><tr><th>ID</th><th>Group</th><th>Component</th><th>Units</th><th>Urgency</th><th>Status</th><th>Blood Bank Responses</th></tr></thead>
                <tbody>
                  {bloodReqs.length === 0 ? (
                    <tr><td colSpan="7" className="text-center text-muted">No blood requests yet.</td></tr>
                  ) : bloodReqs.map((r) => (
                    <tr key={r.id}>
                      <td>#{r.id}</td>
                      <td>{r.blood_group}</td>
                      <td>{r.component_type}</td>
                      <td>{r.required_units}</td>
                      <td>{r.urgency}</td>
                      <td><span className="badge bg-info text-dark">{r.status}</span></td>
                      <td className="small">
                        {r.responses?.length
                          ? r.responses.map((resp) => `${resp.blood_bank_name}: ${resp.response_status} (${resp.offered_units})`).join(" · ")
                          : "Awaiting response"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      {tab === "specialists" && (
        <>
          <section className="card mb-3">
            <div className="card-header"><strong>Create Emergency Specialist Request</strong></div>
            <form className="card-body row g-2" onSubmit={handleSpecialistRequest}>
              <div className="col-md-3">
                <input required className="form-control form-control-sm" placeholder="Required Specialty (e.g. Cardiology)" value={sForm.specialty} onChange={(e) => setSForm((p) => ({ ...p, specialty: e.target.value }))} />
              </div>
              <div className="col-md-3">
                <input className="form-control form-control-sm" placeholder="Subspecialty (optional)" value={sForm.subspecialty} onChange={(e) => setSForm((p) => ({ ...p, subspecialty: e.target.value }))} />
              </div>
              <div className="col-md-3">
                <input required className="form-control form-control-sm" placeholder="Assistance type" value={sForm.assistance_type} onChange={(e) => setSForm((p) => ({ ...p, assistance_type: e.target.value }))} />
              </div>
              <div className="col-md-3">
                <select className="form-select form-select-sm" value={sForm.consultation_mode} onChange={(e) => setSForm((p) => ({ ...p, consultation_mode: e.target.value }))}>
                  <option value="EITHER">Remote or In-Person</option>
                  <option value="REMOTE">Remote Consultation</option>
                  <option value="IN_PERSON">In-Person Assistance</option>
                </select>
              </div>
              <div className="col-md-9">
                <input required className="form-control form-control-sm" placeholder="Minimum-necessary non-identifying case context (do NOT include patient name/ID)" value={sForm.case_context} onChange={(e) => setSForm((p) => ({ ...p, case_context: e.target.value }))} />
              </div>
              <div className="col-md-3">
                <select className="form-select form-select-sm" value={sForm.emergency_level} onChange={(e) => setSForm((p) => ({ ...p, emergency_level: e.target.value }))}>
                  <option value="NORMAL">NORMAL</option>
                  <option value="HIGH">HIGH</option>
                  <option value="CRITICAL">CRITICAL</option>
                </select>
              </div>
              <div className="col-12 d-flex justify-content-between align-items-center">
                <label className="small mb-0">
                  <input type="checkbox" className="me-1" checked={sForm.patient_consent_confirmed} onChange={(e) => setSForm((p) => ({ ...p, patient_consent_confirmed: e.target.checked }))} />
                  Appropriate patient consent and hospital authorization confirmed
                </label>
                <button type="submit" className="btn btn-sm btn-primary">Submit Request</button>
              </div>
            </form>
          </section>

          {specReqs.map((r) => (
            <section className="card mb-2" key={r.id}>
              <div className="card-header d-flex justify-content-between align-items-center">
                <div>
                  <strong>Request #{r.id}: {r.specialty}</strong>
                  {r.subspecialty && <span className="text-muted"> ({r.subspecialty})</span>}
                  {" · "}<span className="badge bg-warning text-dark">{r.emergency_level}</span>
                  {" "}<span className="badge bg-info text-dark">{r.status}</span>
                </div>
                <button type="button" className="btn btn-sm btn-outline-primary" onClick={() => loadMatches(r.id)}>
                  Find Verified Matches
                </button>
              </div>
              <div className="card-body small">
                <p className="mb-2">{r.case_context}</p>
                {matchesByReq[r.id] && (
                  <div className="mb-2 p-2 bg-light rounded">
                    <strong>Recommended Verified Candidates:</strong>
                    {matchesByReq[r.id].length === 0 ? (
                      <div className="text-muted">No verified matches found yet.</div>
                    ) : matchesByReq[r.id].map((m) => (
                      <div key={m.specialist.id} className="mt-1">
                        <strong>{m.specialist.full_name}</strong> ({m.specialist.specialty}, score {m.match_score}) —{" "}
                        <span className="text-muted">{m.reasons.join("; ")}</span>
                      </div>
                    ))}
                  </div>
                )}
                {r.responses?.length > 0 && (
                  <div>
                    <strong>Incoming Responses:</strong>
                    {r.responses.map((resp) => (
                      <div key={resp.id} className="d-flex justify-content-between align-items-center border-top pt-2 mt-2 flex-wrap gap-2">
                        <div>
                          <strong>{resp.specialist_name}</strong> — Decision: <span className="badge bg-secondary">{resp.decision}</span>
                          {resp.proposed_fee_amount != null && <> · Proposed Fee: {resp.fee_currency} {resp.proposed_fee_amount}</>}
                          {" "}· Payment Tracking: <span className="badge bg-light text-dark border">{resp.payment_status}</span>
                        </div>
                        <div className="d-flex gap-1">
                          {resp.decision === "ACCEPTED" && !resp.hospital_confirmed && (
                            <button type="button" className="btn btn-sm btn-success" onClick={() => handleConfirm(resp.id, resp.proposed_fee_amount)}>
                              Confirm Engagement
                            </button>
                          )}
                          {resp.hospital_confirmed && (
                            <select className="form-select form-select-sm" style={{ width: "160px" }} value={resp.payment_status} onChange={(e) => handlePaymentStatus(resp.id, e.target.value)}>
                              <option value="AGREED">AGREED</option>
                              <option value="INVOICED">INVOICED</option>
                              <option value="PAID_EXTERNALLY">PAID_EXTERNALLY</option>
                              <option value="WAIVED">WAIVED</option>
                            </select>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </section>
          ))}
        </>
      )}

      {tab === "directory" && (
        <section className="card">
          <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
            <strong>Verified Specialist Directory</strong>
            <div className="d-flex gap-1">
              <input className="form-control form-control-sm" placeholder="Specialty" value={specFilter.specialty} onChange={(e) => setSpecFilter((p) => ({ ...p, specialty: e.target.value }))} />
              <input className="form-control form-control-sm" placeholder="City" value={specFilter.city} onChange={(e) => setSpecFilter((p) => ({ ...p, city: e.target.value }))} />
              <button type="button" className="btn btn-sm btn-outline-primary" onClick={loadAll}>Filter</button>
            </div>
          </div>
          <div className="table-responsive">
            <table className="table table-sm mb-0">
              <thead><tr><th>Name</th><th>Specialty</th><th>Hospital Affiliation</th><th>Availability</th><th>Mode</th><th>Verification</th></tr></thead>
              <tbody>
                {specialists.length === 0 ? (
                  <tr><td colSpan="6" className="text-center text-muted">No verified specialists listed yet.</td></tr>
                ) : specialists.map((s) => (
                  <tr key={s.id}>
                    <td><strong>{s.full_name}</strong><div className="small text-muted">{s.qualifications}</div></td>
                    <td>{s.specialty}{s.subspecialty ? ` / ${s.subspecialty}` : ""}</td>
                    <td>{s.hospital_name || "Independent"}{s.hospital_affiliation_verified && <span className="badge bg-success ms-1">Verified</span>}</td>
                    <td><span className="badge bg-info text-dark">{s.availability_status}</span></td>
                    <td className="small">{s.supports_remote ? "Remote " : ""}{s.supports_in_person ? "In-person" : ""}</td>
                    <td><span className="badge bg-success">{s.verification_status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {tab === "oxygen" && organization?.role === "HOSPITAL" && (
        <OxygenExchangePanel organization={organization} onOpenConversation={onOpenConversation} />
      )}
    </div>
  );
}

export default HospitalDashboard;
