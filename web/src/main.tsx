import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowDownToLine,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Clock3,
  FileCheck2,
  FileText,
  Folder,
  FolderOpen,
  History,
  Inbox,
  Layers3,
  LoaderCircle,
  MoreHorizontal,
  Plus,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Upload,
  X,
  AlertTriangle,
  ExternalLink,
  Pencil,
  Circle,
  PanelLeftClose,
  Mic,
  Volume2,
} from "lucide-react";
import "./style.css";
import { money, nonzero } from "./money";
import { WorkspaceSetup } from "./WorkspaceSetup";
import { FindingDecision } from "./FindingDecision";

type Ref = { document_id: string; number: string; page: number };
type Line = {
  sku: string;
  description: string;
  quantity: string;
  unit_price: string | null;
  line_total?: string;
  page: number;
  delivered: string;
  amount: string;
  status: string;
  refs: Ref[];
};
type Finding = {
  id: string;
  category: string;
  human_decision?: { decision: string; note: string };
  code: string;
  title: string;
  detail: string;
  refs: Ref[];
  severity: string;
};
type Proposal = {
  invoice_line: number;
  order_document: string;
  order_line: number;
  invoice_description: string;
  order_description: string;
  invoice_sku: string;
  order_sku: string;
  score: number;
  model_version: string;
  page: number;
};
type Draft = { id: string; subject: string; body: string; approved: boolean };
type Case = {
  analysis_state?: string;
  analysis_error?: string;
  match_proposals?: Proposal[];
  investigation?: {
    explanation: string;
    verification_failed?: boolean;
    model_notice?: string;
  };
  agent_review?: { performed: boolean; supported: boolean; reason: string };
  id: string;
  number: string;
  supplier: string;
  order_number: string;
  date: string;
  currency: string;
  billed: string;
  recorded: string;
  difference: string;
  findings: Finding[];
  lines: Line[];
  document_ids: string[];
  status: string;
  approved: boolean;
  updated: string;
};
type Doc = {
  revision: string;
  id: string;
  filename: string;
  state: string;
  error: string | null;
  data: Record<string, unknown> | null;
};
type Workspace = {
  capabilities: {
    voice: boolean;
    ocr: boolean;
    llm: boolean;
    backend: string;
    model: string;
    workflow: string;
    matching: string;
  };
  worker_error: string | null;
  analysis_jobs: { state: string }[];
  name: string;
  path: string;
  cases: Case[];
  documents: Doc[];
  events: { id: number; action: string; detail: string; created: string }[];
  jobs: { state: string }[];
  watch: string | null;
};
const date = (value: string) =>
  new Date(value + "T12:00:00").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
