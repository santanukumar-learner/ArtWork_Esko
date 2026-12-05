"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  BookOpen, ChevronRight, ClipboardCheck, FileCheck2, FileSearch, Files, FolderOpen, History, House, MessageCircle, Plus,
  RefreshCw, ScanLine, Search, ShieldCheck, TriangleAlert,
} from "lucide-react";
import { ProjectForm } from "@/components/forms";
import { DesignChatInbox } from "@/components/design-chat-inbox";
import { ProjectStageBadge, projectDate } from "@/components/project-stage";
import { RevisionPanel } from "@/components/revision-panel";
import { ProofPanel } from "@/components/proof-panel";
import { TeamSignOut } from "@/components/team-login";
import { ApiError, api, Button, cn, humanize, json, readable } from "@/components/ui";
import { designProjectQuery, teams } from "@/teams";
import type { Decision, Project, ProjectSummary, Release, ReviewCase, Rules } from "@/types";

type View = "dashboard" | "new" | "revision" | "chat" | "proof" | "reports" | "rules" | "history";
const links = [
  { id: "dashboard", label: "Overview", shortLabel: "Overview", icon: House },
  { id: "new", label: "New project", shortLabel: "New", icon: Plus },
  { id: "chat", label: "Project chat", shortLabel: "Chat", icon: MessageCircle },
  { id: "revision", label: "Revision assistant", shortLabel: "Brief", icon: FileSearch },
  { id: "proof", label: "Compliance checker", shortLabel: "Proof", icon: ShieldCheck },
  { id: "reports", label: "Evidence & reports", shortLabel: "Reports", icon: Files },
  { id: "rules", label: "Rulebook", shortLabel: "Rules", icon: BookOpen },
  { id: "history", label: "Review history", shortLabel: "History", icon: History },
] as const;

function Sidebar({ view, project, navigate }: { view: View; project: Project | null; navigate: (view: View) => void }) {
  function item({ id, icon: Icon, label, shortLabel }: typeof links[number]) {
    return <button type="button" key={id} className={cn("nav-link", view === id && "nav-selected")} aria-current={view === id ? "page" : undefined}
      aria-label={label} title={label} onClick={() => navigate(id)}>
      <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
      <span className="nav-link-label">{label}</span><span className="nav-link-compact">{shortLabel}</span>
    </button>;
  }
  return <aside className="sidebar">
    <button className="brand" type="button" onClick={() => navigate("dashboard")} aria-label="ArtworkIQ overview">
      <span className="brand-mark"><ScanLine size={22} strokeWidth={2.2} /></span><span>ArtworkIQ<small>DESIGN TEAM</small></span>
    </button>
    <nav className="navigation" aria-label="Workspace">
      <div className="nav-group"><div className="nav-label">Workspace</div>{links.slice(0, 3).map(item)}</div>
      <div className="nav-group"><div className="nav-label">Review</div>{links.slice(3, 6).map(item)}</div>
      <div className="nav-group"><div className="nav-label">Reference</div>{links.slice(6).map(item)}</div>
    </nav>
    {project && <div className="sidebar-project"><FolderOpen size={17} /><span><small>Active project</small><strong title={project.name}>{project.name}</strong></span></div>}
    <div className="sidebar-footer"><span className="connection-dot" /><span>Local workspace</span></div>
  </aside>;
}

