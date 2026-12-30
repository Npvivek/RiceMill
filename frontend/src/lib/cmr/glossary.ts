export type PortalLink = {
  id: string;
  label: string;
  category: "weekly" | "reference";
  url: string;
  formatHint: string;
  whyItMatters: string;
  keyColumns: string[];
};

export type LifecycleStage = {
  step: number;
  title: string;
  shortLabel: string;
  summary: string;
  watchFor: string;
};

export type GlossaryTerm = {
  term: string;
  fullName: string;
  plainEnglish: string;
  businessImpact: string;
};

const PORTAL_BASE = "https://paddyprocurement.ap.gov.in/CSPPS/do";

export const PORTAL_HOME_URL = PORTAL_BASE;

export const WEEKLY_EXPORT_IDS = [
  "bg-target",
  "miller-claims",
  "gunny-summary",
  "moisture",
] as const;

export const PORTAL_LINKS: PortalLink[] = [
  {
    id: "bg-target",
    label: "MILL BG AND TARGET DETAILS",
    category: "weekly",
    url: `${PORTAL_BASE}?requestType=reportsrh&actionVal=millBGandTarget`,
    formatHint: "Excel export available",
    whyItMatters: "Tracks your Bank Guarantee amount, expiry date, paddy target (Qtls), and paddy received so far.",
    keyColumns: ["BG Entry Date", "BG Amount", "BG Quantity (Qtls)", "BG Expiry Date", "BG Status"],
  },
  {
    id: "miller-claims",
    label: "Miller Incidental View",
    category: "weekly",
    url: `${PORTAL_BASE}?requestType=dmpayorderrh&actionVal=millingchargesviewdtls`,
    formatHint: "No export button — copy table or Print to PDF",
    whyItMatters: "Shows milling-charge claims, deductions, net payable, and status (Paid vs. Pending).",
    keyColumns: ["Claim ID", "Claim Type", "Claim Quantity (Mts)", "Deduction Amount", "Net Amount", "Status"],
  },
  {
    id: "gunny-summary",
    label: "Gunny Details New",
    category: "weekly",
    url: `${PORTAL_BASE}?requestType=reportsrh&actionVal=millgunnydispathandretrn`,
    formatHint: "Excel export available",
    whyItMatters: "Shows balance gunny bags owed back to your mill, damaged bags, and rejected bags by RSK.",
    keyColumns: ["RSK Name", "Dispatched", "Returned", "Balance bags to be returned", "Damaged", "Rejected"],
  },
  {
    id: "moisture",
    label: "Mobile Moisture View",
    category: "weekly",
    url: `${PORTAL_BASE}?requestType=reportsrh&actionVal=mobmoistureview`,
    formatHint: "Export & Download available",
    whyItMatters: "Compares RSK moisture % vs. Mill moisture % to catch wet-weight deviations that hurt yield.",
    keyColumns: ["Trucksheet No.", "Quantity (Qtls)", "RSK Moisture(%)", "Mill Moisture(%)", "Deviation(%)"],
  },
  {
    id: "cmr-delivery",
    label: "View CMR Delivery Details",
    category: "reference",
    url: `${PORTAL_BASE}?requestType=procurmentrh&actionVal=viewcmrdeliverydtls`,
    formatHint: "Export & Download available",
    whyItMatters: "WayBill list of Custom Milled Rice deliveries by KMS/RMS season.",
    keyColumns: ["Season", "WayBill Details"],
  },
  {
    id: "qr-tags",
    label: "VIEW QR TAG RECEIPTS",
    category: "reference",
    url: `${PORTAL_BASE}?requestType=reportsrh&actionVal=milllogingdwntagdtls`,
    formatHint: "Export available",
    whyItMatters: "Buffer godown QR tag series assigned to your mill for CMR rice bags.",
    keyColumns: ["Buffer Godown Name", "No of Tags", "Start Series", "End Series", "Submitted Date"],
  },
  {
    id: "b-register-sales",
    label: "View Sales Details (B-Register)",
    category: "reference",
    url: `${PORTAL_BASE}?requestType=millregRh&actionVal=viewSalesDetails`,
    formatHint: "No export button — copy table or Print to PDF",
    whyItMatters: "Commercial sales logged by commodity, quantity, rate per quintal, and payment status.",
    keyColumns: ["Date of Sale", "Commodity", "Quantity (In Qtls)", "Rate Per Quintal", "Total Amount", "Payment Status"],
  },
  {
    id: "pending-payments",
    label: "View Pending Payment details",
    category: "reference",
    url: `${PORTAL_BASE}?requestType=millregRh&actionVal=viewPendingPaymentDet`,
    formatHint: "No export button — copy table or Print to PDF",
    whyItMatters: "Tracks pending B-Register payments by market year.",
    keyColumns: ["Market Year", "Register"],
  },
  {
    id: "steamed-faq",
    label: "View Steamed Rice FAQ Details",
    category: "reference",
    url: `${PORTAL_BASE}?requestType=SteamedRiceRH&actionVal=steamedricefaqview`,
    formatHint: "No export button — copy table or view on screen",
    whyItMatters: "Quality-check parameters (FAQ1–FAQ14) per UAN consignment for steamed rice.",
    keyColumns: ["UAN Number", "No. of Bags", "Quantity (Qtls)", "FAQ1..FAQ14"],
  },
  {
    id: "truck-ack",
    label: "View Acknowledged Details",
    category: "reference",
    url: `${PORTAL_BASE}?requestType=procurmentrh&actionVal=acktrucksheetview`,
    formatHint: "Dynamic Export & Download available",
    whyItMatters: "Paddy truck sheets acknowledged at the mill within any date range.",
    keyColumns: ["From Date", "To Date"],
  },
  {
    id: "godown-ack",
    label: "View Trucks Acknowledged from Godown",
    category: "reference",
    url: `${PORTAL_BASE}?requestType=procurmentrh&actionVal=viewdetailsofack`,
    formatHint: "Dynamic Export available",
    whyItMatters: "Confirms which rice trucks were officially accepted at the government godown.",
    keyColumns: ["From Date", "To Date"],
  },
  {
    id: "mill-indent",
    label: "Mill Indent View (Gunny)",
    category: "reference",
    url: `${PORTAL_BASE}?requestType=gunnybagsregRH&actionVal=gunnyindentviewatmill`,
    formatHint: "Export available",
    whyItMatters: "Gunny bag indents requested vs. approved, dispatched, received, and damaged.",
    keyColumns: ["Indent No", "Indent Bags", "Approved Bags", "Actual Received Bags", "Damaged Bags"],
  },
];

