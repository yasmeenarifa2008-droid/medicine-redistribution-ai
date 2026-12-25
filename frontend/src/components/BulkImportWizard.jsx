import { useEffect, useState } from "react";
import {
  downloadBulkImportTemplate,
  downloadImportErrorsCsv,
  getImportJobs,
  previewBulkImport,
  uploadBulkImport,
} from "../services/api";

const MAPPABLE_FIELDS = [
  "medicine_name",
  "composition",
  "strength",
  "dosage_form",
  "packaging",
  "manufacturer",
  "batch_number",
  "manufacturing_date",
  "expiry_date",
  "quantity",
  "unit_of_measurement",
  "storage_requirements",
  "purchase_price",
  "location",
];

function BulkImportWizard({ datasetType = "inventory", onImported }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [mapping, setMapping] = useState({});
  const [jobs, setJobs] = useState([]);
  const [lastJob, setLastJob] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    getImportJobs()
      .then((res) => {
        if (active) setJobs(res.jobs || []);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const refreshJobs = () => {
    getImportJobs()
      .then((res) => setJobs(res.jobs || []))
      .catch(() => {});
  };

  const handlePreview = async () => {
    if (!file) {
      setError("Choose a CSV or XLSX file first.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    setLastJob(null);
    try {
      const p = await previewBulkImport(file, datasetType);
      setPreview(p);
      setMapping(p.detected_mapping || {});
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleImport = async () => {
    if (!file) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const job = await uploadBulkImport(file, datasetType, mapping);
      setLastJob(job);
      setNotice(
        `Import #${job.id} ${job.status}: ${job.imported_rows} imported, ${job.duplicate_rows} duplicates, ${job.rejected_rows} rejected, ${job.skipped_rows} skipped.`
      );
      setPreview(null);
      setFile(null);
      refreshJobs();
      if (onImported && job.imported_rows > 0) onImported();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card mb-3 shadow-sm">
      <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
        <div>
          <strong>Bulk CSV / XLSX Import Wizard (Column Mapping &amp; Error Reports)</strong>
          <div className="small text-muted">
            Supports thousands of rows in batches. Only your authenticated organization&apos;s inventory is updated.
          </div>
        </div>
        <button
          type="button"
          className="btn btn-sm btn-outline-secondary"
          onClick={() => downloadBulkImportTemplate(datasetType).catch((e) => setError(e.message))}
        >
          Download template
        </button>
      </div>
      <div className="card-body">
        {error && <div className="alert alert-danger py-2 small">{error}</div>}
        {notice && <div className="alert alert-success py-2 small">{notice}</div>}

        <div className="d-flex gap-2 align-items-center flex-wrap mb-3">
          <input
            type="file"
            accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            className="form-control form-control-sm"
            style={{ maxWidth: "360px" }}
            onChange={(e) => {
              setFile(e.target.files[0] || null);
              setPreview(null);
              setError("");
            }}
          />
          <button type="button" className="btn btn-sm btn-outline-primary" disabled={!file || busy} onClick={handlePreview}>
            {busy ? "Reading..." : "Preview & Map Columns"}
          </button>
        </div>

        {preview && (
          <div className="border rounded p-3 bg-light mb-3">
            <h6 className="mb-2">Column Mapping ({preview.filename})</h6>
            {preview.missing_required_fields?.length > 0 && (
              <div className="alert alert-warning py-1 small">
                Map missing required fields before importing: {preview.missing_required_fields.join(", ")}
              </div>
            )}
            <div className="row g-2 mb-3">
              {MAPPABLE_FIELDS.map((field) => (
                <div className="col-md-3" key={field}>
                  <label className="form-label small mb-0">{field}</label>
                  <select
                    className="form-select form-select-sm"
                    value={mapping[field] || ""}
                    onChange={(e) => setMapping((prev) => ({ ...prev, [field]: e.target.value }))}
                  >
                    <option value="">— not mapped —</option>
                    {preview.headers.map((h) => (
                      <option key={h} value={h}>{h}</option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
            {preview.sample_rows?.length > 0 && (
              <div className="table-responsive mb-2">
                <table className="table table-sm table-bordered small mb-0">
                  <thead>
                    <tr>{preview.headers.slice(0, 8).map((h) => <th key={h}>{h}</th>)}</tr>
                  </thead>
                  <tbody>
                    {preview.sample_rows.slice(0, 5).map((r, idx) => (
                      <tr key={idx}>
                        {preview.headers.slice(0, 8).map((h) => <td key={h}>{r[h]}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <button type="button" className="btn btn-sm btn-success" disabled={busy} onClick={handleImport}>
              {busy ? "Importing..." : "Confirm & Start Bulk Import"}
            </button>
          </div>
        )}

        {lastJob && (lastJob.rejected_rows > 0 || lastJob.duplicate_rows > 0) && (
          <div className="mb-3">
            <button
              type="button"
              className="btn btn-sm btn-outline-danger"
              onClick={() => downloadImportErrorsCsv(lastJob.id).catch((e) => setError(e.message))}
            >
              Download Failed/Duplicate Rows (CSV)
            </button>
          </div>
        )}

        {jobs.length > 0 && (
          <div>
            <h6 className="small text-muted mb-1">Recent Import History</h6>
            <div className="table-responsive">
              <table className="table table-sm small mb-0">
                <thead>
                  <tr><th>ID</th><th>File</th><th>Status</th><th>Imported</th><th>Duplicates</th><th>Rejected</th><th>Errors</th></tr>
                </thead>
                <tbody>
                  {jobs.slice(0, 8).map((j) => (
                    <tr key={j.id}>
                      <td>#{j.id}</td>
                      <td>{j.filename}</td>
                      <td><span className="badge bg-info text-dark">{j.status}</span></td>
                      <td>{j.imported_rows}</td>
                      <td>{j.duplicate_rows}</td>
                      <td>{j.rejected_rows}</td>
                      <td>
                        {j.rejected_rows > 0 || j.duplicate_rows > 0 ? (
                          <button type="button" className="btn btn-link btn-sm p-0" onClick={() => downloadImportErrorsCsv(j.id)}>
                            Download CSV
                          </button>
                        ) : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

export default BulkImportWizard;
