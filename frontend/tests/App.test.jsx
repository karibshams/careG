import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "../src/App.jsx";
import { validateSelectedFiles } from "../src/api.js";

describe("Frontend validation and dashboard", () => {
  it("validates supported and unsupported file formats", () => {
    const files = [
      { name: "invoice.pdf" },
      { name: "scan.tiff" },
      { name: "sheet.xlsx" },
      { name: "malware.exe" },
    ];
    const { valid, rejected } = validateSelectedFiles(files);
    expect(valid.map((f) => f.name)).toEqual(["invoice.pdf", "scan.tiff", "sheet.xlsx"]);
    expect(rejected).toHaveLength(1);
    expect(rejected[0]).toContain("malware.exe");
  });

  it("renders dashboard overview from API", async () => {
    globalThis.fetch = vi.fn((url) => {
      if (String(url).includes("/api/dashboard")) {
        return Promise.resolve({
          ok: true,
          json: () =>
            Promise.resolve({
              total_documents: 3,
              completed_documents: 2,
              processing_documents: 0,
              failed_documents: 0,
              needs_review_documents: 1,
              total_invoices: 3,
              total_validation_errors: 1,
              by_file_type: { pdf: 2, xlsx: 1 },
              recent_activity: [
                { id: 1, filename: "inv_1001.pdf", file_type: "pdf", status: "completed" },
              ],
            }),
        });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve([]) });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("inv_1001.pdf")).toBeInTheDocument();
    });
    expect(screen.getByText("Total Documents")).toBeInTheDocument();
  });
});
