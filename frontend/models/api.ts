import { api } from "@/lib/http";
import type { Health, Lecture, Question, Quiz } from "./types";
import { resumableUpload } from "./resumableUpload";

export type QuizAction = "review" | "reject" | "approve" | "publish" | "close";
export type UploadSource = "upload" | "meeting";
export type UploadInput = {
  media: File;
  title: string;
  course: string;
  source: UploadSource;
  onProgress?: (message: string) => void;
  onTransfer?: (done: number, total: number) => void;
  signal?: AbortSignal;
};

// Model data access: only this module knows the application's API endpoints.
export const lectureModel = {
  list: () => api<Lecture[]>("/lectures"),
  health: () => api<Health>("/health"),
  createDemo: (title: string, course: string) =>
    api<Lecture>("/lectures/demo", {
      method: "POST",
      body: JSON.stringify({ title, course }),
    }),
  upload: resumableUpload,
  retry: (id: string) =>
    api<Lecture>(`/lectures/${id}/retry`, { method: "POST" }),
  generateQuiz: (id: string) =>
    api<Quiz>(`/lectures/${id}/quiz`, { method: "POST" }),
};

export const quizModel = {
  list: () => api<Quiz[]>("/quizzes"),
  save: (id: string, revision: number, questions: Question[]) =>
    api<Quiz>(`/quizzes/${id}`, {
      method: "PUT",
      body: JSON.stringify({ revision, questions }),
    }),
  transition: (id: string, revision: number, action: QuizAction) =>
    api<Quiz>(`/quizzes/${id}/${action}`, {
      method: "POST",
      body: JSON.stringify({ revision }),
    }),
};

export const portalModel = {
  list: () => api<Quiz[]>("/demo-portal/quizzes"),
};

export function lectureMediaUrl(id: string) {
  return `/api/lectures/${id}/media`;
}
