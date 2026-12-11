
import React from "react";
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

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend
);

const stats = [
  { title: "Total Medicines", value: "1,248", icon: "💊", color: "blue" },
  { title: "Expiring Soon", value: "86", icon: "⏳", color: "orange" },
  { title: "Expired Medicines", value: "24", icon: "⚠️", color: "red" },
  { title: "Redistribution Requests", value: "32", icon: "🔄", color: "green" },
];

const recentMedicines = [
  { name: "Paracetamol", batch: "PCM101", quantity: 500, expiry: "20 Dec 2026", status: "Expiring Soon" },
  { name: "Amoxicillin", batch: "AMX202", quantity: 300, expiry: "15 Jan 2027", status: "Safe" },
  { name: "Cetirizine", batch: "CTZ303", quantity: 200, expiry: "18 Dec 2026", status: "Expiring Soon" },
  { name: "Vitamin C", batch: "VTC404", quantity: 150, expiry: "10 Nov 2026", status: "Expired" },
];

const chartData = {
  labels: ["Jan", "Feb", "Mar", "Apr", "May", "Jun"],
  datasets: [
    {
      label: "Medicines Added",
      data: [120, 190, 150, 220, 180, 250],
      backgroundColor: "#269c91",
      borderRadius: 6,
    },
    {
      label: "Medicines Expiring",
      data: [30, 45, 25, 60, 40, 55],
      backgroundColor: "#f2a541",
      borderRadius: 6,
    },
  ],
};

const chartOptions = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: {
    legend: { position: "bottom" },
  },
};

function Dashboard() {
  return (
    <div className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <h2>Dashboard Overview</h2>
          <p>Monitor your medicine inventory and redistribution activities.</p>
        </div>
        <span className="dashboard-date">Healthcare Management</span>
      </div>

      <div className="stats-grid">
        {stats.map((item) => (
          <div className="stat-card" key={item.title}>
            <div>
              <p>{item.title}</p>
              <h2>{item.value}</h2>
            </div>
            <div className={`stat-icon ${item.color}`}>
              {item.icon}
            </div>
          </div>
        ))}
      </div>

      <div className="dashboard-grid">
        <section className="dashboard-card chart-card">
          <h3>Medicine Overview</h3>
          <p>Monthly inventory activity</p>
          <div className="chart-container">
            <Bar data={chartData} options={chartOptions} />
          </div>
        </section>

        <section className="dashboard-card alerts-card">
          <h3>Expiry Alerts</h3>
          <p>Medicines requiring attention</p>

          <div className="alert-item">
            <span className="alert-dot orange-dot"></span>
            <div>
              <strong>Paracetamol</strong>
              <small>Expiry: 20 Dec 2026</small>
            </div>
          </div>

          <div className="alert-item">
            <span className="alert-dot orange-dot"></span>
            <div>
              <strong>Cetirizine</strong>
              <small>Expiry: 18 Dec 2026</small>
            </div>
          </div>

          <div className="alert-item">
            <span className="alert-dot red-dot"></span>
            <div>
              <strong>Vitamin C</strong>
              <small>Expired: 10 Nov 2026</small>
            </div>
          </div>
        </section>
      </div>

      <section className="dashboard-card inventory-card">
        <div className="section-heading">
          <div>
            <h3>Recent Inventory</h3>
            <p>Overview of recently recorded medicines</p>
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
              {recentMedicines.map((medicine) => (
                <tr key={medicine.batch}>
                  <td>{medicine.name}</td>
                  <td>{medicine.batch}</td>
                  <td>{medicine.quantity}</td>
                  <td>{medicine.expiry}</td>
                  <td>
                    <span className={`status-badge ${medicine.status.replace(" ", "-").toLowerCase()}`}>
                      {medicine.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export default Dashboard;
