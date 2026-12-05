"use client";

import { useMemo, useState, type FormEvent } from "react";
import { ArrowLeftRight, CircleCheck, CircleHelp, Download, FilePlus2, Files, FlaskConical, ShieldCheck, TriangleAlert } from "lucide-react";
import type { Contract, Finding, Project, Proof, Release, ResultState } from "@/types";
import { ArtworkViewer, type Mark } from "@/components/artwork-viewer";
import { FileDrop } from "@/components/forms";
import { EvidenceList } from "@/components/revision-panel";
import { Button, humanize, readable, resultLabels, resultStates, StateBadge } from "@/components/ui";

type DemoVariant = "a" | "b";
const categoryLabels: Record<string, string> = {
  contract: "Revision contract",
  protected: "Protected artwork",
  company: "Company rule",
  regulatory: "Regulatory check",
  industry_standard: "Industry standard",
  visual: "Visual comparison",
  specification: "Product specification",
};

function category(finding: Finding) {
  return finding.category ? categoryLabels[finding.category] ?? humanize(finding.category) : undefined;
}

function ProofForm({ contracts, isDemo, busy, verify, demo, release, changeRelease, contractVersion, changeContract }: {
  contracts: Contract[]; isDemo?: boolean; busy: boolean; verify: (data: FormData) => void; demo: (variant: DemoVariant) => void;
  release: Release; changeRelease: (release: Release) => void; contractVersion: number; changeContract: (version: number) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [rulebook, setRulebook] = useState<File | null>(null);
  const [specifications, setSpecifications] = useState<File | null>(null);
  const [regulations, setRegulations] = useState<File | null>(null);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    const data = new FormData();
    data.append("proof", file);
    data.append("release", release);
    data.append("contract_version", String(contractVersion));
    if (rulebook) data.append("rulebook", rulebook);
    if (specifications) data.append("specifications", specifications);
    if (regulations) data.append("regulations", regulations);
    verify(data);
  }
  return <form className="workflow-form proof-form" onSubmit={submit}>
    <div className="form-pair">
      <div className="form-field"><label htmlFor="checklist-version">Frozen checklist</label>
        <select id="checklist-version" value={contractVersion} onChange={(event) => changeContract(Number(event.target.value))}>
          {[...contracts].reverse().map((contract) => <option key={contract.version} value={contract.version}>Version {contract.version}</option>)}
        </select>
      </div>
      <div className="form-field"><label htmlFor="release-stage">Verification stage</label>
        <select id="release-stage" value={release} onChange={(event) => changeRelease(event.target.value as Release)}>
          <option value="interim">Interim proof</option><option value="final">Final print release</option>
        </select>
      </div>
    </div>
    <FileDrop label="Revised proof" detail="Revised packaging artwork (.pdf)" file={file} change={setFile} accept=".pdf,application/pdf" />
    <details className="inline-details">
      <summary>Additional compliance sources</summary>
      <div className="detail-inputs">
        <FileDrop label="Company rulebook" detail="Versioned rulebook (.json)" file={rulebook} change={setRulebook} accept=".json,application/json" optional />
        <FileDrop label="Approved specifications" detail="Reference workbook (.xlsx)" file={specifications} change={setSpecifications} accept=".xlsx" optional />
        <FileDrop label="Regulatory evidence" detail="Official source document (.pdf)" file={regulations} change={setRegulations} accept=".pdf,application/pdf" optional />
      </div>
    </details>
    <div className="form-actions">
      {!file && <p className="form-action-help">Upload the revised PDF to verify it against the checklist.</p>}
      <Button variant="primary" type="submit" disabled={!file || busy}><ShieldCheck size={17} />{busy ? "Checking proof…" : "Verify proof"}</Button>
    </div>
    {isDemo && <div className="demo-proof-actions"><span><FlaskConical size={16} />Synthetic test proofs</span>
      <Button size="small" onClick={() => demo("a")} disabled={busy}>Check proof A</Button>
      <Button size="small" onClick={() => demo("b")} disabled={busy}>Check proof B</Button>
    </div>}
  </form>;
}

function ProofSummary({ proof }: { proof: Proof }) {
  const presentation = {
    BLOCKED: { label: "Blocked", icon: TriangleAlert, style: "summary-blocked" },
    REVIEW_REQUIRED: { label: "Review required", icon: CircleHelp, style: "summary-review" },
    READY_FOR_SIGN_OFF: { label: "Ready for sign-off", icon: CircleCheck, style: "summary-ready" },
  }[proof.readiness] ?? { label: humanize(proof.readiness), icon: ShieldCheck, style: "" };
  const ReadinessIcon = presentation.icon;
  return <><div className="proof-summary">
    <div className={`summary-readiness ${presentation.style}`}><ReadinessIcon size={20} aria-hidden="true" /><div><strong>{presentation.label}</strong><span>{proof.release === "final" ? "Final print release" : "Interim proof"} · Checklist v{proof.contract_version}</span></div></div>
    {resultStates.map((state) => <div className="summary-stat" key={state}><strong>{proof.counts[state] ?? proof.findings.filter((finding) => finding.state === state).length}</strong><StateBadge state={state} /></div>)}
  </div>
    {proof.review_scope === "requested" && <p className="proof-handoff-note">This result covers the approved request and any supplied checks.</p>}
    {proof.final_print_hold && <div className="banner banner-hold"><TriangleAlert size={17} /><span><strong>Final print release on hold.</strong> The barcode and approved GTIN still need verification.</span></div>}
  </>;
}

