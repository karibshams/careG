import { useEffect, useState } from "react";
import { correctInvoice, reprocessDocument } from "../api.js";

function InvoiceEditor({ invoice, onUpdated }) {
  const [form, setForm] = useState({
    invoice_number: invoice.invoice_number || "",
    invoice_date: invoice.invoice_date || "",
    supplier_name: invoice.supplier_name || "",
    customer_name: invoice.customer_name || "",
    subtotal: invoice.subtotal ?? "",
    tax: invoice.tax ?? "",
    total: invoice.total ?? "",
    currency: invoice.currency || "",
  });
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    setForm({
      invoice_number: invoice.invoice_number || "",
      invoice_date: invoice.invoice_date || "",
      supplier_name: invoice.supplier_name || "",
      customer_name: invoice.customer_name || "",
      subtotal: invoice.subtotal ?? "",
      tax: invoice.tax ?? "",
      total: invoice.total ?? "",
      currency: invoice.currency || "",
    });
  }, [invoice]);

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    setMsg("");
    try {
      const payload = {
        invoice_number: form.invoice_number || null,
        invoice_date: form.invoice_date || null,
        supplier_name: form.supplier_name || null,
        customer_name: form.customer_name || null,
        subtotal: form.subtotal === "" ? null : Number(form.subtotal),
        tax: form.tax === "" ? null : Number(form.tax),
        total: form.total === "" ? null : Number(form.total),
        currency: form.currency || null,
      };
      await correctInvoice(invoice.id, payload);
      setMsg("Saved & re-validated.");
      onUpdated();
    } catch (err) {
      setMsg(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <strong>
          Invoice #{invoice.invoice_number || "N/A"} (Confidence: {Math.round((invoice.confidence_score || 0) * 100)}%)
        </strong>
        <span>
          {invoice.manually_corrected && <span className="badge badge-completed">Manually Corrected</span>}{" "}
          {invoice.is_duplicate && <span className="badge badge-needs_review">Duplicate</span>}
        </span>
      </div>

      <form onSubmit={handleSave}>
        <div className="form-grid">
          <label>
            Invoice Number
            <input value={form.invoice_number} onChange={(e) => setForm({ ...form, invoice_number: e.target.value })} />
          </label>
          <label>
            Invoice Date
            <input value={form.invoice_date} onChange={(e) => setForm({ ...form, invoice_date: e.target.value })} />
          </label>
          <label>
            Supplier Name
            <input value={form.supplier_name} onChange={(e) => setForm({ ...form, supplier_name: e.target.value })} />
          </label>
          <label>
            Customer Name
            <input value={form.customer_name} onChange={(e) => setForm({ ...form, customer_name: e.target.value })} />
          </label>
          <label>
            Subtotal
            <input type="number" step="0.01" value={form.subtotal} onChange={(e) => setForm({ ...form, subtotal: e.target.value })} />
          </label>
          <label>
            Tax
            <input type="number" step="0.01" value={form.tax} onChange={(e) => setForm({ ...form, tax: e.target.value })} />
          </label>
          <label>
            Total
            <input type="number" step="0.01" value={form.total} onChange={(e) => setForm({ ...form, total: e.target.value })} />
          </label>
          <label>
            Currency
            <input value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value })} />
          </label>
        </div>
        <div className="row">
          <button className="btn" type="submit" disabled={saving}>
            {saving ? "Saving..." : "Save Correction"}
          </button>
          {msg && <span>{msg}</span>}
        </div>
      </form>

      {invoice.line_items?.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <strong>Line Items</strong>
          <table>
            <thead>
              <tr>
                <th>Description</th>
                <th>Qty</th>
                <th>Unit Price</th>
                <th>Amount</th>
              </tr>
            </thead>
            <tbody>
              {invoice.line_items.map((li, idx) => (
                <tr key={li.id || idx}>
                  <td>{li.description}</td>
                  <td>{li.quantity ?? "-"}</td>
                  <td>{li.unit_price ?? "-"}</td>
                  <td>{li.amount ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function DocumentDetailPanel({ detail, onRefresh }) {
  const [reprocessing, setReprocessing] = useState(false);

  if (!detail) return null;

  async function handleReprocess() {
    setReprocessing(true);
    try {
      await reprocessDocument(detail.id);
      onRefresh();
    } finally {
      setReprocessing(false);
    }
  }

  return (
    <div>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <h2 style={{ margin: "0 0 4px 0" }}>{detail.filename}</h2>
            <small>
              Type: {detail.file_type.toUpperCase()} | Pages/Sheets: {detail.page_count} | OCR:{" "}
              {detail.ocr_used ? "Yes" : "No"} | Status:{" "}
              <span className={`badge badge-${detail.status}`}>{detail.status}</span>
            </small>
          </div>
          <button className="btn-secondary" onClick={handleReprocess} disabled={reprocessing}>
            {reprocessing ? "Reprocessing..." : "Reprocess Document"}
          </button>
        </div>

        {detail.error_message && (
          <div className="alert-error" style={{ marginTop: 10 }}>
            <strong>Processing Error:</strong> {detail.error_message}
          </div>
        )}
      </div>

      {detail.validation_errors?.length > 0 && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Validation Errors ({detail.validation_errors.length})</h3>
          <table>
            <thead>
              <tr>
                <th>Rule</th>
                <th>Severity</th>
                <th>Field</th>
                <th>Message</th>
              </tr>
            </thead>
            <tbody>
              {detail.validation_errors.map((err) => (
                <tr key={err.id}>
                  <td>{err.rule_code}</td>
                  <td>{err.severity}</td>
                  <td>{err.field_name || "-"}</td>
                  <td>{err.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {detail.invoices?.map((inv) => (
        <InvoiceEditor key={inv.id} invoice={inv} onUpdated={onRefresh} />
      ))}

      {detail.raw_text && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Extracted Raw Text</h3>
          <pre className="raw-text">{detail.raw_text}</pre>
        </div>
      )}

      {detail.processing_history?.length > 0 && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Processing History</h3>
          <table>
            <thead>
              <tr>
                <th>Stage</th>
                <th>Status</th>
                <th>Duration (ms)</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {detail.processing_history.map((h) => (
                <tr key={h.id}>
                  <td>{h.stage}</td>
                  <td>{h.status}</td>
                  <td>{h.duration_ms ?? "-"}</td>
                  <td>{h.details || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
