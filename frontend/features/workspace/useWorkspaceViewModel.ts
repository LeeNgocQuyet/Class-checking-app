"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { vi } from "@/content/vi";
import {
  lectureModel,
  quizModel,
  lectureMediaUrl,
  type UploadSource,
} from "@/models/api";
import type { Lecture, Quiz, Health } from "@/models/types";
import { useProcessingErrorViewModel } from "@/features/lecture/useProcessingErrorViewModel";
import { recordingStore, type RecordingDraft } from "@/models/recordings";
import { useSavedRecordingsViewModel } from "@/features/lecture/useSavedRecordingsViewModel";
export type WorkspaceTab = "dashboard" | "lectures" | "review";
const defaultModels = { lectures: lectureModel, quizzes: quizModel };
export function useWorkspaceViewModel(models = defaultModels) {
  const [lectures, setLectures] = useState<Lecture[]>([]);
  const [quizzes, setQuizzes] = useState<Quiz[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [view, setView] = useState<WorkspaceTab>("dashboard");
  const [selected, setSelected] = useState<string | null>(null);
  const [modal, setModal] = useState(false);
  const [inputMode, setInputMode] = useState<UploadSource>("upload");
  const [title, setTitle] = useState("");
  const [course, setCourse] = useState(vi.home.defaultCourse);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [captureActive, setCaptureActive] = useState(false);
  const [recorded, setRecorded] = useState<File | null>(null);
  const [recordedDraft, setRecordedDraft] = useState<RecordingDraft | undefined>();
  const [uploadProgress, setUploadProgress] = useState("");
  const uploadController = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const requestId = useRef(0);
  const pending = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      requestId.current++;
      uploadController.current?.abort();
    };
  }, []);
  const refresh = useCallback(async () => {
    const request = ++requestId.current;
    const [l, q, h] = await Promise.all([
      models.lectures.list(),
      models.quizzes.list(),
      models.lectures.health(),
    ]);
    if (!mounted.current || request !== requestId.current) return;
    setLectures(l);
    setQuizzes(q);
    setHealth(h);
    setLoaded(true);
  }, [models]);
  useEffect(() => {
    void refresh().catch(() => {
      setError(vi.home.backendUnavailable);
      setLoaded(true);
    });
  }, [refresh]);
  useEffect(() => {
    const timer = setInterval(() => {
      void refresh().catch(() => {});
    }, 3000);
    return () => clearInterval(timer);
  }, [refresh]);
  async function run(job: () => Promise<unknown>) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      await job();
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  async function upload(media: File, source: UploadSource = "upload", draft?: RecordingDraft) {
    if (media.size > (health?.upload_max_mb ?? 250) * 1024 * 1024) {
      setError(vi.home.uploadTooLarge(health?.upload_max_mb ?? 250));
      return;
    }
    await run(async () => {
      const controller = new AbortController();
      uploadController.current = controller;
      try {
        const lecture = await models.lectures.upload({
          media,
          title: draft?.title ?? title,
          course: draft?.course ?? course,
          source,
          onProgress: setUploadProgress,
          signal: controller.signal,
        });
        if (draft) {
          try { await recordingStore.markUploaded(draft.id, lecture.id); }
          catch { setError(vi.recordings.markFailed); }
        }
        setModal(false);
        setRecorded(null);
        setRecordedDraft(undefined);
        setFile(null);
        setSelected(lecture.id);
      } catch (error) {
        if (controller.signal.aborted) throw new Error(vi.upload.paused);
        throw error;
      } finally {
        uploadController.current = null;
        setUploadProgress("");
      }
    });
  }
  const savedRecordings = useSavedRecordingsViewModel((media, draft) => upload(media, "meeting", draft));
  async function demo() {
    await run(async () => {
      const lecture = await models.lectures.createDemo(
        vi.home.demoTitle,
        vi.home.demoCourse,
      );
      setSelected(lecture.id);
    });
  }
  const lecture = lectures.find((l) => l.id === selected);
  const quiz = quizzes.find((q) => q.lecture_id === selected);
  const { remaining: quizRetryRemaining } = useProcessingErrorViewModel(quiz?.error_info);
  const activeQuiz =
    quiz &&
    ["DRAFT", "UNDER_REVIEW", "APPROVED", "PUBLISHED", "CLOSED"].includes(
      quiz.status,
    )
      ? quiz
      : null;
  const visibleLectures =
    view === "review"
      ? lectures.filter((l) =>
          quizzes.some(
            (q) =>
              q.lecture_id === l.id &&
              ["DRAFT", "UNDER_REVIEW", "APPROVED"].includes(q.status),
          ),
        )
      : lectures;

  function navigate(tab: WorkspaceTab) {
    setView(tab);
    setSelected(null);
  }
  function openModal(mode = inputMode) {
    setInputMode(mode);
    setModal(true);
  }
  function closeModal() {
    if (!busy && !captureActive) setModal(false);
  }
  function captureCompleted(media: File, draft?: RecordingDraft) {
    setRecorded(media);
    setRecordedDraft(draft);
    void upload(media, "meeting", draft);
  }
  function captureActivity(active: boolean) {
    setCaptureActive(active);
    if (active) {
      setRecorded(null);
      setRecordedDraft(undefined);
    }
  }
  function uploadSelected() {
    if (file) return upload(file);
  }
  function retryRecording() {
    if (recorded) return upload(recorded, "meeting", recordedDraft);
  }
  function retryLecture() {
    if (lecture?.job_status && ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(lecture.job_status)) return;
    if (lecture) return run(() => models.lectures.retry(lecture.id));
  }
  function generateQuiz() {
    if (quiz?.job_status && ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(quiz.job_status)) return;
    if (quizRetryRemaining > 0) return;
    if (lecture) return run(() => models.lectures.generateQuiz(lecture.id));
  }
  return {
    lectures,
    health,
    uploadMaxMb: health?.upload_max_mb ?? 250,
    quizQuestionCount: lecture?.demo ? 5 : health?.quiz_question_count ?? 5,
    quizRetryRemaining,
    view,
    selected,
    modal,
    inputMode,
    title,
    course,
    file,
    busy,
    uploadProgress,
    pauseUpload: () => uploadController.current?.abort(),
    error,
    loaded,
    captureActive,
    recorded,
    savedRecordings,
    lecture,
    quiz,
    activeQuiz,
    visibleLectures,
    pendingQuizCount: quizzes.filter((q) =>
      ["DRAFT", "UNDER_REVIEW"].includes(q.status),
    ).length,
    publishedQuizCount: quizzes.filter((q) =>
      ["PUBLISHED", "CLOSED"].includes(q.status),
    ).length,
    lectureRows: visibleLectures.map((lecture) => ({
      lecture,
      status:
        quizzes.find((q) => q.lecture_id === lecture.id)?.status ||
        lecture.status,
    })),
    generatingQuiz:
      !!quiz && (["GENERATING", "PROCESSING_AI"].includes(quiz.status) ||
        !!quiz.job_status && ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(quiz.job_status)),
    processingLecture:
      !!lecture && (["QUEUED", "PROCESSING"].includes(lecture.status) ||
        !!lecture.job_status && ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(lecture.job_status)),
    mediaUrl: lecture ? lectureMediaUrl(lecture.id) : "",
    refresh,
    demo,
    navigate,
    openModal,
    closeModal,
    captureCompleted,
    uploadSelected,
    retryRecording,
    retryLecture,
    generateQuiz,
    selectLecture: setSelected,
    backToLectures: () => setSelected(null),
    dismissError: () => setError(""),
    setInputMode,
    setTitle,
    setCourse,
    setFile,
    setCaptureActive: captureActivity,
  };
}
export type WorkspaceViewModel = ReturnType<typeof useWorkspaceViewModel>;
