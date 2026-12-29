"use client";

import { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, ChevronDown, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  cancelV2AnalysisRun, createV2AnalysisRun, getV2AnalysisRun, listV2AnalysisRuns,
  type AnalysisRun, type CashFlowScope, type FindingEvidence,
} from "@/lib/api/client";

type Props = {
  versionId: string;
  scope: CashFlowScope;
  formatMoney: (value: string) => string;
  onEvidenceClick: (transactionId: string) => Promise<void>;
  onFindingsCountChange?: (count: number | null) => void;
};

type Finding = AnalysisRun["findings"][number];

type GroupedFinding = {
  key: string;
  title: string;
  type: string;
  severity: string;
  explanation: string;
  limitations: string;
  suggestedCheck: string | null;
  metricSummaries: string[];
  evidence: FindingEvidence[];
  fallbackIds: string[];
};

const terminal = new Set(["completed", "partial", "failed", "cancelled"]);

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Insights are unavailable. Please retry.";
}

function metricEvidence(run: AnalysisRun, id: string, formatMoney: (value: string) => string): string {
  const call = run.tool_calls.find((item) => item.id === id);
  if (!call) return "Calculation unavailable";
  const result = call.result;
  if (call.tool_name === "summarize_cash_flow" && typeof result.net_cash_flow === "string") {
    return `Income ${formatMoney(String(result.income))} · Expense ${formatMoney(String(result.expense))} · Net ${formatMoney(String(result.net_cash_flow))}`;
  }
  if (call.tool_name === "get_data_quality") {
    return `${result.transaction_count} transactions · ${result.excluded_count} excluded rows`;
  }
  if (Array.isArray(result.candidates)) return `${result.candidates.length} review candidates detected`;
  return call.tool_name.replaceAll("_", " ");
}

function groupFindings(run: AnalysisRun, formatMoney: (value: string) => string): GroupedFinding[] {
  const groups = new Map<string, GroupedFinding>();
  const seenEvidence = new Map<string, Set<string>>();
  for (const finding of run.findings as Finding[]) {
    const key = `${finding.type}:${finding.title}`;
    let group = groups.get(key);
    if (!group) {
      group = {
        key,
        title: finding.title,
        type: finding.type,
        severity: finding.severity,
        explanation: finding.explanation,
        limitations: finding.limitations,
        suggestedCheck: finding.suggested_check ?? null,
        metricSummaries: [],
        evidence: [],
        fallbackIds: [],
      };
      groups.set(key, group);
      seenEvidence.set(key, new Set());
    }
    const seen = seenEvidence.get(key)!;
    for (const metricId of finding.metric_refs) {
      const label = metricEvidence(run, metricId, formatMoney);
      if (!group.metricSummaries.includes(label)) group.metricSummaries.push(label);
    }
    const inlineRows = finding.evidence ?? [];
    if (inlineRows.length > 0) {
      for (const row of inlineRows) {
        if (!seen.has(row.id)) {
          seen.add(row.id);
          group.evidence.push(row);
        }
      }
    } else {
      for (const refId of finding.source_refs) {
        if (!seen.has(refId)) {
          seen.add(refId);
          group.fallbackIds.push(refId);
        }
      }
    }
  }
  return Array.from(groups.values());
}

