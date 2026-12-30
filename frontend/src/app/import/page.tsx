"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  BarChart3, ChevronDown, Download, FileSpreadsheet, LoaderCircle, MessageCircle, RefreshCw, Search, Sparkles, Table2, Upload, X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { InsightsPanel } from "./insights-panel";
import { AiAssistant } from "./ai-assistant";
import { TrendsPanel } from "./trends-panel";
import {
  downloadV2ImportCsv, getV2Import, listV2Imports, reparseV2Import, uploadV2Import,
  type CashFlowScope, type ImportDetail, type ImportPage, type LedgerFilters, type LedgerSort,
} from "@/lib/api/client";

type Phase = "idle" | "uploading" | "parsing" | "backend-cold" | "success" | "error";
type Tab = "ledger" | "trends" | "insights" | "chat";

const MAX_FILE_BYTES = 10_485_760;
const PAGE_SIZE = 50;

const inrFormatter = new Intl.NumberFormat("en-IN", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function toPaise(value: string): bigint | null {
  const match = /^(-)?(\d+)(?:\.(\d{1,2}))?$/.exec(value.trim());
  if (!match) return null;
  const sign = match[1] ? BigInt(-1) : BigInt(1);
  const rupees = BigInt(match[2]);
  const paise = BigInt((match[3] ?? "").padEnd(2, "0"));
  return sign * (rupees * BigInt(100) + paise);
}

function formatPaise(paise: bigint): string {
  const zero = BigInt(0);
  const hundred = BigInt(100);
  const negative = paise < zero;
  const abs = negative ? -paise : paise;
  const whole = abs / hundred;
  const frac = (abs % hundred).toString().padStart(2, "0");
  const formattedWhole = new Intl.NumberFormat("en-IN").format(whole);
  return `${negative ? "-" : ""}₹${formattedWhole}.${frac}`;
}

function money(value: string): string {
  const paise = toPaise(value);
  if (paise !== null) return formatPaise(paise);
  const parsed = Number(value);
  return Number.isFinite(parsed) ? `₹${inrFormatter.format(parsed)}` : `₹${value}`;
}

function netCashFlow(income: string, expense: string): string {
  const inc = toPaise(income);
  const exp = toPaise(expense);
  if (inc === null || exp === null) return "—";
  return formatPaise(inc - exp);
}

const EXCLUSION_LABELS: Record<string, string> = {
  reference_or_summary_sheet: "Reference / summary sheet",
  breakdown_reference_sheet: "Breakdown sheet (excluded to avoid double-counting)",
  reconciliation_sheet: "Payable reconciliation sheet (bills & partial payments)",
  header_or_prelude: "Header or title row",
  total_or_balance: "Total / balance row",
  formula_value: "Unresolved formula",
  missing_amount: "Missing amount",
  zero_amount: "Zero amount",
  invalid_date: "Invalid or missing date",
  invalid_transaction: "Incomplete or unreadable entry",
  missing_description: "Missing description",
  description_length: "Description too long",
  ambiguous_direction: "Unclear debit/credit direction",
  non_transaction: "Notes / non-transaction row",
  amount_precision: "More than two decimal places",
  invalid_amount: "Unreadable amount",
};

function exclusionLabel(reason: string): string {
  if (EXCLUSION_LABELS[reason]) return EXCLUSION_LABELS[reason];
  const prefix = reason.split(":", 1)[0];
  return EXCLUSION_LABELS[prefix] ?? reason.replaceAll("_", " ");
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Please retry.";
}

export default function ImportPage() {
  const [file, setFile] = useState<File | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [progress, setProgress] = useState(0);
  const [uploadMessage, setUploadMessage] = useState("");
  const [list, setList] = useState<ImportPage | null>(null);
  const [listError, setListError] = useState("");
  const [listLoading, setListLoading] = useState(true);
  const [detail, setDetail] = useState<ImportDetail | null>(null);
  const [detailError, setDetailError] = useState("");
  const [detailLoading, setDetailLoading] = useState(false);
  const [tableLoading, setTableLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<Tab>("ledger");
  const [chatOpenedVersionId, setChatOpenedVersionId] = useState<string | null>(null);
  const [insightsCount, setInsightsCount] = useState<number | null>(null);
  const [highlightedTxId, setHighlightedTxId] = useState<string | null>(null);
  const [pageInput, setPageInput] = useState("1");
  const [exportingCsv, setExportingCsv] = useState(false);
  const [reparsing, setReparsing] = useState(false);

  const [searchInput, setSearchInput] = useState("");
  const [filters, setFilters] = useState<LedgerFilters>({ sort: "date_desc" });

  const coldTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const autoSelectedRef = useRef(false);
  const detailReqRef = useRef(0);
  const filtersRef = useRef<LedgerFilters>(filters);

  useEffect(() => {
    filtersRef.current = filters;
  }, [filters]);

  const loadList = useCallback(async (page = 1) => {
    setListLoading(true);
    setListError("");
    try {
      const result = await listV2Imports(page);
      setList(result);
      return result;
    } catch (error) {
      setListError(errorMessage(error));
      return null;
    } finally {
      setListLoading(false);
    }
  }, []);

  const loadDetail = useCallback(async (
    importId: string,
    page = 1,
    nextFilters?: LedgerFilters,
    options?: { replaceAll?: boolean; focusTransactionId?: string },
  ) => {
    const reqId = ++detailReqRef.current;
    const replaceAll = options?.replaceAll ?? false;
    if (replaceAll) {
      setDetailLoading(true);
      setInsightsCount(null);
      setHighlightedTxId(null);
    } else {
      setTableLoading(true);
    }
    setDetailError("");
    try {
      const record = await getV2Import(
        importId,
        page,
        PAGE_SIZE,
        options?.focusTransactionId,
        nextFilters,
        replaceAll,
      );
      if (reqId !== detailReqRef.current) return;
      if (replaceAll) {
        setDetail(record);
      } else {
        setDetail((current) => {
          if (!current || current.import_record.id !== record.import_record.id) return record;
          return {
            ...current,
            import_record: record.import_record,
            transactions: record.transactions,
            filtered_total: record.filtered_total,
            page: record.page,
            page_size: record.page_size,
            total: record.total,
            dataset_version_id: record.dataset_version_id,
          };
        });
      }
      setPageInput(String(record.page));
      if (options?.focusTransactionId) {
        const targetId = options.focusTransactionId;
        setHighlightedTxId(targetId);
        setActiveTab("ledger");
        window.setTimeout(() => {
          document.getElementById(`transaction-${targetId}`)
            ?.scrollIntoView({ behavior: "smooth", block: "center" });
        }, 60);
      }
    } catch (error) {
      if (reqId !== detailReqRef.current) return;
      setDetailError(errorMessage(error));
    } finally {
      if (reqId === detailReqRef.current) {
        setDetailLoading(false);
        setTableLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadList().then((result) => {
      if (!result || autoSelectedRef.current) return;
      autoSelectedRef.current = true;
      if (result.items.length === 0) {
        setUploadOpen(true);
        return;
      }
      const preferred = result.items.find((item) => item.status === "committed") ?? result.items[0];
      void loadDetail(preferred.id, 1, { sort: "date_desc" }, { replaceAll: true });
    });
    return () => {
      if (coldTimer.current) clearTimeout(coldTimer.current);
    };
  }, [loadList, loadDetail]);

  const activeImportId = detail?.import_record.id;
  useEffect(() => {
    if (!activeImportId) return;
    const handle = window.setTimeout(() => {
      const trimmed = searchInput.trim();
      const current = filtersRef.current;
      if ((current.q ?? "") === trimmed) return;
      const updated: LedgerFilters = { ...current, q: trimmed || undefined };
      filtersRef.current = updated;
      setFilters(updated);
      setHighlightedTxId(null);
      void loadDetail(activeImportId, 1, updated);
    }, 300);
    return () => window.clearTimeout(handle);
  }, [searchInput, activeImportId, loadDetail]);

  const handleJumpToTransaction = useCallback(async (transactionId: string) => {
    if (!activeImportId) return;
    const resetFilters: LedgerFilters = { sort: "date_desc" };
    setSearchInput("");
    setFilters(resetFilters);
    await loadDetail(activeImportId, 1, resetFilters, { focusTransactionId: transactionId });
  }, [activeImportId, loadDetail]);

  function selectImport(importId: string) {
    const reset: LedgerFilters = { sort: "date_desc" };
    setSearchInput("");
    setFilters(reset);
    setActiveTab("ledger");
    void loadDetail(importId, 1, reset, { replaceAll: true });
  }

  function updateFilter(patch: Partial<LedgerFilters>) {
    if (!activeImportId) return;
    const updated: LedgerFilters = { ...filters, ...patch };
    setFilters(updated);
    setHighlightedTxId(null);
    void loadDetail(activeImportId, 1, updated);
  }

  function clearFilters() {
    if (!activeImportId) return;
    const reset: LedgerFilters = { sort: "date_desc" };
    setSearchInput("");
    setFilters(reset);
    setHighlightedTxId(null);
    void loadDetail(activeImportId, 1, reset);
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setPhase("error");
      setUploadMessage("Choose an .xlsx workbook first.");
      return;
    }
    if (!file.name.toLowerCase().endsWith(".xlsx") || !file.size || file.size > MAX_FILE_BYTES) {
      setPhase("error");
      setUploadMessage("Choose an .xlsx workbook between 1 byte and 10 MB.");
      return;
    }
    setPhase("uploading");
    setProgress(0);
    setUploadMessage("");
    coldTimer.current = setTimeout(() => setPhase("backend-cold"), 8_000);
    try {
      const { result, duplicate } = await uploadV2Import(
        file,
        (percent) => setProgress(percent),
        () => setPhase("parsing"),
      );
      setPhase(result.status === "committed" ? "success" : "error");
      setUploadMessage(
        result.status === "failed"
          ? result.error_message || "This workbook previously failed to import. Correct the file before trying again."
          : result.status !== "committed"
            ? "This workbook is already being processed. Check its status below."
            : duplicate
              ? "This workbook was already imported. Showing the existing record."
              : `Imported ${result.transaction_count} transactions from ${result.file_name}.`,
      );
      if (result.status === "committed") setUploadOpen(false);
      const reset: LedgerFilters = { sort: "date_desc" };
      setSearchInput("");
      setFilters(reset);
      setActiveTab("ledger");
      await Promise.all([
        loadList(),
        loadDetail(result.id, 1, reset, { replaceAll: true }),
      ]);
    } catch (error) {
      setPhase("error");
      setUploadMessage(errorMessage(error));
      await loadList();
    } finally {
      if (coldTimer.current) clearTimeout(coldTimer.current);
      coldTimer.current = null;
    }
  }

  const busy = phase === "uploading" || phase === "parsing" || phase === "backend-cold";
  const activeScope: CashFlowScope = filters.scope ?? "all";
  const hasActiveFilters = Boolean(
    filters.q
      || filters.direction
      || filters.sheet
      || filters.category
      || (filters.sort && filters.sort !== "date_desc")
      || activeScope !== "all",
  );
  const categoryOptions = Array.from(new Set(
    (detail?.category_breakdown ?? []).map((item) => item.category),
  )).sort((a, b) => a.localeCompare(b));

  async function handleExportLedgerCsv() {
    if (!detail) return;
    setExportingCsv(true);
    setDetailError("");
    try {
      await downloadV2ImportCsv(detail.import_record.id, filters);
    } catch (error) {
      setDetailError(errorMessage(error));
    } finally {
      setExportingCsv(false);
    }
  }

  async function handleReparse() {
    if (!detail) return;
    const confirmed = window.confirm(
      `Re-parse "${detail.import_record.file_name}" with the latest parser? This appends a new dataset version while keeping the previous version intact.`,
    );
    if (!confirmed) return;
    setReparsing(true);
    setUploadMessage("");
    try {
      const updated = await reparseV2Import(detail.import_record.id);
      setPhase("success");
      setUploadMessage(`Re-parsed ${updated.file_name} with the latest parser (${updated.transaction_count.toLocaleString("en-IN")} rows).`);
      const reset: LedgerFilters = { sort: "date_desc" };
      setSearchInput("");
      setFilters(reset);
      setActiveTab("ledger");
      await Promise.all([
        loadList(list?.page ?? 1),
        loadDetail(updated.id, 1, reset, { replaceAll: true }),
      ]);
    } catch (error) {
      setPhase("error");
      setUploadMessage(errorMessage(error));
    } finally {
      setReparsing(false);
    }
  }

  function handleCategoryClick(category: string, direction: "income" | "expense") {
    if (!activeImportId) return;
    const updated: LedgerFilters = { ...filters, category, direction };
    setFilters(updated);
    setHighlightedTxId(null);
    setActiveTab("ledger");
    void loadDetail(activeImportId, 1, updated);
  }
  const matchingTotal = detail ? (detail.filtered_total ?? detail.total) : 0;
  const totalPages = Math.max(1, Math.ceil(matchingTotal / PAGE_SIZE));
  const hasScopeSplit = Boolean(detail?.operating_totals && detail?.non_operating_totals);
  const kpiIncome = detail
    ? activeScope === "operating" && detail.operating_totals
      ? detail.operating_totals.income
      : activeScope === "non_operating" && detail.non_operating_totals
        ? detail.non_operating_totals.income
        : detail.import_record.income_total
    : "0.00";
  const kpiExpense = detail
    ? activeScope === "operating" && detail.operating_totals
      ? detail.operating_totals.expense
      : activeScope === "non_operating" && detail.non_operating_totals
        ? detail.non_operating_totals.expense
        : detail.import_record.expense_total
    : "0.00";
  const kpiRowCount = detail
    ? activeScope === "operating" && detail.operating_totals
      ? detail.operating_totals.transaction_count
      : activeScope === "non_operating" && detail.non_operating_totals
        ? detail.non_operating_totals.transaction_count
        : detail.import_record.transaction_count
    : 0;

  function jumpToPage(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail) return;
    const requested = Number.parseInt(pageInput, 10);
    if (!Number.isFinite(requested)) return;
    const clamped = Math.min(totalPages, Math.max(1, requested));
    setHighlightedTxId(null);
    void loadDetail(detail.import_record.id, clamped, filters);
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5 text-stone-900 dark:text-stone-100">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight md:text-3xl">Workbook imports</h1>
          <p className="mt-1 text-sm text-stone-600 dark:text-stone-400">
            Auditable cash-flow ledger, rule-based checks, and evidence-backed Q&amp;A.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {detail?.import_record.status === "committed" && (
            <Button
              type="button"
              variant="outline"
              disabled={reparsing || busy}
              className="gap-2"
              onClick={() => void handleReparse()}
              title="Re-run the latest workbook parser into a new dataset version (preserves history)"
            >
              <RefreshCw className={`h-4 w-4 ${reparsing ? "animate-spin" : ""}`} />
              {reparsing ? "Re-parsing…" : "Re-parse"}
            </Button>
          )}
          <Button
            type="button"
            variant={uploadOpen ? "outline" : "default"}
            className="gap-2"
            onClick={() => setUploadOpen((open) => !open)}
          >
            {uploadOpen ? <X className="h-4 w-4" /> : <Upload className="h-4 w-4" />}
            {uploadOpen ? "Close upload" : "Upload workbook"}
          </Button>
        </div>
      </div>

      {uploadMessage && phase !== "idle" && (
        <p role="status" aria-live="polite" className={`rounded-lg border px-3 py-2 text-sm ${
          phase === "error"
            ? "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-300"
            : "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300"
        }`}>
          {uploadMessage}
        </p>
      )}

      {uploadOpen && (
        <Card>
          <CardContent className="pt-5">
            <form onSubmit={(event) => void submit(event)} className="space-y-3">
              <label htmlFor="workbook" className="flex items-center gap-2 text-sm font-semibold">
                <FileSpreadsheet className="h-4 w-4 text-amber-700 dark:text-amber-300" />
                Select an .xlsx workbook (up to 10 MB)
              </label>
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                <input
                  id="workbook"
                  type="file"
                  accept=".xlsx"
                  disabled={busy}
                  onChange={(event) => {
                    setFile(event.target.files?.[0] ?? null);
                    setPhase("idle");
                    setUploadMessage("");
                  }}
                  className="block min-w-0 flex-1 rounded-lg border border-stone-300 bg-white p-2 text-sm file:mr-3 file:rounded file:border-0 file:bg-amber-100 file:px-3 file:py-1 file:text-amber-950 dark:border-stone-700 dark:bg-gray-900"
                />
                <Button type="submit" disabled={busy || !file} className="gap-2">
                  {busy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
                  {busy ? "Processing…" : "Import workbook"}
                </Button>
              </div>
              <div role="status" aria-live="polite" className="text-xs text-stone-600 dark:text-stone-400">
                {phase === "uploading" && `Uploading… ${progress}%`}
                {phase === "parsing" && "Upload complete. Parsing and saving transactions…"}
                {phase === "backend-cold" && "The server is waking up. Your import is still processing…"}
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {listLoading && !list ? (
        <p role="status" className="flex items-center gap-2 text-sm text-stone-600 dark:text-stone-400">
          <LoaderCircle className="h-4 w-4 animate-spin" /> Loading workbooks…
        </p>
      ) : listError ? (
        <Card>
          <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-5">
            <p role="alert" className="text-sm text-rose-700 dark:text-rose-400">{listError}</p>
            <Button type="button" variant="outline" onClick={() => void loadList(list?.page ?? 1)}>Retry</Button>
          </CardContent>
        </Card>
      ) : list && list.items.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" aria-label="Past imports">
          {list.items.map((item) => {
            const active = detail?.import_record.id === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => selectImport(item.id)}
                className={`flex max-w-full items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs transition-colors ${
                  active
                    ? "border-amber-400 bg-amber-50 text-amber-950 shadow-sm dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100"
                    : "border-stone-200 bg-white text-stone-700 hover:border-amber-300 dark:border-stone-800 dark:bg-gray-900 dark:text-stone-300"
                }`}
              >
                <FileSpreadsheet className="h-3.5 w-3.5 shrink-0 text-amber-700 dark:text-amber-300" />
                <span className="max-w-[200px] truncate font-medium">{item.file_name}</span>
                <span className="whitespace-nowrap text-stone-500 dark:text-stone-400">
                  {item.transaction_count.toLocaleString("en-IN")} rows
                </span>
                {active && (
                  <span className="rounded bg-amber-200/80 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-950 dark:bg-amber-800/70 dark:text-amber-100">
                    Active
                  </span>
                )}
              </button>
            );
          })}
          {list.total > list.page_size && (
            <div className="flex items-center gap-1.5 text-xs">
              <Button type="button" variant="outline" size="sm" disabled={list.page <= 1 || listLoading} onClick={() => void loadList(list.page - 1)}>Prev</Button>
              <span className="text-stone-500">p.{list.page}</span>
              <Button type="button" variant="outline" size="sm" disabled={list.page * list.page_size >= list.total || listLoading} onClick={() => void loadList(list.page + 1)}>Next</Button>
            </div>
          )}
        </div>
      )}

      {!listLoading && list && list.items.length === 0 && (
        <Card>
          <CardContent className="py-10 text-center text-sm text-stone-600 dark:text-stone-400">
            No workbooks imported yet. Upload an `.xlsx` file above to get started.
          </CardContent>
        </Card>
      )}

      {detailLoading && (
        <Card>
          <CardContent className="flex items-center gap-2 py-8 text-sm text-stone-600 dark:text-stone-400">
            <LoaderCircle className="h-4 w-4 animate-spin" /> Loading workbook details…
          </CardContent>
        </Card>
      )}

      {detailError && !detail && (
        <p role="alert" className="text-sm text-rose-700 dark:text-rose-400">{detailError}</p>
      )}

      {detail && !detailLoading && (
        <div className="space-y-4">
          {detail.import_record.status === "committed" && hasScopeSplit && detail.operating_totals && detail.non_operating_totals && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div
                role="group"
                aria-label="Cash-flow scope"
                className="inline-flex flex-wrap rounded-lg border border-stone-200 bg-stone-50 p-0.5 dark:border-stone-800 dark:bg-stone-900"
              >
                {([
                  { value: "all", label: "All entries", count: detail.import_record.transaction_count },
                  { value: "operating", label: "Operating only", count: detail.operating_totals.transaction_count },
                  { value: "non_operating", label: "Non-operating", count: detail.non_operating_totals.transaction_count },
                ] as const).map((option) => (
                  <button
                    key={option.value}
                    type="button"
                    aria-pressed={activeScope === option.value}
                    onClick={() => updateFilter({ scope: option.value === "all" ? undefined : option.value })}
                    className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                      activeScope === option.value
                        ? "bg-white text-stone-900 shadow-sm dark:bg-gray-800 dark:text-stone-100"
                        : "text-stone-600 hover:text-stone-900 dark:text-stone-400 dark:hover:text-stone-100"
                    }`}
                  >
                    <span>{option.label}</span>
                    <span className="tabular-nums text-[11px] text-stone-500 dark:text-stone-400">
                      ({option.count.toLocaleString("en-IN")})
                    </span>
                  </button>
                ))}
              </div>
              {activeScope !== "all" && (
                <p className="text-[11px] text-stone-500 dark:text-stone-400">
                  Rule-based tag: BG, loan, EMI, deposit, chit, and bank transfers (raw rows unchanged).
                </p>
              )}
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/80 p-4 dark:border-emerald-900/70 dark:bg-emerald-950/30">
              <p className="text-xs font-medium uppercase tracking-wide text-emerald-800 dark:text-emerald-300">
                Income{activeScope !== "all" ? ` · ${activeScope === "operating" ? "Operating" : "Non-op"}` : ""}
              </p>
              <p className="mt-1 text-xl font-bold tabular-nums text-emerald-950 dark:text-emerald-100">
                {money(kpiIncome)}
              </p>
            </div>
            <div className="rounded-xl border border-rose-200 bg-rose-50/80 p-4 dark:border-rose-900/70 dark:bg-rose-950/30">
              <p className="text-xs font-medium uppercase tracking-wide text-rose-800 dark:text-rose-300">
                Expense{activeScope !== "all" ? ` · ${activeScope === "operating" ? "Operating" : "Non-op"}` : ""}
              </p>
              <p className="mt-1 text-xl font-bold tabular-nums text-rose-950 dark:text-rose-100">
                {money(kpiExpense)}
              </p>
            </div>
            <div className="rounded-xl border border-stone-200 bg-white p-4 dark:border-stone-800 dark:bg-gray-900">
              <p className="text-xs font-medium uppercase tracking-wide text-stone-500 dark:text-stone-400">
                Net cash flow{activeScope !== "all" ? ` · ${activeScope === "operating" ? "Operating" : "Non-op"}` : ""}
              </p>
              <p className="mt-1 text-xl font-bold tabular-nums">
                {netCashFlow(kpiIncome, kpiExpense)}
              </p>
              <p className="mt-0.5 text-[11px] text-stone-500 dark:text-stone-400">
                {kpiRowCount.toLocaleString("en-IN")} {activeScope === "all" ? "committed" : activeScope === "operating" ? "operating" : "non-operating"} rows · cash flow is not profit
              </p>
            </div>
          </div>

          {detail.import_record.error_message && (
            <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-300">
              {detail.import_record.error_message}
            </p>
          )}

          {detail.import_record.status === "committed" && detail.import_record.source_row_count > detail.import_record.transaction_count && (
            <details className="group/excl rounded-xl border border-amber-200 bg-amber-50/80 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-4 py-2.5 font-medium">
                <span>
                  {(detail.import_record.source_row_count - detail.import_record.transaction_count).toLocaleString("en-IN")} source rows excluded from totals — view breakdown
                </span>
                <ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open/excl:rotate-180" />
              </summary>
              {(detail.excluded_summary?.length ?? 0) > 0 && (
                <div className="overflow-x-auto border-t border-amber-200/80 px-4 py-2 dark:border-amber-900/70">
                  <table className="w-full min-w-[420px] text-left text-xs">
                    <thead>
                      <tr className="border-b border-amber-300/70 dark:border-amber-800">
                        <th className="py-1.5 pr-3 font-medium">Sheet</th>
                        <th className="py-1.5 pr-3 font-medium">Reason</th>
                        <th className="py-1.5 text-right font-medium">Rows</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.excluded_summary!.map((item) => (
                        <tr key={`${item.sheet_name}:${item.reason}`} className="border-b border-amber-200/50 last:border-b-0 dark:border-amber-900/50">
                          <td className="py-1.5 pr-3 font-medium">{item.sheet_name}</td>
                          <td className="py-1.5 pr-3">{exclusionLabel(item.reason)}</td>
                          <td className="py-1.5 text-right tabular-nums">{item.count.toLocaleString("en-IN")}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </details>
          )}

          {detail.import_record.status === "committed" && (
            <div className="space-y-4">
              <div role="tablist" aria-label="Workbook views" className="flex flex-wrap gap-2 border-b border-stone-200 pb-2 dark:border-stone-800">
                <button
                  id="tab-ledger"
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "ledger"}
                  aria-controls="panel-ledger"
                  onClick={() => setActiveTab("ledger")}
                  className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
                    activeTab === "ledger"
                      ? "bg-amber-100 text-amber-950 dark:bg-amber-900/40 dark:text-amber-200"
                      : "text-stone-600 hover:bg-stone-100 dark:text-stone-400 dark:hover:bg-stone-900"
                  }`}
                >
                  <Table2 className="h-4 w-4" />
                  Ledger
                  <span className="rounded-full bg-white/80 px-2 py-0.5 text-xs tabular-nums text-stone-700 dark:bg-gray-900 dark:text-stone-300">
                    {kpiRowCount.toLocaleString("en-IN")}
                  </span>
                </button>
                <button
                  id="tab-trends"
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "trends"}
                  aria-controls="panel-trends"
                  onClick={() => setActiveTab("trends")}
                  className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
                    activeTab === "trends"
                      ? "bg-amber-100 text-amber-950 dark:bg-amber-900/40 dark:text-amber-200"
                      : "text-stone-600 hover:bg-stone-100 dark:text-stone-400 dark:hover:bg-stone-900"
                  }`}
                >
                  <BarChart3 className="h-4 w-4" />
                  Trends
                </button>
                {detail.dataset_version_id && (
                  <>
                    <button
                      id="tab-insights"
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "insights"}
                      aria-controls="panel-insights"
                      onClick={() => setActiveTab("insights")}
                      className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
                        activeTab === "insights"
                          ? "bg-amber-100 text-amber-950 dark:bg-amber-900/40 dark:text-amber-200"
                          : "text-stone-600 hover:bg-stone-100 dark:text-stone-400 dark:hover:bg-stone-900"
                      }`}
                    >
                      <Sparkles className="h-4 w-4" />
                      Insights
                      {insightsCount !== null && (
                        <span className="rounded-full bg-white/80 px-2 py-0.5 text-xs tabular-nums text-stone-700 dark:bg-gray-900 dark:text-stone-300">
                          {insightsCount}
                        </span>
                      )}
                    </button>
                    <button
                      id="tab-chat"
                      type="button"
                      role="tab"
                      aria-selected={activeTab === "chat"}
                      aria-controls="panel-chat"
                      onClick={() => {
                        if (detail.dataset_version_id) setChatOpenedVersionId(detail.dataset_version_id);
                        setActiveTab("chat");
                      }}
                      className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
                        activeTab === "chat"
                          ? "bg-amber-100 text-amber-950 dark:bg-amber-900/40 dark:text-amber-200"
                          : "text-stone-600 hover:bg-stone-100 dark:text-stone-400 dark:hover:bg-stone-900"
                      }`}
                    >
                      <MessageCircle className="h-4 w-4" />
                      Ask AI
                    </button>
                  </>
                )}
              </div>

              <div id="panel-ledger" aria-labelledby="tab-ledger" className={activeTab === "ledger" ? "space-y-3" : "hidden"} role="tabpanel">
                <div className="flex flex-wrap items-center gap-2 rounded-xl border border-stone-200 bg-white p-3 dark:border-stone-800 dark:bg-gray-900">
                  <div className="relative min-w-[200px] flex-1">
                    <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-stone-400" />
                    <input
                      type="search"
                      value={searchInput}
                      onChange={(event) => setSearchInput(event.target.value)}
                      placeholder="Search descriptions (e.g. bran, diesel)…"
                      aria-label="Search transaction descriptions"
                      className="w-full rounded-lg border border-stone-300 bg-white py-2 pl-8 pr-3 text-sm dark:border-stone-700 dark:bg-gray-950"
                    />
                  </div>
                  <select
                    aria-label="Filter by sheet"
                    value={filters.sheet ?? ""}
                    onChange={(event) => updateFilter({ sheet: event.target.value || undefined })}
                    className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm dark:border-stone-700 dark:bg-gray-950"
                  >
                    <option value="">All sheets</option>
                    {(detail.available_sheets ?? []).map((sheet) => (
                      <option key={sheet} value={sheet}>{sheet}</option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter by direction"
                    value={filters.direction ?? ""}
                    onChange={(event) => updateFilter({ direction: (event.target.value || undefined) as LedgerFilters["direction"] })}
                    className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm dark:border-stone-700 dark:bg-gray-950"
                  >
                    <option value="">All types</option>
                    <option value="income">Income</option>
                    <option value="expense">Expense</option>
                  </select>
                  <select
                    aria-label="Filter by category"
                    value={filters.category ?? ""}
                    onChange={(event) => updateFilter({ category: event.target.value || undefined })}
                    className="max-w-[180px] rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm dark:border-stone-700 dark:bg-gray-950"
                  >
                    <option value="">All categories</option>
                    {categoryOptions.map((cat) => (
                      <option key={cat} value={cat}>{cat}</option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter by cash-flow scope"
                    value={activeScope}
                    onChange={(event) => {
                      const next = event.target.value as CashFlowScope;
                      updateFilter({ scope: next === "all" ? undefined : next });
                    }}
                    className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm dark:border-stone-700 dark:bg-gray-950"
                  >
                    <option value="all">All scopes</option>
                    <option value="operating">Operating only</option>
                    <option value="non_operating">Non-operating</option>
                  </select>
                  <select
                    aria-label="Sort transactions"
                    value={filters.sort ?? "date_desc"}
                    onChange={(event) => updateFilter({ sort: event.target.value as LedgerSort })}
                    className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm dark:border-stone-700 dark:bg-gray-950"
                  >
                    <option value="date_desc">Newest first</option>
                    <option value="date_asc">Oldest first</option>
                    <option value="amount_desc">Highest amount</option>
                    <option value="amount_asc">Lowest amount</option>
                  </select>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={exportingCsv}
                    onClick={() => void handleExportLedgerCsv()}
                    className="gap-1.5"
                  >
                    {exportingCsv ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                    Export CSV
                  </Button>
                  {hasActiveFilters && (
                    <Button type="button" variant="ghost" size="sm" onClick={clearFilters}>
                      Clear
                    </Button>
                  )}
                </div>

                {detailError && (
                  <p role="alert" className="text-sm text-rose-700 dark:text-rose-400">{detailError}</p>
                )}

                <div className="relative overflow-hidden rounded-xl border border-stone-200 bg-white dark:border-stone-800 dark:bg-gray-900">
                  {tableLoading && (
                    <div className="absolute inset-0 z-10 flex items-center justify-center bg-white/70 backdrop-blur-[1px] dark:bg-gray-900/70">
                      <span className="inline-flex items-center gap-2 rounded-lg bg-white px-3 py-1.5 text-sm shadow dark:bg-gray-800">
                        <LoaderCircle className="h-4 w-4 animate-spin" /> Updating ledger…
                      </span>
                    </div>
                  )}
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[680px] text-left text-sm">
                      <thead className="sticky top-0 border-b border-stone-200 bg-stone-50 text-xs uppercase tracking-wide text-stone-600 dark:border-stone-800 dark:bg-stone-900 dark:text-stone-400">
                        <tr>
                          <th className="px-3 py-2.5 font-medium">Date</th>
                          <th className="px-3 py-2.5 font-medium">Description</th>
                          <th className="px-3 py-2.5 font-medium">Direction</th>
                          <th className="px-3 py-2.5 text-right font-medium">Amount</th>
                          <th className="px-3 py-2.5 font-medium">Source</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-stone-100 dark:divide-stone-800">
                        {detail.transactions.length === 0 ? (
                          <tr>
                            <td colSpan={5} className="px-3 py-8 text-center text-sm text-stone-500 dark:text-stone-400">
                              No transactions match the current filters.
                            </td>
                          </tr>
                        ) : detail.transactions.map((row) => {
                          const isHighlighted = highlightedTxId === row.id;
                          return (
                            <tr
                              key={row.id}
                              id={`transaction-${row.id}`}
                              className={`scroll-mt-24 transition-colors ${
                                isHighlighted
                                  ? "bg-amber-100/90 ring-2 ring-inset ring-amber-400 dark:bg-amber-900/40 dark:ring-amber-600"
                                  : "hover:bg-stone-50 dark:hover:bg-stone-900/50"
                              }`}
                            >
                              <td className="whitespace-nowrap px-3 py-2.5 tabular-nums">{row.transaction_date}</td>
                              <td className="px-3 py-2.5">
                                {row.description}
                                {row.cash_flow_scope === "non_operating" && (
                                  <span
                                    className="ml-2 inline-block rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-900 dark:bg-amber-950/60 dark:text-amber-200"
                                    title="Matched non-operating keyword rule (BG, loan, EMI, deposit, chit, or bank transfer)"
                                  >
                                    Non-op
                                  </span>
                                )}
                              </td>
                              <td className="whitespace-nowrap px-3 py-2.5 capitalize">
                                <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${
                                  row.direction === "income"
                                    ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                                    : "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
                                }`}>
                                  {row.direction}
                                </span>
                              </td>
                              <td className="whitespace-nowrap px-3 py-2.5 text-right font-medium tabular-nums">
                                {money(row.amount)}
                                {row.value_source && row.value_source !== "literal" && (
                                  <span
                                    className="ml-2 rounded bg-stone-200 px-1.5 py-0.5 text-[10px] font-medium text-stone-700 dark:bg-stone-800 dark:text-stone-300"
                                    title={row.value_source === "formula_evaluated"
                                      ? "Evaluated from literal Excel arithmetic formula"
                                      : "Read from Excel saved formula result"}
                                  >
                                    {row.value_source === "formula_evaluated" ? "Formula" : "Cached"}
                                  </span>
                                )}
                              </td>
                              <td className="whitespace-nowrap px-3 py-2.5 text-xs text-stone-500 dark:text-stone-400">
                                {row.source_sheet}:{row.source_row}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                  <p className="text-xs text-stone-600 dark:text-stone-400">
                    Showing <strong className="tabular-nums">{matchingTotal.toLocaleString("en-IN")}</strong> matching {matchingTotal === 1 ? "entry" : "entries"} · Page <strong className="tabular-nums">{detail.page}</strong> of <strong className="tabular-nums">{totalPages}</strong>
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={detail.page <= 1 || tableLoading}
                      onClick={() => {
                        setHighlightedTxId(null);
                        void loadDetail(detail.import_record.id, detail.page - 1, filters);
                      }}
                    >
                      Previous
                    </Button>
                    <form onSubmit={jumpToPage} className="flex items-center gap-1.5">
                      <label htmlFor="ledger-page-jump" className="sr-only">Jump to page</label>
                      <input
                        id="ledger-page-jump"
                        type="number"
                        min={1}
                        max={totalPages}
                        value={pageInput}
                        onChange={(event) => setPageInput(event.target.value)}
                        className="w-16 rounded-md border border-stone-300 bg-white px-2 py-1 text-center text-xs tabular-nums dark:border-stone-700 dark:bg-gray-900"
                      />
                      <Button type="submit" variant="outline" size="sm" disabled={tableLoading}>Go</Button>
                    </form>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={detail.page >= totalPages || tableLoading}
                      onClick={() => {
                        setHighlightedTxId(null);
                        void loadDetail(detail.import_record.id, detail.page + 1, filters);
                      }}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              </div>

              <div id="panel-trends" aria-labelledby="tab-trends" className={activeTab === "trends" ? "block" : "hidden"} role="tabpanel">
                <TrendsPanel
                  yearlyTrends={detail.yearly_trends ?? []}
                  monthlyTrends={detail.monthly_trends ?? []}
                  categoryBreakdown={detail.category_breakdown ?? []}
                  dateOutlierYears={detail.date_outlier_years ?? []}
                  dateOutlierCount={detail.date_outlier_count ?? 0}
                  scope={activeScope}
                  formatMoney={money}
                  onCategoryClick={handleCategoryClick}
                />
              </div>

              {detail.dataset_version_id && (
                <>
                  <div id="panel-insights" aria-labelledby="tab-insights" className={activeTab === "insights" ? "block" : "hidden"} role="tabpanel">
                    <InsightsPanel
                      key={`insights:${detail.dataset_version_id}`}
                      versionId={detail.dataset_version_id}
                      scope={activeScope}
                      formatMoney={money}
                      onEvidenceClick={handleJumpToTransaction}
                      onFindingsCountChange={setInsightsCount}
                    />
                  </div>
                  <div id="panel-chat" aria-labelledby="tab-chat" className={activeTab === "chat" ? "block" : "hidden"} role="tabpanel">
                    {(activeTab === "chat" || chatOpenedVersionId === detail.dataset_version_id) && (
                      <AiAssistant
                        key={`chat:${detail.dataset_version_id}`}
                        versionId={detail.dataset_version_id}
                        onEvidenceClick={handleJumpToTransaction}
                      />
                    )}
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
