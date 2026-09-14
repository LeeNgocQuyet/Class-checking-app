"use client";
import { WorkspaceView } from "./WorkspaceView";
import { useWorkspaceViewModel } from "./useWorkspaceViewModel";
export default function WorkspaceScreen() {
  const vm = useWorkspaceViewModel();
  return <WorkspaceView vm={vm} />;
}
