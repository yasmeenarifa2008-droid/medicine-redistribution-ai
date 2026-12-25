import { useEffect, useMemo, useRef, useState } from "react";
import BulkImportWizard from "../components/BulkImportWizard";
import CatalogueBrowserPanel from "../components/CatalogueBrowserPanel";
import {
  addInventoryBatch,
  downloadInventoryImportTemplate,
  getInventory,
  importInventoryCsv,
  previewInventoryImport,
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
  const [showImport, setShowImport] = useState(false);
  const [showBulkWizard, setShowBulkWizard] = useState(false);
  const [showCatalogue, setShowCatalogue] = useState(false);
  const [page, setPage] = useState(1);
  const pageSize = 25;
  const [importFile, setImportFile] = useState(null);
  const [importPreview, setImportPreview] = useState(null);
  const [previewingImport, setPreviewingImport] = useState(false);
  const [importing, setImporting] = useState(false);
  const [editId, setEditId] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const importInputRef = useRef(null);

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

  const handlePreviewImport = async (event) => {
    event.preventDefault();
    setError("");
    setSuccess("");
    setImportPreview(null);
    if (!importFile) {
      setError("Choose a CSV file to preview.");
      return;
    }
    if (!importFile.name.toLowerCase().endsWith(".csv")) {
      setError("Choose a .csv file.");
      return;
    }
    if (importFile.size > 10 * 1024 * 1024) {
      setError("CSV files must be 10 MB or smaller.");
      return;
    }

    setPreviewingImport(true);
    try {
      setImportPreview(await previewInventoryImport(importFile));
    } catch (previewError) {
      setError(previewError.message);
    } finally {
      setPreviewingImport(false);
    }
  };

  const handleImport = async () => {
    if (!importFile || !importPreview?.importable) return;
    setError("");
    setSuccess("");
    setImporting(true);
    try {
      const result = await importInventoryCsv(importFile);
      setSuccess(result.message);
      setImportPreview(null);
      setImportFile(null);
      if (importInputRef.current) importInputRef.current.value = "";
      await loadInventory();
    } catch (importError) {
      setError(importError.message);
    } finally {
      setImporting(false);
    }
  };

  const handleDownloadTemplate = async () => {
    setError("");
    try {
      await downloadInventoryImportTemplate();
    } catch (downloadError) {
      setError(downloadError.message);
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
            className="btn btn-outline-info me-2"
            onClick={() => setShowCatalogue((v) => !v)}
          >
            {showCatalogue ? "Close Catalogue" : "Public Catalogue"}
          </button>
          <button
            className="btn btn-outline-primary me-2"
            onClick={() => setShowBulkWizard((v) => !v)}
          >
            {showBulkWizard ? "Close Bulk Wizard" : "Bulk CSV/XLSX"}
          </button>
          <button
            className="btn btn-outline-secondary me-2"
            onClick={() => {
              setShowImport((visible) => !visible);
              setImportPreview(null);
              setImportFile(null);
              if (importInputRef.current) importInputRef.current.value = "";
              setError("");
            }}
          >
            {showImport ? "Close CSV Import" : "Import CSV"}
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

      {showCatalogue && (
        <CatalogueBrowserPanel
          onSelectForInventory={(item) => {
            setError("");
            setSuccess(
              `Pre-filled reference details for "${item.medicine_name}". Enter your actual manufacturer, batch number, quantity, and dates before saving.`
            );
            setEditId(null);
            setForm({
              ...emptyForm,
              medicine_name: item.medicine_name || "",
              manufacturer: item.manufacturer || "",
              storage_requirements: item.dosage_form
                ? `Dosage form: ${item.dosage_form}`
                : "",
            });
            setShowForm(true);
            setShowCatalogue(false);
          }}
        />
      )}

      {showBulkWizard && (
        <BulkImportWizard datasetType="inventory" onImported={loadInventory} />
      )}

      {showImport && (
        <section className="inventory-import-card">
          <div className="inventory-import-heading">
            <div>
              <h3>Bulk inventory import</h3>
              <p>
                Upload a UTF-8 CSV using the template. Imports are validated
                before saving, limited to 10 MB and 10,000 rows, and added as
                unlisted inventory.
              </p>
            </div>
            <button
              type="button"
              className="btn btn-outline-secondary"
              onClick={handleDownloadTemplate}
            >
              Download CSV template
            </button>
          </div>
          <form className="inventory-import-form" onSubmit={handlePreviewImport}>
            <label htmlFor="inventory-import-file">CSV file</label>
            <div>
              <input
                ref={importInputRef}
                id="inventory-import-file"
                type="file"
                accept=".csv,text/csv"
                onChange={(event) => {
                  setImportFile(event.target.files[0] || null);
                  setImportPreview(null);
                  setError("");
                }}
              />
              <button
                type="submit"
                className="btn btn-primary"
                disabled={previewingImport || importing}
              >
                {previewingImport ? "Checking file..." : "Preview import"}
              </button>
            </div>
          </form>

          {importPreview && (
            <div className="inventory-import-preview" aria-live="polite">
              <h4>Import preview</h4>
              <p>
                {importPreview.valid_rows} valid · {importPreview.invalid_rows} invalid ·{" "}
                {importPreview.total_rows} total rows
              </p>
              {importPreview.sample.length > 0 && (
                <div className="table-responsive">
                  <table className="table table-sm">
                    <thead>
                      <tr>
                        <th>Medicine</th>
                        <th>Manufacturer</th>
                        <th>Batch</th>
                        <th>Quantity</th>
                        <th>Expiry</th>
                      </tr>
                    </thead>
                    <tbody>
                      {importPreview.sample.map((item) => (
                        <tr key={`${item.medicine_name}-${item.batch_number}`}>
                          <td>{item.medicine_name}</td>
                          <td>{item.manufacturer}</td>
                          <td>{item.batch_number}</td>
                          <td>{item.quantity}</td>
                          <td>{item.expiry_date}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {importPreview.errors.length > 0 && (
                <div className="inventory-import-errors" role="alert">
                  <strong>Fix the following CSV rows before importing:</strong>
                  <ul>
                    {importPreview.errors.slice(0, 20).map((rowError) => (
                      <li key={`${rowError.row}-${rowError.errors.join("|")}`}>
                        Row {rowError.row}: {rowError.errors.join(" ")}
                      </li>
                    ))}
                  </ul>
                  {importPreview.error_count > 20 && (
                    <small>
                      Showing the first 20 of {importPreview.error_count} row errors.
                    </small>
                  )}
                </div>
              )}
              {importPreview.importable && (
                <button
                  type="button"
                  className="btn btn-success"
                  onClick={handleImport}
                  disabled={importing}
                >
                  {importing
                    ? "Importing..."
                    : `Import ${importPreview.valid_rows} batches`}
                </button>
              )}
              {!importPreview.importable && importPreview.total_rows === 0 && (
                <p className="inventory-import-errors">
                  No inventory data rows were found in this file.
                </p>
              )}
            </div>
          )}
        </section>
      )}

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
                filteredMedicines.slice((page - 1) * pageSize, page * pageSize).map((medicine) => {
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
        {filteredMedicines.length > pageSize && (
          <div className="d-flex justify-content-between align-items-center p-2 border-top small">
            <span>
              Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, filteredMedicines.length)} of {filteredMedicines.length}
            </span>
            <div className="btn-group btn-group-sm">
              <button type="button" className="btn btn-outline-secondary" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>Prev</button>
              <button type="button" className="btn btn-outline-secondary" disabled={page * pageSize >= filteredMedicines.length} onClick={() => setPage((p) => p + 1)}>Next</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default Inventory;
