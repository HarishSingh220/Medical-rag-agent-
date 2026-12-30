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

export interface EvidenceSource {
  id: string;
  source_type: string;
  title: string;
  url: string;
  page?: number | null;
  pmid?: string | null;
  nct_id?: string | null;
  publisher?: string;
  year?: string | number | null;
  guideline_version?: string;
  guideline_status?: string;
  published_on?: string;
  updated_on?: string;
  last_verified_on?: string;
  jurisdiction?: string;
  superseded_by?: string;
}
