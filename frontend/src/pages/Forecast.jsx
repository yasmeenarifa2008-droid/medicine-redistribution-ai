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
  addConsumptionRecord,
  getDemandForecast,
  getConsumptionRecords,
  getSurplus,
  seedDemoConsumption,
} from "../services/api";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend
);

const demoMedicines = [
  "Paracetamol 500mg",
  "Amoxicillin 250mg",
  "Cetirizine 10mg",
];

function getLocalDate() {
  const date = new Date();
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 10);
}

function Forecast({ organization }) {
  const [medicineName, setMedicineName] = useState(demoMedicines[0]);
  const [forecastDays, setForecastDays] = useState(30);
  const [forecast, setForecast] = useState(null);
  const [surplus, setSurplus] = useState([]);
  const [consumptionRecords, setConsumptionRecords] = useState([]);
  const [loading, setLoading] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [recordForm, setRecordForm] = useState({
    medicine_name: demoMedicines[0],
    consumption_date: getLocalDate(),
    quantity_used: "",
  });

  const runForecast = async (targetMedicineName = medicineName) => {
    if (!organization?.id) {
      setError("Your organization details are unavailable. Sign in again.");
      return false;
    }

    setLoading(true);
    setError("");
    setNotice("");
    try {
      const [demand, surplusResponse, history] = await Promise.all([
        getDemandForecast(targetMedicineName, organization.id, Number(forecastDays)),
        getSurplus(organization.id, Number(forecastDays)),
        getConsumptionRecords(targetMedicineName),
      ]);
      setForecast(demand);
      setSurplus(surplusResponse.surplus_analysis);
      setConsumptionRecords(history.records);
      return true;
    } catch (requestError) {
      setError(requestError.message);
      return false;
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!organization?.id) return undefined;
    let active = true;
    Promise.all([
      getDemandForecast(demoMedicines[0], organization.id, 30),
      getSurplus(organization.id, 30),
      getConsumptionRecords(demoMedicines[0]),
    ])
      .then(([demand, surplusResponse, history]) => {
        if (!active) return;
        setForecast(demand);
        setSurplus(surplusResponse.surplus_analysis);
        setConsumptionRecords(history.records);
      })
      .catch((requestError) => {
        if (active) setError(requestError.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [organization?.id]);

  const seedData = async () => {
    setSeeding(true);
    setError("");
    setNotice("");
    try {
      const response = await seedDemoConsumption();
      const forecastLoaded = await runForecast();
      if (forecastLoaded) {
        setNotice(
          response.synthetic_data
            ? `${response.message} (${response.records_created} synthetic records).`
            : response.message
        );
      }
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setSeeding(false);
    }
  };

  const recordConsumption = async (event) => {
    event.preventDefault();
    setRecording(true);
    setError("");
    setNotice("");
    try {
      const saved = await addConsumptionRecord({
        ...recordForm,
        quantity_used: Number(recordForm.quantity_used),
      });
      setMedicineName(saved.medicine_name);
      const forecastLoaded = await runForecast(saved.medicine_name);
      setNotice(
        forecastLoaded
          ? "Consumption record saved and forecast refreshed."
          : "Consumption record saved, but the forecast could not be refreshed."
      );
      setRecordForm((previous) => ({
        ...previous,
        quantity_used: "",
      }));
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setRecording(false);
    }
  };

  const chartData = {
    labels: surplus.map((item) => item.medicine_name),
    datasets: [
      {
        label: "Estimated surplus units",
        data: surplus.map((item) => item.estimated_surplus),
        backgroundColor: "#269c91",
        borderRadius: 6,
      },
    ],
  };

  return (
    <div className="reports-page">
      <div className="page-heading">
        <div>
          <h2>Demand Forecasting</h2>
          <p>Review historical-consumption estimates for your organization.</p>
        </div>
        <button className="btn btn-outline-success" onClick={seedData} disabled={seeding}>
          {seeding ? "Preparing..." : "Load demo history"}
        </button>
      </div>

      <div className="redistribution-notice">
        <strong>Prototype estimate:</strong> This forecast uses a transparent average of recorded daily consumption. It is not clinical advice and does not approve redistribution.
      </div>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice && <div className="alert alert-info" role="status">{notice}</div>}

      <section className="report-table-card">
        <div className="report-filters">
          <label>
            Medicine name
            <input
              className="form-select"
              list="demo-medicines"
              value={medicineName}
              onChange={(event) => {
                setMedicineName(event.target.value);
                setRecordForm((previous) => ({
                  ...previous,
                  medicine_name: event.target.value,
                }));
              }}
            />
            <datalist id="demo-medicines">
              {demoMedicines.map((medicine) => (
                <option key={medicine} value={medicine} />
              ))}
            </datalist>
          </label>
          <label>
            Forecast horizon (days)
            <input
              className="form-control"
              type="number"
              min="1"
              max="365"
              value={forecastDays}
              onChange={(event) => setForecastDays(event.target.value)}
            />
          </label>
          <button className="primary-btn" onClick={runForecast} disabled={loading}>
            {loading ? "Calculating..." : "Run forecast"}
          </button>
        </div>

        {loading && !forecast ? (
          <p>Loading forecast...</p>
        ) : forecast ? (
          <>
            <div className="report-stats">
              <div className="report-stat">
                <span>Estimated demand</span>
                <h3>{forecast.predicted_demand} units</h3>
              </div>
              <div className="report-stat">
                <span>Average daily use</span>
                <h3>{forecast.average_daily_demand} units</h3>
              </div>
              <div className="report-stat">
                <span>Historical coverage</span>
                <h3>{forecast.historical_days} days</h3>
              </div>
            </div>
            <p className="mt-3">{forecast.limitations}</p>
            <p className="mt-2">
              Historical consumption records: {forecast.historical_records}
            </p>
          </>
        ) : (
          <p>Run a forecast to view an estimate.</p>
        )}
      </section>

      <section className="report-table-card mt-4">
        <h3>Record Daily Consumption</h3>
        <p>Enter actual usage to improve the transparent historical baseline.</p>
        <form className="report-filters" onSubmit={recordConsumption}>
          <label>
            Medicine name
            <input
              className="form-control"
              list="demo-medicines"
              value={recordForm.medicine_name}
              onChange={(event) =>
                setRecordForm((previous) => ({
                  ...previous,
                  medicine_name: event.target.value,
                }))
              }
              minLength="2"
              maxLength="150"
              required
            />
          </label>
          <label>
            Usage date
            <input
              className="form-control"
              type="date"
              max={getLocalDate()}
              value={recordForm.consumption_date}
              onChange={(event) =>
                setRecordForm((previous) => ({
                  ...previous,
                  consumption_date: event.target.value,
                }))
              }
              required
            />
          </label>
          <label>
            Units used
            <input
              className="form-control"
              type="number"
              min="0"
              step="1"
              value={recordForm.quantity_used}
              onChange={(event) =>
                setRecordForm((previous) => ({
                  ...previous,
                  quantity_used: event.target.value,
                }))
              }
              required
            />
          </label>
          <button className="primary-btn" type="submit" disabled={recording}>
            {recording ? "Saving..." : "Save consumption"}
          </button>
        </form>

        <div className="table-responsive mt-3">
          <table className="table">
            <thead>
              <tr><th>Date</th><th>Medicine</th><th>Quantity used</th></tr>
            </thead>
            <tbody>
              {consumptionRecords.length ? consumptionRecords.slice(0, 10).map((record) => (
                <tr key={record.id}>
                  <td>{record.consumption_date}</td>
                  <td>{record.medicine_name}</td>
                  <td>{record.quantity_used}</td>
                </tr>
              )) : (
                <tr><td colSpan="3">No consumption history recorded for this medicine.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="report-chart-card mt-4">
        <h3>Estimated Surplus by Batch</h3>
        <p>Surplus estimate is for qualified human review only.</p>
        {surplus.length ? (
          <div className="report-chart">
            <Bar
              data={chartData}
              options={{
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true } },
              }}
            />
          </div>
        ) : (
          <p>No batches are available for surplus analysis.</p>
        )}
      </section>

      {surplus.length > 0 && (
        <section className="report-table-card mt-4">
          <h3>Surplus Review Candidates</h3>
          <div className="table-responsive">
            <table className="table">
              <thead>
                <tr>
                  <th>Medicine</th>
                  <th>Available stock</th>
                  <th>Forecast demand</th>
                  <th>Estimated surplus</th>
                  <th>Expiry remaining</th>
                  <th>Review status</th>
                </tr>
              </thead>
              <tbody>
                {surplus.map((item) => (
                  <tr key={item.batch_id}>
                    <td>{item.medicine_name}</td>
                    <td>{item.available_quantity}</td>
                    <td>{item.predicted_demand}</td>
                    <td>{item.estimated_surplus}</td>
                    <td>{item.days_remaining} days</td>
                    <td>{item.review_status.replaceAll("_", " ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

export default Forecast;
