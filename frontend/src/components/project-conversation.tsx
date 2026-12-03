"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { ArrowLeft, ExternalLink, MessageCircle, Send } from "lucide-react";
import { ApiError, api, Button, cn, json, useClientReady } from "@/components/ui";
import { teams } from "@/teams";
import type { ProjectMessage, Team } from "@/types";

const timeFormat = new Intl.DateTimeFormat("en-IN", {
  month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata",
});

function mergeMessages(current: ProjectMessage[], incoming: ProjectMessage[]) {
  const bySequence = new Map([...current, ...incoming].map((item) => [item.sequence, item]));
  return Array.from(bySequence.values()).sort((a, b) => a.sequence - b.sequence);
}

type ConversationHeader = {
  title: string; audience: Team; back: () => void; openProject: () => void;
  onActivity: (message: ProjectMessage) => void;
};
type Connection = "loading" | "ready" | "retrying" | "unavailable";

export function ProjectConversation({ projectId, team, header }: { projectId: string; team: Team; header?: ConversationHeader }) {
  const base = team === "product" ? `/api/product/requests/${projectId}` : `/api/projects/${projectId}`;
  const ready = useClientReady();
  const headingId = useId();
  const messageId = useId();
  const [messages, setMessages] = useState<ProjectMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [connection, setConnection] = useState<Connection>("loading");
  const [attempt, setAttempt] = useState(0);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const pending = useRef<{ id: string | undefined; text: string } | null>(null);
  const activity = useRef(header?.onActivity);

  useEffect(() => { activity.current = header?.onActivity; }, [header?.onActivity]);

  useEffect(() => {
    const controller = new AbortController();
    let after = 0;
    let reading = false;
    let unavailable = false;
    async function refresh() {
      if (reading || unavailable || document.visibilityState === "hidden") return;
      reading = true;
      try {
        const { messages: incoming } = await api<{ messages: ProjectMessage[] }>(`${base}/messages?after=${after}`,
          { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]) });
        if (controller.signal.aborted) return;
        if (incoming.length) {
          const latest = incoming[incoming.length - 1];
          after = latest.sequence;
          setMessages((current) => mergeMessages(current, incoming));
          activity.current?.(latest);
        }
        setConnection("ready");
      } catch (reason) {
        if (controller.signal.aborted) return;
        if (reason instanceof ApiError && reason.status === 401) window.location.replace(teams[team].login);
        else {
          unavailable = reason instanceof ApiError && (reason.status === 404 || reason.status === 403);
          setConnection(unavailable ? "unavailable" : "retrying");
        }
      } finally {
        reading = false;
      }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 2500);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [base, team, attempt]);

  useEffect(() => {
    if (atBottom.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending || connection !== "ready") return;
    const payload = pending.current?.text === text ? pending.current : { text, id: globalThis.crypto?.randomUUID?.() };
    pending.current = payload;
    setSending(true);
    setSendError("");
    try {
      const message = await api<ProjectMessage>(`${base}/messages`, json(payload));
      atBottom.current = true;
      setMessages((current) => mergeMessages(current, [message]));
      activity.current?.(message);
      setDraft("");
      pending.current = null;
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) window.location.replace(teams[team].login);
      else setSendError(reason instanceof Error ? reason.message : "Could not send the message.");
    } finally {
      setSending(false);
    }
  }

  const connectionNote = connection === "retrying" || connection === "unavailable" ? <div className="chat-connection-note" role="status">
    <span>{connection === "unavailable" ? "This conversation is unavailable on the connected backend." : "Could not load messages. Retrying…"}</span>
    {connection === "unavailable" && <Button size="small" onClick={() => {
      setConnection("loading");
      setAttempt((value) => value + 1);
    }}>Retry</Button>}
  </div> : null;

  return <section id="project-chat" className="white-panel project-chat" aria-labelledby={headingId}>
    <header className="project-chat-heading">
      {header && <Button className="inbox-back" variant="ghost" size="icon" aria-label="Back to project chats" onClick={header.back}>
        <ArrowLeft size={18} aria-hidden="true" />
      </Button>}
      <MessageCircle size={20} aria-hidden="true" />
      <div className="project-chat-title">
        <h2 id={headingId}>{header?.title ?? "Project chat"}</h2>
        {header && <p>{teams[header.audience].name} conversation</p>}
      </div>
      {header && <Button variant="ghost" size="icon" aria-label="Open project" title="Open project" onClick={header.openProject}>
        <ExternalLink size={16} aria-hidden="true" />
      </Button>}
    </header>
    <div className="project-chat-log" role="log" aria-labelledby={headingId} tabIndex={0} ref={log}
      onScroll={(event) => {
        const { scrollTop, clientHeight, scrollHeight } = event.currentTarget;
        atBottom.current = scrollHeight - clientHeight - scrollTop < 32;
      }}>
      {messages.length ? <ol className="project-chat-messages">
        {messages.map((message) => <li key={message.id} className={cn("chat-message", message.team === team && "chat-message-outgoing")}>
          <div className="chat-message-sender">{teams[message.team].name}{message.username !== message.team && ` · ${message.username}`}</div>
          <p>{message.text}</p><time dateTime={message.created_at}>{timeFormat.format(new Date(message.created_at))}</time>
        </li>)}
      </ol> : connectionNote ?? <p className="project-chat-empty">{connection === "ready"
        ? header ? "Start a conversation about this project." : "Discuss changes to this request here."
        : "Loading conversation…"}</p>}
    </div>
    {messages.length > 0 && connectionNote}
    <form className="project-chat-composer" method="post" onSubmit={send} aria-busy={sending}>
      <label className="sr-only" htmlFor={messageId}>Message</label>
      <textarea id={messageId} value={draft} onChange={(event) => setDraft(event.target.value)} rows={2}
        placeholder="Write a message…" maxLength={4000} disabled={!ready || sending || connection !== "ready"}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          }
        }} />
      <Button type="submit" variant="primary" aria-label="Send message" disabled={!ready || sending || connection !== "ready" || !draft.trim()}>
        <Send size={17} aria-hidden="true" />Send
      </Button>
      {sendError && <p className="banner banner-error" role="alert">{sendError}</p>}
    </form>
  </section>;
}
