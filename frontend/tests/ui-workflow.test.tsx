import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { useWorkspaceViewModel } from "@/features/workspace/useWorkspaceViewModel";
import { useReviewViewModel } from "@/features/quiz/useReviewViewModel";
import { PortalView } from "@/features/portal/PortalView";
import { WorkspaceView } from "@/features/workspace/WorkspaceView";
import { allowNavigation } from "@/lib/navigation";
import { filterLectures, readLocation } from "@/lib/workspace";
import { vi as text } from "@/content/vi";
import type { Lecture, Quiz } from "@/models/types";

const lecture: Lecture = {
  id: "one",
  title: "Giao thức HTTP",
  course: "Lập trình web",
  source: "upload",
  demo: false,
  status: "READY",
  progress: "",
  created_at: "2026-10-10T10:00:00Z",
  segments: [
    {
      id: "s1",
      start: 0,
      end: 10,
      text: "HTTP là giao thức trao đổi thông tin.",
    },
  ],
};
const quiz: Quiz = {
  id: "q1",
  lecture_id: "one",
  title: lecture.title,
  course: lecture.course,
  demo: false,
  status: "DRAFT",
  revision: 1,
  sync_status: "NOT_SYNCED",
  created_at: lecture.created_at,
  questions: [
    {
      text: "HTTP là gì?",
      options: ["Giao thức", "Bộ nhớ", "Ổ cứng", "Thiết bị"],
      correct_index: 0,
      explanation: "HTTP là một giao thức.",
      difficulty: "easy",
      source_ids: ["s1"],
    },
  ],
};
function models() {
  return {
    lectures: {
      list: vi.fn().mockResolvedValue([lecture]),
      health: vi
        .fn()
        .mockResolvedValue({ upload_max_mb: 250, quiz_question_count: 5 }),
      upload: vi.fn().mockResolvedValue(lecture),
      createDemo: vi.fn(),
      retry: vi.fn(),
      generateQuiz: vi.fn(),
    },
    quizzes: {
      list: vi.fn().mockResolvedValue([quiz]),
      save: vi.fn(),
      transition: vi.fn(),
    },
  };
}
function review() {
  const model = {
    list: vi.fn(),
    save: vi.fn().mockResolvedValue(quiz),
    transition: vi.fn(),
  };
  const onRefresh = vi.fn().mockResolvedValue(undefined);
  const hook = renderHook(
    ({ value }) =>
      useReviewViewModel(
        { quiz: value, lecture, onBack: vi.fn(), onRefresh },
        model,
      ),
    { initialProps: { value: quiz } },
  );
  return { ...hook, model };
}
afterEach(() => vi.restoreAllMocks());

it("restores a selected question editor and filters from its URL after remount", async () => {
  const data = models();
  const first = renderHook(() => useWorkspaceViewModel(data));
  await waitFor(() => expect(first.result.current.loaded).toBe(true));
  act(() => first.result.current.navigate("review"));
  act(() => first.result.current.setSearch("HTTP"));
  act(() => first.result.current.selectLecture("one"));
  expect(window.location.search).toContain("lecture=one");
  first.unmount();
  const second = renderHook(() => useWorkspaceViewModel(data));
  await waitFor(() => expect(second.result.current.loaded).toBe(true));
  expect(second.result.current.view).toBe("review");
  expect(second.result.current.selected).toBe("one");
  expect(second.result.current.location.section).toBe("quiz");
  expect(second.result.current.location.search).toBe("HTTP");
});

it("blocks sidebar navigation and browser unload when the user keeps an unsaved draft", async () => {
  const workspace = renderHook(() => useWorkspaceViewModel(models()));
  await waitFor(() => expect(workspace.result.current.loaded).toBe(true));
  const editor = review();
  act(() => editor.result.current.update(0, { text: "Nội dung chưa lưu" }));
  vi.spyOn(window, "confirm").mockReturnValue(false);
  act(() => workspace.result.current.navigate("published"));
  expect(workspace.result.current.view).toBe("dashboard");
  const unload = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(unload);
  expect(unload.defaultPrevented).toBe(true);
  expect(allowNavigation()).toBe(false);
  expect(editor.result.current.questions[0].text).toBe("Nội dung chưa lưu");
});

it("retains a local draft on a newer server revision and prevents saving over it", async () => {
  const editor = review();
  act(() => editor.result.current.update(0, { text: "Bản nháp riêng" }));
  editor.rerender({
    value: {
      ...quiz,
      revision: 2,
      questions: [{ ...quiz.questions[0], text: "Phiên bản từ người khác" }],
    },
  });
  expect(editor.result.current.conflict).toBe(true);
  expect(editor.result.current.questions[0].text).toBe("Bản nháp riêng");
  await act(() => editor.result.current.action("save"));
  expect(editor.model.save).not.toHaveBeenCalled();
  vi.spyOn(window, "confirm").mockReturnValue(true);
  act(() => editor.result.current.useLatest());
  expect(editor.result.current.questions[0].text).toBe(
    "Phiên bản từ người khác",
  );
  expect(editor.result.current.dirty).toBe(false);
});

