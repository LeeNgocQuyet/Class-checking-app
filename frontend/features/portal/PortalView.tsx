"use client";
import { useState } from "react";
import { vi } from "@/content/vi";
import { BookOpen, CheckCircle2, LoaderCircle, Search } from "lucide-react";
import type { PortalViewModel } from "./usePortalViewModel";
export function PortalView({
  vm,
  embedded = false,
}: {
  vm: PortalViewModel;
  embedded?: boolean;
}) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const rows = vm.quizzes.filter((q) =>
    `${q.title} ${q.course}`
      .toLocaleLowerCase("vi")
      .includes(search.trim().toLocaleLowerCase("vi")),
  );
  const pages = Math.max(1, Math.ceil(rows.length / 6));
  const currentPage = Math.min(page, pages);
  const visible = rows.slice((currentPage - 1) * 6, currentPage * 6);
  const content = (
    <>
      {!embedded && (
        <div className="page-heading">
          <h1>{vi.ui.published}</h1>
          <a href="/">{vi.common.workspace}</a>
        </div>
      )}
      <div className="channel-note">
        {vi.ui.channel}
        <p>{vi.portal.demoNotice}</p>
      </div>
      <div className="list-filters">
        <label className="search-field">
          <Search size={18} />
          <input
            aria-label={vi.ui.search}
            placeholder={vi.ui.search}
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
          />
        </label>
        <button disabled={vm.busy} onClick={() => void vm.refresh()}>
          {vm.busy ? vi.ui.updating : vi.ui.retry}
        </button>
      </div>
      {vm.error && (
        <div className="error" role="alert">
          {vm.error}
        </div>
      )}
      {!vm.loaded ? (
        <div className="panel empty" role="status">
          <LoaderCircle className="spin" />
          {vi.common.loading}
        </div>
      ) : vm.error && !vm.quizzes.length ? (
        <div className="panel empty">
          <h2>{vi.ui.unavailable}</h2>
          <p>{vi.ui.unavailableHint}</p>
        </div>
      ) : !rows.length ? (
        <div className="panel empty">
          <BookOpen size={32} />
          <h2>{search ? vi.ui.noResults : vi.portal.emptyTitle}</h2>
          <p>{search ? vi.ui.noResultsHint : vi.portal.emptyDescription}</p>
          {search && (
            <button onClick={() => setSearch("")}>{vi.ui.clearFilters}</button>
          )}
        </div>
      ) : (
        <div className="portal-grid">
          {visible.map((q) => (
            <article className="panel portal-card" key={q.id}>
              <span className="badge published">
                <CheckCircle2 size={14} />
                {vi.portal.received}
              </span>
              <h2>{q.title}</h2>
              <p>
                {q.course} ·{" "}
                {vi.portal.quizSummary(q.questions.length, q.revision)}
              </p>
              {q.demo && <div className="notice">{vi.portal.demoContent}</div>}
              <div className="portal-questions">
                {q.questions.map((question, i) => (
                  <details key={i}>
                    <summary>
                      {i + 1}. {question.text}
                    </summary>
                    <ol type="A">
                      {question.options.map((option, j) => (
                        <li
                          key={j}
                          className={
                            question.correct_index === j ? "answer" : ""
                          }
                        >
                          {option}
                          {question.correct_index === j &&
                            vi.portal.correctMark}
                        </li>
                      ))}
                    </ol>
                    <p>{question.explanation}</p>
                  </details>
                ))}
              </div>
              <details className="technical-details">
                <summary>{vi.ui.technicalDetails}</summary>
                <small>
                  {vi.portal.idLabel} {q.id}
                </small>
              </details>
            </article>
          ))}
        </div>
      )}
      {pages > 1 && (
        <div className="pagination">
          <button
            disabled={currentPage === 1}
            onClick={() => setPage(currentPage - 1)}
          >
            {vi.ui.previous}
          </button>
          <span>{vi.ui.page(currentPage, pages)}</span>
          <button
            disabled={currentPage === pages}
            onClick={() => setPage(currentPage + 1)}
          >
            {vi.ui.next}
          </button>
        </div>
      )}
    </>
  );
  return embedded ? (
    <section>{content}</section>
  ) : (
    <main className="portal-shell">{content}</main>
  );
}
