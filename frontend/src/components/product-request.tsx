"use client";

import { useEffect, useState } from "react";
import { ArrowLeft, Check, ExternalLink, FileSearch, MessageCircle, RotateCcw } from "lucide-react";
import { ProjectConversation } from "@/components/project-conversation";
import { ProjectStageBadge, projectDate } from "@/components/project-stage";
import { SharedProof } from "@/components/product-workspace";
import { TeamBrand, TeamSignOut } from "@/components/team-login";
import { ApiError, api, Button, json } from "@/components/ui";
import { teams } from "@/teams";
import type { ProductRequest as RequestDetails, ProductReviewState } from "@/types";

type ReviewDecision = "accept" | "request_changes";

const reviewMessages: Record<ProductReviewState, string> = {
  pending: "Check each proposed change, then accept the brief or request changes.",
  accepted: "Product accepted this brief. Design can start the revision.",
  changes_requested: "Product requested changes. Use the chat to discuss them with Design.",
  superseded: "Design is updating the brief. The next version will appear here.",
};

export function ProductRequest({ projectId }: { projectId: string }) {
  const base = `/api/product/requests/${projectId}`;
  const [request, setRequest] = useState<RequestDetails | null>(null);
  const [decision, setDecision] = useState<ReviewDecision | null>(null);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (decision) return;
    const controller = new AbortController();
    let loading = false;
    let initial = true;
    async function refresh() {
      if (loading || (!initial && document.hidden)) return;
      loading = true;
      try {
        const data = await api<RequestDetails>(base, { signal: controller.signal });
        if (!controller.signal.aborted) {
          setRequest(data);
          setLoadError("");
        }
      } catch (reason) {
        if (controller.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 401) window.location.replace(teams.product.login);
        else if (initial) setLoadError(reason instanceof Error ? reason.message : "The request could not be loaded.");
      } finally {
        loading = false;
        initial = false;
      }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 4000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [base, decision]);

  async function decide(reviewId: string, chosen: ReviewDecision) {
    setDecision(chosen);
    setError("");
    try {
      setRequest(await api<RequestDetails>(`${base}/reviews/${reviewId}/decision`, json({ decision: chosen })));
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) window.location.replace(teams.product.login);
      else setError(reason instanceof Error ? reason.message : "The decision could not be saved.");
    } finally {
      setDecision(null);
    }
  }

  const review = request?.review;
  return <div className="product-workspace">
    <a className="skip-link" href="#request-content">Skip to request</a>
    <header className="toolbar team-toolbar">
      <div className="team-toolbar-start"><TeamBrand /><span className="team-toolbar-role">Product Team</span></div>
      <TeamSignOut team="product" />
    </header>
    <main id="request-content" className="content product-content">
      <a className="team-back request-back" href={teams.product.dashboard}><ArrowLeft size={16} aria-hidden="true" />Submitted requests</a>
      {(error || loadError) && <div className="banner banner-error" role="alert">{error || loadError}</div>}
      {!request && !loadError && <p>Loading request…</p>}
      {request && <>
        <div className="section-heading">
          <div><h1>{request.name}</h1><p>{request.original?.filename}</p></div>
          <div className="button-row"><ProjectStageBadge stage={request.status} />
            <a className="button button-small button-outline chat-jump" href="#project-chat">
              <MessageCircle size={14} aria-hidden="true" />Go to chat
            </a>
          </div>
        </div>
        <div className="project-collaboration">
          <section className="white-panel product-review" aria-labelledby="product-review-heading" aria-busy={decision !== null}>
            <header className="product-review-heading">
              <h2 id="product-review-heading"><FileSearch size={19} aria-hidden="true" />Change brief</h2>
              <a className="button button-outline button-small" href={`${base}/original.pdf`} target="_blank" rel="noreferrer">
                <ExternalLink size={14} aria-hidden="true" />Original PDF
              </a>
            </header>
            {review ? <>
              <p className="product-review-context" role="status">{reviewMessages[review.state]}</p>
              <p className="product-review-meta">
                Review {review.number} · Sent by {review.sent_by} · {projectDate(review.sent_at)}
                {review.checklist_status === "interim" && " · Open items remain"}
              </p>
              <ul className="product-review-rows">{review.rows.map((row) => {
                const approved = row.status === "ready" && (row.decision === "accept" || row.decision === "edit");
                return <li key={row.id}>
                  <div className="product-review-row-heading"><strong>{row.element}</strong>
                    <span className={approved ? "pill pill-success" : "pill"}>{approved ? "Design accepted" : row.decision === "reject" ? "Excluded" : "Open"}</span>
                  </div>
                  <dl className="product-review-values">
                    <div><dt>Current</dt><dd>{row.current || "Unconfirmed"}</dd></div>
                    <div><dt>Proposed</dt><dd>{row.target === "" ? "Leave blank" : row.target ?? "Awaiting value"}</dd></div>
                  </dl>
                  {row.location && <small>{row.location}</small>}
                  {row.note && <p className="product-review-note">{row.note}</p>}
                </li>;
              })}</ul>
              {review.state === "pending" && <div className="button-row product-review-actions">
                <Button disabled={decision !== null} onClick={() => void decide(review.id, "request_changes")}>
                  <RotateCcw size={15} aria-hidden="true" />{decision === "request_changes" ? "Sending request…" : "Request changes"}
                </Button>
                <Button variant="primary" disabled={decision !== null} onClick={() => void decide(review.id, "accept")}>
                  <Check size={16} aria-hidden="true" />{decision === "accept" ? "Accepting…" : "Accept brief"}
                </Button>
              </div>}
              {review.decided_by && review.decided_at && <p className="product-review-meta">
                {review.state === "accepted" ? "Accepted" : "Reviewed"} by {review.decided_by} · {projectDate(review.decided_at)}
              </p>}
            </> : <p className="product-review-context">Design’s reviewed changes will appear here when the brief is sent for approval.</p>}
            {request.latest_proof && <SharedProof requestId={request.id} proof={request.latest_proof} />}
          </section>
          <ProjectConversation projectId={request.id} team="product" />
        </div>
      </>}
    </main>
  </div>;
}
