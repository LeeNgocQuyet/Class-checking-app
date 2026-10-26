"use client";
import { useState } from "react";
import { vi } from "@/content/vi";
import {
  Check,
  CheckCheck,
  Send,
  Save,
  Plus,
  Trash2,
  Quote,
  ExternalLink,
} from "lucide-react";
import { labels, time } from "@/lib/presentation";
import type { Question } from "@/models/types";
import type { ReviewViewModel } from "./useReviewViewModel";
export function ReviewView({ vm }: { vm: ReviewViewModel }) {
  const [collapsed, setCollapsed] = useState<Set<number>>(new Set());
  const step =
    { DRAFT: 0, UNDER_REVIEW: 1, APPROVED: 2, PUBLISHED: 3, CLOSED: 3 }[
      vm.quiz.status
    ] ?? 0;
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
    action,
  } = vm;
  return (
    <>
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
      <ol className="workflow-progress" aria-label={vi.home.review}>
        {vi.ui.progress.map((label, index) => (
          <li
            key={label}
            className={index <= step ? "complete" : ""}
            aria-current={index === step ? "step" : undefined}
          >
            <span>{index + 1}</span>
            {label}
          </li>
        ))}
      </ol>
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
              disabled={dirty || busy || vm.conflict}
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
                disabled={dirty || busy || vm.conflict}
                onClick={() => action("approve")}
              >
                <Check size={16} /> {vi.review.approve}
              </button>
            </>
          )}
          {quiz.status === "APPROVED" && (
            <button
              className="primary"
              disabled={
                dirty || busy || vm.conflict || quiz.sync_status === "SYNCING"
              }
              onClick={() => action("publish")}
            >
              <Send size={16} />{" "}
              {busy || quiz.sync_status === "SYNCING"
                ? vi.review.sending
                : vi.review.publish}
            </button>
          )}
          {quiz.status === "PUBLISHED" && (
            <>
              <a className="button" href="/?view=published">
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
      {vm.notice && (
        <div className="success-message" role="status">
          {vm.notice}
        </div>
      )}
      {vm.conflict && (
        <div className="notice" role="alert">
          <p>{vi.ui.conflict}</p>
          <div className="button-row">
            <button onClick={vm.downloadDraft}>{vi.ui.downloadDraft}</button>
            <button onClick={vm.useLatest}>{vi.ui.useLatest}</button>
          </div>
        </div>
      )}
      {quiz.status === "APPROVED" && (
        <p className="publish-hint">{vi.ui.publishHint}</p>
      )}
      {(quiz.status === "PUBLISHED" || quiz.status === "CLOSED") && (
        <p className="publish-hint">{vi.ui.closeHint}</p>
      )}
      {quiz.sync_status === "SYNCING" && (
        <div className="notice" role="status">
          {vi.processingError.publishing}
        </div>
      )}
      {(error || quiz.error) && (
        <div className="error" role="alert">
          {error || quiz.error}
        </div>
      )}
      <div className="question-navigation" aria-label={vi.ui.questionNav}>
        <div className="button-row">
          {questions.map((_, index) => (
            <a
              className="question-jump"
              href={`#question-${index}`}
              key={index}
              onClick={() =>
                setCollapsed((previous) => {
                  const next = new Set(previous);
                  next.delete(index);
                  return next;
                })
              }
            >
              {index + 1}
            </a>
          ))}
        </div>
        <div className="button-row">
          <button onClick={() => setCollapsed(new Set())}>
            {vi.ui.expandAll}
          </button>
          <button
            onClick={() =>
              setCollapsed(new Set(questions.map((_, index) => index)))
            }
          >
            {vi.ui.collapseAll}
          </button>
        </div>
      </div>
      <div className="review-grid">
        <div className="question-list">
          {questions.map((q, index) => (
            <article
              className={`question-card ${vm.submitted && Object.values(vm.questionErrors[index]).some(Boolean) ? "invalid-card" : ""}`}
              id={`question-${index}`}
              key={index}
            >
              <div className="question-head">
                <button
                  className="question-toggle"
                  aria-expanded={
                    !collapsed.has(index) ||
                    (vm.submitted &&
                      Object.values(vm.questionErrors[index]).some(Boolean))
                  }
                  aria-controls={`question-body-${index}`}
                  onClick={() =>
                    setCollapsed((previous) => {
                      const next = new Set(previous);
                      if (next.has(index)) next.delete(index);
                      else next.add(index);
                      return next;
                    })
                  }
                >
                  {vi.review.questionLabel(index + 1)}
                  <span>{collapsed.has(index) ? "+" : "−"}</span>
                </button>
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
              {collapsed.has(index) && (
                <p className="collapsed-question">
                  {q.text || vi.review.newQuestion}
                </p>
              )}
              <div
                id={`question-body-${index}`}
                hidden={
                  collapsed.has(index) &&
                  !(
                    vm.submitted &&
                    Object.values(vm.questionErrors[index]).some(Boolean)
                  )
                }
              >
                <textarea
                  className="question-title"
                  aria-label={vi.review.questionTextLabel(index + 1)}
                  value={q.text}
                  maxLength={2000}
                  aria-invalid={vm.submitted && !!vm.questionErrors[index].text}
                  aria-describedby={
                    vm.submitted && vm.questionErrors[index].text
                      ? `question-text-error-${index}`
                      : undefined
                  }
                  disabled={!editable || busy}
                  onChange={(e) => update(index, { text: e.target.value })}
                />
                {vm.submitted && vm.questionErrors[index].text && (
                  <p
                    className="field-error"
                    id={`question-text-error-${index}`}
                  >
                    {vm.questionErrors[index].text}
                  </p>
                )}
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
                        aria-invalid={
                          vm.submitted && !!vm.questionErrors[index].answer
                        }
                        aria-describedby={
                          vm.submitted && vm.questionErrors[index].answer
                            ? `answer-error-${index}`
                            : undefined
                        }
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
                        aria-invalid={
                          vm.submitted && !!vm.questionErrors[index].options
                        }
                        aria-describedby={
                          vm.submitted && vm.questionErrors[index].options
                            ? `options-error-${index}`
                            : undefined
                        }
                        disabled={!editable || busy}
                        onChange={(e) => updateOption(index, i, e.target.value)}
                      />
                      {q.correct_index === i && <Check size={16} />}
                    </label>
                  ))}
                </div>
                {vm.submitted && vm.questionErrors[index].options && (
                  <p className="field-error" id={`options-error-${index}`}>
                    {vm.questionErrors[index].options}
                  </p>
                )}
                {vm.submitted && vm.questionErrors[index].answer && (
                  <p className="field-error" id={`answer-error-${index}`}>
                    {vm.questionErrors[index].answer}
                  </p>
                )}
                <label className="field explanation">
                  {vi.review.explanation}
                  <textarea
                    value={q.explanation}
                    maxLength={4000}
                    aria-invalid={
                      vm.submitted && !!vm.questionErrors[index].explanation
                    }
                    aria-describedby={
                      vm.submitted && vm.questionErrors[index].explanation
                        ? `explanation-error-${index}`
                        : undefined
                    }
                    disabled={!editable || busy}
                    onChange={(e) =>
                      update(index, { explanation: e.target.value })
                    }
                  />
                </label>
                {vm.submitted && vm.questionErrors[index].explanation && (
                  <p className="field-error" id={`explanation-error-${index}`}>
                    {vm.questionErrors[index].explanation}
                  </p>
                )}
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
                {!q.source_ids.length && (
                  <p className="field-error">{vi.ui.newSourceHint}</p>
                )}
                {vm.submitted && vm.questionErrors[index].sources && (
                  <p className="field-error">
                    {vm.questionErrors[index].sources}
                  </p>
                )}
                {editable && (
                  <details className="source-picker">
                    <summary>{vi.review.changeSources}</summary>
                    {lecture.segments.map((s) => (
                      <label key={s.id}>
                        <input
                          type="checkbox"
                          disabled={busy}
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
              </div>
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
