"use client";

import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Circle,
  ExternalLink,
  Landmark,
  RotateCcw,
  Search,
  ShieldCheck,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  CMR_LIFECYCLE,
  GLOSSARY_TERMS,
  PORTAL_HOME_URL,
  PORTAL_LINKS,
  WEEKLY_EXPORT_IDS,
  type PortalLink,
} from "@/lib/cmr/glossary";

type Tab = "links" | "guide";

const CHECKLIST_STORAGE_KEY = "panduranga-cmr-weekly-checklist";

function readInitialChecked(): string[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(CHECKLIST_STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === "string") : [];
  } catch {
    return [];
  }
}

export default function CmrPage() {
  const [activeTab, setActiveTab] = useState<Tab>("links");
  const [checkedIds, setCheckedIds] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [selectedStage, setSelectedStage] = useState<number>(1);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      setCheckedIds(readInitialChecked());
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);

  function toggleChecked(id: string) {
    setCheckedIds((current) => {
      const next = current.includes(id)
        ? current.filter((item) => item !== id)
        : [...current, id];
      try {
        window.localStorage.setItem(CHECKLIST_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage errors in restricted browsing modes.
      }
      return next;
    });
  }

  function resetChecklist() {
    setCheckedIds([]);
    try {
      window.localStorage.removeItem(CHECKLIST_STORAGE_KEY);
    } catch {
      // Ignore storage errors.
    }
  }

  const weeklyLinks = useMemo(
    () => PORTAL_LINKS.filter((item) => item.category === "weekly"),
    [],
  );
  const referenceLinks = useMemo(
    () => PORTAL_LINKS.filter((item) => item.category === "reference"),
    [],
  );
  const completedWeekly = WEEKLY_EXPORT_IDS.filter((id) => checkedIds.includes(id)).length;

  const filteredGlossary = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    if (!trimmed) return GLOSSARY_TERMS;
    return GLOSSARY_TERMS.filter(
      (entry) =>
        entry.term.toLowerCase().includes(trimmed)
        || entry.fullName.toLowerCase().includes(trimmed)
        || entry.plainEnglish.toLowerCase().includes(trimmed)
        || entry.businessImpact.toLowerCase().includes(trimmed),
    );
  }, [query]);

  const activeStage = CMR_LIFECYCLE.find((stage) => stage.step === selectedStage) ?? CMR_LIFECYCLE[0];

  function renderLinkCard(item: PortalLink, showChecklist: boolean) {
    const checked = checkedIds.includes(item.id);
    return (
      <div
        key={item.id}
        className={`flex min-w-0 flex-col justify-between gap-3 rounded-xl border p-4 transition-colors ${
          showChecklist && checked
            ? "border-emerald-300 bg-emerald-50/50 dark:border-emerald-900/80 dark:bg-emerald-950/20"
            : "border-stone-200 bg-white dark:border-stone-800 dark:bg-gray-900"
        }`}
      >
        <div className="space-y-2">
          <div className="flex items-start justify-between gap-2">
            <div className="flex min-w-0 items-start gap-2.5">
              {showChecklist && (
                <button
                  type="button"
                  onClick={() => toggleChecked(item.id)}
                  aria-label={checked ? `Mark ${item.label} incomplete` : `Mark ${item.label} done`}
                  aria-pressed={checked}
                  className="mt-0.5 shrink-0 text-stone-400 transition-colors hover:text-emerald-700 dark:hover:text-emerald-400"
                >
                  {checked
                    ? <CheckCircle2 className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />
                    : <Circle className="h-5 w-5" />}
                </button>
              )}
              <div className="min-w-0">
                <h3 className="text-sm font-semibold leading-snug text-stone-900 dark:text-stone-100">
                  {item.label}
                </h3>
                <p className="mt-0.5 text-[11px] font-medium text-amber-800 dark:text-amber-300">
                  {item.formatHint}
                </p>
              </div>
            </div>
          </div>

          <p className="text-xs leading-relaxed text-stone-600 dark:text-stone-400">
            {item.whyItMatters}
          </p>

          <div className="flex flex-wrap gap-1.5 pt-0.5">
            {item.keyColumns.map((col) => (
              <span
                key={col}
                className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px] font-medium text-stone-600 dark:bg-stone-800 dark:text-stone-300"
              >
                {col}
              </span>
            ))}
          </div>
        </div>

        <a
          href={item.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex w-fit items-center gap-1.5 text-xs font-semibold text-amber-800 hover:underline dark:text-amber-300"
        >
          Open on AP portal
          <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </div>
    );
  }

  return (
    <div className="mx-auto min-w-0 max-w-6xl space-y-5 text-stone-900 dark:text-stone-100">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight md:text-3xl">Govt CMR Hub</h1>
          <p className="mt-1 text-sm text-stone-600 dark:text-stone-400">
            Direct shortcuts to AP Paddy Procurement reports and a plain-English guide to the mill lifecycle.
          </p>
        </div>
        <a href={PORTAL_HOME_URL} target="_blank" rel="noopener noreferrer">
          <Button type="button" className="gap-2">
            <ExternalLink className="h-4 w-4" />
            Open AP Portal
          </Button>
        </a>
      </div>

      <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-3 text-xs text-emerald-950 dark:border-emerald-900/70 dark:bg-emerald-950/30 dark:text-emerald-200">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700 dark:text-emerald-400" />
        <p>
          <strong>No government password stored:</strong> sign in directly on{" "}
          <span className="font-medium">paddyprocurement.ap.gov.in</span> in your own browser. These shortcuts open in a new tab using your existing session.
        </p>
      </div>

      <div role="tablist" aria-label="CMR hub views" className="flex flex-wrap gap-2 border-b border-stone-200 pb-2 dark:border-stone-800">
        <button
          id="tab-cmr-links"
          type="button"
          role="tab"
          aria-selected={activeTab === "links"}
          aria-controls="panel-cmr-links"
          onClick={() => setActiveTab("links")}
          className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
            activeTab === "links"
              ? "bg-amber-100 text-amber-950 dark:bg-amber-900/40 dark:text-amber-200"
              : "text-stone-600 hover:bg-stone-100 dark:text-stone-400 dark:hover:bg-stone-900"
          }`}
        >
          <Landmark className="h-4 w-4" />
          Portal Links &amp; Checklist
        </button>
        <button
          id="tab-cmr-guide"
          type="button"
          role="tab"
          aria-selected={activeTab === "guide"}
          aria-controls="panel-cmr-guide"
          onClick={() => setActiveTab("guide")}
          className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
            activeTab === "guide"
              ? "bg-amber-100 text-amber-950 dark:bg-amber-900/40 dark:text-amber-200"
              : "text-stone-600 hover:bg-stone-100 dark:text-stone-400 dark:hover:bg-stone-900"
          }`}
        >
          <BookOpen className="h-4 w-4" />
          Business Guide
        </button>
      </div>

      <div
        id="panel-cmr-links"
        role="tabpanel"
        aria-labelledby="tab-cmr-links"
        className={activeTab === "links" ? "space-y-6" : "hidden"}
      >
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold">Weekly check &amp; export list</h2>
              <p className="text-xs text-stone-600 dark:text-stone-400">
                4 core reports that explain your BG target, pending govt claims, gunny balance, and moisture gaps. Progress is saved only in this browser.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-semibold tabular-nums text-amber-950 dark:bg-amber-950/60 dark:text-amber-200">
                {completedWeekly} / {WEEKLY_EXPORT_IDS.length} done
              </span>
              {completedWeekly > 0 && (
                <Button type="button" variant="ghost" size="sm" onClick={resetChecklist} className="gap-1.5 text-xs">
                  <RotateCcw className="h-3.5 w-3.5" /> Reset
                </Button>
              )}
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            {weeklyLinks.map((item) => renderLinkCard(item, true))}
          </div>
        </section>

        <section className="space-y-3">
          <div>
            <h2 className="text-base font-semibold">More portal reports</h2>
            <p className="text-xs text-stone-600 dark:text-stone-400">
              Additional CMR delivery, QR tag, truck acknowledgment, quality, and B-Register views.
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {referenceLinks.map((item) => renderLinkCard(item, false))}
          </div>
        </section>

        <Card>
          <CardContent className="pt-5 text-xs leading-relaxed text-stone-600 dark:text-stone-400">
            <p className="font-semibold text-stone-900 dark:text-stone-100">Coming next (Phase 2 &amp; Phase 3)</p>
            <p className="mt-1">
              Once you share 1 exported sample from the weekly reports (Excel, HTML `.xls`, CSV, pasted table, or text PDF), we will build a drop-zone importer on this page to compute BG expiry alerts, unreturned gunny balances, moisture deviations, and reconcile pending <strong>Miller Claims</strong> against your Excel cash book in <strong>Workbook imports</strong>.
            </p>
          </CardContent>
        </Card>
      </div>

      <div
        id="panel-cmr-guide"
        role="tabpanel"
        aria-labelledby="tab-cmr-guide"
        className={activeTab === "guide" ? "space-y-6" : "hidden"}
      >
        <section className="space-y-3">
          <div>
            <h2 className="text-base font-semibold">How government CMR works (6 stages)</h2>
            <p className="text-xs text-stone-600 dark:text-stone-400">
              Click any stage to see what happens and what to watch in your numbers.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            {CMR_LIFECYCLE.map((stage) => {
              const active = stage.step === activeStage.step;
              return (
                <button
                  key={stage.step}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setSelectedStage(stage.step)}
                  className={`flex flex-col items-start gap-1 rounded-xl border p-3 text-left transition-colors ${
                    active
                      ? "border-amber-400 bg-amber-50 text-amber-950 shadow-sm dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100"
                      : "border-stone-200 bg-white text-stone-700 hover:border-amber-300 dark:border-stone-800 dark:bg-gray-900 dark:text-stone-300"
                  }`}
                >
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-300">
                    Stage {stage.step}
                    {stage.step < 6 && <ArrowRight className="hidden h-3 w-3 lg:inline" />}
                  </span>
                  <span className="text-xs font-semibold leading-snug">{stage.shortLabel}</span>
                </button>
              );
            })}
          </div>

          <Card>
            <CardContent className="space-y-2 pt-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-300">
                Stage {activeStage.step} of {CMR_LIFECYCLE.length}
              </p>
              <h3 className="text-lg font-semibold">{activeStage.title}</h3>
              <p className="text-sm leading-relaxed text-stone-700 dark:text-stone-300">
                {activeStage.summary}
              </p>
              <p className="rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-950 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
                <strong>What to watch:</strong> {activeStage.watchFor}
              </p>
            </CardContent>
          </Card>
        </section>

        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold">Plain-English glossary ({filteredGlossary.length})</h2>
              <p className="text-xs text-stone-600 dark:text-stone-400">
                Common terms seen across the AP Paddy Procurement Portal and your Excel workbook.
              </p>
            </div>
            <div className="relative w-full sm:w-72">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-stone-400" />
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search terms (e.g. BG, gunny, UAN)…"
                aria-label="Search glossary terms"
                className="w-full rounded-lg border border-stone-300 bg-white py-2 pl-8 pr-3 text-sm dark:border-stone-700 dark:bg-gray-950"
              />
            </div>
          </div>

          {filteredGlossary.length === 0 ? (
            <p className="rounded-xl border border-stone-200 bg-white p-6 text-center text-sm text-stone-500 dark:border-stone-800 dark:bg-gray-900 dark:text-stone-400">
              No glossary terms match &ldquo;{query.trim()}&rdquo;.
            </p>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {filteredGlossary.map((entry) => (
                <div
                  key={entry.term}
                  className="rounded-xl border border-stone-200 bg-white p-4 dark:border-stone-800 dark:bg-gray-900"
                >
                  <div className="flex flex-wrap items-baseline gap-2">
                    <h3 className="text-sm font-bold text-amber-900 dark:text-amber-200">{entry.term}</h3>
                    <span className="text-xs text-stone-500 dark:text-stone-400">{entry.fullName}</span>
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-stone-700 dark:text-stone-300">
                    {entry.plainEnglish}
                  </p>
                  <p className="mt-2 border-t border-stone-100 pt-2 text-[11px] leading-relaxed text-stone-600 dark:border-stone-800 dark:text-stone-400">
                    <strong className="text-stone-800 dark:text-stone-200">Why it matters:</strong> {entry.businessImpact}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
