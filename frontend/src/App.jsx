import { useCallback, useEffect, useRef, useState } from "react";
import {
  SUPPORTED_EXTENSIONS,
  fetchDashboard,
  fetchDocumentDetail,
  fetchDocuments,
  searchDocuments,
  uploadDocuments,
  validateSelectedFiles,
} from "./api.js";
import CrossVerifyPanel from "./components/CrossVerifyPanel.jsx";
import DocumentDetailPanel from "./components/DocumentDetailPanel.jsx";

export default function App() {
  const [tab, setTab] = useState("overview");
  const [stats, setStats] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [selectedDetail, setSelectedDetail] = useState(null);
  const [uploadNotice, setUploadNotice] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [uploadProgress, setUploadProgress] = useState([]);
  const fileInputRef = useRef(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState("hybrid");
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [searched, setSearched] = useState(false);

  const loadOverview = useCallback(async () => {
    try {
      const [dash, docs] = await Promise.all([fetchDashboard(), fetchDocuments()]);
      setStats(dash);
      setDocuments(docs);
      setErrorMsg("");
      setUploadProgress((prev) =>
        prev.map((item) => {
          const match = docs.find((d) => d.id === item.id);
          return match ? { ...item, status: match.status } : item;
        })
      );
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    const hasPending = documents.some((d) => d.status === "pending" || d.status === "processing");
    if (!hasPending) return undefined;
    const timer = setInterval(() => {
      loadOverview();
      if (selectedDetail) {
        fetchDocumentDetail(selectedDetail.id).then(setSelectedDetail).catch(() => {});
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [documents, selectedDetail, loadOverview]);

  async function processFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;

    const { valid, rejected } = validateSelectedFiles(files);
    if (rejected.length > 0) {
      setErrorMsg(`Unsupported file format: ${rejected.join(", ")}. Allowed: ${SUPPORTED_EXTENSIONS.join(", ")}`);
    } else {
      setErrorMsg("");
    }
    if (!valid.length) return;

    setUploading(true);
    setUploadNotice("");
    setUploadProgress(valid.map((f) => ({ id: null, filename: f.name, status: "uploading" })));
    try {
      const created = await uploadDocuments(valid);
      setUploadProgress(created.map((d) => ({ id: d.id, filename: d.filename, status: d.status })));
      setUploadNotice(`Queued ${created.length} document(s) for sequential processing.`);
      await loadOverview();
      setTab("documents");
    } catch (err) {
      setErrorMsg(err.message);
      setUploadProgress((prev) => prev.map((p) => ({ ...p, status: "failed" })));
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  async function openDetail(docId) {
    try {
      const detail = await fetchDocumentDetail(docId);
      setSelectedDetail(detail);
      setTab("detail");
    } catch (err) {
      setErrorMsg(err.message);
    }
  }

  async function handleSearch(e) {
    e.preventDefault();
    try {
      const res = await searchDocuments({
        q: searchQuery,
        mode: searchMode,
        status: statusFilter,
        fileType: typeFilter,
      });
      setSearchResults(res.results || []);
      setSearched(true);
      setErrorMsg("");
    } catch (err) {
      setErrorMsg(err.message);
    }
  }

  return (
    <div className="layout">
      <header className="topbar">
        <div className="brand">
          <h1>Care Guide</h1>
          <p className="subtitle">AI-Powered Document Intelligence &amp; Invoice Verification</p>
        </div>
        <nav className="nav">
          <button className={tab === "overview" ? "active" : ""} onClick={() => setTab("overview")}>
            📊 Overview
          </button>
          <button className={tab === "documents" ? "active" : ""} onClick={() => setTab("documents")}>
            📄 Documents ({documents.length})
          </button>
          <button className={tab === "search" ? "active" : ""} onClick={() => setTab("search")}>
            🔍 Search
          </button>
          <button className={tab === "verify" ? "active" : ""} onClick={() => setTab("verify")}>
            ⚖️ Cross-Verify
          </button>
          {selectedDetail && (
            <button className={tab === "detail" ? "active" : ""} onClick={() => setTab("detail")}>
              📝 Detail #{selectedDetail.id}
            </button>
          )}
        </nav>
      </header>

      {errorMsg && <div className="alert-error">{errorMsg}</div>}
      {uploadNotice && <div className="alert-info">{uploadNotice}</div>}

      <section className="card">
        <div
          className={`dropzone ${dragging ? "dragging" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            processFiles(e.dataTransfer.files);
          }}
        >
          <strong>{uploading ? "Uploading..." : "Drag & drop business documents here, or browse"}</strong>
          <div style={{ fontSize: "0.82rem", color: "var(--muted)", margin: "6px 0 10px" }}>
            Supported formats: {SUPPORTED_EXTENSIONS.join(", ")}
          </div>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept={SUPPORTED_EXTENSIONS.join(",")}
            onChange={(e) => processFiles(e.target.files)}
            disabled={uploading}
            aria-label="Upload documents"
          />
        </div>

        {uploadProgress.length > 0 && (
          <div className="progress-list">
            {uploadProgress.map((item, idx) => (
              <div className="progress-item" key={item.id || idx}>
                <span>{item.filename}</span>
                <span>
                  {(item.status === "pending" || item.status === "processing" || item.status === "uploading") && (
                    <span className="spinner" />
                  )}
                  <span className={`badge badge-${item.status === "uploading" ? "pending" : item.status}`}>
                    {item.status}
                  </span>
                </span>
              </div>
            ))}
          </div>
        )}
      </section>

      {loading && !stats && (
        <div className="card empty-state">
          <span className="spinner" /> Loading dashboard...
        </div>
      )}

      {tab === "overview" && stats && (
        <div>
          <div className="stats-grid">
            <div className="stat-box">
              <div className="stat-label">Total Documents</div>
              <div className="stat-value">{stats.total_documents}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Completed</div>
              <div className="stat-value" style={{ color: "var(--ok)" }}>{stats.completed_documents}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Needs Review</div>
              <div className="stat-value" style={{ color: "var(--warn)" }}>{stats.needs_review_documents}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Failed</div>
              <div className="stat-value" style={{ color: "var(--err)" }}>{stats.failed_documents}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Total Validation Errors</div>
              <div className="stat-value">{stats.total_validation_errors}</div>
            </div>
          </div>

          <div className="card">
            <h2 style={{ marginTop: 0 }}>Recent Activity</h2>
            {stats.recent_activity.length === 0 ? (
              <div className="empty-state">No documents uploaded yet. Drop a PDF, image, Excel, or CSV above to begin.</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Filename</th>
                      <th>Type</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.recent_activity.map((item) => (
                      <tr key={item.id}>
                        <td>#{item.id}</td>
                        <td>{item.filename}</td>
                        <td>{item.file_type.toUpperCase()}</td>
                        <td>
                          <span className={`badge badge-${item.status}`}>{item.status}</span>
                        </td>
                        <td>
                          <button className="btn-secondary" onClick={() => openDetail(item.id)}>
                            Inspect
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === "documents" && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
            <h2 style={{ margin: 0 }}>All Documents</h2>
            <button className="btn-secondary" onClick={loadOverview}>
              ↻ Refresh
            </button>
          </div>
          {documents.length === 0 ? (
            <div className="empty-state">No documents found. Upload files above to process them.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Filename</th>
                    <th>Format</th>
                    <th>Pages</th>
                    <th>Invoices</th>
                    <th>Errors</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.map((doc) => (
                    <tr key={doc.id}>
                      <td>#{doc.id}</td>
                      <td>{doc.filename}</td>
                      <td>{doc.file_type.toUpperCase()}</td>
                      <td>{doc.page_count}</td>
                      <td>{doc.invoice_count}</td>
                      <td>{doc.error_count}</td>
                      <td>
                        <span className={`badge badge-${doc.status}`}>{doc.status}</span>
                      </td>
                      <td>
                        <button className="btn-secondary" onClick={() => openDetail(doc.id)}>
                          Open
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {tab === "search" && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Search Documents</h2>
          <form className="row" onSubmit={handleSearch} style={{ marginBottom: 14 }}>
            <input
              placeholder="Search invoice #, supplier, text..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={{ flex: 1, minWidth: 220 }}
            />
            <select value={searchMode} onChange={(e) => setSearchMode(e.target.value)}>
              <option value="hybrid">Hybrid</option>
              <option value="keyword">Keyword</option>
              <option value="semantic">Semantic</option>
            </select>
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All Statuses</option>
              <option value="completed">Completed</option>
              <option value="needs_review">Needs Review</option>
              <option value="failed">Failed</option>
            </select>
            <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
              <option value="">All Formats</option>
              <option value="pdf">PDF</option>
              <option value="xlsx">XLSX</option>
              <option value="xls">XLS</option>
              <option value="csv">CSV</option>
              <option value="png">PNG</option>
              <option value="jpg">JPG</option>
              <option value="tiff">TIFF</option>
            </select>
            <button className="btn" type="submit">
              Search
            </button>
          </form>

          {searched && searchResults.length === 0 ? (
            <div className="empty-state">No matching documents found.</div>
          ) : (
            searchResults.length > 0 && (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Document</th>
                      <th>Match Type</th>
                      <th>Score</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {searchResults.map((res) => (
                      <tr key={res.document.id}>
                        <td>{res.document.filename}</td>
                        <td>{res.match_type}</td>
                        <td>{res.score}</td>
                        <td>
                          <span className={`badge badge-${res.document.status}`}>{res.document.status}</span>
                        </td>
                        <td>
                          <button className="btn-secondary" onClick={() => openDetail(res.document.id)}>
                            Open
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}
        </div>
      )}

      {tab === "verify" && <CrossVerifyPanel documents={documents} />}

      {tab === "detail" && (
        <DocumentDetailPanel
          detail={selectedDetail}
          onRefresh={() => {
            loadOverview();
            if (selectedDetail) openDetail(selectedDetail.id);
          }}
        />
      )}
    </div>
  );
}