function Dashboard({ projects, busy, refreshing, startDemo, newProject, refresh, open }: {
  projects: ProjectSummary[]; busy: boolean; refreshing: boolean; startDemo: () => void; newProject: () => void;
  refresh: () => void; open: (id: string) => void;
}) {
  const [view, setView] = useState<"all" | "product">("all");
  const [query, setQuery] = useState("");
  const incoming = projects.filter((project) => project.submitted_by === "product");
  const searchTerm = query.trim().toLowerCase();
  const visible = (view === "product" ? incoming : projects).filter(({ name, original }) =>
    !searchTerm || name.toLowerCase().includes(searchTerm) || original?.filename?.toLowerCase().includes(searchTerm));
  const emptyTitle = refreshing ? "Loading projects…" : searchTerm ? "No matching projects" : view === "product" ? "No Product Team requests yet" : "No projects yet";
  const emptyHint = refreshing ? null : searchTerm ? "Try another project name or artwork filename." :
    view === "product" ? "Requests sent by the Product Team will appear here." : "Create a project or open the example below to start.";

  return <>
    <div className="section-heading overview-heading"><div><h1>Design dashboard</h1><p>Open a project to prepare its change brief or check a revised proof.</p></div>
      <Button variant="primary" onClick={newProject}><Plus size={18} /> New project</Button>
    </div>
    <section className="design-queue white-panel" aria-labelledby="design-queue-heading" aria-busy={refreshing}>
      <div className="design-queue-heading">
        <h2 id="design-queue-heading">Design queue</h2>
        <Button variant="outline" size="icon" title="Refresh projects" aria-label="Refresh projects" disabled={busy || refreshing} onClick={refresh}>
          <RefreshCw size={15} className={refreshing ? "animate-spin" : undefined} aria-hidden="true" />
        </Button>
      </div>
      <div className="queue-controls">
        <div className="queue-filters" role="group" aria-label="Filter projects">
          <Button size="small" variant={view === "all" ? "selected" : "ghost"} aria-pressed={view === "all"} onClick={() => setView("all")}>All projects <span>{projects.length}</span></Button>
          <Button size="small" variant={view === "product" ? "selected" : "ghost"} aria-pressed={view === "product"} onClick={() => setView("product")}>From Product Team <span>{incoming.length}</span></Button>
        </div>
        <label className="queue-search">
          <Search size={16} aria-hidden="true" />
          <span className="sr-only">Search design projects</span>
          <input type="search" placeholder="Search projects" value={query} onChange={(event) => setQuery(event.target.value)} />
        </label>
      </div>
      {visible.length ? <div className="project-table design-queue-table">
        <div className="design-queue-columns" aria-hidden="true">
          <span>Project</span><span className="design-queue-source">Source</span><span>Review status</span><span>Created</span>
        </div>
        {visible.map((item) => <button type="button" className="project-row" key={item.id} onClick={() => open(item.id)} disabled={busy}>
        <span className="project-icon"><FolderOpen size={19} aria-hidden="true" /></span>
        <span className="project-name"><strong title={item.name}>{item.name}</strong><small title={item.original?.filename}>{item.original?.filename}</small></span>
        <span className="design-queue-source">{item.submitted_by === "product" ? "Product Team" : item.demo ? "Example" : "Design Team"}</span>
        <ProjectStageBadge stage={item.status} />
        <time className="project-row-date" dateTime={item.created_at}>{projectDate(item.created_at)}</time>
        <ChevronRight size={16} aria-hidden="true" />
      </button>)}</div> : <div className="queue-empty" role="status">
        <span className="project-icon">{searchTerm ? <Search size={20} aria-hidden="true" /> : <FolderOpen size={20} aria-hidden="true" />}</span>
        <strong>{emptyTitle}</strong>
        {emptyHint && <p>{emptyHint}</p>}
      </div>}
    </section>
    <section className="design-demo white-panel" aria-labelledby="design-demo-heading">
      <span className="team-tile-icon"><FileSearch size={22} aria-hidden="true" /></span>
      <div><h2 id="design-demo-heading">Example project</h2><p>Try an artwork revision and compare two sample proofs.</p></div>
      <Button variant="outline" onClick={startDemo} disabled={busy}><FileCheck2 size={17} aria-hidden="true" />Open Berry Crunch demo</Button>
    </section>
  </>;
}

