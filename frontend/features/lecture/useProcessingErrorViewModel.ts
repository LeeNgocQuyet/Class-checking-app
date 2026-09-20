"use client";
import { useEffect, useState } from "react";
import type { ErrorInfo } from "@/models/types";

export function useProcessingErrorViewModel(info?: ErrorInfo | null) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return {
    remaining: Math.max(0, Math.ceil((info?.retry_at || 0) - now / 1000)),
    needsConfig: !!info && ["AI_NOT_CONFIGURED", "AI_AUTH_ERROR", "AI_REQUEST_REJECTED",
      "AI_BUDGET_TOO_SMALL", "AI_OUTPUT_TRUNCATED"].includes(info.code),
  };
}
