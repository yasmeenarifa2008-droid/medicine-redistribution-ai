import { useEffect, useState } from "react";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend,
} from "chart.js";
import { Bar } from "react-chartjs-2";
import {
  getExpiryAlerts,
  getInventory,
  getRedistributionRequests,
} from "../services/api";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend
);

function getStatus(daysRemaining) {
  if (daysRemaining < 0) return "Expired";
  if (daysRemaining <= 7) return "Critical";
  if (daysRemaining <= 30) return "Expiring Soon";
  if (daysRemaining <= 90) return "Monitor";
  return "Safe";
}

function Dashboard() {
  const [inventory, setInventory] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [requests, setRequests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadDashboard = async () => {
    setLoading(true);
    setError("");
    try {
      const [inventoryResponse, alertResponse, requestResponse] =
        await Promise.all([
          getInventory(),
          getExpiryAlerts(),
          getRedistributionRequests(),
        ]);
      setInventory(inventoryResponse);
      setAlerts(alertResponse.alerts);
      setRequests(requestResponse.requests);
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [inventoryResponse, alertResponse, requestResponse] =
          await Promise.all([
            getInventory(),
            getExpiryAlerts(),
            getRedistributionRequests(),
          ]);
        if (!active) return;
        setInventory(inventoryResponse);
        setAlerts(alertResponse.alerts);
        setRequests(requestResponse.requests);
      } catch (loadError) {
        if (active) setError(loadError.message);
      } finally {
        if (active) setLoading(false);
      }
    };
    load();
    return () => {
      active = false;
    };
  }, []);

  const stats = [
    { title: "Inventory Batches", value: inventory.length, icon: "💊", color: "blue" },
    {
      title: "Expiring Soon",
      value: alerts.filter((item) => ["critical", "high"].includes(item.risk_level)).length,
      icon: "⏳",
      color: "orange",
    },
    {
      title: "Expired Medicines",
      value: alerts.filter((item) => item.risk_level === "expired").length,
      icon: "⚠️",
      color: "red",
    },
    { title: "Redistribution Requests", value: requests.length, icon: "🔄", color: "green" },
  ];

  const chartData = {
    labels: inventory.slice(0, 8).map((item) => item.medicine_name),
    datasets: [
      {
        label: "Available quantity",
        data: inventory.slice(0, 8).map((item) => item.quantity),
        backgroundColor: "#269c91",
        borderRadius: 6,
      },
    ],
  };

  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { position: "bottom" } },
    scales: { y: { beginAtZero: true } },
  };

  return (
    <div className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <h2>Dashboard Overview</h2>
          <p>Monitor your medicine inventory and redistribution activities.</p>
        </div>
        <button className="btn btn-outline-success" onClick={loadDashboard} disabled={loading}>
          Refresh
        </button>
      </div>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      <div className="stats-grid">
        {stats.map((item) => (
          <div className="stat-card" key={item.title}>
            <div>
              <p>{item.title}</p>
              <h2>{loading ? "—" : item.value}</h2>
            </div>
            <div className={`stat-icon ${item.color}`}>{item.icon}</div>
          </div>
        ))}
      </div>

      <div className="dashboard-grid">
        <section className="dashboard-card chart-card">
          <h3>Medicine Overview</h3>
          <p>Available stock by medicine in your organization</p>
          <div className="chart-container">
            {loading ? (
              <p>Loading inventory...</p>
            ) : inventory.length ? (
              <Bar data={chartData} options={chartOptions} />
            ) : (
              <p>No inventory batches yet. Add a batch to see your stock.</p>
            )}
          </div>
        </section>

        <section className="dashboard-card alerts-card">
          <h3>Expiry Alerts</h3>
          <p>Inventory batches requiring attention</p>
          {loading ? (
            <p>Loading expiry alerts...</p>
          ) : alerts.filter((item) => item.risk_level !== "low").length ? (
            alerts
              .filter((item) => item.risk_level !== "low")
              .slice(0, 5)
              .map((item) => (
                <div className="alert-item" key={item.id}>
                  <span className={`alert-dot ${item.risk_level === "expired" || item.risk_level === "critical" ? "red-dot" : "orange-dot"}`}></span>
                  <div>
                    <strong>{item.medicine_name}</strong>
                    <small>
                      {item.risk_level === "expired"
                        ? `Expired ${Math.abs(item.days_remaining)} days ago`
                        : `Expires in ${item.days_remaining} days`}
                    </small>
                  </div>
                </div>
              ))
          ) : (
            <p>No expiry alerts for your inventory.</p>
          )}
        </section>
      </div>

      <section className="dashboard-card inventory-card">
        <div className="section-heading">
          <div>
            <h3>Recent Inventory</h3>
            <p>Most recently recorded medicine batches</p>
          </div>
        </div>

        <div className="table-responsive">
          <table className="table dashboard-table">
            <thead>
              <tr>
                <th>Medicine Name</th>
                <th>Batch Number</th>
                <th>Quantity</th>
                <th>Expiry Date</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="5" className="text-center">Loading inventory...</td></tr>
              ) : inventory.length ? (
                inventory.slice(-5).reverse().map((medicine) => {
                  const days = alerts.find((item) => item.id === medicine.id)?.days_remaining ?? 999;
                  const status = getStatus(days);
                  return (
                    <tr key={medicine.id}>
                      <td>{medicine.medicine_name}</td>
                      <td>{medicine.batch_number}</td>
                      <td>{medicine.quantity}</td>
                      <td>{medicine.expiry_date}</td>
                      <td>
                        <span className={`status-badge ${status.replace(" ", "-").toLowerCase()}`}>
                          {status}
                        </span>
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr><td colSpan="5" className="text-center">No inventory batches found.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export default Dashboard;