export function InsightsPanel({ versionId, scope, formatMoney, onEvidenceClick, onFindingsCountChange }: Props) {
  const [run, setRun] = useState<AnalysisRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    let alive = true;
    void listV2AnalysisRuns(versionId).then((page) => {
      if (!alive) return;
      const latest = page.items[0] ?? null;
      setRun(latest);
      onFindingsCountChange?.(
        latest && (latest.status === "completed" || latest.status === "partial")
          ? latest.findings.length
          : null,
      );
    }).catch((cause: unknown) => {
      if (alive) setError(errorText(cause));
    }).finally(() => {
      if (alive) setLoading(false);
    });
    return () => { alive = false; };
  }, [versionId, onFindingsCountChange]);

  const runId = run?.id;
  const runStatus = run?.status;
  useEffect(() => {
    if (!runId || !runStatus || terminal.has(runStatus)) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    let delay = 1500;
    const poll = async () => {
      try {
        const latest = await getV2AnalysisRun(runId);
        if (!alive) return;
        setRun(latest);
        setError("");
        if (latest.status === "completed" || latest.status === "partial") {
          onFindingsCountChange?.(latest.findings.length);
        }
        if (!terminal.has(latest.status)) {
          delay = Math.min(delay * 1.5, 10_000);
          timer = setTimeout(() => void poll(), delay);
        }
      } catch (cause) {
        if (!alive) return;
        setError(errorText(cause));
        delay = Math.min(delay * 2, 15_000);
        timer = setTimeout(() => void poll(), delay);
      }
    };
    timer = setTimeout(() => void poll(), delay);
    return () => { alive = false; clearTimeout(timer); };
  }, [runId, runStatus, onFindingsCountChange]);

  async function generate() {
    setBusy(true);
    setError("");
    setSlow(false);
    const timer = setTimeout(() => setSlow(true), 8_000);
    try {
      const created = await createV2AnalysisRun(versionId);
      setRun(created);
      if (created.status === "completed" || created.status === "partial") {
        onFindingsCountChange?.(created.findings.length);
      }
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      clearTimeout(timer);
      setBusy(false);
      setSlow(false);
    }
  }

  async function cancel() {
    if (!run) return;
    setBusy(true);
    setError("");
    try {
      setRun(await cancelV2AnalysisRun(run.id));
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusy(false);
    }
  }

  const grouped = useMemo(
    () => (run ? groupFindings(run, formatMoney) : []),
    [run, formatMoney],
  );

  const visibleGroups = useMemo(() => {
    if (scope === "all") return grouped;
    return grouped
      .map((group) => {
        if (group.type === "observation") return group;
        const matchingEvidence = group.evidence.filter(
          (row) => (row.cash_flow_scope ?? "operating") === scope,
        );
        if (group.evidence.length > 0 && matchingEvidence.length === 0) return null;
        return { ...group, evidence: matchingEvidence };
      })
      .filter((group): group is GroupedFinding => group !== null);
  }, [grouped, scope]);

  const expired = run?.status === "running" && run.active_lease_until
    && new Date(run.active_lease_until).getTime() < Date.now();
  const retry = !run || ((run.status === "failed" || run.status === "partial" || expired)
    && run.attempt_count < 3);

  return (
    <section className="space-y-4" aria-label="Insights">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold">Deterministic checks</h3>
          <p className="text-sm text-stone-600 dark:text-stone-400">
            Exact rule-based findings grouped by type. Expand any group to inspect linked rows without reloading.
          </p>
        </div>
        <div className="flex gap-2">
          {!loading && retry && (
            <Button type="button" disabled={busy} onClick={() => void generate()}>
              {busy ? "Starting…" : run ? "Retry insights" : "Generate insights"}
            </Button>
          )}
          {run && (run.status === "queued" || run.status === "running") && (
            <Button type="button" variant="outline" disabled={busy} onClick={() => void cancel()}>
              Cancel
            </Button>
          )}
        </div>
      </div>

      {loading && (
        <p role="status" className="flex items-center gap-2 text-sm text-stone-600 dark:text-stone-400">
          <LoaderCircle className="h-4 w-4 animate-spin" /> Loading insights…
        </p>
      )}
      {slow && <p role="status" className="text-sm">The backend is taking longer than usual to respond…</p>}
      {error && <p role="alert" className="text-sm text-rose-700 dark:text-rose-400">{error}</p>}

      {run && (
        <p role="status" className="text-xs font-medium text-stone-600 dark:text-stone-400">
          {run.status === "queued" || run.status === "running"
            ? <span className="inline-flex items-center gap-2"><LoaderCircle className="h-3.5 w-3.5 animate-spin" />
                {expired ? "Analysis paused after the server stopped. Retry to resume." : `Analysis ${run.status} · ${run.stage}`}</span>
            : run.status === "failed"
              ? <span className="text-rose-700 dark:text-rose-400">{run.error_message || "Analysis failed. Retry to resume."}</span>
              : run.status === "cancelled"
                ? "Analysis cancelled."
                : `${run.status === "partial" ? "Partial" : "Completed"} · ${run.findings.length} findings across ${visibleGroups.length} visible ${visibleGroups.length === 1 ? "group" : "groups"}${scope !== "all" ? ` (filtered: ${scope === "operating" ? "operating" : "non-operating"})` : ""}`}
        </p>
      )}

      {run?.status === "partial" && run.error_message && (
        <p role="alert" className="text-sm text-amber-800 dark:text-amber-300">{run.error_message}</p>
      )}
      {run && run.attempt_count >= 3 && (run.status === "failed" || run.status === "partial" || expired) && (
        <p role="alert" className="text-sm text-rose-700 dark:text-rose-400">Analysis reached its retry limit.</p>
      )}

      {run && (run.status === "completed" || run.status === "partial") && (
        visibleGroups.length ? (
          <ul className="space-y-3">
            {visibleGroups.map((group) => {
              const totalCount = group.evidence.length + group.fallbackIds.length;
              return (
                <li key={group.key} className="rounded-xl border border-stone-200 bg-white p-4 dark:border-stone-800 dark:bg-gray-900">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium uppercase tracking-wide text-amber-900 dark:bg-amber-950/60 dark:text-amber-200">
                        {group.type.replace("_", " ")}
                      </span>
                      <span className="text-xs text-stone-500 dark:text-stone-400">{group.severity}</span>
                    </div>
                    <span className="text-xs font-medium text-stone-600 dark:text-stone-400">
                      {totalCount} linked {totalCount === 1 ? "entry" : "entries"}
                    </span>
                  </div>

                  <h4 className="mt-2 text-base font-semibold">{group.title}</h4>
                  <p className="mt-1 text-sm text-stone-700 dark:text-stone-300">{group.explanation}</p>

                  {group.metricSummaries.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {group.metricSummaries.map((summary) => (
                        <span key={summary} className="rounded-md bg-stone-100 px-2.5 py-1 text-xs font-medium text-stone-700 dark:bg-stone-800 dark:text-stone-300">
                          {summary}
                        </span>
                      ))}
                    </div>
                  )}

                  <p className="mt-2 text-xs text-stone-500 dark:text-stone-400">
                    Limit: {group.limitations}
                    {group.suggestedCheck ? ` · Next check: ${group.suggestedCheck}` : ""}
                  </p>

                  {group.evidence.length > 0 && (
                    <details className="group/details mt-3 rounded-lg border border-stone-200 bg-stone-50/70 dark:border-stone-800 dark:bg-stone-950/40">
                      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3 py-2 text-sm font-medium text-amber-900 hover:text-amber-700 dark:text-amber-300">
                        <span>View {group.evidence.length} linked {group.evidence.length === 1 ? "transaction" : "transactions"}</span>
                        <ChevronDown className="h-4 w-4 transition-transform group-open/details:rotate-180" />
                      </summary>
                      <div className="overflow-x-auto border-t border-stone-200 dark:border-stone-800">
                        <table className="w-full min-w-[600px] text-left text-xs">
                          <thead className="bg-stone-100/80 text-stone-600 dark:bg-stone-900 dark:text-stone-400">
                            <tr>
                              <th className="px-3 py-2 font-medium">Date</th>
                              <th className="px-3 py-2 font-medium">Description</th>
                              <th className="px-3 py-2 font-medium">Direction</th>
                              <th className="px-3 py-2 text-right font-medium">Amount</th>
                              <th className="px-3 py-2 font-medium">Source</th>
                              <th className="px-3 py-2 text-right font-medium">Ledger</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-stone-200 dark:divide-stone-800">
                            {group.evidence.map((row) => (
                              <tr key={row.id} className="hover:bg-amber-50/50 dark:hover:bg-amber-950/20">
                                <td className="whitespace-nowrap px-3 py-2 tabular-nums">{row.transaction_date}</td>
                                <td className="max-w-[260px] truncate px-3 py-2" title={row.description}>
                                  {row.description}
                                  {row.cash_flow_scope === "non_operating" && (
                                    <span className="ml-2 inline-block rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-900 dark:bg-amber-950/60 dark:text-amber-200">
                                      Non-op
                                    </span>
                                  )}
                                </td>
                                <td className="px-3 py-2 capitalize">{row.direction}</td>
                                <td className="whitespace-nowrap px-3 py-2 text-right font-medium tabular-nums">
                                  {formatMoney(row.amount)}
                                </td>
                                <td className="whitespace-nowrap px-3 py-2 text-stone-500 dark:text-stone-400">
                                  {row.source_sheet}:{row.source_row}
                                </td>
                                <td className="whitespace-nowrap px-3 py-2 text-right">
                                  <button
                                    type="button"
                                    onClick={() => void onEvidenceClick(row.id)}
                                    className="inline-flex items-center gap-1 font-medium text-amber-800 hover:underline dark:text-amber-300"
                                  >
                                    Show row <ArrowUpRight className="h-3.5 w-3.5" />
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </details>
                  )}

                  {group.fallbackIds.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2 text-xs">
                      {group.fallbackIds.map((id, index) => (
                        <button
                          key={id}
                          type="button"
                          className="rounded border border-amber-200 px-2 py-1 text-amber-800 hover:bg-amber-50 dark:border-amber-900 dark:text-amber-300"
                          onClick={() => void onEvidenceClick(id)}
                        >
                          Show transaction {index + 1}
                        </button>
                      ))}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-sm text-stone-600 dark:text-stone-400">
            {scope === "all"
              ? "No supported findings for this workbook."
              : "No findings match the selected cash-flow scope."}
          </p>
        )
      )}
    </section>
  );
}
