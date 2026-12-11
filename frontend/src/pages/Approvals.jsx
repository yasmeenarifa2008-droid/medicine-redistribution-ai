import { useCallback, useEffect, useState } from "react";
import {
  approveBorrowingRequest,
  getBorrowingRequests,
  getResponseList,
  rejectBorrowingRequest,
} from "../services/api";

function getText(item, keys, fallback = "Not available") {
  for (const key of keys) {
    if (item?.[key] !== undefined && item[key] !== null && item[key] !== "") {
      return item[key];
    }
  }

  return fallback;
}

function canPerform(request, action) {
  const permissionKey = action === "approve" ? "can_approve" : "can_reject";

  if (typeof request?.[permissionKey] === "boolean") {
    return request[permissionKey];
  }

  if (Array.isArray(request?.allowed_actions)) {
    return request.allowed_actions.includes(action);
  }

  if (Array.isArray(request?.actions)) {
    return request.actions.includes(action);
  }

  if (request?.permissions && typeof request.permissions === "object") {
    return request.permissions[action] === true;
  }

  return false;
}

function Approvals() {
  const [requests, setRequests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [processingId, setProcessingId] = useState(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const loadRequests = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const response = await getBorrowingRequests();
      const allRequests = getResponseList(response, "requests", "items");
      setRequests(
        allRequests.filter(
          (request) =>
            getText(request, ["status"], "").toString().toLowerCase() ===
            "pending"
        )
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(loadRequests, 0);
    return () => window.clearTimeout(timer);
  }, [loadRequests]);

  const handleDecision = async (request, action) => {
    setProcessingId(request.id || request.request_id);
    setError("");
    setMessage("");

    try {
      const requestId = request.id || request.request_id;
      const response =
        action === "approve"
          ? await approveBorrowingRequest(requestId)
          : await rejectBorrowingRequest(requestId);

      setMessage(
        response.message ||
          `Request ${action === "approve" ? "approved" : "rejected"} successfully.`
      );
      await loadRequests();
    } catch (err) {
      setError(err.message);
    } finally {
      setProcessingId(null);
    }
  };

  return (
    <div className="approvals-page">
      <div className="page-heading">
        <div>
          <h2>Borrowing Approvals</h2>
          <p>Review pending requests. Actions appear only when authorized by the backend.</p>
        </div>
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

      {loading ? (
        <div className="page-loading">Loading pending requests...</div>
      ) : requests.length === 0 ? (
        <div className="empty-state">No pending borrowing requests require review.</div>
      ) : (
        <div className="table-container">
          <table className="redistribution-table">
            <thead>
              <tr>
                <th>Requesting organization</th>
                <th>Lending organization</th>
                <th>Medicine</th>
                <th>Quantity</th>
                <th>Proposed return date</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {requests.map((request, index) => {
                const requestId = request.id || request.request_id || index;
                const canApprove = canPerform(request, "approve");
                const canReject = canPerform(request, "reject");

                return (
                  <tr key={requestId}>
                    <td>
                      {getText(request, [
                        "requesting_organization",
                        "requesting_organization_name",
                        "requester",
                      ])}
                    </td>
                    <td>
                      {getText(request, [
                        "lending_organization",
                        "lending_organization_name",
                        "provider",
                      ])}
                    </td>
                    <td>{getText(request, ["medicine", "medicine_name"])}</td>
                    <td>{getText(request, ["quantity", "required_quantity"])}</td>
                    <td>
                      {getText(request, [
                        "proposed_return_date",
                        "return_date",
                      ])}
                    </td>
                    <td>
                      {canApprove || canReject ? (
                        <div className="approval-actions">
                          {canApprove && (
                            <button
                              className="approve-btn"
                              disabled={processingId === requestId}
                              onClick={() => handleDecision(request, "approve")}
                            >
                              Approve
                            </button>
                          )}
                          {canReject && (
                            <button
                              className="reject-btn"
                              disabled={processingId === requestId}
                              onClick={() => handleDecision(request, "reject")}
                            >
                              Reject
                            </button>
                          )}
                        </div>
                      ) : (
                        <span className="muted-text">No actions authorized</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default Approvals;
