export type Segment = { id: string; start: number; end: number; text: string };
export type Question = {
  text: string;
  options: string[];
  correct_index: number;
  explanation: string;
  difficulty: "easy" | "medium" | "hard";
  source_ids: string[];
};
export type Lecture = {
  id: string;
  title: string;
  course: string;
  source: string;
  demo: boolean;
  status: string;
  progress: string;
  segments: Segment[];
  created_at: string;
  error?: string;
  media_name?: string;
};
export type Quiz = {
  id: string;
  lecture_id: string;
  title: string;
  course: string;
  demo: boolean;
  status: string;
  revision: number;
  questions: Question[];
  sync_status: string;
  external_id?: string;
  error?: string;
  created_at: string;
};
export type Health = {
  groq_configured: boolean;
  gemini_configured: boolean;
  gemini_model: string;
};
