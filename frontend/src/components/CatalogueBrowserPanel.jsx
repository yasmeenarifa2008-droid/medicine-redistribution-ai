import { useCallback, useEffect, useState } from "react";
import { getCatalogueItem, searchCatalogue } from "../services/api";

const PAGE_SIZE = 20;

function CatalogueBrowserPanel({ onSelectForInventory }) {
  const [filters, setFilters] = useState({
    q: "",
    composition: "",
    strength: "",
    dosage_form: "",
    manufacturer: "",
  });
  const [offset, setOffset] = useState(0);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const runSearch = useCallback(async (nextFilters, nextOffset = 0) => {
    setLoading(true);
    setError("");
    try {
      const res = await searchCatalogue({
        ...nextFilters,
        limit: PAGE_SIZE,
        offset: nextOffset,
      });
      setItems(res.items || []);
      setTotal(res.total || 0);
      setOffset(nextOffset);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    searchCatalogue({ limit: PAGE_SIZE, offset: 0 })
      .then((res) => {
        if (!active) return;
        setItems(res.items || []);
        setTotal(res.total || 0);
        setOffset(0);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSearch = (e) => {
    e.preventDefault();
    runSearch(filters, 0);
  };

  const handleInspect = async (id) => {
    setDetailLoading(true);
    setError("");
    try {
      setSelected(await getCatalogueItem(id));
    } catch (err) {
      setError(err.message);
    } finally {
      setDetailLoading(false);
    }
  };

  return (
    <section className="card mb-3">
      <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
        <div>
          <strong>Public Medicine Reference Catalogue</strong>
          <div className="small text-muted">
            MIT-licensed reference metadata (e.g., VidyaGude/DrugFormDB). Never creates live stock automatically.
          </div>
        </div>
        <span className="badge bg-info text-dark">{total.toLocaleString()} entries</span>
      </div>

      <div className="card-body">
        <div className="alert alert-light border py-2 small mb-3">
          <strong>Data Separation Notice:</strong> Catalogue records are public reference entries
          only and carry <strong>zero</strong> stock quantities or organization ownership. Selecting
          &ldquo;Use in Add Medicine Form&rdquo; only pre-fills reference fields — you must manually
          enter and confirm your real batch number, quantity, and dates.
        </div>

        <form className="row g-2 mb-3" onSubmit={handleSearch}>
          <div className="col-md-3">
            <input
              type="search"
              className="form-control form-control-sm"
              placeholder="Medicine name..."
              value={filters.q}
              onChange={(e) => setFilters((p) => ({ ...p, q: e.target.value }))}
            />
          </div>
          <div className="col-md-2">
            <input
              className="form-control form-control-sm"
              placeholder="Composition"
              value={filters.composition}
              onChange={(e) => setFilters((p) => ({ ...p, composition: e.target.value }))}
            />
          </div>
          <div className="col-md-2">
            <input
              className="form-control form-control-sm"
              placeholder="Strength"
              value={filters.strength}
              onChange={(e) => setFilters((p) => ({ ...p, strength: e.target.value }))}
            />
          </div>
          <div className="col-md-2">
            <input
              className="form-control form-control-sm"
              placeholder="Dosage form"
              value={filters.dosage_form}
              onChange={(e) => setFilters((p) => ({ ...p, dosage_form: e.target.value }))}
            />
          </div>
          <div className="col-md-2">
            <input
              className="form-control form-control-sm"
              placeholder="Manufacturer"
              value={filters.manufacturer}
              onChange={(e) => setFilters((p) => ({ ...p, manufacturer: e.target.value }))}
            />
          </div>
          <div className="col-md-1">
            <button type="submit" className="btn btn-sm btn-primary w-100" disabled={loading}>
              Find
            </button>
          </div>
        </form>

        {error && <div className="alert alert-danger py-2 small">{error}</div>}

        <div className="table-responsive">
          <table className="table table-sm mb-0">
            <thead>
              <tr>
                <th>Medicine Name</th>
                <th>Dosage Form</th>
                <th>Composition / Strength</th>
                <th>Source</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan="5" className="text-center text-muted small">
                    Searching reference catalogue...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan="5" className="text-center text-muted small">
                    No matching catalogue entries found.
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.medicine_name}</strong>
                      {item.manufacturer && (
                        <div className="small text-muted">{item.manufacturer}</div>
                      )}
                    </td>
                    <td className="small">{item.dosage_form || "—"}</td>
                    <td className="small text-muted">
                      {[item.composition, item.strength].filter(Boolean).join(" · ") ||
                        "Not supplied by source"}
                    </td>
                    <td className="small">{item.source_name || "—"}</td>
                    <td className="d-flex gap-1">
                      <button
                        type="button"
                        className="btn btn-sm btn-outline-secondary py-0"
                        onClick={() => handleInspect(item.id)}
                      >
                        Details
                      </button>
                      {onSelectForInventory && (
                        <button
                          type="button"
                          className="btn btn-sm btn-outline-success py-0"
                          onClick={() => onSelectForInventory(item)}
                        >
                          Use in Add Form
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {total > PAGE_SIZE && (
          <div className="d-flex justify-content-between align-items-center mt-2 small">
            <span>
              Showing {offset + 1}–{Math.min(offset + items.length, total)} of {total}
            </span>
            <div className="btn-group btn-group-sm">
              <button
                type="button"
                className="btn btn-outline-secondary"
                disabled={offset === 0 || loading}
                onClick={() => runSearch(filters, Math.max(0, offset - PAGE_SIZE))}
              >
                Prev
              </button>
              <button
                type="button"
                className="btn btn-outline-secondary"
                disabled={offset + PAGE_SIZE >= total || loading}
                onClick={() => runSearch(filters, offset + PAGE_SIZE)}
              >
                Next
              </button>
            </div>
          </div>
        )}

        {(detailLoading || selected) && (
          <div className="mt-3 p-3 rounded border bg-light small">
            {detailLoading ? (
              "Loading entry details..."
            ) : (
              <>
                <div className="d-flex justify-content-between align-items-start">
                  <h6 className="fw-bold mb-2">{selected.medicine_name}</h6>
                  <button
                    type="button"
                    className="btn-close btn-sm"
                    aria-label="Close details"
                    onClick={() => setSelected(null)}
                  />
                </div>
                <div className="row g-2">
                  <div className="col-md-4">
                    <strong>Dosage Form:</strong> {selected.dosage_form || "Not specified"}
                  </div>
                  <div className="col-md-4">
                    <strong>Composition:</strong> {selected.composition || "Not supplied by source"}
                  </div>
                  <div className="col-md-4">
                    <strong>Strength:</strong> {selected.strength || "Not supplied by source"}
                  </div>
                  <div className="col-md-4">
                    <strong>Manufacturer:</strong> {selected.manufacturer || "Not supplied by source"}
                  </div>
                  <div className="col-md-4">
                    <strong>Source:</strong> {selected.source_name || "—"}
                  </div>
                  <div className="col-md-4">
                    <strong>Licence:</strong> {selected.source_license || "—"}
                  </div>
                  <div className="col-md-4">
                    <strong>Reference Code:</strong> {selected.standardized_code || "—"}
                  </div>
                  <div className="col-md-4">
                    <strong>Imported:</strong>{" "}
                    {selected.imported_at ? new Date(selected.imported_at).toLocaleString() : "—"}
                  </div>
                </div>
                <div className="text-muted mt-2">{selected.stock_disclaimer}</div>
                {onSelectForInventory && (
                  <button
                    type="button"
                    className="btn btn-sm btn-success mt-2"
                    onClick={() => onSelectForInventory(selected)}
                  >
                    Use in Add Medicine Form (manual batch & quantity required)
                  </button>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

export default CatalogueBrowserPanel;