function FindingDetail({ finding, busy, save }: { finding: Finding; busy: boolean; save?: (decision: string, note?: string) => void }) {
  const [note, setNote] = useState(finding.reviewer_note ?? "");
  const [decision, setDecision] = useState(finding.reviewer_decision ?? "");
  return <div className="row-detail">
    <div className="detail-title"><div><span className="eyebrow">{[category(finding), finding.id, humanize(finding.severity)].filter(Boolean).join(" · ")}</span><h3>{finding.element}</h3></div><StateBadge state={finding.state} /></div>
    <dl className="change-values"><div><dt>Expected</dt><dd>{finding.expected === "" ? "Blank" : finding.expected ?? "Unavailable"}</dd></div><div><dt>Observed</dt><dd>{finding.observed === "" ? "Blank" : finding.observed ?? "Unavailable"}</dd></div></dl>
    <p className="detail-reason">{finding.reason}</p>
    {finding.ai_observation && <div className="source-quote"><strong>Model observation</strong><p>{finding.ai_observation.observation}</p><p>{finding.ai_observation.reason}</p><small>{finding.ai_observation.model} · Page {finding.ai_observation.page}</small></div>}
    {(readable(finding.source) || finding.source_url) && <blockquote className="source-quote">{readable(finding.source)}
      {finding.source_url && /^https?:\/\//.test(finding.source_url) && <a className="source-link" href={finding.source_url} target="_blank" rel="noreferrer">Open source document</a>}
    </blockquote>}
    {finding.evidence?.length > 0 && <><h4 className="evidence-heading">Proof evidence</h4><EvidenceList items={finding.evidence} /></>}
    {Boolean(finding.original_evidence?.length) && <><h4 className="evidence-heading">Original evidence</h4><EvidenceList items={finding.original_evidence!} /></>}
    {finding.reviewer_decision && <p className="decision-note"><CircleCheck size={15} />{humanize(finding.reviewer_decision)} recorded{finding.reviewer_note && ` · ${finding.reviewer_note}`}</p>}
    {save ? <form className="detail-form" onSubmit={(event) => { event.preventDefault(); if (decision) save(decision, note); }}>
      <label>Reviewer decision<select value={decision} onChange={(event) => setDecision(event.target.value)}><option value="">Pending</option><option value="accept">Accept finding</option><option value="reject">Reject finding</option><option value="clarify">Request clarification</option></select></label>
      <label>Reviewer note<input value={note} onChange={(event) => setNote(event.target.value)} /></label>
      <Button type="submit" size="small" disabled={busy || !decision}>Save finding decision</Button>
    </form> : null}
  </div>;
}

function Comparison({ project, proof, busy, saveFinding }: { project: Project; proof: Proof; busy: boolean; saveFinding?: (proofId: string, findingId: string, decision: string, note?: string) => void }) {
  const [filter, setFilter] = useState<ResultState | "all">("all");
  const [selected, select] = useState(proof.findings.find((item) => item.state === "FAIL")?.id ?? proof.findings[0]?.id ?? "");
  const selectedFinding = proof.findings.find((item) => item.id === selected);
  const marks = useMemo(() => {
    const result: { original: Mark[]; revised: Mark[] } = { original: [], revised: [] };
    for (const item of proof.findings) {
      const tone = item.state === "FAIL" ? "red" : item.state === "PASS" ? "green" : "amber";
      for (const evidence of item.evidence ?? []) result.revised.push({ id: item.id, label: item.element, evidence, tone });
      for (const evidence of item.original_evidence ?? []) result.original.push({ id: item.id, label: item.element, evidence, tone });
    }
    return result;
  }, [proof.findings]);
  const visible = proof.findings.filter((item) => filter === "all" || item.state === filter);
  function locate(id: string) {
    if (!visible.some((finding) => finding.id === id)) setFilter("all");
    select(id);
  }
  return <>
    <ProofSummary proof={proof} />
    <div className="review-grid proof-grid">
      <div className="comparison-view">
        <ArtworkViewer compact src={`/api/projects/${project.id}/original.pdf`} filename={project.original.filename} label="Original artwork" pages={project.original.pages} marks={marks.original} selected={selected} onSelect={locate} />
        <ArtworkViewer compact src={`/api/projects/${project.id}/proofs/${proof.id}.pdf`} filename={proof.filename} label="Revised artwork" pages={proof.pages} marks={marks.revised} selected={selected} onSelect={locate} />
      </div>
      <section className="inspector" aria-label="Verification findings">
        <div className="inspector-heading"><div><h2>Verification findings</h2><span>{proof.findings.length} recorded findings</span></div>
          <select value={filter} aria-label="Filter verification findings" onChange={(event) => {
            const next = event.target.value as typeof filter;
            setFilter(next);
            if (next !== "all" && selectedFinding?.state !== next) select(proof.findings.find((item) => item.state === next)?.id ?? "");
          }}>
            <option value="all">All findings</option>{resultStates.map((state) => <option key={state} value={state}>{resultLabels[state]}</option>)}
          </select>
        </div>
        <div className="item-list" role="list">{visible.map((item) => <div key={item.id} role="listitem">
          <button type="button" className={`item-button ${item.id === selected ? "item-active" : ""}`} onClick={() => select(item.id)} aria-pressed={item.id === selected}>
            <span><strong>{item.element}</strong><small>{[category(item), item.id, humanize(item.severity)].filter(Boolean).join(" · ")}</small></span>
            <StateBadge state={item.state} />
          </button>
        </div>)}</div>
        {!visible.length && <p className="empty-inline">No findings in this view.</p>}
        {selectedFinding && <FindingDetail key={`${selectedFinding.id}-${selectedFinding.reviewer_decision ?? ""}-${selectedFinding.reviewer_note ?? ""}`} finding={selectedFinding} busy={busy}
          save={saveFinding ? (decision, note) => saveFinding(proof.id, selectedFinding.id, decision, note) : undefined} />}
      </section>
    </div>
  </>;
}

export function ProofPanel({ project, busy, verify, demo, openRevision, saveFinding }: {
  project: Project; busy: boolean; verify: (data: FormData) => void;
  demo: (variant: DemoVariant, release: Release, contractVersion: number) => void; openRevision: () => void;
  saveFinding?: (proofId: string, findingId: string, decision: string, note?: string) => void;
}) {
  const [formOpen, setFormOpen] = useState(!project.proofs.length);
  const [release, setRelease] = useState<Release>("interim");
  const [version, setVersion] = useState(project.contracts.at(-1)?.version ?? 0);
  const [proofId, setProofId] = useState("");
  const proof = project.proofs.find((item) => item.id === proofId) ?? project.proofs.at(-1);
  const base = `/api/projects/${project.id}`;
  const handoff = project.submitted_by === "product";
  const review = project.product_reviews?.at(-1);
  const contracts = handoff ? project.contracts.filter((contract) => review?.state === "accepted" && contract.version === review.contract_version) : project.contracts;
  const selectedVersion = contracts.some((contract) => contract.version === version) ? version : contracts.at(-1)?.version ?? 0;
  return <>
    <div className="section-heading">
      <div><span className="eyebrow">Compliance checker</span><h1>Verify a revised proof</h1><p>{project.name}</p></div>
      <div className="button-row">
        {proof && <a className="button button-outline" href={`${base}/exports/compliance.pdf?proof_id=${proof.id}`}><Download size={16} />Compliance PDF</a>}
        {Boolean(contracts.length) && <Button variant="primary" aria-expanded={formOpen} onClick={() => setFormOpen(!formOpen)}><FilePlus2 size={17} />{formOpen ? "Hide proof intake" : "Add a proof"}</Button>}
      </div>
    </div>
    {!contracts.length ? <div className="empty-state"><CircleHelp size={28} />
      <h2>{handoff ? "Product approval is needed" : "A frozen checklist is needed"}</h2>
      <p>{handoff ? "Product Team must accept the current change brief before you can verify a proof." :
        "Review the change brief and freeze a version before verifying artwork."}</p>
      <Button variant="primary" onClick={openRevision}>Review the change brief</Button>
    </div> : formOpen && <section className="white-panel intake-panel proof-intake">
        <div className="intake-title"><Files size={20} /><h2>Upload revised proof</h2></div>
        {handoff && <p className="proof-handoff-note">Product Team can open the revised {project.revision.scope === "requested" ? "artwork" : "carton"} and report after verification.</p>}
        <ProofForm contracts={contracts} isDemo={project.demo} busy={busy} verify={(data) => { setProofId(""); verify(data); }}
          demo={(variant) => { setProofId(""); demo(variant, release, selectedVersion); }}
          release={release} changeRelease={setRelease} contractVersion={selectedVersion} changeContract={setVersion} />
      </section>}
      {proof && <>
        <div className="proof-selector"><ArrowLeftRight size={18} /><strong>Artwork comparison</strong><select aria-label="Select verification run" value={proof.id} onChange={(event) => setProofId(event.target.value)}>
          {[...project.proofs].reverse().map((item) => <option key={item.id} value={item.id}>{item.filename} · v{item.contract_version} · {item.release === "final" ? "Final" : "Interim"}</option>)}
        </select></div>
        <Comparison key={proof.id} project={project} proof={proof} busy={busy} saveFinding={saveFinding} />
      </>}
  </>;
}

