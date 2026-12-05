"use client";

import { useId, useRef, useState, type FormEvent } from "react";
import { FileCheck2, FileUp, RotateCcw, Send, X } from "lucide-react";
import { Button, cn, useClientReady } from "@/components/ui";

export function FileDrop({ label, detail, accept, file, change, optional }: {
  label: string; detail: string; accept: string; file: File | null; change: (file: File | null) => void; optional?: boolean;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  return <div className="form-field">
    <label htmlFor={id}>{label}{optional && <span className="optional">Optional</span>}</label>
    <div className={cn("file-drop", dragging && "file-drop-active", file && "file-drop-loaded")}
      onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={(event) => { event.preventDefault(); setDragging(false); change(event.dataTransfer.files[0] ?? null); }}>
      <input ref={input} className="sr-only" type="file" id={id} accept={accept} onChange={(event) => change(event.target.files?.[0] ?? null)} tabIndex={-1} />
      <div className="drop-icon">{file ? <FileCheck2 size={19} /> : <FileUp size={19} />}</div>
      <div className="min-w-0"><button className="text-action" type="button" onClick={() => input.current?.click()}>{file ? file.name : "Choose or drop a file"}</button><small>{detail}</small></div>
      {file && <Button variant="ghost" size="icon" className="ml-auto" aria-label={`Remove ${label.toLowerCase()}`} onClick={() => { change(null); if (input.current) input.current.value = ""; }}><X size={16} /></Button>}
    </div>
  </div>;
}

export function ProjectForm({ busy, create, handoff = false }: { busy: boolean; create: (payload: FormData) => void; handoff?: boolean }) {
  const ready = useClientReady();
  const [name, setName] = useState("");
  const [country, setCountry] = useState("US");
  const [email, setEmail] = useState("");
  const [artwork, setArtwork] = useState<File | null>(null);
  const [workbook, setWorkbook] = useState<File | null>(null);
  const hasRequiredSources = Boolean(artwork && email.trim());
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!artwork || !email.trim()) return;
    const payload = new FormData();
    if (name.trim()) payload.append("name", name.trim());
    payload.append("country", country);
    payload.append("artwork", artwork);
    payload.append("email", email);
    if (workbook) payload.append("workbook", workbook);
    create(payload);
  }
  return <form method="post" onSubmit={submit} aria-busy={!ready || busy}><fieldset className="workflow-form" disabled={!ready}>
    <div className="form-pair">
      <div className="form-field"><label htmlFor="project-name">Project name<span className="optional">Optional</span></label><input id="project-name" placeholder="e.g. Spring label update" value={name} onChange={(event) => setName(event.target.value)} /></div>
      <div className="form-field"><label htmlFor="market-code">Market code</label><input id="market-code" value={country} onChange={(event) => setCountry(event.target.value.toUpperCase())} title="Use a two-letter country code such as US." maxLength={2} pattern="[A-Z]{2}" required /></div>
    </div>
    <FileDrop label="Original artwork" detail="Packaging artwork (.pdf)" file={artwork} change={setArtwork} accept=".pdf,application/pdf" />
    <div className="form-field">
      <label htmlFor="change-email">Change request email</label>
      <textarea id="change-email" aria-describedby="change-email-hint" rows={7} maxLength={24000} placeholder="Paste the email describing the requested changes" value={email} onChange={(event) => setEmail(event.target.value)} required />
      <small id="change-email-hint" className="form-action-help">For exact text edits, put the current and new artwork wording in quotation marks.</small>
    </div>
    <FileDrop label="Reference content sheet" detail="Excel workbook (.xlsx)" file={workbook} change={setWorkbook} accept=".xlsx" optional />
    <div className="form-actions">
      {!hasRequiredSources && <p className="form-action-help">Add the original PDF and change email to continue.</p>}
      <Button variant="primary" type="submit" disabled={busy || !hasRequiredSources}>
        {busy ? <RotateCcw size={16} className="animate-spin" /> : handoff ? <Send size={16} /> : <FileCheck2 size={17} />}
        {handoff ? (busy ? "Sending to Design Team" : "Send to Design Team") : (busy ? "Analyzing sources" : "Analyze artwork")}
      </Button>
    </div>
  </fieldset></form>;
}

