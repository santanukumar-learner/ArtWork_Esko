"use client";

import { useEffect, useRef, useState } from "react";
import { FolderOpen, MessageCircle, Package, Search } from "lucide-react";
import { ProjectConversation } from "@/components/project-conversation";
import { projectDate } from "@/components/project-stage";
import { ApiError, api, Button, cn } from "@/components/ui";
import { teams } from "@/teams";
import type { ProjectChatThread, ProjectMessage } from "@/types";

const shortTime = new Intl.DateTimeFormat("en-IN", { timeStyle: "short", timeZone: "Asia/Kolkata" });

function messageTime(value: string) {
  const date = projectDate(value);
  return date === projectDate(new Date().toISOString()) ? shortTime.format(new Date(value)) : date;
}

function orderThreads(threads: ProjectChatThread[]) {
  return threads.sort((a, b) => (b.latest_message?.created_at ?? b.created_at).localeCompare(a.latest_message?.created_at ?? a.created_at)
    || (b.latest_message?.sequence ?? 0) - (a.latest_message?.sequence ?? 0));
}

export function DesignChatInbox({ initialProject, openProject }: {
  initialProject: string | null;
  openProject: (id: string) => void;
}) {
  const [threads, setThreads] = useState<ProjectChatThread[] | null>(null);
  const [selectedId, setSelectedId] = useState(initialProject);
  const [showThread, setShowThread] = useState(Boolean(initialProject));
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const activeRow = useRef<HTMLButtonElement>(null);
  const threadPane = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    let loading = false;
    let unavailable = false;
    async function refresh() {
      if (loading || unavailable || document.hidden) return;
      loading = true;
      try {
        const { conversations } = await api<{ conversations: ProjectChatThread[] }>("/api/chats", {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
        });
        if (controller.signal.aborted) return;
        setThreads((current) => {
          const previous = new Map(current?.map((thread) => [thread.id, thread.latest_message]));
          return orderThreads(conversations.map((thread) => {
            const latest = previous.get(thread.id);
            return latest && latest.sequence > (thread.latest_message?.sequence ?? 0) ? { ...thread, latest_message: latest } : thread;
          }));
        });
        setSelectedId((id) => id ?? conversations[0]?.id ?? null);
        setError("");
      } catch (reason) {
        if (controller.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 401) window.location.replace(teams.design.login);
        else {
          unavailable = reason instanceof ApiError && (reason.status === 404 || reason.status === 403);
          setError(unavailable ? "The connected backend needs the project chat update." : "Could not refresh project chats.");
        }
      } finally {
        loading = false;
      }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [attempt]);

  const needle = query.trim().toLowerCase();
  const visible = threads?.filter((thread) => `${thread.name} ${thread.filename ?? ""}`.toLowerCase().includes(needle));
  const selected = threads?.find((thread) => thread.id === selectedId);

  function viewThread(id: string) {
    setSelectedId(id);
    setShowThread(true);
    if (window.matchMedia("(max-width: 820px)").matches) {
      window.requestAnimationFrame(() => threadPane.current?.focus());
    }
  }

  function backToList() {
    setShowThread(false);
    window.requestAnimationFrame(() => activeRow.current?.focus());
  }

  function updatePreview(id: string, message: ProjectMessage) {
    setThreads((current) => current && orderThreads(current.map((thread) => {
      if (thread.id !== id || (thread.latest_message?.sequence ?? 0) >= message.sequence) return thread;
      const { sequence, team, created_at } = message;
      return { ...thread, latest_message: { sequence, team, created_at, text: message.text.slice(0, 180) } };
    })));
  }

  return <>
    <div className="section-heading"><h1>Project chats</h1></div>
    <div className={cn("white-panel design-inbox", showThread && selected && "design-inbox-thread-open")}>
      <section className="inbox-list-pane" aria-label="Conversations">
        <div className="inbox-search">
          <Search size={17} aria-hidden="true" />
          <input type="search" aria-label="Search project chats" placeholder="Search projects" value={query}
            onChange={(event) => setQuery(event.target.value)} />
        </div>
        {error && <div className="inbox-list-error" role="status"><span>{error}</span>
          <Button size="small" onClick={() => { setError(""); setAttempt((value) => value + 1); }}>Retry</Button>
        </div>}
        {visible?.length ? <ul className="inbox-thread-list">{visible.map((thread) => {
          const chosen = thread.id === selectedId;
          const message = thread.latest_message;
          const activityAt = message?.created_at ?? thread.created_at;
          const Icon = thread.audience === "product" ? Package : FolderOpen;
          return <li key={thread.id}>
            <button type="button" ref={chosen ? activeRow : undefined} className={cn("inbox-thread-row", chosen && "inbox-thread-selected")}
              onClick={() => viewThread(thread.id)} aria-pressed={chosen}>
              <span className="project-icon"><Icon size={17} aria-hidden="true" /></span>
              <span className="inbox-thread-text">
                <span className="inbox-thread-heading"><strong title={thread.name}>{thread.name}</strong>
                  {activityAt && <time dateTime={activityAt}>{messageTime(activityAt)}</time>}
                </span>
                <span className="inbox-thread-preview">{message
                  ? `${message.team === "design" ? "Design" : "Product"}: ${message.text}` : "No messages yet"}</span>
                <span className="inbox-thread-meta">{teams[thread.audience].name}{thread.filename && ` · ${thread.filename}`}</span>
              </span>
            </button>
          </li>;
        })}</ul> : !error && <p className="inbox-empty-text">
          {threads ? needle ? "No projects match this search." : "Project conversations appear here as projects are created." : "Loading project chats…"}
        </p>}
      </section>
      <div className="inbox-thread-pane" tabIndex={-1} ref={threadPane}>
        {selected ? <ProjectConversation key={selected.id} projectId={selected.id} team="design" header={{
          title: selected.name, audience: selected.audience, back: backToList, openProject: () => openProject(selected.id),
          onActivity: (message) => updatePreview(selected.id, message),
        }} /> : <div className="inbox-empty-thread"><MessageCircle size={28} aria-hidden="true" />
          <p>{threads?.length ? "Select a project to open its conversation." : "Project conversations will appear here."}</p>
        </div>}
      </div>
    </div>
  </>;
}
