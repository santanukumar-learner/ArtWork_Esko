"use client";

import { useMemo, useState, type FormEvent } from "react";
import { AlertTriangle, Check, ClipboardCheck, Download, FileText, Fingerprint, MapPin, MessageSquare, Pencil, ShieldCheck, X } from "lucide-react";
import type { Decision, Evidence, Project, RevisionConflict, RevisionQuestion, RevisionRow } from "@/types";
import { ArtworkViewer, type Mark } from "@/components/artwork-viewer";
import { Button, humanize, readable } from "@/components/ui";

type Tab = "changes" | "checklist" | "protected";
const decisions: Record<Decision, string> = { accept: "Accepted", edit: "Edited", reject: "Rejected", clarify: "Clarification requested" };
const rowIndicators = {
  accepted: { icon: Check, className: "item-success" },
  rejected: { icon: X, className: "item-muted" },
  needs_review: { icon: AlertTriangle, className: "item-warn" },
  ready: { icon: FileText, className: "" },
};
type SaveRow = (id: string, decision: Decision, target?: string, note?: string) => Promise<boolean>;
type SaveAnswer = (id: string, answer: string) => Promise<boolean>;

function approved(row: RevisionRow) {
  return row.status === "ready" && (row.decision === "accept" || row.decision === "edit");
}

function open(row: RevisionRow) {
  return row.decision !== "reject" && !approved(row);
}

function rowTarget(row: RevisionRow) {
  if (row.decision === "reject") return "Excluded from contract";
  return row.target === "" ? "Leave blank" : row.target ?? "Awaiting approved value";
}

export function EvidenceList({ items }: { items: Evidence[] }) {
  if (!items.length) return null;
  return <ul className="evidence-list">{items.map((item, index) => {
    const locator = item.sheet && item.cell ? `${item.sheet}!${item.cell}` :
      [item.panel, item.page ? `Page ${item.page}` : null].filter(Boolean).join(" · ");
    const provenance = [readable(item.source), item.method && humanize(item.method), item.bbox && `PDF points [${item.bbox.map((n) => n.toFixed(1)).join(", ")}]`].filter(Boolean).join(" · ");
    return <li key={`${item.id ?? "source"}-${index}`}>
      <MapPin size={15} aria-hidden="true" />
      <div><strong>{locator || "Source evidence"}</strong>
        {item.text && <p>{item.text}</p>}{provenance && <small className="evidence-provenance">{provenance}</small>}
        {item.note && <small>{item.note}</small>}
      </div>
    </li>;
  })}</ul>;
}

function SourceText({ value }: { value: unknown }) {
  const text = readable(value);
  return text ? <blockquote className="source-quote">{text}</blockquote> : null;
}

