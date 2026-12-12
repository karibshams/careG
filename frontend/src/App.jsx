import { useCallback, useEffect, useState } from "react";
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
  const [uploading, setUploading] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState("hybrid");
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [searchResults, setSearchResults] = useState([]);

  const loadOverview = useCallback(async () => {
    try {
      const [dash, docs] = await Promise.all([fetchDashboard(), fetchDocuments()]);
      setStats(dash);
      setDocuments(docs);
      setErrorMsg("");
    } catch (err) {
      setErrorMsg(err.message);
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

  async function handleFileUpload(e) {
    const files = Array.from(e.target.files || []);
    if (!files.length) return;

    const { valid, rejected } = validateSelectedFiles(files);
    if (rejected.length > 0) {
      setErrorMsg(`Rejected unsupported files: ${rejected.join(", ")}`);
    } else {
      setErrorMsg("");
    }
    if (!valid.length) return;

    setUploading(true);
    setUploadNotice("");
    try {
      const created = await uploadDocuments(valid);
      setUploadNotice(`Queued ${created.length} document(s) for background processing.`);
      await loadOverview();
      setTab("documents");
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setUploading(false);
      e.target.value = "";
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
      setErrorMsg("");
    } catch (err) {
      setErrorMsg(err.message);
    }
  }

  return (
    <div className="layout">
      <header className="topbar">
        <h1>Care Guide — Document Intelligence</h1>
        <nav className="nav">
          <button className={tab === "overview" ? "active" : ""} onClick={() => setTab("overview")}>
            Overview
          </button>
          <button className={tab === "documents" ? "active" : ""} onClick={() => setTab("documents")}>
            Documents ({documents.length})
          </button>
          <button className={tab === "search" ? "active" : ""} onClick={() => setTab("search")}>
            Search
          </button>
          <button className={tab === "verify" ? "active" : ""} onClick={() => setTab("verify")}>
            Cross-Verify
          </button>
          {selectedDetail && (
            <button className={tab === "detail" ? "active" : ""} onClick={() => setTab("detail")}>
              Detail #{selectedDetail.id}
            </button>
          )}
        </nav>
      </header>

      {errorMsg && <div className="alert-error">{errorMsg}</div>}
      {uploadNotice && <div className="alert-info">{uploadNotice}</div>}

      <section className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <strong>Upload Business Documents</strong>
            <div style={{ fontSize: "0.82rem", color: "#5a6778" }}>
              Supported formats: {SUPPORTED_EXTENSIONS.join(", ")}
            </div>
          </div>
          <input
            type="file"
            multiple
            accept={SUPPORTED_EXTENSIONS.join(",")}
            onChange={handleFileUpload}
            disabled={uploading}
            aria-label="Upload documents"
          />
        </div>
      </section>

      {tab === "overview" && stats && (
        <div>
          <div className="stats-grid">
            <div className="stat-box">
              <div className="stat-label">Total Documents</div>
              <div className="stat-value">{stats.total_documents}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Completed</div>
              <div className="stat-value">{stats.completed_documents}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Needs Review</div>
              <div className="stat-value">{stats.needs_review_documents}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Failed</div>
              <div className="stat-value">{stats.failed_documents}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Extracted Invoices</div>
              <div className="stat-value">{stats.total_invoices}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Validation Errors</div>
              <div className="stat-value">{stats.total_validation_errors}</div>
            </div>
          </div>

          <div className="card">
            <h2 style={{ marginTop: 0 }}>Recent Activity</h2>
            {stats.recent_activity.length === 0 ? (
              <p>No documents uploaded yet.</p>
            ) : (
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
            )}
          </div>
        </div>
      )}

      {tab === "documents" && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
            <h2 style={{ margin: 0 }}>All Documents</h2>
            <button className="btn-secondary" onClick={loadOverview}>
              Refresh
            </button>
          </div>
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

          {searchResults.length > 0 && (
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
