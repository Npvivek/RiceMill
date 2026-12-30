import { HUNDRED_PAISE, ZERO_PAISE } from "@/lib/import/money";

const inrFormatter = new Intl.NumberFormat("en-IN", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function parsePaise(value: string): bigint | null {
  const match = /^(-)?(\d+)(?:\.(\d{1,2}))?$/.exec(value.trim());
  if (!match) return null;
  const sign = match[1] ? BigInt(-1) : BigInt(1);
  const rupees = BigInt(match[2]);
  const paise = BigInt((match[3] ?? "").padEnd(2, "0"));
  return sign * (rupees * HUNDRED_PAISE + paise);
}

function formatPaise(paise: bigint): string {
  const negative = paise < ZERO_PAISE;
  const abs = negative ? -paise : paise;
  const whole = abs / HUNDRED_PAISE;
  const frac = (abs % HUNDRED_PAISE).toString().padStart(2, "0");
  const formattedWhole = new Intl.NumberFormat("en-IN").format(whole);
  return `${negative ? "-" : ""}₹${formattedWhole}.${frac}`;
}

export function money(value: string): string {
  const paise = parsePaise(value);
  if (paise !== null) return formatPaise(paise);
  const parsed = Number(value);
  return Number.isFinite(parsed) ? `₹${inrFormatter.format(parsed)}` : `₹${value}`;
}

export function netCashFlow(income: string, expense: string): string {
  const inc = parsePaise(income);
  const exp = parsePaise(expense);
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

export function exclusionLabel(reason: string): string {
  if (EXCLUSION_LABELS[reason]) return EXCLUSION_LABELS[reason];
  const prefix = reason.split(":", 1)[0];
  return EXCLUSION_LABELS[prefix] ?? reason.replaceAll("_", " ");
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Please retry.";
}
