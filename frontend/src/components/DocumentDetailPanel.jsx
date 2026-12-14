import { useEffect, useState } from "react";
import { correctInvoice, reprocessDocument } from "../api.js";

function toFormState(invoice) {
  return {
    invoice_number: invoice.invoice_number || "",
    invoice_date: invoice.invoice_date || "",
    supplier_name: invoice.supplier_name || "",
    customer_name: invoice.customer_name || "",
    subtotal: invoice.subtotal ?? "",
    tax: invoice.tax ?? "",
    total: invoice.total ?? "",
    currency: invoice.currency || "",
  };
}

function toLineItemsState(invoice) {
  return (invoice.line_items || []).map((li) => ({
    description: li.description || "",
    quantity: li.quantity ?? "",
    unit_price: li.unit_price ?? "",
    amount: li.amount ?? "",
  }));
}

function isNonNegativeNumber(val) {
  if (val === "" || val === null || val === undefined) return true;
  const num = Number(val);
  return Number.isFinite(num) && num >= 0;
}

function InvoiceEditor({ invoice, onUpdated }) {
  const [form, setForm] = useState(() => toFormState(invoice));
  const [lineItems, setLineItems] = useState(() => toLineItemsState(invoice));
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState("");
  const [errMsg, setErrMsg] = useState("");

  useEffect(() => {
    setForm(toFormState(invoice));
    setLineItems(toLineItemsState(invoice));
    setErrMsg("");
  }, [invoice]);

  function handleCancel() {
    setForm(toFormState(invoice));
    setLineItems(toLineItemsState(invoice));
    setMsg("Changes discarded.");
    setErrMsg("");
  }

  function addLineItem() {
    setLineItems([...lineItems, { description: "", quantity: "", unit_price: "", amount: "" }]);
  }

  function removeLineItem(index) {
    setLineItems(lineItems.filter((_, i) => i !== index));
  }

  function updateLineItem(index, field, value) {
    setLineItems(
      lineItems.map((row, i) => (i === index ? { ...row, [field]: value } : row))
    );
  }

  async function handleSave(e) {
    e.preventDefault();
    setMsg("");
    setErrMsg("");

    for (const numField of ["subtotal", "tax", "total"]) {
      if (!isNonNegativeNumber(form[numField])) {
        setErrMsg(`Invalid ${numField}: must be a non-negative number.`);
        return;
      }
    }

    for (let i = 0; i < lineItems.length; i += 1) {
      const row = lineItems[i];
      if (!row.description.trim()) {
        setErrMsg(`Line item #${i + 1} requires a description.`);
        return;
      }
      for (const f of ["quantity", "unit_price", "amount"]) {
        if (!isNonNegativeNumber(row[f])) {
          setErrMsg(`Line item #${i + 1} has invalid ${f}: must be a non-negative number.`);
          return;
        }
      }
    }

    setSaving(true);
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
        line_items: lineItems.map((row) => ({
          description: row.description.trim(),
          quantity: row.quantity === "" ? null : Number(row.quantity),
          unit_price: row.unit_price === "" ? null : Number(row.unit_price),
          amount: row.amount === "" ? null : Number(row.amount),
        })),
      };
      await correctInvoice(invoice.id, payload);
      setMsg("Saved and re-validated.");
      onUpdated();
    } catch (err) {
      setErrMsg(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <strong>
          Invoice #{invoice.invoice_number || "N/A"} (Confidence:{" "}
          {Math.round((invoice.confidence_score || 0) * 100)}%)
        </strong>
        <span>
          {invoice.manually_corrected && (
            <span className="badge badge-completed">Manually Corrected</span>
          )}{" "}
          {invoice.is_duplicate && (
            <span className="badge badge-needs_review">Duplicate</span>
          )}
        </span>
      </div>

      {errMsg && (
        <div className="alert-error" style={{ marginTop: 10 }}>
          {errMsg}
        </div>
      )}

      <form onSubmit={handleSave}>
        <div className="form-grid">
          <label>
            Invoice Number
            <input
              value={form.invoice_number}
              onChange={(e) => setForm({ ...form, invoice_number: e.target.value })}
            />
          </label>
          <label>
            Invoice Date
            <input
              value={form.invoice_date}
              onChange={(e) => setForm({ ...form, invoice_date: e.target.value })}
            />
          </label>
          <label>
            Supplier Name
            <input
              value={form.supplier_name}
              onChange={(e) => setForm({ ...form, supplier_name: e.target.value })}
            />
          </label>
          <label>
            Customer Name
            <input
              value={form.customer_name}
              onChange={(e) => setForm({ ...form, customer_name: e.target.value })}
            />
          </label>
          <label>
            Subtotal
            <input
              type="number"
              step="0.01"
              value={form.subtotal}
              onChange={(e) => setForm({ ...form, subtotal: e.target.value })}
            />
          </label>
          <label>
            Tax
            <input
              type="number"
              step="0.01"
              value={form.tax}
              onChange={(e) => setForm({ ...form, tax: e.target.value })}
            />
          </label>
          <label>
            Total
            <input
              type="number"
              step="0.01"
              value={form.total}
              onChange={(e) => setForm({ ...form, total: e.target.value })}
            />
          </label>
          <label>
            Currency
            <input
              value={form.currency}
              onChange={(e) => setForm({ ...form, currency: e.target.value })}
            />
          </label>
        </div>

        <div style={{ marginTop: 14 }}>
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
            <strong>Line Items ({lineItems.length})</strong>
            <button type="button" className="btn-secondary" onClick={addLineItem}>
              + Add Row
            </button>
          </div>
          {lineItems.length === 0 ? (
            <div className="empty-state">No line items extracted. Click "+ Add Row" to add one.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Description</th>
                    <th>Qty</th>
                    <th>Unit Price</th>
                    <th>Amount</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {lineItems.map((li, idx) => (
                    <tr key={idx}>
                      <td>
                        <input
                          className="table-input"
                          aria-label={`Line item ${idx + 1} description`}
                          value={li.description}
                          onChange={(e) => updateLineItem(idx, "description", e.target.value)}
                        />
                      </td>
                      <td>
                        <input
                          className="table-input"
                          type="number"
                          step="0.01"
                          aria-label={`Line item ${idx + 1} quantity`}
                          value={li.quantity}
                          onChange={(e) => updateLineItem(idx, "quantity", e.target.value)}
                        />
                      </td>
                      <td>
                        <input
                          className="table-input"
                          type="number"
                          step="0.01"
                          aria-label={`Line item ${idx + 1} unit price`}
                          value={li.unit_price}
                          onChange={(e) => updateLineItem(idx, "unit_price", e.target.value)}
                        />
                      </td>
                      <td>
                        <input
                          className="table-input"
                          type="number"
                          step="0.01"
                          aria-label={`Line item ${idx + 1} amount`}
                          value={li.amount}
                          onChange={(e) => updateLineItem(idx, "amount", e.target.value)}
                        />
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn-danger"
                          onClick={() => removeLineItem(idx)}
                        >
                          Delete
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn" type="submit" disabled={saving}>
            {saving ? "Saving..." : "Save Correction"}
          </button>
          <button className="btn-secondary" type="button" onClick={handleCancel} disabled={saving}>
            Cancel
          </button>
          {msg && <span style={{ color: "var(--ok)", fontSize: "0.88rem" }}>{msg}</span>}
        </div>
      </form>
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
            {reprocessing ? "Reprocessing..." : "↻ Reprocess Document"}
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
          <div className="table-wrap">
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
                    <td>
                      <span className={`badge severity-${err.severity === "error" ? "error" : "warning"}`}>
                        {err.severity}
                      </span>
                    </td>
                    <td>{err.field_name || "-"}</td>
                    <td>{err.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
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
          <div className="table-wrap">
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
        </div>
      )}
    </div>
  );
}
