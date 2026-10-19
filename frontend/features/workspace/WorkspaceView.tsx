"use client";
import { useState } from "react";
import { vi } from "@/content/vi";
import {
  BookOpen,
  LayoutDashboard,
  ListChecks,
  ArrowUpRight,
  Plus,
  Upload,
  Video,
  Sparkles,
  ChevronRight,
  Settings2,
  Radio,
  FileAudio,
  X,
  CheckCircle2,
  LoaderCircle,
  ExternalLink,
} from "lucide-react";
import { labels, time } from "@/lib/presentation";
import Capture from "@/features/lecture/Capture";
import { SavedRecordingsView } from "@/features/lecture/SavedRecordingsView";
import Review from "@/features/quiz/Review";
import ProcessingError from "@/features/lecture/ProcessingError";
import type { WorkspaceViewModel } from "./useWorkspaceViewModel";
import type { AuthUser } from "@/models/auth";
import { authModel } from "@/models/auth";
import { setCsrfToken } from "@/lib/http";
import { setRecordingIdentity } from "@/models/recordings";
export function WorkspaceView({ vm, user }: { vm: WorkspaceViewModel; user: AuthUser }) {
  const [logoutError, setLogoutError] = useState("");
  const {
    lectures,
    health,
    uploadMaxMb,
    quizQuestionCount,
    quizRetryRemaining,
    view,
    selected,
    modal,
    inputMode,
    title,
    course,
    file,
    busy,
    error,
    loaded,
    captureActive,
    recorded,
    lecture,
    quiz,
    activeQuiz,
    visibleLectures,
    pendingQuizCount,
    publishedQuizCount,
    lectureRows,
    generatingQuiz,
    processingLecture,
    mediaUrl,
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
    selectLecture,
    backToLectures,
    dismissError,
    setInputMode,
    setTitle,
    setCourse,
    setFile,
    setCaptureActive,
  } = vm;
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="/">
          <span className="brand-icon">
            <BookOpen size={22} />
          </span>
          {vi.common.brandName}
          <span>{vi.common.brandSuffix}</span>
          <i />
        </a>
        <div className="workspace-label">{vi.home.workspaceLabel}</div>
        <nav>
          {(
            [
              {
                id: "dashboard",
                icon: LayoutDashboard,
                label: vi.home.dashboard,
              },
              { id: "lectures", icon: BookOpen, label: vi.home.lectures },
              { id: "review", icon: ListChecks, label: vi.home.review },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              className={view === item.id ? "active" : ""}
              onClick={() => navigate(item.id)}
            >
              <item.icon size={19} />
              {item.label}
              {item.id === "review" && (
                <span className="nav-count">{pendingQuizCount}</span>
              )}
            </button>
          ))}
          <a href="/portal" target="_blank">
            <ExternalLink size={19} />
            {vi.home.portal}
            <ArrowUpRight size={14} />
          </a>
        </nav>
        <div className="sidebar-note">
          <span className="tiny-label">{vi.home.sidebarEyebrow}</span>
          <p>
            {vi.home.sidebarHelp}
            <br />
            {vi.home.sidebarDecision}
          </p>
          <div className="mini-flow">
            <Radio size={16} />
            <span>—</span>
            <Sparkles size={16} />
            <span>—</span>
            <CheckCircle2 size={16} />
          </div>
        </div>
        <div className="profile">
          <div className="avatar">{user.email.slice(0, 2).toUpperCase()}</div>
          <div>
            <strong>{user.email}</strong>
            <small>{user.role === "admin" ? "Quản trị viên" : "Người dùng"}</small>
          </div>
          <button type="button" disabled={captureActive || busy} onClick={() => void authModel.logout().then(() => {
            setCsrfToken(""); setRecordingIdentity(null); window.location.assign("/login");
          }).catch(() => setLogoutError("Không đăng xuất được. Hãy thử lại."))}>Đăng xuất</button>
          {logoutError && <small role="alert">{logoutError}</small>}
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div>
            {vi.common.workspace} <ChevronRight size={14} />{" "}
            <strong>
              {selected
                ? vi.home.lectureDetail
                : view === "review"
                  ? vi.home.review
                  : vi.home.dashboard}
            </strong>
          </div>
          <span className="local-status">
            <i /> {vi.home.demoSpace}
          </span>
        </header>
        <main>
          {vm.savedRecordings.drafts.length > 0 && (
            <div className="notice">
              {vi.recordings.found(vm.savedRecordings.drafts.length)}{" "}
              <button onClick={() => openModal("meeting")}>{vi.recordings.open}</button>
            </div>
          )}
          {health?.worker_online === false && (
            <div className="notice" role="status">{vi.processingError.workerOffline}</div>
          )}
          {error && (
            <div className="error" role="alert">
              {error}
              <button
                className="icon-button"
                onClick={dismissError}
                aria-label={vi.home.dismissAlert}
              >
                <X size={16} />
              </button>
            </div>
          )}
          {lecture && activeQuiz ? (
            <Review
              quiz={activeQuiz}
              lecture={lecture}
              onRefresh={refresh}
              onBack={backToLectures}
            />
          ) : (
            <>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">{vi.home.eyebrow}</div>
                  <h1>
                    {view === "review" ? vi.home.reviewTitle : vi.home.title}
                  </h1>
                  <p>{vi.home.subtitle}</p>
                </div>
                <button className="primary" onClick={() => openModal()}>
                  <Plus size={18} /> {vi.home.addLecture}
                </button>
              </div>
              {view === "dashboard" && !selected && (
                <section className="hero">
                  <div className="hero-copy">
                    <span className="pill">
                      <Sparkles size={14} /> {vi.home.heroEyebrow}
                    </span>
                    <h2>
                      {vi.home.heroTitle}
                      <br />
                      <em>{vi.home.heroEmphasis}</em>
                    </h2>
                    <p>
                      {vi.home.heroDescription}
                      <br className="desktop" /> {vi.home.heroDescriptionEnd}
                    </p>
                    <div className="button-row">
                      <button
                        className="dark-button"
                        onClick={() => openModal("meeting")}
                      >
                        <Video size={17} /> {vi.home.capture}{" "}
                        <ArrowUpRight size={16} />
                      </button>
                      <button
                        className="hero-secondary"
                        onClick={() => openModal("upload")}
                      >
                        {vi.home.upload} <Upload size={16} />
                      </button>
                    </div>
                  </div>
                  <div className="hero-art" aria-hidden="true">
                    <div className="orbit orbit-one" />
                    <div className="orbit orbit-two" />
                    <div className="floating-tag">
                      <span className="green-dot" /> {vi.home.connectedLecture}
                    </div>
                    <div className="audio-card">
                      <div className="audio-card-title">
                        <span>
                          <Radio size={17} /> {vi.home.audioTitle}
                        </span>
                        <span>{vi.home.audioDuration}</span>
                      </div>
                      <div className="wave">
                        {[
                          20, 35, 25, 52, 72, 43, 88, 58, 35, 64, 95, 55, 30,
                          70, 48, 82, 40, 62, 25, 45, 68, 30, 50, 22,
                        ].map((h, i) => (
                          <i key={i} style={{ height: `${h}%` }} />
                        ))}
                      </div>
                      <div className="audio-caption">
                        {vi.home.audioCaption}
                      </div>
                    </div>
                    <div className="floating-quiz">
                      <span className="success-icon">
                        <Check size={17} />
                      </span>
                      <div>
                        <strong>{vi.home.groundedQuestion}</strong>
                        <small>{vi.home.sourceTrace}</small>
                      </div>
                      <Sparkles size={16} />
                    </div>
                  </div>
                </section>
              )}
              {!selected && (
                <div className="stats">
                  <div>
                    <span>{vi.home.savedLectures}</span>
                    <strong>{String(lectures.length).padStart(2, "0")}</strong>
                    <BookOpen />
                  </div>
                  <div>
                    <span>{vi.home.pendingQuizzes}</span>
                    <strong>{String(pendingQuizCount).padStart(2, "0")}</strong>
                    <ListChecks />
                  </div>
                  <div>
                    <span>{vi.home.published}</span>
                    <strong>
                      {String(publishedQuizCount).padStart(2, "0")}
                    </strong>
                    <CheckCircle2 />
                  </div>
                </div>
              )}
              {lecture ? (
                <section className="panel lecture-detail">
                  <button className="text-link" onClick={backToLectures}>
                    {vi.home.backToLectures}
                  </button>
                  <div className="section-heading">
                    <div>
                      <h2>{lecture.title}</h2>
                      <p>
                        {lecture.course} · {lecture.source}
                      </p>
                    </div>
                    <span className={`badge ${lecture.status.toLowerCase()}`}>
                      {labels[lecture.status]}
                    </span>
                  </div>
                  {lecture.demo && (
                    <div className="notice">{vi.home.demoNotice}</div>
                  )}
                  {lecture.error && (
                    <ProcessingError message={lecture.error} info={lecture.error_info}
                      busy={busy} onRetry={retryLecture} automatic={processingLecture} />
                  )}
                  {processingLecture && (
                    <div className="processing">
                      <LoaderCircle className="spin" />
                      {lecture.progress}
                    </div>
                  )}
                  {lecture.media_name && <audio controls src={mediaUrl} />}
                  <div className="section-heading">
                    <h3>{vi.home.transcript}</h3>
                    {lecture.status === "READY" && (
                      <button
                        className="primary"
                        disabled={busy || generatingQuiz || quizRetryRemaining > 0}
                        onClick={generateQuiz}
                      >
                        <Sparkles size={16} />
                        {generatingQuiz
                          ? vi.home.generating
                          : quiz?.status === "GENERATION_FAILED"
                            ? vi.home.retryQuiz
                            : vi.home.generateQuiz(quizQuestionCount)}
                      </button>
                    )}
                  </div>
                  {quiz?.error && <ProcessingError message={quiz.error} info={quiz.error_info} automatic={generatingQuiz} />}
                  {generatingQuiz && (
                    <div className="processing"><LoaderCircle className="spin" />
                      {quiz?.progress || vi.processingError.queued}
                    </div>
                  )}
                  <div className="lecture-transcript">
                    {lecture.segments.map((s) => (
                      <div key={s.id}>
                        <span>
                          {time(s.start)} — {time(s.end)}
                        </span>
                        <p>{s.text}</p>
                      </div>
                    ))}
                  </div>
                </section>
              ) : (
                <div className="content-grid">
                  <section className="panel">
                    <div className="section-heading">
                      <div>
                        <h2>
                          {view === "review"
                            ? vi.home.pendingTitle
                            : vi.home.lecturesTitle}
                        </h2>
                        <p>{vi.home.listDescription}</p>
                      </div>
                      <div className="button-row">
                        <button
                          className="text-link"
                          disabled={busy}
                          onClick={demo}
                        >
                          <Sparkles size={13} /> {vi.home.createDemo}
                        </button>
                        <span className="count">
                          {vi.home.lectureCount(visibleLectures.length)}
                        </span>
                      </div>
                    </div>
                    {!loaded ? (
                      <div className="empty">
                        <LoaderCircle className="spin" />
                        {vi.common.loading}
                      </div>
                    ) : visibleLectures.length === 0 ? (
                      <div className="empty">
                        <div className="empty-icon">
                          <FileAudio size={30} />
                        </div>
                        <h3>
                          {view === "review"
                            ? vi.home.noPending
                            : vi.home.emptyTitle}
                        </h3>
                        <p>
                          {vi.home.emptyDescription}
                          <br />
                          {vi.home.emptyDescriptionEnd}
                        </p>
                        <button disabled={busy} onClick={demo}>
                          <Sparkles size={16} /> {vi.home.exploreDemo}
                        </button>
                      </div>
                    ) : (
                      <div className="lecture-table">
                        <div className="table-header">
                          <span>{vi.home.lectureColumn}</span>
                          <span>{vi.home.statusColumn}</span>
                        </div>
                        {lectureRows.map(({ lecture: l, status }) => {
                          return (
                            <button
                              className="lecture-row"
                              key={l.id}
                              onClick={() => selectLecture(l.id)}
                            >
                              <div className="lecture-icon">
                                {l.source.includes("Meet") ? (
                                  <Video size={21} />
                                ) : (
                                  <FileAudio size={21} />
                                )}
                              </div>
                              <div className="lecture-info">
                                <strong>{l.title}</strong>
                                <small>
                                  {l.course} ·{" "}
                                  {l.demo
                                    ? vi.home.demoData
                                    : new Date(l.created_at).toLocaleDateString(
                                        "vi-VN",
                                      )}
                                </small>
                              </div>
                              <span className={`badge ${status.toLowerCase()}`}>
                                {labels[status]}
                              </span>
                              <ChevronRight size={17} />
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </section>
                  <aside className="right-column">
                    <section className="panel workflow">
                      <div className="eyebrow">{vi.home.workflowEyebrow}</div>
                      <h3>{vi.home.workflowTitle}</h3>
                      {[
                        {
                          n: "01",
                          title: vi.home.captureStep,
                          text: vi.home.captureStepDescription,
                        },
                        {
                          n: "02",
                          title: vi.home.generateStep,
                          text: vi.home.generateStepDescription,
                        },
                        {
                          n: "03",
                          title: vi.home.reviewStep,
                          text: vi.home.reviewStepDescription,
                        },
                      ].map((s) => (
                        <div className="workflow-step" key={s.n}>
                          <span>{s.n}</span>
                          <div>
                            <strong>{s.title}</strong>
                            <small>{s.text}</small>
                          </div>
                        </div>
                      ))}
                    </section>
                    <section className="provider-card">
                      <div className="section-heading">
                        <h3>
                          <Settings2 size={17} /> {vi.home.aiConnection}
                        </h3>
                        <span className="tiny-label">{vi.home.server}</span>
                      </div>
                      <div>
                        <span>{vi.home.groq}</span>
                        <span
                          className={
                            health?.groq_configured
                              ? "connected"
                              : "not-connected"
                          }
                        >
                          {health?.groq_configured
                            ? vi.home.configured
                            : vi.home.missingKey}
                        </span>
                      </div>
                      <div>
                        <span>{vi.home.gemini}</span>
                        <span
                          className={
                            health?.gemini_configured
                              ? "connected"
                              : "not-connected"
                          }
                        >
                          {health?.gemini_configured
                            ? vi.home.configured
                            : vi.home.missingKey}
                        </span>
                      </div>
                      <p>
                        {vi.home.keyHelp} <code>{vi.home.keyPath}</code>{" "}
                        {vi.home.keyHelpEnd}
                      </p>
                    </section>
                  </aside>
                </div>
              )}
            </>
          )}
          <footer>
            {vi.home.footerBrand} <span>{vi.home.footerDescription}</span>
            <span>{vi.home.footerVersion}</span>
          </footer>
        </main>
      </div>
      {modal && (
        <div className="modal-backdrop">
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="modal-title"
          >
            <div className="section-heading">
              <div>
                <div className="eyebrow">{vi.home.modalEyebrow}</div>
                <h2 id="modal-title">{vi.home.modalTitle}</h2>
              </div>
              <button
                className="icon-button"
                disabled={busy || captureActive}
                aria-label={vi.home.close}
                onClick={closeModal}
              >
                <X size={22} />
              </button>
            </div>
            <div className="tabs">
              <button
                className={inputMode === "upload" ? "active" : ""}
                disabled={captureActive || busy}
                onClick={() => setInputMode("upload")}
              >
                <Upload size={17} /> {vi.home.uploadTab}
              </button>
              <button
                className={inputMode === "meeting" ? "active" : ""}
                disabled={captureActive || busy}
                onClick={() => setInputMode("meeting")}
              >
                <Video size={17} /> {vi.home.meetingTab}
              </button>
            </div>
            <label className="field">
              {vi.home.lectureName}
              <input
                maxLength={200}
                value={title}
                disabled={busy || captureActive}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={vi.home.lecturePlaceholder}
              />
            </label>
            <label className="field">
              {vi.home.course}
              <input
                maxLength={200}
                value={course}
                disabled={busy || captureActive}
                onChange={(e) => setCourse(e.target.value)}
              />
            </label>
            {inputMode === "upload" ? (
              <>
                <label className="dropzone">
                  <Upload size={28} />
                  <strong>{file ? file.name : vi.home.chooseRecording}</strong>
                  <span>{vi.home.formats(uploadMaxMb)}</span>
                  <small>{vi.home.recordingHint}</small>
                  <input
                    type="file"
                    disabled={busy}
                    accept=".mp3,.mp4,.webm,.wav,.m4a"
                    onChange={(e) => setFile(e.target.files?.[0] || null)}
                  />
                </label>
                <button
                  className="primary full"
                  disabled={!file || busy}
                  onClick={uploadSelected}
                >
                  {busy ? (
                    <LoaderCircle className="spin" size={17} />
                  ) : (
                    <Sparkles size={17} />
                  )}{" "}
                  {busy ? vi.home.uploading : vi.home.uploadAndTranscribe}
                </button>
              </>
            ) : (
                <Capture
                  title={title}
                  course={course}
                  uploadMaxMb={uploadMaxMb}
                onActive={setCaptureActive}
                disabled={busy}
                onCapture={captureCompleted}
              />
            )}
            {recorded && !busy && (
                <button className="full" disabled={captureActive} onClick={retryRecording}>
                {vi.home.retryRecording}
              </button>
            )}
            {vm.uploadProgress && (
              <div role="status">
                <p>{vm.uploadProgress}</p>
                <button onClick={vm.pauseUpload}>{vi.upload.pause}</button>
              </div>
            )}
            <p className="modal-footnote">{vi.upload.hint}</p>
            <SavedRecordingsView vm={vm.savedRecordings} disabled={busy || captureActive} />
            {error && <div className="error">{error}</div>}
            <p className="modal-footnote">{vi.home.realRecordingNotice}</p>
          </section>
        </div>
      )}
    </div>
  );
}
function Check({ size = 16 }: { size?: number }) {
  return <CheckCircle2 size={size} />;
}
