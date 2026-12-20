import { useEffect, useMemo, useState } from "react";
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
  getExpiryAlerts,
  getInventory,
  getRedistributionRequests,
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

function getStatus(riskLevel) {
  return {
    expired: "Expired",
    critical: "Critical",
    high: "Expiring Soon",
    medium: "Monitor",
    low: "Safe",
  }[riskLevel] || "Unknown";
}

function csvCell(value) {
  let text = String(value ?? "");
  if (/^[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

function Reports({ organization }) {
  const [inventory, setInventory] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [requests, setRequests] = useState([]);
  const [search, setSearch] = useState("");
  const [expiryFilter, setExpiryFilter] = useState("All");
  const [loading, setLoading] = useState(true);
  const [pdfLoading, setPdfLoading] = useState(false);
  const [error, setError] = useState("");

  const loadReports = async () => {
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
    Promise.all([
      getInventory(),
      getExpiryAlerts(),
      getRedistributionRequests(),
    ])
      .then(([inventoryResponse, alertResponse, requestResponse]) => {
        if (!active) return;
        setInventory(inventoryResponse);
        setAlerts(alertResponse.alerts);
        setRequests(requestResponse.requests);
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

  const alertByBatchId = useMemo(
    () => new Map(alerts.map((alert) => [alert.id, alert])),
    [alerts]
  );
  const reportRows = useMemo(
    () =>
      inventory.map((item) => {
        const alert = alertByBatchId.get(item.id);
        return {
          ...item,
          status: alert ? getStatus(alert.risk_level) : "Unknown",
        };
      }),
    [inventory, alertByBatchId]
  );
  const filteredData = useMemo(
    () =>
      reportRows.filter((item) => {
        const matchesSearch =
          `${item.medicine_name} ${item.batch_number}`
            .toLowerCase()
            .includes(search.toLowerCase());
        return matchesSearch && (expiryFilter === "All" || item.status === expiryFilter);
      }),
    [reportRows, search, expiryFilter]
  );

  const totalQuantity = inventory.reduce((sum, item) => sum + item.quantity, 0);
  const countStatus = (status) => reportRows.filter((item) => item.status === status).length;
  const statusCounts = ["Safe", "Monitor", "Expiring Soon", "Critical", "Expired"].map(
    (status) => countStatus(status)
  );
  const requestStatuses = ["pending", "approved", "rejected", "completed"];

  const inventoryChart = {
    labels: inventory.slice(0, 10).map((item) => item.medicine_name),
    datasets: [
      {
        label: "Medicine Quantity",
        data: inventory.slice(0, 10).map((item) => item.quantity),
        backgroundColor: "#10b981",
        borderRadius: 6,
      },
    ],
  };
  const expiryChart = {
    labels: ["Safe", "Monitor", "Expiring Soon", "Critical", "Expired"],
    datasets: [
      {
        data: statusCounts,
        backgroundColor: ["#10b981", "#06b6d4", "#f59e0b", "#f97316", "#ef4444"],
        borderWidth: 0,
      },
    ],
  };
  const requestChart = {
    labels: requestStatuses.map((status) => status[0].toUpperCase() + status.slice(1)),
    datasets: [
      {
        label: "Redistribution Requests",
        data: requestStatuses.map(
          (status) => requests.filter((request) => request.status === status).length
        ),
        backgroundColor: ["#f59e0b", "#3b82f6", "#ef4444", "#10b981"],
        borderRadius: 6,
      },
    ],
  };

  const downloadCSV = () => {
    const headers = [
      "Medicine Name",
      "Manufacturer",
      "Batch Number",
      "Quantity",
      "Expiry Date",
      "Expiry Status",
    ];
    const rows = filteredData.map((item) => [
      item.medicine_name,
      item.manufacturer,
      item.batch_number,
      item.quantity,
      item.expiry_date,
      item.status,
    ]);
    const csvContent = [headers, ...rows]
      .map((row) => row.map(csvCell).join(","))
      .join("\r\n");
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "medicine-inventory-report.csv";
    link.click();
    URL.revokeObjectURL(url);
  };

  const downloadPDF = async () => {
    setError("");
    setPdfLoading(true);
    try {
      const [{ jsPDF }, { default: autoTable }] = await Promise.all([
        import("jspdf"),
        import("jspdf-autotable"),
      ]);
      const report = new jsPDF({ orientation: "landscape", unit: "mm", format: "a4" });
      const pageWidth = report.internal.pageSize.getWidth();
      const margin = 14;
      const generatedAt = new Date();
      const organizationName = organization?.name || "Your organization";
      const statusSummary = [
        `Safe ${countStatus("Safe")}`,
        `Monitor ${countStatus("Monitor")}`,
        `Expiring soon ${countStatus("Expiring Soon")}`,
        `Critical ${countStatus("Critical")}`,
        `Expired ${countStatus("Expired")}`,
      ].join("   |   ");

      report.setFont("helvetica", "bold");
      report.setFontSize(19);
      report.setTextColor(18, 52, 74);
      report.text("MedConnect Operations Report", margin, 17);
      report.setFont("helvetica", "normal");
      report.setFontSize(10);
      report.setTextColor(71, 85, 105);
      report.text(organizationName, margin, 24);
      report.text(
        `Generated ${generatedAt.toLocaleString()}`,
        pageWidth - margin,
        24,
        { align: "right" }
      );

      report.setFont("helvetica", "bold");
      report.setFontSize(11);
      report.setTextColor(18, 52, 74);
      report.text("Summary", margin, 34);
      report.setFont("helvetica", "normal");
      report.setFontSize(9);
      report.setTextColor(51, 65, 85);
      report.text(
        `Inventory batches: ${inventory.length}    Total on-hand quantity: ${totalQuantity}    Critical/expiring: ${countStatus("Critical") + countStatus("Expiring Soon")}    Expired: ${countStatus("Expired")}`,
        margin,
        41
      );
      report.text(`Expiry status: ${statusSummary}`, margin, 47);
      report.text(
        `Redistribution requests: ${requests.length}    Pending: ${requests.filter((item) => item.status === "pending").length}    Approved: ${requests.filter((item) => item.status === "approved").length}    Completed: ${requests.filter((item) => item.status === "completed").length}    Rejected: ${requests.filter((item) => item.status === "rejected").length}`,
        margin,
        53
      );

      report.setFont("helvetica", "bold");
      report.setFontSize(11);
      report.setTextColor(18, 52, 74);
      report.text("Inventory detail", margin, 63);
      report.setFont("helvetica", "normal");
      report.setFontSize(8);
      report.setTextColor(100, 116, 139);
      report.text(
        `Rows reflect current filters: search "${search || "All"}", expiry status "${expiryFilter}".`,
        margin,
        68
      );

      autoTable(report, {
        startY: 72,
        margin: { left: margin, right: margin },
        head: [[
          "Medicine",
          "Manufacturer",
          "Batch",
          "Quantity",
          "Expiry date",
          "Expiry status",
        ]],
        body: filteredData.length
          ? filteredData.map((item) => [
            item.medicine_name,
            item.manufacturer,
            item.batch_number,
            String(item.quantity),
            item.expiry_date,
            item.status,
          ])
          : [["No inventory rows match the selected filters.", "", "", "", "", ""]],
        theme: "grid",
        styles: { font: "helvetica", fontSize: 8, cellPadding: 2.2 },
        headStyles: { fillColor: [18, 52, 74], textColor: [255, 255, 255] },
        alternateRowStyles: { fillColor: [245, 249, 251] },
      });

      let nextY = (report.lastAutoTable?.finalY || 72) + 10;
      if (nextY > report.internal.pageSize.getHeight() - 30) {
        report.addPage();
        nextY = 18;
      }
      report.setFont("helvetica", "bold");
      report.setFontSize(11);
      report.setTextColor(18, 52, 74);
      report.text("Redistribution requests", margin, nextY);
      autoTable(report, {
        startY: nextY + 5,
        margin: { left: margin, right: margin },
        head: [["Request", "Medicine", "Batch", "Quantity", "Status", "Organization", "Created"]],
        body: requests.length
          ? requests.map((item) => [
            `#${item.id}`,
            item.medicine_name || "Medicine",
            item.batch_number || "Open request",
            String(item.requested_quantity),
            item.status,
            item.requesting_organization_name || "Organization",
            item.created_at ? new Date(item.created_at).toLocaleDateString() : "-",
          ])
          : [["-", "No redistribution requests recorded.", "-", "-", "-", "-", "-"]],
        theme: "grid",
        styles: { font: "helvetica", fontSize: 7.5, cellPadding: 2 },
        headStyles: { fillColor: [18, 52, 74], textColor: [255, 255, 255] },
        alternateRowStyles: { fillColor: [245, 249, 251] },
      });

      const pageCount = report.getNumberOfPages();
      for (let page = 1; page <= pageCount; page += 1) {
        report.setPage(page);
        report.setFont("helvetica", "normal");
        report.setFontSize(8);
        report.setTextColor(100, 116, 139);
        report.text(
          "Operational information supplied by the organization; verify before action. Not clinical advice.",
          margin,
          report.internal.pageSize.getHeight() - 8
        );
        report.text(
          `Page ${page} of ${pageCount}`,
          pageWidth - margin,
          report.internal.pageSize.getHeight() - 8,
          { align: "right" }
        );
      }

      const filename = organizationName
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "") || "organization";
      report.save(`medconnect-${filename}-report-${generatedAt.toISOString().slice(0, 10)}.pdf`);
    } catch (exportError) {
      setError(`Could not create the PDF report: ${exportError.message}`);
    } finally {
      setPdfLoading(false);
    }
  };

  return (
    <div className="reports-page">
      <div className="page-heading">
        <div>
          <h2>Reports &amp; Analytics</h2>
          <p>Analyze your live inventory, expiry status, and redistribution activity.</p>
        </div>
        <div>
          <button className="btn btn-outline-success me-2" onClick={loadReports} disabled={loading}>
            Refresh
          </button>
          <button className="btn btn-outline-primary me-2" onClick={downloadPDF} disabled={loading || pdfLoading}>
            {pdfLoading ? "Preparing PDF..." : "Download PDF"}
          </button>
          <button className="primary-btn" onClick={downloadCSV} disabled={loading}>
            Download CSV
          </button>
        </div>
      </div>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      <div className="report-stats">
        <div className="report-stat"><span>Inventory Batches</span><h3>{loading ? "—" : inventory.length}</h3></div>
        <div className="report-stat"><span>Total Stock Quantity</span><h3>{loading ? "—" : totalQuantity}</h3></div>
        <div className="report-stat"><span>Critical / Expiring</span><h3>{loading ? "—" : countStatus("Critical") + countStatus("Expiring Soon")}</h3></div>
        <div className="report-stat"><span>Expired Records</span><h3>{loading ? "—" : countStatus("Expired")}</h3></div>
      </div>

      <div className="reports-chart-grid">
        <div className="report-chart-card">
          <h3>Medicine Inventory Overview</h3>
          <p>Recorded quantity by medicine.</p>
          <div className="report-chart">
            {inventory.length ? (
              <Bar data={inventoryChart} options={{ responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } }} />
            ) : <p>No inventory data to chart.</p>}
          </div>
        </div>
        <div className="report-chart-card">
          <h3>Expiry Status Analysis</h3>
          <p>Inventory batches grouped by expiry risk.</p>
          <div className="report-doughnut">
            {inventory.length ? (
              <Doughnut data={expiryChart} options={{ responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } }} />
            ) : <p>No expiry data to chart.</p>}
          </div>
        </div>
        <div className="report-chart-card">
          <h3>Redistribution Statistics</h3>
          <p>Your requests and requests for your inventory.</p>
          <div className="report-chart">
            <Bar data={requestChart} options={{ responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } }} />
          </div>
        </div>
      </div>

      <div className="report-table-card">
        <div className="section-heading">
          <div><h3>Medicine Report</h3><p>Search and filter live inventory records.</p></div>
        </div>
        <div className="report-filters">
          <input type="search" placeholder="Search medicine or batch..." value={search} onChange={(event) => setSearch(event.target.value)} />
          <select value={expiryFilter} onChange={(event) => setExpiryFilter(event.target.value)}>
            <option value="All">All Expiry Statuses</option>
            <option value="Safe">Safe</option>
            <option value="Monitor">Monitor</option>
            <option value="Expiring Soon">Expiring Soon</option>
            <option value="Critical">Critical</option>
            <option value="Expired">Expired</option>
          </select>
        </div>
        <div className="table-container">
          <table className="report-table">
            <thead>
              <tr><th>Medicine Name</th><th>Manufacturer</th><th>Batch Number</th><th>Quantity</th><th>Expiry Date</th><th>Expiry Status</th></tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="6" className="empty-table">Loading report data...</td></tr>
              ) : filteredData.length ? filteredData.map((item) => (
                <tr key={item.id}>
                  <td>{item.medicine_name}</td><td>{item.manufacturer}</td><td>{item.batch_number}</td><td>{item.quantity}</td><td>{item.expiry_date}</td>
                  <td><span className={`report-status ${item.status.toLowerCase().replace(" ", "-")}`}>{item.status}</span></td>
                </tr>
              )) : <tr><td colSpan="6" className="empty-table">No matching records found.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export default Reports;
