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
  const [conflict, setConflict] = useState(false);
  const [notice, setNotice] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const base = useRef({ id: quiz.id, revision: quiz.revision });
  const dirtyRef = useRef(false);
  const player = useRef<HTMLAudioElement | null>(null);
  const pending = useRef(false);
  useEffect(() => {
    if (base.current.id === quiz.id && base.current.revision === quiz.revision)
      return;
    if (base.current.id === quiz.id && dirtyRef.current) {
      setConflict(true);
      return;
    }
    base.current = { id: quiz.id, revision: quiz.revision };
    setQuestions(quiz.questions);
    setDirty(false);
    dirtyRef.current = false;
    setConflict(false);
  }, [quiz.id, quiz.revision]);
  useEffect(() => {
    const guard = (event: Event) => {
      if (dirtyRef.current && !window.confirm(vi.review.discardChanges))
        event.preventDefault();
    };
    const unload = (event: BeforeUnloadEvent) => {
      if (dirtyRef.current) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    const link = (event: MouseEvent) => {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        event.altKey
      )
        return;
      const anchor = (event.target as Element)?.closest?.(
        "a[href]",
      ) as HTMLAnchorElement | null;
      if (
        !anchor ||
        anchor.target === "_blank" ||
        anchor.hasAttribute("download") ||
        anchor.getAttribute("href")?.startsWith("#")
      )
        return;
      guard(event);
    };
    window.addEventListener("lectureflow:before-navigate", guard);
    window.addEventListener("beforeunload", unload);
    document.addEventListener("click", link, true);
    return () => {
      window.removeEventListener("lectureflow:before-navigate", guard);
      window.removeEventListener("beforeunload", unload);
      document.removeEventListener("click", link, true);
    };
  }, []);
  function markDirty() {
    dirtyRef.current = true;
    setDirty(true);
    setNotice("");
  }
  function useLatest() {
    if (dirtyRef.current && !window.confirm(vi.review.discardChanges)) return;
    base.current = { id: quiz.id, revision: quiz.revision };
    setQuestions(quiz.questions);
    dirtyRef.current = false;
    setDirty(false);
    setConflict(false);
    setError("");
    setSubmitted(false);
  }
  function downloadDraft() {
    const url = URL.createObjectURL(
      new Blob(
        [
          JSON.stringify(
            { quiz_id: quiz.id, revision: base.current.revision, questions },
            null,
            2,
          ),
        ],
        { type: "application/json" },
      ),
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `lectureflow-draft-${quiz.id}.json`;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const editable =
    ["DRAFT", "UNDER_REVIEW", "APPROVED"].includes(quiz.status) &&
    quiz.sync_status !== "SYNCING";
  function update(index: number, patch: Partial<Question>) {
    if (!editable || pending.current) return;
    setQuestions((q) =>
      q.map((v, i) => (i === index ? { ...v, ...patch } : v)),
    );
    markDirty();
  }
  function removeQuestion(index: number) {
    if (!editable || pending.current || questions.length <= 1) return;
    setQuestions((q) => q.filter((_, i) => i !== index));
    markDirty();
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
        text: "",
        options: ["", "", "", ""],
        correct_index: -1,
        explanation: "",
        difficulty: "medium",
        source_ids: [],
      },
    ]);
    markDirty();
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
    onBack();
  }
  const questionErrors = questions.map((q) => ({
    text:
      q.text.trim().length < 3 || q.text.length > 2000
        ? vi.ui.questionTextError
        : "",
    options:
      q.options.length !== 4 ||
      q.options.some((o) => !o.trim()) ||
      new Set(q.options.map((o) => o.trim().toLocaleLowerCase())).size !== 4
        ? vi.ui.optionsError
        : "",
    answer:
      !Number.isInteger(q.correct_index) ||
      q.correct_index < 0 ||
      q.correct_index > 3
        ? vi.ui.answerError
        : "",
    explanation:
      q.explanation.trim().length < 3 || q.explanation.length > 4000
        ? vi.ui.explanationError
        : "",
    sources:
      !q.source_ids.length ||
      q.source_ids.length > 20 ||
      q.source_ids.some((id) => !lecture.segments.some((s) => s.id === id))
        ? vi.ui.sourcesError
        : "",
  }));
  async function action(name: "save" | QuizAction) {
    if (pending.current) return;
    if (conflict) {
      setError(vi.ui.conflict);
      return;
    }
    if (name === "save") {
      setSubmitted(true);
      if (
        questionErrors.some((errors) => Object.values(errors).some(Boolean))
      ) {
        setError(vi.ui.invalidQuestion);
        return;
      }
    }
    if (name !== "save" && dirtyRef.current) return;
    if (name === "close" && !window.confirm(vi.ui.closeConfirm)) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      if (name === "save") {
        await model.save(quiz.id, base.current.revision, questions);
        dirtyRef.current = false;
        setDirty(false);
        setSubmitted(false);
        setNotice(vi.ui.saved);
      } else await model.transition(quiz.id, base.current.revision, name);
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
    conflict,
    notice,
    submitted,
    questionErrors,
    useLatest,
    downloadDraft,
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
