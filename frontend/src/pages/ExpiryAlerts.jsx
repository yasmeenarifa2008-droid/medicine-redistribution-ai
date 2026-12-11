import { useEffect, useMemo, useState } from "react";
import { getExpiryAlerts } from "../services/api";

function getStatus(riskLevel) {
  const statuses = {
    expired: "Expired",
    critical: "Critical",
    high: "Expiring Soon",
    medium: "Monitor",
    low: "Safe",
  };
  return statuses[riskLevel] || "Unknown";
}

function ExpiryAlerts() {
  const [alerts, setAlerts] = useState([]);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("All");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadAlerts = async () => {
    setLoading(true);
    setError("");
    try {
      const response = await getExpiryAlerts();
      setAlerts(response.alerts);
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    getExpiryAlerts()
      .then((response) => {
        if (active) setAlerts(response.alerts);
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

  const filteredAlerts = useMemo(
    () =>
      alerts.filter((alert) => {
        const matchesSearch = `${alert.medicine_name} ${alert.batch_number}`
          .toLowerCase()
          .includes(search.toLowerCase());
        const status = getStatus(alert.risk_level);
        return matchesSearch && (filter === "All" || status === filter);
      }),
    [alerts, search, filter]
  );

  const count = (riskLevel) =>
    alerts.filter((alert) => alert.risk_level === riskLevel).length;

  return (
    <div className="expiry-page">
      <div className="expiry-heading">
        <div>
          <h2>Expiry Alerts</h2>
          <p>Monitor medicine expiry dates and identify records requiring attention.</p>
        </div>
        <button className="btn btn-outline-success" onClick={loadAlerts} disabled={loading}>
          Refresh
        </button>
      </div>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      <div className="expiry-summary">
        <div className="expiry-summary-card">
          <span>Total Records</span>
          <h3>{loading ? "—" : alerts.length}</h3>
        </div>
        <div className="expiry-summary-card critical">
          <span>Critical (7 Days)</span>
          <h3>{loading ? "—" : count("critical")}</h3>
        </div>
        <div className="expiry-summary-card warning">
          <span>Expiring Soon (30 Days)</span>
          <h3>{loading ? "—" : count("critical") + count("high")}</h3>
        </div>
        <div className="expiry-summary-card expired">
          <span>Expired</span>
          <h3>{loading ? "—" : count("expired")}</h3>
        </div>
      </div>

      <div className="expiry-table-card">
        <div className="expiry-table-heading">
          <h3>Medicine Expiry Details</h3>
          <div className="expiry-controls">
            <input
              type="search"
              className="form-control"
              placeholder="Search medicine or batch..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <select
              className="form-select"
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
            >
              <option value="All">All Status</option>
              <option value="Critical">Critical</option>
              <option value="Expiring Soon">Expiring Soon</option>
              <option value="Monitor">Monitor</option>
              <option value="Expired">Expired</option>
              <option value="Safe">Safe</option>
            </select>
          </div>
        </div>
        <div className="table-responsive">
          <table className="table expiry-table">
            <thead>
              <tr>
                <th>Medicine</th>
                <th>Batch Number</th>
                <th>Quantity</th>
                <th>Expiry Date</th>
                <th>Days Remaining</th>
                <th>Status</th>
                <th>Redistribution Review</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="7" className="text-center">Loading expiry alerts...</td></tr>
              ) : filteredAlerts.length ? (
                filteredAlerts.map((alert) => {
                  const status = getStatus(alert.risk_level);
                  return (
                    <tr key={alert.id}>
                      <td>{alert.medicine_name}</td>
                      <td>{alert.batch_number}</td>
                      <td>{alert.quantity}</td>
                      <td>{alert.expiry_date}</td>
                      <td>
                        {alert.days_remaining < 0
                          ? `${Math.abs(alert.days_remaining)} days ago`
                          : `${alert.days_remaining} days`}
                      </td>
                      <td>
                        <span className={`status-badge ${status.replace(" ", "-").toLowerCase()}`}>
                          {status}
                        </span>
                      </td>
                      <td>{alert.redistribution_review.replaceAll("_", " ")}</td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan="7" className="text-center">
                    {alerts.length ? "No matching batches found." : "No inventory batches to monitor."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="expiry-information">
        <h4>Expiry Status Guide</h4>
        <p><strong>Critical:</strong> Expiry is within 7 days.</p>
        <p><strong>Expiring Soon:</strong> Expiry is within 8–30 days.</p>
        <p><strong>Monitor:</strong> Expiry is within 31–90 days.</p>
        <p><strong>Expired:</strong> Expiry date has passed.</p>
        <p><strong>Note:</strong> Expiry alerts do not establish medicine suitability for redistribution. Review eligibility and storage history with a qualified person.</p>
      </div>
    </div>
  );
}

export default ExpiryAlerts;
