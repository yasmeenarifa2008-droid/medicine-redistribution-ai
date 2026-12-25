import { useEffect, useMemo, useState } from "react";
import RedistributionV2Panel from "../components/RedistributionV2Panel";
import {
  completeTransfer,
  cancelRedistributionRequest,
  createRedistributionRequest,
  getAvailableBatches,
  getInventory,
  getOpenRedistributionRequests,
  getOrganizations,
  getRedistributionRequests,
  getTransfers,
  matchRedistributionRequest,
  submitRedistributionOffer,
} from "../services/api";

function normalizeMedicineName(name) {
  return String(name || "").trim().toLowerCase().replace(/\s+/g, " ");
}

function getRemainingOfferedQuantity(batch) {
  const reserved = Number(batch.reserved_quantity || 0);
  return Math.max(
    0,
    Math.min(
      Number(batch.quantity) - reserved,
      Number(batch.offered_quantity || 0) - reserved
    )
  );
}

function Redistribution({ organization, onOpenConversation }) {
  const [availableBatches, setAvailableBatches] = useState([]);
  const [ownBatches, setOwnBatches] = useState([]);
  const [organizations, setOrganizations] = useState([]);
  const [openRequests, setOpenRequests] = useState([]);
  const [requests, setRequests] = useState([]);
  const [transfers, setTransfers] = useState([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("All");
  const [showForm, setShowForm] = useState(false);
  const [requestMode, setRequestMode] = useState("open");
  const [formData, setFormData] = useState({
    batch_id: "",
    medicine_name: "",
    quantity: "",
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [offeringBatchId, setOfferingBatchId] = useState(null);
  const [matchingRequestId, setMatchingRequestId] = useState(null);
  const [cancellingRequestId, setCancellingRequestId] = useState(null);
  const [matchBatchByRequest, setMatchBatchByRequest] = useState({});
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
        openRequestResponse,
        requestResponse,
        transferResponse,
      ] = await Promise.all([
        getAvailableBatches(),
        getInventory(),
        getOrganizations(),
        getOpenRedistributionRequests(),
        getRedistributionRequests(),
        getTransfers(),
      ]);
      setAvailableBatches(availableResponse.batches);
      setOwnBatches(ownInventory);
      setOrganizations(organizationResponse.organizations);
      setOpenRequests(openRequestResponse.requests);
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
      getOpenRedistributionRequests(),
      getRedistributionRequests(),
      getTransfers(),
    ])
      .then(([
        availableResponse,
        ownInventory,
        organizationResponse,
        openRequestResponse,
        requestResponse,
        transferResponse,
      ]) => {
        if (!active) return;
        setAvailableBatches(availableResponse.batches);
        setOwnBatches(ownInventory);
        setOrganizations(organizationResponse.organizations);
        setOpenRequests(openRequestResponse.requests);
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

  const usesBatchRequest =
    requestMode === "batch" && availableBatches.length > 0;

  const filteredRequests = useMemo(
    () =>
      requests.filter((request) => {
        const batch = batchById.get(request.batch_id);
        const requestOrganization = organizationById.get(
          request.requesting_organization_id
        );
        const terms = [
          request.medicine_name,
          batch?.medicine_name,
          batch?.batch_number,
          requestOrganization?.name || request.requesting_organization_name,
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
      const request = {
        requested_quantity: Number(formData.quantity),
        ...(usesBatchRequest
          ? { batch_id: Number(formData.batch_id) }
          : { medicine_name: formData.medicine_name.trim() }),
      };
      const response = await createRedistributionRequest(request);
      setNotice(response.message);
      setFormData({ batch_id: "", medicine_name: "", quantity: "" });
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

  const matchOpenRequest = async (requestId) => {
    const batchId = Number(matchBatchByRequest[requestId]);
    if (!Number.isInteger(batchId) || batchId <= 0) {
      setError("Select one of your approved batches to match this request.");
      return;
    }

    setError("");
    setNotice("");
    setMatchingRequestId(requestId);
    try {
      const response = await matchRedistributionRequest(requestId, batchId);
      setNotice(response.message);
      await loadRedistribution();
    } catch (matchError) {
      setError(matchError.message);
    } finally {
      setMatchingRequestId(null);
    }
  };

  const cancelRequest = async (requestId) => {
    setError("");
    setNotice("");
    setCancellingRequestId(requestId);
    try {
      const response = await cancelRedistributionRequest(requestId);
      setNotice(response.message);
      await loadRedistribution();
    } catch (cancelError) {
      setError(cancelError.message);
    } finally {
      setCancellingRequestId(null);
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
            submit requests now. Verified partners can see open needs after
            your organization is verified, and an administrator must verify
            your organization before a transfer can be approved.
          </>
        ) : (
          <>
            <strong>Human verification required:</strong> Open needs can be
            matched to eligible partner offers. An administrator must still
            review matched requests; approval is not available in this browser.
          </>
        )}
      </div>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice && <div className="alert alert-info" role="status">{notice}</div>}

      <RedistributionV2Panel organization={organization} onOpenConversation={onOpenConversation} />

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
                <th>Remaining offer</th>
                <th>Reserved</th>
                <th>Expiry</th>
                <th>Offer status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="8" className="empty-table">Loading inventory...</td></tr>
              ) : ownBatches.length ? (
                ownBatches.map((batch) => {
                  const eligible =
                    batch.quantity > 0 &&
                    batch.expiry_date >= new Date().toISOString().slice(0, 10);
                  const hasOfferedSurplus =
                    Number(batch.offered_quantity) > 0;
                  const remainingOffer =
                    getRemainingOfferedQuantity(batch);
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
                    remainingOffer > 0 &&
                    organization?.is_verified;
                  const offerFullyReserved =
                    batch.batch_status === "available" &&
                    hasOfferedSurplus &&
                    remainingOffer === 0;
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
                        {hasOfferedSurplus ? remainingOffer : "—"}
                      </td>
                      <td>{batch.reserved_quantity || 0}</td>
                      <td>{batch.expiry_date}</td>
                      <td>
                        {batch.batch_status === "pending_review"
                          ? "Pending review"
                          : alreadyListed
                            ? `Available to partners (${remainingOffer})`
                            : offerFullyReserved
                              ? "All offered stock is reserved"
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
                              max={batch.quantity - (batch.reserved_quantity || 0)}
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
                  <td colSpan="8" className="empty-table">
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
            Request medicine for {organization?.name || "your organization"}.
            If no partner offer is listed, submit an open request for verified
            organizations to review.
          </p>
          <form onSubmit={submitRequest} className="redistribution-form">
            {availableBatches.length > 0 && (
              <fieldset className="request-mode-field">
                <legend>Request type</legend>
                <label>
                  <input
                    type="radio"
                    name="request_mode"
                    value="open"
                    checked={requestMode === "open"}
                    onChange={() => {
                      setRequestMode("open");
                      setFormData((previous) => ({
                        ...previous,
                        batch_id: "",
                      }));
                    }}
                  />
                  <span>Request another medicine</span>
                </label>
                <label>
                  <input
                    type="radio"
                    name="request_mode"
                    value="batch"
                    checked={requestMode === "batch"}
                    onChange={() => {
                      setRequestMode("batch");
                      setFormData((previous) => ({
                        ...previous,
                        medicine_name: "",
                      }));
                    }}
                  />
                  <span>Request a listed batch</span>
                </label>
              </fieldset>
            )}
            <div className="form-field">
              {usesBatchRequest ? (
                <>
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
                </>
              ) : (
                <>
                  <label htmlFor="medicine_name">Medicine needed</label>
                  <input
                    id="medicine_name"
                    type="text"
                    name="medicine_name"
                    value={formData.medicine_name}
                    onChange={updateForm}
                    minLength="2"
                    maxLength="150"
                    placeholder="Enter the exact medicine name and strength"
                    required
                  />
                </>
              )}
              {!usesBatchRequest && !loading && (
                <small className="redistribution-stock-empty">
                  {availableBatches.length
                    ? "This open need is visible to verified partners and does not reserve stock. Partners can match an exact medicine name."
                    : "No partner surplus is listed right now. This creates an open need—not a stock reservation or guarantee. Verified partners can match an exact medicine-name offer, and an administrator must still approve any transfer."}
                  {!availableBatches.length && (
                    <button
                      type="button"
                      className="btn btn-outline-secondary btn-sm"
                      onClick={loadRedistribution}
                      disabled={loading}
                    >
                      Refresh eligible stock
                    </button>
                  )}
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
                step="1"
                max={usesBatchRequest
                  ? availableBatches.find(
                    (batch) => batch.id === Number(formData.batch_id)
                  )?.quantity
                  : undefined}
                required
              />
            </div>
            <button type="submit" className="primary-btn" disabled={saving || loading}>
              {saving
                ? "Submitting..."
                : usesBatchRequest
                  ? "Submit for Review"
                  : "Submit Open Request"}
            </button>
          </form>
        </div>
      )}

      {organization?.is_verified && (
        <div className="redistribution-section">
          <div className="section-heading">
            <div>
              <h3>Open Requests from Partner Organizations</h3>
              <p>
                Match only requests that exactly match an approved surplus
                offer in your inventory. Human review is still required.
              </p>
            </div>
          </div>
          <div className="table-container">
            <table className="redistribution-table">
              <thead>
                <tr>
                  <th>Medicine needed</th>
                  <th>Quantity</th>
                  <th>Requesting organization</th>
                  <th>Your eligible batch</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr>
                    <td colSpan="5" className="empty-table">
                      Loading open partner requests...
                    </td>
                  </tr>
                ) : openRequests.length ? (
                  openRequests.map((request) => {
                    const matchableBatches = ownBatches.filter((batch) => (
                      batch.batch_status === "available" &&
                      batch.expiry_date >= new Date().toISOString().slice(0, 10) &&
                      normalizeMedicineName(batch.medicine_name) ===
                        normalizeMedicineName(request.medicine_name) &&
                      getRemainingOfferedQuantity(batch) >=
                        request.requested_quantity
                    ));

                    return (
                      <tr key={request.id}>
                        <td>{request.medicine_name}</td>
                        <td>{request.requested_quantity}</td>
                        <td>{request.requesting_organization_name}</td>
                        <td>
                          {matchableBatches.length ? (
                            <select
                              value={matchBatchByRequest[request.id] || ""}
                              onChange={(event) => {
                                const { value } = event.target;
                                setMatchBatchByRequest((previous) => ({
                                  ...previous,
                                  [request.id]: value,
                                }));
                              }}
                              aria-label={`Batch for request ${request.id}`}
                            >
                              <option value="">Select matching batch</option>
                              {matchableBatches.map((batch) => (
                                <option key={batch.id} value={batch.id}>
                                  {batch.batch_number} — {getRemainingOfferedQuantity(batch)} units;
                                  {" "}expires {batch.expiry_date}
                                </option>
                              ))}
                            </select>
                          ) : (
                            "No matching approved surplus offer"
                          )}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-primary"
                            onClick={() => matchOpenRequest(request.id)}
                            disabled={
                              matchingRequestId === request.id ||
                              !matchableBatches.length ||
                              !matchBatchByRequest[request.id]
                            }
                          >
                            {matchingRequestId === request.id
                              ? "Matching..."
                              : "Match request"}
                          </button>
                        </td>
                      </tr>
                    );
                  })
                ) : (
                  <tr>
                    <td colSpan="5" className="empty-table">
                      No open partner medicine requests are available.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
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
            <option value="cancelled">Cancelled</option>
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
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="7" className="empty-table">Loading requests...</td></tr>
              ) : filteredRequests.length ? (
                filteredRequests.map((request) => {
                  const batch = batchById.get(request.batch_id);
                  const requester = organizationById.get(request.requesting_organization_id);
                  return (
                    <tr key={request.id}>
                      <td>{request.medicine_name || batch?.medicine_name || `Batch #${request.batch_id}`}</td>
                      <td>
                        {request.batch_number || batch?.batch_number ||
                          (request.batch_id ? "—" : "Awaiting match")}
                      </td>
                      <td>{request.requested_quantity}</td>
                      <td>{request.requesting_organization_name || requester?.name || `Organization #${request.requesting_organization_id}`}</td>
                      <td>{request.created_at ? new Date(request.created_at).toLocaleDateString() : "—"}</td>
                      <td>
                        <span className={`request-status ${request.status}`}>
                          {request.status === "pending" && !request.batch_id
                            ? "Open · awaiting match"
                            : request.status}
                        </span>
                      </td>
                      <td>
                        {request.requesting_organization_id === organization?.id &&
                        request.status === "pending" ? (
                          <button
                            type="button"
                            className="btn btn-sm btn-outline-danger"
                            onClick={() => cancelRequest(request.id)}
                            disabled={cancellingRequestId === request.id}
                          >
                            {cancellingRequestId === request.id
                              ? "Cancelling..."
                              : "Cancel"}
                          </button>
                        ) : "—"}
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr><td colSpan="7" className="empty-table">No redistribution requests found.</td></tr>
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