function Reports({ project }: { project: Project }) {
  const base = `/api/projects/${project.id}/exports`;
  const contract = project.contracts.at(-1);
  const proof = project.proofs.at(-1);
  const options = [
    { title: "Revision brief", detail: contract ? `Frozen checklist v${contract.version}` : "Freeze a checklist to export the brief.", href: contract && `${base}/brief.pdf?contract_version=${contract.version}`, format: "PDF" },
    { title: "Revision brief data", detail: contract ? `Six-column checklist v${contract.version}` : "Freeze a checklist to export the brief.", href: contract && `${base}/brief.csv?contract_version=${contract.version}`, format: "CSV" },
    { title: "Revision contract", detail: contract ? `Verification contract v${contract.version}` : "Freeze a checklist to export the contract.", href: contract && `${base}/contract.json?contract_version=${contract.version}`, format: "JSON" },
    { title: "Compliance report", detail: proof?.filename ?? "Verify a revised proof to export its findings.", href: proof && `${base}/compliance.pdf?proof_id=${proof.id}`, format: "PDF" },
    { title: "Audit record", detail: "Project provenance, changes and reviewer decisions", href: `${base}/audit.json`, format: "JSON" },
    { title: "Review casebook", detail: "Documented reviewer corrections and decisions", href: `${base}/casebook.pdf`, format: "PDF" },
  ];
  return <><div className="section-heading"><div><span className="eyebrow">Project documents</span><h1>Evidence &amp; reports</h1><p>{project.name}</p></div></div>
    <section className="white-panel"><div className="project-table">{options.map((option) => <div className="export-row" key={option.title}>
      <span className="project-icon"><Files size={18} /></span><span className="project-name"><strong>{option.title}</strong><small>{option.detail}</small></span>
      {option.href ? <a className="button button-outline button-small" href={option.href}>Download {option.format}</a> : <span className="pill">Pending</span>}
    </div>)}</div></section>
    <section className="white-panel source-record"><h2>Source files</h2>
      <dl><div><dt>Original artwork</dt><dd>{project.original.filename}</dd></div>
        <div><dt>File SHA-256</dt><dd className="hash">{project.original.sha256}</dd></div>
        {project.workbook && <div><dt>Reference workbook</dt><dd>{project.workbook.filename}{project.workbook.status && ` · ${project.workbook.status}`}</dd></div>}
        {project.workbook?.sha256 && <div><dt>Workbook SHA-256</dt><dd className="hash">{project.workbook.sha256}</dd></div>}</dl>
    </section>
  </>;
}

function Rulebook({ rules }: { rules: Rules | null }) {
  return <><div className="section-heading"><div><span className="eyebrow">Reference library</span><h1>Rulebook</h1><p>{rules?.kind ? humanize(rules.kind) : "Company rules"} for proof verification. Open a regulatory finding to see its official source.</p></div>
    {rules && <span className="pill">Version {rules.version}</span>}</div>
    {!rules ? <div className="empty-state"><BookOpen size={25} /><p>Loading rulebook…</p></div> : <div className="white-panel table-scroll" role="region" aria-label="Rulebook table" tabIndex={0}>
      <table className="data-table"><thead><tr>{["Rule", "Requirement", "Scope", "Severity", "Approval", "Source"].map(item => <th scope="col" key={item}>{item}</th>)}</tr></thead>
        <tbody>{rules.rules.map((rule, index) => <tr key={rule.id ?? rule.rule_id ?? index}>
          <td className="mono">{rule.id ?? rule.rule_id}</td><td>{rule.requirement ?? readable(rule.title ?? rule.description)}</td>
          <td>{[rule.scope, rule.country ?? rule.market, rule.product].filter(Boolean).join(" · ")}</td>
          <td>{humanize(rule.severity ?? "")}</td><td>{[rule.status && humanize(rule.status), rule.effective_version && `v${rule.effective_version}`].filter(Boolean).join(" · ")}</td>
          <td className="preserve-text">{typeof rule.source === "string" && /^https?:\/\//.test(rule.source) ? <a className="text-action" href={rule.source} target="_blank" rel="noreferrer">Open source</a> : readable(rule.source)}</td>
        </tr>)}</tbody>
      </table>
    </div>}
  </>;
}

function Timeline({ project }: { project: Project }) {
  return <><div className="section-heading"><div><span className="eyebrow">Audit trail</span><h1>Review history</h1><p>{project.name}</p></div></div>
    <section className="white-panel timeline"><ol>{[...project.history].reverse().map((event, index) => <li key={`${event.at}-${index}`}><span className="project-icon"><History size={17} /></span>
      <div><strong>{humanize(event.action)}</strong><p>{readable(event.detail)}</p></div><time dateTime={event.at}>{projectDate(event.at)}</time>
    </li>)}</ol>{!project.history.length && <p className="empty-inline">No review events yet.</p>}</section>
    <ReviewedCases initial={project.reviewed_cases ?? []} />
  </>;
}

function ReviewedCases({ initial }: { initial: ReviewCase[] }) {
  const [query, setQuery] = useState("");
  const [cases, setCases] = useState(initial);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const data = await api<{ cases: ReviewCase[] }>(`/api/cases?q=${encodeURIComponent(query.trim())}`);
      setCases(data.cases);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The cases could not be loaded.");
    } finally {
      setLoading(false);
    }
  }
  return <section className="white-panel source-record" aria-label="Reviewed cases"><h2>Reviewed cases</h2>
    <form className="case-search" onSubmit={search}>
      <input aria-label="Search past decisions" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search past decisions" />
      <Button type="submit" disabled={loading}>Search</Button>
    </form>
    {error && <p className="empty-inline" role="alert">{error}</p>}
    {cases.length ? <ul className="case-list">{cases.map((item, index) => <li key={`${item.project_id}-${item.at}-${index}`}><strong>{item.element} · {humanize(item.decision)}</strong><small>{item.project} · {projectDate(item.at)}</small>{item.detail && <p>{item.detail}</p>}</li>)}</ul> : <p className="case-empty">No matching reviewer decisions.</p>}
  </section>;
}

