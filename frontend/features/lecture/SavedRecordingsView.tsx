"use client";
import { vi } from "@/content/vi";
import type { SavedRecordingsViewModel } from "./useSavedRecordingsViewModel";

export function SavedRecordingsView({
  vm,
  disabled,
}: {
  vm: SavedRecordingsViewModel;
  disabled: boolean;
}) {
  const locked = disabled || vm.busy;
  return (
    <section
      className="capture-box saved-recordings"
      aria-label={vi.recordings.title}
    >
      <h3>{vi.recordings.title}</h3>
      <p>{vi.recordings.notice}</p>
      <button disabled={locked} onClick={() => void vm.refresh()}>
        {vi.recordings.refresh}
      </button>
      {!vm.drafts.length && <p>{vi.recordings.empty}</p>}
      {vm.drafts.map((draft) => (
        <article key={draft.id}>
          <h4>{draft.title}</h4>
          <p>
            {draft.course} · {new Date(draft.createdAt).toLocaleString("vi-VN")}{" "}
            · {(draft.bytes / 1024 / 1024).toFixed(1)} MB
          </p>
          <p>
            {draft.uploadedLectureId
              ? vi.recordings.uploaded
              : draft.state === "ready"
                ? vi.recordings.ready
                : draft.state === "recording"
                  ? vi.recordings.pending
                  : vi.recordings.interrupted}
          </p>
          <div className="button-row">
            <button
              disabled={locked || !draft.bytes}
              onClick={() => void vm.restore(draft)}
            >
              {draft.state === "ready"
                ? vi.recordings.restore
                : vi.recordings.partialRestore}
            </button>
            <button
              disabled={locked || !draft.bytes}
              onClick={() => void vm.prepareDownload(draft)}
            >
              {vi.recordings.download}
            </button>
            {vm.deleteId === draft.id ? (
              <>
                <button
                  className="danger"
                  disabled={locked}
                  onClick={() => void vm.remove(draft)}
                >
                  {vi.recordings.confirmRemove}
                </button>
                <button disabled={locked} onClick={() => vm.setDeleteId(null)}>
                  {vi.recordings.cancel}
                </button>
              </>
            ) : (
              <button
                disabled={locked}
                onClick={() => vm.setDeleteId(draft.id)}
              >
                {vi.recordings.remove}
              </button>
            )}
          </div>
        </article>
      ))}
      {vm.download && (
        <a
          className="text-link"
          href={vm.download.url}
          download={vm.download.filename}
        >
          {vi.recordings.downloadReady}
        </a>
      )}
      {vm.error && (
        <div className="error" role="alert">
          {vm.error}
        </div>
      )}
    </section>
  );
}
