"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { vi } from "@/content/vi";
import { portalModel } from "@/models/api";
import type { Quiz } from "@/models/types";
export function usePortalViewModel(model = portalModel, enabled = true) {
  const [quizzes, setQuizzes] = useState<Quiz[]>([]);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const active = useRef(false);
  const request = useRef(0);
  const load = useCallback(async () => {
    const id = ++request.current;
    setBusy(true);
    try {
      const rows = await model.list();
      if (active.current && id === request.current) {
        setQuizzes(rows);
        setError("");
      }
    } catch {
      if (active.current && id === request.current)
        setError(vi.portal.unavailable);
    } finally {
      if (active.current && id === request.current) {
        setLoaded(true);
        setBusy(false);
      }
    }
  }, [model]);
  useEffect(() => {
    if (!enabled) return;
    active.current = true;
    void load();
    const timer = setInterval(load, 4000);
    return () => {
      active.current = false;
      request.current++;
      clearInterval(timer);
    };
  }, [load, enabled]);

  return { quizzes, error, loaded, busy, refresh: load };
}
export type PortalViewModel = ReturnType<typeof usePortalViewModel>;
