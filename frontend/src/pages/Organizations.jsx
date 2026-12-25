import { useCallback, useEffect, useState } from "react";
import { getOrganizations } from "../services/api";

function Organizations({ organization, onOpenConversation }) {
  const [organizations, setOrganizations] = useState([]);
  const [search, setSearch] = useState("");
  const [role, setRole] = useState("");
  const [location, setLocation] = useState("");
  const [offersOnly, setOffersOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadOrganizations = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await getOrganizations({
        search: search.trim() || undefined,
        role: role || undefined,
        location: location.trim() || undefined,
        has_offers: offersOnly ? true : undefined,
      });
      setOrganizations(response.organizations);
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  }, [search, role, location, offersOnly]);

  useEffect(() => {
    let active = true;
    getOrganizations({
      search: search.trim() || undefined,
      role: role || undefined,
      location: location.trim() || undefined,
      has_offers: offersOnly ? true : undefined,
    })
      .then((response) => {
        if (active) {
          setOrganizations(response.organizations);
          setError("");
        }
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
  }, [search, role, location, offersOnly]);

  return (
    <div className="reports-page">
      <div className="page-heading">
        <div>
          <h2>Verified Network Partners</h2>
          <p>Search verified pharmacies, hospitals, blood banks, and NGOs by location, role, and availability.</p>
        </div>
        <button className="btn btn-outline-success" onClick={loadOrganizations} disabled={loading}>
          Refresh
        </button>
      </div>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      <section className="report-table-card">
        <div className="report-filters mb-3">
          <input
            type="search"
            className="form-control"
            placeholder="Search organization name..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            className="form-select"
            value={role}
            onChange={(e) => setRole(e.target.value)}
          >
            <option value="">All roles</option>
            <option value="PHARMACY">Pharmacy</option>
            <option value="HOSPITAL">Hospital</option>
            <option value="BLOOD_BANK">Blood Bank</option>
            <option value="NGO">NGO</option>
          </select>
          <input
            type="search"
            className="form-control"
            placeholder="Filter by city/state/location..."
            value={location}
            onChange={(e) => setLocation(e.target.value)}
          />
          <label className="d-flex align-items-center gap-2 mb-0">
            <input
              type="checkbox"
              checked={offersOnly}
              onChange={(e) => setOffersOnly(e.target.checked)}
            />
            <span>With active offers</span>
          </label>
        </div>

        <div className="table-responsive">
          <table className="table">
            <thead>
              <tr>
                <th>Partner</th>
                <th>Role</th>
                <th>Location</th>
                <th>Offers</th>
                <th>Last Inventory Update</th>
                <th>Contact Details</th>
                <th>Status</th>
                <th>Message</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="8" className="text-center">Loading organizations...</td></tr>
              ) : organizations.length ? (
                organizations.map((org) => (
                  <tr key={org.id}>
                    <td>
                      <strong>{org.name}</strong>
                      <div className="small text-muted">ID #{org.id}</div>
                    </td>
                    <td>{org.role || org.organization_type}</td>
                    <td>
                      {org.location}
                      {(org.city || org.state) && (
                        <div className="small text-muted">
                          {[org.city, org.state, org.postal_code].filter(Boolean).join(", ")}
                        </div>
                      )}
                    </td>
                    <td>
                      {org.has_available_offers ? (
                        <span className="badge bg-info text-dark">Active offers</span>
                      ) : "—"}
                    </td>
                    <td>
                      {org.last_inventory_update
                        ? new Date(org.last_inventory_update).toLocaleDateString()
                        : "—"}
                    </td>
                    <td>
                      {org.contact_details_visible ? (
                        <div className="small">
                          {org.contact_person_name && <div>{org.contact_person_name}</div>}
                          <div>{org.contact_email || "—"}</div>
                          <div>{org.phone || "—"}</div>
                        </div>
                      ) : (
                        <span className="small text-muted">Revealed after match/request</span>
                      )}
                    </td>
                    <td><span className="organization-authorized">Verified</span></td>
                    <td>
                      {onOpenConversation && org.id !== organization?.id ? (
                        <button
                          type="button"
                          className="btn btn-sm btn-outline-success py-0"
                          onClick={() => onOpenConversation({ recipientOrgId: org.id })}
                        >
                          Message
                        </button>
                      ) : "—"}
                    </td>
                  </tr>
                ))
              ) : (
                <tr><td colSpan="8" className="text-center">No verified organizations match your filters.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      <div className="redistribution-notice mt-4">
        Official contact information is shared only with authorized partner organizations after an active match or redistribution request.
      </div>
    </div>
  );
}

export default Organizations;
