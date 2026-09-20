import { afterEach, it, expect, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useCaptureViewModel } from "@/features/lecture/useCaptureViewModel";

afterEach(() => vi.restoreAllMocks());
function setup() {
  const props = { onCapture: vi.fn(), onActive: vi.fn(), disabled: false };
  return { ...renderHook(() => useCaptureViewModel(props)), ...props };
}
it("reports denied capture permission and unlocks the parent screen", async () => {
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: {
      getDisplayMedia: vi
        .fn()
        .mockRejectedValue(new Error("Permission denied")),
    },
  });
  const { result, onActive, onCapture } = setup();
  await act(() => result.current.start());
  expect(result.current.error).toBe("Permission denied");
  expect(result.current.preparing).toBe(false);
  expect(result.current.recording).toBe(false);
  expect(onActive.mock.calls).toEqual([[true], [false]]);
  expect(onCapture).not.toHaveBeenCalled();
});
it("releases the selected stream if tab audio is missing", async () => {
  const stop = vi.fn();
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: {
      getDisplayMedia: vi
        .fn()
        .mockResolvedValue({
          getAudioTracks: () => [],
          getTracks: () => [{ stop }],
        }),
    },
  });
  const { result, onCapture } = setup();
  await act(() => result.current.start());
  expect(stop).toHaveBeenCalledOnce();
  expect(result.current.error).not.toBe("");
  expect(result.current.preparing).toBe(false);
  expect(onCapture).not.toHaveBeenCalled();
});
