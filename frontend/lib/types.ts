export type Segment = { id: string; start: number; end: number; text: string };
export type Question = { text: string; options: string[]; correct_index: number; explanation: string; difficulty: 'easy'|'medium'|'hard'; source_ids: string[] };
export type ErrorInfo = { code: string; message: string; retryable: boolean; retry_after_seconds?: number | null; retry_at?: number | null };
export type Lecture = { id: string; title: string; course: string; source: string; demo: boolean; status: string; progress: string; segments: Segment[]; created_at: string; error?: string; error_info?: ErrorInfo | null; media_name?: string };
export type Quiz = { id: string; lecture_id: string; title: string; course: string; demo: boolean; status: string; revision: number; questions: Question[]; sync_status: string; external_id?: string; error?: string; error_info?: ErrorInfo | null; progress?: string; created_at: string };
export type Health = { groq_configured: boolean; gemini_configured: boolean; gemini_model: string; upload_max_mb: number; quiz_question_count: number };
export const labels: Record<string,string> = { QUEUED:'Đang chờ', PROCESSING:'Đang xử lý', READY:'Sẵn sàng', FAILED:'Cần kiểm tra', DRAFT:'Bản nháp', UNDER_REVIEW:'Đang duyệt', APPROVED:'Đã phê duyệt', PUBLISHED:'Đã xuất bản', CLOSED:'Đã đóng', GENERATING:'Đang tạo', PROCESSING_AI:'AI đang soạn câu hỏi', GENERATION_FAILED:'Tạo câu hỏi thất bại' };
export function time(seconds: number) { return `${Math.floor(seconds / 60).toString().padStart(2,'0')}:${Math.floor(seconds % 60).toString().padStart(2,'0')}`; }
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, { ...init, headers: { ...(init?.body instanceof FormData ? {} : {'Content-Type':'application/json'}), ...init?.headers } });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error?.message || (typeof data.detail === 'string' ? data.detail : response.status === 422 ? 'Kiểm tra dữ liệu: câu hỏi cần đủ 4 đáp án khác nhau, lời giải và nguồn.' : `Không kết nối được hệ thống (HTTP ${response.status}).`));
  }
  return response.json();
}
