import type { Lecture, Quiz } from "@/models/types";
export type WorkspaceTab =
  | "dashboard"
  | "lectures"
  | "meeting_audio"
  | "review"
  | "published"
  | "recordings";
export type DetailSection = "transcript" | "quiz";
export type WorkspaceLocation = {
  view: WorkspaceTab;
  selected: string | null;
  section: DetailSection;
  search: string;
  status: string;
  sort: string;
  page: number;
  dateFrom: string;
  dateTo: string;
};
export const pageSize = 8;
export function readLocation(): WorkspaceLocation {
  const query = new URLSearchParams(window.location.search);
  const tab =
    query.get("view") ||
    (window.location.pathname === "/portal" ? "published" : "dashboard");
  return {
    view: [
      "dashboard",
      "lectures",
      "meeting_audio",
      "review",
      "published",
      "recordings",
    ].includes(tab)
      ? (tab as WorkspaceTab)
      : "dashboard",
    selected: query.get("lecture"),
    section: query.get("section") === "quiz" ? "quiz" : "transcript",
    search: query.get("search") || "",
    status: query.get("status") || "all",
    sort: query.get("sort") === "oldest" ? "oldest" : "newest",
    page: Number.isFinite(Number(query.get("page")))
      ? Math.max(1, Math.floor(Number(query.get("page"))) || 1)
      : 1,
    dateFrom: /^\d{4}-\d{2}-\d{2}$/.test(query.get("from") || "")
      ? query.get("from")!
      : "",
    dateTo: /^\d{4}-\d{2}-\d{2}$/.test(query.get("to") || "")
      ? query.get("to")!
      : "",
  };
}
export function locationUrl(value: WorkspaceLocation) {
  const query = new URLSearchParams({ view: value.view });
  if (value.selected) {
    query.set("lecture", value.selected);
    query.set("section", value.section);
  }
  if (value.search) query.set("search", value.search);
  if (value.status !== "all") query.set("status", value.status);
  if (value.sort === "oldest") query.set("sort", value.sort);
  if (value.page > 1) query.set("page", String(value.page));
  if (value.dateFrom) query.set("from", value.dateFrom);
  if (value.dateTo) query.set("to", value.dateTo);
  return `/?${query}`;
}
export function filterLectures(
  lectures: Lecture[],
  quizzes: Quiz[],
  location: WorkspaceLocation,
) {
  const search = location.search.toLocaleLowerCase("vi").trim();
  return lectures
    .filter((lecture) => {
      const quiz = quizzes.find((q) => q.lecture_id === lecture.id);
      if (
        location.view === "review" &&
        !["DRAFT", "UNDER_REVIEW", "APPROVED"].includes(quiz?.status || "")
      )
        return false;
      if (
        search &&
        !`${lecture.title} ${lecture.course}`
          .toLocaleLowerCase("vi")
          .includes(search)
      )
        return false;
      const date = lecture.created_at.slice(0, 10);
      if (
        (location.dateFrom && date < location.dateFrom) ||
        (location.dateTo && date > location.dateTo)
      )
        return false;
      return (
        location.status === "all" ||
        lecture.status === location.status ||
        quiz?.status === location.status
      );
    })
    .sort(
      (a, b) =>
        (location.sort === "oldest" ? 1 : -1) *
        a.created_at.localeCompare(b.created_at),
    );
}
