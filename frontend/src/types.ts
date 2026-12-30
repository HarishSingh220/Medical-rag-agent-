export interface User {
  id: string;
  email: string;
  fullName: string;
}

export interface Thread {
  id: string;
  title: string;
  updatedAt: string | null;
  messageCount: number;
}

export interface ChatMessage {
  id: string | null;
  role: "user" | "assistant";
  content: string;
  streaming?: boolean;
}

export interface UploadedDocument {
  id: string;
  filename: string;
  pages: number | null;
  chunks: number | null;
  fileSize: number | null;
  uploadedAt: string | null;
  status: "ready" | "processing";
}
