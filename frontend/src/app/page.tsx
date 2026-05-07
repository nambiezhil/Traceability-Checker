"use client";

import { useState } from "react";

const defaultApiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

function newId() {
  // Modern browsers (Edge/Chrome) support this; fallback included.
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

type InputEntry = {
  id: string;
  file: File | null;
  type: "Excel" | "PDF" | "Word";
  sheetName: string;
};

type WorkProductFormatEntry = {
  format: string;
  mappedInputEntryId: string | null;
};

export default function Home() {
  const [apiBase, setApiBase] = useState(defaultApiBase);
  const [workProduct, setWorkProduct] = useState<File | null>(null);
  const [workProductSheet, setWorkProductSheet] = useState<string>("Sheet1");
  const [inputEntries, setInputEntries] = useState<InputEntry[]>([
    { id: newId(), file: null, type: "Word", sheetName: "" },
  ]);
  const [workProductFormats, setWorkProductFormats] = useState<WorkProductFormatEntry[]>([
    { format: "SG_$_TSR_$$", mappedInputEntryId: null },
  ]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [result, setResult] = useState<{
    missing_ids: string[];
    unique_work_product_ids: string[];
    missing_count: number;
    total_work_product_ids: number;
    work_product_formats: string[];
  } | null>(null);



  function updateInputEntry(
    index: number,
    patch: Partial<{ file: File | null; type: "Excel" | "PDF" | "Word"; sheetName: string }>
  ) {
    setInputEntries((prev) => {
      const next = prev.map((p) => ({ ...p }));
      next[index] = { ...next[index], ...patch };
      return next;
    });
  }

  function addInputEntry() {
    setInputEntries((prev) => [...prev, { id: newId(), file: null, type: "Word", sheetName: "" }]);
  }

  function addWorkProductFormat() {
    setWorkProductFormats((prev) => [...prev, { format: "", mappedInputEntryId: null }]);
  }

  function updateWorkProductFormat(index: number, value: string) {
    setWorkProductFormats((prev) => {
      const next = prev.map((p) => ({ ...p }));
      next[index].format = value;
      return next;
    });
  }

  function updateWorkProductMappedDoc(index: number, mappedInputEntryId: string | null) {
    setWorkProductFormats((prev) => {
      const next = prev.map((p) => ({ ...p }));
      next[index].mappedInputEntryId = mappedInputEntryId;
      return next;
    });
  }

  async function submitCheck(download = false) {
    setLoading(true);
    setError(null);
    setStatus(null);

    if (!workProduct) {
      setError("Please upload a Work Product file.");
      setLoading(false);
      return;
    }
    const providedInputs = inputEntries.filter((e): e is InputEntry & { file: File } => e.file !== null);
    if (!providedInputs.length) {
      setError("Please upload at least one Input Document.");
      setLoading(false);
      return;
    }

    const providedIndexByEntryId = new Map<string, number>();
    providedInputs.forEach((e, idx) => providedIndexByEntryId.set(e.id, idx));

    if (!workProductFormats.length) {
      setError("Please provide at least one Work Product ID format.");
      setLoading(false);
      return;
    }

    for (const row of workProductFormats) {
      if (!row.format || !row.format.trim()) {
        setError("Please fill all Work Product ID formats.");
        setLoading(false);
        return;
      }
      if (!row.mappedInputEntryId) {
        setError("Please select an Input Document next to each Work Product ID format.");
        setLoading(false);
        return;
      }
      if (!providedIndexByEntryId.has(row.mappedInputEntryId)) {
        setError("One or more mapped Input Documents are missing. Please re-select the mapped document(s).");
        setLoading(false);
        return;
      }
    }


    const formData = new FormData();
    formData.append("work_product_formats", JSON.stringify(workProductFormats.map((r) => r.format)));
    formData.append(
      "work_product_format_doc_map",
      JSON.stringify(workProductFormats.map((r) => providedIndexByEntryId.get(r.mappedInputEntryId!) ?? -1))
    );
    formData.append("work_product", workProduct);
    formData.append("work_product_sheet", workProductSheet);

    // attach input documents (ID formats are mapped from Work Product formats)
    providedInputs.forEach((entry, i) => {
      if (!entry.file) return;
      formData.append("input_documents", entry.file);
      // send per-file sheet name (or empty string if not excel/not provided)
      formData.append("input_sheet_names", entry.type === "Excel" ? entry.sheetName : "");
    });

    try {
      const url = `${apiBase}/traceability/check${download ? "?download=true" : ""}`;
      const res = await fetch(url, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(text || `Request failed: ${res.status}`);
      }

      if (download) {
        const blob = await res.blob();
        const href = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = href;
        link.download = "traceability-report.pdf";
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(href);
        setStatus("PDF report downloaded");
      } else {
        const data = (await res.json()) as typeof result;
        setResult(data);
        setStatus("Traceability check complete");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to run traceability check");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-indigo-50 text-slate-900">
      <div className="mx-auto w-full max-w-[1920px] px-6 py-8">
        <header className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between bg-white/80 backdrop-blur-sm rounded-2xl p-6 shadow-lg border border-slate-200/50">
          <div className="flex-1">
            <p className="text-sm font-semibold text-indigo-600 uppercase tracking-wide mb-1">Traceability Checker</p>
            <h1 className="text-4xl font-bold leading-tight text-slate-900 mb-2">
              Work Product vs Input Documents
            </h1>
            <p className="text-sm text-slate-600">
              Backend API: <span className="font-mono text-indigo-700 font-semibold">{apiBase}</span>
            </p>
          </div>
          <div className="flex items-center gap-3">
            <label className="text-sm font-medium text-slate-700 whitespace-nowrap">API URL:</label>
          <input
              className="w-80 rounded-xl border-2 border-slate-200 bg-white px-4 py-2.5 text-sm shadow-sm transition-all focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
            value={apiBase}
            onChange={(e) => setApiBase(e.target.value)}
            placeholder="http://localhost:8000"
          />
          </div>
        </header>

        <div className="grid gap-6 lg:grid-cols-[1fr_400px] xl:grid-cols-[1fr_450px]">
          <section className="space-y-6">
            <div className="rounded-2xl border-2 border-slate-200/50 bg-white/90 backdrop-blur-sm p-6 shadow-xl space-y-6">
              <div className="border-b border-slate-200 pb-4">
                <p className="text-lg font-bold text-slate-900 mb-2">Inputs</p>
                <p className="text-sm text-slate-600 leading-relaxed">
                  Upload Input Documents first, then upload a Work Product and map each Work Product ID format to a specific Input Document.
                </p>
              </div>

              <div className="space-y-4">
                <div>
                  <p className="text-base font-semibold text-slate-800 mb-1">Input Documents (one or more)</p>
                  <p className="text-xs text-slate-500">
                    For each document: select type, upload file, and provide sheet name if Excel.
                  </p>
                </div>

                <div className="space-y-4">
                  {inputEntries.map((entry, idx) => (
                    <div key={idx} className="rounded-xl bg-gradient-to-r from-slate-50 to-blue-50/30 p-4 border-2 border-slate-200/50 shadow-md hover:shadow-lg transition-shadow space-y-3">
                      <div className="flex flex-wrap gap-3 items-center">
                        <select
                          className="w-28 flex-none rounded-xl border-2 border-slate-200 bg-white px-4 py-2.5 text-sm font-medium shadow-sm transition-all focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
                          value={entry.type}
                          onChange={(e) => updateInputEntry(idx, { type: e.target.value as InputEntry["type"] })}
                        >
                          <option value="Word">Word</option>
                          <option value="PDF">PDF</option>
                          <option value="Excel">Excel</option>
                        </select>

                        <input
                          type="file"
                          className="flex-1 min-w-[250px] rounded-xl border-2 border-slate-200 bg-white px-4 py-2.5 text-sm shadow-sm transition-all focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-sm file:font-semibold file:bg-indigo-50 file:text-indigo-700 hover:file:bg-indigo-100"
                          onChange={(e) => updateInputEntry(idx, { file: e.target.files?.[0] ?? null })}
                        />

                        {entry.type === "Excel" && (
                          <input
                            className="w-40 flex-none rounded-xl border-2 border-slate-200 bg-white px-4 py-2.5 text-sm shadow-sm transition-all focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
                            value={entry.sheetName}
                            onChange={(e) => updateInputEntry(idx, { sheetName: e.target.value })}
                            placeholder="Sheet Name"
                          />
                        )}
                      </div>

                      {idx === inputEntries.length - 1 && (
                        <button
                          type="button"
                          onClick={addInputEntry}
                          className="inline-flex items-center justify-center rounded-xl bg-gradient-to-r from-indigo-600 to-indigo-700 px-5 py-2.5 text-sm font-semibold text-white shadow-md hover:shadow-lg hover:from-indigo-700 hover:to-indigo-800 transition-all"
                          title="Add another Document"
                        >
                          + Add Document
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3 sm:items-end">
                <label className="flex flex-col gap-2 text-sm text-slate-700 sm:col-span-2">
                  <span className="font-semibold text-slate-800">Work Product file</span>
                  <input
                    type="file"
                    className="w-full rounded-xl border-2 border-slate-200 bg-white px-4 py-2.5 text-sm shadow-sm transition-all focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-sm file:font-semibold file:bg-indigo-50 file:text-indigo-700 hover:file:bg-indigo-100"
                    onChange={(e) => setWorkProduct(e.target.files?.[0] ?? null)}
                  />
                </label>

                <label className="flex flex-col gap-2 text-sm text-slate-700">
                  <span className="font-semibold text-slate-800">Sheet name</span>
                  <input
                    className="w-full rounded-xl border-2 border-slate-200 bg-white px-4 py-2.5 text-sm shadow-sm transition-all focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
                    value={workProductSheet}
                    onChange={(e) => setWorkProductSheet(e.target.value)}
                    placeholder="Sheet1"
                  />
                </label>
              </div>

              <div className="space-y-4">
                <div>
                  <p className="text-base font-semibold text-slate-800 mb-1">Work Product ID format(s) + mapped Input Document</p>
                  <p className="text-xs text-slate-500 leading-relaxed">
                    Use <span className="font-mono font-semibold">$</span> to represent digits. Example: format{" "}
                    <span className="font-mono text-indigo-700">SG_$_TSR_$$</span> matches IDs like <span className="font-mono text-indigo-700">SG_3_TSR_15</span>.
                    Map multiple formats to the same document if needed.
                  </p>
                </div>
                <div className="flex flex-col gap-3">
                  {workProductFormats.map((row, idx) => (
                    <div key={idx} className="flex flex-col gap-3 sm:flex-row items-start">
                      <input
                        className="flex-1 rounded-xl border-2 border-slate-200 bg-white px-4 py-2.5 text-sm shadow-sm transition-all focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
                        value={row.format}
                        onChange={(e) => updateWorkProductFormat(idx, e.target.value)}
                        placeholder="ID format (e.g. SG_$_TSR_$$)"
                      />
                      <select
                        className="w-full sm:w-72 flex-none rounded-xl border-2 border-slate-200 bg-white px-4 py-2.5 text-sm font-medium shadow-sm transition-all focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
                        value={row.mappedInputEntryId ?? ""}
                        onChange={(e) => updateWorkProductMappedDoc(idx, e.target.value || null)}
                        disabled={inputEntries.every((e) => !e.file)}
                        title="Select the Input Document where this format must be found"
                      >
                        <option value="">
                          {inputEntries.every((e) => !e.file) ? "Upload input docs first" : "Select input document"}
                        </option>
                        {inputEntries
                          .filter((e) => e.file)
                          .map((e) => (
                            <option key={e.id} value={e.id}>
                              {e.file!.name}
                            </option>
                          ))}
                      </select>
                      {idx === workProductFormats.length - 1 && (
                        <button
                          type="button"
                          onClick={addWorkProductFormat}
                          className="inline-flex size-11 flex-none items-center justify-center rounded-xl bg-indigo-100 text-indigo-700 hover:bg-indigo-200 shadow-sm hover:shadow-md transition-all font-bold text-lg"
                          title="Add another Work Product ID format"
                        >
                          +
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>



              <div className="flex flex-wrap gap-4 pt-4 border-t border-slate-200">
                <ActionButton onClick={() => submitCheck(false)} disabled={loading}>
                  {loading ? "Checking..." : "Run traceability check"}
                </ActionButton>
                <ActionSecondary onClick={() => submitCheck(true)} disabled={loading}>
                  Download PDF report
                </ActionSecondary>
              </div>
            </div>

            {(status || error) && (
              <div className="rounded-xl border-2 border-slate-200/50 bg-white/90 backdrop-blur-sm px-5 py-4 shadow-lg">
                {status && <p className="text-sm font-semibold text-emerald-700 flex items-center gap-2">
                  <span className="text-lg">✓</span> {status}
                </p>}
                {error && <p className="text-sm font-semibold text-rose-700 flex items-center gap-2">
                  <span className="text-lg">✗</span> {error}
                </p>}
              </div>
            )}
          </section>

          <section className="space-y-6">
            <div className="rounded-2xl border-2 border-slate-200/50 bg-white/90 backdrop-blur-sm p-6 shadow-xl">
              <p className="text-lg font-bold text-slate-900 mb-4 pb-3 border-b border-slate-200">Result</p>
              {result ? (
                <div className="mt-4 space-y-4 text-sm text-slate-800">
                  <div className="grid grid-cols-2 gap-4">
                    <div className="bg-slate-50 rounded-lg p-3 border border-slate-200">
                      <p className="text-xs text-slate-500 mb-1">Total IDs</p>
                      <p className="text-2xl font-bold text-slate-900">{result.total_work_product_ids}</p>
                    </div>
                    <div className={`rounded-lg p-3 border-2 ${result.missing_count > 0 ? 'bg-amber-50 border-amber-200' : 'bg-emerald-50 border-emerald-200'}`}>
                      <p className="text-xs text-slate-500 mb-1">Missing</p>
                      <p className={`text-2xl font-bold ${result.missing_count > 0 ? 'text-amber-700' : 'text-emerald-700'}`}>{result.missing_count}</p>
                    </div>
                  </div>
                  {result.missing_ids.length > 0 ? (
                    <div className="mt-4">
                      <p className="font-bold text-amber-700 mb-3 text-base">Missing IDs</p>
                      <ul className="space-y-2 rounded-xl border-2 border-amber-200 bg-amber-50/50 p-4 max-h-96 overflow-y-auto">
                        {result.missing_ids.map((id) => (
                          <li key={id} className="font-mono text-xs text-amber-900 bg-white/50 px-3 py-2 rounded-lg border border-amber-200">
                            {id}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : (
                    <div className="mt-4 rounded-xl border-2 border-emerald-200 bg-emerald-50/50 p-4">
                      <p className="text-emerald-700 font-semibold flex items-center gap-2">
                        <span className="text-xl">✓</span> All IDs are present in the input documents.
                      </p>
                    </div>
                  )}
                </div>
              ) : (
                <div className="mt-4 text-center py-8">
                  <p className="text-sm text-slate-500">Run a check to see results.</p>
                </div>
              )}
            </div>

            <div className="rounded-2xl border-2 border-slate-200/50 bg-gradient-to-br from-indigo-50 to-blue-50/50 p-6 shadow-xl text-sm text-slate-700 space-y-3">
              <p className="font-bold text-slate-900 text-base mb-2">How it works</p>
              <ul className="list-disc space-y-2 pl-5 text-slate-600 leading-relaxed">
                <li>We scan the Work Product for IDs matching your format.</li>
                <li>We verify each ID also appears in the mapped Input Document.</li>
                <li>Missing IDs are listed and included in the downloadable PDF.</li>
              </ul>
            </div>
          </section>
        </div>
      </div>
    </main>
  );
}

function ActionButton({
  children,
  onClick,
  disabled,
}: {
  children: React.ReactNode;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      className="inline-flex items-center justify-center rounded-xl bg-gradient-to-r from-indigo-600 to-indigo-700 px-6 py-3 text-sm font-bold text-white shadow-lg hover:shadow-xl transition-all hover:from-indigo-700 hover:to-indigo-800 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:shadow-none"
      onClick={onClick}
      disabled={disabled}
      type="button"
    >
      {children}
    </button>
  );
}

function ActionSecondary({
  children,
  onClick,
  disabled,
}: {
  children: React.ReactNode;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      className="inline-flex items-center justify-center rounded-xl bg-white px-6 py-3 text-sm font-semibold text-slate-800 ring-2 ring-slate-200 shadow-md hover:shadow-lg transition-all hover:bg-slate-50 hover:ring-indigo-300 disabled:cursor-not-allowed disabled:text-slate-400 disabled:ring-slate-200"
      onClick={onClick}
      disabled={disabled}
      type="button"
    >
      {children}
    </button>
  );
}