async function api(path: string, init?: RequestInit) {
  const res = await fetch("/api" + path, init);
  if (!res.ok) {
    let msg = await res.text();
    try {
      const parsed = JSON.parse(msg);
      msg =
        typeof parsed.detail === "string"
          ? parsed.detail
          : JSON.stringify(parsed.detail);
    } catch {}
    throw Error(msg);
  }
  return res.json();
}
function App() {
  const [ws, setWs] = useState<Workspace | null>(null),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [view, setView] = useState("inbox"),
    [filter, setFilter] = useState("all"),
    [query, setQuery] = useState(""),
    [selected, setSelected] = useState<string | null>(null),
    [evidence, setEvidence] = useState<Ref | null>(null),
    [tab, setTab] = useState("findings"),
    [uploading, setUploading] = useState(false),
    [edit, setEdit] = useState<Doc | null>(null),
    [editText, setEditText] = useState(""),
    [saving, setSaving] = useState(false),
    [help, setHelp] = useState(false),
    [menu, setMenu] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null),
    [draftDirty, setDraftDirty] = useState(false);
  const voiceInput = useRef<HTMLInputElement>(null);
  const [voiceBusy, setVoiceBusy] = useState(false),
    [voiceText, setVoiceText] = useState(""),
    [voiceAnswer, setVoiceAnswer] = useState<{
      answer: string;
      citations: Ref[];
      method?: string;
      model_notice?: string;
    } | null>(null);
  const [reviewFinding, setReviewFinding] = useState<Finding | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const workspaceRequest = useRef(0);
  const workspaceMounted = useRef(false);
  const selectedCase = useRef(selected);
  selectedCase.current = selected;
  async function refresh() {
    const request = ++workspaceRequest.current;
    try {
      const next = await api("/workspace");
      if (workspaceMounted.current && request === workspaceRequest.current)
        setWs(next);
    } catch (e) {
      if (workspaceMounted.current && request === workspaceRequest.current)
        setError((e as Error).message);
    }
  }
  useEffect(() => {
    workspaceMounted.current = true;
    refresh();
    const source = new EventSource("/api/events");
    let queued: ReturnType<typeof setTimeout> | undefined;
    source.onmessage = () => {
      if (!queued)
        queued = setTimeout(() => {
          refresh();
          queued = undefined;
        }, 400);
    };
    const timer = setInterval(refresh, 10000);
    return () => {
      workspaceMounted.current = false;
      workspaceRequest.current++;
      source.close();
      clearInterval(timer);
      clearTimeout(queued);
    };
  }, []);
  useEffect(() => {
    setDraft(null);
    setDraftDirty(false);
    setVoiceAnswer(null);
  }, [selected]);
  useEffect(() => {
    if (!notice) return;
    const id = setTimeout(() => setNotice(""), 5000);
    return () => clearTimeout(id);
  }, [notice]);
  async function voiceFile(file: File | undefined) {
    if (!file) return;
    setVoiceBusy(true);
    try {
      const body = new FormData();
      body.append("file", file);
      const transcript = await api("/voice/transcribe", {
        method: "POST",
        body,
      });
      setVoiceText(transcript.text);
      const target = cases.find((c) =>
        transcript.text.toLowerCase().includes(c.number.toLowerCase()),
      );
      if (target) {
        setSelected(target.id);
        setTab("findings");
      } else if (current) {
        const caseId = current.id;
        const answer = await api(`/cases/${caseId}/question`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question: transcript.text }),
        });
        if (selectedCase.current === caseId) setVoiceAnswer(answer);
      } else
        setNotice(
          "Transcript ready. Mention an invoice number to open it, or open an invoice to ask about its evidence.",
        );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setVoiceBusy(false);
      if (voiceInput.current) voiceInput.current.value = "";
    }
  }
  async function readAloud() {
    if (!voiceAnswer) return;
    setVoiceBusy(true);
    try {
      const response = await fetch("/api/voice/speak", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: voiceAnswer.answer.slice(0, 1200) }),
      });
      if (!response.ok) throw Error(await response.text());
      const url = URL.createObjectURL(await response.blob());
      const audio = new Audio(url);
      audio.onended = () => URL.revokeObjectURL(url);
      await audio.play();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setVoiceBusy(false);
    }
  }
  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setUploading(true);
    setError("");
    try {
      for (const file of files) {
        const body = new FormData();
        body.append("file", file);
        await api("/documents", { method: "POST", body });
      }
      setNotice(
        `${files.length} document${files.length === 1 ? "" : "s"} added to the processing queue`,
      );
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }
  async function demo() {
    try {
      await api("/demo", { method: "POST" });
      await refresh();
      setNotice("Example documents imported. The worker is reconciling them.");
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function approve(c: Case) {
    setSaving(true);
    try {
      await api(`/cases/${c.id}/approval`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approved: !c.approved, updated: c.updated }),
      });
      await refresh();
      setNotice(
        c.approved
          ? "Report approval revoked"
          : "Report approved. The export is now available.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  async function action(path: string) {
    try {
      await api(path, { method: "POST" });
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function loadDraft(c: Case) {
    try {
      const d = await api(`/cases/${c.id}/draft`, { method: "POST" });
      setDraft({ ...d, approved: !!d.approved });
      setDraftDirty(false);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function saveDraft(approved: boolean) {
    if (!draft) return;
    setSaving(true);
    try {
      await api(`/drafts/${draft.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          subject: draft.subject,
          body: draft.body,
          approved,
        }),
      });
      setDraft({ ...draft, approved });
      setDraftDirty(false);
      setNotice(
        approved
          ? "Clarification approved for export. Nothing has been sent."
          : "Draft saved locally",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  async function decideMatch(c: Case, p: Proposal, label: boolean) {
    try {
      await api(`/cases/${c.id}/matches`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...p, label, updated: c.updated }),
      });
      await refresh();
      setNotice(
        label
          ? "Match recorded. Rechecking the case."
          : "Mismatch recorded for the next training dataset.",
      );
    } catch (e) {
      setError((e as Error).message);
    }
  }
  function startEdit(d: Doc) {
    setError("");
    setEdit(d);
    setEditText(
      JSON.stringify(
        d.data || {
          kind: "invoice",
          number: "",
          supplier: "",
          order_number: "",
          currency: "USD",
          date: new Date().toISOString().slice(0, 10),
          total: null,
          lines: [
            {
              sku: "",
              description: "",
              quantity: "1",
              unit_price: "0",
              page: 1,
            },
          ],
        },
        null,
        2,
      ),
    );
  }
  async function saveEdit() {
    if (!edit) return;
    setSaving(true);
    try {
      const body = JSON.parse(editText);
      await api(`/documents/${edit.id}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "If-Match": edit.revision,
        },
        body: JSON.stringify(body),
      });
      setEdit(null);
      setNotice("Extraction saved. Related cases have been checked again.");
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  useEffect(() => {
    if (!edit && !help) return;
    const previous = document.activeElement as HTMLElement | null;
    const dialog = document.querySelector(
      '[role="dialog"]',
    ) as HTMLElement | null;
    const focusable = () =>
      Array.from(
        dialog?.querySelectorAll<HTMLElement>(
          "button:not(:disabled),input,select,textarea,a[href]",
        ) || [],
      );
    focusable()[0]?.focus();
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setEdit(null);
        setHelp(false);
      }
      if (event.key === "Tab") {
        const nodes = focusable(),
          first = nodes[0],
          last = nodes.at(-1);
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", handler);
    return () => {
      document.removeEventListener("keydown", handler);
      previous?.focus();
    };
  }, [!!edit, help]);
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [view, selected]);
  const cases = ws?.cases || [],
    docs = ws?.documents || [],
    current = cases.find((c) => c.id === selected),
    active = cases.filter((c) => !c.approved && c.status === "needs_review"),
    matched = cases.filter((c) => !c.approved && c.status === "matched"),
    approved = cases.filter((c) => c.approved),
    pending = docs.filter((d) =>
      ["queued", "processing"].includes(d.state),
    ).length;
  const filtered = cases.filter(
    (c) =>
      (filter === "all" ||
        (filter === "review" && !c.approved && c.status === "needs_review") ||
        (filter === "matched" && !c.approved && c.status === "matched") ||
        (filter === "approved" && c.approved)) &&
      `${c.number} ${c.supplier} ${c.order_number}`
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const source = docs.find((d) => d.id === evidence?.document_id);
  function nav(next: string) {
    setView(next);
    setSelected(null);
    setEvidence(null);
    setQuery("");
  }
  return (
    <div className="app">
      <input
        ref={voiceInput}
        type="file"
        accept="audio/wav,.wav"
        hidden
        onChange={(e) => voiceFile(e.target.files?.[0])}
      />
      <input
        ref={fileInput}
        type="file"
        accept=".json,.pdf,.csv,.png,.jpg,.jpeg,.tif,.tiff,.webp"
        multiple
        hidden
        onChange={(e) => upload(e.target.files)}
      />
      <aside className="sidebar">
        <a
          href="#"
          className="brand"
          onClick={(e) => {
            e.preventDefault();
            nav("inbox");
          }}
        >
          <div className="brand-icon">
            <Layers3 size={23} />
          </div>
          invoice<span className="brand-local">local.</span>
        </a>
        <div
          className="workspace-switch"
          onClick={() => setMenu(!menu)}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => e.key === "Enter" && setMenu(!menu)}
        >
          <div className="workspace-avatar">W</div>
          <div>
            <strong>My workspace</strong>
            <span>Local environment</span>
          </div>
          <ChevronDown size={14} />
        </div>
        {menu && (
          <div className="workspace-info">
            <span>Storage location</span>
            <code>{ws?.path || "Connecting…"}</code>
            <p>
              Switch workspaces with <code>invoice --workspace /path</code>.
            </p>
          </div>
        )}
        <div className="nav-label">WORKSPACE</div>
        <nav>
          <button
            className={view === "inbox" ? "active" : ""}
            onClick={() => nav("inbox")}
          >
            <Inbox size={18} />
            Review inbox<span className="nav-count">{active.length}</span>
          </button>
          <button
            className={view === "documents" ? "active" : ""}
            onClick={() => nav("documents")}
          >
            <FolderOpen size={18} />
            Documents<span className="quiet-count">{docs.length}</span>
          </button>
          <button
            className={view === "activity" ? "active" : ""}
            onClick={() => nav("activity")}
          >
            <History size={18} />
            Activity
          </button>
          <button
            className={view === "settings" ? "active" : ""}
            onClick={() => nav("settings")}
          >
            <SlidersHorizontal size={18} />
            Local setup
          </button>
        </nav>
        <div className="sidebar-note">
          <div className="note-symbol">
            <ShieldCheck size={20} />
          </div>
          <strong>Your documents stay yours.</strong>
          <p>
            Processed on your machine.
            <br />
            Stored in your workspace.
          </p>
          <div className="local-caption">
            <span className="green-dot" />
            Local-first, always
          </div>
        </div>
        <div className="sidebar-bottom">
          <button onClick={() => setHelp(true)}>
            <CircleHelp size={17} />
            Quick guide
            <ArrowRight size={14} />
          </button>
          <div className="version">
            <span>Invoice Local / open source</span>
            <span>v0.1</span>
          </div>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div>
            <PanelLeftClose size={16} />
            <span className="top-divider" />
            Workspace
            <ChevronRight size={13} />
            <strong>
              {current
                ? current.number
                : view === "inbox"
                  ? "Review inbox"
                  : view === "documents"
                    ? "Documents"
                    : view === "settings"
                      ? "Local setup"
                      : "Activity"}
            </strong>
          </div>
          <div className="top-right">
            {ws?.capabilities.voice && (
              <button
                className="voice-button"
                disabled={voiceBusy}
                onClick={() => voiceInput.current?.click()}
              >
                {voiceBusy ? (
                  <LoaderCircle className="spin" size={14} />
                ) : (
                  <Mic size={14} />
                )}
                Ask with audio
              </button>
            )}
            <span className="local-status">
              <span className="green-dot" />
              Running locally
            </span>
            <button
              className="icon-button"
              aria-label="Open quick guide"
              onClick={() => setHelp(true)}
            >
              <CircleHelp size={17} />
            </button>
            <span className="user-avatar">ME</span>
          </div>
        </header>
        <main>
          {error && (
            <div className="error-banner" role="alert">
              <AlertTriangle size={16} />
              <span>{error}</span>
              <button aria-label="Dismiss error" onClick={() => setError("")}>
                <X size={16} />
              </button>
            </div>
          )}
          {!!voiceText && (
            <div className="voice-result">
              <div>
                <Mic size={14} />
                <span>“{voiceText}”</span>
                <button
                  className="icon-button"
                  aria-label="Dismiss voice result"
                  onClick={() => {
                    setVoiceText("");
                    setVoiceAnswer(null);
                  }}
                >
                  <X size={14} />
                </button>
              </div>
              {voiceAnswer && (
                <>
                  {voiceAnswer.model_notice && (
                    <p role="status">{voiceAnswer.model_notice}</p>
                  )}
                  <p>{voiceAnswer.answer}</p>
                  <div className="source-links">
                    {voiceAnswer.citations.map((r, i) => (
                      <button key={i} onClick={() => setEvidence(r)}>
                        <FileText size={12} />
                        {r.number} · p. {r.page}
                      </button>
                    ))}
                    <button disabled={voiceBusy} onClick={readAloud}>
                      <Volume2 size={13} />
                      Read aloud locally
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
          {ws?.worker_error && (
            <div className="error-banner" role="alert">
              <AlertTriangle size={16} />
              Worker could not start: {ws.worker_error}
            </div>
          )}
          {current ? (
            <>
              <button
                className="back"
                onClick={() => {
                  setSelected(null);
                  setEvidence(null);
                }}
              >
                <ArrowLeft size={15} />
                Back to review inbox
              </button>
              <div className="page-heading detail-heading">
                <div>
                  <div className="eyebrow">
                    RECONCILIATION / {current.order_number}
                  </div>
                  <h1>
                    {current.number} <Badge c={current} />
                  </h1>
                  <p>
                    {current.supplier}
                    <span className="inline-dot">·</span>
                    {date(current.date)}
                  </p>
                </div>
                <button
                  className="button secondary"
                  disabled={!current.approved}
                  onClick={() =>
                    window.location.assign(`/api/cases/${current.id}/report`)
                  }
                >
                  <ArrowDownToLine size={16} />
                  Export report
                </button>
              </div>
              {current.analysis_state !== "awaiting_approval" && (
                <div className="analysis-banner">
                  <LoaderCircle
                    size={15}
                    className={
                      ["failed", "cancelled"].includes(
                        current.analysis_state || "",
                      )
                        ? ""
                        : "spin"
                    }
                  />
                  {["failed", "cancelled"].includes(
                    current.analysis_state || "",
                  ) && (
                    <button
                      className="button secondary"
                      onClick={() => action(`/cases/${current.id}/use-rules`)}
                    >
                      Use deterministic checks
                    </button>
                  )}
                  <span>
                    {["failed", "cancelled"].includes(
                      current.analysis_state || "",
                    )
                      ? `Analysis needs attention: ${current.analysis_error}`
                      : "Local agents are preparing this case. Deterministic results are available below."}
                  </span>
                  {["failed", "cancelled"].includes(
                    current.analysis_state || "",
                  ) && (
                    <button
                      className="text-button"
                      onClick={() => action(`/cases/${current.id}/retry`)}
                    >
                      Retry analysis
                      <ArrowRight size={14} />
                    </button>
                  )}
                </div>
              )}
              <div className="case-layout">
                <section className="case-main">
                  <div className="case-summary">
                    <div>
                      <span>Invoice total</span>
                      <strong>{money(current.billed, current.currency)}</strong>
                    </div>
                    <div>
                      <span>Supported by deliveries</span>
                      <strong>
                        {money(current.recorded, current.currency)}
                      </strong>
                    </div>
                    <div
                      className={
                        nonzero(current.difference) ? "amber-text" : ""
                      }
                    >
                      <span>Difference</span>
                      <strong>
                        {money(current.difference, current.currency)}
                      </strong>
                    </div>
                  </div>
                  <div className="detail-tabs">
                    <button
                      className={tab === "findings" ? "selected" : ""}
                      onClick={() => setTab("findings")}
                    >
                      Findings <span>{current.findings.length}</span>
                    </button>
                    <button
                      className={tab === "items" ? "selected" : ""}
                      onClick={() => setTab("items")}
                    >
                      Line items <span>{current.lines.length}</span>
                    </button>
                    <button
                      className={tab === "sources" ? "selected" : ""}
                      onClick={() => setTab("sources")}
                    >
                      Source documents{" "}
                      <span>{current.document_ids.length}</span>
                    </button>
                    <button
                      className={tab === "draft" ? "selected" : ""}
                      onClick={() => {
                        setTab("draft");
                        loadDraft(current);
                      }}
                    >
                      Clarification
                    </button>
                  </div>
                  {tab === "draft" ? (
                    <div className="draft-editor">
                      <div className="section-caption">
                        A DRAFT, ALWAYS IN YOUR HANDS
                      </div>
                      <p>
                        Review this clarification before exporting it to your
                        email client. Invoice Local never sends email.
                      </p>
                      {draft ? (
                        <>
                          <label>
                            Subject
                            <input
                              value={draft.subject}
                              onChange={(e) => {
                                setDraft({
                                  ...draft,
                                  subject: e.target.value,
                                  approved: false,
                                });
                                setDraftDirty(true);
                              }}
                            />
                          </label>
                          <label>
                            Message
                            <textarea
                              value={draft.body}
                              onChange={(e) => {
                                setDraft({
                                  ...draft,
                                  body: e.target.value,
                                  approved: false,
                                });
                                setDraftDirty(true);
                              }}
                            />
                          </label>
                          <div className="draft-actions">
                            <button
                              className="button secondary"
                              disabled={saving}
                              onClick={() => saveDraft(false)}
                            >
                              Save draft
                            </button>
                            <button
                              className="button primary"
                              disabled={saving}
                              onClick={() => saveDraft(true)}
                            >
                              <Check size={14} />
                              Approve draft
                            </button>
                            <button
                              className="button secondary"
                              disabled={!draft.approved || draftDirty}
                              onClick={() =>
                                window.location.assign(
                                  `/api/drafts/${draft.id}/export`,
                                )
                              }
                            >
                              <ArrowDownToLine size={14} />
                              Export email
                            </button>
                          </div>
                        </>
                      ) : (
                        <p>Preparing the local draft…</p>
                      )}
                    </div>
                  ) : tab === "findings" ? (
                    <div className="findings">
                      {current.findings.length ? (
                        <>
                          <div className="section-caption">
                            WHAT NEEDS YOUR ATTENTION
                          </div>
                          {!!current.match_proposals?.length && (
                            <div className="match-proposals">
                              <h3>Suggested item matches</h3>
                              <p>
                                A trained model found possible matches. Compare
                                both records before accepting. Scores are
                                uncalibrated.
                              </p>
                              {current.match_proposals.map((p, i) => (
                                <div key={i}>
                                  <div>
                                    <strong>{p.invoice_description}</strong>
                                    <span>
                                      <ArrowRight size={12} />
                                      {p.order_description}
                                    </span>
                                    <small>
                                      Model score {p.score.toFixed(2)} ·{" "}
                                      {p.invoice_sku} → {p.order_sku}
                                    </small>
                                    <button
                                      className="text-button"
                                      onClick={() =>
                                        setEvidence({
                                          document_id: p.order_document,
                                          number: current.order_number,
                                          page: p.page,
                                        })
                                      }
                                    >
                                      Inspect order
                                      <ExternalLink size={12} />
                                    </button>
                                  </div>
                                  <div>
                                    <button
                                      className="button secondary"
                                      onClick={() =>
                                        decideMatch(current, p, false)
                                      }
                                    >
                                      Not a match
                                    </button>
                                    <button
                                      className="button primary"
                                      onClick={() =>
                                        decideMatch(current, p, true)
                                      }
                                    >
                                      Accept match
                                    </button>
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                          {current.findings.map((f, i) => (
                            <article className="finding" key={i}>
                              <div className="finding-mark">
                                <AlertTriangle size={17} />
                              </div>
                              <div>
                                <div className="finding-title">
                                  <h3>{f.title}</h3>
                                  <span>
                                    {f.severity === "error"
                                      ? "Verification failed"
                                      : "Needs review"}
                                  </span>
                                </div>
                                <p>{f.detail}</p>
                                <div className="finding-category">
                                  {f.category?.replaceAll("_", " ")}
                                </div>
                                {f.human_decision && (
                                  <div className="human-finding-review">
                                    <Check size={13} />
                                    <span>
                                      {f.human_decision.decision}:{" "}
                                      {f.human_decision.note}
                                    </span>
                                  </div>
                                )}
                                <button
                                  className="text-button finding-review-button"
                                  onClick={() => setReviewFinding(f)}
                                >
                                  <Pencil size={12} />
                                  Review finding
                                </button>
                                <div className="source-links">
                                  {f.refs.map((r, i) => (
                                    <button
                                      key={i}
                                      onClick={() => setEvidence(r)}
                                    >
                                      <FileText size={13} />
                                      {r.number}
                                      <span>p. {r.page}</span>
                                      <ExternalLink size={11} />
                                    </button>
                                  ))}
                                </div>
                              </div>
                            </article>
                          ))}
                        </>
                      ) : (
                        <div className="all-clear">
                          <CheckCheck size={30} />
                          <h3>All deterministic checks passed</h3>
                          <p>
                            Review the source documents before approving the
                            report.
                          </p>
                        </div>
                      )}
                      {current.investigation && (
                        <div className="agent-explanation">
                          <div className="section-caption">
                            INVESTIGATION NOTES
                          </div>
                          <p>{current.investigation.explanation}</p>
                          {current.investigation.model_notice && (
                            <p role="status">
                              {current.investigation.model_notice}
                            </p>
                          )}
                          {current.agent_review?.performed && (
                            <div>
                              <ShieldCheck size={14} />
                              <span>
                                {current.agent_review.supported
                                  ? "Review agent found the explanation supported"
                                  : "Review agent requested caution"}
                                : {current.agent_review.reason}
                              </span>
                            </div>
                          )}
                          <small>
                            Model explanations support review. Deterministic
                            findings establish the amounts and quantities.
                          </small>
                        </div>
                      )}
                      <div className="verification-note">
                        <ShieldCheck size={18} />
                        <div>
                          <strong>Checked against source records</strong>
                          <p>
                            Exact SKU matching · Decimal arithmetic · Quantity
                            and price verification
                          </p>
                        </div>
                      </div>
                    </div>
                  ) : tab === "items" ? (
                    <div className="table-scroll">
                      <table className="items-table">
                        <thead>
                          <tr>
                            <th>ITEM</th>
                            <th>BILLED QTY</th>
                            <th>RECORDED DELIVERY QTY¹</th>
                            <th>AMOUNT</th>
                            <th>STATUS</th>
                          </tr>
                        </thead>
                        <tbody>
                          {current.lines.map((l, i) => (
                            <tr key={i}>
                              <td>
                                <strong>{l.description}</strong>
                                <small>{l.sku}</small>
                              </td>
                              <td>{l.quantity}</td>
                              <td>{l.delivered}</td>
                              <td>{money(l.amount, current.currency)}</td>
                              <td>
                                <span className={"line-status " + l.status}>
                                  {l.status}
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      <p className="table-note">
                        ¹ Total recorded per SKU across delivery documents;
                        repeated SKUs share this quantity.
                      </p>
                    </div>
                  ) : (
                    <div className="source-list">
                      {docs
                        .filter((d) => current.document_ids.includes(d.id))
                        .map((d) => (
                          <div className="source-card" key={d.id}>
                            <FileText size={22} />
                            <div>
                              <strong>
                                {String(d.data?.number || d.filename)}
                              </strong>
                              <span>
                                {String(d.data?.kind || "Document").replace(
                                  "_",
                                  " ",
                                )}{" "}
                                · {d.filename}
                              </span>
                            </div>
                            <button
                              className="text-button"
                              onClick={() =>
                                setEvidence({
                                  document_id: d.id,
                                  number: String(d.data?.number),
                                  page: 1,
                                })
                              }
                            >
                              Inspect
                              <ArrowRight size={14} />
                            </button>
                          </div>
                        ))}
                    </div>
                  )}
                  <div className="approval-bar">
                    <div>
                      <strong>
                        {current.approved
                          ? "Report approved"
                          : "Ready for your decision"}
                      </strong>
                      <p>
                        Approval records your review. It does not authorize
                        payment.
                      </p>
                    </div>
                    <button
                      className={
                        "button " + (current.approved ? "secondary" : "primary")
                      }
                      disabled={
                        saving || current.analysis_state !== "awaiting_approval"
                      }
                      onClick={() => approve(current)}
                    >
                      {current.approved ? (
                        <>
                          <CheckCheck size={16} />
                          Revoke approval
                        </>
                      ) : (
                        <>
                          <Check size={16} />
                          Approve report
                        </>
                      )}
                    </button>
                  </div>
                </section>
                <aside className="evidence-panel">
                  <div className="panel-heading">
                    <div>
                      <FileText size={16} />
                      <strong>Evidence viewer</strong>
                    </div>
                    {evidence && (
                      <button
                        className="icon-button"
                        aria-label="Close evidence"
                        onClick={() => setEvidence(null)}
                      >
                        <X size={16} />
                      </button>
                    )}
                  </div>
                  {source ? (
                    <>
                      <div className="source-toolbar">
                        <span>
                          {evidence?.number} · p. {evidence?.page}
                        </span>
                        <button
                          className="icon-button"
                          aria-label="Correct extraction"
                          onClick={() => startEdit(source)}
                        >
                          <Pencil size={14} />
                        </button>
                        <a
                          href={`/api/documents/${source.id}/original#page=${evidence?.page}`}
                          target="_blank"
                          rel="noreferrer"
                          aria-label="Open original document"
                        >
                          <ExternalLink size={14} />
                        </a>
                      </div>
                      {source.filename.toLowerCase().endsWith(".pdf") ? (
                        <iframe
                          title="Original PDF document"
                          src={`/api/documents/${source.id}/original#page=${evidence?.page}`}
                        />
                      ) : /\.(png|jpe?g|tiff?|webp)$/i.test(source.filename) ? (
                        <div className="source-image">
                          <img
                            alt={`Original ${source.filename}`}
                            src={`/api/documents/${source.id}/original`}
                          />
                          <p>Original image · page {evidence?.page}</p>
                        </div>
                      ) : (
                        <div className="paper">
                          <div className="paper-label">
                            STRUCTURED SOURCE RECORD
                          </div>
                          <h3>{String(source.data?.supplier)}</h3>
                          <div className="paper-rule" />
                          <div className="paper-meta">
                            <span>
                              {String(source.data?.kind)
                                .replace("_", " ")
                                .toUpperCase()}
                            </span>
                            <strong>{String(source.data?.number)}</strong>
                          </div>
                          <p>
                            {String(source.data?.date)}
                            <br />
                            Order {String(source.data?.order_number)}
                          </p>
                          <div className="paper-lines">
                            {((source.data?.lines as Line[]) || []).map(
                              (l, i) => (
                                <div key={i}>
                                  <span>
                                    {l.description}
                                    <small>
                                      {l.quantity} ×{" "}
                                      {money(
                                        l.unit_price,
                                        String(source.data?.currency),
                                      )}
                                    </small>
                                  </span>
                                  <strong>
                                    {l.line_total
                                      ? money(
                                          l.line_total,
                                          String(source.data?.currency),
                                        )
                                      : "—"}
                                  </strong>
                                </div>
                              ),
                            )}
                          </div>
                          <div className="paper-total">
                            <span>Stated total</span>
                            <strong>
                              {source.data?.total
                                ? money(
                                    String(source.data.total),
                                    String(source.data.currency),
                                  )
                                : "Not provided"}
                            </strong>
                          </div>
                          <div className="paper-foot">
                            Structured source · original preserved locally
                          </div>
                        </div>
                      )}
                      <button
                        className="button secondary correct-button"
                        onClick={() => startEdit(source)}
                      >
                        <Pencil size={14} />
                        Correct extraction
                      </button>
                    </>
                  ) : (
                    <div className="evidence-empty">
                      <div className="document-illustration">
                        <FileText size={39} strokeWidth={1} />
                        <span>
                          <Search size={16} />
                        </span>
                      </div>
                      <h3>The evidence, right here.</h3>
                      <p>
                        Select a source reference to inspect the document
                        alongside its finding.
                      </p>
                      <span className="evidence-hint">
                        <ShieldCheck size={13} />
                        Originals are always preserved
                      </span>
                    </div>
                  )}
                </aside>
              </div>
            </>
          ) : view === "inbox" ? (
            <>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">A LITTLE CLARITY FOR YOUR BOOKS</div>
                  <h1>
                    Review inbox<span className="heading-dot">.</span>
                  </h1>
                  <p>The investigation is done. The decision is yours.</p>
                </div>
                <button
                  className="button primary"
                  onClick={() => fileInput.current?.click()}
                  disabled={uploading}
                >
                  {uploading ? (
                    <LoaderCircle size={16} className="spin" />
                  ) : (
                    <Plus size={17} />
                  )}
                  Import documents
                </button>
              </div>
              <div className="overview-grid">
                <button
                  className={
                    "metric review " +
                    (filter === "review" ? "metric-selected" : "")
                  }
                  onClick={() =>
                    setFilter(filter === "review" ? "all" : "review")
                  }
                >
                  <div>
                    <span>Needs your review</span>
                    <span className="metric-icon">
                      <Inbox size={17} />
                    </span>
                  </div>
                  <strong>{String(active.length).padStart(2, "0")}</strong>
                  <p>
                    <span className="amber-dot" />
                    {active.length
                      ? "Differences to investigate"
                      : "Your attention, where it matters"}
                    <ArrowRight size={14} />
                  </p>
                </button>
                <button
                  className="metric"
                  onClick={() =>
                    setFilter(filter === "matched" ? "all" : "matched")
                  }
                >
                  <div>
                    <span>Matched & verified</span>
                    <span className="metric-icon">
                      <CheckCheck size={18} />
                    </span>
                  </div>
                  <strong>{String(matched.length).padStart(2, "0")}</strong>
                  <p>
                    Ready for a final look
                    <ArrowRight size={14} />
                  </p>
                </button>
                <button
                  className="metric"
                  onClick={() =>
                    setFilter(filter === "approved" ? "all" : "approved")
                  }
                >
                  <div>
                    <span>Reports approved</span>
                    <span className="metric-icon">
                      <FileCheck2 size={17} />
                    </span>
                  </div>
                  <strong>{String(approved.length).padStart(2, "0")}</strong>
                  <p>
                    Reviewed by you
                    <ArrowRight size={14} />
                  </p>
                </button>
              </div>
              <div className="workspace-banner">
                <div className="banner-icon">
                  <Layers3 size={19} />
                </div>
                <div>
                  <strong>A clear trail from document to decision.</strong>
                  <span>
                    Every finding links back to its source. Every approval stays
                    in your hands.
                  </span>
                </div>
                <span className="banner-tag">
                  <ShieldCheck size={13} />
                  Evidence first
                </span>
              </div>
              <div className="list-heading">
                <h2>
                  Reconciliations <span>{cases.length}</span>
                </h2>
                <span className="live-label">
                  {pending ? (
                    <>
                      <LoaderCircle size={12} className="spin" />
                      {pending} processing
                    </>
                  ) : (
                    <>
                      <span className="green-dot" />
                      Workspace up to date
                    </>
                  )}
                </span>
              </div>
              <div className="list-controls">
                <div className="filter-tabs">
                  {[
                    ["all", "All invoices", cases.length],
                    ["review", "Needs review", active.length],
                    ["matched", "Matched", matched.length],
                    ["approved", "Approved", approved.length],
                  ].map(([key, label, n]) => (
                    <button
                      key={key}
                      className={filter === key ? "selected" : ""}
                      onClick={() => setFilter(String(key))}
                    >
                      {label}
                      <span>{n}</span>
                    </button>
                  ))}
                </div>
                <label className="search">
                  <Search size={15} />
                  <input
                    placeholder="Search invoices…"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    aria-label="Search invoices"
                  />
                  <kbd>⌕</kbd>
                </label>
              </div>
              <div className="invoice-table table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>INVOICE / SUPPLIER</th>
                      <th>STATUS</th>
                      <th>INVOICE TOTAL</th>
                      <th>DIFFERENCE</th>
                      <th>DOCUMENTS</th>
                      <th>DATE</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((c) => (
                      <tr
                        key={c.id}
                        onClick={() => {
                          setSelected(c.id);
                          setTab("findings");
                        }}
                        tabIndex={0}
                        onKeyDown={(e) =>
                          e.key === "Enter" && setSelected(c.id)
                        }
                        aria-label={`Review ${c.number}`}
                      >
                        <td>
                          <div className="invoice-name">
                            <div
                              className={
                                "file-icon " +
                                (c.status === "needs_review" && !c.approved
                                  ? "file-amber"
                                  : "")
                              }
                            >
                              <FileText size={19} />
                            </div>
                            <div>
                              <strong>{c.number}</strong>
                              <span>{c.supplier}</span>
                            </div>
                          </div>
                        </td>
                        <td>
                          <Badge c={c} />
                        </td>
                        <td className="number">
                          {money(c.billed, c.currency)}
                          <small>{c.currency}</small>
                        </td>
                        <td
                          className={
                            "number " +
                            (nonzero(c.difference) ? "amber-text" : "muted")
                          }
                        >
                          {nonzero(c.difference)
                            ? money(c.difference, c.currency)
                            : "—"}
                        </td>
                        <td>
                          <span className="doc-count">
                            <Layers3 size={14} />
                            {c.document_ids.length} documents
                          </span>
                        </td>
                        <td className="date-cell">{date(c.date)}</td>
                        <td>
                          <ChevronRight size={16} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!filtered.length && (
                  <div className="empty-state">
                    <div className="empty-icon">
                      <Inbox size={30} strokeWidth={1.3} />
                    </div>
                    <h3>
                      {cases.length
                        ? "No invoices in this view"
                        : pending
                          ? "Preparing your documents…"
                          : "A fresh start for your invoices."}
                    </h3>
                    <p>
                      {cases.length
                        ? "Try another filter or search term."
                        : pending
                          ? "You can keep working while the local worker reconciles your records."
                          : "Import your invoices, purchase orders, and delivery records. We’ll help you connect the dots."}
                    </p>
                    {!cases.length && !pending && (
                      <div>
                        <button
                          className="button primary"
                          onClick={() => fileInput.current?.click()}
                        >
                          <Upload size={15} />
                          Import documents
                        </button>
                        {!docs.length && (
                          <button className="button secondary" onClick={demo}>
                            Try an example
                            <ArrowRight size={15} />
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                )}
                <div className="table-footer">
                  <span>
                    {filtered.length} reconciliation
                    {filtered.length === 1 ? "" : "s"}
                  </span>
                  <span>
                    <ShieldCheck size={13} />
                    Prepared locally. Reviewed by you.
                  </span>
                </div>
              </div>
              {!!docs.filter((d) => d.state === "needs_input").length && (
                <button
                  className="waiting-note"
                  onClick={() => nav("documents")}
                >
                  <AlertTriangle size={15} />
                  {docs.filter((d) => d.state === "needs_input").length}{" "}
                  document(s) need a verified extraction
                  <ArrowRight size={14} />
                </button>
              )}
              <div className="bottom-help">
                <div>
                  <span className="mini-rule" />
                  LESS CHECKING. MORE CERTAINTY.
                </div>
                <p>A quiet workspace for the details that matter.</p>
              </div>
            </>
          ) : view === "documents" ? (
            <>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">YOUR SOURCE OF TRUTH</div>
                  <h1>
                    Documents<span className="heading-dot">.</span>
                  </h1>
                  <p>Original records, preserved alongside every extraction.</p>
                </div>
                <button
                  className="button primary"
                  onClick={() => fileInput.current?.click()}
                >
                  <Plus size={16} />
                  Import documents
                </button>
              </div>
              <div className="info-strip">
                <Folder size={16} />
                <span>
                  {ws?.watch
                    ? `Watching ${ws.watch}`
                    : "Import files here, or start with invoice --watch /path/to/folder."}
                </span>
              </div>
              <label className="search doc-search">
                <Search size={15} />
                <input
                  aria-label="Search documents"
                  placeholder="Search documents…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </label>
              <div className="documents-grid">
                {docs
                  .filter((d) =>
                    `${d.filename} ${d.data?.supplier || ""}`
                      .toLowerCase()
                      .includes(query.toLowerCase()),
                  )
                  .map((d) => (
                    <article className="document-card" key={d.id}>
                      <div className="doc-card-top">
                        <div className="file-icon">
                          <FileText size={22} />
                        </div>
                        <span className={"state " + d.state}>
                          {d.state.replace("_", " ")}
                        </span>
                      </div>
                      <h3>{String(d.data?.number || d.filename)}</h3>
                      <p>
                        {String(
                          d.data?.supplier || "Awaiting verified extraction",
                        )}
                      </p>
                      <div className="doc-card-meta">
                        {String(
                          d.data?.kind || d.filename.split(".").pop(),
                        ).replace("_", " ")}
                        <span>Original preserved</span>
                      </div>
                      {d.error && <p className="doc-error">{d.error}</p>}
                      {[
                        "queued",
                        "processing",
                        "needs_input",
                        "cancelled",
                      ].includes(d.state) && (
                        <div className="job-actions">
                          {["queued", "processing"].includes(d.state) ? (
                            <button
                              onClick={() =>
                                action(`/documents/${d.id}/cancel`)
                              }
                            >
                              <X size={12} />
                              Cancel processing
                            </button>
                          ) : (
                            <button
                              onClick={() => action(`/documents/${d.id}/retry`)}
                            >
                              <ArrowRight size={12} />
                              Retry extraction
                            </button>
                          )}
                        </div>
                      )}
                      {d.state === "ready" && (
                        <div className="job-actions">
                          <button
                            onClick={() => action(`/documents/${d.id}/retry`)}
                          >
                            <ArrowRight size={12} />
                            Reprocess original
                          </button>
                        </div>
                      )}
                      <div className="doc-card-actions">
                        <a
                          href={`/api/documents/${d.id}/original`}
                          target="_blank"
                          rel="noreferrer"
                        >
                          <ExternalLink size={14} />
                          Original
                        </a>
                        <button onClick={() => startEdit(d)}>
                          <Pencil size={14} />
                          {d.data ? "Edit extraction" : "Add extraction"}
                        </button>
                      </div>
                    </article>
                  ))}
              </div>
              {!docs.length && (
                <div className="empty-state">
                  <FolderOpen size={32} />
                  <h3>Your documents belong here.</h3>
                  <p>
                    Import PDFs or structured JSON records. Automatic PDF
                    extraction uses your configured local model.
                  </p>
                  <button
                    className="button secondary"
                    onClick={() => fileInput.current?.click()}
                  >
                    Choose files
                    <Upload size={14} />
                  </button>
                </div>
              )}
            </>
          ) : view === "settings" ? (
            <>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">ON YOUR TERMS. ON YOUR MACHINE.</div>
                  <h1>
                    Local setup<span className="heading-dot">.</span>
                  </h1>
                  <p>
                    A transparent view of what is running in this workspace.
                  </p>
                </div>
              </div>
              <WorkspaceSetup
                documentCount={docs.length}
                onChanged={refresh}
                onError={setError}
              />
            </>
          ) : (
            <>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">AN INSPECTABLE PROCESS</div>
                  <h1>
                    Activity<span className="heading-dot">.</span>
                  </h1>
                  <p>A local record of imports, corrections, and decisions.</p>
                </div>
              </div>
              <div className="activity-list">
                {ws?.events.map((e) => (
                  <article key={e.id}>
                    <div className="activity-mark">
                      {e.action.includes("approved") ? (
                        <Check size={17} />
                      ) : e.action.includes("correct") ? (
                        <Pencil size={16} />
                      ) : (
                        <FileText size={16} />
                      )}
                    </div>
                    <div>
                      <strong>{e.action.replaceAll("_", " ")}</strong>
                      <p>
                        {e.detail.startsWith("{")
                          ? "Structured workflow evidence and provenance are retained below."
                          : e.detail}
                      </p>
                      {e.detail.startsWith("{") && (
                        <details>
                          <summary>Inspect event details</summary>
                          <pre>
                            {JSON.stringify(JSON.parse(e.detail), null, 2)}
                          </pre>
                        </details>
                      )}
                    </div>
                    <time>{new Date(e.created).toLocaleString()}</time>
                  </article>
                ))}
                {!ws?.events.length && (
                  <div className="empty-state">
                    <History size={30} />
                    <h3>Every decision leaves a trail.</h3>
                    <p>Your workspace activity will appear here.</p>
                  </div>
                )}
              </div>
            </>
          )}
        </main>
        <footer className="main-footer">
          <span>
            <span className="green-dot" />
            All files stored locally
          </span>
          <span>
            Built for a human in the loop.
            <span className="footer-square">▧</span>
          </span>
        </footer>
      </div>
      {notice && (
        <div className="toast" role="status">
          <Check size={17} />
          {notice}
          <button
            onClick={() => setNotice("")}
            aria-label="Dismiss notification"
          >
            <X size={14} />
          </button>
        </div>
      )}
      {reviewFinding && current && (
        <FindingDecision
          title={reviewFinding.title}
          onClose={() => setReviewFinding(null)}
          onSave={async (decision, note) => {
            await api(`/cases/${current.id}/findings/${reviewFinding.id}`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                decision,
                note,
                updated: current.updated,
              }),
            });
            await refresh();
            setNotice(
              "Finding review saved. Source evidence remains in the report.",
            );
          }}
        />
      )}
      {edit && (
        <div className="modal-backdrop">
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="edit-title"
          >
            <div className="modal-title">
              <div>
                <span className="eyebrow">VERIFIED EXTRACTION</span>
                <h2 id="edit-title">{edit.filename}</h2>
              </div>
              <button
                className="icon-button"
                onClick={() => setEdit(null)}
                aria-label="Close editor"
              >
                <X size={20} />
              </button>
            </div>
            <p>
              Check each field against the original document. Link records with
              the same order reference and SKU. Your correction and the previous
              values stay in the audit history.
            </p>
            <a
              href={`/api/documents/${edit.id}/original`}
              target="_blank"
              rel="noreferrer"
              className="text-button"
            >
              Open original
              <ExternalLink size={14} />
            </a>
            {error && (
              <div className="error-banner" role="alert">
                {error}
                <button
                  onClick={() => setError("")}
                  aria-label="Dismiss editor error"
                >
                  <X size={14} />
                </button>
              </div>
            )}
            <ExtractionEditor value={editText} onChange={setEditText} />
            <div className="modal-footer">
              <span>
                Related report approvals will be reset if evidence changes.
              </span>
              <button
                className="button primary"
                disabled={saving}
                onClick={saveEdit}
              >
                {saving ? (
                  <LoaderCircle size={16} className="spin" />
                ) : (
                  <Check size={16} />
                )}
                Save & verify
              </button>
            </div>
          </section>
        </div>
      )}
      {help && (
        <div className="modal-backdrop">
          <section
            className="modal help-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="help-title"
          >
            <div className="modal-title">
              <h2 id="help-title">A clearer way to reconcile.</h2>
              <button
                className="icon-button"
                onClick={() => setHelp(false)}
                aria-label="Close guide"
              >
                <X size={20} />
              </button>
            </div>
            {[
              [
                "01",
                "Bring the records together",
                "Import invoices, orders, and deliveries as PDFs or structured records. With OCR and local inference configured, extraction happens in the background. You can correct fields at any time.",
              ],
              [
                "02",
                "Follow the evidence",
                "Open an invoice to compare billed items with exact-SKU order and delivery records. Every finding links to its source.",
              ],
              [
                "03",
                "Make the final call",
                "Correct fields or add missing documents, then approve a report to export it. Approval never sends a message or moves money.",
              ],
            ].map(([n, t, p]) => (
              <div className="guide-step" key={n}>
                <span>{n}</span>
                <div>
                  <h3>{t}</h3>
                  <p>{p}</p>
                </div>
              </div>
            ))}
            <div className="help-note">
              <ShieldCheck size={20} />
              <p>
                Deterministic checks verify amounts and quantities. Configured
                local models extract fields, suggest item matches, investigate,
                and review explanations. Check Local setup to see which
                capabilities are enabled. Data stays on this machine.
              </p>
            </div>
            <button className="button primary" onClick={() => setHelp(false)}>
              Back to workspace
              <ArrowRight size={15} />
            </button>
          </section>
        </div>
      )}
    </div>
  );
}
function ExtractionEditor({
  value,
  onChange,
}: {
  value: string;
  onChange: (s: string) => void;
}) {
  const d = JSON.parse(value);
  const update = (key: string, v: unknown) =>
    onChange(JSON.stringify({ ...d, [key]: v }, null, 2));
  const lineUpdate = (i: number, k: string, v: unknown) =>
    update(
      "lines",
      d.lines.map((l: Record<string, unknown>, n: number) =>
        n === i ? { ...l, [k]: v } : l,
      ),
    );
  return (
    <div className="extraction-form">
      <div className="field-grid">
        <label>
          Record type
          <select
            value={d.kind}
            onChange={(e) => update("kind", e.target.value)}
          >
            <option value="invoice">Invoice</option>
            <option value="purchase_order">Purchase order</option>
            <option value="delivery">Delivery record</option>
          </select>
        </label>
        {[
          ["number", "Document number"],
          ["supplier", "Supplier"],
          ["order_number", "Order reference"],
          ["currency", "Currency"],
          ["date", "Document date"],
          ["total", "Stated total"],
          ["subtotal", "Stated subtotal"],
          ["tax_total", "Stated tax total"],
          ["discount", "Document discount (after tax)"],
          ["total_evidence", "Stated total source quote"],
        ].map(([key, label]) => (
          <label key={key}>
            {label}
            <input
              type={
                key === "date"
                  ? "date"
                  : ["total", "subtotal", "tax_total", "discount"].includes(key)
                    ? "number"
                    : "text"
              }
              step="any"
              value={d[key] ?? ""}
              onChange={(e) =>
                update(
                  key,
                  ["total", "subtotal", "tax_total"].includes(key) &&
                    e.target.value === ""
                    ? null
                    : e.target.value,
                )
              }
            />
          </label>
        ))}
      </div>
      <div className="extraction-lines-heading">
        <h3>Line items</h3>
        <button
          className="text-button"
          onClick={() =>
            update("lines", [
              ...d.lines,
              {
                sku: "",
                description: "",
                quantity: "1",
                unit_price: "0",
                page: 1,
                evidence: "",
              },
            ])
          }
        >
          <Plus size={14} />
          Add item
        </button>
      </div>
      {d.lines.map((l: Record<string, string | number>, i: number) => (
        <div className="extraction-line" key={i}>
          <div className="line-number">
            ITEM {String(i + 1).padStart(2, "0")}
            <button
              className="icon-button"
              aria-label={`Remove item ${i + 1}`}
              disabled={d.lines.length === 1}
              onClick={() =>
                update(
                  "lines",
                  d.lines.filter((_: unknown, n: number) => n !== i),
                )
              }
            >
              <X size={13} />
            </button>
          </div>
          <div className="field-grid">
            <label>
              SKU / item code
              <input
                value={l.sku}
                onChange={(e) => lineUpdate(i, "sku", e.target.value)}
              />
            </label>
            <label>
              Description
              <input
                value={l.description}
                onChange={(e) => lineUpdate(i, "description", e.target.value)}
              />
            </label>
            <label>
              Quantity
              <input
                type="number"
                step="any"
                value={l.quantity}
                onChange={(e) => lineUpdate(i, "quantity", e.target.value)}
              />
            </label>
            <label>
              Unit price
              <input
                type="number"
                step="any"
                value={l.unit_price ?? ""}
                onChange={(e) =>
                  lineUpdate(
                    i,
                    "unit_price",
                    d.kind === "delivery" && e.target.value === ""
                      ? null
                      : e.target.value,
                  )
                }
              />
            </label>
            {[
              ["unit", "Unit"],
              ["discount", "Line discount"],
              ["tax_rate", "Tax rate (fraction, e.g. 0.10)"],
              ["tax_amount", "Stated tax amount"],
              ["line_total", "Stated line total"],
            ].map(([key, label]) => (
              <label key={key}>
                {label}
                <input
                  type={key === "unit" ? "text" : "number"}
                  step="any"
                  value={l[key] ?? (key === "unit" ? "each" : "")}
                  onChange={(e) =>
                    lineUpdate(
                      i,
                      key,
                      ["tax_amount", "line_total"].includes(key) &&
                        e.target.value === ""
                        ? null
                        : e.target.value,
                    )
                  }
                />
              </label>
            ))}
            <label>
              Source page
              <input
                type="number"
                min="1"
                value={l.page}
                onChange={(e) => lineUpdate(i, "page", Number(e.target.value))}
              />
            </label>
            <label>
              Source quote (optional)
              <input
                value={l.evidence || ""}
                onChange={(e) => lineUpdate(i, "evidence", e.target.value)}
              />
            </label>
          </div>
        </div>
      ))}
    </div>
  );
}
function Badge({ c }: { c: Case }) {
  return (
    <span
      className={
        "badge " +
        (c.approved
          ? "approved"
          : c.status === "matched"
            ? "matched"
            : "review")
      }
    >
      {c.approved ? (
        <CheckCheck size={12} />
      ) : c.status === "matched" ? (
        <Check size={12} />
      ) : (
        <span className="amber-dot" />
      )}
      {c.approved
        ? "Approved"
        : c.status === "matched"
          ? "Matched"
          : "Needs review"}
    </span>
  );
}
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
