import { describe, it, expect, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useReviewViewModel } from "@/features/quiz/useReviewViewModel";
import type { Lecture, Quiz } from "@/models/types";

const lecture: Lecture = {
  id: "lecture-1",
  title: "Lecture",
  course: "Web",
  source: "upload",
  demo: false,
  status: "READY",
  progress: "",
  created_at: "2026-09-14",
  segments: [{ id: "source-1", start: 0, end: 10, text: "Real source" }],
};
const quiz: Quiz = {
  id: "quiz-1",
  lecture_id: lecture.id,
  title: "Quiz",
  course: "Web",
  demo: false,
  status: "DRAFT",
  sync_status: "NOT_SYNCED",
  revision: 4,
  created_at: "2026-09-14",
  questions: [
    {
      text: "Original",
      options: ["A", "B", "C", "D"],
      correct_index: 0,
      explanation: "Explanation",
      difficulty: "medium",
      source_ids: ["source-1"],
    },
  ],
};
function setup(initial = quiz, source = lecture) {
  const model = {
    list: vi.fn(),
    save: vi.fn().mockResolvedValue(initial),
    transition: vi.fn().mockResolvedValue(initial),
  };
  const onRefresh = vi.fn().mockResolvedValue(undefined);
  const onBack = vi.fn();
  const hook = renderHook(
    ({ value }) =>
      useReviewViewModel(
        { quiz: value, lecture: source, onRefresh, onBack },
        model,
      ),
    { initialProps: { value: initial } },
  );
  return { ...hook, model, onRefresh, onBack };
}

describe("Review ViewModel", () => {
  it("saves edited questions with the current revision and resets only on a new revision", async () => {
    const { result, model, onRefresh, rerender } = setup();
    act(() => result.current.update(0, { text: "Edited" }));
    expect(result.current.dirty).toBe(true);
    rerender({ value: { ...quiz } });
    expect(result.current.questions[0].text).toBe("Edited");
    await act(() => result.current.action("save"));
    expect(model.save).toHaveBeenCalledWith(
      quiz.id,
      4,
      expect.arrayContaining([expect.objectContaining({ text: "Edited" })]),
    );
    expect(onRefresh).toHaveBeenCalledOnce();
    rerender({
      value: {
        ...quiz,
        revision: 5,
        questions: [{ ...quiz.questions[0], text: "Edited" }],
      },
    });
    expect(result.current.dirty).toBe(false);
  });
  it("keeps edits on save failure and allows retry", async () => {
    const { result, model } = setup();
    model.save.mockRejectedValueOnce(new Error("Revision conflict"));
    act(() => result.current.update(0, { text: "Keep this edit" }));
    await act(() => result.current.action("save"));
    expect(result.current.error).toBe("Revision conflict");
    expect(result.current.questions[0].text).toBe("Keep this edit");
    expect(result.current.dirty).toBe(true);
    expect(result.current.busy).toBe(false);
    await act(() => result.current.action("save"));
    expect(result.current.error).toBe("");
    expect(model.save).toHaveBeenCalledTimes(2);
  });
  it("prevents duplicate publication requests and retries after a failure", async () => {
    const { result, model } = setup({ ...quiz, status: "APPROVED" });
    let reject!: (e: Error) => void;
    model.transition.mockImplementationOnce(
      () =>
        new Promise((_, fail) => {
          reject = fail;
        }),
    );
    let request!: Promise<void>;
    act(() => {
      request = result.current.action("publish");
    });
    await act(() => result.current.action("publish"));
    expect(model.transition).toHaveBeenCalledTimes(1);
    await act(async () => {
      reject(new Error("Portal unavailable"));
      await request;
    });
    expect(result.current.error).toBe("Portal unavailable");
    await act(() => result.current.action("publish"));
    expect(model.transition).toHaveBeenLastCalledWith(quiz.id, 4, "publish");
    expect(model.transition).toHaveBeenCalledTimes(2);
  });
  it("protects published content and the last remaining question", () => {
    const published = setup({ ...quiz, status: "PUBLISHED" });
    act(() => published.result.current.update(0, { text: "Forbidden" }));
    expect(published.result.current.questions[0].text).toBe("Original");
    const draft = setup();
    act(() => draft.result.current.removeQuestion(0));
    expect(draft.result.current.questions).toHaveLength(1);
  });
  it("does not create a question without a source and preserves the original question when adding", () => {
    const empty = setup(quiz, { ...lecture, segments: [] });
    expect(empty.result.current.canAddQuestion).toBe(false);
    act(() => empty.result.current.addQuestion());
    expect(empty.result.current.questions).toHaveLength(1);
    const valid = setup();
    act(() => valid.result.current.addQuestion());
    expect(valid.result.current.questions[1].source_ids).toEqual([]);
    expect(valid.result.current.questions[1].correct_index).toBe(-1);
    expect(quiz.questions).toHaveLength(1);
  });
});