it("requires an explicit answer, source and complete content for a newly added question", async () => {
  const editor = review();
  act(() => editor.result.current.addQuestion());
  await act(() => editor.result.current.action("save"));
  expect(editor.model.save).not.toHaveBeenCalled();
  expect(editor.result.current.questionErrors[1].answer).not.toBe("");
  expect(editor.result.current.questionErrors[1].sources).not.toBe("");
  act(() =>
    editor.result.current.update(1, {
      text: "Một câu hỏi hợp lệ?",
      options: ["Một", "Hai", "Ba", "Bốn"],
      explanation: "Giải thích câu trả lời.",
      correct_index: 1,
      source_ids: ["s1"],
    }),
  );
  await act(() => editor.result.current.action("save"));
  expect(editor.model.save).toHaveBeenCalledOnce();
});

it("keeps existing content through a failed refresh and clears the stale warning after recovery", async () => {
  const data = models();
  const workspace = renderHook(() => useWorkspaceViewModel(data));
  await waitFor(() => expect(workspace.result.current.loaded).toBe(true));
  data.lectures.list.mockRejectedValueOnce(new Error("offline"));
  await act(async () => {
    await workspace.result.current.refresh().catch(() => {});
  });
  expect(workspace.result.current.connectionError).toBe(true);
  expect(workspace.result.current.lectures).toHaveLength(1);
  await act(() => workspace.result.current.refresh());
  expect(workspace.result.current.connectionError).toBe(false);
});

it("does not describe a failed portal request as an empty published library", () => {
  render(
    <PortalView
      embedded
      vm={{
        quizzes: [],
        loaded: true,
        error: "offline",
        busy: false,
        refresh: vi.fn(),
      }}
    />,
  );
  expect(screen.queryByText(text.portal.emptyTitle)).toBeNull();
  expect(screen.getByText(text.ui.unavailable)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: text.ui.retry }));
});

it("combines search, publication status and date range without mutating source data", () => {
  window.history.replaceState(
    {},
    "",
    "/?view=review&search=web&status=APPROVED&from=2026-10-01&to=2026-10-31",
  );
  const old = { ...lecture, id: "old", created_at: "2026-09-01T00:00:00Z" };
  const rows = [old, lecture];
  expect(
    filterLectures(rows, [{ ...quiz, status: "APPROVED" }], readLocation()).map(
      (row) => row.id,
    ),
  ).toEqual(["one"]);
  expect(rows[0].id).toBe("old");
});

it("restores the history position when Back would discard an unsaved editor", async () => {
  const workspace = renderHook(() => useWorkspaceViewModel(models()));
  await waitFor(() => expect(workspace.result.current.loaded).toBe(true));
  act(() => workspace.result.current.selectLecture("one"));
  const editor = review();
  act(() => editor.result.current.update(0, { text: "Nội dung cần giữ" }));
  vi.spyOn(window, "confirm").mockReturnValue(false);
  const go = vi.spyOn(window.history, "go").mockImplementation(() => {});
  window.history.replaceState({ lfIndex: 0 }, "", "/?view=dashboard");
  act(() =>
    window.dispatchEvent(
      new PopStateEvent("popstate", { state: { lfIndex: 0 } }),
    ),
  );
  expect(workspace.result.current.selected).toBe("one");
  expect(go).toHaveBeenCalledWith(1);
  expect(editor.result.current.dirty).toBe(true);
});

it("opens a real lecture from the workspace and switches between transcript and questions", async () => {
  const data = models();
  function Workspace() {
    const vm = useWorkspaceViewModel(data);
    return (
      <WorkspaceView
        vm={vm}
        user={{ id: "test-user", email: "teacher@example.test", role: "user" }}
      />
    );
  }
  render(<Workspace />);
  fireEvent.click(
    await screen.findByRole("button", { name: /Giao thức HTTP/ }),
  );
  expect(
    screen
      .getByRole("tab", { name: text.ui.transcript })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(screen.getByText(lecture.segments[0].text)).toBeTruthy();
  fireEvent.click(screen.getByRole("tab", { name: /Bộ câu hỏi/ }));
  expect(
    await screen.findByLabelText(text.review.questionTextLabel(1)),
  ).toBeTruthy();
  expect(window.location.search).toContain("section=quiz");
  expect(screen.queryByText("Không gian demo")).toBeNull();
  expect(screen.getByRole("button", { name: text.ui.logout })).toBeTruthy();
});
