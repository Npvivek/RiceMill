export type CashFlowKind = "income" | "expense" | "mixed" | "reference";

export type Transaction = {
  sheet: string;
  row: number;
  date: Date;
  description: string;
  amount: number;
  kind: "income" | "expense";
  category: string;
};

export type SheetAnalysis = {
  name: string;
  kind: CashFlowKind;
  headerRow: number | null;
  sourceRows: number;
  transactionCount: number;
  total: number;
  dateFrom: Date | null;
  dateTo: Date | null;
  missingDateRows: number;
  missingAmountRows: number;
  includedInCashFlow: boolean;
};

export type MonthlySummary = {
  key: string;
  label: string;
  income: number;
  expense: number;
};

export type CategorySummary = {
  name: string;
  kind: "income" | "expense";
  amount: number;
  count: number;
};

export type WorkbookAnalysis = {
  fileName: string;
  sheetCount: number;
  sourceRows: number;
  transactionCount: number;
  income: number;
  expenses: number;
  net: number;
  dateFrom: Date | null;
  dateTo: Date | null;
  sheets: SheetAnalysis[];
  months: MonthlySummary[];
  categories: CategorySummary[];
  topTransactions: Transaction[];
  warnings: string[];
};
