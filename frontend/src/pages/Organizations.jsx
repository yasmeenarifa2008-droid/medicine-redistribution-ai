import { useEffect, useState } from "react";
import { getOrganizations } from "../services/api";

function Organizations() {
  const [organizations, setOrganizations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadOrganizations = async () => {
    setLoading(true);
    setError("");
    try {
      const response = await getOrganizations();
      setOrganizations(response.organizations);
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    getOrganizations()
      .then((response) => {
        if (active) setOrganizations(response.organizations);
      })
      .catch((loadError) => {
        if (active) setError(loadError.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="reports-page">
      <div className="page-heading">
        <div>
          <h2>Verified Network Partners</h2>
          <p>Active pharmacies, NGOs, healthcare centers, and hospital pharmacies approved to participate.</p>
        </div>
        <button className="btn btn-outline-success" onClick={loadOrganizations} disabled={loading}>
          Refresh
        </button>
      </div>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      <section className="report-table-card">
        <div className="table-responsive">
          <table className="table">
            <thead>
              <tr>
                <th>Partner</th>
                <th>Type</th>
                <th>Location</th>
                <th>Contact Email</th>
                <th>Phone</th>
                <th>Verification</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="6" className="text-center">Loading organizations...</td></tr>
              ) : organizations.length ? (
                organizations.map((organization) => (
                  <tr key={organization.id}>
                    <td>{organization.name}</td>
                    <td>{organization.organization_type}</td>
                    <td>{organization.location}</td>
                    <td>{organization.contact_email || "—"}</td>
                    <td>{organization.phone || "—"}</td>
                    <td><span className="organization-authorized">Verified</span></td>
                  </tr>
                ))
              ) : (
                <tr><td colSpan="6" className="text-center">No verified organizations are available.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      <div className="redistribution-notice mt-4">
        New organizations register through the registration page and remain pending until an administrator verifies them.
      </div>
    </div>
  );
}

export default Organizations;
