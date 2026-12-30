"use client";

import { Download, LoaderCircle, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { CashFlowScope, ImportDetail, LedgerFilters, LedgerSort } from "@/lib/api/client";
import { money } from "./format";

type LedgerTableProps = {
  detail: ImportDetail;
  searchInput: string;
  filters: LedgerFilters;
  activeScope: CashFlowScope;
  categoryOptions: string[];
  hasActiveFilters: boolean;
  tableLoading: boolean;
  detailError: string;
  exportingCsv: boolean;
  highlightedTxId: string | null;
  matchingTotal: number;
  totalPages: number;
  pageInput: string;
  onSearchChange: (value: string) => void;
  onUpdateFilter: (patch: Partial<LedgerFilters>) => void;
  onClearFilters: () => void;
  onExportCsv: () => void;
  onPageInputChange: (value: string) => void;
  onJumpToPage: (event: React.FormEvent<HTMLFormElement>) => void;
  onGoToPage: (page: number) => void;
};

export function LedgerTable({
  detail,
  searchInput,
  filters,
  activeScope,
  categoryOptions,
  hasActiveFilters,
  tableLoading,
  detailError,
  exportingCsv,
  highlightedTxId,
  matchingTotal,
  totalPages,
  pageInput,
  onSearchChange,
  onUpdateFilter,
  onClearFilters,
  onExportCsv,
  onPageInputChange,
  onJumpToPage,
  onGoToPage,
}: LedgerTableProps) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-stone-200 bg-white p-3 dark:border-stone-800 dark:bg-gray-900">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-stone-400" />
          <input
            type="search"
            value={searchInput}
            onChange={(event) => onSearchChange(event.target.value)}
            placeholder="Search descriptions (e.g. bran, diesel)…"
            aria-label="Search transaction descriptions"
            className="w-full rounded-lg border border-stone-300 bg-white py-2 pl-8 pr-3 text-sm dark:border-stone-700 dark:bg-gray-950"
          />
        </div>
        <select
          aria-label="Filter by sheet"
          value={filters.sheet ?? ""}
          onChange={(event) => onUpdateFilter({ sheet: event.target.value || undefined })}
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
          onChange={(event) => onUpdateFilter({ direction: (event.target.value || undefined) as LedgerFilters["direction"] })}
          className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm dark:border-stone-700 dark:bg-gray-950"
        >
          <option value="">All types</option>
          <option value="income">Income</option>
          <option value="expense">Expense</option>
        </select>
        <select
          aria-label="Filter by category"
          value={filters.category ?? ""}
          onChange={(event) => onUpdateFilter({ category: event.target.value || undefined })}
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
            onUpdateFilter({ scope: next === "all" ? undefined : next });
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
          onChange={(event) => onUpdateFilter({ sort: event.target.value as LedgerSort })}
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
          onClick={onExportCsv}
          className="gap-1.5"
        >
          {exportingCsv ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
          Export CSV
        </Button>
        {hasActiveFilters && (
          <Button type="button" variant="ghost" size="sm" onClick={onClearFilters}>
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
            onClick={() => onGoToPage(detail.page - 1)}
          >
            Previous
          </Button>
          <form onSubmit={onJumpToPage} className="flex items-center gap-1.5">
            <label htmlFor="ledger-page-jump" className="sr-only">Jump to page</label>
            <input
              id="ledger-page-jump"
              type="number"
              min={1}
              max={totalPages}
              value={pageInput}
              onChange={(event) => onPageInputChange(event.target.value)}
              className="w-16 rounded-md border border-stone-300 bg-white px-2 py-1 text-center text-xs tabular-nums dark:border-stone-700 dark:bg-gray-900"
            />
            <Button type="submit" variant="outline" size="sm" disabled={tableLoading}>Go</Button>
          </form>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={detail.page >= totalPages || tableLoading}
            onClick={() => onGoToPage(detail.page + 1)}
          >
            Next
          </Button>
        </div>
      </div>
    </>
  );
}
