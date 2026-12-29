const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export class AuthError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "AuthError";
    this.status = status;
  }
}

export interface Project {
  id: string; // project_id là text (vd: "kha_van_can"), không phải UUID
  code?: string;
  name: string;
  is_shared_standards?: boolean;
  indexed_count?: number;
}

export interface SourceItem {
  file_name: string;
  drive_url?: string | null;
  page_number?: number | null;
  doc_type?: string | null;
  similarity?: number | null;
}

export interface AskResponse {
  answer: string;
  sources: SourceItem[];
  include_standards: boolean;
  saved_note?: string | null;
}

export interface ChatHistoryItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: SourceItem[];
  created_at?: string;
}

export interface ProjectNote {
  id: string;
  project_id: string | null;
  content: string;
  is_active?: boolean;
  created_at?: string;
}

export interface InboxFile {
  id: string;
  file_name: string;
  mime_type?: string;
  drive_path?: string | null;
  drive_url?: string | null;
  doc_type?: string | null;
  assignment_status?: string;
  created_at?: string;
  suggested_project_id?: string | null;
}

export interface AuthCreds {
  token?: string;
  email?: string;
}

async function request<T>(path: string, auth: AuthCreds, options?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options?.headers as Record<string, string> | undefined),
  };
  if (auth.token) {
    headers["Authorization"] = `Bearer ${auth.token}`;
  } else if (auth.email) {
    headers["X-User-Email"] = auth.email;
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });
  if (!res.ok) {
    let detail = `Lỗi ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore json parse error
    }
    if (res.status === 401 || res.status === 403) {
      throw new AuthError(res.status, detail);
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function fetchProjects(auth: AuthCreds): Promise<{ projects: Project[] }> {
  return request("/projects", auth);
}

export function askQuestion(
  auth: AuthCreds,
  payload: {
    project_id: string;
    query: string;
    doc_types?: string[];
    include_standards: boolean;
  }
): Promise<AskResponse> {
  return request("/ask", auth, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchInbox(auth: AuthCreds): Promise<{ unclassified_files: InboxFile[] }> {
  return request("/inbox", auth);
}

export function assignInboxFile(auth: AuthCreds, documentId: string, projectId: string): Promise<unknown> {
  return request(`/inbox/${encodeURIComponent(documentId)}/assign`, auth, {
    method: "POST",
    body: JSON.stringify({ project_id: projectId }),
  });
}

export function fetchChatHistory(auth: AuthCreds, projectId: string): Promise<{ messages: ChatHistoryItem[] }> {
  return request(`/chat/history?project_id=${encodeURIComponent(projectId)}`, auth);
}

export function clearChatHistory(auth: AuthCreds, projectId: string): Promise<unknown> {
  return request(`/chat/history?project_id=${encodeURIComponent(projectId)}`, auth, {
    method: "DELETE",
  });
}

export function fetchNotes(auth: AuthCreds, projectId: string): Promise<{ notes: ProjectNote[] }> {
  return request(`/notes?project_id=${encodeURIComponent(projectId)}`, auth);
}

export function createNote(
  auth: AuthCreds,
  payload: { project_id: string | null; content: string }
): Promise<{ note: ProjectNote | null }> {
  return request("/notes", auth, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteNote(auth: AuthCreds, noteId: string): Promise<unknown> {
  return request(`/notes/${encodeURIComponent(noteId)}`, auth, {
    method: "DELETE",
  });
}
