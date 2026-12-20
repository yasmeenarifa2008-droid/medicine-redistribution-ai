import { useCallback, useEffect, useState } from "react";
import {
  adminLogin,
  downloadAdminCertificate,
  getCurrentAdmin,
  getAdminOrganizations,
  getPendingOrganizations,
  logoutAdmin,
  rejectOrganization,
  verifyOrganization,
} from "../services/api";

function AdminReview() {
  const [admin, setAdmin] = useState(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [organizations, setOrganizations] = useState([]);
  const [statusFilter, setStatusFilter] = useState("pending");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [busyOrganizationId, setBusyOrganizationId] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refreshOrganizations = useCallback(async (selectedStatus = "pending") => {
    setLoading(true);
    setError("");
    try {
      const result = selectedStatus === "pending"
        ? await getPendingOrganizations()
        : await getAdminOrganizations(selectedStatus);
      setOrganizations(result.organizations);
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
        return refreshOrganizations();
      })
      .catch(() => {
        sessionStorage.removeItem("admin_access_token");
      });
  }, [refreshOrganizations]);

  const handleLogin = async (event) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const result = await adminLogin({ email: email.trim(), password });
      sessionStorage.setItem("admin_access_token", result.access_token);
      setAdmin(result.admin);
      setPassword("");
      await refreshOrganizations();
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
    setBusyOrganizationId(organization.id);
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
      setBusyOrganizationId(null);
    }
  };

  const handleStatusChange = (status) => {
    setStatusFilter(status);
    setSearch("");
    setOrganizations([]);
    refreshOrganizations(status);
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
      organization.contact_email,
      organization.phone,
      organization.location,
    ]
      .filter(Boolean)
      .some((value) => value.toLowerCase().includes(search.trim().toLowerCase()))
  );

  if (!admin) {
    return (
      <div className="admin-login-page">
        <form className="admin-login-card" onSubmit={handleLogin}>
          <div className="admin-brand-mark">✚</div>
          <span className="admin-eyebrow">MEDCONNECT ADMINISTRATION</span>
          <h1>Organization review</h1>
          <p>Sign in with an administrator account to review registrations and documents.</p>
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
          <small>Admin access is provisioned by a founder; there is no public admin signup.</small>
        </form>
      </div>
    );
  }

  return (
    <main className="admin-review-page">
      <header className="admin-review-header">
        <div>
          <span className="admin-eyebrow">MEDCONNECT ADMINISTRATION</span>
          <h1>Organization directory</h1>
          <p>Review applications and contact verified or rejected partners.</p>
        </div>
        <div className="admin-review-actions">
          <span>{admin.display_name}</span>
          <button
            className="btn btn-outline-secondary"
            onClick={() => refreshOrganizations(statusFilter)}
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

      <div className="admin-organization-tabs" role="tablist" aria-label="Organization status">
        {[
          ["pending", "Pending"],
          ["verified", "Verified"],
          ["rejected", "Rejected"],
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
      <div className="admin-directory-search">
        <label className="visually-hidden" htmlFor="admin-organization-search">
          Search organizations
        </label>
        <input
          id="admin-organization-search"
          type="search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search name, type, email, phone, or location"
        />
        <button
          className="btn btn-outline-secondary"
          onClick={() => refreshOrganizations(statusFilter)}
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
                  <span className="admin-organization-type">{organization.organization_type}</span>
                  <h2>{organization.name}</h2>
                </div>
                <span className="profile-review-status">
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
                <div><dt>Address</dt><dd>{organization.location}</dd></div>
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
                      disabled={busyOrganizationId === organization.id}
                      onClick={() => handleDecision(organization, "verify")}
                    >
                      Verify organization
                    </button>
                    <button
                      className="btn btn-outline-danger"
                      disabled={busyOrganizationId === organization.id}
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
    </main>
  );
}

export default AdminReview;