function ReviewRow({ row, save, busy }: { row: RevisionRow; busy: boolean; save: SaveRow }) {
  const [mode, setMode] = useState<"edit" | "clarify" | "reject" | null>(null);
  const [target, setTarget] = useState(row.target ?? "");
  const [note, setNote] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mode && await save(row.id, mode, mode === "edit" ? target : undefined, note.trim())) setMode(null);
  }
  return <div className="row-detail">
    <div className="detail-title">
      <div><span className="eyebrow">{row.category && row.category !== "explicit" ? `Indirect impact · ${humanize(row.category)}` : "Requested change"}</span><h3>{row.element}</h3></div>
      {row.status === "needs_review" && <span className="attention-label"><AlertTriangle size={13} /> Needs review</span>}
    </div>
    <dl className="change-values">
      <div><dt>Current value</dt><dd>{row.current ?? "Unconfirmed"}</dd></div>
      <div><dt>{row.decision === "reject" ? "Disposition" : approved(row) ? "Approved target" : "Requested value"}</dt><dd>{rowTarget(row)}</dd></div>
    </dl>
    <p className="detail-reason">{row.reason}</p>
    <SourceText value={row.source} />
    <EvidenceList items={row.evidence} />
    {Boolean(row.reference_evidence?.length) && <><h4 className="evidence-heading">Workbook evidence</h4><EvidenceList items={row.reference_evidence!} /></>}
    {row.decision && <p className="decision-note"><Fingerprint size={15} />{decisions[row.decision]}{row.note && ` · ${row.note}`}</p>}
    {mode ? <form className="detail-form" onSubmit={submit}>
      {mode === "edit" && <label>Approved value<input value={target} onChange={(event) => setTarget(event.target.value)} placeholder={row.action === "remove" ? "Leave blank" : "Enter the approved replacement"} /></label>}
      <label>{mode === "clarify" ? "Clarification needed" : "Reviewer reason"}<textarea rows={2} value={note} onChange={(event) => setNote(event.target.value)} required={mode !== "edit"} /></label>
      <div className="button-row"><Button type="submit" variant="primary" size="small" disabled={busy || (mode === "edit" && row.action !== "remove" && !target.trim())}>Save decision</Button><Button variant="ghost" size="small" onClick={() => setMode(null)}>Cancel</Button></div>
    </form> : <>
      {row.status === "needs_review" && row.decision !== "reject" && <p className="form-action-help">Use Edit to enter an approved value, or Clarify to request more information.</p>}
      <div className="button-row reviewer-actions">
        <Button variant="primary" size="small" disabled={busy || row.status === "needs_review" || approved(row)} onClick={() => void save(row.id, "accept")}><Check size={15} />Accept</Button>
        <Button size="small" disabled={busy} onClick={() => setMode("edit")}><Pencil size={14} />Edit</Button>
        <Button variant="ghost" size="small" disabled={busy} onClick={() => setMode("reject")}><X size={15} />Reject</Button>
        <Button variant="ghost" size="small" disabled={busy} onClick={() => setMode("clarify")}><MessageSquare size={14} />Clarify</Button>
      </div>
    </>}
  </div>;
}

function Checklist({ rows, onSelect }: { rows: RevisionRow[]; onSelect: (id: string) => void }) {
  return <div className="table-scroll" role="region" aria-label="Six-column brief table" tabIndex={0}><table className="data-table">
    <thead><tr>{["Element", "Current value on artwork", "New value", "Location on artwork", "Reason for change", "Source (email line or user answer)"].map(item => <th key={item} scope="col">{item}</th>)}</tr></thead>
    <tbody>{rows.map(row => <tr key={row.id}><td><button className="text-action" onClick={() => onSelect(row.id)}>{row.element}</button></td>
      <td>{row.current ?? "Unconfirmed"}</td><td>{rowTarget(row)}</td><td>{row.location}</td><td>{row.reason}</td><td className="preserve-text">{readable(row.source)}</td></tr>)}</tbody>
  </table></div>;
}

function Conflicts({ items, locate }: { items: RevisionConflict[]; locate: (id: string) => void }) {
  if (!items.length) return null;
  return <details className="review-alert" open><summary><AlertTriangle size={16} />Source conflicts<span className="pill">{items.length}</span></summary>
    <ul>{items.map((item) => <li key={item.id}>
      <p>{item.message ?? [readable(item.artwork), readable(item.reference)].filter(Boolean).join(" · ")}</p>
      <EvidenceList items={item.evidence ?? []} />
      <EvidenceList items={item.reference_evidence ?? []} />
      {item.row_ids?.[0] && <button className="text-action" type="button" onClick={() => locate(item.row_ids![0])}>Locate related change</button>}
    </li>)}</ul>
  </details>;
}

