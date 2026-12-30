import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type FormEvent, type KeyboardEvent } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  Activity, ArrowUpRight, BookOpen, Check, CheckCircle2,
  CircleHelp, FilePlus2, FileText, FlaskConical, FolderOpen, LogOut, Menu,
  MessageSquare, MoreHorizontal, Plus, Search, Send, ShieldCheck, Sparkles,
  Stethoscope, Trash2, UploadCloud, X,
} from "lucide-react";
import { useAuth } from "../AuthContext";
import { api, streamChat } from "../api";
import type { ChatMessage, EvidenceSource, Thread, UploadedDocument } from "../types";

const promptCards = [
  { icon: BookOpen, title: "Explore a research topic", prompt: "Find and summarise recent biomedical research on " },
  { icon: FlaskConical, title: "Compare clinical evidence", prompt: "Compare the evidence and limitations across studies on " },
  { icon: FileText, title: "Understand a paper", prompt: "Explain the key findings, methodology and limitations of my uploaded paper." },
];

function fileSize(value: number | null) {
  if (!value) return "PDF document";
  return value >= 1024 * 1024 ? `${(value / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(value / 1024))} KB`;
}

export function Workspace() {
  const { user, signOut } = useAuth();
  const [threads, setThreads] = useState<Thread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [documents, setDocuments] = useState<UploadedDocument[]>([]);
  const [evidenceSources, setEvidenceSources] = useState<EvidenceSource[]>([]);
  const [draft, setDraft] = useState("");
  const [loadingThreads, setLoadingThreads] = useState(true);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [sending, setSending] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const activeThread = useMemo(
    () => threads.find((thread) => thread.id === activeThreadId) ?? null,
    [threads, activeThreadId],
  );
  const filteredThreads = useMemo(
    () => threads.filter((thread) => thread.title.toLowerCase().includes(searchQuery.toLowerCase())),
    [threads, searchQuery],
  );

  const refreshThreads = useCallback(async () => {
    const result = await api.threads();
    setThreads(result);
    return result;
  }, []);

  const refreshDocuments = useCallback(async (threadId: string) => {
    const result = await api.documents(threadId);
    setDocuments(result);
  }, []);

  const createConversation = useCallback(async () => {
    const thread = await api.createThread();
    setThreads((current) => [thread, ...current]);
    setActiveThreadId(thread.id);
    setMessages([]);
    setDocuments([]);
    setEvidenceSources([]);
    setMobileSidebarOpen(false);
    return thread.id;
  }, []);

  useEffect(() => {
    let alive = true;
    async function bootstrap() {
      try {
        const result = await api.threads();
        if (!alive) return;
        setThreads(result);
        if (result.length) {
          setActiveThreadId(result[0].id);
        } else {
          const created = await api.createThread();
          if (!alive) return;
          setThreads([created]);
          setActiveThreadId(created.id);
        }
      } catch (err) {
        if (alive) setError(err instanceof Error ? err.message : "Could not load your conversations.");
      } finally {
        if (alive) setLoadingThreads(false);
      }
    }
    void bootstrap();
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    let alive = true;
    const checkApi = async () => {
      try {
        const result = await api.health();
        if (alive) setApiOnline(result.status === "ok");
      } catch {
        if (alive) setApiOnline(false);
      }
    };
    void checkApi();
    const timer = window.setInterval(() => void checkApi(), 45_000);
    return () => { alive = false; window.clearInterval(timer); };
  }, []);

  useEffect(() => {
    if (!activeThreadId) return;
    let alive = true;
    setLoadingMessages(true);
    setError("");
    Promise.all([api.messages(activeThreadId), api.documents(activeThreadId)])
      .then(([history, files]) => {
        if (!alive) return;
        setMessages(history);
        setDocuments(files);
        setEvidenceSources([]);
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : "Could not load this conversation.");
      })
      .finally(() => { if (alive) setLoadingMessages(false); });
    return () => { alive = false; };
  }, [activeThreadId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: sending ? "smooth" : "auto", block: "end" });
  }, [messages, sending]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 3600);
    return () => window.clearTimeout(timer);
  }, [notice]);

  async function sendMessage(text: string) {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setError("");
    const threadId = activeThreadId ?? await createConversation();

    const userMessage: ChatMessage = { id: crypto.randomUUID(), role: "user", content: trimmed };
    const assistantId = crypto.randomUUID();
    const assistantMessage: ChatMessage = { id: assistantId, role: "assistant", content: "", streaming: true };
    setMessages((current) => [...current, userMessage, assistantMessage]);
    setDraft("");
    setSending(true);

    try {
      await streamChat(threadId, trimmed, (token) => {
        setMessages((current) => current.map((item) =>
          item.id === assistantId ? { ...item, content: item.content + token } : item,
        ));
      }, (sources) => setEvidenceSources(sources));
      setMessages((current) => current.map((item) =>
        item.id === assistantId ? { ...item, streaming: false } : item,
      ));
      await refreshThreads();
    } catch (err) {
      const message = err instanceof Error ? err.message : "The assistant could not finish.";
      setMessages((current) => current.map((item) =>
        item.id === assistantId
          ? { ...item, content: item.content || message, streaming: false }
          : item,
      ));
      setError(message);
    } finally {
      setSending(false);
      inputRef.current?.focus();
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await sendMessage(draft);
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void sendMessage(draft);
    }
  }

  async function uploadFiles(fileList: FileList | File[]) {
    if (!activeThreadId || !fileList.length) return;
    const files = Array.from(fileList);
    if (files.length > 5) {
      setError("Upload at most 5 PDFs at a time.");
      return;
    }
    if (files.reduce((total, file) => total + file.size, 0) > 50 * 1024 * 1024) {
      setError("The combined upload size must not exceed 50 MB.");
      return;
    }
    const invalid = files.find((file) => file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf"));
    if (invalid) {
      setError(`${invalid.name} is not a PDF file.`);
      return;
    }
    const oversized = files.find((file) => file.size > 25 * 1024 * 1024);
    if (oversized) {
      setError(`${oversized.name} exceeds the 25 MB upload limit.`);
      return;
    }
    setUploading(true);
    setError("");
    try {
      const result = await api.uploadDocuments(activeThreadId, files);
      await refreshDocuments(activeThreadId);
      const items = Object.values(result.documents);
      const added = items.filter((item) => !item.duplicate).length;
      const duplicate = items.length - added;
      setNotice(`Added ${added} document${added === 1 ? "" : "s"}${duplicate ? `; skipped ${duplicate} duplicate(s)` : ""}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed. Please try again.");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  async function removeDocument(document: UploadedDocument) {
    if (!activeThreadId || !window.confirm(`Delete ${document.filename} and its indexed content?`)) return;
    try {
      await api.deleteDocument(activeThreadId, document.id);
      await refreshDocuments(activeThreadId);
      setNotice("Document deleted from this conversation.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete this document.");
    }
  }

  async function removeConversation(thread: Thread) {
    if (!window.confirm("Delete this conversation and all PDFs uploaded to it? This cannot be undone.")) return;
    try {
      await api.deleteThread(thread.id);
      const remaining = await refreshThreads();
      if (activeThreadId === thread.id) {
        if (remaining.length) setActiveThreadId(remaining[0].id);
        else await createConversation();
      }
      setNotice("Conversation and its uploaded documents were deleted.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete this conversation.");
    }
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
    if (event.dataTransfer.files.length) void uploadFiles(event.dataTransfer.files);
  }

  return (
    <div className="workspace-shell">
      <aside className={`sidebar ${mobileSidebarOpen ? "sidebar-open" : ""}`}>
        <div className="sidebar-brand">
          <span className="brand-symbol"><Stethoscope size={19} /></span>
          <span className="brand-name">medassist<span> research</span></span>
          <button className="icon-button sidebar-close" onClick={() => setMobileSidebarOpen(false)} aria-label="Close menu"><X size={18} /></button>
        </div>

        <button className="new-chat-button" onClick={() => void createConversation()}>
          <Plus size={17} /> <span>New research chat</span> <span className="shortcut">⌘ K</span>
        </button>

        <div className="sidebar-label">WORKSPACE</div>
        <div className="sidebar-nav-item active"><Activity size={16} /><span>Research assistant</span><span className="nav-live-dot" /></div>
        <div className="sidebar-nav-item muted"><FolderOpen size={16} /><span>Document library</span><span className="nav-count">{documents.length}</span></div>

        <div className="sidebar-section-heading">
          <span>RECENT CONVERSATIONS</span>
          <span>{threads.length}</span>
        </div>
        <div className="thread-search">
          <Search size={14} />
          <input value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} placeholder="Find a conversation" aria-label="Search conversations" />
        </div>
        <div className="thread-list">
          {loadingThreads ? <div className="sidebar-loading"><span className="small-spinner" /> Loading chats…</div> :
            filteredThreads.length ? filteredThreads.map((thread) => (
              <div key={thread.id} className={`thread-row ${thread.id === activeThreadId ? "selected" : ""}`}>
                <button className="thread-select" onClick={() => { setActiveThreadId(thread.id); setMobileSidebarOpen(false); }}>
                  <MessageSquare size={15} />
                  <span>{thread.title || "New research"}</span>
                </button>
                <button className="thread-delete" onClick={() => void removeConversation(thread)} aria-label={`Delete ${thread.title}`}><Trash2 size={13} /></button>
              </div>
            )) : <div className="sidebar-empty">{searchQuery ? "No matching conversations." : "Your conversations will appear here."}</div>}
        </div>

        <div className="sidebar-bottom">
          <div className="sidebar-help"><CircleHelp size={16} /><span>Research tool guide</span><ArrowUpRight size={13} /></div>
          <div className="profile-card">
            <div className="avatar">{user?.fullName?.slice(0, 1).toUpperCase() || "R"}</div>
            <div className="profile-meta"><strong>{user?.fullName || "Researcher"}</strong><span>{user?.email}</span></div>
            <button className="icon-button signout-button" onClick={() => void signOut()} aria-label="Sign out"><LogOut size={16} /></button>
          </div>
        </div>
      </aside>

      {mobileSidebarOpen && <button className="mobile-scrim" onClick={() => setMobileSidebarOpen(false)} aria-label="Close navigation" />}

      <main className="workspace-main">
        <header className="topbar">
          <div className="topbar-left">
            <button className="icon-button mobile-menu" onClick={() => setMobileSidebarOpen(true)} aria-label="Open navigation"><Menu size={19} /></button>
            <div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>Research assistant</strong></div>
          </div>
          <div className="topbar-right">
            <div className={`online-status ${apiOnline === false ? "offline" : ""}`}><span /> {apiOnline === null ? "Connecting to API" : apiOnline ? "API connected" : "API unavailable"}</div>
            <div className="topbar-divider" />
            <div className="topbar-avatar">{user?.fullName?.slice(0, 1).toUpperCase() || "R"}</div>
          </div>
        </header>

        <div className="workspace-content">
          <div className="chat-column">
            <div className="chat-heading">
              <div className="chat-heading-icon"><Sparkles size={18} /></div>
              <div>
                <div className="eyebrow">YOUR AI RESEARCH PARTNER</div>
                <h1>{activeThread?.title && activeThread.title !== "New research" ? activeThread.title : "Medical research assistant"}</h1>
              </div>
              <div className="chat-heading-actions">
                <span className="model-pill"><span /> Evidence mode</span>
                <button className="icon-button" aria-label="Conversation options"><MoreHorizontal size={19} /></button>
              </div>
            </div>

            <div className="conversation-scroll">
              {loadingMessages ? (
                <div className="conversation-loading"><span className="loader-ring" /> Opening your research conversation…</div>
              ) : messages.length === 0 ? (
                <div className="welcome-state">
                  <div className="welcome-orb"><Stethoscope size={28} /></div>
                  <div className="eyebrow">A CLEARER VIEW OF THE EVIDENCE</div>
                  <h2>What are you researching<br /><em>today?</em></h2>
                  <p>Ask a biomedical question, search the literature or upload a paper. I’ll help you explore the evidence and keep the source context close.</p>

                  <div className="prompt-grid">
                    {promptCards.map((card) => {
                      const Icon = card.icon;
                      return (
                        <button key={card.title} className="prompt-card" onClick={() => {
                          setDraft(card.prompt);
                          inputRef.current?.focus();
                        }}>
                          <span className="prompt-icon"><Icon size={18} /></span>
                          <span><strong>{card.title}</strong><small>Start with a suggested question</small></span>
                          <ArrowUpRight size={15} className="prompt-arrow" />
                        </button>
                      );
                    })}
                  </div>
                  <div className="welcome-note"><ShieldCheck size={15} /> Designed for research and education — not clinical decision-making.</div>
                </div>
              ) : (
                <div className="message-list">
                  {messages.map((message) => (
                    <article key={message.id ?? `${message.role}-${message.content.slice(0, 12)}`} className={`message-row ${message.role}`}>
                      <div className={`message-avatar ${message.role}`}>
                        {message.role === "assistant" ? <Stethoscope size={17} /> : (user?.fullName?.slice(0, 1).toUpperCase() || "R")}
                      </div>
                      <div className="message-body">
                        <div className="message-meta"><strong>{message.role === "assistant" ? "MedAssist" : "You"}</strong><span>{message.role === "assistant" ? "Research assistant" : "Your question"}</span></div>
                        {message.role === "assistant" ? (
                          <div className="markdown-content">
                            {message.content ? <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown> : <span className="typing-dots"><i /><i /><i /></span>}
                            {message.streaming && <span className="stream-cursor" />}
                          </div>
                        ) : <p className="user-message-text">{message.content}</p>}
                      </div>
                    </article>
                  ))}
                  <div ref={endRef} />
                </div>
              )}
              <div ref={endRef} />
            </div>

            {error && <div className="inline-error" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss"><X size={14} /></button></div>}
            {notice && <div className="inline-notice" role="status"><CheckCircle2 size={15} /><span>{notice}</span><button onClick={() => setNotice("")} aria-label="Dismiss"><X size={14} /></button></div>}

            <div className="composer-area">
              <form className="composer" onSubmit={handleSubmit}>
                <textarea
                  ref={inputRef}
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  onKeyDown={handleComposerKeyDown}
                  placeholder="Ask a medical research question…"
                  rows={1}
                  maxLength={12000}
                  disabled={sending || loadingThreads}
                  aria-label="Your message"
                />
                <div className="composer-toolbar">
                  <div className="composer-tools">
                    <button type="button" className="composer-tool" onClick={() => fileInputRef.current?.click()}><FilePlus2 size={15} /> Add PDF</button>
                    <input ref={fileInputRef} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(event) => {
                      if (event.target.files) void uploadFiles(event.target.files);
                    }} />
                    <span className="composer-hint">Shift + Enter for a new line</span>
                  </div>
                  <button className="send-button" type="submit" disabled={!draft.trim() || sending} aria-label="Send message">
                    {sending ? <span className="small-spinner light" /> : <Send size={16} />}
                  </button>
                </div>
              </form>
              <p className="composer-disclaimer">AI can make mistakes. Verify important findings with the original publication or regulator source.</p>
            </div>
          </div>

          <aside className="context-panel" onDragOver={(event) => { event.preventDefault(); setDragActive(true); }} onDragLeave={() => setDragActive(false)} onDrop={onDrop}>
            <div className="context-panel-heading">
              <div><span className="eyebrow">RESEARCH CONTEXT</span><h2>Sources & files</h2></div>
              <button className="icon-button" onClick={() => fileInputRef.current?.click()} aria-label="Upload documents"><Plus size={17} /></button>
            </div>

            <div className={`upload-zone ${dragActive ? "drag-active" : ""} ${uploading ? "uploading" : ""}`} onClick={() => fileInputRef.current?.click()} role="button" tabIndex={0} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") fileInputRef.current?.click(); }}>
              {uploading ? <span className="loader-ring" /> : <span className="upload-icon"><UploadCloud size={20} /></span>}
              <strong>{uploading ? "Adding your documents…" : "Add research papers"}</strong>
              <span>{uploading ? "Extracting text and indexing" : "Drop PDFs here or browse files"}</span>
              <small>PDF · 25 MB each · 50 MB total · 500 pages</small>
            </div>

            <div className="files-heading"><span>IN THIS CONVERSATION</span><span className="file-count">{documents.length}</span></div>
            {documents.length ? (
              <div className="document-list">
                {documents.map((document) => (
                  <div className="document-card" key={document.id}>
                    <div className="document-icon"><FileText size={17} /></div>
                    <div className="document-info">
                      <strong title={document.filename}>{document.filename}</strong>
                      <span>{document.pages ?? "—"} pages · {fileSize(document.fileSize)}</span>
                      <span className="document-status"><Check size={11} /> Indexed for retrieval</span>
                    </div>
                    <button className="document-delete" onClick={() => void removeDocument(document)} title="Delete document" aria-label={`Delete ${document.filename}`}><Trash2 size={14} /></button>
                  </div>
                ))}
              </div>
            ) : (
              <div className="empty-files">
                <div className="empty-files-icon"><FolderOpen size={20} /></div>
                <strong>No files added yet</strong>
                <span>Upload papers or guidelines to ask questions grounded in your own library.</span>
              </div>
            )}

            {evidenceSources.length > 0 && (
              <>
                <div className="context-divider" />
                <div className="context-section-title">SOURCES IN LAST ANSWER</div>
                <div className="document-list">
                  {evidenceSources.map((source) => (
                    <div className="document-card" key={source.id}>
                      <div className="document-icon"><BookOpen size={17} /></div>
                      <div className="document-info">
                        <strong>{source.id} · {source.title}</strong>
                        <span>{source.publisher || source.source_type}{source.page ? " · p. " + source.page : ""}{source.pmid ? " · PMID " + source.pmid : ""}{source.nct_id ? " · " + source.nct_id : ""}</span>
                        {source.guideline_version && <span>Version {source.guideline_version} · {source.guideline_status || "status not recorded"}{source.jurisdiction ? " · " + source.jurisdiction : ""}</span>}
                        {(source.published_on || source.updated_on || source.last_verified_on) && <span>{source.published_on ? "Published " + source.published_on : ""}{source.updated_on ? " · Updated " + source.updated_on : ""}{source.last_verified_on ? " · Verified " + source.last_verified_on : ""}</span>}
                        {source.url && <a href={source.url} target="_blank" rel="noreferrer">Open source ↗</a>}
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}
            <div className="context-divider" />
            <div className="context-section-title">CONNECTED SOURCES</div>
            <div className="source-row"><span className="source-mark pubmed">P</span><span><strong>PubMed</strong><small>Biomedical literature</small></span><span className="source-state">INTEGRATED</span></div>
            <div className="source-row"><span className="source-mark fda">FDA</span><span><strong>OpenFDA</strong><small>Drug labels & safety data</small></span><span className="source-state">INTEGRATED</span></div>

            <div className="privacy-card"><ShieldCheck size={17} /><div><strong>Your workspace is private</strong><span>Only you can access this conversation and its uploaded documents.</span></div></div>
          </aside>
        </div>
      </main>
    </div>
  );
}
