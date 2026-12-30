"use client";

import { ChevronDown } from "lucide-react";
import type { CashFlowScope, ImportDetail } from "@/lib/api/client";
import { exclusionLabel, money, netCashFlow } from "./format";

type KpiStripProps = {
  detail: ImportDetail;
  activeScope: CashFlowScope;
  kpiIncome: string;
  kpiExpense: string;
  kpiRowCount: number;
  onScopeChange: (scope: CashFlowScope | undefined) => void;
};

export function KpiStrip({
  detail,
  activeScope,
  kpiIncome,
  kpiExpense,
  kpiRowCount,
  onScopeChange,
}: KpiStripProps) {
  const hasScopeSplit = Boolean(detail.operating_totals && detail.non_operating_totals);
  const excludedCount = detail.import_record.source_row_count - detail.import_record.transaction_count;

  return (
    <>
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
                onClick={() => onScopeChange(option.value === "all" ? undefined : option.value)}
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

      {detail.import_record.status === "committed" && excludedCount > 0 && (
        <details className="group/excl rounded-xl border border-amber-200 bg-amber-50/80 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-4 py-2.5 font-medium">
            <span>
              {excludedCount.toLocaleString("en-IN")} source rows excluded from totals — view breakdown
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
    </>
  );
}
