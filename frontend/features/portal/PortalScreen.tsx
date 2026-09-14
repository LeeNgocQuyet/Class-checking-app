"use client";
import { PortalView } from "./PortalView";
import { usePortalViewModel } from "./usePortalViewModel";
export default function PortalScreen() {
  const vm = usePortalViewModel();
  return <PortalView vm={vm} />;
}
