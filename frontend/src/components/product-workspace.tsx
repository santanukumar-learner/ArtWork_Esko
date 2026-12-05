"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Check, ChevronRight, ClipboardList, Download, ExternalLink, FileImage, Inbox, MailPlus, RefreshCw, TriangleAlert } from "lucide-react";
import { ProjectForm } from "@/components/forms";
import { ProjectStageBadge, projectDate } from "@/components/project-stage";
import { TeamBrand, TeamSignOut } from "@/components/team-login";
import { ApiError, api, Button } from "@/components/ui";
import { teams } from "@/teams";
import type { ProjectSummary, ProofSummary } from "@/types";

export function SharedProof({ requestId, proof }: { requestId: string; proof: ProofSummary }) {
  const base = `/api/product/requests/${requestId}/proofs/${proof.id}`;
  return <div className="request-proof">
    <h3>Revised artwork</h3>
    <p className="request-proof-filename">{proof.filename}</p>
    <p className="request-proof-meta">
      {proof.release === "final" ? "Final check" : "Interim check"} · Checklist v{proof.contract_version} ·{" "}
      <time dateTime={proof.created_at}>{projectDate(proof.created_at)}</time>
    </p>
    {proof.final_print_hold && <p className="request-proof-hold">Print release on hold</p>}
    <div className="button-row">
      <a className="button button-outline button-small" href={`${base}/carton.pdf`} target="_blank" rel="noreferrer">
        <ExternalLink size={14} aria-hidden="true" />Open revised PDF
      </a>
      <a className="button button-outline button-small" href={`${base}/compliance.pdf`}>
        <Download size={14} aria-hidden="true" />Download report
      </a>
    </div>
  </div>;
}

export function ProductWorkspace() {
  const [requests, setRequests] = useState<ProjectSummary[] | null>(null);
  const [sending, setSending] = useState(false);
  const [refreshing, setRefreshing] = useState(true);
  const [formVersion, setFormVersion] = useState(0);
  const [sendError, setSendError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const refreshSequence = useRef(0);
  const pendingRefresh = useRef(false);

  const refresh = useCallback(async (background = false) => {
    if (background && pendingRefresh.current) return;
    const sequence = ++refreshSequence.current;
    pendingRefresh.current = true;
    if (!background) {
      setRefreshing(true);
      setLoadError("");
    }
    try {
      const { projects } = await api<{ projects: ProjectSummary[] }>("/api/product/requests");
      if (sequence === refreshSequence.current) {
        setRequests(projects);
        setLoadError("");
      }
    } catch (reason) {
      if (sequence !== refreshSequence.current) return;
      if (reason instanceof ApiError && reason.status === 401) window.location.replace(teams.product.login);
      else if (!background) setLoadError(reason instanceof Error ? reason.message : "The requests could not be loaded.");
    } finally {
      if (sequence === refreshSequence.current) {
        pendingRefresh.current = false;
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    void refresh();
    const updateVisible = () => { if (!document.hidden) void refresh(true); };
    const timer = window.setInterval(updateVisible, 5000);
    document.addEventListener("visibilitychange", updateVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", updateVisible);
    };
  }, [refresh]);

  async function send(body: FormData) {
    setSending(true);
    setSendError("");
    setNotice("");
    try {
      const request = await api<ProjectSummary>("/api/product/requests", { method: "POST", body });
      setRequests((items) => [request, ...(items ?? [])]);
      setNotice(`${request.name} was sent to the Design Team.`);
      setFormVersion((version) => version + 1);
      await refresh();
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) window.location.replace(teams.product.login);
      else setSendError(reason instanceof Error ? reason.message : "The request could not be sent.");
    } finally {
      setSending(false);
    }
  }

  return <div className="product-workspace">
    <a className="skip-link" href="#product-content">Skip to artwork requests</a>
    <header className="toolbar team-toolbar">
      <div className="team-toolbar-start"><TeamBrand /><span className="team-toolbar-role">Product Team</span></div>
      <TeamSignOut team="product" />
    </header>
    <main id="product-content" className="content product-content">
      <div className="section-heading overview-heading"><div>
        <h1>Artwork requests</h1>
        <p>Send a change request to Design, track its review, and download the checked proof.</p>
      </div></div>
      {notice && <div className="banner banner-success" role="status"><Check size={18} aria-hidden="true" /><span>{notice}</span></div>}
      <div className="product-grid">
        <section className="white-panel intake-panel product-intake" aria-labelledby="product-intake-heading">
          <header className="requests-heading">
            <div className="requests-heading-main">
              <span className="requests-heading-icon"><MailPlus size={18} aria-hidden="true" /></span>
              <h2 id="product-intake-heading">New request</h2>
            </div>
          </header>
          {sendError && <div className="banner banner-error" role="alert"><TriangleAlert size={17} aria-hidden="true" />{sendError}</div>}
          <ProjectForm key={formVersion} busy={sending} create={(body) => void send(body)} handoff />
        </section>
        <section className="white-panel product-requests" aria-labelledby="product-requests-heading" aria-busy={refreshing}>
          <header className="requests-heading">
            <div className="requests-heading-main">
              <span className="requests-heading-icon"><ClipboardList size={18} aria-hidden="true" /></span>
              <div>
                <h2 id="product-requests-heading">Submitted requests</h2>
                {requests && <p>{requests.length} {requests.length === 1 ? "request" : "requests"}</p>}
              </div>
            </div>
            <Button variant="outline" size="icon" title="Refresh requests" aria-label="Refresh requests" disabled={refreshing || sending}
              onClick={() => void refresh()}><RefreshCw size={15} className={refreshing ? "animate-spin" : undefined} aria-hidden="true" /></Button>
          </header>
          {loadError && <div className="banner banner-error request-list-error" role="alert">{loadError}</div>}
          {requests?.length ? <ul className="request-list">{requests.map((request) => {
            const awaitingApproval = request.status === "awaiting_product";
            return <li key={request.id} className={awaitingApproval ? "request-list-action-needed" : undefined}>
              <span className="project-icon"><FileImage size={18} aria-hidden="true" /></span>
              <div className="request-name">
                <strong>{request.name}</strong>
                {request.original?.filename && <small>{request.original.filename}</small>}
                <time dateTime={request.created_at}>{projectDate(request.created_at)}</time>
              </div>
              <ProjectStageBadge stage={request.status} />
              <div className="request-open">
                <a className={`button button-small ${awaitingApproval ? "button-primary" : "button-outline"}`}
                  href={`/product/requests/${request.id}`}>
                  {awaitingApproval ? "Review and chat" : "Open request"}<ChevronRight size={14} aria-hidden="true" />
                </a>
              </div>
              {request.latest_proof && <SharedProof requestId={request.id} proof={request.latest_proof} />}
            </li>;
          })}</ul> : !loadError && (requests ? <div className="request-list-empty">
            <span className="request-empty-icon"><Inbox size={22} aria-hidden="true" /></span>
            <div><h3>No requests yet</h3><p>Send a new request to Design to track its review here.</p></div>
          </div> : <div className="request-list-loading" role="status">
            Loading requests…
          </div>)}
        </section>
      </div>
    </main>
  </div>;
}
