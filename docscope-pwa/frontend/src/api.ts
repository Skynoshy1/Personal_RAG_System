const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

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

async function request<T>(path: string, email: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-User-Email": email,
      ...(options?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = `Lỗi ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function fetchProjects(email: string): Promise<{ projects: Project[] }> {
  return request("/projects", email);
}

export function askQuestion(
  email: string,
  payload: {
    project_id: string;
    query: string;
    doc_types?: string[];
    include_standards: boolean;
  }
): Promise<AskResponse> {
  return request("/ask", email, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchInbox(email: string): Promise<{ unclassified_files: InboxFile[] }> {
  return request("/inbox", email);
}

export function assignInboxFile(email: string, documentId: string, projectId: string): Promise<unknown> {
  return request(`/inbox/${encodeURIComponent(documentId)}/assign`, email, {
    method: "POST",
    body: JSON.stringify({ project_id: projectId }),
  });
}

export function fetchChatHistory(email: string, projectId: string): Promise<{ messages: ChatHistoryItem[] }> {
  return request(`/chat/history?project_id=${encodeURIComponent(projectId)}`, email);
}

export function clearChatHistory(email: string, projectId: string): Promise<unknown> {
  return request(`/chat/history?project_id=${encodeURIComponent(projectId)}`, email, {
    method: "DELETE",
  });
}

export function fetchNotes(email: string, projectId: string): Promise<{ notes: ProjectNote[] }> {
  return request(`/notes?project_id=${encodeURIComponent(projectId)}`, email);
}

export function createNote(
  email: string,
  payload: { project_id: string | null; content: string }
): Promise<{ note: ProjectNote | null }> {
  return request("/notes", email, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteNote(email: string, noteId: string): Promise<unknown> {
  return request(`/notes/${encodeURIComponent(noteId)}`, email, {
    method: "DELETE",
  });
}
