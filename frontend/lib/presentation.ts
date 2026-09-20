import { vi } from "@/content/vi";
export const labels: Record<string, string> = {
  UPLOADING: vi.home.uploading,
  QUEUED: vi.api.queued,
  PROCESSING: vi.api.processing,
  READY: vi.api.ready,
  FAILED: vi.api.failed,
  DRAFT: vi.api.draft,
  UNDER_REVIEW: vi.api.underReview,
  APPROVED: vi.api.approved,
  PUBLISHED: vi.api.published,
  CLOSED: vi.api.closed,
  GENERATING: vi.api.generating,
  PROCESSING_AI: vi.api.processingAi,
  GENERATION_FAILED: vi.api.generationFailed,
};
export function time(seconds: number) {
  return `${Math.floor(seconds / 60)
    .toString()
    .padStart(2, "0")}:${Math.floor(seconds % 60)
    .toString()
    .padStart(2, "0")}`;
}
