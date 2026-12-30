"use client";

import { FileSpreadsheet, LoaderCircle, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

export type UploadPhase = "idle" | "uploading" | "parsing" | "backend-cold" | "success" | "error";

type UploadCardProps = {
  file: File | null;
  phase: UploadPhase;
  progress: number;
  busy: boolean;
  onFileChange: (file: File | null) => void;
  onSubmit: (event: React.FormEvent<HTMLFormElement>) => void;
};

export function UploadCard({
  file,
  phase,
  progress,
  busy,
  onFileChange,
  onSubmit,
}: UploadCardProps) {
  return (
    <Card>
      <CardContent className="pt-5">
        <form onSubmit={onSubmit} className="space-y-3">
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
              onChange={(event) => onFileChange(event.target.files?.[0] ?? null)}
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
  );
}
