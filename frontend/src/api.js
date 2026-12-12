const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/+$/, "");

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }
  return res.json();
}

export const SUPPORTED_EXTENSIONS = [".pdf", ".jpg", ".jpeg", ".png", ".tiff", ".tif", ".xlsx", ".xls", ".csv"];

export function validateSelectedFiles(files) {
  const valid = [];
  const rejected = [];
  for (const file of files) {
    const idx = file.name.lastIndexOf(".");
    const ext = idx >= 0 ? file.name.slice(idx).toLowerCase() : "";
    if (SUPPORTED_EXTENSIONS.includes(ext)) {
      valid.push(file);
    } else {
      rejected.push(`${file.name} (unsupported format)`);
    }
  }
  return { valid, rejected };
}

export function fetchDashboard() {
  return request("/api/dashboard");
}

export function fetchDocuments(params = {}) {
  const qs = new URLSearchParams();
  if (params.status) qs.set("status", params.status);
  if (params.fileType) qs.set("file_type", params.fileType);
  const query = qs.toString();
  return request(`/api/documents${query ? `?${query}` : ""}`);
}

export function uploadDocuments(files) {
  const form = new FormData();
  for (const file of files) {
    form.append("files", file);
  }
  return request("/api/documents/upload", { method: "POST", body: form });
}

export function fetchDocumentDetail(documentId) {
  return request(`/api/documents/${documentId}`);
}

export function reprocessDocument(documentId) {
  return request(`/api/documents/${documentId}/reprocess`, { method: "POST" });
}

export function searchDocuments({ q = "", mode = "hybrid", status = "", fileType = "" }) {
  const qs = new URLSearchParams();
  if (q) qs.set("q", q);
  if (mode) qs.set("mode", mode);
  if (status) qs.set("status", status);
  if (fileType) qs.set("file_type", fileType);
  return request(`/api/documents/search?${qs.toString()}`);
}

export function correctInvoice(invoiceId, payload) {
  return request(`/api/invoices/${invoiceId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function crossVerifyDocuments(sourceId, targetId, mode) {
  return request("/api/cross-verify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      source_document_id: Number(sourceId),
      target_document_id: Number(targetId),
      mode,
    }),
  });
}
