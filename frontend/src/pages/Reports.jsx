
import { useMemo, useState } from "react";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  ArcElement,
  Title,
  Tooltip,
  Legend,
} from "chart.js";
import { Bar, Doughnut } from "react-chartjs-2";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  ArcElement,
  Title,
  Tooltip,
  Legend
);

// Illustrative frontend data only
const medicineData = [
  {
    id: 1,
    name: "Paracetamol",
    batch: "PCM101",
    quantity: 500,
    expiry: "2026-12-15",
    status: "Critical",
  },
  {
    id: 2,
    name: "Amoxicillin",
    batch: "AMX202",
    quantity: 300,
    expiry: "2027-01-15",
    status: "Safe",
  },
  {
    id: 3,
    name: "Cetirizine",
    batch: "CTZ303",
    quantity: 200,
    expiry: "2026-12-20",
    status: "Critical",
  },
  {
    id: 4,
    name: "Vitamin C",
    batch: "VTC404",
    quantity: 150,
    expiry: "2026-11-10",
    status: "Expired",
  },
  {
    id: 5,
    name: "Ibuprofen",
    batch: "IBU505",
    quantity: 100,
    expiry: "2026-12-12",
    status: "Critical",
  },
];

const redistributionData = [
  { status: "Pending", count: 5 },
  { status: "Approved", count: 8 },
  { status: "Rejected", count: 2 },
  { status: "Completed", count: 12 },
];

function Reports() {
  const [search, setSearch] = useState("");
  const [expiryFilter, setExpiryFilter] = useState("All");

  const totalMedicines = medicineData.length;

  const totalQuantity = medicineData.reduce(
    (total, item) => total + item.quantity,
    0
  );

  const expiredCount = medicineData.filter(
    (item) => item.status === "Expired"
  ).length;

  const criticalCount = medicineData.filter(
    (item) => item.status === "Critical"
  ).length;

  const safeCount = medicineData.filter(
    (item) => item.status === "Safe"
  ).length;

  const filteredData = useMemo(() => {
    return medicineData.filter((item) => {
      const matchesSearch =
        item.name.toLowerCase().includes(search.toLowerCase()) ||
        item.batch.toLowerCase().includes(search.toLowerCase());

      const matchesFilter =
        expiryFilter === "All" || item.status === expiryFilter;

      return matchesSearch && matchesFilter;
    });
  }, [search, expiryFilter]);

  const inventoryChart = {
    labels: medicineData.map((item) => item.name),
    datasets: [
      {
        label: "Medicine Quantity",
        data: medicineData.map((item) => item.quantity),
        backgroundColor: [
          "#3b82f6",
          "#10b981",
          "#f59e0b",
          "#8b5cf6",
          "#06b6d4",
        ],
        borderRadius: 6,
      },
    ],
  };

  const expiryChart = {
    labels: ["Safe", "Critical", "Expired"],
    datasets: [
      {
        data: [safeCount, criticalCount, expiredCount],
        backgroundColor: ["#10b981", "#f59e0b", "#ef4444"],
        borderWidth: 0,
      },
    ],
  };

  const requestChart = {
    labels: redistributionData.map((item) => item.status),
    datasets: [
      {
        label: "Redistribution Requests",
        data: redistributionData.map((item) => item.count),
        backgroundColor: [
          "#f59e0b",
          "#3b82f6",
          "#ef4444",
          "#10b981",
        ],
        borderRadius: 6,
      },
    ],
  };

  const downloadCSV = () => {
    const headers = [
      "Medicine Name",
      "Batch Number",
      "Quantity",
      "Expiry Date",
      "Expiry Status",
    ];

    const rows = filteredData.map((item) => [
      item.name,
      item.batch,
      item.quantity,
      item.expiry,
      item.status,
    ]);

    const csvContent = [headers, ...rows]
      .map((row) =>
        row
          .map((value) => `"${String(value).replace(/"/g, '""')}"`)
          .join(",")
      )
      .join("\n");

    const blob = new Blob([csvContent], {
      type: "text/csv;charset=utf-8;",
    });

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = "medicine-report.csv";
    link.click();

    URL.revokeObjectURL(url);
  };

  return (
    <div className="reports-page">
      <div className="page-heading">
        <div>
          <h2>Reports & Analytics</h2>
          <p>Analyze inventory, expiry status and redistribution activity.</p>
        </div>

        <button className="primary-btn" onClick={downloadCSV}>
          Download CSV
        </button>
      </div>

      <div className="reports-notice">
        <strong>Demo data:</strong> These reports use illustrative sample
        records. They are not live backend or operational healthcare data.
      </div>

      <div className="report-stats">
        <div className="report-stat">
          <span>Total Medicine Types</span>
          <h3>{totalMedicines}</h3>
        </div>

        <div className="report-stat">
          <span>Total Stock Quantity</span>
          <h3>{totalQuantity}</h3>
        </div>

        <div className="report-stat">
          <span>Critical Records</span>
          <h3>{criticalCount}</h3>
        </div>

        <div className="report-stat">
          <span>Expired Records</span>
          <h3>{expiredCount}</h3>
        </div>
      </div>

      <div className="reports-chart-grid">
        <div className="report-chart-card">
          <h3>Medicine Inventory Overview</h3>
          <p>Quantity available for each medicine in the sample data.</p>
          <div className="report-chart">
            <Bar
              data={inventoryChart}
              options={{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                  legend: { display: false },
                },
                scales: {
                  y: {
                    beginAtZero: true,
                  },
                },
              }}
            />
          </div>
        </div>

        <div className="report-chart-card">
          <h3>Expiry Status Analysis</h3>
          <p>Distribution of sample medicine records by expiry status.</p>
          <div className="report-doughnut">
            <Doughnut
              data={expiryChart}
              options={{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                  legend: {
                    position: "bottom",
                  },
                },
              }}
            />
          </div>
        </div>

        <div className="report-chart-card">
          <h3>Redistribution Statistics</h3>
          <p>Sample requests grouped by their current status.</p>
          <div className="report-chart">
            <Bar
              data={requestChart}
              options={{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                  legend: { display: false },
                },
                scales: {
                  y: {
                    beginAtZero: true,
                    ticks: {
                      precision: 0,
                    },
                  },
                },
              }}
            />
          </div>
        </div>
      </div>

      <div className="report-table-card">
        <div className="section-heading">
          <div>
            <h3>Medicine Report</h3>
            <p>Search and filter inventory records.</p>
          </div>
        </div>

        <div className="report-filters">
          <input
            type="text"
            placeholder="Search medicine or batch..."
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />

          <select
            value={expiryFilter}
            onChange={(event) => setExpiryFilter(event.target.value)}
          >
            <option value="All">All Expiry Statuses</option>
            <option value="Safe">Safe</option>
            <option value="Critical">Critical</option>
            <option value="Expired">Expired</option>
          </select>
        </div>

        <div className="table-container">
          <table className="report-table">
            <thead>
              <tr>
                <th>Medicine Name</th>
                <th>Batch Number</th>
                <th>Quantity</th>
                <th>Expiry Date</th>
                <th>Expiry Status</th>
              </tr>
            </thead>

            <tbody>
              {filteredData.length > 0 ? (
                filteredData.map((item) => (
                  <tr key={item.id}>
                    <td>{item.name}</td>
                    <td>{item.batch}</td>
                    <td>{item.quantity}</td>
                    <td>{item.expiry}</td>
                    <td>
                      <span
                        className={`report-status ${item.status.toLowerCase()}`}
                      >
                        {item.status}
                      </span>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan="5" className="empty-table">
                    No matching records found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export default Reports;
