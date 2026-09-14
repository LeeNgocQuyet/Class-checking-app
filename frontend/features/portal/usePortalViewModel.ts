"use client";
import { useEffect, useState } from "react";
import { vi } from "@/content/vi";
import { portalModel } from "@/models/api";
import type { Quiz } from "@/models/types";
export function usePortalViewModel(model = portalModel) {
  const [quizzes, setQuizzes] = useState<Quiz[]>([]);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    let active = true;
    const load = () =>
      model
        .list()
        .then((q) => {
          if (!active) return;
          setQuizzes(q);
          setError("");
          setLoaded(true);
        })
        .catch(() => {
          if (!active) return;
          setError(vi.portal.unavailable);
          setLoaded(true);
        });
    void load();
    const timer = setInterval(load, 4000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [model]);

  return { quizzes, error, loaded };
}
export type PortalViewModel = ReturnType<typeof usePortalViewModel>;
