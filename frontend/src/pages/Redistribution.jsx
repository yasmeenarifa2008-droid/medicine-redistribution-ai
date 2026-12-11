import { useCallback, useEffect, useState } from "react";
import {
  createBorrowingRequest,
  getBorrowingAgreements,
  getBorrowingRequests,
  getResponseList,
} from "../services/api";

const emptyBorrowForm = {
  medicine: "",
  required_quantity: "",
  preferred_organization: "",
  proposed_return_date: "",
  purpose: "",
};

const emptyLendForm = {
  medicine_batch: "",
  available_eligible_quantity: "",
  expiry_date: "",
  availability_status: "",
};

function getText(item, keys, fallback = "Not available") {
  for (const key of keys) {
    if (item?.[key] !== undefined && item[key] !== null && item[key] !== "") {
      return item[key];
    }
  }

  return fallback;
}

function Redistribution() {
  const [requests, setRequests] = useState([]);
  const [agreements, setAgreements] = useState([]);
  const [initialPrefill] = useState(() => {
    const storedPrefill = sessionStorage.getItem("agent_borrowing_prefill");

    if (!storedPrefill) {
      return null;
    }

    try {
      return JSON.parse(storedPrefill);
    } catch {
      return null;
    } finally {
      sessionStorage.removeItem("agent_borrowing_prefill");
    }
  });
  const [borrowForm, setBorrowForm] = useState(() =>
    initialPrefill
      ? { ...emptyBorrowForm, ...initialPrefill }
      : emptyBorrowForm
  );
  const [lendForm, setLendForm] = useState(emptyLendForm);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState(
    initialPrefill
      ? "Agent recommendation loaded. Review it before submission."
      : ""
  );

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const [requestResponse, agreementResponse] = await Promise.all([
        getBorrowingRequests(),
        getBorrowingAgreements(),
      ]);

      setRequests(getResponseList(requestResponse, "requests", "items"));
      setAgreements(
        getResponseList(agreementResponse, "agreements", "items")
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(loadData, 0);
    return () => window.clearTimeout(timer);
  }, [loadData]);

  const updateBorrowForm = (event) => {
    const { name, value } = event.target;
    setBorrowForm((previous) => ({ ...previous, [name]: value }));
  };

  const updateLendForm = (event) => {
    const { name, value } = event.target;
    setLendForm((previous) => ({ ...previous, [name]: value }));
  };

  const submitBorrowRequest = async (event) => {
    event.preventDefault();
    setError("");
    setMessage("");

    if (
      !borrowForm.medicine.trim() ||
      Number(borrowForm.required_quantity) <= 0 ||
      !borrowForm.preferred_organization.trim() ||
      !borrowForm.proposed_return_date ||
      !borrowForm.purpose.trim()
    ) {
      setError("Please complete all borrowing request fields.");
      return;
    }

    setSubmitting(true);

    try {
      const response = await createBorrowingRequest({
        ...borrowForm,
        required_quantity: Number(borrowForm.required_quantity),
      });

      setMessage(response.message || "Borrowing request submitted.");
      setBorrowForm(emptyBorrowForm);
      await loadData();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="redistribution-page">
      <div className="page-heading">
        <div>
          <h2>Medicine Borrowing & Lending</h2>
          <p>Review AI recommendations and coordinate approved medicine transfers.</p>
        </div>
      </div>

      <div className="redistribution-notice">
        <strong>Human approval required:</strong> The AI agent prepares
        recommendations only. Staff must review and submit borrowing requests.
      </div>

      {error && (
        <div className="page-alert error" role="alert">
          {error}
        </div>
      )}

      {message && (
        <div className="page-alert success" role="status">
          {message}
        </div>
      )}

      <div className="redistribution-stats">
        <div className="redistribution-stat">
          <span>My Requests</span>
          <h3>{requests.length}</h3>
        </div>
        <div className="redistribution-stat">
          <span>Pending</span>
          <h3>
            {
              requests.filter(
                (request) =>
                  getText(request, ["status"], "").toLowerCase() === "pending"
              ).length
            }
          </h3>
        </div>
        <div className="redistribution-stat">
          <span>Active Agreements</span>
          <h3>{agreements.length}</h3>
        </div>
      </div>

      <section className="redistribution-section">
        <div className="section-heading">
          <div>
            <h3>Borrow Medicine</h3>
            <p>Create a borrowing request after reviewing the agent recommendation.</p>
          </div>
        </div>

        <form onSubmit={submitBorrowRequest} className="redistribution-form">
          <div className="form-field">
            <label htmlFor="borrow-medicine">Medicine</label>
            <input
              id="borrow-medicine"
              name="medicine"
              value={borrowForm.medicine}
              onChange={updateBorrowForm}
              required
            />
          </div>

          <div className="form-field">
            <label htmlFor="required-quantity">Required quantity</label>
            <input
              id="required-quantity"
              name="required_quantity"
              type="number"
              min="1"
              value={borrowForm.required_quantity}
              onChange={updateBorrowForm}
              required
            />
          </div>

          <div className="form-field">
            <label htmlFor="preferred-organization">Preferred organization</label>
            <input
              id="preferred-organization"
              name="preferred_organization"
              value={borrowForm.preferred_organization}
              onChange={updateBorrowForm}
              required
            />
          </div>

          <div className="form-field">
            <label htmlFor="return-date">Proposed return date</label>
            <input
              id="return-date"
              name="proposed_return_date"
              type="date"
              value={borrowForm.proposed_return_date}
              onChange={updateBorrowForm}
              required
            />
          </div>

          <div className="form-field full-width">
            <label htmlFor="borrow-purpose">Purpose</label>
            <textarea
              id="borrow-purpose"
              name="purpose"
              rows="3"
              value={borrowForm.purpose}
              onChange={updateBorrowForm}
              required
            />
          </div>

          <button type="submit" className="primary-btn" disabled={submitting}>
            {submitting ? "Submitting..." : "Submit Borrowing Request"}
          </button>
        </form>
      </section>

      <section className="redistribution-section">
        <div className="section-heading">
          <div>
            <h3>Lend Medicine</h3>
            <p>Record eligible stock details. Lending submission requires a backend endpoint.</p>
          </div>
        </div>

        <form className="redistribution-form">
          <div className="form-field">
            <label htmlFor="medicine-batch">Medicine batch</label>
            <input
              id="medicine-batch"
              name="medicine_batch"
              value={lendForm.medicine_batch}
              onChange={updateLendForm}
            />
          </div>

          <div className="form-field">
            <label htmlFor="eligible-quantity">Available eligible quantity</label>
            <input
              id="eligible-quantity"
              name="available_eligible_quantity"
              type="number"
              min="0"
              value={lendForm.available_eligible_quantity}
              onChange={updateLendForm}
            />
          </div>

          <div className="form-field">
            <label htmlFor="lend-expiry">Expiry date</label>
            <input
              id="lend-expiry"
              name="expiry_date"
              type="date"
              value={lendForm.expiry_date}
              onChange={updateLendForm}
            />
          </div>

          <div className="form-field">
            <label htmlFor="availability-status">Availability status</label>
            <select
              id="availability-status"
              name="availability_status"
              value={lendForm.availability_status}
              onChange={updateLendForm}
            >
              <option value="">Select status</option>
              <option value="Available">Available</option>
              <option value="Reserved">Reserved</option>
              <option value="Unavailable">Unavailable</option>
            </select>
          </div>

          <button type="button" className="primary-btn" disabled>
            Lending endpoint unavailable
          </button>
        </form>
      </section>

      <section className="redistribution-section">
        <div className="section-heading">
          <div>
            <h3>My Requests</h3>
            <p>Live borrowing requests returned by the backend.</p>
          </div>
        </div>

        {loading ? (
          <div className="page-loading">Loading borrowing requests...</div>
        ) : requests.length === 0 ? (
          <div className="empty-state">No borrowing requests found.</div>
        ) : (
          <div className="table-container">
            <table className="redistribution-table">
              <thead>
                <tr>
                  <th>Medicine</th>
                  <th>Quantity</th>
                  <th>Preferred organization</th>
                  <th>Return date</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {requests.map((request, index) => (
                  <tr key={request.id || request.request_id || index}>
                    <td>{getText(request, ["medicine", "medicine_name"])}</td>
                    <td>{getText(request, ["required_quantity", "quantity"])}</td>
                    <td>
                      {getText(request, [
                        "preferred_organization",
                        "lending_organization",
                      ])}
                    </td>
                    <td>
                      {getText(request, [
                        "proposed_return_date",
                        "return_date",
                      ])}
                    </td>
                    <td>
                      <span className="request-status">
                        {getText(request, ["status"], "Unknown")}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="redistribution-section">
        <div className="section-heading">
          <div>
            <h3>My Agreements</h3>
            <p>Approved borrowing agreements and return tracking.</p>
          </div>
        </div>

        {loading ? (
          <div className="page-loading">Loading agreements...</div>
        ) : agreements.length === 0 ? (
          <div className="empty-state">No borrowing agreements found.</div>
        ) : (
          <div className="table-container">
            <table className="redistribution-table">
              <thead>
                <tr>
                  <th>Medicine</th>
                  <th>Quantity</th>
                  <th>Lending organization</th>
                  <th>Return date</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {agreements.map((agreement, index) => (
                  <tr key={agreement.id || agreement.agreement_id || index}>
                    <td>
                      {getText(agreement, ["medicine", "medicine_name"])}
                    </td>
                    <td>
                      {getText(agreement, [
                        "quantity",
                        "agreed_quantity",
                      ])}
                    </td>
                    <td>
                      {getText(agreement, [
                        "lending_organization",
                        "lender",
                      ])}
                    </td>
                    <td>
                      {getText(agreement, [
                        "return_date",
                        "agreed_return_date",
                      ])}
                    </td>
                    <td>
                      <span className="request-status">
                        {getText(agreement, ["status"], "Unknown")}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export default Redistribution;