export const CMR_LIFECYCLE: LifecycleStage[] = [
  {
    step: 1,
    title: "BG & Milling Target",
    shortLabel: "Bank Guarantee",
    summary: "Before receiving government paddy, the mill submits a Bank Guarantee (BG). The government sets a paddy milling target (in quintals) based on that BG.",
    watchFor: "BG entries in your Excel book are collateral/margin — NOT business income or loss. Watch BG expiry dates closely.",
  },
  {
    step: 2,
    title: "Paddy Lifting from RSKs",
    shortLabel: "Paddy & Gunny",
    summary: "Empty gunny bags are sent to Rythu Seva Kendras (RSKs), farmers' paddy is packed in them, and trucks bring paddy to your mill with a truck sheet.",
    watchFor: "Track every gunny bag sent out vs. returned with paddy — missing or damaged bags turn into deductions later.",
  },
  {
    step: 3,
    title: "Moisture Check",
    shortLabel: "Quality Gate",
    summary: "Moisture is measured at the RSK and again at the mill. Excess moisture means water weight that disappears during drying and milling.",
    watchFor: "High deviation % between RSK and Mill moisture quietly cuts your real rice output per quintal of paddy.",
  },
  {
    step: 4,
    title: "Milling & FRK Blending",
    shortLabel: "Milling",
    summary: "Paddy is milled into Custom Milled Rice (CMR). By-products like broken rice, rice bran, and rice husk belong to the mill's commercial side. Fortified Rice Kernels (FRK) are blended when required.",
    watchFor: "Commercial sales of rice bran, broken rice, and husk show up directly in your family Excel cash book.",
  },
  {
    step: 5,
    title: "QR Tagging & Dispatch",
    shortLabel: "Dispatch",
    summary: "Rice bags are tagged with buffer-godown QR tag series and dispatched to the assigned godown. Each consignment gets a Unique Acknowledgment Number (UAN).",
    watchFor: "Keep start/end QR tag series aligned and follow each truck until the godown issues an acknowledgment.",
  },
  {
    step: 6,
    title: "Godown ACK & Payments",
    shortLabel: "Claims & Cash",
    summary: "After the godown checks FAQ1–FAQ14 quality specs and acknowledges the truck, the mill raises claims under Miller Incidental / Claims for milling charges and incidentals.",
    watchFor: "Check deductions and Remarks on every claim — and cross-check 'Paid' claims against real deposits in your Excel book.",
  },
];

