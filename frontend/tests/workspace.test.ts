import { afterEach, describe, it, expect, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { useWorkspaceViewModel } from "@/features/workspace/useWorkspaceViewModel";
import { usePortalViewModel } from "@/features/portal/usePortalViewModel";

const lecture = {
  id: "lecture-1",
  title: "Uploaded",
  course: "Web",
  source: "upload",
  demo: false,
  status: "QUEUED",
  progress: "",
  segments: [],
  created_at: "2026-09-14",
};
function models() {
  return {
    lectures: {
      list: vi.fn().mockResolvedValue([]),
      health: vi.fn().mockResolvedValue({
        groq_configured: false,
        gemini_configured: false,
        gemini_model: "",
      }),
      upload: vi.fn().mockResolvedValue(lecture),
      createDemo: vi.fn().mockResolvedValue(lecture),
      retry: vi.fn().mockResolvedValue(lecture),
      generateQuiz: vi.fn(),
    },
    quizzes: {
      list: vi.fn().mockResolvedValue([]),
      save: vi.fn(),
      transition: vi.fn(),
    },
  };
}
afterEach(() => vi.useRealTimers());
describe("Workspace ViewModel", () => {
  it("does not resubmit jobs that are waiting for automatic retry", async () => {
    const data = models();
    data.lectures.list.mockResolvedValue([
      { ...lecture, status: "QUEUED", job_status: "RETRY_WAIT" },
    ]);
    data.quizzes.list.mockResolvedValue([
      {
        id: "q1",
        lecture_id: lecture.id,
        status: "GENERATING",
        job_status: "RETRY_WAIT",
      },
    ]);
    const { result } = renderHook(() => useWorkspaceViewModel(data));
    await waitFor(() => expect(result.current.loaded).toBe(true));
    act(() => result.current.selectLecture(lecture.id));
    await act(() => result.current.retryLecture());
    await act(() => result.current.generateQuiz());
    expect(data.lectures.retry).not.toHaveBeenCalled();
    expect(data.lectures.generateQuiz).not.toHaveBeenCalled();
    expect(result.current.processingLecture).toBe(true);
    expect(result.current.generatingQuiz).toBe(true);
  });
  it("uses server limits and preserves the fixed demo question count", async () => {
    const data = models();
    data.lectures.health.mockResolvedValue({
      upload_max_mb: 1,
      quiz_question_count: 3,
    });
    data.lectures.list.mockResolvedValue([{ ...lecture, demo: true }]);
    const { result } = renderHook(() => useWorkspaceViewModel(data));
    await waitFor(() => expect(result.current.loaded).toBe(true));
    expect(result.current.quizQuestionCount).toBe(3);
    act(() => result.current.selectLecture(lecture.id));
    expect(result.current.quizQuestionCount).toBe(5);
    const file = new File([new Uint8Array(1024 * 1024 + 1)], "large.webm");
    act(() => {
      result.current.setTitle("Large recording");
      result.current.setFile(file);
    });
    await act(() => result.current.uploadSelected());
    expect(data.lectures.upload).not.toHaveBeenCalled();
    expect(result.current.error).toContain("1 MB");
  });
  it("blocks quiz retry during cooldown and allows it after expiry", async () => {
    vi.useFakeTimers();
    const data = models();
    data.lectures.list.mockResolvedValue([{ ...lecture, status: "READY" }]);
    data.quizzes.list.mockResolvedValue([
      {
        id: "q1",
        lecture_id: lecture.id,
        status: "GENERATION_FAILED",
        error_info: {
          code: "AI_RATE_LIMITED",
          message: "Wait",
          retryable: true,
          retry_at: Date.now() / 1000 + 5,
        },
      },
    ]);
    const { result } = renderHook(() => useWorkspaceViewModel(data));
    await act(async () => {});
    act(() => result.current.selectLecture(lecture.id));
    await act(() => result.current.generateQuiz());
    expect(data.lectures.generateQuiz).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(result.current.quizRetryRemaining).toBe(0);
    await act(() => result.current.generateQuiz());
    expect(data.lectures.generateQuiz).toHaveBeenCalledWith(lecture.id);
  });
  it("retains a recording after failed upload and retries the same real file", async () => {
    const data = models();
    data.lectures.upload.mockRejectedValueOnce(new Error("Upload failed"));
    const { result } = renderHook(() => useWorkspaceViewModel(data));
    await waitFor(() => expect(result.current.loaded).toBe(true));
    const file = new File(["real audio bytes"], "meet.webm", {
      type: "audio/webm",
    });
    act(() => result.current.setTitle("Meet recording"));
    act(() => {
      result.current.openModal("meeting");
      result.current.captureCompleted(file);
    });
    await waitFor(() => expect(result.current.error).toBe("Upload failed"));
    expect(result.current.recorded).toBe(file);
    expect(result.current.modal).toBe(true);
    expect(data.lectures.createDemo).not.toHaveBeenCalled();
    await act(() => result.current.retryRecording());
    expect(data.lectures.upload).toHaveBeenLastCalledWith(
      expect.objectContaining({ media: file, source: "meeting" }),
    );
    expect(result.current.recorded).toBeNull();
    expect(result.current.selected).toBe(lecture.id);
    expect(result.current.modal).toBe(false);
  });
  it("keeps the upload dialog open during recording", async () => {
    const { result } = renderHook(() => useWorkspaceViewModel(modelsForDialog));
    await waitFor(() => expect(result.current.loaded).toBe(true));
    act(() => {
      result.current.openModal("meeting");
      result.current.setCaptureActive(true);
    });
    act(() => result.current.closeModal());
    expect(result.current.modal).toBe(true);
    act(() => result.current.setCaptureActive(false));
    act(() => result.current.closeModal());
    expect(result.current.modal).toBe(false);
  });
});
const modelsForDialog = models();
describe("Portal ViewModel", () => {
  it("recovers from a failed poll and stops polling after unmount", async () => {
    vi.useFakeTimers();
    const model = {
      list: vi
        .fn()
        .mockRejectedValueOnce(new Error("offline"))
        .mockResolvedValue([]),
    };
    const { result, unmount } = renderHook(() => usePortalViewModel(model));
    await act(async () => {});
    expect(result.current.loaded).toBe(true);
    expect(result.current.error).not.toBe("");
    await act(() => vi.advanceTimersByTimeAsync(4000));
    expect(result.current.error).toBe("");
    unmount();
    await act(() => vi.advanceTimersByTimeAsync(8000));
    expect(model.list).toHaveBeenCalledTimes(2);
  });
});
