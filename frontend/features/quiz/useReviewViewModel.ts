"use client";
import { useEffect, useRef, useState } from "react";
import { vi } from "@/content/vi";
import { lectureMediaUrl, quizModel, type QuizAction } from "@/models/api";
import type { Quiz, Lecture, Question } from "@/models/types";

export type ReviewProps = {
  quiz: Quiz;
  lecture: Lecture;
  onRefresh: () => Promise<void>;
  onBack: () => void;
};
export function useReviewViewModel(
  { quiz, lecture, onRefresh, onBack }: ReviewProps,
  model = quizModel,
) {
  const [questions, setQuestions] = useState<Question[]>(quiz.questions);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [source, setSource] = useState<string | null>(null);
  const player = useRef<HTMLAudioElement | null>(null);
  const pending = useRef(false);
  useEffect(() => {
    setQuestions(quiz.questions);
    setDirty(false);
  }, [quiz.id, quiz.revision]);
  const editable =
    ["DRAFT", "UNDER_REVIEW", "APPROVED"].includes(quiz.status) &&
    quiz.sync_status !== "SYNCING";
  function update(index: number, patch: Partial<Question>) {
    if (!editable || pending.current) return;
    setQuestions((q) =>
      q.map((v, i) => (i === index ? { ...v, ...patch } : v)),
    );
    setDirty(true);
  }
  function removeQuestion(index: number) {
    if (!editable || pending.current || questions.length <= 1) return;
    setQuestions((q) => q.filter((_, i) => i !== index));
    setDirty(true);
  }
  function addQuestion() {
    if (
      !editable ||
      pending.current ||
      questions.length >= 20 ||
      !lecture.segments.length
    )
      return;
    setQuestions((q) => [
      ...q,
      {
        text: vi.review.newQuestion,
        options: [
          vi.review.optionA,
          vi.review.optionB,
          vi.review.optionC,
          vi.review.optionD,
        ],
        correct_index: 0,
        explanation: vi.review.newExplanation,
        difficulty: "medium",
        source_ids: [lecture.segments[0].id],
      },
    ]);
    setDirty(true);
  }
  function updateOption(index: number, optionIndex: number, value: string) {
    update(index, {
      options: questions[index].options.map((option, i) =>
        i === optionIndex ? value : option,
      ),
    });
  }
  function toggleSource(index: number, id: string, checked: boolean) {
    const ids = questions[index].source_ids;
    update(index, {
      source_ids: checked
        ? [...new Set([...ids, id])]
        : ids.filter((value) => value !== id),
    });
  }
  function selectSource(id: string, play = false) {
    setSource(id);
    const segment = lecture.segments.find((s) => s.id === id);
    if (play && player.current && segment) {
      player.current.currentTime = segment.start;
      void player.current.play().catch(() => {});
    }
  }
  function back() {
    if (!dirty || window.confirm(vi.review.discardChanges)) onBack();
  }
  async function action(name: "save" | QuizAction) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      if (name === "save") await model.save(quiz.id, quiz.revision, questions);
      else await model.transition(quiz.id, quiz.revision, name);
      await onRefresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  return {
    quiz,
    lecture,
    questions,
    dirty,
    busy,
    error,
    source,
    player,
    editable,
    segment: lecture.segments.find((s) => s.id === source),
    mediaUrl: lectureMediaUrl(lecture.id),
    canAddQuestion:
      editable && !busy && questions.length < 20 && lecture.segments.length > 0,
    update,
    removeQuestion,
    addQuestion,
    updateOption,
    toggleSource,
    selectSource,
    back,
    action,
  };
}
export type ReviewViewModel = ReturnType<typeof useReviewViewModel>;
