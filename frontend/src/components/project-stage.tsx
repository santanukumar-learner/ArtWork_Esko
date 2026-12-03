import type { ProjectStage } from "@/types";

const labels: Record<ProjectStage, string> = {
  submitted: "Submitted",
  in_review: "In design review",
  awaiting_product: "Awaiting Product approval",
  changes_requested: "Product requested changes",
  ready_for_design: "Ready for design",
  checklist_frozen: "Checklist frozen",
  proof_needs_review: "Proof needs attention",
  proof_checked: "Proof checked",
};

export function ProjectStageBadge({ stage = "submitted" }: { stage?: ProjectStage }) {
  return <span className={`project-stage project-stage-${stage}`}><span aria-hidden="true" />{labels[stage]}</span>;
}

export function projectDate(value: string) {
  if (!value) return "";
  const timestamp = new Date(value);
  if (Number.isNaN(timestamp.valueOf())) return value;
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "Asia/Kolkata" }).format(timestamp);
}
