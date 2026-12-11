
import React, { useState } from "react";

function ExpiryAlerts() {
  const [medicines] = useState([
    {
      id: 1,
      name: "Paracetamol",
      batch: "PCM101",
      quantity: 500,
      expiry: "2026-12-15",
    },
    {
      id: 2,
      name: "Cetirizine",
      batch: "CTZ303",
      quantity: 200,
      expiry: "2026-12-20",
    },
    {
      id: 3,
      name: "Amoxicillin",
      batch: "AMX202",
      quantity: 300,
      expiry: "2027-01-15",
    },
    {
      id: 4,
      name: "Vitamin C",
      batch: "VTC404",
      quantity: 150,
      expiry: "2026-11-10",
    },
    {
      id: 5,
      name: "Ibuprofen",
      batch: "IBU505",
      quantity: 100,
      expiry: "2026-12-12",
    },
  ]);

  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("All");

  const today = new Date();
  today.setHours(0, 0, 0, 0);

  const getDaysRemaining = (expiry) => {
    const expiryDate = new Date(`${expiry}T00:00:00`);
    return Math.ceil(
      (expiryDate.getTime() - today.getTime()) /
      (1000 * 60 * 60 * 24)
    );
  };

  const getStatus = (expiry) => {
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

    const status = getStatus(medicine.expiry);

    const matchesFilter =
      filter === "All" || status === filter;

    return matchesSearch && matchesFilter;
  });

  const expiredCount = medicines.filter(
    (medicine) => getStatus(medicine.expiry) === "Expired"
  ).length;

  const criticalCount = medicines.filter(
    (medicine) => getStatus(medicine.expiry) === "Critical"
  ).length;

  const expiringCount = medicines.filter(
    (medicine) => getStatus(medicine.expiry) === "Expiring Soon"
  ).length;

  const safeCount = medicines.filter(
    (medicine) => getStatus(medicine.expiry) === "Safe"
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
              </tr>
            </thead>

            <tbody>
              {filteredMedicines.length > 0 ? (
                filteredMedicines.map((medicine) => {
                  const days = getDaysRemaining(medicine.expiry);
                  const status = getStatus(medicine.expiry);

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
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan="6" className="text-center">
                    No matching medicines found.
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
        <p><strong>Expired:</strong> Expiry date has passed.</p>
        <p><strong>Safe:</strong> More than 30 days remain.</p>
        <p><strong>Note:</strong> These are inventory alerts only. They do not establish medicine suitability for redistribution.</p>
      </div>
    </div>
  );
}

export default ExpiryAlerts;
