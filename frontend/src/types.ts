export type Decision = "accept" | "edit" | "reject" | "clarify";
export type ResultState = "PASS" | "FAIL" | "NEEDS_REVIEW" | "NOT_ASSESSED";
export type Release = "interim" | "final";
export type Team = "product" | "design";
export type ProjectStage = "submitted" | "in_review" | "awaiting_product" | "changes_requested" | "ready_for_design"
  | "checklist_frozen" | "proof_needs_review" | "proof_checked";
export type ProductReviewState = "pending" | "accepted" | "changes_requested" | "superseded";

export interface Evidence {
  id?: string;
  field?: string;
  text?: string;
  panel?: string;
  page?: number;
  bbox?: [number, number, number, number] | null;
  method?: string;
  source?: unknown;
  confidence?: number;
  verification?: string;
  cell?: string;
  sheet?: string;
  label?: string;
  note?: string;
}

export interface ArtworkPage {
  page: number;
  width: number;
  height: number;
  ocr_status?: string;
}
export interface RevisionRow {
  id: string;
  field: string;
  element: string;
  current: string | null;
  target: string | null;
  location: string;
  reason: string;
  source: unknown;
  evidence: Evidence[];
  reference_evidence?: Evidence[];
  status: "ready" | "needs_review";
  action: string;
  required: boolean;
  category?: string;
  decision?: Decision | null;
  note?: string | null;
}
export interface RevisionQuestion {
  id: string;
  field?: string;
  question?: string;
  text?: string;
  reason?: string;
  row_ids?: string[];
  answer?: string | null;
  evidence?: Evidence[];
  source?: unknown;
  source_url?: string;
}
export interface RevisionConflict {
  id: string;
  field?: string;
  message?: string;
  artwork?: unknown;
  reference?: unknown;
  row_ids?: string[];
  evidence?: Evidence[];
  reference_evidence?: Evidence[];
}
export interface Finding {
  id: string;
  element: string;
  state: ResultState;
  expected: string | null;
  observed: string | null;
  reason: string;
  source: unknown;
  source_url?: string;
  category?: string;
  severity: string;
  evidence: Evidence[];
  original_evidence?: Evidence[];
  reviewer_decision?: string | null;
  reviewer_note?: string | null;
  ai_observation?: { observation: string; reason: string; model: string; page: number; advisory: true };
}
export interface Contract {
  version: number;
  approved_at: string;
  rows: RevisionRow[];
  status?: string;
}
export interface ProductReview {
  id: string;
  number: number;
  state: ProductReviewState;
  sent_at: string;
  sent_by: string;
  decided_at?: string | null;
  decided_by?: string | null;
  contract_version?: number | null;
}
export interface ProjectMessage {
  id: string;
  sequence: number;
  team: Team;
  username: string;
  text: string;
  created_at: string;
}
export interface ProjectChatThread {
  id: string;
  name: string;
  filename?: string;
  audience: Team;
  created_at: string;
  latest_message: Pick<ProjectMessage, "sequence" | "team" | "text" | "created_at"> | null;
}
export interface Proof {
  id: string;
  filename: string;
  created_at: string;
  contract_version: number;
  pages: ArtworkPage[];
  findings: Finding[];
  release: Release;
  readiness: string;
  counts: Partial<Record<ResultState, number>>;
  final_print_hold?: boolean;
  review_scope?: "requested" | "legacy";
  synthetic?: boolean;
}
export type ProofSummary = Pick<Proof, "id" | "filename" | "contract_version" | "release" | "created_at" | "final_print_hold">;

export interface ProjectSummary {
  id: string;
  name: string;
  created_at: string;
  original?: { filename: string };
  contract_count?: number;
  proof_count?: number;
  latest_proof?: ProofSummary | null;
  submitted_by?: Team | null;
  status?: ProjectStage;
  demo?: boolean;
}
export interface ProductRequest extends ProjectSummary {
  review: (ProductReview & { rows: RevisionRow[]; checklist_status: "interim" | "approved" }) | null;
}
export interface Project extends ProjectSummary {
  original: { filename: string; sha256: string; pages: ArtworkPage[] };
  email: string;
  workbook?: { filename: string; status?: string; sha256?: string } | null;
  revision: {
    scope?: "requested" | "legacy";
    instructions: unknown[];
    rows: RevisionRow[];
    conflicts: RevisionConflict[];
    questions: RevisionQuestion[];
    protected: Evidence[];
    ai?: unknown;
  };
  contracts: Contract[];
  product_reviews?: ProductReview[];
  proofs: Proof[];
  history: { at: string; action: string; detail: unknown }[];
  reviewed_cases?: ReviewCase[];
}
export interface ReviewCase {
  project: string;
  project_id: string;
  at: string;
  element: string;
  decision: Decision;
  detail?: string;
  target?: string;
}
export interface Rule {
  id?: string;
  rule_id?: string;
  requirement?: string;
  scope?: string;
  severity?: string;
  country?: string;
  market?: string;
  source?: unknown;
  product?: string;
  status?: string;
  effective_version?: number;
  validation?: string;
  human_review?: boolean;
  [key: string]: unknown;
}
export interface Rules { version: number; active_version?: number; kind?: string; rules: Rule[]; [key: string]: unknown }

