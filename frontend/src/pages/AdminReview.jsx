import { useCallback, useEffect, useState } from "react";
import {
  adminLogin,
  approveAdminBatchOffer,
  downloadAdminCertificate,
  getAdminAuditLogs,
  getAdminOrganizations,
  getAdminPendingOffers,
  getAdminPendingSpecialists,
  getCurrentAdmin,
  getPendingOrganizations,
  logoutAdmin,
  rejectAdminBatchOffer,
  rejectAdminSpecialist,
  rejectOrganization,
  verifyAdminSpecialist,
  verifyOrganization,
} from "../services/api";

function AdminReview() {
  const [admin, setAdmin] = useState(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [organizations, setOrganizations] = useState([]);
  const [pendingOffers, setPendingOffers] = useState([]);
  const [pendingSpecialists, setPendingSpecialists] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [statusFilter, setStatusFilter] = useState("pending");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refreshTab = useCallback(async (selectedTab = "pending") => {
    setLoading(true);
    setError("");
    try {
      if (selectedTab === "pending") {
        const result = await getPendingOrganizations();
        setOrganizations(result.organizations);
      } else if (selectedTab === "verified" || selectedTab === "rejected") {
        const result = await getAdminOrganizations(selectedTab);
        setOrganizations(result.organizations);
      } else if (selectedTab === "offers") {
        const result = await getAdminPendingOffers();
        setPendingOffers(result.offers || []);
      } else if (selectedTab === "specialists") {
        const result = await getAdminPendingSpecialists();
        setPendingSpecialists(result.specialists || []);
      } else if (selectedTab === "audit") {
        const result = await getAdminAuditLogs({ limit: 100 });
        setAuditLogs(result.logs || []);
      }
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!sessionStorage.getItem("admin_access_token")) return;
    getCurrentAdmin()
      .then((currentAdmin) => {
        setAdmin(currentAdmin);
        return refreshTab("pending");
      })
      .catch(() => {
        sessionStorage.removeItem("admin_access_token");
      });
  }, [refreshTab]);

  const handleLogin = async (event) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const result = await adminLogin({ email: email.trim(), password });
      sessionStorage.setItem("admin_access_token", result.access_token);
      setAdmin(result.admin);
      setPassword("");
      await refreshTab("pending");
    } catch (loginError) {
      setError(loginError.message);
    } finally {
      setLoading(false);
    }
  };

  const handleDecision = async (organization, decision) => {
    if (
      decision === "reject" &&
      !window.confirm(`Reject ${organization.name}'s registration?`)
    ) {
      return;
    }
    setBusyId(organization.id);
    setError("");
    setNotice("");
    try {
      if (decision === "verify") {
        await verifyOrganization(organization.id);
        setNotice(`${organization.name} has been verified.`);
      } else {
        await rejectOrganization(organization.id);
        setNotice(`${organization.name}'s registration was rejected.`);
      }
      setOrganizations((current) =>
        current.filter((item) => item.id !== organization.id)
      );
    } catch (decisionError) {
      setError(decisionError.message);
    } finally {
      setBusyId(null);
    }
  };

  const handleOfferDecision = async (batchId, decision) => {
    setBusyId(batchId);
    setError("");
    setNotice("");
    try {
      if (decision === "approve") {
        await approveAdminBatchOffer(batchId);
        setNotice(`Batch #${batchId} offer approved and listed for verified partners.`);
      } else {
        await rejectAdminBatchOffer(batchId);
        setNotice(`Batch #${batchId} offer rejected.`);
      }
      setPendingOffers((prev) => prev.filter((item) => item.batch_id !== batchId));
    } catch (offerError) {
      setError(offerError.message);
    } finally {
      setBusyId(null);
    }
  };

  const handleSpecialistDecision = async (specialistId, decision) => {
    setBusyId(specialistId);
    setError("");
    setNotice("");
    try {
      if (decision === "verify") {
        await verifyAdminSpecialist(specialistId);
        setNotice(`Specialist #${specialistId} credentials verified.`);
      } else {
        await rejectAdminSpecialist(specialistId);
        setNotice(`Specialist #${specialistId} rejected.`);
      }
      setPendingSpecialists((prev) => prev.filter((s) => s.id !== specialistId));
    } catch (spError) {
      setError(spError.message);
    } finally {
      setBusyId(null);
    }
  };

  const handleStatusChange = (status) => {
    setStatusFilter(status);
    setSearch("");
    setError("");
    setNotice("");
    refreshTab(status);
  };

  const handleDownload = async (organization, certificate) => {
    setError("");
    try {
      await downloadAdminCertificate(organization.id, certificate);
    } catch (downloadError) {
      setError(downloadError.message);
    }
  };

  const handleLogout = async () => {
    try {
      await logoutAdmin();
    } catch (logoutError) {
      setError(logoutError.message);
    } finally {
      sessionStorage.removeItem("admin_access_token");
      setAdmin(null);
      setOrganizations([]);
      setPendingOffers([]);
      setAuditLogs([]);
    }
  };

  const mapUrl = (organization) => {
    if (organization.latitude == null || organization.longitude == null) return "";
    return `https://www.openstreetmap.org/?mlat=${organization.latitude}&mlon=${organization.longitude}#map=16/${organization.latitude}/${organization.longitude}`;
  };

  const visibleOrganizations = organizations.filter((organization) =>
    [
      organization.name,
      organization.organization_type,
      organization.role,
      organization.contact_email,
      organization.phone,
      organization.location,
      organization.city,
      organization.state,
    ]
      .filter(Boolean)
      .some((value) => value.toLowerCase().includes(search.trim().toLowerCase()))
  );

  if (!admin) {
    return (
      <div className="admin-login-page">
        <form className="admin-login-card" onSubmit={handleLogin}>
          <div className="admin-brand-mark">✚</div>
          <span className="admin-eyebrow">MEDCONNECT PLATFORM ADMIN</span>
          <h1>Administration portal</h1>
          <p>Sign in with a platform administrator account to verify organizations, review offers, and monitor audit logs.</p>
          {error && <div className="auth-error" role="alert">{error}</div>}
          <div className="form-group-custom">
            <label htmlFor="admin-email">Administrator email</label>
            <input
              id="admin-email"
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
          </div>
          <div className="form-group-custom">
            <label htmlFor="admin-password">Password</label>
            <input
              id="admin-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </div>
          <button className="auth-submit-btn" type="submit" disabled={loading}>
            {loading ? "Signing in..." : "Sign in"}
          </button>
          <small>Admin access is provisioned securely; there is no public admin signup.</small>
        </form>
      </div>
    );
  }

  return (
    <main className="admin-review-page">
      <header className="admin-review-header">
        <div>
          <span className="admin-eyebrow">MEDCONNECT PLATFORM ADMIN</span>
          <h1>Administration dashboard</h1>
          <p>Manage organization verification, surplus offer reviews, and platform audit logs.</p>
        </div>
        <div className="admin-review-actions">
          <span>{admin.display_name}</span>
          <button
            className="btn btn-outline-secondary"
            onClick={() => refreshTab(statusFilter)}
          >
            Refresh
          </button>
          <button className="btn btn-outline-danger" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}</div>}

      <div className="admin-organization-tabs" role="tablist" aria-label="Admin sections">
        {[
          ["pending", "Pending Orgs"],
          ["verified", "Verified Orgs"],
          ["rejected", "Rejected Orgs"],
          ["offers", "Pending Offers"],
          ["specialists", "Specialists"],
          ["audit", "Audit Logs"],
        ].map(([status, label]) => (
          <button
            type="button"
            role="tab"
            aria-selected={statusFilter === status}
            className={statusFilter === status ? "active" : ""}
            key={status}
            onClick={() => handleStatusChange(status)}
          >
            {label}
          </button>
        ))}
      </div>

      {statusFilter === "offers" ? (
        loading ? (
          <p className="profile-state">Loading pending offers...</p>
        ) : pendingOffers.length === 0 ? (
          <section className="admin-empty-state">
            <h2>No pending surplus offers</h2>
            <p>Offers submitted by pharmacies and hospitals will appear here for review.</p>
          </section>
        ) : (
          <div className="admin-organization-list">
            {pendingOffers.map((offer) => (
              <article className="admin-organization-card" key={offer.batch_id}>
                <div className="admin-organization-heading">
                  <div>
                    <span className="admin-organization-type">
                      {offer.organization_name} ({offer.organization_is_verified ? "Verified" : "Unverified"})
                    </span>
                    <h2>{offer.medicine_name} — Batch {offer.batch_number}</h2>
                  </div>
                  <span className="profile-review-status">Pending review</span>
                </div>
                <dl className="admin-organization-details">
                  <div><dt>Offered Quantity</dt><dd>{offer.offered_quantity} units</dd></div>
                  <div><dt>Total In Stock</dt><dd>{offer.quantity} units</dd></div>
                  <div><dt>Expiry Date</dt><dd>{offer.expiry_date}</dd></div>
                </dl>
                <div className="admin-organization-actions">
                  <button
                    className="btn btn-success"
                    disabled={busyId === offer.batch_id || !offer.organization_is_verified}
                    onClick={() => handleOfferDecision(offer.batch_id, "approve")}
                  >
                    Approve offer
                  </button>
                  <button
                    className="btn btn-outline-danger"
                    disabled={busyId === offer.batch_id}
                    onClick={() => handleOfferDecision(offer.batch_id, "reject")}
                  >
                    Reject offer
                  </button>
                </div>
              </article>
            ))}
          </div>
        )
      ) : statusFilter === "specialists" ? (
        loading ? (
          <p className="profile-state">Loading pending specialists...</p>
        ) : pendingSpecialists.length === 0 ? (
          <section className="admin-empty-state">
            <h2>No pending specialist applications</h2>
            <p>Individual specialists awaiting credential review will appear here.</p>
          </section>
        ) : (
          <div className="admin-organization-list">
            {pendingSpecialists.map((sp) => (
              <article className="admin-organization-card" key={sp.id}>
                <div className="admin-organization-heading">
                  <div>
                    <span className="admin-organization-type">{sp.specialty} · {sp.qualifications}</span>
                    <h2>{sp.full_name}</h2>
                  </div>
                  <span className="profile-review-status">{sp.verification_status}</span>
                </div>
                <dl className="admin-organization-details">
                  <div><dt>Registration No.</dt><dd>{sp.medical_registration_number}</dd></div>
                  <div><dt>Authority</dt><dd>{sp.registration_authority}</dd></div>
                  <div><dt>Hospital Affiliation</dt><dd>{sp.hospital_name || "Independent"}</dd></div>
                  <div><dt>City</dt><dd>{sp.city || "—"}</dd></div>
                </dl>
                <div className="admin-organization-actions">
                  <button className="btn btn-success" disabled={busyId === sp.id} onClick={() => handleSpecialistDecision(sp.id, "verify")}>Verify specialist</button>
                  <button className="btn btn-outline-danger" disabled={busyId === sp.id} onClick={() => handleSpecialistDecision(sp.id, "reject")}>Reject</button>
                </div>
              </article>
            ))}
          </div>
        )
      ) : statusFilter === "audit" ? (
        <section className="report-table-card">
          <div className="table-responsive">
            <table className="table table-sm">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>Entity</th>
                  <th>Summary</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr><td colSpan="5" className="text-center">Loading audit logs...</td></tr>
                ) : auditLogs.length ? (
                  auditLogs.map((log) => (
                    <tr key={log.id}>
                      <td>{log.created_at ? new Date(log.created_at).toLocaleString() : "—"}</td>
                      <td>{log.actor_type}{log.actor_role ? ` (${log.actor_role})` : ""}</td>
                      <td><code>{log.action}</code></td>
                      <td>{log.entity_type}{log.entity_id ? ` #${log.entity_id}` : ""}</td>
                      <td>{log.summary}</td>
                    </tr>
                  ))
                ) : (
                  <tr><td colSpan="5" className="text-center">No audit events recorded yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      ) : (
        <>
          <div className="admin-directory-search">
            <label className="visually-hidden" htmlFor="admin-organization-search">
              Search organizations
            </label>
            <input
              id="admin-organization-search"
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search name, role, email, phone, or location"
            />
            <button
              className="btn btn-outline-secondary"
              onClick={() => refreshTab(statusFilter)}
              disabled={loading}
            >
              Refresh
            </button>
          </div>

          {loading && organizations.length === 0 ? (
            <p className="profile-state">Loading {statusFilter} organizations...</p>
          ) : visibleOrganizations.length === 0 ? (
            <section className="admin-empty-state">
              <h2>
                {organizations.length
                  ? "No organizations match your search"
                  : `No ${statusFilter} organizations`}
              </h2>
              <p>
                {statusFilter === "pending"
                  ? "New applications will appear here for review."
                  : `Organizations in the ${statusFilter} list will appear here.`}
              </p>
            </section>
          ) : (
            <div className="admin-organization-list">
              {visibleOrganizations.map((organization) => (
                <article className="admin-organization-card" key={organization.id}>
                  <div className="admin-organization-heading">
                    <div>
                      <span className="admin-organization-type">
                        {organization.role || organization.organization_type} · ID #{organization.id}
                      </span>
                      <h2>{organization.name}</h2>
                    </div>
                    <span className={`profile-review-status ${organization.is_verified ? "verified" : ""}`}>
                      {statusFilter === "pending"
                        ? "Pending review"
                        : statusFilter === "verified" ? "Verified" : "Rejected"}
                    </span>
                  </div>
                  <dl className="admin-organization-details">
                    <div>
                      <dt>Email</dt>
                      <dd>
                        {organization.contact_email
                          ? <a href={`mailto:${encodeURIComponent(organization.contact_email)}`}>{organization.contact_email}</a>
                          : "Not provided"}
                      </dd>
                    </div>
                    <div>
                      <dt>Phone</dt>
                      <dd>
                        {organization.phone
                          ? <a href={`tel:${organization.phone.replace(/[^\d+]/g, "")}`}>{organization.phone}</a>
                          : "Not provided"}
                      </dd>
                    </div>
                    <div>
                      <dt>Contact Person</dt>
                      <dd>
                        {organization.contact_person_name
                          ? `${organization.contact_person_name}${organization.contact_designation ? ` (${organization.contact_designation})` : ""}`
                          : "Not provided"}
                      </dd>
                    </div>
                    <div><dt>Address</dt><dd>{organization.location}</dd></div>
                    <div>
                      <dt>Operating Hours</dt>
                      <dd>{organization.operating_hours || "Not provided"}</dd>
                    </div>
                    <div>
                      <dt>Map location</dt>
                      <dd>
                        {mapUrl(organization)
                          ? <a href={mapUrl(organization)} target="_blank" rel="noreferrer">View map pin</a>
                          : "Coordinates not provided"}
                      </dd>
                    </div>
                  </dl>
                  {statusFilter === "pending" && (
                    <>
                      <div className="admin-certificates">
                        <strong>Verification certificates</strong>
                        {organization.certificates.length ? (
                          <ul>
                            {organization.certificates.map((certificate) => (
                              <li key={certificate.id}>
                                <span>{certificate.filename}</span>
                                <button
                                  className="btn btn-sm btn-outline-primary"
                                  type="button"
                                  onClick={() => handleDownload(organization, certificate)}
                                >
                                  Download private file
                                </button>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p>No certificates were submitted.</p>
                        )}
                      </div>
                      <div className="admin-organization-actions">
                        <button
                          className="btn btn-success"
                          disabled={busyId === organization.id}
                          onClick={() => handleDecision(organization, "verify")}
                        >
                          Verify organization
                        </button>
                        <button
                          className="btn btn-outline-danger"
                          disabled={busyId === organization.id}
                          onClick={() => handleDecision(organization, "reject")}
                        >
                          Reject registration
                        </button>
                      </div>
                    </>
                  )}
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </main>
  );
}

export default AdminReview;
