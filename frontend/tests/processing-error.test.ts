import { createElement } from "react";
import { render, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import ProcessingError from "@/features/lecture/ProcessingError";

it("explains automatic retry and hides the manual retry button", () => {
  render(createElement(ProcessingError, { message: "Temporary failure", automatic: true, onRetry: vi.fn() }));
  expect(screen.getByRole("alert").textContent).toContain("sẽ tự động thử lại");
  expect(screen.queryByRole("button")).toBeNull();
});