export const GLOSSARY_TERMS: GlossaryTerm[] = [
  {
    term: "KMS / RMS",
    fullName: "Kharif / Rabi Marketing Season",
    plainEnglish: "The government procurement season code (for example, KMS-26 is Kharif 2026-27; RMS-25 is Rabi 2025-26).",
    businessImpact: "Always filter reports by the same season before comparing targets, gunny balances, or claims.",
  },
  {
    term: "CMR",
    fullName: "Custom Milled Rice",
    plainEnglish: "Rice milled on behalf of the government from procured paddy and delivered to state/buffer godowns.",
    businessImpact: "Separate from private commercial rice sales — the mill earns regulated milling charges plus by-products (bran, husk, broken rice).",
  },
  {
    term: "BG",
    fullName: "Bank Guarantee",
    plainEnglish: "Security deposit / bank guarantee pledged to APSCSCL so the government can safely entrust paddy stock to your mill.",
    businessImpact: "Treat BG movements as non-operating financing/collateral in cash-flow analysis, never as revenue or expense.",
  },
  {
    term: "RSK",
    fullName: "Rythu Seva Kendra",
    plainEnglish: "Local village procurement center (formerly RBK) where farmers bring paddy and where gunny bags are dispatched and tracked.",
    businessImpact: "RSK-level tracking shows which centers still owe empty gunny bags or repeatedly send high-moisture loads.",
  },
  {
    term: "PPC",
    fullName: "Paddy Purchase Center",
    plainEnglish: "Designated center coordinating paddy procurement, weighing, and loading onto trucks bound for the mill.",
    businessImpact: "Truck sheets issued at the PPC/RSK anchor both paddy weight and gunny bag accountability.",
  },
  {
    term: "UAN",
    fullName: "Unique Acknowledgment Number",
    plainEnglish: "Tracking ID assigned to a scanned CMR rice consignment moving from your mill to a government godown.",
    businessImpact: "Links QR tags, FAQ quality results, godown acceptance, and eventual milling-charge claims.",
  },
  {
    term: "FAQ1–FAQ14",
    fullName: "Fair Average Quality Parameters",
    plainEnglish: "The 14 government quality specs (moisture, broken %, discoloration, foreign matter, etc.) checked on delivered rice.",
    businessImpact: "Failing FAQ checks can cause load rejection, re-blending delays, and extra transport/labour costs.",
  },
  {
    term: "FRK",
    fullName: "Fortified Rice Kernels",
    plainEnglish: "Nutrient-enriched rice kernels blended in a regulated ratio into CMR rice before dispatch.",
    businessImpact: "FRK opening balance and acknowledgments must reconcile cleanly with your CMR deliveries.",
  },
  {
    term: "Gunny Bags",
    fullName: "New / Old / Once-Used Jute Bags",
    plainEnglish: "Standardized bags used to move paddy from RSKs and deliver CMR rice to godowns.",
    businessImpact: "Unreturned, damaged, or rejected bags become a silent cost deduction against mill payouts.",
  },
  {
    term: "Moisture Deviation",
    fullName: "RSK % vs. Mill % Moisture Gap",
    plainEnglish: "Difference between moisture recorded at the village procurement center and moisture tested when the truck arrives at your mill.",
    businessImpact: "Higher actual moisture means less dry grain weight, squeezing effective rice yield.",
  },
  {
    term: "Miller Incidental",
    fullName: "Miller Charges & Claims",
    plainEnglish: "Claims submitted for milling charges and approved incidental expenses per metric tonne (MT) of delivered CMR.",
    businessImpact: "Compare Gross Claim vs. Deduction vs. Net Amount — and verify 'Paid' status matches actual bank credits.",
  },
  {
    term: "B-Register",
    fullName: "Statutory Purchase / Sales Register",
    plainEnglish: "Portal log of paddy purchases, commercial rice/by-product sales, returns, and pending payment status.",
    businessImpact: "Useful cross-check for commodity prices (₹/Qtl) and open receivables alongside your Excel ledger.",
  },
];