function QuestionItem({ item, save, busy }: { item: RevisionQuestion; busy: boolean; save: SaveAnswer }) {
  const [editing, setEditing] = useState(false);
  const [answer, setAnswer] = useState(item.answer ?? "");
  return <li><p className="font-semibold">{item.text ?? item.question}</p>{item.reason && <p>{item.reason}</p>}
    {item.source_url && /^https?:\/\//.test(item.source_url) && <a className="text-action" href={item.source_url} target="_blank" rel="noreferrer">{readable(item.source) || "Open source document"}</a>}
    {item.answer && <p className="decision-note"><Check size={15} />{item.answer}</p>}
    {editing ? <form className="detail-form" onSubmit={async (event) => { event.preventDefault(); if (answer.trim() && await save(item.id, answer.trim())) setEditing(false); }}>
      <label>Reviewer answer<textarea rows={2} value={answer} onChange={(event) => setAnswer(event.target.value)} required /></label>
      <div className="button-row"><Button type="submit" variant="primary" size="small" disabled={busy || !answer.trim()}>Save answer</Button><Button variant="ghost" size="small" onClick={() => setEditing(false)}>Cancel</Button></div>
    </form> : <button type="button" className="text-action" onClick={() => setEditing(true)}>{item.answer ? "Edit answer" : "Answer question"}</button>}
  </li>;
}

export function RevisionPanel({ project, busy, save, answerQuestion, acceptReady, approve, openProof }: {
  project: Project; busy: boolean;
  save: SaveRow; answerQuestion: SaveAnswer;
  acceptReady: () => void; approve: () => void; openProof: () => void;
}) {
  const { rows, questions, conflicts, protected: protectedElements } = project.revision;
  const [selectedId, select] = useState(rows[0]?.id ?? "");
  const [tab, setTab] = useState<Tab>("changes");
  const [filter, setFilter] = useState<"all" | "pending" | "reviewed">("all");
  const visible = rows.filter(row => filter === "all" || (filter === "pending" && open(row)) || (filter === "reviewed" && !open(row)));
  const selected = visible.find((row) => row.id === selectedId) ?? visible[0];
  const chosenProtected = protectedElements.find((item, index) => (item.id ?? `protected-${index}`) === selectedId);
  const currentContract = project.contracts.at(-1);
  const sentToProduct = project.submitted_by === "product";
  const productReview = project.product_reviews?.at(-1);
  const awaitingProduct = productReview?.state === "pending";
  const productAccepted = productReview?.state === "accepted";
  const readyCount = rows.filter((row) => row.status === "ready" && !row.decision && row.target !== null).length;
  const openCount = currentContract?.rows.filter(open).length;
  const marks = useMemo<Mark[]>(() => tab === "protected" ? protectedElements.map((evidence, index) => ({
    id: evidence.id ?? `protected-${index}`, label: humanize(evidence.field ?? evidence.panel ?? "Protected artwork"), evidence,
  })) : rows.flatMap((row) => row.evidence.map(evidence => ({
    id: row.id, label: row.element, evidence, tone: row.status === "needs_review" ? "amber" : approved(row) ? "green" : undefined,
  }))), [tab, protectedElements, rows]);
  const base = `/api/projects/${project.id}`;

  return <>
    <div className="section-heading">
      <div><span className="eyebrow">Revision assistant</span><h1>{project.name}</h1>
        <p>{sentToProduct ? "Check each requested change against the artwork, then send the brief to Product for approval." :
          "Check each requested change against the artwork, then freeze the checklist for proof review."}</p></div>
      <div className="button-row">
        {currentContract && <a className="button button-outline" href={`${base}/exports/brief.pdf?contract_version=${currentContract.version}`}><Download size={16} /> Brief PDF</a>}
        {readyCount > 0 && <Button onClick={acceptReady} disabled={busy}><Check size={16} />Accept ready rows ({readyCount})</Button>}
        <Button variant="primary" onClick={approve} disabled={busy || !rows.some(approved) || (sentToProduct && (awaitingProduct || productAccepted))}>
          <ClipboardCheck size={17} />{busy ? "Working…" : sentToProduct ? "Send for Product approval" : currentContract ? "Freeze new version" : "Freeze checklist"}
        </Button>
      </div>
    </div>
    {project.submitted_by === "product" && <details className="white-panel handoff-source">
      <summary>Product Team change email</summary>
      <p className="handoff-email">{project.email}</p>
    </details>}
    {sentToProduct && productReview && !productAccepted && <div className="banner banner-hold" role="status">
      <MessageSquare size={17} aria-hidden="true" /><span>{awaitingProduct ? `Review ${productReview.number} is awaiting Product approval.` :
        productReview.state === "changes_requested" ? "Product requested changes. Discuss them in Project chat and send the updated brief." :
          "The brief changed after it was sent. Send the updated version for Product approval."}</span>
    </div>}
    {currentContract && <div className="contract-banner"><ShieldCheck size={19} /><div>
      <strong>Checklist v{currentContract.version} frozen</strong>
      <span>{productAccepted ? `Accepted by Product · ${productReview.decided_by}` : `${currentContract.rows.length} rows · ${openCount} open`}</span>
    </div>{(!sentToProduct || productAccepted) && <Button size="small" onClick={openProof}>Open proof checker</Button>}</div>}
    <div className="work-tabs" aria-label="Revision views">
      {([["changes", "Changes", rows.length], ["checklist", "Six-column brief"], ["protected", "Protected elements", protectedElements.length]] as const).map(([key, label, total]) =>
        <button key={key} className={tab === key ? "work-tab work-tab-active" : "work-tab"} type="button" onClick={() => setTab(key)} aria-pressed={tab === key}>{label}{total !== undefined && <span>{total}</span>}</button>)}
    </div>
    {tab === "checklist" ? <div className="white-panel"><Checklist rows={rows} onSelect={(id) => { select(id); setTab("changes"); }} /></div> : <div className="review-grid">
      <ArtworkViewer src={`${base}/original.pdf`} pages={project.original.pages} label="Original artwork" filename={project.original.filename} marks={marks} selected={tab === "protected" ? selectedId : selected?.id} onSelect={(id) => { select(id); setFilter("all"); }} />
      {tab === "changes" ? <section className="inspector" aria-label="Revision findings">
        <div className="inspector-heading"><div><h2>Change brief</h2><span>{rows.length} {rows.length === 1 ? "change" : "changes"} · {rows.filter(open).length} open</span></div>
          <select value={filter} aria-label="Filter change rows" onChange={(event) => setFilter(event.target.value as typeof filter)}><option value="all">All rows</option><option value="pending">Open</option><option value="reviewed">Reviewed</option></select>
        </div>
        <div className="item-list" role="list">{visible.map((row) => {
          const state = row.decision === "reject" ? "rejected" : approved(row) ? "accepted" : row.status;
          const { icon: Icon, className } = rowIndicators[state];
          return <div role="listitem" key={row.id}>
            <button type="button" className={`item-button ${row.id === selected?.id ? "item-active" : ""}`} onClick={() => select(row.id)} aria-pressed={row.id === selected?.id}>
              <span className={`item-icon ${className}`}><Icon size={15} aria-hidden="true" /></span>
              <span className="min-w-0"><strong>{row.element}</strong><small>{row.location || "Location requires review"}</small></span>
              <span className="item-meta">{row.decision ? decisions[row.decision] : row.status === "needs_review" ? "Needs review" : "Ready"}</span>
            </button>
          </div>;
        })}</div>
        {!visible.length && <p className="empty-inline">No rows in this view.</p>}
        {selected && <ReviewRow key={`${selected.id}-${selected.decision ?? ""}-${selected.target ?? ""}`} row={selected} busy={busy} save={save} />}
      </section> : <section className="inspector" aria-label="Protected artwork">
        <div className="inspector-heading"><div><h2>Protected elements</h2><span>{protectedElements.length} located on the original</span></div></div>
        <div className="item-list">{protectedElements.map((item, index) => {
          const id = item.id ?? `protected-${index}`;
          return <button type="button" key={id} className={`item-button ${id === selectedId ? "item-active" : ""}`} onClick={() => select(id)} aria-pressed={id === selectedId}>
            <span className="item-icon"><ShieldCheck size={16} /></span><span><strong>{item.text || humanize(item.field ?? "Artwork element")}</strong><small>{item.panel}</small></span></button>;
        })}</div>
        {chosenProtected && <div className="row-detail"><EvidenceList items={[chosenProtected]} /></div>}
        {!protectedElements.length && <p className="empty-inline">No protected regions were located.</p>}
      </section>}
    </div>}
    <div className="revision-notes">
      <Conflicts items={conflicts} locate={(id) => { select(id); setFilter("all"); setTab("changes"); }} />
      {questions.length > 0 && <details className="review-alert" open><summary><MessageSquare size={16} />Reviewer questions<span className="pill">{questions.filter((item) => !item.answer).length} open</span></summary>
        <ul>{questions.map((item) => <QuestionItem key={item.id} item={item} busy={busy} save={answerQuestion} />)}</ul>
      </details>}
    </div>
  </>;
}