export function DesignWorkspace() {
  const [view, setView] = useState<View>("dashboard");
  const [chatTarget, setChatTarget] = useState<string | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [rules, setRules] = useState<Rules | null>(null);
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const awaitingProject = project?.product_reviews?.at(-1)?.state === "pending" ? project.id : undefined;

  useEffect(() => { window.scrollTo(0, 0); }, [view]);

  function showError(reason: unknown) {
    if (reason instanceof ApiError && reason.status === 401) {
      const projectId = new URLSearchParams(window.location.search).get("project");
      window.location.replace(teams.design.login + designProjectQuery(projectId));
    } else setError(reason instanceof Error ? reason.message : "The request could not complete.");
  }

  async function refreshProjects() {
    setRefreshing(true);
    try {
      const { projects } = await api<{ projects: ProjectSummary[] }>("/api/projects");
      setProjects(projects);
    } catch (reason) {
      showError(reason);
    } finally {
      setRefreshing(false);
    }
  }

  useEffect(() => {
    void refreshProjects();
    const projectId = new URLSearchParams(window.location.search).get("project");
    if (projectId) {
      setView("revision");
      void api<Project>(`/api/projects/${encodeURIComponent(projectId)}`).then(setProject).catch(showError);
    }
  }, []);

  useEffect(() => {
    if (!awaitingProject || busy) return;
    const controller = new AbortController();
    let checking = false;
    async function checkApproval() {
      if (checking || document.hidden) return;
      checking = true;
      try {
        const updated = await api<Project>(`/api/projects/${awaitingProject}`, { signal: controller.signal });
        if (!controller.signal.aborted && updated.product_reviews?.at(-1)?.state !== "pending") {
          setProject((current) => current?.id === updated.id && current.product_reviews?.at(-1)?.state === "pending"
            ? updated : current);
        }
      } catch (reason) {
        if (!controller.signal.aborted && reason instanceof ApiError && reason.status === 401) showError(reason);
      } finally {
        checking = false;
      }
    }
    const timer = window.setInterval(() => void checkApproval(), 3000);
    document.addEventListener("visibilitychange", checkApproval);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", checkApproval);
    };
  }, [awaitingProject, busy]);

  function navigate(next: View) {
    setError("");
    setNotice("");
    setView(next);
    if (next === "chat") setChatTarget(null);
    if (next === "dashboard") {
      window.history.replaceState(null, "", teams.design.dashboard);
      void refreshProjects();
    }
    if (next === "rules" && !rules) {
      void api<Rules>("/api/rules").then(setRules).catch(showError);
    }
  }

  async function update(path: string, options?: RequestInit, next?: View, feedback?: string) {
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const data = await api<Project>(path, options);
      setProject(data);
      if (next) {
        setView(next);
        const url = new URL(window.location.href);
        url.searchParams.set("project", data.id);
        window.history.replaceState(null, "", url);
      }
      if (feedback) setNotice(feedback);
      return true;
    } catch (reason) {
      showError(reason);
      return false;
    } finally {
      setBusy(false);
    }
  }

  function startDemo() {
    const demo = projects.filter((item) => item.demo)
      .sort((a, b) => (b.proof_count ?? 0) - (a.proof_count ?? 0))[0];
    if (demo) void update(`/api/projects/${demo.id}`, undefined, "revision");
    else void update("/api/demo", { method: "POST" }, "revision");
  }

  function openChat(projectId: string) {
    navigate("chat");
    setChatTarget(projectId);
  }

  const base = project ? `/api/projects/${project.id}` : "";
  const currentLabel = links.find((item) => item.id === view)?.label;
  const projectOpen = project && (view === "revision" || view === "proof" || view === "reports" || view === "history");
  return <div className="workspace">
    <a className="skip-link" href="#content">Skip to workspace</a>
    <Sidebar view={view} project={project} navigate={navigate} />
    <div className="workspace-main">
      <header className="toolbar design-toolbar"><div className="crumbs"><span>Design Team</span><ChevronRight size={14} /><strong>{currentLabel}</strong></div>
        <div className="design-toolbar-actions">
          {projectOpen && <Button size="icon" title={`Chat for ${project.name}`} aria-label={`Open chat for ${project.name}`}
            onClick={() => openChat(project.id)}><MessageCircle size={17} aria-hidden="true" /></Button>}
          <TeamSignOut team="design" />
        </div>
      </header>
      <main id="content" className="content" aria-busy={busy}>
        {error && <div className="banner banner-error" role="alert"><TriangleAlert size={18} /><span>{error}</span><Button size="small" variant="ghost" onClick={() => setError("")}>Dismiss</Button></div>}
        {notice && <div className="banner banner-success" role="status"><ClipboardCheck size={18} /><span>{notice}</span><Button size="small" variant="ghost" onClick={() => setNotice("")}>Dismiss</Button></div>}
        {view === "dashboard" && <Dashboard projects={projects} busy={busy} refreshing={refreshing} startDemo={startDemo} newProject={() => navigate("new")} refresh={() => void refreshProjects()}
          open={(id) => void update(`/api/projects/${id}`, undefined, "revision")} />}
        {view === "new" && <><div className="section-heading"><div><span className="eyebrow">Create a review</span><h1>New project</h1><p>Upload the original packaging artwork PDF and paste the change request email.</p></div></div>
          <div className="white-panel intake-panel"><ProjectForm busy={busy} create={(body) => void update("/api/projects", { method: "POST", body }, "revision")} /></div></>}
        {view === "rules" && <Rulebook rules={rules} />}
        {view === "revision" && project && <RevisionPanel key={project.id} project={project} busy={busy}
          save={(id: string, decision: Decision, target?: string, note?: string) => update(`${base}/rows/${id}`, { ...json({ decision, target, note }), method: "PATCH" }, undefined, "Reviewer decision saved.")}
          answerQuestion={(id, answer) => update(`${base}/questions/${id}`, { ...json({ answer }), method: "PATCH" }, undefined, "Reviewer answer saved.")}
          acceptReady={() => void update(`${base}/rows/accept-ready`, { method: "POST" }, undefined, "Ready rows accepted. Open questions still need review.")}
          approve={() => project.submitted_by === "product"
            ? void update(`${base}/product-review`, { method: "POST" }, undefined, "Change brief sent to Product Team for approval.")
            : void update(`${base}/approve`, { method: "POST" }, undefined, "Checklist version frozen.")}
          openProof={() => navigate("proof")} />}
        {view === "chat" && <DesignChatInbox key={chatTarget ?? "inbox"} initialProject={chatTarget}
          openProject={(id) => void update(`/api/projects/${id}`, undefined, "revision")} />}
        {view === "proof" && project && <ProofPanel key={project.id} project={project} busy={busy}
          verify={(body) => void update(`${base}/verify`, { method: "POST", body }, undefined, "Proof verification complete.")}
          demo={(variant, release: Release, contractVersion: number) => void update(`${base}/demo-proof/${variant}`, json({ release, contract_version: contractVersion }), undefined, "Synthetic proof checked.")}
          saveFinding={(proofId, findingId, decision, note) => void update(`${base}/proofs/${proofId}/findings/${findingId}`, { ...json({ decision, note }), method: "PATCH" }, undefined, "Finding decision saved.")}
          openRevision={() => navigate("revision")} />}
        {view === "reports" && project && <Reports project={project} />}
        {view === "history" && project && <Timeline key={project.id} project={project} />}
        {!project && (view === "revision" || view === "proof" || view === "reports" || view === "history") &&
          <section className="empty-state"><FolderOpen size={27} /><h1>Open a project</h1><p>Select a project to use {currentLabel?.toLowerCase()}.</p><Button variant="primary" onClick={() => navigate("dashboard")}>View projects</Button></section>}
      </main>
    </div>
  </div>;
}

