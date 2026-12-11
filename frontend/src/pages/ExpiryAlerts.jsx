
import { useCallback, useEffect, useState } from "react";
import { getAgentTasks, getResponseList } from "../services/api";

function getText(item, keys, fallback = "Not available") {
  for (const key of keys) {
    if (item?.[key] !== undefined && item[key] !== null && item[key] !== "") {
      return item[key];
    }
  }

  return fallback;
}

function ExpiryAlerts() {
  const [medicines] = useState([
    {
      id: 1,
      name: "Paracetamol",
      batch: "PCM101",
      quantity: 500,
      expiry: "2026-12-15",
      recalled: false,
    },
    {
      id: 2,
      name: "Cetirizine",
      batch: "CTZ303",
      quantity: 200,
      expiry: "2026-12-20",
      recalled: false,
    },
    {
      id: 3,
      name: "Amoxicillin",
      batch: "AMX202",
      quantity: 300,
      expiry: "2027-01-15",
      recalled: false,
    },
    {
      id: 4,
      name: "Vitamin C",
      batch: "VTC404",
      quantity: 150,
      expiry: "2026-11-10",
      recalled: false,
    },
    {
      id: 5,
      name: "Ibuprofen",
      batch: "IBU505",
      quantity: 100,
      expiry: "2026-12-12",
      recalled: false,
    },
  ]);

  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("All");
  const [agentTasks, setAgentTasks] = useState([]);
  const [taskLoading, setTaskLoading] = useState(true);
  const [taskError, setTaskError] = useState("");

  const loadAgentTasks = useCallback(async () => {
    setTaskLoading(true);
    setTaskError("");

    try {
      const response = await getAgentTasks();
      const tasks = getResponseList(response, "tasks", "items");
      setAgentTasks(
        tasks.filter((task) => {
          const text = [
            getText(task, ["title", "name", "task"], ""),
            getText(task, ["description", "details", "message"], ""),
            getText(task, ["type"], ""),
          ]
            .join(" ")
            .toLowerCase();

          return (
            text.includes("expiry") ||
            text.includes("expiring") ||
            text.includes("recalled")
          );
        })
      );
    } catch (err) {
      setTaskError(err.message);
    } finally {
      setTaskLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(loadAgentTasks, 0);
    return () => window.clearTimeout(timer);
  }, [loadAgentTasks]);

  const today = new Date();
  today.setHours(0, 0, 0, 0);

  const getDaysRemaining = (expiry) => {
    const expiryDate = new Date(`${expiry}T00:00:00`);
    return Math.ceil(
      (expiryDate.getTime() - today.getTime()) /
      (1000 * 60 * 60 * 24)
    );
  };

  const getStatus = (expiry, recalled = false) => {
    if (recalled) return "Recalled";

    const days = getDaysRemaining(expiry);

    if (days < 0) return "Expired";
    if (days <= 7) return "Critical";
    if (days <= 30) return "Expiring Soon";

    return "Safe";
  };

  const filteredMedicines = medicines.filter((medicine) => {
    const matchesSearch = medicine.name
      .toLowerCase()
      .includes(search.toLowerCase());

    const status = getStatus(medicine.expiry, medicine.recalled);

    const matchesFilter =
      filter === "All" || status === filter;

    return matchesSearch && matchesFilter;
  });

  const expiredCount = medicines.filter(
    (medicine) => getStatus(medicine.expiry, medicine.recalled) === "Expired"
  ).length;

  const criticalCount = medicines.filter(
    (medicine) => getStatus(medicine.expiry, medicine.recalled) === "Critical"
  ).length;

  const expiringCount = medicines.filter(
    (medicine) =>
      getStatus(medicine.expiry, medicine.recalled) === "Expiring Soon"
  ).length;

  const recalledCount = medicines.filter(
    (medicine) =>
      getStatus(medicine.expiry, medicine.recalled) === "Recalled"
  ).length;

  return (
    <div className="expiry-page">
      <div className="expiry-heading">
        <div>
          <h2>Expiry Alerts</h2>
          <p>Monitor medicine expiry dates and identify records requiring attention.</p>
        </div>
      </div>

      <div className="expiry-summary">
        <div className="expiry-summary-card">
          <span>Total Records</span>
          <h3>{medicines.length}</h3>
        </div>

        <div className="expiry-summary-card critical">
          <span>Critical (7 Days)</span>
          <h3>{criticalCount}</h3>
        </div>

        <div className="expiry-summary-card warning">
          <span>Expiring Soon (30 Days)</span>
          <h3>{expiringCount}</h3>
        </div>

        <div className="expiry-summary-card expired">
          <span>Expired</span>
          <h3>{expiredCount}</h3>
        </div>

        <div className="expiry-summary-card expired">
          <span>Recalled</span>
          <h3>{recalledCount}</h3>
        </div>
      </div>

      <div className="expiry-table-card">
        <div className="expiry-table-heading">
          <h3>Medicine Expiry Details</h3>

          <div className="expiry-controls">
            <input
              type="text"
              className="form-control"
              placeholder="Search medicine..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />

            <select
              className="form-select"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="All">All Status</option>
              <option value="Critical">Critical</option>
              <option value="Expiring Soon">Expiring Soon</option>
              <option value="Expired">Expired</option>
              <option value="Recalled">Recalled</option>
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
                <th>Redistribution Eligibility</th>
              </tr>
            </thead>

            <tbody>
              {filteredMedicines.length > 0 ? (
                filteredMedicines.map((medicine) => {
                  const days = getDaysRemaining(medicine.expiry);
                  const status = getStatus(
                    medicine.expiry,
                    medicine.recalled
                  );

                  return (
                    <tr key={medicine.id}>
                      <td>{medicine.name}</td>
                      <td>{medicine.batch}</td>
                      <td>{medicine.quantity}</td>
                      <td>{medicine.expiry}</td>

                      <td>
                        {days < 0
                          ? `${Math.abs(days)} days ago`
                          : `${days} days`}
                      </td>

                      <td>
                        <span
                          className={`status-badge ${
                            status.replace(" ", "-").toLowerCase()
                          }`}
                        >
                          {status}
                        </span>
                      </td>

                      <td>
                        {status === "Expired" || status === "Recalled"
                          ? "Ineligible"
                          : status === "Safe"
                            ? "Eligible if verified"
                            : "Review required"}
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan="7" className="text-center">
                    No matching medicines found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="expiry-table-card">
          <div className="expiry-table-heading">
            <h3>Agent-Generated Expiry Tasks</h3>
          </div>

          {taskError && (
            <div className="page-alert error" role="alert">
              {taskError}
            </div>
          )}

          {taskLoading ? (
            <div className="page-loading">Loading agent expiry tasks...</div>
          ) : agentTasks.length === 0 ? (
            <div className="empty-state">No expiry tasks were returned by the agent.</div>
          ) : (
            <div className="activity-list">
              {agentTasks.map((task, index) => (
                <div className="activity-item" key={task.id || task.task_id || index}>
                  <strong>{getText(task, ["title", "name", "task"])}</strong>
                  <p>{getText(task, ["description", "details", "message"], "")}</p>
                  <small>{getText(task, ["status", "state"], "Pending")}</small>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="expiry-information">
        <h4>Expiry Status Guide</h4>
        <p><strong>Critical:</strong> Expiry is within 7 days.</p>
        <p><strong>Expiring Soon:</strong> Expiry is within 8–30 days.</p>
        <p><strong>Expired:</strong> Expiry date has passed.</p>
        <p><strong>Recalled:</strong> Stock is ineligible for borrowing or lending.</p>
        <p><strong>Safe:</strong> More than 30 days remain.</p>
        <p><strong>Note:</strong> These are inventory alerts only. They do not establish medicine suitability for redistribution.</p>
      </div>
    </div>
  );
}

export default ExpiryAlerts;
