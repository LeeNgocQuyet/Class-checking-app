"use client";
import { vi } from "@/content/vi";
import {
  Check,
  CheckCheck,
  Send,
  Save,
  Plus,
  Trash2,
  Quote,
  ArrowLeft,
  ExternalLink,
} from "lucide-react";
import { labels, time } from "@/lib/presentation";
import type { Question } from "@/models/types";
import type { ReviewViewModel } from "./useReviewViewModel";
export function ReviewView({ vm }: { vm: ReviewViewModel }) {
  const {
    quiz,
    lecture,
    questions,
    dirty,
    busy,
    error,
    source,
    player,
    editable,
    segment,
    mediaUrl,
    canAddQuestion,
    update,
    removeQuestion,
    addQuestion,
    updateOption,
    toggleSource,
    selectSource,
    back,
    action,
  } = vm;
  return (
    <>
      <button className="text-link" onClick={back}>
        <ArrowLeft size={16} /> {vi.review.backToLectures}
      </button>
      <div className="page-heading">
        <div>
          <div className="eyebrow">{vi.review.eyebrow}</div>
          <h1>{quiz.title}</h1>
          <p>
            {quiz.course} <span className="dot">·</span>{" "}
            {vi.review.revision(quiz.revision)} <span className="dot">·</span>{" "}
            {vi.review.questionCount(questions.length)}
          </p>
        </div>
        <span className={`badge ${quiz.status.toLowerCase()}`}>
          {labels[quiz.status] || quiz.status}
        </span>
      </div>
      {quiz.demo && <div className="notice">{vi.review.demoNotice}</div>}
      <div className="review-toolbar">
        <span>
          <CheckCheck size={18} /> {vi.review.teacherDecision}
        </span>
        <div className="button-row">
          {editable && (
            <button onClick={() => action("save")} disabled={!dirty || busy}>
              <Save size={16} /> {vi.review.save}
            </button>
          )}
          {quiz.status === "DRAFT" && (
            <button
              className="primary"
              disabled={dirty || busy}
              onClick={() => action("review")}
            >
              {vi.review.startReview}
            </button>
          )}
          {quiz.status === "UNDER_REVIEW" && (
            <>
              <button disabled={dirty || busy} onClick={() => action("reject")}>
                {vi.review.reject}
              </button>
              <button
                className="primary"
                disabled={dirty || busy}
                onClick={() => action("approve")}
              >
                <Check size={16} /> {vi.review.approve}
              </button>
            </>
          )}
          {quiz.status === "APPROVED" && (
            <button
              className="primary"
              disabled={dirty || busy || quiz.sync_status === "SYNCING"}
              onClick={() => action("publish")}
            >
              <Send size={16} /> {busy || quiz.sync_status === "SYNCING" ? vi.review.sending : vi.review.publish}
            </button>
          )}
          {quiz.status === "PUBLISHED" && (
            <>
              <a className="button" href="/portal" target="_blank">
                {vi.review.portal} <ExternalLink size={15} />
              </a>
              <button disabled={busy} onClick={() => action("close")}>
                {vi.review.close}
              </button>
            </>
          )}
        </div>
      </div>
      {dirty && <div className="notice">{vi.review.unsavedChanges}</div>}
      {quiz.sync_status === "SYNCING" && (
        <div className="notice" role="status">{vi.processingError.publishing}</div>
      )}
      {(error || quiz.error) && (
        <div className="error" role="alert">
          {error || quiz.error}
        </div>
      )}
      <div className="review-grid">
        <div className="question-list">
          {questions.map((q, index) => (
            <article className="question-card" key={index}>
              <div className="question-head">
                <span className="eyebrow">
                  {vi.review.questionLabel(index + 1)}
                </span>
                <div className="button-row">
                  <select
                    aria-label={vi.review.difficultyLabel(index + 1)}
                    disabled={!editable || busy}
                    value={q.difficulty}
                    onChange={(e) =>
                      update(index, {
                        difficulty: e.target.value as Question["difficulty"],
                      })
                    }
                  >
                    <option value="easy">{vi.review.easy}</option>
                    <option value="medium">{vi.review.medium}</option>
                    <option value="hard">{vi.review.hard}</option>
                  </select>
                  {editable && (
                    <button
                      className="icon-button"
                      aria-label={vi.review.deleteLabel(index + 1)}
                      disabled={busy || questions.length <= 1}
                      onClick={() => removeQuestion(index)}
                    >
                      <Trash2 size={16} />
                    </button>
                  )}
                </div>
              </div>
              <textarea
                className="question-title"
                aria-label={vi.review.questionTextLabel(index + 1)}
                value={q.text}
                disabled={!editable || busy}
                onChange={(e) => update(index, { text: e.target.value })}
              />
              <div className="options">
                {q.options.map((option, i) => (
                  <label
                    className={`option ${q.correct_index === i ? "correct" : ""}`}
                    key={i}
                  >
                    <input
                      type="radio"
                      name={`correct-${index}`}
                      aria-label={vi.review.correctAnswerLabel(
                        String.fromCharCode(65 + i),
                        index + 1,
                      )}
                      checked={q.correct_index === i}
                      disabled={!editable || busy}
                      onChange={() => update(index, { correct_index: i })}
                    />
                    <span>{String.fromCharCode(65 + i)}</span>
                    <input
                      aria-label={vi.review.optionLabel(
                        String.fromCharCode(65 + i),
                        index + 1,
                      )}
                      value={option}
                      disabled={!editable || busy}
                      onChange={(e) => updateOption(index, i, e.target.value)}
                    />
                    {q.correct_index === i && <Check size={16} />}
                  </label>
                ))}
              </div>
              <label className="field explanation">
                {vi.review.explanation}
                <textarea
                  value={q.explanation}
                  disabled={!editable || busy}
                  onChange={(e) =>
                    update(index, { explanation: e.target.value })
                  }
                />
              </label>
              <div className="sources">
                <Quote size={14} />
                <span>{vi.review.sources}</span>
                {q.source_ids.map((id) => {
                  const s = lecture.segments.find((s) => s.id === id);
                  return (
                    <button key={id} onClick={() => selectSource(id, true)}>
                      {s ? `${time(s.start)} – ${time(s.end)}` : id}
                    </button>
                  );
                })}
              </div>
              {editable && (
                <details className="source-picker">
                  <summary>{vi.review.changeSources}</summary>
                  {lecture.segments.map((s) => (
                    <label key={s.id}>
                      <input
                        type="checkbox"
                        checked={q.source_ids.includes(s.id)}
                        onChange={(e) =>
                          toggleSource(index, s.id, e.target.checked)
                        }
                      />
                      {time(s.start)} · {s.text}
                    </label>
                  ))}
                </details>
              )}
            </article>
          ))}
          {editable && (
            <button
              className="add-question"
              disabled={!canAddQuestion}
              onClick={addQuestion}
            >
              <Plus size={18} /> {vi.review.addQuestion}
            </button>
          )}
        </div>
        <aside className="source-panel">
          <div className="eyebrow">{vi.review.sourceEyebrow}</div>
          <h3>{vi.review.transcript}</h3>
          <p>{vi.review.sourceHint}</p>
          {lecture.media_name && <audio controls src={mediaUrl} ref={player} />}
          {segment && (
            <div className="source-focus">
              <Quote size={20} />
              <p>{segment.text}</p>
              <small>
                {time(segment.start)} – {time(segment.end)}
              </small>
            </div>
          )}
          <div className="transcript-list">
            {lecture.segments.map((s) => (
              <button
                className={source === s.id ? "active" : ""}
                key={s.id}
                onClick={() => selectSource(s.id)}
              >
                <span>{time(s.start)}</span>
                <p>{s.text}</p>
              </button>
            ))}
          </div>
        </aside>
      </div>
    </>
  );
}
