"use client";

import { useMemo, useState } from "react";
import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { CashFlowScope, CategorySummaryItem, PeriodTrendItem } from "@/lib/api/client";

type Granularity = "year" | "month";

type ChartRow = {
  period: string;
  incomePaise: bigint;
  expensePaise: bigint;
  netPaise: bigint;
  income: string;
  expense: string;
  net: string;
  transactionCount: number | null;
};

type CategoryRow = {
  category: string;
  direction: "income" | "expense";
  paise: bigint;
  amount: string;
  count: number;
  sharePct: number;
};

const ZERO = BigInt(0);
const HUNDRED = BigInt(100);
const THOUSAND = BigInt(1_000);
const LAKH = BigInt(100_000);
const CRORE = BigInt(10_000_000);

function toPaise(value: string): bigint {
  const match = /^(-)?(\d+)(?:\.(\d{1,2}))?$/.exec(value.trim());
  if (!match) return ZERO;
  const sign = match[1] ? BigInt(-1) : BigInt(1);
  const rupees = BigInt(match[2]);
  const paise = BigInt((match[3] ?? "").padEnd(2, "0"));
  return sign * (rupees * HUNDRED + paise);
}

function paiseToString(paise: bigint): string {
  const negative = paise < ZERO;
  const abs = negative ? -paise : paise;
  const whole = abs / HUNDRED;
  const frac = (abs % HUNDRED).toString().padStart(2, "0");
  return `${negative ? "-" : ""}${whole.toString()}.${frac}`;
}

