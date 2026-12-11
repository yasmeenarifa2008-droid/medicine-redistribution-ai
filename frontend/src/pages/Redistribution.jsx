import { useEffect, useMemo, useState } from "react";
import {
  completeTransfer,
  createRedistributionRequest,
  getAvailableBatches,
  getInventory,
  getOrganizations,
  getRedistributionRequests,
  getTransfers,
  submitRedistributionOffer,
} from "../services/api";

function Redistribution({ organization }) {
  const [availableBatches, setAvailableBatches] = useState([]);
  const [ownBatches, setOwnBatches] = useState([]);
  const [organizations, setOrganizations] = useState([]);
  const [requests, setRequests] = useState([]);
  const [transfers, setTransfers] = useState([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("All");
  const [showForm, setShowForm] = useState(false);
  const [formData, setFormData] = useState({ batch_id: "", quantity: "" });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [offeringBatchId, setOfferingBatchId] = useState(null);
  const [offerQuantities, setOfferQuantities] = useState({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadRedistribution = async () => {
    setLoading(true);
    setError("");
    try {
      const [
        availableResponse,
        ownInventory,
        organizationResponse,
        requestResponse,
        transferResponse,
      ] = await Promise.all([
        getAvailableBatches(),
        getInventory(),
        getOrganizations(),
        getRedistributionRequests(),
        getTransfers(),
      ]);
      setAvailableBatches(availableResponse.batches);
      setOwnBatches(ownInventory);
      setOrganizations(organizationResponse.organizations);
      setRequests(requestResponse.requests);
      setTransfers(transferResponse.transfers);
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    Promise.all([
      getAvailableBatches(),
      getInventory(),
      getOrganizations(),
      getRedistributionRequests(),
      getTransfers(),
    ])
      .then(([
        availableResponse,
        ownInventory,
        organizationResponse,
        requestResponse,
        transferResponse,
      ]) => {
        if (!active) return;
        setAvailableBatches(availableResponse.batches);
        setOwnBatches(ownInventory);
        setOrganizations(organizationResponse.organizations);
        setRequests(requestResponse.requests);
        setTransfers(transferResponse.transfers);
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

  const batchById = useMemo(() => {
    const map = new Map();
    [...availableBatches, ...ownBatches].forEach((batch) => {
      map.set(batch.id, batch);
    });
    return map;
  }, [availableBatches, ownBatches]);

  const organizationById = useMemo(
    () => new Map(organizations.map((item) => [item.id, item])),
    [organizations]
  );

  const filteredRequests = useMemo(
    () =>
      requests.filter((request) => {
        const batch = batchById.get(request.batch_id);
        const requestOrganization = organizationById.get(
          request.requesting_organization_id
        );
        const terms = [
          batch?.medicine_name,
          batch?.batch_number,
          requestOrganization?.name,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        return (
          terms.includes(search.toLowerCase()) &&
          (statusFilter === "All" || request.status === statusFilter.toLowerCase())
        );
      }),
    [requests, batchById, organizationById, search, statusFilter]
  );

  const updateForm = (event) => {
    setFormData((previous) => ({
      ...previous,
      [event.target.name]: event.target.value,
    }));
  };

  const submitRequest = async (event) => {
    event.preventDefault();
    setError("");
    setNotice("");
    setSaving(true);
    try {
      const response = await createRedistributionRequest({
        batch_id: Number(formData.batch_id),
        requested_quantity: Number(formData.quantity),
      });
      setNotice(response.message);
      setFormData({ batch_id: "", quantity: "" });
      setShowForm(false);
      await loadRedistribution();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setSaving(false);
    }
  };

  const markTransferComplete = async (transferId) => {
    setError("");
    setNotice("");
    try {
      const response = await completeTransfer(transferId);
      setNotice(response.message);
      await loadRedistribution();
    } catch (requestError) {
      setError(requestError.message);
    }
  };

  const offerOwnBatch = async (batchId) => {
    setError("");
    setNotice("");
    const offeredQuantity = Number(offerQuantities[batchId]);
    if (!Number.isInteger(offeredQuantity) || offeredQuantity <= 0) {
      setError("Enter a positive surplus quantity to offer.");
      return;
    }

    setOfferingBatchId(batchId);
    try {
      const response = await submitRedistributionOffer(
        batchId,
        offeredQuantity
      );
      setNotice(response.message);
      await loadRedistribution();
    } catch (offerError) {
      setError(offerError.message);
    } finally {
      setOfferingBatchId(null);
    }
  };

  const countStatus = (status) =>
    requests.filter((request) => request.status === status).length;

  return (
    <div className="redistribution-page">
      <div className="page-heading">
        <div>
          <h2>Redistribution Management</h2>
          <p>Request eligible stock and track reviewer-approved transfers.</p>
        </div>
        <button
          className="primary-btn"
          onClick={() => {
            setError("");
            setNotice("");
            setShowForm((open) => !open);
          }}
        >
          {showForm ? "Close Form" : "+ Create Request"}
        </button>
      </div>

      <div className="redistribution-notice">
        {!organization?.is_verified ? (
          <>
            <strong>Organization verification pending:</strong> You can
            submit requests for review now. An administrator must verify
            your organization before a transfer can be approved.
          </>
        ) : (
          <>
            <strong>Human verification required:</strong> Requests remain
            pending until an administrator reviews eligibility. Approval is
            not available in this browser; never enter an administrator key
            here.
          </>
        )}
      </div>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice && <div className="alert alert-info" role="status">{notice}</div>}

      <div className="redistribution-stats">
        <div className="redistribution-stat">
          <span>Total Requests</span>
          <h3>{loading ? "—" : requests.length}</h3>
        </div>
        <div className="redistribution-stat">
          <span>Pending</span>
          <h3>{loading ? "—" : countStatus("pending")}</h3>
        </div>
        <div className="redistribution-stat">
          <span>Approved</span>
          <h3>{loading ? "—" : countStatus("approved")}</h3>
        </div>
        <div className="redistribution-stat">
          <span>Completed</span>
          <h3>{loading ? "—" : countStatus("completed")}</h3>
        </div>
      </div>

      <div className="redistribution-section">
        <div className="section-heading">
          <div>
            <h3>Offer Your Inventory</h3>
            <p>
              Choose only the surplus quantity you are willing to share.
              Approved offers reveal that quantity, not your remaining inventory,
              to verified partner organizations.
            </p>
          </div>
        </div>
        <div className="table-container">
          <table className="redistribution-table">
            <thead>
              <tr>
                <th>Medicine</th>
                <th>Batch</th>
                <th>In stock</th>
                <th>Offer surplus</th>
                <th>Expiry</th>
                <th>Offer status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="7" className="empty-table">Loading inventory...</td></tr>
              ) : ownBatches.length ? (
                ownBatches.map((batch) => {
                  const eligible =
                    batch.quantity > 0 &&
                    batch.expiry_date >= new Date().toISOString().slice(0, 10);
                  const hasOfferedSurplus =
                    Number(batch.offered_quantity) > 0;
                  const canOffer =
                    eligible &&
                    (
                      ["unlisted", "offer_rejected"].includes(batch.batch_status) ||
                      (
                        batch.batch_status === "available" &&
                        !hasOfferedSurplus
                      )
                    );
                  const alreadyListed =
                    batch.batch_status === "available" &&
                    hasOfferedSurplus &&
                    organization?.is_verified;
                  const awaitingOrganizationVerification =
                    batch.batch_status === "available" &&
                    hasOfferedSurplus &&
                    !organization?.is_verified;

                  return (
                    <tr key={batch.id}>
                      <td>{batch.medicine_name}</td>
                      <td>{batch.batch_number}</td>
                      <td>{batch.quantity}</td>
                      <td>
                        {hasOfferedSurplus ? batch.offered_quantity : "—"}
                      </td>
                      <td>{batch.expiry_date}</td>
                      <td>
                        {batch.batch_status === "pending_review"
                          ? "Pending review"
                          : alreadyListed
                            ? `Available to partners (${batch.offered_quantity})`
                            : awaitingOrganizationVerification
                              ? `Organization verification required (${batch.offered_quantity} offered)`
                            : batch.batch_status === "offer_rejected"
                              ? "Offer rejected"
                              : batch.batch_status === "available"
                                ? "No surplus listed"
                                : batch.batch_status === "unlisted"
                                  ? "Not listed"
                                  : batch.batch_status}
                      </td>
                      <td>
                        {canOffer ? (
                          <div className="redistribution-offer-action">
                            <input
                              className="form-control form-control-sm"
                              type="number"
                              min="1"
                              max={batch.quantity}
                              step="1"
                              aria-label={`Surplus quantity for ${batch.medicine_name} batch ${batch.batch_number}`}
                              value={offerQuantities[batch.id] || ""}
                              onChange={(event) => {
                                const { value } = event.target;
                                setOfferQuantities((previous) => ({
                                  ...previous,
                                  [batch.id]: value,
                                }));
                              }}
                              disabled={offeringBatchId !== null}
                            />
                            <button
                              className="btn btn-sm btn-outline-primary"
                              onClick={() => offerOwnBatch(batch.id)}
                              disabled={offeringBatchId !== null}
                            >
                              {offeringBatchId === batch.id
                                ? "Submitting..."
                                : "Submit offer"}
                            </button>
                          </div>
                        ) : alreadyListed ||
                          awaitingOrganizationVerification ||
                          batch.batch_status === "pending_review" ? (
                          "—"
                        ) : !eligible ? "Not eligible" : "—"}
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan="7" className="empty-table">
                    Add a medicine batch in Inventory before offering stock.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {!organization?.is_verified && (
          <small className="redistribution-stock-empty">
            An administrator must verify your organization and approve the
            offer before partner organizations can request this stock.
          </small>
        )}
      </div>

      {showForm && (
        <div className="redistribution-form-card">
          <h3>Create Redistribution Request</h3>
          <p>
            Request stock from another verified organization for{" "}
            {organization?.name || "your organization"}.
          </p>
          <form onSubmit={submitRequest} className="redistribution-form">
            <div className="form-field">
              <label htmlFor="batch_id">
                Available stock from another organization
              </label>
              <select
                id="batch_id"
                name="batch_id"
                value={formData.batch_id}
                onChange={updateForm}
                required
              >
                <option value="">Select an eligible batch</option>
                {availableBatches.map((batch) => (
                  <option key={batch.id} value={batch.id}>
                    {batch.medicine_name} — {batch.batch_number} ({batch.quantity} units; expires {batch.expiry_date})
                  </option>
                ))}
              </select>
              {!availableBatches.length && !loading && (
                <small className="redistribution-stock-empty">
                  No eligible stock is available. Another active, verified
                  organization must have an unexpired available batch before
                  you can submit a request.
                  <button
                    type="button"
                    className="btn btn-outline-secondary btn-sm"
                    onClick={loadRedistribution}
                    disabled={loading}
                  >
                    Refresh eligible stock
                  </button>
                </small>
              )}
            </div>
            <div className="form-field">
              <label htmlFor="quantity">Requested quantity</label>
              <input
                id="quantity"
                type="number"
                name="quantity"
                value={formData.quantity}
                onChange={updateForm}
                min="1"
                max={availableBatches.find((batch) => batch.id === Number(formData.batch_id))?.quantity}
                required
              />
            </div>
            <button type="submit" className="primary-btn" disabled={saving || !availableBatches.length}>
              {saving ? "Submitting..." : "Submit for Review"}
            </button>
          </form>
        </div>
      )}

      <div className="redistribution-section">
        <div className="section-heading">
          <div>
            <h3>Redistribution Requests</h3>
            <p>Requests made by or against your organization.</p>
          </div>
        </div>
        <div className="redistribution-filters">
          <input
            type="search"
            placeholder="Search medicine, batch or organization..."
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
            <option value="All">All Statuses</option>
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="completed">Completed</option>
          </select>
        </div>
        <div className="table-container">
          <table className="redistribution-table">
            <thead>
              <tr>
                <th>Medicine</th>
                <th>Batch</th>
                <th>Quantity</th>
                <th>Requesting Organization</th>
                <th>Date</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="6" className="empty-table">Loading requests...</td></tr>
              ) : filteredRequests.length ? (
                filteredRequests.map((request) => {
                  const batch = batchById.get(request.batch_id);
                  const requester = organizationById.get(request.requesting_organization_id);
                  return (
                    <tr key={request.id}>
                      <td>{batch?.medicine_name || `Batch #${request.batch_id}`}</td>
                      <td>{batch?.batch_number || "—"}</td>
                      <td>{request.requested_quantity}</td>
                      <td>{requester?.name || `Organization #${request.requesting_organization_id}`}</td>
                      <td>{request.created_at ? new Date(request.created_at).toLocaleDateString() : "—"}</td>
                      <td>
                        <span className={`request-status ${request.status}`}>
                          {request.status}
                        </span>
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr><td colSpan="6" className="empty-table">No redistribution requests found.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="redistribution-section">
        <div className="section-heading">
          <div>
            <h3>Transfers</h3>
            <p>Only the receiving organization can mark an approved transfer complete.</p>
          </div>
        </div>
        <div className="table-container">
          <table className="redistribution-table">
            <thead>
              <tr>
                <th>Transfer</th>
                <th>Request</th>
                <th>Status</th>
                <th>Created</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {transfers.length ? transfers.map((transfer) => {
                const request = requests.find((item) => item.id === transfer.request_id);
                const mayComplete =
                  transfer.status === "approved" &&
                  request?.requesting_organization_id === organization?.id;
                return (
                  <tr key={transfer.id}>
                    <td>#{transfer.id}</td>
                    <td>#{transfer.request_id}</td>
                    <td>{transfer.status}</td>
                    <td>{transfer.created_at ? new Date(transfer.created_at).toLocaleDateString() : "—"}</td>
                    <td>
                      {mayComplete ? (
                        <button className="btn btn-sm btn-success" onClick={() => markTransferComplete(transfer.id)}>
                          Mark received
                        </button>
                      ) : "—"}
                    </td>
                  </tr>
                );
              }) : (
                <tr><td colSpan="5" className="empty-table">No transfers found.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export default Redistribution;
