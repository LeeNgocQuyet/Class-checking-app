import { afterEach, beforeEach } from "vitest";
import { cleanup } from "@testing-library/react";
import { setRecordingIdentity } from "@/models/recordings";
beforeEach(() => {
  window.history.replaceState({}, "", "/");
  setRecordingIdentity({ id: "test-user", role: "user" });
});
afterEach(() => {
  cleanup();
  setRecordingIdentity(null);
});
