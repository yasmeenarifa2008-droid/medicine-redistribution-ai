import { useEffect, useMemo, useState } from "react";
import {
  addInventoryBatch,
  getInventory,
  updateInventoryBatch,
} from "../services/api";

const emptyForm = {
  medicine_name: "",
  manufacturer: "",
  batch_number: "",
  manufacturing_date: "",
  expiry_date: "",
  quantity: "",
  storage_requirements: "",
};

function getStatus(expiryDate) {
  const expiry = new Date(`${expiryDate}T00:00:00`);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = Math.ceil((expiry - today) / 86400000);
  if (days < 0) return "Expired";
  if (days <= 7) return "Critical";
  if (days <= 30) return "Expiring Soon";
  if (days <= 90) return "Monitor";
  return "Safe";
}

function Inventory() {
  const [medicines, setMedicines] = useState([]);
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editId, setEditId] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadInventory = async () => {
    setLoading(true);
    setError("");
    try {
      setMedicines(await getInventory());
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    getInventory()
      .then((response) => {
        if (active) setMedicines(response);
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

  const filteredMedicines = useMemo(
    () =>
      medicines.filter((medicine) =>
        `${medicine.medicine_name} ${medicine.batch_number}`
          .toLowerCase()
          .includes(search.toLowerCase())
      ),
    [medicines, search]
  );

  const handleChange = (event) => {
    setForm((previous) => ({
      ...previous,
      [event.target.name]: event.target.value,
    }));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setSuccess("");

    if (new Date(form.expiry_date) <= new Date(form.manufacturing_date)) {
      setError("Expiry date must be after the manufacturing date.");
      return;
    }

    setSaving(true);
    try {
      const payload = {
        ...form,
        quantity: Number(form.quantity),
      };
      const saved = editId === null
        ? await addInventoryBatch(payload)
        : await updateInventoryBatch(editId, payload);
      setMedicines((previous) =>
        editId === null
          ? [...previous, saved]
          : previous.map((item) => item.id === editId ? saved : item)
      );
      setSuccess(
        `${saved.medicine_name} batch ${saved.batch_number} was ${editId === null ? "saved" : "updated"}.`
      );
      setForm(emptyForm);
      setEditId(null);
      setShowForm(false);
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setSaving(false);
    }
  };

  const expiringCount = medicines.filter((medicine) =>
    ["Critical", "Expiring Soon"].includes(getStatus(medicine.expiry_date))
  ).length;
  const expiredCount = medicines.filter(
    (medicine) => getStatus(medicine.expiry_date) === "Expired"
  ).length;

  return (
    <div className="inventory-page">
      <div className="inventory-heading">
        <div>
          <h2>Medicine Inventory</h2>
          <p>Manage and monitor your organization&apos;s medicine stock.</p>
        </div>
        <div>
          <button
            className="btn btn-outline-success me-2"
            onClick={loadInventory}
            disabled={loading}
          >
            Refresh
          </button>
          <button
            className="btn btn-success"
            onClick={() => {
              setSuccess("");
              setError("");
              setForm(emptyForm);
              setEditId(null);
              setShowForm(true);
            }}
          >
            + Add Medicine
          </button>
        </div>
      </div>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {success && <div className="alert alert-success" role="status">{success}</div>}

      <div className="inventory-summary">
        <div className="inventory-summary-card">
          <span>Total Records</span>
          <h3>{loading ? "—" : medicines.length}</h3>
        </div>
        <div className="inventory-summary-card">
          <span>Expiring Soon</span>
          <h3>{loading ? "—" : expiringCount}</h3>
        </div>
        <div className="inventory-summary-card">
          <span>Expired Records</span>
          <h3>{loading ? "—" : expiredCount}</h3>
        </div>
      </div>

      {showForm && (
        <div className="inventory-form-card">
          <h3>{editId === null ? "Add New Medicine Batch" : "Edit Medicine Batch"}</h3>
          <form onSubmit={handleSubmit}>
            <div className="inventory-form-grid">
              <input
                className="form-control"
                name="medicine_name"
                placeholder="Medicine Name"
                value={form.medicine_name}
                onChange={handleChange}
                minLength="2"
                maxLength="150"
                required
              />
              <input
                className="form-control"
                name="manufacturer"
                placeholder="Manufacturer"
                value={form.manufacturer}
                onChange={handleChange}
                required
              />
              <input
                className="form-control"
                name="batch_number"
                placeholder="Batch Number"
                value={form.batch_number}
                onChange={handleChange}
                required
              />
              <input
                className="form-control"
                type="number"
                name="quantity"
                placeholder="Quantity"
                min="0"
                step="1"
                value={form.quantity}
                onChange={handleChange}
                required
              />
              <label>
                Manufacturing Date
                <input
                  className="form-control"
                  type="date"
                  name="manufacturing_date"
                  value={form.manufacturing_date}
                  onChange={handleChange}
                  required
                />
              </label>
              <label>
                Expiry Date
                <input
                  className="form-control"
                  type="date"
                  name="expiry_date"
                  value={form.expiry_date}
                  onChange={handleChange}
                  required
                />
              </label>
              <input
                className="form-control"
                name="storage_requirements"
                placeholder="Storage Requirements (optional)"
                value={form.storage_requirements}
                onChange={handleChange}
              />
            </div>
            <div className="inventory-form-actions">
              <button type="submit" className="btn btn-success" disabled={saving}>
                {saving ? "Saving..." : editId === null ? "Save Medicine" : "Update Medicine"}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setShowForm(false);
                  setForm(emptyForm);
                  setEditId(null);
                }}
                disabled={saving}
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      <div className="inventory-table-card">
        <div className="inventory-table-heading">
          <h3>All Medicines</h3>
          <input
            className="form-control inventory-search"
            type="search"
            placeholder="Search medicine or batch..."
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
        <div className="table-responsive">
          <table className="table inventory-table">
            <thead>
              <tr>
                <th>Medicine Name</th>
                <th>Manufacturer</th>
                <th>Batch Number</th>
                <th>Quantity</th>
                <th>Expiry Date</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan="7" className="text-center">Loading inventory...</td></tr>
              ) : filteredMedicines.length ? (
                filteredMedicines.map((medicine) => {
                  const status = getStatus(medicine.expiry_date);
                  return (
                    <tr key={medicine.id}>
                      <td>{medicine.medicine_name}</td>
                      <td>{medicine.manufacturer}</td>
                      <td>{medicine.batch_number}</td>
                      <td>{medicine.quantity}</td>
                      <td>{medicine.expiry_date}</td>
                      <td>
                        <span className={`status-badge ${status.replace(" ", "-").toLowerCase()}`}>
                          {status}
                        </span>
                      </td>
                      <td>
                        <button
                          className="btn btn-sm btn-outline-primary"
                          onClick={() => {
                            setError("");
                            setSuccess("");
                            setEditId(medicine.id);
                            setForm({
                              medicine_name: medicine.medicine_name,
                              manufacturer: medicine.manufacturer,
                              batch_number: medicine.batch_number,
                              manufacturing_date: medicine.manufacturing_date,
                              expiry_date: medicine.expiry_date,
                              quantity: medicine.quantity,
                              storage_requirements: medicine.storage_requirements || "",
                            });
                            setShowForm(true);
                          }}
                        >
                          Edit
                        </button>
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan="7" className="text-center">
                    {medicines.length ? "No matching medicines found." : "No inventory batches yet. Add one to get started."}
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

export default Inventory;
