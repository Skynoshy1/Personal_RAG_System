import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AuthError,
  assignInboxFile,
  askQuestion,
  clearChatHistory,
  createNote,
  deleteNote,
  fetchChatHistory,
  fetchInbox,
  fetchNotes,
  fetchProjects,
  type AuthCreds,
  type InboxFile,
  type Project,
  type ProjectNote,
  type SourceItem,
} from "./api";

type Screen = "ask" | "inbox";

interface Message {
  id: string;
  role: "user" | "assistant";
  text: string;
  sources?: SourceItem[];
}

const DOC_TYPE_CHIPS: { value: string; label: string }[] = [
  { value: "hop_dong", label: "Hợp đồng" },
  { value: "boq", label: "BOQ" },
  { value: "bien_ban", label: "Biên bản" },
  { value: "ban_ve", label: "Bản vẽ" },
  { value: "quy_chuan", label: "Quy chuẩn" },
];

const EMAIL_STORAGE_KEY = "docscope_user_email";
const TOKEN_STORAGE_KEY = "docscope_id_token";
const DEMO_EMAIL = (import.meta.env.VITE_DEMO_EMAIL || "").trim().toLowerCase();
const GOOGLE_CLIENT_ID = (import.meta.env.VITE_GOOGLE_CLIENT_ID || "").trim();

interface GoogleAccountsId {
  initialize: (cfg: {
    client_id: string;
    callback: (resp: { credential?: string }) => void;
  }) => void;
  renderButton: (el: HTMLElement, options: Record<string, unknown>) => void;
  disableAutoSelect?: () => void;
}

const QUICK_QUESTIONS_KHA_VAN_CAN = [
  "Hồ sơ pháp lý chính của dự án gồm những gì?",
  "Ai là nhân sự QLDA / giám sát trưởng?",
  "Tóm tắt tiến độ báo cáo tuần mới nhất",
];

const QUICK_QUESTIONS_DEFAULT = [
  "Hồ sơ pháp lý chính của dự án gồm những gì?",
  "Tóm tắt các biên bản / hợp đồng quan trọng gần đây",
  "Có lưu ý nào về tiến độ hoặc khối lượng không?",
];

// TODO: Nâng cấp Google Sign-In thật trước khi deploy public.
function getSpeechRecognitionCtor(): (new () => {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
}) | null {
  const w = window as unknown as Record<string, unknown>;
  return (w.SpeechRecognition || w.webkitSpeechRecognition || null) as ReturnType<
    typeof getSpeechRecognitionCtor
  >;
}

function LogoMark({ size = "sm" }: { size?: "sm" | "lg" }) {
  const dim = size === "lg" ? "h-12 w-12 rounded-2xl" : "h-8 w-8 rounded-lg";
  const icon = size === "lg" ? "h-6 w-6" : "h-4 w-4";
  return (
    <span className={`inline-flex shrink-0 items-center justify-center bg-[#0F2744] text-white ${dim}`}>
      <svg className={icon} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <polyline points="14 2 14 8 20 8" />
        <line x1="8" y1="13" x2="16" y2="13" />
        <line x1="8" y1="17" x2="13" y2="17" />
      </svg>
    </span>
  );
}

function renderFormattedText(text: string) {
  const lines = text.split("\n");
  return lines.map((line, i) => {
    const trimmed = line.trim();
    const isBullet = /^[-*•]\s+/.test(trimmed);
    const content = isBullet ? trimmed.replace(/^[-*•]\s+/, "") : line;
    const parts = content.split(/(\*\*[^*]+\*\*)/g);
    const rendered = parts.map((part, idx) =>
      part.startsWith("**") && part.endsWith("**") ? (
        <strong key={idx} className="font-semibold text-[#0F172A]">
          {part.slice(2, -2)}
        </strong>
      ) : (
        <React.Fragment key={idx}>{part}</React.Fragment>
      )
    );
    if (isBullet) {
      return (
        <li key={i} className="ml-5 list-disc leading-relaxed">
          {rendered}
        </li>
      );
    }
    return (
      <p key={i} className={trimmed ? "leading-relaxed" : "h-2.5"}>
        {rendered}
      </p>
    );
  });
}

