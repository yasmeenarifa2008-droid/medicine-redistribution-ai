import { useCallback, useEffect, useMemo, useState } from "react";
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
  getAgentLogs,
  getAgentTasks,
  getBorrowingAgreements,
  getBorrowingRequests,
  getResponseList,
  runAgentMatch,
} from "../services/api";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend
);

function getText(item, keys, fallback = "Not available") {
  for (const key of keys) {
    if (item?.[key] !== undefined && item[key] !== null && item[key] !== "") {
      return item[key];
    }
  }

  return fallback;
}

function Dashboard() {
  const [tasks, setTasks] = useState([]);
  const [matches, setMatches] = useState([]);
  const [logs, setLogs] = useState([]);
  const [requests, setRequests] = useState([]);
  const [agreements, setAgreements] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const [
        taskResponse,
        logResponse,
        requestResponse,
        agreementResponse,
        matchResponse,
      ] = await Promise.all([
        getAgentTasks(),
        getAgentLogs(),
        getBorrowingRequests(),
        getBorrowingAgreements(),
        runAgentMatch(),
      ]);

      setTasks(getResponseList(taskResponse, "tasks", "items"));
      setLogs(getResponseList(logResponse, "logs", "activities", "items"));
      setRequests(getResponseList(requestResponse, "requests", "items"));
      setAgreements(
        getResponseList(agreementResponse, "agreements", "items")
      );
      setMatches(
        getResponseList(matchResponse, "matches", "organizations", "items")
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(loadDashboard, 0);
    return () => window.clearTimeout(timer);
  }, [loadDashboard]);

  const pendingRequests = requests.filter(
    (request) =>
      getText(request, ["status"], "").toString().toLowerCase() === "pending"
  );

  const activeAgreements = agreements.filter((agreement) => {
    const status = getText(agreement, ["status"], "")
      .toString()
      .toLowerCase();

    return !["completed", "closed", "rejected", "cancelled"].includes(status);
  });

  const upcomingReminders = agreements.filter((agreement) => {
    const dateValue = getText(
      agreement,
      ["return_date", "agreed_return_date", "proposed_return_date"],
      ""
    );
    const date = new Date(dateValue);

    return !Number.isNaN(date.getTime()) && date >= new Date();
  });

  const shortages = tasks.filter((task) => {
    const searchableText = [
      getText(task, ["title", "name", "task"], ""),
      getText(task, ["description", "details", "message"], ""),
      getText(task, ["type"], ""),
    ]
      .join(" ")
      .toLowerCase();

    return (
      searchableText.includes("shortage") ||
      task.predicted_shortage !== undefined
    );
  });

  const statusCounts = useMemo(() => {
    const statuses = ["pending", "approved", "rejected", "completed"];

    return statuses.map((status) =>
      requests.filter(
        (request) =>
          getText(request, ["status"], "").toString().toLowerCase() === status
      ).length
    );
  }, [requests]);

  const chartData = {
    labels: ["Pending", "Approved", "Rejected", "Completed"],
    datasets: [
      {
        label: "Borrowing requests",
        data: statusCounts,
        backgroundColor: ["#f59e0b", "#3b82f6", "#ef4444", "#10b981"],
        borderRadius: 6,
      },
    ],
  };

  const stats = [
    {
      title: "Predicted shortages",
      value: shortages.length,
      icon: "⚠",
      color: "orange",
    },
    {
      title: "Potential borrowing matches",
      value: matches.length,
      icon: "⇄",
      color: "blue",
    },
    {
      title: "Pending approvals",
      value: pendingRequests.length,
      icon: "✓",
      color: "green",
    },
    {
      title: "Active agreements",
      value: activeAgreements.length,
      icon: "📄",
      color: "red",
    },
  ];

  return (
    <div className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <h2>Dashboard Overview</h2>
          <p>Monitor AI agent recommendations and borrowing coordination.</p>
        </div>
        <span className="dashboard-date">Healthcare Management</span>
      </div>

      {error && (
        <div className="page-alert error" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <div className="page-loading">Loading dashboard data...</div>
      ) : (
        <>
          <div className="stats-grid">
            {stats.map((item) => (
              <div className="stat-card" key={item.title}>
                <div>
                  <p>{item.title}</p>
                  <h2>{item.value}</h2>
                </div>
                <div className={`stat-icon ${item.color}`}>{item.icon}</div>
              </div>
            ))}
          </div>

          <div className="dashboard-grid">
            <section className="dashboard-card chart-card">
              <h3>Borrowing Request Status</h3>
              <p>Live request counts returned by the backend.</p>
              <div className="chart-container">
                <Bar
                  data={chartData}
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
                  }}
                />
              </div>
            </section>

            <section className="dashboard-card alerts-card">
              <h3>AI Agent Status</h3>
              <p>Agent monitoring and recommendation readiness.</p>
              <div className="alert-item">
                <span className="alert-dot orange-dot"></span>
                <div>
                  <strong>Ready</strong>
                  <small>{tasks.length} tasks loaded</small>
                </div>
              </div>
              <div className="alert-item">
                <span className="alert-dot red-dot"></span>
                <div>
                  <strong>Human approval required</strong>
                  <small>The agent cannot authorize transfers.</small>
                </div>
              </div>
            </section>
          </div>

          <div className="dashboard-grid">
            <section className="dashboard-card">
              <h3>Predicted Shortages</h3>
              {shortages.length === 0 ? (
                <p>No predicted shortages were returned.</p>
              ) : (
                shortages.slice(0, 5).map((task, index) => (
                  <div className="alert-item" key={task.id || task.task_id || index}>
                    <span className="alert-dot orange-dot"></span>
                    <div>
                      <strong>
                        {getText(task, ["title", "medicine", "name"])}
                      </strong>
                      <small>
                        {getText(task, ["description", "details"], "")}
                      </small>
                    </div>
                  </div>
                ))
              )}
            </section>

            <section className="dashboard-card">
              <h3>Potential Borrowing Matches</h3>
              {matches.length === 0 ? (
                <p>No potential matches were returned.</p>
              ) : (
                matches.slice(0, 5).map((match, index) => (
                  <div className="alert-item" key={match.id || match.organization_id || index}>
                    <span className="alert-dot orange-dot"></span>
                    <div>
                      <strong>
                        {getText(match, ["organization_name", "organization", "name"])}
                      </strong>
                      <small>
                        {getText(match, ["medicine", "medicine_name"])} ·{" "}
                        {getText(match, ["available_quantity", "quantity"])}
                      </small>
                    </div>
                  </div>
                ))
              )}
            </section>
          </div>

          <div className="dashboard-grid">
            <section className="dashboard-card">
              <h3>Upcoming Return Reminders</h3>
              {upcomingReminders.length === 0 ? (
                <p>No upcoming returns were returned.</p>
              ) : (
                upcomingReminders.slice(0, 5).map((agreement, index) => (
                  <div className="alert-item" key={agreement.id || agreement.agreement_id || index}>
                    <span className="alert-dot orange-dot"></span>
                    <div>
                      <strong>
                        {getText(agreement, ["medicine", "medicine_name"])}
                      </strong>
                      <small>
                        Return:{" "}
                        {getText(agreement, [
                          "return_date",
                          "agreed_return_date",
                        ])}
                      </small>
                    </div>
                  </div>
                ))
              )}
            </section>

            <section className="dashboard-card">
              <h3>Recent Agent Activities</h3>
              {logs.length === 0 ? (
                <p>No agent activity was returned.</p>
              ) : (
                logs.slice(0, 5).map((log, index) => (
                  <div className="alert-item" key={log.id || log.log_id || index}>
                    <span className="alert-dot orange-dot"></span>
                    <div>
                      <strong>{getText(log, ["action", "event", "type"])}</strong>
                      <small>
                        {getText(log, ["message", "description"], "")}
                      </small>
                    </div>
                  </div>
                ))
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}

export default Dashboard;
