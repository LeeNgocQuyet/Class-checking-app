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
import { allowNavigation } from "@/lib/navigation";
import {
  filterLectures,
  readLocation,
  locationUrl,
  pageSize,
  type WorkspaceLocation,
  type WorkspaceTab,
  type DetailSection,
} from "@/lib/workspace";
export type { WorkspaceTab } from "@/lib/workspace";
const defaultModels = { lectures: lectureModel, quizzes: quizModel };
export function useWorkspaceViewModel(models = defaultModels) {
  const [lectures, setLectures] = useState<Lecture[]>([]);
  const [quizzes, setQuizzes] = useState<Quiz[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [location, setLocation] = useState<WorkspaceLocation>({
    view: "dashboard",
    selected: null,
    section: "transcript",
    search: "",
    status: "all",
    sort: "newest",
    page: 1,
    dateFrom: "",
    dateTo: "",
  });
  const { view, selected } = location;
  const locationRef = useRef(location);
  const historyIndex = useRef(0);
  const restoring = useRef(false);
  const [modal, setModal] = useState(false);
  const [inputMode, setInputMode] = useState<UploadSource>("upload");
  const [title, setTitle] = useState("");
  const [course, setCourse] = useState(vi.home.defaultCourse);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [connectionError, setConnectionError] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [fieldError, setFieldError] = useState("");
  const [transfer, setTransfer] = useState<{
    done: number;
    total: number;
  } | null>(null);
  const [captureActive, setCaptureActive] = useState(false);
  const [recorded, setRecorded] = useState<File | null>(null);
  const [recordedDraft, setRecordedDraft] = useState<
    RecordingDraft | undefined
  >();
  const [uploadProgress, setUploadProgress] = useState("");
  const uploadController = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const requestId = useRef(0);
  const pending = useRef(false);
  function changeLocation(patch: Partial<WorkspaceLocation>, replace = false) {
    if (!allowNavigation()) return false;
    const next = { ...locationRef.current, ...patch };
    if (!replace) historyIndex.current++;
    window.history[replace ? "replaceState" : "pushState"](
      { ...window.history.state, lfIndex: historyIndex.current },
      "",
      locationUrl(next),
    );
    locationRef.current = next;
    setLocation(next);
    return true;
  }
  function setSelected(id: string | null) {
    changeLocation({
      selected: id,
      section: locationRef.current.view === "review" ? "quiz" : "transcript",
    });
  }
  useEffect(() => {
    const initial = readLocation();
    locationRef.current = initial;
    setLocation(initial);
    historyIndex.current = window.history.state?.lfIndex ?? 0;
    window.history.replaceState(
      { ...window.history.state, lfIndex: historyIndex.current },
      "",
    );
    const pop = () => {
      if (restoring.current) {
        restoring.current = false;
        return;
      }
      const index = window.history.state?.lfIndex;
      if (!allowNavigation()) {
        const delta =
          typeof index === "number" ? historyIndex.current - index : 0;
        if (delta) {
          restoring.current = true;
          window.history.go(delta);
        } else
          window.history.replaceState(
            { lfIndex: historyIndex.current },
            "",
            locationUrl(locationRef.current),
          );
        return;
      }
      historyIndex.current = index ?? historyIndex.current;
      locationRef.current = readLocation();
      setLocation(locationRef.current);
    };
    window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, []);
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
    setRefreshing(true);
    try {
      const [l, q, h] = await Promise.all([
        models.lectures.list(),
        models.quizzes.list(),
        models.lectures.health(),
      ]);
      if (!mounted.current || request !== requestId.current) return;
      setLectures(l);
      setQuizzes(q);
      setHealth(h);
      setConnectionError(false);
    } catch (error) {
      if (mounted.current && request === requestId.current)
        setConnectionError(true);
      throw error;
    } finally {
      if (mounted.current && request === requestId.current) {
        setLoaded(true);
        setRefreshing(false);
      }
    }
  }, [models]);
  useEffect(() => {
    void refresh().catch(() => {});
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
  async function upload(
    media: File,
    source: UploadSource = "upload",
    draft?: RecordingDraft,
  ) {
    if (!(draft?.title ?? title).trim()) {
      setFieldError(vi.ui.nameRequired);
      return;
    }
    setFieldError("");
    if (media.size > (health?.upload_max_mb ?? 250) * 1024 * 1024) {
      setError(vi.home.uploadTooLarge(health?.upload_max_mb ?? 250));
      return;
    }
    await run(async () => {
      const controller = new AbortController();
      uploadController.current = controller;
      setTransfer(null);
      try {
        const lecture = await models.lectures.upload({
          media,
          title: draft?.title ?? title,
          course: draft?.course ?? course,
          source,
          onProgress: setUploadProgress,
          onTransfer: (done, total) => setTransfer({ done, total }),
          signal: controller.signal,
        });
        if (draft) {
          try {
            await recordingStore.markUploaded(draft.id, lecture.id);
          } catch {
            setError(vi.recordings.markFailed);
          }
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
        setTransfer(null);
      }
    });
  }
  const savedRecordings = useSavedRecordingsViewModel((media, draft) =>
    upload(media, "meeting", draft),
  );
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
  const { remaining: quizRetryRemaining } = useProcessingErrorViewModel(
    quiz?.error_info,
  );
  const activeQuiz =
    quiz &&
    ["DRAFT", "UNDER_REVIEW", "APPROVED", "PUBLISHED", "CLOSED"].includes(
      quiz.status,
    )
      ? quiz
      : null;
  const visibleLectures = filterLectures(lectures, quizzes, location);
  const totalPages = Math.max(1, Math.ceil(visibleLectures.length / pageSize));
  const currentPage = Math.min(location.page, totalPages);
  const pageLectures =
    view === "dashboard"
      ? visibleLectures.slice(0, 5)
      : visibleLectures.slice(
          (currentPage - 1) * pageSize,
          currentPage * pageSize,
        );

  function navigate(tab: WorkspaceTab) {
    changeLocation({
      view: tab,
      selected: null,
      search: "",
      status: "all",
      page: 1,
      dateFrom: "",
      dateTo: "",
    });
  }
  function openModal(mode = inputMode) {
    if (!allowNavigation()) return;
    setFieldError("");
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
    if (
      lecture?.job_status &&
      ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(lecture.job_status)
    )
      return;
    if (lecture) return run(() => models.lectures.retry(lecture.id));
  }
  function generateQuiz() {
    if (
      quiz?.job_status &&
      ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(quiz.job_status)
    )
      return;
    if (quizRetryRemaining > 0) return;
    if (lecture) return run(() => models.lectures.generateQuiz(lecture.id));
  }
  return {
    lectures,
    quizzes,
    health,
    uploadMaxMb: health?.upload_max_mb ?? 250,
    quizQuestionCount: lecture?.demo ? 5 : (health?.quiz_question_count ?? 5),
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
    connectionError,
    refreshing,
    fieldError,
    transfer,
    location,
    currentPage,
    totalPages,
    setSearch: (search: string) => changeLocation({ search, page: 1 }, true),
    setStatus: (status: string) => changeLocation({ status, page: 1 }),
    setSort: (sort: string) => changeLocation({ sort, page: 1 }),
    setPage: (page: number) => changeLocation({ page }),
    setDates: (dateFrom: string, dateTo: string) =>
      changeLocation({ dateFrom, dateTo, page: 1 }, true),
    clearFilters: () =>
      changeLocation({
        search: "",
        status: "all",
        dateFrom: "",
        dateTo: "",
        page: 1,
      }),
    setSection: (section: DetailSection) => changeLocation({ section }),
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
    approvedQuizCount: quizzes.filter((q) => q.status === "APPROVED").length,
    reviewQuizCount: quizzes.filter((q) =>
      ["DRAFT", "UNDER_REVIEW", "APPROVED"].includes(q.status),
    ).length,
    publishedQuizCount: quizzes.filter((q) =>
      ["PUBLISHED", "CLOSED"].includes(q.status),
    ).length,
    lectureRows: pageLectures.map((lecture) => ({
      lecture,
      status:
        quizzes.find((q) => q.lecture_id === lecture.id)?.status ||
        lecture.status,
    })),
    generatingQuiz:
      !!quiz &&
      (["GENERATING", "PROCESSING_AI"].includes(quiz.status) ||
        (!!quiz.job_status &&
          ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(quiz.job_status))),
    processingLecture:
      !!lecture &&
      (["QUEUED", "PROCESSING"].includes(lecture.status) ||
        (!!lecture.job_status &&
          ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(lecture.job_status))),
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
    setTitle: (value: string) => {
      setTitle(value);
      setFieldError("");
    },
    setCourse,
    setFile,
    setCaptureActive: captureActivity,
  };
}
export type WorkspaceViewModel = ReturnType<typeof useWorkspaceViewModel>;
