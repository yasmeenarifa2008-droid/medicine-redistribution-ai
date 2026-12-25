import { useCallback, useEffect, useState } from "react";
import ActionConfirmationCard from "../components/ActionConfirmationCard";
import {
  createBloodRequest,
  createNgoAssistanceRequest,
  createNgoCamp,
  decideNgoAssistanceResponse,
  getNgoAssistanceMessages,
  getNgoAssistanceRequests,
  getNgoCamps,
  searchBloodAvailability,
  sendNgoAssistanceMessage,
  submitNgoBloodLead,
  updateNgoAssistanceStatus,
} from "../services/api";

const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];
const COMPONENTS = ["WHOLE_BLOOD", "PACKED_RED_CELLS", "FRESH_FROZEN_PLASMA", "PLATELETS", "CRYOPRECIPITATE"];

function NgoDashboard() {
  const [tab, setTab] = useState("assistance");
  const [assistance, setAssistance] = useState([]);
  const [camps, setCamps] = useState([]);
  const [bloodAvail, setBloodAvail] = useState([]);
  const [activeThread, setActiveThread] = useState(null);
  const [messages, setMessages] = useState([]);
  const [msgText, setMsgText] = useState("");
  const [error, setError] = useState("");
  const [confirmation, setConfirmation] = useState(null);
  const [busy, setBusy] = useState(false);

  const [aForm, setAForm] = useState({
    assistance_type: "CAMP_ARRANGEMENT",
    title: "",
    description: "",
    location: "",
    city: "",
    required_by_date: "",
    urgency: "NORMAL",
  });

  const [campForm, setCampForm] = useState({
    title: "",
    camp_type: "BLOOD_DRIVE",
    service_area: "",
    event_date: "",
  });

  const [leadForm, setLeadForm] = useState({
    blood_group: "O+",
    component_type: "WHOLE_BLOOD",
    available_units: 1,
    notes: "",
  });

  const [reqBloodForm, setReqBloodForm] = useState({
    blood_group: "O+",
    component_type: "WHOLE_BLOOD",
    required_units: 2,
    urgency: "HIGH",
    notes: "",
  });

  const loadAll = useCallback(async () => {
    try {
      const [aRes, cRes, bRes] = await Promise.all([
        getNgoAssistanceRequests({ mine_only: true }),
        getNgoCamps(),
        searchBloodAvailability({ verified_only: true }),
      ]);
      setAssistance(aRes.requests || []);
      setCamps(cRes.camps || []);
      setBloodAvail(bRes.records || []);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      getNgoAssistanceRequests({ mine_only: true }),
      getNgoCamps(),
      searchBloodAvailability({ verified_only: true }),
    ])
      .then(([aRes, cRes, bRes]) => {
        if (!active) return;
        setAssistance(aRes.requests || []);
        setCamps(cRes.camps || []);
        setBloodAvail(bRes.records || []);
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  const openThread = async (reqId) => {
    setActiveThread(reqId);
    try {
      const res = await getNgoAssistanceMessages(reqId);
      setMessages(res.messages || []);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSendMsg = async (e) => {
    e.preventDefault();
    if (!msgText.trim() || !activeThread) return;
    try {
      const sent = await sendNgoAssistanceMessage(activeThread, msgText.trim());
      setMessages((prev) => [...prev, sent]);
      setMsgText("");
    } catch (err) {
      setError(err.message);
    }
  };

  const handleCreateAssistance = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await createNgoAssistanceRequest({
        ...aForm,
        required_by_date: aForm.required_by_date || null,
      });
      setConfirmation({
        title: `Assistance Request #${res.id} Published`,
        subtitle: "Verified hospitals, blood banks, pharmacies, and NGOs can now respond.",
        details: [
          { label: "Request ID", value: `#${res.id}` },
          { label: "Title", value: res.title },
          { label: "Type", value: res.assistance_type },
          { label: "Status", value: res.status },
        ],
      });
      setAForm({ assistance_type: "CAMP_ARRANGEMENT", title: "", description: "", location: "", city: "", required_by_date: "", urgency: "NORMAL" });
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleCreateCamp = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await createNgoCamp({ ...campForm, event_date: campForm.event_date || null });
      setConfirmation({
        title: `Camp '${res.title}' Published`,
        subtitle: "Visible to partner organizations for coordination.",
        details: [
          { label: "Camp ID", value: `#${res.id}` },
          { label: "Status", value: res.status },
        ],
      });
      setCampForm({ title: "", camp_type: "BLOOD_DRIVE", service_area: "", event_date: "" });
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleLead = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      await submitNgoBloodLead({ ...leadForm, available_units: Number(leadForm.available_units) });
      setConfirmation({
        title: "Unverified Availability Lead Logged",
        subtitle: "Clearly marked as NGO_LEAD_UNVERIFIED — never displayed as confirmed blood-bank inventory.",
        details: [
          { label: "Group", value: leadForm.blood_group },
          { label: "Component", value: leadForm.component_type },
          { label: "Label", value: "NGO_LEAD_UNVERIFIED" },
        ],
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleCommunityBloodReq = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setConfirmation(null);
    try {
      const res = await createBloodRequest({ ...reqBloodForm, required_units: Number(reqBloodForm.required_units) });
      setConfirmation({
        title: `Community Blood Requirement #${res.id} Submitted`,
        subtitle: "Verified blood banks can review and respond.",
        details: [
          { label: "Request ID", value: `#${res.id}` },
          { label: "Blood Group", value: res.blood_group },
          { label: "Component", value: res.component_type },
          { label: "Quantity", value: `${res.required_units} units` },
        ],
      });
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
          <h2>NGO Coordination Hub</h2>
          <p>Request support from verified hospitals/blood banks/pharmacies, coordinate camps, and discover verified blood availability.</p>
        </div>
        <button className="btn btn-outline-success" onClick={loadAll}>Refresh</button>
      </div>

      <div className="alert alert-info py-2 small">
        <strong>NGO Blood Rule:</strong> NGOs may report community blood requirements and unverified leads,
        but <strong>cannot</strong> publish confirmed blood-bank inventory. Confirmed availability must come from a verified blood bank.
      </div>

      {error && <div className="alert alert-danger py-2">{error}</div>}
      {confirmation && <ActionConfirmationCard {...confirmation} onDismiss={() => setConfirmation(null)} />}

      <ul className="nav nav-tabs mb-3">
        <li className="nav-item"><button className={`nav-link ${tab === "assistance" ? "active" : ""}`} onClick={() => setTab("assistance")}>Assistance Requests ({assistance.length})</button></li>
        <li className="nav-item"><button className={`nav-link ${tab === "blood" ? "active" : ""}`} onClick={() => setTab("blood")}>Verified Blood Search &amp; Community Needs</button></li>
        <li className="nav-item"><button className={`nav-link ${tab === "camps" ? "active" : ""}`} onClick={() => setTab("camps")}>Donation Camps ({camps.length})</button></li>
      </ul>

      {tab === "assistance" && (
        <>
          <section className="card mb-3">
            <div className="card-header"><strong>Create Assistance Request</strong></div>
            <form className="card-body row g-2" onSubmit={handleCreateAssistance}>
              <div className="col-md-3">
                <select className="form-select form-select-sm" value={aForm.assistance_type} onChange={(e) => setAForm((p) => ({ ...p, assistance_type: e.target.value }))}>
                  <option value="CAMP_ARRANGEMENT">Blood Donation Camp Help</option>
                  <option value="BLOOD_BANK_DISCOVERY">Blood-Bank Discovery</option>
                  <option value="COMMUNITY_BLOOD_REQUIREMENT">Community Blood Requirement</option>
                  <option value="MEDICAL_RESOURCE_COORDINATION">Medical Resource Coordination</option>
                  <option value="MEDICINE_ASSISTANCE">Medicine Assistance</option>
                  <option value="ORG_SUPPORT">Organizational Support</option>
                </select>
              </div>
              <div className="col-md-4"><input required className="form-control form-control-sm" placeholder="Request title" value={aForm.title} onChange={(e) => setAForm((p) => ({ ...p, title: e.target.value }))} /></div>
              <div className="col-md-3"><input required className="form-control form-control-sm" placeholder="Location" value={aForm.location} onChange={(e) => setAForm((p) => ({ ...p, location: e.target.value }))} /></div>
              <div className="col-md-2"><input type="date" className="form-control form-control-sm" value={aForm.required_by_date} onChange={(e) => setAForm((p) => ({ ...p, required_by_date: e.target.value }))} /></div>
              <div className="col-md-10"><input required className="form-control form-control-sm" placeholder="Describe support needed (do NOT include private patient info)" value={aForm.description} onChange={(e) => setAForm((p) => ({ ...p, description: e.target.value }))} /></div>
              <div className="col-md-2"><button type="submit" className="btn btn-sm btn-primary w-100">Publish</button></div>
            </form>
          </section>

          {assistance.length === 0 ? (
            <p className="text-muted">No assistance requests created yet.</p>
          ) : assistance.map((req) => (
            <section className="card mb-2" key={req.id}>
              <div className="card-header d-flex justify-content-between align-items-center">
                <div>
                  <strong>#{req.id} {req.title}</strong>{" "}
                  <span className="badge bg-info text-dark">{req.status}</span>{" "}
                  <span className="small text-muted">{req.assistance_type} · {req.location}</span>
                </div>
                <div className="d-flex gap-1">
                  <button type="button" className="btn btn-sm btn-outline-primary" onClick={() => openThread(req.id)}>Messages</button>
                  {req.status !== "COMPLETED" && req.status !== "CANCELLED" && (
                    <button type="button" className="btn btn-sm btn-outline-success" onClick={() => updateNgoAssistanceStatus(req.id, "COMPLETED").then(loadAll)}>
                      Mark Completed
                    </button>
                  )}
                </div>
              </div>
              <div className="card-body small">
                <p className="mb-2">{req.description}</p>
                {req.responses?.length > 0 && req.responses.map((resp) => (
                  <div key={resp.id} className="d-flex justify-content-between border-top pt-2 mt-2 align-items-center">
                    <div>
                      <strong>{resp.responding_organization_name}</strong> ({resp.responding_role}): {resp.offer_details}{" "}
                      <span className="badge bg-secondary">{resp.status}</span>
                    </div>
                    {resp.status === "PENDING" && (
                      <div className="d-flex gap-1">
                        <button type="button" className="btn btn-sm btn-success" onClick={() => decideNgoAssistanceResponse(resp.id, "accept").then(loadAll)}>Accept</button>
                        <button type="button" className="btn btn-sm btn-outline-danger" onClick={() => decideNgoAssistanceResponse(resp.id, "decline").then(loadAll)}>Decline</button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </section>
          ))}

          {activeThread && (
            <div className="card border-primary mt-3">
              <div className="card-header d-flex justify-content-between">
                <strong>Request #{activeThread} Messages</strong>
                <button type="button" className="btn-close btn-sm" onClick={() => setActiveThread(null)} />
              </div>
              <div className="card-body small" style={{ maxHeight: "240px", overflowY: "auto" }}>
                {messages.length === 0 ? <p className="text-muted mb-0">No messages yet.</p> : messages.map((m) => (
                  <div key={m.id} className="mb-2"><strong>{m.sender_name}:</strong> {m.body}</div>
                ))}
              </div>
              <form className="card-footer d-flex gap-2" onSubmit={handleSendMsg}>
                <input className="form-control form-control-sm" value={msgText} onChange={(e) => setMsgText(e.target.value)} placeholder="Type message..." />
                <button type="submit" className="btn btn-sm btn-primary">Send</button>
              </form>
            </div>
          )}
        </>
      )}

      {tab === "blood" && (
        <div className="row g-3">
          <div className="col-md-6">
            <section className="card h-100">
              <div className="card-header"><strong>Report Community Blood Requirement</strong></div>
              <form className="card-body row g-2" onSubmit={handleCommunityBloodReq}>
                <div className="col-4"><select className="form-select form-select-sm" value={reqBloodForm.blood_group} onChange={(e) => setReqBloodForm((p) => ({ ...p, blood_group: e.target.value }))}>{BLOOD_GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}</select></div>
                <div className="col-5"><select className="form-select form-select-sm" value={reqBloodForm.component_type} onChange={(e) => setReqBloodForm((p) => ({ ...p, component_type: e.target.value }))}>{COMPONENTS.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
                <div className="col-3"><input type="number" min="1" className="form-control form-control-sm" value={reqBloodForm.required_units} onChange={(e) => setReqBloodForm((p) => ({ ...p, required_units: e.target.value }))} /></div>
                <div className="col-12"><button type="submit" className="btn btn-sm btn-danger w-100">Notify Verified Blood Banks</button></div>
              </form>
            </section>
          </div>
          <div className="col-md-6">
            <section className="card h-100">
              <div className="card-header"><strong>Submit Unverified Availability Lead</strong></div>
              <form className="card-body row g-2" onSubmit={handleLead}>
                <div className="col-4"><select className="form-select form-select-sm" value={leadForm.blood_group} onChange={(e) => setLeadForm((p) => ({ ...p, blood_group: e.target.value }))}>{BLOOD_GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}</select></div>
                <div className="col-5"><select className="form-select form-select-sm" value={leadForm.component_type} onChange={(e) => setLeadForm((p) => ({ ...p, component_type: e.target.value }))}>{COMPONENTS.map((c) => <option key={c} value={c}>{c}</option>)}</select></div>
                <div className="col-3"><input type="number" min="0" className="form-control form-control-sm" value={leadForm.available_units} onChange={(e) => setLeadForm((p) => ({ ...p, available_units: e.target.value }))} /></div>
                <div className="col-12"><button type="submit" className="btn btn-sm btn-outline-warning w-100">Submit Unverified Lead</button></div>
              </form>
            </section>
          </div>
          <div className="col-12">
            <section className="card">
              <div className="card-header"><strong>Verified Blood-Bank Availability ({bloodAvail.length})</strong></div>
              <div className="table-responsive">
                <table className="table table-sm mb-0">
                  <thead><tr><th>Blood Bank</th><th>Group</th><th>Component</th><th>Units</th><th>Freshness</th><th>Contact</th></tr></thead>
                  <tbody>
                    {bloodAvail.length === 0 ? (
                      <tr><td colSpan="6" className="text-center text-muted">No confirmed blood-bank availability reported yet.</td></tr>
                    ) : bloodAvail.map((r) => (
                      <tr key={r.id}><td>{r.organization_name}</td><td><strong>{r.blood_group}</strong></td><td className="small">{r.component_type}</td><td>{r.available_units}</td><td><span className="badge bg-success">{r.freshness}</span></td><td className="small">{r.contact_phone || "—"}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </div>
      )}

      {tab === "camps" && (
        <>
          <section className="card mb-3">
            <div className="card-header"><strong>Publish Blood Drive / Camp</strong></div>
            <form className="card-body row g-2" onSubmit={handleCreateCamp}>
              <div className="col-md-4"><input required className="form-control form-control-sm" placeholder="Camp title" value={campForm.title} onChange={(e) => setCampForm((p) => ({ ...p, title: e.target.value }))} /></div>
              <div className="col-md-2"><select className="form-select form-select-sm" value={campForm.camp_type} onChange={(e) => setCampForm((p) => ({ ...p, camp_type: e.target.value }))}><option value="BLOOD_DRIVE">Blood Drive</option><option value="HEALTH_CAMP">Health Camp</option><option value="RELIEF_COORDINATION">Relief</option></select></div>
              <div className="col-md-3"><input required className="form-control form-control-sm" placeholder="Service area" value={campForm.service_area} onChange={(e) => setCampForm((p) => ({ ...p, service_area: e.target.value }))} /></div>
              <div className="col-md-2"><input type="date" className="form-control form-control-sm" value={campForm.event_date} onChange={(e) => setCampForm((p) => ({ ...p, event_date: e.target.value }))} /></div>
              <div className="col-md-1"><button type="submit" className="btn btn-sm btn-success w-100">Add</button></div>
            </form>
          </section>
          <section className="card">
            <div className="table-responsive">
              <table className="table table-sm mb-0">
                <thead><tr><th>Title</th><th>Type</th><th>NGO</th><th>Area</th><th>Date</th><th>Status</th></tr></thead>
                <tbody>
                  {camps.length === 0 ? <tr><td colSpan="6" className="text-center text-muted">No camps published yet.</td></tr> : camps.map((c) => (
                    <tr key={c.id}><td>{c.title}</td><td className="small">{c.camp_type}</td><td>{c.ngo_name}</td><td>{c.service_area}</td><td className="small">{c.event_date || "TBD"}</td><td><span className="badge bg-info text-dark">{c.status}</span></td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

export default NgoDashboard;
