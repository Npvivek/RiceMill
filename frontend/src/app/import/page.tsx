"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { BarChart3, LoaderCircle, MessageCircle, RefreshCw, Sparkles, Table2, Upload, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { InsightsPanel } from "./insights-panel";
import { AiAssistant } from "./ai-assistant";
import { TrendsPanel } from "./trends-panel";
import { errorMessage, money } from "./components/format";
import { ImportPicker } from "./components/import-picker";
import { KpiStrip } from "./components/kpi-strip";
import { LedgerTable } from "./components/ledger-table";
import { UploadCard, type UploadPhase } from "./components/upload-card";
import {
  downloadV2ImportCsv, getV2Import, listV2Imports, reparseV2Import, uploadV2Import,
  type CashFlowScope, type ImportDetail, type ImportPage, type LedgerFilters,
} from "@/lib/api/client";

type Tab = "ledger" | "trends" | "insights" | "chat";

const MAX_FILE_BYTES = 10_485_760;
const PAGE_SIZE = 50;

export default function ImportPage() {
  const [file, setFile] = useState<File | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [phase, setPhase] = useState<UploadPhase>("idle");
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
      const record = await getV2Import(importId, page, PAGE_SIZE, options?.focusTransactionId, nextFilters, replaceAll);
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
          document.getElementById(`transaction-${targetId}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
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
      const { result, duplicate } = await uploadV2Import(file, (percent) => setProgress(percent), () => setPhase("parsing"));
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
      await Promise.all([loadList(), loadDetail(result.id, 1, reset, { replaceAll: true })]);
    } catch (error) {
      setPhase("error");
      setUploadMessage(errorMessage(error));
      await loadList();
    } finally {
      if (coldTimer.current) clearTimeout(coldTimer.current);
      coldTimer.current = null;
    }
  }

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
      await Promise.all([loadList(list?.page ?? 1), loadDetail(updated.id, 1, reset, { replaceAll: true })]);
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

  const busy = phase === "uploading" || phase === "parsing" || phase === "backend-cold";
  const activeScope: CashFlowScope = filters.scope ?? "all";
  const hasActiveFilters = Boolean(
    filters.q || filters.direction || filters.sheet || filters.category
    || (filters.sort && filters.sort !== "date_desc") || activeScope !== "all",
  );
  const categoryOptions = Array.from(new Set((detail?.category_breakdown ?? []).map((item) => item.category)))
    .sort((a, b) => a.localeCompare(b));
  const matchingTotal = detail ? (detail.filtered_total ?? detail.total) : 0;
  const totalPages = Math.max(1, Math.ceil(matchingTotal / PAGE_SIZE));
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

  function goToPage(page: number) {
    if (!detail) return;
    setHighlightedTxId(null);
    void loadDetail(detail.import_record.id, page, filters);
  }

  function jumpToPage(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const requested = Number.parseInt(pageInput, 10);
    if (!Number.isFinite(requested)) return;
    goToPage(Math.min(totalPages, Math.max(1, requested)));
  }

  const tabClass = (tab: Tab) => `inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
    activeTab === tab
      ? "bg-amber-100 text-amber-950 dark:bg-amber-900/40 dark:text-amber-200"
      : "text-stone-600 hover:bg-stone-100 dark:text-stone-400 dark:hover:bg-stone-900"
  }`;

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
          <Button type="button" variant={uploadOpen ? "outline" : "default"} className="gap-2" onClick={() => setUploadOpen((open) => !open)}>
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
        <UploadCard
          file={file}
          phase={phase}
          progress={progress}
          busy={busy}
          onFileChange={(next) => {
            setFile(next);
            setPhase("idle");
            setUploadMessage("");
          }}
          onSubmit={(event) => void submit(event)}
        />
      )}

      <ImportPicker
        list={list}
        listLoading={listLoading}
        listError={listError}
        activeImportId={detail?.import_record.id}
        onSelect={selectImport}
        onPageChange={(page) => void loadList(page)}
      />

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
          <KpiStrip
            detail={detail}
            activeScope={activeScope}
            kpiIncome={kpiIncome}
            kpiExpense={kpiExpense}
            kpiRowCount={kpiRowCount}
            onScopeChange={(scope) => updateFilter({ scope })}
          />

          {detail.import_record.status === "committed" && (
            <div className="space-y-4">
              <div role="tablist" aria-label="Workbook views" className="flex flex-wrap gap-2 border-b border-stone-200 pb-2 dark:border-stone-800">
                <button id="tab-ledger" type="button" role="tab" aria-selected={activeTab === "ledger"} aria-controls="panel-ledger" onClick={() => setActiveTab("ledger")} className={tabClass("ledger")}>
                  <Table2 className="h-4 w-4" />
                  Ledger
                  <span className="rounded-full bg-white/80 px-2 py-0.5 text-xs tabular-nums text-stone-700 dark:bg-gray-900 dark:text-stone-300">
                    {kpiRowCount.toLocaleString("en-IN")}
                  </span>
                </button>
                <button id="tab-trends" type="button" role="tab" aria-selected={activeTab === "trends"} aria-controls="panel-trends" onClick={() => setActiveTab("trends")} className={tabClass("trends")}>
                  <BarChart3 className="h-4 w-4" />
                  Trends
                </button>
                {detail.dataset_version_id && (
                  <>
                    <button id="tab-insights" type="button" role="tab" aria-selected={activeTab === "insights"} aria-controls="panel-insights" onClick={() => setActiveTab("insights")} className={tabClass("insights")}>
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
                      className={tabClass("chat")}
                    >
                      <MessageCircle className="h-4 w-4" />
                      Ask AI
                    </button>
                  </>
                )}
              </div>

              <div id="panel-ledger" aria-labelledby="tab-ledger" className={activeTab === "ledger" ? "space-y-3" : "hidden"} role="tabpanel">
                <LedgerTable
                  detail={detail}
                  searchInput={searchInput}
                  filters={filters}
                  activeScope={activeScope}
                  categoryOptions={categoryOptions}
                  hasActiveFilters={hasActiveFilters}
                  tableLoading={tableLoading}
                  detailError={detailError}
                  exportingCsv={exportingCsv}
                  highlightedTxId={highlightedTxId}
                  matchingTotal={matchingTotal}
                  totalPages={totalPages}
                  pageInput={pageInput}
                  onSearchChange={setSearchInput}
                  onUpdateFilter={updateFilter}
                  onClearFilters={clearFilters}
                  onExportCsv={() => void handleExportLedgerCsv()}
                  onPageInputChange={setPageInput}
                  onJumpToPage={jumpToPage}
                  onGoToPage={goToPage}
                />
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
