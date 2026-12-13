import { useState } from "react";
import { crossVerifyDocuments } from "../api.js";

export default function CrossVerifyPanel({ documents }) {
  const [sourceId, setSourceId] = useState("");
  const [targetId, setTargetId] = useState("");
  const [mode, setMode] = useState("pdf_vs_pdf");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleCompare(e) {
    e.preventDefault();
    if (!sourceId || !targetId) {
      setError("Select both source and target documents.");
      return;
    }
    setError("");
    setLoading(true);
    try {
      const data = await crossVerifyDocuments(sourceId, targetId, mode);
      setResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>Cross-Document Verification</h2>
      <form className="row" onSubmit={handleCompare}>
        <select value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="pdf_vs_pdf">PDF vs PDF</option>
          <option value="pdf_vs_excel">PDF vs Excel / CSV</option>
        </select>

        <select value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
          <option value="">Select Source Document</option>
          {documents.map((d) => (
            <option key={d.id} value={d.id}>
              #{d.id} {d.filename} ({d.file_type})
            </option>
          ))}
        </select>

        <select value={targetId} onChange={(e) => setTargetId(e.target.value)}>
          <option value="">Select Target Document</option>
          {documents.map((d) => (
            <option key={d.id} value={d.id}>
              #{d.id} {d.filename} ({d.file_type})
            </option>
          ))}
        </select>

        <button className="btn" type="submit" disabled={loading}>
          {loading ? "Comparing..." : "Compare"}
        </button>
      </form>

      {error && <div className="alert-error" style={{ marginTop: 10 }}>{error}</div>}

      {result && (
        <div style={{ marginTop: 14 }}>
          <div className="stats-grid">
            <div className="stat-box">
              <div className="stat-label">Matched</div>
              <div className="stat-value">{result.matched_count}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Discrepancies</div>
              <div className="stat-value">{result.discrepancy_count}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Missing in Target</div>
              <div className="stat-value">{result.missing_in_target_count}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Missing in Source</div>
              <div className="stat-value">{result.missing_in_source_count}</div>
            </div>
          </div>

          {result.discrepancies?.length > 0 && (
            <table>
              <thead>
                <tr>
                  <th>Invoice #</th>
                  <th>Field</th>
                  <th>Source</th>
                  <th>Target</th>
                </tr>
              </thead>
              <tbody>
                {result.discrepancies.flatMap((d) =>
                  d.differences.map((diff, idx) => (
                    <tr key={`${d.invoice_number}-${idx}`}>
                      <td>{d.invoice_number || "N/A"}</td>
                      <td>{diff.field}</td>
                      <td>{String(diff.source ?? "null")}</td>
                      <td>{String(diff.target ?? "null")}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
}
