import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  getCurrentSpecialist,
  getIncomingSpecialistRequests,
  getSpecialistEngagements,
  loginSpecialist,
  logoutSpecialist,
  registerSpecialist,
  respondToSpecialistRequest,
  updateSpecialistProfile,
} from "../services/api";

function SpecialistPortal() {
  const [specialist, setSpecialist] = useState(null);
  const [mode, setMode] = useState("login");
  const [incoming, setIncoming] = useState([]);
  const [engagements, setEngagements] = useState([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loginForm, setLoginForm] = useState({ email: "", password: "" });
  const [regForm, setRegForm] = useState({
    full_name: "",
    email: "",
    password: "",
    medical_registration_number: "",
    registration_authority: "",
    specialty: "",
    subspecialty: "",
    qualifications: "",
    years_experience: "",
    city: "",
    contact_phone: "",
  });
  const [feeDraft, setFeeDraft] = useState({});

  const loadWorkspace = useCallback(async () => {
    try {
      const [me, inc, eng] = await Promise.all([
        getCurrentSpecialist(),
        getIncomingSpecialistRequests(),
        getSpecialistEngagements(),
      ]);
      setSpecialist(me);
      setIncoming(inc.requests || []);
      setEngagements(eng.engagements || []);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    if (!sessionStorage.getItem("specialist_access_token")) return;
    getCurrentSpecialist()
      .then((me) => {
        setSpecialist(me);
        return loadWorkspace();
      })
      .catch(() => sessionStorage.removeItem("specialist_access_token"));
  }, [loadWorkspace]);

  const handleLogin = async (e) => {
    e.preventDefault();
    setError("");
    try {
      const res = await loginSpecialist(loginForm);
      sessionStorage.setItem("specialist_access_token", res.access_token);
      setSpecialist(res.specialist);
      await loadWorkspace();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      const res = await registerSpecialist({
        ...regForm,
        years_experience: regForm.years_experience ? Number(regForm.years_experience) : null,
      });
      setNotice(res.message);
      setMode("login");
    } catch (err) {
      setError(err.message);
    }
  };

  const handleRespond = async (requestId, decision) => {
    setError("");
    setNotice("");
    try {
      await respondToSpecialistRequest(requestId, {
        decision,
        proposed_fee_amount: feeDraft[requestId] ? Number(feeDraft[requestId]) : null,
        availability_note: decision === "ACCEPTED" ? "Ready to assist" : null,
      });
      setNotice(`Response (${decision}) submitted for request #${requestId}.`);
      await loadWorkspace();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleAvailability = async (status) => {
    try {
      const updated = await updateSpecialistProfile({ availability_status: status });
      setSpecialist(updated);
      setNotice(`Availability updated to ${status}.`);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleLogout = async () => {
    try {
      await logoutSpecialist();
    } finally {
      sessionStorage.removeItem("specialist_access_token");
      setSpecialist(null);
    }
  };

  if (!specialist) {
    return (
      <div className="admin-login-page">
        <div className="admin-login-card" style={{ maxWidth: "520px" }}>
          <div className="admin-brand-mark">✚</div>
          <span className="admin-eyebrow">MEDCONNECT SPECIALIST PORTAL</span>
          <h1>{mode === "login" ? "Specialist Sign In" : "Specialist Registration"}</h1>
          <p className="small text-muted">
            Individual medical specialists coordinate emergency consultations with verified hospitals. Credentials require admin verification.
          </p>
          {error && <div className="auth-error">{error}</div>}
          {notice && <div className="alert alert-success py-2 small">{notice}</div>}

          {mode === "login" ? (
            <form onSubmit={handleLogin}>
              <div className="form-group-custom">
                <label>Email</label>
                <input type="email" required value={loginForm.email} onChange={(e) => setLoginForm((p) => ({ ...p, email: e.target.value }))} />
              </div>
              <div className="form-group-custom">
                <label>Password</label>
                <input type="password" required value={loginForm.password} onChange={(e) => setLoginForm((p) => ({ ...p, password: e.target.value }))} />
              </div>
              <button className="auth-submit-btn" type="submit">Sign In</button>
            </form>
          ) : (
            <form onSubmit={handleRegister} className="row g-2">
              <div className="col-6"><input required className="form-control form-control-sm" placeholder="Full Name" value={regForm.full_name} onChange={(e) => setRegForm((p) => ({ ...p, full_name: e.target.value }))} /></div>
              <div className="col-6"><input type="email" required className="form-control form-control-sm" placeholder="Email" value={regForm.email} onChange={(e) => setRegForm((p) => ({ ...p, email: e.target.value }))} /></div>
              <div className="col-6"><input required className="form-control form-control-sm" placeholder="Medical Reg. No." value={regForm.medical_registration_number} onChange={(e) => setRegForm((p) => ({ ...p, medical_registration_number: e.target.value }))} /></div>
              <div className="col-6"><input required className="form-control form-control-sm" placeholder="Reg. Authority" value={regForm.registration_authority} onChange={(e) => setRegForm((p) => ({ ...p, registration_authority: e.target.value }))} /></div>
              <div className="col-6"><input required className="form-control form-control-sm" placeholder="Specialty (e.g. Cardiology)" value={regForm.specialty} onChange={(e) => setRegForm((p) => ({ ...p, specialty: e.target.value }))} /></div>
              <div className="col-6"><input required className="form-control form-control-sm" placeholder="Qualifications (MD, DM...)" value={regForm.qualifications} onChange={(e) => setRegForm((p) => ({ ...p, qualifications: e.target.value }))} /></div>
              <div className="col-6"><input className="form-control form-control-sm" placeholder="City" value={regForm.city} onChange={(e) => setRegForm((p) => ({ ...p, city: e.target.value }))} /></div>
              <div className="col-6"><input type="password" minLength="8" required className="form-control form-control-sm" placeholder="Password (8+ chars)" value={regForm.password} onChange={(e) => setRegForm((p) => ({ ...p, password: e.target.value }))} /></div>
              <div className="col-12"><button className="auth-submit-btn" type="submit">Submit Registration</button></div>
            </form>
          )}

          <div className="mt-3 text-center small">
            <button type="button" className="btn btn-link btn-sm" onClick={() => setMode(mode === "login" ? "register" : "login")}>
              {mode === "login" ? "New specialist? Register here" : "Already registered? Sign in"}
            </button>
            <div><Link to="/login">Back to Organization Login</Link></div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <main className="admin-review-page">
      <header className="admin-review-header">
        <div>
          <span className="admin-eyebrow">SPECIALIST COORDINATION DASHBOARD</span>
          <h1>{specialist.full_name}</h1>
          <p>
            {specialist.specialty} · Reg: {specialist.medical_registration_number} ·{" "}
            <span className={`badge ${specialist.is_verified ? "bg-success" : "bg-warning text-dark"}`}>
              {specialist.verification_status}
            </span>
          </p>
        </div>
        <div className="admin-review-actions">
          <select className="form-select form-select-sm" value={specialist.availability_status} onChange={(e) => handleAvailability(e.target.value)}>
            <option value="AVAILABLE">AVAILABLE</option>
            <option value="ON_CALL">ON_CALL</option>
            <option value="BUSY">BUSY</option>
            <option value="UNAVAILABLE">UNAVAILABLE</option>
          </select>
          <button className="btn btn-outline-danger btn-sm" onClick={handleLogout}>Sign out</button>
        </div>
      </header>

      {error && <div className="alert alert-danger py-2">{error}</div>}
      {notice && <div className="alert alert-success py-2">{notice}</div>}

      {!specialist.is_verified && (
        <div className="alert alert-warning">
          Your credentials are <strong>{specialist.verification_status}</strong>. A platform administrator must verify your registration before you can view or respond to emergency requests.
        </div>
      )}

      <section className="card mb-3">
        <div className="card-header"><strong>Incoming Emergency Hospital Requests ({incoming.length})</strong></div>
        <div className="card-body">
          {incoming.length === 0 ? (
            <p className="text-muted mb-0">No matching emergency requests right now.</p>
          ) : incoming.map((r) => (
            <div key={r.id} className="border-bottom pb-2 mb-2 d-flex justify-content-between flex-wrap gap-2">
              <div>
                <strong>Req #{r.id} — {r.requesting_hospital_name}</strong>{" "}
                <span className="badge bg-danger">{r.emergency_level}</span>
                <div className="small text-muted">{r.assistance_type} · {r.consultation_mode} · {r.city}</div>
                <div className="small">{r.case_context}</div>
              </div>
              <div className="d-flex gap-1 align-items-center">
                <input type="number" min="0" placeholder="Fee (INR)" className="form-control form-control-sm" style={{ width: "100px" }} value={feeDraft[r.id] || ""} onChange={(e) => setFeeDraft((p) => ({ ...p, [r.id]: e.target.value }))} />
                <button className="btn btn-sm btn-success" onClick={() => handleRespond(r.id, "ACCEPTED")}>Accept</button>
                <button className="btn btn-sm btn-outline-secondary" onClick={() => handleRespond(r.id, "CLARIFICATION_REQUESTED")}>Clarify</button>
                <button className="btn btn-sm btn-outline-danger" onClick={() => handleRespond(r.id, "DECLINED")}>Decline</button>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="card">
        <div className="card-header"><strong>My Engagements &amp; Fee Status ({engagements.length})</strong></div>
        <div className="table-responsive">
          <table className="table table-sm mb-0">
            <thead><tr><th>Request</th><th>Hospital</th><th>Decision</th><th>Confirmed</th><th>Fee (Proposed/Agreed)</th><th>Payment Status</th></tr></thead>
            <tbody>
              {engagements.length === 0 ? (
                <tr><td colSpan="6" className="text-center text-muted">No engagements yet.</td></tr>
              ) : engagements.map((e) => (
                <tr key={e.response_id}>
                  <td>#{e.request_id} ({e.specialty})</td>
                  <td>{e.hospital_name}</td>
                  <td>{e.decision}</td>
                  <td>{e.hospital_confirmed ? "Yes" : "Pending"}</td>
                  <td>{e.proposed_fee_amount ?? "—"} / {e.agreed_fee_amount ?? "—"}</td>
                  <td><span className="badge bg-info text-dark">{e.payment_status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}

export default SpecialistPortal;
