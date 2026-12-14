import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "../src/App.jsx";
import DocumentDetailPanel from "../src/components/DocumentDetailPanel.jsx";
import { validateSelectedFiles } from "../src/api.js";

describe("Frontend validation, dashboard, and editable line items", () => {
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

  it("supports inline line-item editing, add/delete row, validation, and save/cancel", async () => {
    const onRefresh = vi.fn();
    globalThis.fetch = vi.fn(() =>
      Promise.resolve({ ok: true, json: () => Promise.resolve({ id: 10, manually_corrected: true }) })
    );

    const detail = {
      id: 1,
      filename: "sample.pdf",
      file_type: "pdf",
      page_count: 1,
      ocr_used: false,
      status: "needs_review",
      validation_errors: [
        { id: 1, rule_code: "TOTAL_MISMATCH", severity: "error", field_name: "total", message: "Mismatch" },
      ],
      invoices: [
        {
          id: 10,
          invoice_number: "INV-1",
          invoice_date: "2026-01-01",
          supplier_name: "Acme",
          customer_name: "CareG",
          subtotal: 100,
          tax: 10,
          total: 110,
          currency: "USD",
          confidence_score: 0.9,
          manually_corrected: false,
          is_duplicate: false,
          line_items: [{ id: 1, description: "Gloves", quantity: 2, unit_price: 50, amount: 100 }],
        },
      ],
      processing_history: [],
    };

    render(<DocumentDetailPanel detail={detail} onRefresh={onRefresh} />);

    fireEvent.click(screen.getByText("+ Add Row"));
    expect(screen.getByLabelText("Line item 2 description")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Line item 2 description"), { target: { value: "Masks" } });
    fireEvent.change(screen.getByLabelText("Line item 2 quantity"), { target: { value: "-5" } });
    fireEvent.click(screen.getByText("Save Correction"));
    expect(screen.getByText(/invalid quantity/i)).toBeInTheDocument();

    fireEvent.click(screen.getAllByText("Delete")[1]);
    fireEvent.click(screen.getByText("Save Correction"));
    await waitFor(() => {
      expect(onRefresh).toHaveBeenCalled();
    });
  });
});
