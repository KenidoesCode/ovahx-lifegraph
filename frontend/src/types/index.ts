export interface Stage { name: string; description: string; status: string; processed: number; total: number; failures: number; duration_ms: number | null; log: string[] }
export interface Run { id: number; trigger: string; status: string; started_at: string; finished_at: string | null; error: string | null; summary: RunSummary; stages: Stage[] }
export interface RunSummary {
  files?: { label: string; kind: string; received: number; status: string; error: string | null }[];
  total_records?: number; valid_records?: number; invalid_records?: number; duplicate_records?: number;
  unsupported_records?: number; parsing_errors?: number; reasons?: Record<string, number>;
}
export interface Ratios { planted: number; detected: number; missed: number; false_positives: number; precision: number | null; recall: number | null }
export interface Quality {
  before: { overall: number | null; dimensions: Record<string, number | null> };
  after: { overall: number | null; dimensions: Record<string, number | null> };
  records_evaluated: number; duplicates_removed: number; records_excluded_from_dataset: number; rejected_all_kinds: number;
  linkage: { high_confidence: number; review_required: number; unmatched: number; total: number; high_confidence_pct: number | null };
  methodology: { key: string; label: string; definition: string }[];
}
export interface Summary {
  loaded: boolean; counts: Record<string, number>; quality: Quality | null;
  deidentification: { overall: Ratios; by_type: Record<string, Ratios>; notes_evaluated: number };
  pending_reviews: number; latest_run: number | null; running: boolean;
}
export interface GNode { id: string; type: string; label: string; props: Record<string, any>; is_new: boolean }
export interface GEdge { id: string; source: string; target: string; type: string; label: string; props: Record<string, any>; is_new: boolean }
export interface GraphData { nodes: GNode[]; edges: GEdge[]; truncated: number }
export interface NodeDetail { node: GNode; related: { id: string; label: string; relationship: string; explanation: string; verification_status: string | null }[]; related_total: number; source_refs: string[] }
export interface ReviewItem {
  id: number; status: string; classification: string; reason: string;
  evidence: { name_similarity: number; birth_date: string; phone: string };
  incoming: Card; candidate: Card;
}
export interface Card { patient_id: string; age_band?: string; observations?: number; conditions?: number; medications?: number; source_refs?: string[] }
export interface Finding { table: string; row: number; record_ref: string; field: string; category: string }
export interface Preview { metadata: any; data_dictionary: any[]; sample: Record<string, Record<string, any>[]>; findings: Finding[]; blocked: boolean }
