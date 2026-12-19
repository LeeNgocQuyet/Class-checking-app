"use client";
import { useState } from "react";
import {
  BookOpen,
  LayoutDashboard,
  ListChecks,
  Plus,
  Upload,
  Video,
  ChevronRight,
  FileAudio,
  CheckCircle2,
  LoaderCircle,
  LogOut,
  HardDrive,
  Search,
  ArrowLeft,
  AudioWaveform,
  Mic,
} from "lucide-react";
import { vi } from "@/content/vi";
import { labels, time } from "@/lib/presentation";
import { allowNavigation } from "@/lib/navigation";
import Capture from "@/features/lecture/Capture";
import { SavedRecordingsView } from "@/features/lecture/SavedRecordingsView";
import { MeetingAudioStudio } from "@/features/meeting-audio/MeetingAudioStudio";
import Review from "@/features/quiz/Review";
import ProcessingError from "@/features/lecture/ProcessingError";
import { PortalView } from "@/features/portal/PortalView";
import { usePortalViewModel } from "@/features/portal/usePortalViewModel";
import { Dialog } from "@/components/Dialog";
import type { WorkspaceViewModel } from "./useWorkspaceViewModel";
import type { AuthUser } from "@/models/auth";
import { authModel } from "@/models/auth";
import { setCsrfToken } from "@/lib/http";
import { setRecordingIdentity } from "@/models/recordings";

