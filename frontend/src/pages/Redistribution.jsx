
import { useMemo, useState } from "react";

const initialRequests = [
  {
    id: 1,
    medicine: "Paracetamol",
    batch: "PCM101",
    quantity: 100,
    organization: "City Care Hospital",
    date: "2026-12-08",
    status: "Pending",
    verification: "Awaiting professional verification",
  },
  {
    id: 2,
    medicine: "Amoxicillin",
    batch: "AMX202",
    quantity: 50,
    organization: "Helping Hands Foundation",
    date: "2026-12-07",
    status: "Approved",
    verification: "Eligibility verified",
  },
  {
    id: 3,
    medicine: "Cetirizine",
    batch: "CTZ303",
    quantity: 30,
    organization: "Community Health Centre",
    date: "2026-12-05",
    status: "Completed",
    verification: "Eligibility verified",
  },
];

const organizations = [
  {
    name: "City Care Hospital",
    type: "Hospital",
    location: "Rajahmundry",
    status: "Authorized",
  },
  {
    name: "Helping Hands Foundation",
    type: "NGO",
    location: "Kakinada",
    status: "Authorized",
  },
  {
    name: "Community Health Centre",
    type: "Health Centre",
    location: "Vijayawada",
    status: "Authorized",
  },
];

function Redistribution() {
  const [requests, setRequests] = useState(initialRequests);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("All");
  const [showForm, setShowForm] = useState(false);

  const [formData, setFormData] = useState({
    medicine: "",
    batch: "",
    quantity: "",
    organization: "",
  });

  const filteredRequests = useMemo(() => {
    return requests.filter((request) => {
      const matchesSearch =
        request.medicine.toLowerCase().includes(search.toLowerCase()) ||
        request.organization.toLowerCase().includes(search.toLowerCase()) ||
        request.batch.toLowerCase().includes(search.toLowerCase());

      const matchesStatus =
        statusFilter === "All" || request.status === statusFilter;

      return matchesSearch && matchesStatus;
    });
  }, [requests, search, statusFilter]);

  const updateForm = (event) => {
    const { name, value } = event.target;
    setFormData((previous) => ({
      ...previous,
      [name]: value,
    }));
  };

  const createRequest = (event) => {
    event.preventDefault();

    if (
      !formData.medicine.trim() ||
      !formData.batch.trim() ||
      !formData.quantity ||
      Number(formData.quantity) <= 0 ||
      !formData.organization
    ) {
      alert("Please enter valid details in all fields.");
      return;
    }

    const newRequest = {
      id: Date.now(),
      medicine: formData.medicine.trim(),
      batch: formData.batch.trim(),
      quantity: Number(formData.quantity),
      organization: formData.organization,
      date: new Date().toISOString().slice(0, 10),
      status: "Pending",
      verification: "Awaiting professional verification",
    };

    setRequests((previous) => [newRequest, ...previous]);
    setFormData({
      medicine: "",
      batch: "",
      quantity: "",
      organization: "",
    });
    setShowForm(false);
  };

  const updateStatus = (id, newStatus) => {
    const selectedRequest = requests.find((request) => request.id === id);

    if (
      ["Approved", "Completed"].includes(newStatus) &&
      selectedRequest?.verification !== "Eligibility verified"
    ) {
      alert("Professional verification is required before approval.");
      return;
    }

    setRequests((previous) =>
      previous.map((request) =>
        request.id === id
          ? { ...request, status: newStatus }
          : request
      )
    );
  };

  return (
    <div className="redistribution-page">
      <div className="page-heading">
        <div>
          <h2>Redistribution Management</h2>
          <p>Monitor requests and authorized organization connections.</p>
        </div>

        <button
          className="primary-btn"
          onClick={() => setShowForm(!showForm)}
        >
          {showForm ? "Close Form" : "+ Create Request"}
        </button>
      </div>

      <div className="redistribution-notice">
        <strong>Verification required:</strong> These sample records are for
        frontend demonstration only. A request must not be treated as an
        approved redistribution until an authorized professional verifies
        the medicine's eligibility.
      </div>

      <div className="redistribution-stats">
        <div className="redistribution-stat">
          <span>Total Requests</span>
          <h3>{requests.length}</h3>
        </div>

        <div className="redistribution-stat">
          <span>Pending</span>
          <h3>{requests.filter((item) => item.status === "Pending").length}</h3>
        </div>

        <div className="redistribution-stat">
          <span>Approved</span>
          <h3>{requests.filter((item) => item.status === "Approved").length}</h3>
        </div>

        <div className="redistribution-stat">
          <span>Completed</span>
          <h3>{requests.filter((item) => item.status === "Completed").length}</h3>
        </div>
      </div>

      {showForm && (
        <div className="redistribution-form-card">
          <h3>Create Redistribution Request</h3>
          <p>New requests remain pending until professional verification.</p>

          <form onSubmit={createRequest} className="redistribution-form">
            <div className="form-field">
              <label>Medicine Name</label>
              <input
                type="text"
                name="medicine"
                value={formData.medicine}
                onChange={updateForm}
                placeholder="Enter medicine name"
                required
              />
            </div>

            <div className="form-field">
              <label>Batch Number</label>
              <input
                type="text"
                name="batch"
                value={formData.batch}
                onChange={updateForm}
                placeholder="Enter batch number"
                required
              />
            </div>

            <div className="form-field">
              <label>Requested Quantity</label>
              <input
                type="number"
                name="quantity"
                value={formData.quantity}
                onChange={updateForm}
                placeholder="Enter quantity"
                min="1"
                required
              />
            </div>

            <div className="form-field">
              <label>Receiving Organization</label>
              <select
                name="organization"
                value={formData.organization}
                onChange={updateForm}
                required
              >
                <option value="">Select organization</option>
                {organizations.map((org) => (
                  <option key={org.name} value={org.name}>
                    {org.name}
                  </option>
                ))}
              </select>
            </div>

            <button type="submit" className="primary-btn">
              Submit Request
            </button>
          </form>
        </div>
      )}

      <div className="redistribution-section">
        <div className="section-heading">
          <div>
            <h3>Redistribution Requests</h3>
            <p>Search and track request progress.</p>
          </div>
        </div>

        <div className="redistribution-filters">
          <input
            type="text"
            placeholder="Search medicine, batch or organization..."
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />

          <select
            value={statusFilter}
            onChange={(event) => setStatusFilter(event.target.value)}
          >
            <option value="All">All Statuses</option>
            <option value="Pending">Pending</option>
            <option value="Approved">Approved</option>
            <option value="Rejected">Rejected</option>
            <option value="Completed">Completed</option>
          </select>
        </div>

        <div className="table-container">
          <table className="redistribution-table">
            <thead>
              <tr>
                <th>Medicine</th>
                <th>Batch</th>
                <th>Quantity</th>
                <th>Receiving Organization</th>
                <th>Request Date</th>
                <th>Verification</th>
                <th>Status</th>
                <th>Update Status</th>
              </tr>
            </thead>

            <tbody>
              {filteredRequests.length > 0 ? (
                filteredRequests.map((request) => (
                  <tr key={request.id}>
                    <td>{request.medicine}</td>
                    <td>{request.batch}</td>
                    <td>{request.quantity}</td>
                    <td>{request.organization}</td>
                    <td>{request.date}</td>
                    <td>{request.verification}</td>
                    <td>
                      <span
                        className={`request-status ${request.status.toLowerCase()}`}
                      >
                        {request.status}
                      </span>
                    </td>
                    <td>
                      <select
                        value={request.status}
                        onChange={(event) =>
                          updateStatus(request.id, event.target.value)
                        }
                        aria-label={`Update status for ${request.medicine}`}
                      >
                        <option value="Pending">Pending</option>
                        <option value="Approved">Approved</option>
                        <option value="Rejected">Rejected</option>
                        <option value="Completed">Completed</option>
                      </select>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan="8" className="empty-table">
                    No redistribution requests found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="redistribution-section">
        <div className="section-heading">
          <div>
            <h3>Authorized Organization Directory</h3>
            <p>Sample organizations for frontend demonstration.</p>
          </div>
        </div>

        <div className="organization-grid">
          {organizations.map((org) => (
            <div className="organization-card" key={org.name}>
              <div className="organization-icon">🏥</div>
              <h4>{org.name}</h4>
              <p>{org.type}</p>
              <p>Location: {org.location}</p>
              <span className="organization-authorized">{org.status}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export default Redistribution;
