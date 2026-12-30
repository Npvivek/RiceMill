export const ZERO_PAISE = BigInt(0);
export const HUNDRED_PAISE = BigInt(100);
const THOUSAND = BigInt(1_000);
const LAKH = BigInt(100_000);
const CRORE = BigInt(10_000_000);

export function toPaise(value: string): bigint {
  const match = /^(-)?(\d+)(?:\.(\d{1,2}))?$/.exec(value.trim());
  if (!match) return ZERO_PAISE;
  const sign = match[1] ? BigInt(-1) : BigInt(1);
  const rupees = BigInt(match[2]);
  const paise = BigInt((match[3] ?? "").padEnd(2, "0"));
  return sign * (rupees * HUNDRED_PAISE + paise);
}

export function paiseToString(paise: bigint): string {
  const negative = paise < ZERO_PAISE;
  const abs = negative ? -paise : paise;
  const whole = abs / HUNDRED_PAISE;
  const frac = (abs % HUNDRED_PAISE).toString().padStart(2, "0");
  return `${negative ? "-" : ""}${whole.toString()}.${frac}`;
}

export function safeCsvCell(value: string | number): string {
  const raw = String(value);
  const escaped = raw && /^[=+\-@\t\r]/.test(raw) ? `'${raw}` : raw;
  return /[",\n\r]/.test(escaped) ? `"${escaped.replaceAll('"', '""')}"` : escaped;
}

export function compactInrAxis(paise: bigint): string {
  const rupees = paise / HUNDRED_PAISE;
  if (rupees === ZERO_PAISE) return "₹0";
  if (rupees >= CRORE) {
    const tenths = (rupees * BigInt(10)) / CRORE;
    const whole = tenths / BigInt(10);
    const rem = tenths % BigInt(10);
    return rem === ZERO_PAISE ? `₹${whole.toString()}Cr` : `₹${whole.toString()}.${rem.toString()}Cr`;
  }
  if (rupees >= LAKH) {
    const tenths = (rupees * BigInt(10)) / LAKH;
    const whole = tenths / BigInt(10);
    const rem = tenths % BigInt(10);
    return rem === ZERO_PAISE ? `₹${whole.toString()}L` : `₹${whole.toString()}.${rem.toString()}L`;
  }
  if (rupees >= THOUSAND) {
    return `₹${(rupees / THOUSAND).toString()}k`;
  }
  return `₹${rupees.toString()}`;
}
