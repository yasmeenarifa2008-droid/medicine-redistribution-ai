
import { useState } from "react";

function Inventory() {
  const [medicines, setMedicines] = useState([
    {
      id: 1,
      name: "Paracetamol",
      batch: "PCM101",
      category: "Tablet",
      quantity: 500,
      available_quantity: 450,
      reserved_quantity: 50,
      safety_stock: 100,
      predicted_demand: 600,
      available_to_lend: 350,
      expiry: "2026-12-20",
    },
    {
      id: 2,
      name: "Amoxicillin",
      batch: "AMX202",
      category: "Capsule",
      quantity: 300,
      available_quantity: 280,
      reserved_quantity: 20,
      safety_stock: 75,
      predicted_demand: 320,
      available_to_lend: 205,
      expiry: "2027-01-15",
    },
    {
      id: 3,
      name: "Cetirizine",
      batch: "CTZ303",
      category: "Tablet",
      quantity: 200,
      available_quantity: 180,
      reserved_quantity: 20,
      safety_stock: 50,
      predicted_demand: 210,
      available_to_lend: 130,
      expiry: "2026-12-18",
    },
  ]);

  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editId, setEditId] = useState(null);

  const emptyForm = {
    name: "",
    batch: "",
    category: "",
    quantity: "",
    available_quantity: "",
    reserved_quantity: "",
    safety_stock: "",
    predicted_demand: "",
    available_to_lend: "",
    expiry: "",
  };

  const [form, setForm] = useState(emptyForm);

  const getStatus = (expiry) => {
    const today = new Date();
    today.setHours(0, 0, 0, 0);

    const expiryDate = new Date(`${expiry}T00:00:00`);
    const daysLeft = Math.ceil(
      (expiryDate - today) / (1000 * 60 * 60 * 24)
    );

    if (daysLeft < 0) return "Expired";
    if (daysLeft <= 30) return "Expiring Soon";
    return "Safe";
  };

  const handleChange = (e) => {
    setForm({ ...form, [e.target.name]: e.target.value });
  };

  const handleSubmit = (e) => {
    e.preventDefault();

    const medicineData = {
      ...form,
      quantity: Number(form.quantity),
      available_quantity: Number(form.available_quantity),
      reserved_quantity: Number(form.reserved_quantity),
      safety_stock: Number(form.safety_stock),
      predicted_demand: Number(form.predicted_demand),
      available_to_lend: Number(form.available_to_lend),
    };

    if (editId !== null) {
      setMedicines(
        medicines.map((medicine) =>
          medicine.id === editId
            ? { ...medicineData, id: editId }
            : medicine
        )
      );
    } else {
      setMedicines([
        ...medicines,
        { ...medicineData, id: Date.now() },
      ]);
    }

    setForm(emptyForm);
    setEditId(null);
    setShowForm(false);
  };

  const handleEdit = (medicine) => {
    setForm({
      name: medicine.name,
      batch: medicine.batch,
      category: medicine.category,
      quantity: medicine.quantity,
      available_quantity: medicine.available_quantity,
      reserved_quantity: medicine.reserved_quantity,
      safety_stock: medicine.safety_stock,
      predicted_demand: medicine.predicted_demand,
      available_to_lend: medicine.available_to_lend,
      expiry: medicine.expiry,
    });

    setEditId(medicine.id);
    setShowForm(true);
  };

  const handleDelete = (id) => {
    const confirmed = window.confirm(
      "Are you sure you want to remove this inventory record?"
    );

    if (confirmed) {
      setMedicines(medicines.filter((medicine) => medicine.id !== id));
    }
  };

  const filteredMedicines = medicines.filter((medicine) =>
    medicine.name.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="inventory-page">
      <div className="inventory-heading">
        <div>
          <h2>Medicine Inventory</h2>
          <p>Manage and monitor your medicine stock.</p>
        </div>

        <button
          className="btn btn-success"
          onClick={() => {
            setForm(emptyForm);
            setEditId(null);
            setShowForm(true);
          }}
        >
          + Add Medicine
        </button>
      </div>

      <div className="inventory-summary">
        <div className="inventory-summary-card">
          <span>Total Records</span>
          <h3>{medicines.length}</h3>
        </div>

        <div className="inventory-summary-card">
          <span>Expiring Soon</span>
          <h3>
            {medicines.filter(
              (medicine) => getStatus(medicine.expiry) === "Expiring Soon"
            ).length}
          </h3>
        </div>

        <div className="inventory-summary-card">
          <span>Expired Records</span>
          <h3>
            {medicines.filter(
              (medicine) => getStatus(medicine.expiry) === "Expired"
            ).length}
          </h3>
        </div>
      </div>

      {showForm && (
        <div className="inventory-form-card">
          <h3>{editId !== null ? "Edit Medicine" : "Add New Medicine"}</h3>

          <form onSubmit={handleSubmit}>
            <div className="inventory-form-grid">
              <input
                className="form-control"
                name="name"
                placeholder="Medicine Name"
                value={form.name}
                onChange={handleChange}
                required
              />

              <input
                className="form-control"
                name="batch"
                placeholder="Batch Number"
                value={form.batch}
                onChange={handleChange}
                required
              />

              <select
                className="form-select"
                name="category"
                value={form.category}
                onChange={handleChange}
                required
              >
                <option value="">Select Category</option>
                <option value="Tablet">Tablet</option>
                <option value="Capsule">Capsule</option>
                <option value="Syrup">Syrup</option>
                <option value="Injection">Injection</option>
                <option value="Other">Other</option>
              </select>

              <input
                className="form-control"
                type="number"
                name="quantity"
                placeholder="Quantity"
                min="0"
                value={form.quantity}
                onChange={handleChange}
                required
              />

              <input
                className="form-control"
                type="number"
                name="available_quantity"
                placeholder="Available Quantity"
                min="0"
                value={form.available_quantity}
                onChange={handleChange}
                required
              />

              <input
                className="form-control"
                type="number"
                name="reserved_quantity"
                placeholder="Reserved Quantity"
                min="0"
                value={form.reserved_quantity}
                onChange={handleChange}
                required
              />

              <input
                className="form-control"
                type="number"
                name="safety_stock"
                placeholder="Safety Stock"
                min="0"
                value={form.safety_stock}
                onChange={handleChange}
                required
              />

              <input
                className="form-control"
                type="number"
                name="predicted_demand"
                placeholder="Predicted Demand"
                min="0"
                value={form.predicted_demand}
                onChange={handleChange}
                required
              />

              <input
                className="form-control"
                type="number"
                name="available_to_lend"
                placeholder="Available to Lend"
                min="0"
                value={form.available_to_lend}
                onChange={handleChange}
                required
              />

              <input
                className="form-control"
                type="date"
                name="expiry"
                value={form.expiry}
                onChange={handleChange}
                required
              />
            </div>

            <div className="inventory-form-actions">
              <button type="submit" className="btn btn-success">
                {editId !== null ? "Update Medicine" : "Save Medicine"}
              </button>

              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setShowForm(false);
                  setForm(emptyForm);
                  setEditId(null);
                }}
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
            type="text"
            placeholder="Search medicine..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <div className="table-responsive">
          <table className="table inventory-table">
            <thead>
              <tr>
                <th>Medicine Name</th>
                <th>Batch Number</th>
                <th>Category</th>
                <th>Quantity</th>
                <th>Available</th>
                <th>Reserved</th>
                <th>Safety Stock</th>
                <th>Predicted Demand</th>
                <th>Available to Lend</th>
                <th>Expiry Date</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>
              {filteredMedicines.length > 0 ? (
                filteredMedicines.map((medicine) => {
                  const status = getStatus(medicine.expiry);

                  return (
                    <tr key={medicine.id}>
                      <td>{medicine.name}</td>
                      <td>{medicine.batch}</td>
                      <td>{medicine.category}</td>
                      <td>{medicine.quantity}</td>
                      <td>{medicine.available_quantity}</td>
                      <td>{medicine.reserved_quantity}</td>
                      <td>{medicine.safety_stock}</td>
                      <td>{medicine.predicted_demand}</td>
                      <td>{medicine.available_to_lend}</td>
                      <td>{medicine.expiry}</td>
                      <td>
                        <span
                          className={`status-badge ${status
                            .replace(" ", "-")
                            .toLowerCase()}`}
                        >
                          {status}
                        </span>
                      </td>
                      <td>
                        <button
                          className="btn btn-sm btn-outline-primary me-2"
                          onClick={() => handleEdit(medicine)}
                        >
                          Edit
                        </button>

                        <button
                          className="btn btn-sm btn-outline-danger"
                          onClick={() => handleDelete(medicine.id)}
                        >
                          Delete
                        </button>
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan="12" className="text-center">
                    No medicines found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <p className="inventory-note">
        Sample data for frontend testing only. Expired or unverified stock
        must not be offered for redistribution.
      </p>
    </div>
  );
}

export default Inventory;
