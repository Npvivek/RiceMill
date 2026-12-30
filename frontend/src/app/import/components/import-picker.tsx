"use client";

import { FileSpreadsheet, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { ImportPage } from "@/lib/api/client";

type ImportPickerProps = {
  list: ImportPage | null;
  listLoading: boolean;
  listError: string;
  activeImportId: string | undefined;
  onSelect: (importId: string) => void;
  onPageChange: (page: number) => void;
};

export function ImportPicker({
  list,
  listLoading,
  listError,
  activeImportId,
  onSelect,
  onPageChange,
}: ImportPickerProps) {
  if (listLoading && !list) {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-stone-600 dark:text-stone-400">
        <LoaderCircle className="h-4 w-4 animate-spin" /> Loading workbooks…
      </p>
    );
  }
  if (listError) {
    return (
      <Card>
        <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-5">
          <p role="alert" className="text-sm text-rose-700 dark:text-rose-400">{listError}</p>
          <Button type="button" variant="outline" onClick={() => onPageChange(list?.page ?? 1)}>Retry</Button>
        </CardContent>
      </Card>
    );
  }
  if (!list || list.items.length === 0) {
    return (
      <Card>
        <CardContent className="py-10 text-center text-sm text-stone-600 dark:text-stone-400">
          No workbooks imported yet. Upload an `.xlsx` file above to get started.
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Past imports">
      {list.items.map((item) => {
        const active = activeImportId === item.id;
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => onSelect(item.id)}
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
          <Button type="button" variant="outline" size="sm" disabled={list.page <= 1 || listLoading} onClick={() => onPageChange(list.page - 1)}>Prev</Button>
          <span className="text-stone-500">p.{list.page}</span>
          <Button type="button" variant="outline" size="sm" disabled={list.page * list.page_size >= list.total || listLoading} onClick={() => onPageChange(list.page + 1)}>Next</Button>
        </div>
      )}
    </div>
  );
}