export default function App() {
  const [idToken, setIdToken] = useState<string>(
    () => localStorage.getItem(TOKEN_STORAGE_KEY) || ""
  );
  const [email, setEmail] = useState<string>(
    () => localStorage.getItem(EMAIL_STORAGE_KEY) || (GOOGLE_CLIENT_ID ? "" : DEMO_EMAIL)
  );
  const [emailInput, setEmailInput] = useState(email);
  const [showEmailEditor, setShowEmailEditor] = useState(
    GOOGLE_CLIENT_ID ? !localStorage.getItem(TOKEN_STORAGE_KEY) : !email
  );
  const googleBtnRef = useRef<HTMLDivElement | null>(null);

  const authCreds = useMemo<AuthCreds>(
    () => (idToken ? { token: idToken } : { email }),
    [idToken, email]
  );
  const isAuthed = Boolean(idToken || (!GOOGLE_CLIENT_ID && email));

  const handleLogout = () => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(EMAIL_STORAGE_KEY);
    setIdToken("");
    setEmail("");
    setMessages([]);
    setNotes([]);
    setShowEmailEditor(true);
    const g = (window as unknown as { google?: { accounts?: { id?: GoogleAccountsId } } }).google;
    g?.accounts?.id?.disableAutoSelect?.();
  };

  const handleApiError = (err: unknown, fallback: string) => {
    if (err instanceof AuthError) {
      handleLogout();
      setErrorMsg(err.message);
      return;
    }
    setErrorMsg(err instanceof Error ? err.message : fallback);
  };

  const [screen, setScreen] = useState<Screen>("ask");
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState<string>("");
  const [selectedDocTypes, setSelectedDocTypes] = useState<string[]>([]);
  const [includeStandards, setIncludeStandards] = useState(false);

  const [messages, setMessages] = useState<Message[]>([]);
  const [notes, setNotes] = useState<ProjectNote[]>([]);
  const [showNotesPanel, setShowNotesPanel] = useState(false);
  const [newNoteText, setNewNoteText] = useState("");
  const [noteToast, setNoteToast] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [loadingAsk, setLoadingAsk] = useState(false);
  const [listening, setListening] = useState(false);

  const [inboxFiles, setInboxFiles] = useState<InboxFile[]>([]);
  const [assignTarget, setAssignTarget] = useState<Record<string, string>>({});
  const [loadingInbox, setLoadingInbox] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const speechSupported = useMemo(
    () => typeof window !== "undefined" && !!getSpeechRecognitionCtor(),
    []
  );

  // Chỉ hiện dự án thường (không có lựa chọn "Tất cả", không lẫn kho tiêu chuẩn dùng chung)
  const regularProjects = useMemo(
    () => projects.filter((p) => !p.is_shared_standards),
    [projects]
  );
  const activeProject = useMemo(
    () => regularProjects.find((p) => (p.code || p.id) === projectId || p.id === projectId) || null,
    [regularProjects, projectId]
  );

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loadingAsk]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 132)}px`;
  }, [query]);

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID || (!showEmailEditor && isAuthed)) return;
    const initGis = () => {
      const g = (window as unknown as { google?: { accounts?: { id?: GoogleAccountsId } } }).google;
      if (!g?.accounts?.id || !googleBtnRef.current) return false;
      googleBtnRef.current.innerHTML = "";
      g.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: (resp) => {
          if (!resp.credential) return;
          localStorage.setItem(TOKEN_STORAGE_KEY, resp.credential);
          setIdToken(resp.credential);
          setShowEmailEditor(false);
          setErrorMsg(null);
        },
      });
      g.accounts.id.renderButton(googleBtnRef.current, {
        theme: "filled_blue",
        size: "large",
        shape: "pill",
        width: 280,
        text: "signin_with",
        locale: "vi",
      });
      return true;
    };
    if (initGis()) return;
    const timer = window.setInterval(() => {
      if (initGis()) window.clearInterval(timer);
    }, 200);
    return () => window.clearInterval(timer);
  }, [showEmailEditor, isAuthed]);

  useEffect(() => {
    if (!isAuthed) return;
    setErrorMsg(null);
    fetchProjects(authCreds)
      .then((res) => {
        const list = res.projects || [];
        setProjects(list);
        const normals = list.filter((p) => !p.is_shared_standards);
        if (normals.length > 0 && !projectId) {
          setProjectId(normals[0].code || normals[0].id);
        }
      })
      .catch((err) => handleApiError(err, "Không thể tải danh sách dự án."));
  }, [isAuthed, idToken, email]);

  useEffect(() => {
    if (!isAuthed || !projectId) return;
    fetchChatHistory(authCreds, projectId)
      .then((res) => {
        const mapped: Message[] = (res.messages || []).map((m) => ({
          id: m.id,
          role: m.role,
          text: m.content,
          sources: m.sources || [],
        }));
        setMessages(mapped);
      })
      .catch((err) => {
        if (err instanceof AuthError) handleApiError(err, err.message);
        else setMessages([]);
      });
    fetchNotes(authCreds, projectId)
      .then((res) => setNotes(res.notes || []))
      .catch(() => setNotes([]));
  }, [isAuthed, idToken, email, projectId]);

  useEffect(() => {
    if (!isAuthed || screen !== "inbox") return;
    setLoadingInbox(true);
    setErrorMsg(null);
    fetchInbox(authCreds)
      .then((res) => setInboxFiles(res.unclassified_files || []))
      .catch((err) => handleApiError(err, "Không thể tải danh sách file."))
      .finally(() => setLoadingInbox(false));
  }, [isAuthed, idToken, email, screen]);

  const handleSaveEmail = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = emailInput.trim().toLowerCase();
    if (!cleaned) return;
    localStorage.setItem(EMAIL_STORAGE_KEY, cleaned);
    setEmail(cleaned);
    setShowEmailEditor(false);
    setErrorMsg(null);
  };

  const toggleDocType = (val: string) => {
    setSelectedDocTypes((prev) =>
      prev.includes(val) ? prev.filter((item) => item !== val) : [...prev, val]
    );
  };

  const handleVoiceInput = () => {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor || listening) return;
    const rec = new Ctor();
    rec.lang = "vi-VN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    setListening(true);
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || "";
      if (transcript) {
        setQuery((prev) => (prev ? `${prev} ${transcript}` : transcript));
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    rec.start();
  };

  const sendQuery = async (rawText: string) => {
    const trimmed = rawText.trim();
    if (!trimmed || !projectId || loadingAsk) return;
    setErrorMsg(null);
    setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", text: trimmed }]);
    setQuery("");
    setLoadingAsk(true);
    try {
      const res = await askQuestion(authCreds, {
        project_id: projectId,
        query: trimmed,
        doc_types: selectedDocTypes.length > 0 ? selectedDocTypes : undefined,
        include_standards: includeStandards,
      });
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: res.answer,
          sources: res.sources || [],
        },
      ]);
      if (res.saved_note) {
        setNoteToast("Đã ghi nhớ lưu ý mới");
        setTimeout(() => setNoteToast(null), 4000);
        fetchNotes(authCreds, projectId)
          .then((n) => setNotes(n.notes || []))
          .catch(() => {});
      }
    } catch (err) {
      handleApiError(err, "Không thể gửi câu hỏi.");
    } finally {
      setLoadingAsk(false);
    }
  };

  const handleAsk = async (e?: React.FormEvent) => {
    e?.preventDefault();
    await sendQuery(query);
  };

  const handleComposerKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void sendQuery(query);
    }
  };

  const handleClearChat = async () => {
    if (!isAuthed || !projectId) return;
    try {
      await clearChatHistory(authCreds, projectId);
      setMessages([]);
    } catch (err) {
      handleApiError(err, "Không thể xóa lịch sử chat.");
    }
  };

  const handleAddNote = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = newNoteText.trim();
    if (!text || !isAuthed || !projectId) return;
    try {
      const res = await createNote(authCreds, { project_id: projectId, content: text });
      if (res.note) setNotes((prev) => [...prev, res.note!]);
      setNewNoteText("");
    } catch (err) {
      handleApiError(err, "Không thể thêm ghi nhớ.");
    }
  };

  const handleDeleteNote = async (noteId: string) => {
    if (!isAuthed) return;
    try {
      await deleteNote(authCreds, noteId);
      setNotes((prev) => prev.filter((n) => n.id !== noteId));
    } catch (err) {
      handleApiError(err, "Không thể xóa ghi nhớ.");
    }
  };

  const handleAssign = async (docId: string) => {
    const target = assignTarget[docId] || regularProjects[0]?.code || regularProjects[0]?.id;
    if (!target) return;
    setErrorMsg(null);
    try {
      await assignInboxFile(authCreds, docId, target);
      setInboxFiles((prev) => prev.filter((f) => f.id !== docId));
    } catch (err) {
      handleApiError(err, "Không thể gán file.");
    }
  };

  if (showEmailEditor || !isAuthed) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] px-4">
        <div className="w-full max-w-md rounded-3xl border border-[#E2E8F0] bg-white p-7 shadow-sm">
          <div className="flex items-center gap-3">
            <LogoMark size="sm" />
            <h1 className="text-2xl font-bold tracking-tight text-[#0F2744]">DocScope</h1>
          </div>
          <p className="mt-3 text-base leading-relaxed text-[#475569]">
            Đăng nhập bằng tài khoản Google được cấp quyền để tra cứu hồ sơ công trình.
          </p>

          {errorMsg && (
            <div className="mt-4 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
              {errorMsg}
            </div>
          )}

          {GOOGLE_CLIENT_ID ? (
            <div className="mt-6 flex flex-col items-center gap-3">
              <div ref={googleBtnRef} className="min-h-[44px]" />
              <p className="text-center text-xs text-[#64748B]">
                Chỉ cho phép email nằm trong danh sách được cấp quyền.
              </p>
            </div>
          ) : (
            <form onSubmit={handleSaveEmail}>
              <input
                type="email"
                required
                autoFocus
                value={emailInput}
                onChange={(e) => setEmailInput(e.target.value)}
                placeholder="ten@gmail.com"
                className="mt-5 w-full rounded-2xl border border-[#CBD5E1] bg-white px-4 py-3.5 text-base text-[#0F172A] outline-none focus:border-[#0F2744] focus:ring-2 focus:ring-[#0F2744]/15"
              />
              <button
                type="submit"
                className="mt-4 min-h-[48px] w-full rounded-2xl bg-[#0F2744] px-4 py-3 text-base font-semibold text-white active:bg-[#1E3A5F]"
              >
                Vào ứng dụng
              </button>
              <p className="mt-3 text-xs text-[#64748B]">
                Chế độ dev local (chưa cấu hình VITE_GOOGLE_CLIENT_ID).
              </p>
            </form>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-[#F8FAFC] text-[#0F172A]">
      {/* Top Bar Sticky */}
      <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-white/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-2xl items-center justify-between gap-2 px-4 py-2.5">
          <div className="flex items-center gap-2.5">
            <LogoMark size="sm" />
            <span className="text-lg font-bold tracking-tight text-[#0F2744]">DocScope</span>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setShowNotesPanel(true)}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-full bg-[#EEF2F7] px-3 py-1.5 text-xs font-semibold text-[#0F2744] active:bg-[#DCE4EE]"
            >
              <span>Ghi nhớ ({notes.length})</span>
            </button>
            <button
              type="button"
              onClick={handleClearChat}
              disabled={messages.length === 0}
              className="inline-flex min-h-[36px] items-center rounded-full border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#475569] active:bg-[#EEF2F7] disabled:opacity-40"
              title="Xoá lịch sử chat dự án này"
            >
              Xoá chat
            </button>
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex min-h-[36px] items-center rounded-full border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#475569] active:bg-[#EEF2F7]"
              title="Đăng xuất"
            >
              Đăng xuất
            </button>
          </div>
        </div>

        {/* Segmented Tab */}
        <div className="mx-auto max-w-2xl px-4 pb-2.5">
          <div className="grid grid-cols-2 rounded-xl bg-[#EEF2F7] p-1">
            <button
              type="button"
              onClick={() => setScreen("ask")}
              className={`min-h-[36px] rounded-lg text-sm font-semibold transition-colors ${
                screen === "ask"
                  ? "bg-[#0F2744] text-white shadow-sm"
                  : "text-[#475569]"
              }`}
            >
              Hỏi đáp
            </button>
            <button
              type="button"
              onClick={() => setScreen("inbox")}
              className={`min-h-[36px] rounded-lg text-sm font-semibold transition-colors ${
                screen === "inbox"
                  ? "bg-[#0F2744] text-white shadow-sm"
                  : "text-[#475569]"
              }`}
            >
              Chưa phân loại
            </button>
          </div>
        </div>
      </header>

      {errorMsg && (
        <div className="mx-auto mt-3 w-full max-w-2xl px-4">
          <div className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            {errorMsg}
          </div>
        </div>
      )}

      {noteToast && (
        <div className="mx-auto mt-3 w-full max-w-2xl px-4">
          <div className="rounded-2xl border border-[#CBD5E1] bg-[#EEF2F7] px-4 py-2.5 text-sm font-medium text-[#0F2744]">
            {noteToast}
          </div>
        </div>
      )}

      {screen === "ask" ? (
        <>
          {/* Thanh chọn phạm vi gọn */}
          <section className="mx-auto w-full max-w-2xl px-4 pt-3">
            <div className="flex flex-col gap-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="relative flex-1 min-w-[200px]">
                  <select
                    id="project-select"
                    aria-label="Dự án đang chọn"
                    value={projectId}
                    onChange={(e) => setProjectId(e.target.value)}
                    className="min-h-[44px] w-full appearance-none rounded-full border border-[#CBD5E1] bg-white pl-4 pr-9 text-base font-semibold text-[#0F2744] outline-none focus:border-[#0F2744] focus:ring-2 focus:ring-[#0F2744]/15"
                  >
                    {regularProjects.length === 0 ? (
                      <option value="">Đang tải dự án...</option>
                    ) : (
                      regularProjects.map((p) => (
                        <option key={p.id} value={p.code || p.id}>
                          {p.name} ({p.indexed_count ?? 0} file)
                        </option>
                      ))
                    )}
                  </select>
                  <svg
                    className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#1E3A5F]"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.2"
                  >
                    <polyline points="6 9 12 15 18 9" />
                  </svg>
                </div>

                {/* Toggle Switch Navy cho TCVN */}
                <button
                  type="button"
                  role="switch"
                  aria-checked={includeStandards}
                  onClick={() => setIncludeStandards((v) => !v)}
                  className="inline-flex min-h-[44px] shrink-0 items-center gap-2 rounded-full border border-[#E2E8F0] bg-white px-3.5 text-sm font-medium text-[#0F172A]"
                >
                  <span className="whitespace-nowrap">Kèm TCVN</span>
                  <span
                    className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
                      includeStandards ? "bg-[#0F2744]" : "bg-[#CBD5E1]"
                    }`}
                  >
                    <span
                      className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
                        includeStandards ? "translate-x-6" : "translate-x-1"
                      }`}
                    />
                  </span>
                </button>
              </div>

              {/* Dải cuộn ngang chip loại tài liệu */}
              <div className="no-scrollbar flex items-center gap-2 overflow-x-auto pb-0.5">
                {DOC_TYPE_CHIPS.map((chip) => {
                  const active = selectedDocTypes.includes(chip.value);
                  return (
                    <button
                      key={chip.value}
                      type="button"
                      onClick={() => toggleDocType(chip.value)}
                      className={`min-h-[40px] shrink-0 rounded-full border px-4 text-sm font-medium transition-colors ${
                        active
                          ? "border-[#0F2744] bg-[#0F2744] text-white"
                          : "border-[#E2E8F0] bg-[#EEF2F7] text-[#0F2744]"
                      }`}
                    >
                      {chip.label}
                    </button>
                  );
                })}
              </div>
            </div>
          </section>

          {/* Luồng hội thoại */}
          <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col px-4 pb-44 pt-5">
            {messages.length === 0 ? (
              <div className="my-auto flex flex-col items-center py-8 text-center">
                <LogoMark size="lg" />
                <h2 className="mt-5 text-2xl font-semibold tracking-tight text-[#0F172A]">
                  Hôm nay cần tra cứu hồ sơ gì?
                </h2>
                <p className="mt-2 text-sm text-[#475569]">
                  Đang khóa trong:{" "}
                  <span className="font-semibold text-[#0F2744]">
                    {activeProject?.name || "Chưa chọn"}
                  </span>
                </p>

                <div className="mt-6 flex w-full max-w-md flex-col gap-2.5 text-left">
                  {(projectId === "kha_van_can"
                    ? QUICK_QUESTIONS_KHA_VAN_CAN
                    : QUICK_QUESTIONS_DEFAULT
                  ).map((q) => (
                    <button
                      key={q}
                      type="button"
                      disabled={!projectId || loadingAsk}
                      onClick={() => void sendQuery(q)}
                      className="min-h-[48px] rounded-2xl border border-[#E2E8F0] bg-white px-4 py-3 text-[15px] font-medium text-[#0F172A] shadow-sm transition-colors active:bg-[#EEF2F7] disabled:opacity-40"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="flex flex-col gap-6">
                {messages.map((m) =>
                  m.role === "user" ? (
                    <div key={m.id} className="flex justify-end">
                      <div className="max-w-[85%] rounded-2xl bg-[#0F2744] px-4 py-3 text-[15px] leading-relaxed text-white shadow-sm">
                        <div className="space-y-1.5">{renderFormattedText(m.text)}</div>
                      </div>
                    </div>
                  ) : (
                    <div key={m.id} className="flex flex-col items-start">
                      <div className="w-full space-y-2 text-[15.5px] leading-relaxed text-[#0F172A]">
                        {renderFormattedText(m.text)}
                      </div>

                      {m.sources && m.sources.length > 0 && (
                        <div className="mt-4 w-full border-t border-[#E2E8F0] pt-3">
                          <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-[#475569]">
                            Nguồn đã dùng
                          </p>
                          <div className="flex flex-col gap-2">
                            {m.sources.map((src, idx) => {
                              const label = src.page_number
                                ? `${src.file_name} · Trang ${src.page_number}`
                                : src.file_name;
                              return src.drive_url ? (
                                <a
                                  key={idx}
                                  href={src.drive_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="flex min-h-[44px] items-center justify-between gap-2 rounded-xl border border-[#E2E8F0] bg-white px-3.5 py-2.5 text-sm font-medium text-[#0F172A] active:bg-[#EEF2F7]"
                                >
                                  <span className="truncate">{label}</span>
                                  <svg
                                    className="h-4 w-4 shrink-0 text-[#1E3A5F]"
                                    viewBox="0 0 24 24"
                                    fill="none"
                                    stroke="currentColor"
                                    strokeWidth="2"
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                  >
                                    <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
                                    <polyline points="15 3 21 3 21 9" />
                                    <line x1="10" y1="14" x2="21" y2="3" />
                                  </svg>
                                </a>
                              ) : (
                                <div
                                  key={idx}
                                  className="flex min-h-[44px] items-center rounded-xl border border-[#E2E8F0] bg-white px-3.5 py-2.5 text-sm text-[#475569]"
                                >
                                  <span className="truncate">{label}</span>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      )}
                    </div>
                  )
                )}

                {loadingAsk && (
                  <div className="flex items-center gap-2 text-sm font-medium text-[#475569]">
                    <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-[#0F2744]" />
                    <span>Đang tra cứu trong {activeProject?.name || "dự án"}...</span>
                  </div>
                )}
                <div ref={bottomRef} />
              </div>
            )}
          </main>

          {/* Floating Composer kiểu Claude */}
          <div className="pointer-events-none fixed bottom-0 left-0 right-0 z-20 bg-gradient-to-t from-[#F8FAFC] via-[#F8FAFC]/95 to-transparent px-3 pb-[max(12px,env(safe-area-inset-bottom))] pt-4">
            <form
              onSubmit={handleAsk}
              className="pointer-events-auto mx-auto max-w-2xl rounded-3xl border border-[#CBD5E1] bg-white p-2 shadow-lg shadow-slate-900/5 focus-within:border-[#0F2744] focus-within:ring-2 focus-within:ring-[#0F2744]/15"
            >
              <textarea
                ref={textareaRef}
                rows={1}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={handleComposerKeyDown}
                placeholder="Hỏi về hồ sơ trong dự án đang chọn..."
                className="max-h-[132px] w-full resize-none bg-transparent px-3 pb-1 pt-2 text-base leading-relaxed text-[#0F172A] placeholder:text-[#64748B] outline-none"
              />
              <div className="flex items-center justify-between px-1 pt-1">
                <div>
                  {speechSupported && (
                    <button
                      type="button"
                      onClick={handleVoiceInput}
                      aria-label="Nhập bằng giọng nói"
                      className={`inline-flex h-11 w-11 items-center justify-center rounded-full transition-colors ${
                        listening
                          ? "bg-red-50 text-red-600 ring-1 ring-red-200"
                          : "bg-[#EEF2F7] text-[#0F2744] active:bg-[#DCE4EE]"
                      }`}
                    >
                      <svg
                        className="h-5 w-5"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      >
                        <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" />
                        <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
                        <line x1="12" y1="19" x2="12" y2="23" />
                        <line x1="8" y1="23" x2="16" y2="23" />
                      </svg>
                    </button>
                  )}
                </div>
                <button
                  type="submit"
                  aria-label="Gửi câu hỏi"
                  disabled={!projectId || !query.trim() || loadingAsk}
                  className="inline-flex h-11 w-11 items-center justify-center rounded-full bg-[#0F2744] text-white transition-opacity active:bg-[#1E3A5F] disabled:opacity-35"
                >
                  <svg
                    className="h-5 w-5"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.4"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <line x1="12" y1="19" x2="12" y2="5" />
                    <polyline points="5 12 12 5 19 12" />
                  </svg>
                </button>
              </div>
            </form>
          </div>
        </>
      ) : (
        <main className="mx-auto w-full max-w-2xl flex-1 px-4 py-4">
          {loadingInbox ? (
            <p className="py-10 text-center text-sm text-[#475569]">Đang tải danh sách...</p>
          ) : inboxFiles.length === 0 ? (
            <div className="rounded-3xl border border-dashed border-[#CBD5E1] bg-white p-10 text-center text-base text-[#475569]">
              Không có file nào chờ phân loại
            </div>
          ) : (
            <div className="space-y-3">
              {inboxFiles.map((file) => {
                const chosen =
                  assignTarget[file.id] ||
                  file.suggested_project_id ||
                  regularProjects[0]?.code ||
                  regularProjects[0]?.id ||
                  "";
                return (
                  <div
                    key={file.id}
                    className="rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-sm"
                  >
                    <p className="break-words text-base font-semibold text-[#0F172A]">
                      {file.file_name}
                    </p>
                    {file.created_at && (
                      <p className="mt-1 text-xs text-[#64748B]">
                        {new Date(file.created_at).toLocaleDateString("vi-VN")}
                      </p>
                    )}
                    {file.drive_path && (
                      <p className="mt-1 text-xs text-[#475569]">{file.drive_path}</p>
                    )}
                    <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                      <select
                        value={chosen}
                        onChange={(e) =>
                          setAssignTarget((prev) => ({ ...prev, [file.id]: e.target.value }))
                        }
                        className="min-h-[44px] flex-1 rounded-xl border border-[#CBD5E1] bg-white px-3 text-base text-[#0F2744]"
                      >
                        {regularProjects.map((p) => (
                          <option key={p.id} value={p.code || p.id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => handleAssign(file.id)}
                        className="min-h-[44px] rounded-xl bg-[#0F2744] px-4 text-sm font-semibold text-white active:bg-[#1E3A5F]"
                      >
                        Gán vào dự án
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </main>
      )}

      {/* Bottom Sheet / Modal Ghi nhớ (N) */}
      {showNotesPanel && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/40 backdrop-blur-[2px] sm:items-center"
          onClick={() => setShowNotesPanel(false)}
        >
          <div
            className="flex max-h-[82vh] w-full max-w-lg flex-col rounded-t-3xl bg-white p-5 pb-[max(20px,env(safe-area-inset-bottom))] shadow-xl sm:rounded-3xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-[#CBD5E1] sm:hidden" />
            <div className="flex items-center justify-between pb-3">
              <div>
                <h3 className="text-lg font-bold text-[#0F2744]">Ghi nhớ ({notes.length})</h3>
                <p className="text-xs text-[#475569]">
                  Áp dụng cho {activeProject?.name || "dự án đang chọn"} và lưu ý chung
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowNotesPanel(false)}
                className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-[#EEF2F7] text-[#0F2744]"
                aria-label="Đóng"
              >
                <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4">
                  <line x1="18" y1="6" x2="6" y2="18" />
                  <line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>

            <form onSubmit={handleAddNote} className="flex gap-2 pb-4">
              <input
                type="text"
                value={newNoteText}
                onChange={(e) => setNewNoteText(e.target.value)}
                placeholder="Thêm lưu ý cho dự án..."
                className="min-h-[44px] flex-1 rounded-xl border border-[#CBD5E1] bg-white px-3.5 text-base text-[#0F172A] outline-none focus:border-[#0F2744]"
              />
              <button
                type="submit"
                disabled={!newNoteText.trim()}
                className="min-h-[44px] rounded-xl bg-[#0F2744] px-4 text-sm font-semibold text-white disabled:opacity-40"
              >
                Thêm
              </button>
            </form>

            <div className="flex-1 overflow-y-auto">
              {notes.length === 0 ? (
                <p className="py-6 text-center text-sm text-[#64748B]">
                  Chưa có ghi nhớ nào. Bạn có thể dặn trực tiếp trong khung chat.
                </p>
              ) : (
                <ul className="space-y-2">
                  {notes.map((n) => (
                    <li
                      key={n.id}
                      className="flex items-start justify-between gap-3 rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 text-sm leading-relaxed text-[#0F172A]"
                    >
                      <span className="flex-1">
                        {n.content}
                        {n.project_id === null && (
                          <span className="ml-2 inline-block rounded-full bg-[#EEF2F7] px-2 py-0.5 text-[11px] font-semibold text-[#1E3A5F]">
                            Chung
                          </span>
                        )}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleDeleteNote(n.id)}
                        className="min-h-[32px] shrink-0 rounded-lg px-2 text-xs font-semibold text-red-600 active:bg-red-50"
                      >
                        Xoá
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