export function WorkspaceView({
  vm,
  user,
}: {
  vm: WorkspaceViewModel;
  user: AuthUser;
}) {
  const [logoutError, setLogoutError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
  const portal = usePortalViewModel(undefined, vm.view === "published");
  const { view, lecture, quiz, busy, loaded, error, modal, captureActive } = vm;
  const nav = [
    { id: "dashboard", icon: LayoutDashboard, label: vi.ui.overview },
    { id: "lectures", icon: BookOpen, label: vi.ui.lectures },
    { id: "meeting_audio", icon: AudioWaveform, label: vi.ui.meetingAudio },
    { id: "review", icon: ListChecks, label: vi.ui.review },
    { id: "published", icon: CheckCircle2, label: vi.ui.published },
    { id: "recordings", icon: HardDrive, label: vi.ui.recordings },
  ] as const;
  async function logout() {
    if (!allowNavigation()) return;
    setLoggingOut(true);
    setLogoutError("");
    try {
      await authModel.logout();
      setCsrfToken("");
      setRecordingIdentity(null);
      window.location.assign("/login");
    } catch {
      setLogoutError(vi.ui.logoutError);
      setLoggingOut(false);
    }
  }
  const headings = {
    dashboard: vi.ui.welcome,
    lectures: vi.home.lecturesTitle,
    meeting_audio: vi.ui.meetingAudioHeading,
    review: vi.home.pendingTitle,
    published: vi.ui.published,
    recordings: vi.ui.savedHeading,
  };
  const locked = busy || captureActive;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <button
          className="brand brand-button"
          onClick={() => vm.navigate("dashboard")}
          aria-label="LectureFlow"
        >
          <span className="brand-icon">
            <BookOpen size={22} />
          </span>
          {vi.common.brandName}
          <span>{vi.common.brandSuffix}</span>
        </button>
        <div className="workspace-label">{vi.home.workspaceLabel}</div>
        <nav aria-label={vi.common.workspace}>
          {nav.map((item) => (
            <button
              key={item.id}
              className={view === item.id ? "active" : ""}
              aria-current={view === item.id ? "page" : undefined}
              onClick={() => vm.navigate(item.id)}
            >
              <item.icon size={19} />
              <span>{item.label}</span>
              {item.id === "review" && vm.reviewQuizCount > 0 && (
                <span className="nav-count">{vm.reviewQuizCount}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="profile">
          <div className="avatar">{user.email.slice(0, 2).toUpperCase()}</div>
          <div className="profile-info">
            <strong title={user.email}>{user.email}</strong>
            <small>{user.role === "admin" ? vi.ui.admin : vi.ui.teacher}</small>
          </div>
          <button
            className="icon-button"
            title={vi.ui.logout}
            aria-label={vi.ui.logout}
            disabled={locked || loggingOut}
            onClick={() => void logout()}
          >
            <LogOut size={18} />
          </button>
          {logoutError && <small role="alert">{logoutError}</small>}
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="topbar-breadcrumb">
            {vm.selected ? (
              <>
                <button
                  type="button"
                  className="topbar-back-btn"
                  onClick={vm.backToLectures}
                >
                  <ArrowLeft size={15} />
                  <span>{nav.find((item) => item.id === view)?.label}</span>
                </button>
                <ChevronRight size={14} />
                <strong>{vi.home.lectureDetail}</strong>
              </>
            ) : (
              <strong className="topbar-title">
                {nav.find((item) => item.id === view)?.label}
              </strong>
            )}
          </div>
          <div className="topbar-actions">
            {view !== "meeting_audio" && (
              <button
                type="button"
                className="topbar-quick-btn"
                onClick={() => vm.navigate("meeting_audio")}
              >
                <Mic size={14} />
                <span>Ghi âm phòng họp</span>
              </button>
            )}
            <span
              className={`status-indicator ${
                vm.connectionError
                  ? "is-offline"
                  : vm.refreshing
                    ? "is-syncing"
                    : loaded
                      ? "is-ready"
                      : "is-syncing"
              }`}
              role="status"
              title={
                vm.connectionError
                  ? vi.ui.connectionLost
                  : vm.refreshing
                    ? vi.ui.updating
                    : loaded
                      ? "Hệ thống sẵn sàng"
                      : vi.ui.connectionPending
              }
            >
              <span className="status-dot" aria-hidden="true" />
              {vm.connectionError ? (
                <span>Mất kết nối</span>
              ) : vm.refreshing ? (
                <span>{vi.ui.updating}</span>
              ) : null}
            </span>
          </div>
        </header>
        <main>
          {vm.connectionError && (
            <div className="notice" role="status">
              <span>{vi.ui.connectionLost}</span>
              <button
                disabled={vm.refreshing}
                onClick={() => void vm.refresh().catch(() => {})}
              >
                {vi.ui.retry}
              </button>
            </div>
          )}
          {vm.health?.worker_online === false && (
            <div className="notice" role="status">
              {vi.processingError.workerOffline}
            </div>
          )}
          {error && (
            <div className="error" role="alert">
              {error}
              <button onClick={vm.dismissError}>{vi.home.dismissAlert}</button>
            </div>
          )}
          {!vm.selected && (
            <div className="page-heading">
              <div>
                <div className="eyebrow">LECTUREFLOW</div>
                <h1>{headings[view]}</h1>
                <p>
                  {view === "dashboard"
                    ? vi.ui.overviewHint
                    : view === "meeting_audio"
                      ? vi.ui.meetingAudioHint
                      : view === "published"
                        ? vi.ui.publishedHint
                        : view === "recordings"
                          ? vi.ui.savedHint
                          : vi.home.listDescription}
                </p>
              </div>
              {view !== "published" && view !== "meeting_audio" && (
                <button
                  className="primary"
                  onClick={() => vm.openModal("upload")}
                >
                  <Plus size={18} />
                  {vi.home.addLecture}
                </button>
              )}
            </div>
          )}
          {view === "meeting_audio" ? (
            <MeetingAudioStudio />
          ) : view === "published" ? (
            <PortalView vm={portal} embedded />
          ) : view === "recordings" ? (
            <SavedRecordingsView vm={vm.savedRecordings} disabled={locked} />
          ) : (
            <>
              {!vm.selected && view === "dashboard" && (
                <>
                  <section className="workspace-intro">
                    <div>
                      <h2>{vi.home.heroTitle}</h2>
                      <p>
                        {vi.home.heroDescription} {vi.home.heroDescriptionEnd}
                      </p>
                    </div>
                    <div className="button-row">
                      <button
                        className="primary"
                        onClick={() => vm.openModal("meeting")}
                      >
                        <Video size={18} />
                        {vi.home.capture}
                      </button>
                      <button onClick={() => vm.openModal("upload")}>
                        <Upload size={18} />
                        {vi.home.upload}
                      </button>
                    </div>
                  </section>
                  <div
                    className="stats dashboard-stats"
                    aria-label={vi.ui.overview}
                  >
                    {[
                      {
                        label: vi.home.savedLectures,
                        count: vm.lectures.length,
                        go: "lectures",
                      },
                      {
                        label: vi.ui.pending,
                        count: vm.pendingQuizCount,
                        go: "review",
                      },
                      {
                        label: vi.ui.awaitingPublish,
                        count: vm.approvedQuizCount,
                        go: "review",
                      },
                      {
                        label: vi.home.published,
                        count: vm.publishedQuizCount,
                        go: "published",
                      },
                    ].map((stat) => (
                      <button
                        key={stat.label}
                        onClick={() => vm.navigate(stat.go as typeof view)}
                      >
                        <span>{stat.label}</span>
                        <strong>{loaded ? stat.count : "—"}</strong>
                        <ChevronRight size={18} />
                      </button>
                    ))}
                  </div>
                  {vm.savedRecordings.drafts.length > 0 && (
                    <div className="notice">
                      <span>
                        {vi.recordings.found(vm.savedRecordings.drafts.length)}
                      </span>
                      <button onClick={() => vm.navigate("recordings")}>
                        {vi.recordings.open}
                      </button>
                    </div>
                  )}
                </>
              )}
              {vm.selected ? (
                !loaded ? (
                  <Loading />
                ) : !lecture ? (
                  <section className="panel empty">
                    <h2>{vi.ui.missingLecture}</h2>
                    <button onClick={vm.backToLectures}>
                      {vi.home.backToLectures}
                    </button>
                  </section>
                ) : (
                  <>
                    <button
                      className="text-link detail-back"
                      onClick={vm.backToLectures}
                    >
                      <ArrowLeft size={17} />
                      {vi.home.backToLectures}
                    </button>
                    <div
                      className="detail-tabs"
                      role="tablist"
                      aria-label={vi.home.lectureDetail}
                      onKeyDown={(event) => {
                        if (
                          !["ArrowLeft", "ArrowRight", "Home", "End"].includes(
                            event.key,
                          )
                        )
                          return;
                        event.preventDefault();
                        const section =
                          event.key === "Home"
                            ? "transcript"
                            : event.key === "End"
                              ? "quiz"
                              : vm.location.section === "quiz"
                                ? "transcript"
                                : "quiz";
                        if (vm.setSection(section))
                          document.getElementById(`tab-${section}`)?.focus();
                      }}
                    >
                      <button
                        role="tab"
                        id="tab-transcript"
                        tabIndex={vm.location.section === "transcript" ? 0 : -1}
                        aria-selected={vm.location.section === "transcript"}
                        aria-controls="lecture-content"
                        className={
                          vm.location.section === "transcript" ? "active" : ""
                        }
                        onClick={() => vm.setSection("transcript")}
                      >
                        {vi.ui.transcript}
                      </button>
                      <button
                        role="tab"
                        id="tab-quiz"
                        tabIndex={vm.location.section === "quiz" ? 0 : -1}
                        aria-selected={vm.location.section === "quiz"}
                        aria-controls="lecture-content"
                        className={
                          vm.location.section === "quiz" ? "active" : ""
                        }
                        onClick={() => vm.setSection("quiz")}
                      >
                        {vi.ui.questions}
                        {quiz && (
                          <span
                            className={`badge ${quiz.status.toLowerCase()}`}
                          >
                            {labels[quiz.status] || quiz.status}
                          </span>
                        )}
                      </button>
                    </div>
                    <div
                      id="lecture-content"
                      role="tabpanel"
                      aria-labelledby={`tab-${vm.location.section}`}
                    >
                      {vm.location.section === "quiz" && vm.activeQuiz ? (
                        <Review
                          quiz={vm.activeQuiz}
                          lecture={lecture}
                          onRefresh={vm.refresh}
                          onBack={vm.backToLectures}
                        />
                      ) : (
                        <section className="panel lecture-detail">
                          <div className="section-heading">
                            <div>
                              <h1>{lecture.title}</h1>
                              <p>
                                {lecture.course} · {lecture.source}
                              </p>
                            </div>
                            <span
                              className={`badge ${lecture.status.toLowerCase()}`}
                            >
                              {labels[lecture.status] || lecture.status}
                            </span>
                          </div>
                          {lecture.demo && (
                            <div className="notice">{vi.home.demoNotice}</div>
                          )}
                          {lecture.error && (
                            <ProcessingError
                              message={lecture.error}
                              info={lecture.error_info}
                              busy={busy}
                              onRetry={vm.retryLecture}
                              automatic={vm.processingLecture}
                            />
                          )}
                          {vm.processingLecture && (
                            <div className="processing" role="status">
                              <LoaderCircle className="spin" />
                              {lecture.progress || vi.processingError.queued}
                            </div>
                          )}
                          {lecture.media_name && (
                            <audio
                              aria-label={vi.ui.transcript}
                              controls
                              preload="metadata"
                              src={vm.mediaUrl}
                            />
                          )}
                          <div className="section-heading">
                            <h2>
                              {vm.location.section === "quiz"
                                ? vi.ui.missingQuiz
                                : vi.ui.transcript}
                            </h2>
                            {lecture.status === "READY" &&
                              (vm.activeQuiz ? (
                                <button
                                  className="primary"
                                  onClick={() => vm.setSection("quiz")}
                                >
                                  <ListChecks size={17} />
                                  {vi.ui.questions}
                                </button>
                              ) : (
                                <button
                                  className="primary"
                                  disabled={
                                    busy ||
                                    vm.generatingQuiz ||
                                    vm.quizRetryRemaining > 0
                                  }
                                  onClick={vm.generateQuiz}
                                >
                                  {vm.generatingQuiz
                                    ? vi.home.generating
                                    : quiz?.status === "GENERATION_FAILED"
                                      ? vi.home.retryQuiz
                                      : vi.home.generateQuiz(
                                          vm.quizQuestionCount,
                                        )}
                                </button>
                              ))}
                          </div>
                          {quiz?.error && (
                            <ProcessingError
                              message={quiz.error}
                              info={quiz.error_info}
                              automatic={vm.generatingQuiz}
                            />
                          )}
                          {vm.generatingQuiz && (
                            <div className="processing" role="status">
                              <LoaderCircle className="spin" />
                              {quiz?.progress || vi.processingError.queued}
                            </div>
                          )}
                          <div className="lecture-transcript">
                            {lecture.segments.length ? (
                              lecture.segments.map((segment) => (
                                <div key={segment.id}>
                                  <span>
                                    {time(segment.start)} — {time(segment.end)}
                                  </span>
                                  <p>{segment.text}</p>
                                </div>
                              ))
                            ) : (
                              <p className="empty-copy">{vi.ui.noTranscript}</p>
                            )}
                          </div>
                        </section>
                      )}
                    </div>
                  </>
                )
              ) : (
                <section className="panel lecture-list-panel">
                  <div className="section-heading">
                    <h2>
                      {view === "dashboard"
                        ? vi.ui.recent
                        : view === "review"
                          ? vi.home.pendingTitle
                          : vi.home.lecturesTitle}
                    </h2>
                    {view === "dashboard" ? (
                      <button
                        className="text-link"
                        onClick={() => vm.navigate("lectures")}
                      >
                        {vi.ui.seeAll}
                        <ChevronRight size={16} />
                      </button>
                    ) : (
                      <span className="count">
                        {vi.home.lectureCount(vm.visibleLectures.length)}
                      </span>
                    )}
                  </div>
                  {view !== "dashboard" && (
                    <div className="list-filters">
                      <label className="search-field">
                        <Search size={18} />
                        <input
                          aria-label={vi.ui.search}
                          placeholder={vi.ui.search}
                          value={vm.location.search}
                          onChange={(event) => vm.setSearch(event.target.value)}
                        />
                      </label>
                      <select
                        aria-label={vi.ui.filterLabel}
                        value={vm.location.status}
                        onChange={(event) => vm.setStatus(event.target.value)}
                      >
                        <option value="all">{vi.ui.allStatuses}</option>
                        {[
                          "QUEUED",
                          "PROCESSING",
                          "READY",
                          "FAILED",
                          "DRAFT",
                          "UNDER_REVIEW",
                          "APPROVED",
                          "PUBLISHED",
                          "CLOSED",
                          "GENERATION_FAILED",
                        ].map((status) => (
                          <option key={status} value={status}>
                            {labels[status] || status}
                          </option>
                        ))}
                      </select>
                      <select
                        aria-label={vi.ui.sortLabel}
                        value={vm.location.sort}
                        onChange={(event) => vm.setSort(event.target.value)}
                      >
                        <option value="newest">{vi.ui.newest}</option>
                        <option value="oldest">{vi.ui.oldest}</option>
                      </select>
                      <label className="date-filter">
                        {vi.ui.fromDate}
                        <input
                          type="date"
                          value={vm.location.dateFrom}
                          max={vm.location.dateTo || undefined}
                          onChange={(event) =>
                            vm.setDates(event.target.value, vm.location.dateTo)
                          }
                        />
                      </label>
                      <label className="date-filter">
                        {vi.ui.toDate}
                        <input
                          type="date"
                          value={vm.location.dateTo}
                          min={vm.location.dateFrom || undefined}
                          onChange={(event) =>
                            vm.setDates(
                              vm.location.dateFrom,
                              event.target.value,
                            )
                          }
                        />
                      </label>
                    </div>
                  )}
                  {!loaded ? (
                    <Loading />
                  ) : vm.connectionError && vm.lectures.length === 0 ? (
                    <div className="empty">
                      <h3>{vi.ui.unavailable}</h3>
                      <p>{vi.ui.unavailableHint}</p>
                      <button onClick={() => void vm.refresh().catch(() => {})}>
                        {vi.ui.retry}
                      </button>
                    </div>
                  ) : !vm.visibleLectures.length ? (
                    <div className="empty">
                      <div className="empty-icon">
                        <FileAudio size={30} />
                      </div>
                      <h3>
                        {vm.location.search ||
                        vm.location.status !== "all" ||
                        vm.location.dateFrom ||
                        vm.location.dateTo
                          ? vi.ui.noResults
                          : view === "review"
                            ? vi.home.noPending
                            : vi.home.emptyTitle}
                      </h3>
                      <p>
                        {vm.location.search ||
                        vm.location.status !== "all" ||
                        vm.location.dateFrom ||
                        vm.location.dateTo
                          ? vi.ui.noResultsHint
                          : view === "review"
                            ? vi.home.reviewEmptyDescription
                            : `${vi.home.emptyDescription} ${vi.home.emptyDescriptionEnd}`}
                      </p>
                      {vm.location.search ||
                      vm.location.status !== "all" ||
                      vm.location.dateFrom ||
                      vm.location.dateTo ? (
                        <button onClick={vm.clearFilters}>
                          {vi.ui.clearFilters}
                        </button>
                      ) : (
                        view !== "review" && (
                          <button onClick={() => vm.openModal("upload")}>
                            <Upload size={17} />
                            {vi.home.upload}
                          </button>
                        )
                      )}
                    </div>
                  ) : (
                    <>
                      <div className="lecture-table">
                        {vm.lectureRows.map(({ lecture: item }) => {
                          const itemQuiz = vm.quizzes.find(
                            (q) => q.lecture_id === item.id,
                          );
                          return (
                            <button
                              key={item.id}
                              className="lecture-row"
                              onClick={() => vm.selectLecture(item.id)}
                            >
                              <div className="lecture-icon">
                                {item.source.includes("Meet") ? (
                                  <Video size={21} />
                                ) : (
                                  <FileAudio size={21} />
                                )}
                              </div>
                              <div className="lecture-info">
                                <strong>{item.title}</strong>
                                <small>
                                  {item.course} ·{" "}
                                  {new Date(item.created_at).toLocaleDateString(
                                    "vi-VN",
                                  )}
                                  {item.demo && ` · ${vi.home.demoData}`}
                                </small>
                              </div>
                              <div className="row-statuses">
                                <span>
                                  <small>{vi.ui.lectureState}</small>
                                  <span
                                    className={`badge ${item.status.toLowerCase()}`}
                                  >
                                    {labels[item.status] || item.status}
                                  </span>
                                </span>
                                {itemQuiz && (
                                  <span>
                                    <small>{vi.ui.quizState}</small>
                                    <span
                                      className={`badge ${itemQuiz.status.toLowerCase()}`}
                                    >
                                      {labels[itemQuiz.status] ||
                                        itemQuiz.status}
                                    </span>
                                  </span>
                                )}
                              </div>
                              <ChevronRight size={18} />
                            </button>
                          );
                        })}
                      </div>
                      {view !== "dashboard" && vm.totalPages > 1 && (
                        <div className="pagination">
                          <button
                            disabled={vm.currentPage <= 1}
                            onClick={() => vm.setPage(vm.currentPage - 1)}
                          >
                            {vi.ui.previous}
                          </button>
                          <span>
                            {vi.ui.page(vm.currentPage, vm.totalPages)}
                          </span>
                          <button
                            disabled={vm.currentPage >= vm.totalPages}
                            onClick={() => vm.setPage(vm.currentPage + 1)}
                          >
                            {vi.ui.next}
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </section>
              )}
            </>
          )}
          <footer>
            {vi.home.footerBrand}
            <span>{vi.home.footerDescription}</span>
          </footer>
        </main>
      </div>
      {modal && (
        <Dialog
          title={vi.home.modalTitle}
          locked={locked}
          onClose={vm.closeModal}
        >
          <div className="tabs">
            <button
              className={vm.inputMode === "upload" ? "active" : ""}
              disabled={locked}
              onClick={() => vm.setInputMode("upload")}
            >
              <Upload size={17} />
              {vi.home.uploadTab}
            </button>
            <button
              className={vm.inputMode === "meeting" ? "active" : ""}
              disabled={locked}
              onClick={() => vm.setInputMode("meeting")}
            >
              <Video size={17} />
              {vi.home.meetingTab}
            </button>
          </div>
          <label className="field">
            {vi.home.lectureName}
            <input
              autoFocus
              required
              maxLength={200}
              value={vm.title}
              disabled={locked}
              aria-invalid={!!vm.fieldError}
              aria-describedby={
                vm.fieldError ? "lecture-name-error" : undefined
              }
              onChange={(event) => vm.setTitle(event.target.value)}
              placeholder={vi.home.lecturePlaceholder}
            />
          </label>
          {vm.fieldError && (
            <p id="lecture-name-error" className="field-error" role="alert">
              {vm.fieldError}
            </p>
          )}
          <label className="field">
            {vi.home.course}
            <input
              maxLength={200}
              value={vm.course}
              disabled={locked}
              onChange={(event) => vm.setCourse(event.target.value)}
            />
          </label>
          {vm.inputMode === "upload" ? (
            <>
              <label className="dropzone">
                <Upload size={28} />
                <strong>
                  {vm.file ? vm.file.name : vi.home.chooseRecording}
                </strong>
                <span>{vi.home.formats(vm.uploadMaxMb)}</span>
                <small>{vi.home.recordingHint}</small>
                <input
                  aria-label={vi.home.chooseRecording}
                  type="file"
                  disabled={busy}
                  accept=".mp3,.mp4,.webm,.wav,.m4a"
                  onChange={(event) =>
                    vm.setFile(event.target.files?.[0] || null)
                  }
                />
              </label>
              <button
                className="primary full"
                disabled={!vm.file || busy}
                onClick={vm.uploadSelected}
              >
                {busy ? (
                  <LoaderCircle size={17} className="spin" />
                ) : (
                  <Upload size={17} />
                )}
                {busy ? vi.home.uploading : vi.home.uploadAndTranscribe}
              </button>
            </>
          ) : (
            <Capture
              title={vm.title}
              course={vm.course}
              uploadMaxMb={vm.uploadMaxMb}
              onActive={vm.setCaptureActive}
              disabled={busy || !vm.title.trim()}
              onCapture={vm.captureCompleted}
            />
          )}
          {vm.inputMode === "meeting" && !vm.title.trim() && (
            <p className="field-error">{vi.ui.nameRequired}</p>
          )}
          {vm.recorded && !busy && (
            <button
              className="full"
              disabled={captureActive}
              onClick={vm.retryRecording}
            >
              {vi.home.retryRecording}
            </button>
          )}
          {vm.uploadProgress && (
            <div className="upload-progress" role="status">
              <label htmlFor="upload-progress">{vi.ui.uploadState}</label>
              <progress
                id="upload-progress"
                max={vm.transfer?.total || 1}
                value={vm.transfer?.done}
              />
              <p>{vm.uploadProgress}</p>
              <button onClick={vm.pauseUpload}>{vi.upload.pause}</button>
            </div>
          )}
          <details className="upload-help">
            <summary>{vi.ui.savedHeading}</summary>
            <p>{vi.upload.hint}</p>
            <button
              disabled={locked}
              onClick={() => {
                vm.closeModal();
                vm.navigate("recordings");
              }}
            >
              {vi.recordings.open}
            </button>
          </details>
          {error && (
            <div className="error" role="alert">
              {error}
            </div>
          )}
          <p className="modal-footnote">{vi.home.realRecordingNotice}</p>
        </Dialog>
      )}
    </div>
  );
}
function Loading() {
  return (
    <div className="empty" role="status">
      <LoaderCircle className="spin" />
      {vi.common.loading}
    </div>
  );
}
