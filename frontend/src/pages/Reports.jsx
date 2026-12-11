import { useCallback, useEffect, useMemo, useState } from "react";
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
import {
  getAgentTasks,
  getBorrowingAgreements,
  getBorrowingRequests,
  getResponseList,
} from "../services/api";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  ArcElement,
  Title,
  Tooltip,
  Legend
);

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
];

function getText(item, keys, fallback = "Not available") {
  for (const key of keys) {
    if (item?.[key] !== undefined && item[key] !== null && item[key] !== "") {
      return item[key];
    }
  }

  return fallback;
}

function Reports() {
  const [search, setSearch] = useState("");
  const [expiryFilter, setExpiryFilter] = useState("All");
  const [requests, setRequests] = useState([]);
  const [agreements, setAgreements] = useState([]);
  const [agentTasks, setAgentTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadReports = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const [requestResponse, agreementResponse, taskResponse] =
        await Promise.all([
          getBorrowingRequests(),
          getBorrowingAgreements(),
          getAgentTasks(),
        ]);

      setRequests(getResponseList(requestResponse, "requests", "items"));
      setAgreements(
        getResponseList(agreementResponse, "agreements", "items")
      );
      setAgentTasks(getResponseList(taskResponse, "tasks", "items"));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(loadReports, 0);
    return () => window.clearTimeout(timer);
  }, [loadReports]);

  const borrowingRequests = requests.filter((request) => {
    const type = getText(
      request,
      ["request_type", "direction", "type"],
      ""
    )
      .toString()
      .toLowerCase();

    return !type.includes("lend");
  });

  const lendingRequests = requests.filter((request) => {
    const type = getText(
      request,
      ["request_type", "direction", "type"],
      ""
    )
      .toString()
      .toLowerCase();

    return type.includes("lend");
  });

  const approvedRequests = requests.filter(
    (request) =>
      getText(request, ["status"], "").toString().toLowerCase() === "approved"
  );

  const completedTransfers = [
    ...requests.filter(
      (request) =>
        getText(request, ["status"], "").toString().toLowerCase() ===
        "completed"
    ),
    ...agreements.filter(
      (agreement) =>
        getText(agreement, ["status"], "").toString().toLowerCase() ===
        "completed"
    ),
  ].length;

  const overdueAgreements = agreements.filter((agreement) => {
    const status = getText(agreement, ["status"], "")
      .toString()
      .toLowerCase();
    const dateValue = getText(
      agreement,
      ["return_date", "agreed_return_date", "proposed_return_date"],
      ""
    );
    const returnDate = new Date(dateValue);

    return (
      !["completed", "closed", "cancelled"].includes(status) &&
      !Number.isNaN(returnDate.getTime()) &&
      returnDate < new Date()
    );
  }).length;

  const expiryTasks = agentTasks.filter((task) => {
    const text = [
      getText(task, ["title", "name", "task"], ""),
      getText(task, ["description", "details", "message"], ""),
      getText(task, ["type"], ""),
    ]
      .join(" ")
      .toLowerCase();

    return text.includes("expiry") || text.includes("expiring");
  });

  const expiryRiskCounts = useMemo(() => {
    const counts = { expired: 0, critical: 0, upcoming: 0 };

    expiryTasks.forEach((task) => {
      const text = [
        getText(task, ["status", "state"], ""),
        getText(task, ["title", "name", "task"], ""),
        getText(task, ["description", "details", "message"], ""),
      ]
        .join(" ")
        .toLowerCase();

      if (text.includes("expired")) {
        counts.expired += 1;
      } else if (text.includes("critical")) {
        counts.critical += 1;
      } else {
        counts.upcoming += 1;
      }
    });

    return counts;
  }, [expiryTasks]);

  const requestStatusCounts = useMemo(() => {
    const statuses = ["pending", "approved", "rejected", "completed"];

    return statuses.map((status) =>
      requests.filter(
        (request) =>
          getText(request, ["status"], "").toString().toLowerCase() === status
      ).length
    );
  }, [requests]);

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
        backgroundColor: ["#3b82f6", "#10b981", "#f59e0b", "#8b5cf6"],
        borderRadius: 6,
      },
    ],
  };

  const expiryChart = {
    labels: ["Expired", "Critical", "Upcoming"],
    datasets: [
      {
        data: [
          expiryRiskCounts.expired,
          expiryRiskCounts.critical,
          expiryRiskCounts.upcoming,
        ],
        backgroundColor: ["#ef4444", "#f59e0b", "#3b82f6"],
        borderWidth: 0,
      },
    ],
  };

  const requestChart = {
    labels: ["Pending", "Approved", "Rejected", "Completed"],
    datasets: [
      {
        label: "Borrowing requests",
        data: requestStatusCounts,
        backgroundColor: ["#f59e0b", "#3b82f6", "#ef4444", "#10b981"],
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

  const reportStats = [
    ["Total borrowing requests", borrowingRequests.length],
    ["Total lending requests", lendingRequests.length],
    ["Approved requests", approvedRequests.length],
    ["Completed transfers", completedTransfers],
    ["Overdue agreements", overdueAgreements],
    ["Expiry risk tasks", expiryTasks.length],
  ];

  return (
    <div className="reports-page">
      <div className="page-heading">
        <div>
          <h2>Reports & Analytics</h2>
          <p>Analyze live borrowing activity and agent expiry risks.</p>
        </div>
        <button className="primary-btn" onClick={downloadCSV}>
          Download CSV
        </button>
      </div>

      <div className="reports-notice">
        <strong>Data note:</strong> Borrowing, agreement and expiry-risk metrics
        are live backend data. The medicine table remains illustrative frontend
        data until an inventory API is provided.
      </div>

      {error && (
        <div className="page-alert error" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <div className="page-loading">Loading reports...</div>
      ) : (
        <>
          <div className="report-stats">
            {reportStats.map(([label, value]) => (
              <div className="report-stat" key={label}>
                <span>{label}</span>
                <h3>{value}</h3>
              </div>
            ))}
          </div>

          <div className="reports-chart-grid">
            <div className="report-chart-card">
              <h3>Borrowing Request Status</h3>
              <p>Live requests grouped by status.</p>
              <div className="report-chart">
                <Bar
                  data={requestChart}
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: {
                      y: { beginAtZero: true, ticks: { precision: 0 } },
                    },
                  }}
                />
              </div>
            </div>

            <div className="report-chart-card">
              <h3>Medicine Expiry Risk Analytics</h3>
              <p>Expiry tasks returned by the AI agent.</p>
              <div className="report-doughnut">
                <Doughnut
                  data={expiryChart}
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { position: "bottom" } },
                  }}
                />
              </div>
            </div>

            <div className="report-chart-card">
              <h3>Illustrative Medicine Inventory</h3>
              <p>Sample quantities for frontend demonstration only.</p>
              <div className="report-chart">
                <Bar
                  data={inventoryChart}
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: { y: { beginAtZero: true } },
                  }}
                />
              </div>
            </div>
          </div>

          <div className="report-table-card">
            <div className="section-heading">
              <div>
                <h3>Illustrative Medicine Report</h3>
                <p>Search and filter sample inventory records.</p>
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
        </>
      )}
    </div>
  );
}

export default Reports;