function safeCsvCell(value: string | number): string {
  const raw = String(value);
  const escaped = raw && /^[=+\-@\t\r]/.test(raw) ? `'${raw}` : raw;
  return /[",\n\r]/.test(escaped) ? `"${escaped.replaceAll('"', '""')}"` : escaped;
}

function compactInrAxis(paise: bigint): string {
  const rupees = paise / HUNDRED;
  if (rupees === ZERO) return "₹0";
  if (rupees >= CRORE) {
    const tenths = (rupees * BigInt(10)) / CRORE;
    const whole = tenths / BigInt(10);
    const rem = tenths % BigInt(10);
    return rem === ZERO ? `₹${whole.toString()}Cr` : `₹${whole.toString()}.${rem.toString()}Cr`;
  }
  if (rupees >= LAKH) {
    const tenths = (rupees * BigInt(10)) / LAKH;
    const whole = tenths / BigInt(10);
    const rem = tenths % BigInt(10);
    return rem === ZERO ? `₹${whole.toString()}L` : `₹${whole.toString()}.${rem.toString()}L`;
  }
  if (rupees >= THOUSAND) {
    return `₹${(rupees / THOUSAND).toString()}k`;
  }
  return `₹${rupees.toString()}`;
}

function scopeLabel(scope: CashFlowScope): string {
  if (scope === "operating") return "Operating only";
  if (scope === "non_operating") return "Non-operating";
  return "All entries";
}

function projectRow(item: PeriodTrendItem, scope: CashFlowScope): ChartRow | null {
  const totalInc = toPaise(item.income);
  const totalExp = toPaise(item.expense);
  const opInc = toPaise(item.operating_income);
  const opExp = toPaise(item.operating_expense);

  let incPaise = totalInc;
  let expPaise = totalExp;
  let txCount: number | null = item.transaction_count;

  if (scope === "operating") {
    incPaise = opInc;
    expPaise = opExp;
    txCount = null;
  } else if (scope === "non_operating") {
    incPaise = totalInc - opInc;
    expPaise = totalExp - opExp;
    txCount = null;
  }

  if (scope !== "all" && incPaise === ZERO && expPaise === ZERO) {
    return null;
  }

  const netPaise = incPaise - expPaise;
  return {
    period: item.period,
    incomePaise: incPaise,
    expensePaise: expPaise,
    netPaise,
    income: paiseToString(incPaise),
    expense: paiseToString(expPaise),
    net: paiseToString(netPaise),
    transactionCount: txCount,
  };
}

function projectCategories(
  items: CategorySummaryItem[],
  direction: "income" | "expense",
  scope: CashFlowScope,
): CategoryRow[] {
  const filtered = items
    .filter((item) => item.direction === direction)
    .map((item) => {
      const totalPaise = toPaise(item.total);
      const opPaise = toPaise(item.operating_total);
      const paise = scope === "operating"
        ? opPaise
        : scope === "non_operating"
          ? totalPaise - opPaise
          : totalPaise;
      const count = scope === "operating"
        ? item.operating_count
        : scope === "non_operating"
          ? item.transaction_count - item.operating_count
          : item.transaction_count;
      return { category: item.category, direction, paise, amount: paiseToString(paise), count };
    })
    .filter((item) => item.paise > ZERO || item.count > 0)
    .sort((a, b) => (b.paise > a.paise ? 1 : b.paise < a.paise ? -1 : a.category.localeCompare(b.category)));

  const grandTotal = filtered.reduce((sum, row) => sum + row.paise, ZERO);
  return filtered.map((row) => ({
    ...row,
    sharePct: grandTotal > ZERO ? Number((row.paise * BigInt(1000)) / grandTotal) / 10 : 0,
  }));
}

export function TrendsPanel({
  yearlyTrends,
  monthlyTrends,
  categoryBreakdown,
  dateOutlierYears,
  dateOutlierCount,
  scope,
  formatMoney,
  onCategoryClick,
}: {
  yearlyTrends: PeriodTrendItem[];
  monthlyTrends: PeriodTrendItem[];
  categoryBreakdown: CategorySummaryItem[];
  dateOutlierYears: number[];
  dateOutlierCount: number;
  scope: CashFlowScope;
  formatMoney: (value: string) => string;
  onCategoryClick: (category: string, direction: "income" | "expense") => void;
}) {
  const [granularity, setGranularity] = useState<Granularity>("year");
  const [hideOutliers, setHideOutliers] = useState(false);

  const outlierYearSet = useMemo(() => new Set(dateOutlierYears), [dateOutlierYears]);

  const rows = useMemo(() => {
    const source = granularity === "year" ? yearlyTrends : monthlyTrends;
    return source
      .filter((item) => {
        if (!hideOutliers || outlierYearSet.size === 0) return true;
        const year = Number.parseInt(item.period.slice(0, 4), 10);
        return !outlierYearSet.has(year);
      })
      .map((item) => projectRow(item, scope))
      .filter((item): item is ChartRow => item !== null);
  }, [granularity, yearlyTrends, monthlyTrends, scope, hideOutliers, outlierYearSet]);

  const incomeCategories = useMemo(
    () => projectCategories(categoryBreakdown, "income", scope),
    [categoryBreakdown, scope],
  );
  const expenseCategories = useMemo(
    () => projectCategories(categoryBreakdown, "expense", scope),
    [categoryBreakdown, scope],
  );

  const maxPaise = useMemo(() => {
    let highest = HUNDRED;
    for (const row of rows) {
      if (row.incomePaise > highest) highest = row.incomePaise;
      if (row.expensePaise > highest) highest = row.expensePaise;
    }
    return highest;
  }, [rows]);

  const chartHeight = 260;
  const padLeft = 64;
  const padRight = 20;
  const padTop = 20;
  const padBottom = 52;
  const plotHeight = chartHeight - padTop - padBottom;
  const groupWidth = granularity === "year" ? 84 : 42;
  const barWidth = granularity === "year" ? 24 : 13;
  const barGap = 4;
  const chartWidth = Math.max(640, padLeft + padRight + rows.length * groupWidth);
  const innerPlotWidth = chartWidth - padLeft - padRight;
  const stepWidth = rows.length > 0 ? innerPlotWidth / rows.length : innerPlotWidth;

  const ticks = [BigInt(0), BigInt(25), BigInt(50), BigInt(75), BigInt(100)].map((pct) => {
    const val = (maxPaise * pct) / HUNDRED;
    const y = padTop + plotHeight - Number((pct * BigInt(plotHeight)) / HUNDRED);
    return { val, y, pct };
  });

  function barGeometry(paise: bigint): { y: number; height: number } {
    if (paise <= ZERO || maxPaise <= ZERO) return { y: padTop + plotHeight, height: 0 };
    const scaled = Number((paise * BigInt(plotHeight)) / maxPaise);
    const height = Math.max(2, Math.min(plotHeight, scaled));
    return { y: padTop + plotHeight - height, height };
  }

  function exportTrendsCsv() {
    const headers = scope === "all"
      ? ["period", "income", "expense", "net_cash_flow", "rows"]
      : ["period", "income", "expense", "net_cash_flow"];
    const lines = [headers.join(",")];
    for (const row of rows) {
      const fields = [safeCsvCell(row.period), row.income, row.expense, row.net];
      if (scope === "all") fields.push(String(row.transactionCount ?? 0));
      lines.push(fields.join(","));
    }
    const blob = new Blob([`${lines.join("\n")}\n`], { type: "text/csv;charset=utf-8" });
    const objectUrl = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = `trends-${granularity}-${scope}.csv`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(objectUrl);
  }

  function renderCategoryCard(title: string, items: CategoryRow[], tone: "income" | "expense") {
    const barClass = tone === "income"
      ? "bg-emerald-600 dark:bg-emerald-400"
      : "bg-rose-600 dark:bg-rose-400";
    const textClass = tone === "income"
      ? "text-emerald-800 dark:text-emerald-300"
      : "text-rose-800 dark:text-rose-300";
    return (
      <div className="min-w-0 rounded-xl border border-stone-200 bg-white p-4 dark:border-stone-800 dark:bg-gray-900">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">{title}</h3>
          <span className="text-[11px] text-stone-500 dark:text-stone-400">
            Click a category to filter ledger
          </span>
        </div>
        {items.length === 0 ? (
          <p className="py-4 text-center text-xs text-stone-500 dark:text-stone-400">
            No categories in this scope.
          </p>
        ) : (
          <ul className="space-y-2.5">
            {items.slice(0, 12).map((row) => (
              <li key={`${row.direction}:${row.category}`}>
                <button
                  type="button"
                  onClick={() => onCategoryClick(row.category, row.direction)}
                  className="group w-full rounded-lg p-1.5 text-left transition-colors hover:bg-stone-50 dark:hover:bg-stone-800/60"
                >
                  <div className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="truncate font-medium group-hover:text-amber-800 dark:group-hover:text-amber-300">
                      {row.category}
                      <span className="ml-1.5 font-normal tabular-nums text-stone-500 dark:text-stone-400">
                        ({row.count.toLocaleString("en-IN")})
                      </span>
                    </span>
                    <span className={`shrink-0 whitespace-nowrap font-medium tabular-nums ${textClass}`}>
                      {formatMoney(row.amount)}
                      <span className="ml-1.5 text-[11px] font-normal text-stone-500 dark:text-stone-400">
                        {row.sharePct.toFixed(1)}%
                      </span>
                    </span>
                  </div>
                  <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-stone-100 dark:bg-stone-800">
                    <div
                      className={`h-full rounded-full ${barClass}`}
                      style={{ width: `${Math.max(1.5, Math.min(100, row.sharePct))}%` }}
                    />
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }

  return (
    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-stone-200 bg-white p-4 dark:border-stone-800 dark:bg-gray-900">
        <div>
          <h2 className="text-base font-semibold">Cash-flow trends</h2>
          <p className="mt-0.5 text-xs text-stone-600 dark:text-stone-400">
            Scope: <strong>{scopeLabel(scope)}</strong>
            {granularity === "month" ? " · Most recent 36 populated months" : " · All populated calendar years"}
            {" · Cash flow is not profit"}
            {hideOutliers && dateOutlierYears.length > 0
              ? ` · Hiding outlier ${dateOutlierYears.length === 1 ? "year" : "years"}: ${dateOutlierYears.join(", ")} (raw rows unchanged)`
              : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {dateOutlierCount > 0 && (
            <button
              type="button"
              aria-pressed={hideOutliers}
              onClick={() => setHideOutliers((current) => !current)}
              className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                hideOutliers
                  ? "border-amber-400 bg-amber-50 text-amber-950 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
                  : "border-stone-200 bg-white text-stone-700 hover:border-amber-300 dark:border-stone-700 dark:bg-gray-900 dark:text-stone-300"
              }`}
              title={`Years ≥ 5 years from median year: ${dateOutlierYears.join(", ")}`}
            >
              {hideOutliers ? "Showing clean span" : "Hide date outliers"} ({dateOutlierCount})
            </button>
          )}
          <div
            role="group"
            aria-label="Trend granularity"
            className="inline-flex rounded-lg border border-stone-200 bg-stone-50 p-0.5 dark:border-stone-700 dark:bg-stone-900"
          >
            <button
              type="button"
              onClick={() => setGranularity("year")}
              className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                granularity === "year"
                  ? "bg-white text-stone-900 shadow-sm dark:bg-gray-800 dark:text-stone-100"
                  : "text-stone-600 hover:text-stone-900 dark:text-stone-400 dark:hover:text-stone-100"
              }`}
            >
              Yearly
            </button>
            <button
              type="button"
              onClick={() => setGranularity("month")}
              className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                granularity === "month"
                  ? "bg-white text-stone-900 shadow-sm dark:bg-gray-800 dark:text-stone-100"
                  : "text-stone-600 hover:text-stone-900 dark:text-stone-400 dark:hover:text-stone-100"
              }`}
            >
              Monthly
            </button>
          </div>
          {rows.length > 0 && (
            <Button type="button" variant="outline" size="sm" className="gap-1.5" onClick={exportTrendsCsv}>
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </Button>
          )}
        </div>
      </div>

      {rows.length === 0 ? (
        <div className="rounded-xl border border-stone-200 bg-white p-8 text-center text-sm text-stone-600 dark:border-stone-800 dark:bg-gray-900 dark:text-stone-400">
          No trend entries match the selected scope.
        </div>
      ) : (
        <>
          <div className="rounded-xl border border-stone-200 bg-white p-4 dark:border-stone-800 dark:bg-gray-900">
            <div className="mb-3 flex flex-wrap items-center gap-4 text-xs text-stone-600 dark:text-stone-400">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm bg-emerald-600 dark:bg-emerald-400" />
                Income
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm bg-rose-600 dark:bg-rose-400" />
                Expense
              </span>
              <span className="text-[11px] text-stone-500 dark:text-stone-400">
                Hover bars for exact ₹ totals
              </span>
            </div>

            <div className="w-full max-w-full overflow-x-auto">
              <svg
                role="img"
                aria-label={`${granularity === "year" ? "Yearly" : "Monthly"} income and expense bar chart for ${scopeLabel(scope)}`}
                viewBox={`0 0 ${chartWidth} ${chartHeight}`}
                className="block h-[260px] w-full"
                style={{ minWidth: `${chartWidth}px` }}
              >
                {ticks.map((tick) => (
                  <g key={tick.pct.toString()}>
                    <line
                      x1={padLeft}
                      x2={chartWidth - padRight}
                      y1={tick.y}
                      y2={tick.y}
                      className="stroke-stone-200 dark:stroke-stone-800"
                      strokeDasharray={tick.pct === ZERO ? undefined : "3 3"}
                    />
                    <text
                      x={padLeft - 8}
                      y={tick.y + 4}
                      textAnchor="end"
                      className="fill-stone-500 text-[10px] tabular-nums dark:fill-stone-400"
                    >
                      {compactInrAxis(tick.val)}
                    </text>
                  </g>
                ))}

                {rows.map((row, idx) => {
                  const center = padLeft + idx * stepWidth + stepWidth / 2;
                  const incBar = barGeometry(row.incomePaise);
                  const expBar = barGeometry(row.expensePaise);
                  const incX = center - barWidth - barGap / 2;
                  const expX = center + barGap / 2;
                  const label = granularity === "month" && rows.length > 12 ? row.period.slice(2) : row.period;
                  const rotate = granularity === "month" && rows.length > 10;
                  return (
                    <g key={row.period}>
                      <title>
                        {`${row.period} — Income: ${formatMoney(row.income)}, Expense: ${formatMoney(row.expense)}, Net: ${formatMoney(row.net)}`}
                      </title>
                      <rect
                        x={incX}
                        y={incBar.y}
                        width={barWidth}
                        height={incBar.height}
                        rx={3}
                        className="fill-emerald-600 dark:fill-emerald-400"
                      />
                      <rect
                        x={expX}
                        y={expBar.y}
                        width={barWidth}
                        height={expBar.height}
                        rx={3}
                        className="fill-rose-600 dark:fill-rose-400"
                      />
                      <text
                        x={center}
                        y={padTop + plotHeight + (rotate ? 16 : 18)}
                        textAnchor={rotate ? "end" : "middle"}
                        transform={rotate ? `rotate(-35 ${center} ${padTop + plotHeight + 16})` : undefined}
                        className="fill-stone-600 text-[10px] tabular-nums dark:fill-stone-400"
                      >
                        {label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          </div>

          <div className="overflow-hidden rounded-xl border border-stone-200 bg-white dark:border-stone-800 dark:bg-gray-900">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-left text-sm">
                <thead className="border-b border-stone-200 bg-stone-50 text-xs uppercase tracking-wide text-stone-600 dark:border-stone-800 dark:bg-stone-900 dark:text-stone-400">
                  <tr>
                    <th className="px-3 py-2.5 font-medium">Period</th>
                    <th className="px-3 py-2.5 text-right font-medium">Income</th>
                    <th className="px-3 py-2.5 text-right font-medium">Expense</th>
                    <th className="px-3 py-2.5 text-right font-medium">Net cash flow</th>
                    {scope === "all" && <th className="px-3 py-2.5 text-right font-medium">Rows</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100 dark:divide-stone-800">
                  {rows.map((row) => (
                    <tr key={row.period} className="hover:bg-stone-50 dark:hover:bg-stone-900/50">
                      <td className="whitespace-nowrap px-3 py-2 font-medium tabular-nums">{row.period}</td>
                      <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-emerald-800 dark:text-emerald-300">
                        {formatMoney(row.income)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-rose-800 dark:text-rose-300">
                        {formatMoney(row.expense)}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-right font-medium tabular-nums">
                        {formatMoney(row.net)}
                      </td>
                      {scope === "all" && (
                        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-stone-500 dark:text-stone-400">
                          {row.transactionCount?.toLocaleString("en-IN") ?? "—"}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {(incomeCategories.length > 0 || expenseCategories.length > 0) && (
        <div className="grid gap-4 lg:grid-cols-2">
          {renderCategoryCard(`Income categories · ${scopeLabel(scope)}`, incomeCategories, "income")}
          {renderCategoryCard(`Expense categories · ${scopeLabel(scope)}`, expenseCategories, "expense")}
        </div>
      )}
    </div>
  );
}
