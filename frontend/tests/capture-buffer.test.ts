import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { useCaptureViewModel } from "@/features/lecture/useCaptureViewModel";
import { recordingStore, recoverRecording } from "@/models/recordings";
import { installRecordingBrowser } from "./recording-test-support";

class Recorder {
  static current: Recorder;
  static isTypeSupported() {
    return true;
  }
  state = "inactive";
  ondataavailable?: (event: { data: Blob }) => void;
  onstop?: () => void;
  onerror?: () => void;
  constructor() {
    Recorder.current = this;
  }
  start() {
    this.state = "recording";
  }
  emit(text: string) {
    this.ondataavailable?.({ data: new Blob([text]) });
  }
  stop() {
    if (this.state !== "recording") return;
    this.state = "inactive";
    this.emit("tail");
    this.onstop?.();
  }
}
const stopped = vi.fn();
beforeEach(() => {
  installRecordingBrowser();
  stopped.mockClear();
  const video = { stop: stopped, readyState: "live", onended: null };
  const audio = { stop: stopped };
  Object.assign(navigator, {
    mediaDevices: {
      getDisplayMedia: vi
        .fn()
        .mockResolvedValue({
          getAudioTracks: () => [audio],
          getVideoTracks: () => [video],
          getTracks: () => [audio, video],
        }),
      getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [audio] }),
    },
  });
  vi.stubGlobal("MediaRecorder", Recorder);
  vi.stubGlobal("MediaStream", class {});
  vi.stubGlobal(
    "AudioContext",
    class {
      resume = async () => {};
      close = async () => {};
      createMediaStreamDestination = () => ({ stream: {} });
      createMediaStreamSource = () => ({ connect: () => {} });
    },
  );
  vi.stubGlobal(
    "URL",
    class extends URL {
      static createObjectURL = vi.fn(() => "blob:recording");
      static revokeObjectURL = vi.fn();
    },
  );
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function setup() {
  const props = {
    onCapture: vi.fn(),
    onActive: vi.fn(),
    disabled: false,
    title: "Saved title",
    course: "Saved course",
  };
  return { ...renderHook(() => useCaptureViewModel(props)), ...props };
}

it("waits for the final storage transaction before submitting the real recording", async () => {
  const append = recordingStore.append.bind(recordingStore);
  let resume!: () => void;
  const barrier = new Promise<void>((resolve) => {
    resume = resolve;
  });
  vi.spyOn(recordingStore, "append").mockImplementationOnce(async (...args) => {
    await barrier;
    return append(...args);
  });
  const { result, onCapture, onActive } = setup();
  await act(() => result.current.start());
  act(() => {
    Recorder.current.emit("head");
    result.current.stop();
  });
  expect(result.current.saving).toBe(true);
  expect(onCapture).not.toHaveBeenCalled();
  await act(async () => {
    resume();
  });
  await waitFor(() => expect(onCapture).toHaveBeenCalledTimes(1));
  const [file, draft] = onCapture.mock.calls[0];
  expect(await file.text()).toBe("headtail");
  expect(draft).toMatchObject({
    title: "Saved title",
    course: "Saved course",
    state: "ready",
    bytes: 8,
    chunkCount: 2,
  });
  const saved = await recordingStore.read(draft.id);
  expect(await saved.file.text()).toBe(await file.text());
  expect(saved.file.name).toBe(file.name);
  expect(onActive).toHaveBeenLastCalledWith(false);
  expect(stopped).toHaveBeenCalled();
});

it("stops on quota failure, preserves a downloadable RAM fallback and never auto-uploads a partial draft", async () => {
  vi.spyOn(recordingStore, "append").mockRejectedValueOnce(
    new DOMException("full", "QuotaExceededError"),
  );
  const { result, onCapture, onActive } = setup();
  await act(() => result.current.start());
  act(() => Recorder.current.emit("audio"));
  await waitFor(() => expect(result.current.download).toBe("blob:recording"));
  expect(result.current.error).toContain("Không lưu được");
  expect(result.current.recording).toBe(false);
  expect(onCapture).not.toHaveBeenCalled();
  expect(onActive).toHaveBeenLastCalledWith(false);
  expect((await recordingStore.list())[0]).toMatchObject({
    state: "interrupted",
    bytes: 0,
    chunkCount: 0,
  });
  const blob = vi.mocked(URL.createObjectURL).mock.calls[0][0] as Blob;
  expect(await blob.text()).toBe("audiotail");
});

it("finishes local persistence after unmount without uploading and permits recovery in another view", async () => {
  const { result, unmount, onCapture } = setup();
  await act(() => result.current.start());
  act(() => Recorder.current.emit("saved"));
  await waitFor(() => expect(result.current.savedBytes).toBe(5));
  unmount();
  await waitFor(async () =>
    expect((await recordingStore.list())[0].state).toBe("interrupted"),
  );
  const draft = (await recordingStore.list())[0];
  const recovered = await recoverRecording(draft.id);
  expect(await recovered.file.text()).toBe("savedtail");
  expect(onCapture).not.toHaveBeenCalled();
});

it("reports denied persistent-storage permission without pretending data has permanent protection", async () => {
  vi.mocked(navigator.storage.persist).mockResolvedValue(false);
  const { result, unmount } = setup();
  await act(() => result.current.start());
  await waitFor(() =>
    expect(result.current.storageNotice).toContain("chưa cấp"),
  );
  unmount();
  await waitFor(async () =>
    expect((await recordingStore.list())[0].state).toBe("interrupted"),
  );
});

it("does not start recording if durable storage cannot be created", async () => {
  vi.spyOn(recordingStore, "create").mockRejectedValue(
    new Error("storage unavailable"),
  );
  const { result, onCapture, onActive } = setup();
  await act(() => result.current.start());
  expect(result.current.recording).toBe(false);
  expect(result.current.error).toBe("storage unavailable");
  expect(stopped).toHaveBeenCalled();
  expect(onCapture).not.toHaveBeenCalled();
  expect(onActive).toHaveBeenLastCalledWith(false);
});

it("marks pagehide as interrupted and waits for explicit recovery instead of auto-uploading", async () => {
  const { result, onCapture } = setup();
  await act(() => result.current.start());
  act(() => Recorder.current.emit("saved"));
  await waitFor(() => expect(result.current.savedBytes).toBe(5));
  act(() => window.dispatchEvent(new Event("pagehide")));
  await waitFor(() => expect(result.current.download).toBe("blob:recording"));
  expect((await recordingStore.list())[0].state).toBe("interrupted");
  expect(onCapture).not.toHaveBeenCalled();
});
