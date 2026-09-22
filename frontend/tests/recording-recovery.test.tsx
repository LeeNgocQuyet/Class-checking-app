import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { useWorkspaceViewModel } from "@/features/workspace/useWorkspaceViewModel";
import { useSavedRecordingsViewModel } from "@/features/lecture/useSavedRecordingsViewModel";
import { SavedRecordingsView } from "@/features/lecture/SavedRecordingsView";
import { acquireRecordingLock, recordingStore } from "@/models/recordings";
import { installRecordingBrowser } from "./recording-test-support";

beforeEach(() => installRecordingBrowser());
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
async function saved() {
  await recordingStore.create({
    id: "saved",
    title: "Original title",
    course: "Original course",
    filename: "meet-stable.webm",
    mime: "audio/webm",
  });
  await recordingStore.append("saved", 0, new Blob(["actual audio bytes"]));
  return recordingStore.finish("saved", "ready");
}

function models() {
  return {
    lectures: {
      list: vi.fn().mockResolvedValue([]),
      health: vi.fn().mockResolvedValue({ upload_max_mb: 250 }),
      upload: vi.fn().mockResolvedValue({ id: "server-lecture" }),
      createDemo: vi.fn(),
      retry: vi.fn(),
      generateQuiz: vi.fn(),
    },
    quizzes: {
      list: vi.fn().mockResolvedValue([]),
      save: vi.fn(),
      transition: vi.fn(),
    },
  };
}

it("recovers after remount with original metadata, keeps data on failure and marks success without deleting", async () => {
  const draft = await saved();
  const data = models();
  data.lectures.upload.mockRejectedValueOnce(new Error("offline"));
  const first = renderHook(() => useWorkspaceViewModel(data));
  await waitFor(() =>
    expect(first.result.current.savedRecordings.drafts).toHaveLength(1),
  );
  act(() => {
    first.result.current.setTitle("Different form title");
    first.result.current.setCourse("Different course");
  });
  await act(() => first.result.current.savedRecordings.restore(draft));
  expect(first.result.current.error).toBe("offline");
  expect((await recordingStore.list())[0].uploadedLectureId).toBeUndefined();
  first.unmount();
  const next = renderHook(() => useWorkspaceViewModel(data));
  await waitFor(() =>
    expect(next.result.current.savedRecordings.drafts).toHaveLength(1),
  );
  await act(() => next.result.current.savedRecordings.restore(draft));
  const sent = data.lectures.upload.mock.calls[1][0];
  expect(sent).toMatchObject({
    title: "Original title",
    course: "Original course",
    source: "meeting",
  });
  expect(sent.media.name).toBe("meet-stable.webm");
  expect(await sent.media.text()).toBe("actual audio bytes");
  expect((await recordingStore.list())[0].uploadedLectureId).toBe(
    "server-lecture",
  );
  expect(await (await recordingStore.read("saved")).file.text()).toBe(
    "actual audio bytes",
  );
  expect(next.result.current.selected).toBe("server-lecture");
});

it("requires the explicit second delete action and preserves data if another tab owns the recording", async () => {
  await saved();
  function Screen() {
    const vm = useSavedRecordingsViewModel(async () => {});
    return <SavedRecordingsView vm={vm} disabled={false} />;
  }
  render(<Screen />);
  await screen.findByText("Original title");
  fireEvent.click(screen.getByText("Xóa bản cục bộ"));
  expect(await recordingStore.list()).toHaveLength(1);
  const release = await acquireRecordingLock("saved");
  fireEvent.click(screen.getByText("Xác nhận xóa bản cục bộ"));
  await screen.findByRole("alert");
  expect(await recordingStore.list()).toHaveLength(1);
  release();
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
  fireEvent.click(screen.getByText("Xác nhận xóa bản cục bộ"));
  await waitFor(async () =>
    expect(await recordingStore.list()).toHaveLength(0),
  );
});
