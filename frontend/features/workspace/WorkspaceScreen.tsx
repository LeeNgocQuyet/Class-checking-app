"use client";
import { WorkspaceView } from "./WorkspaceView";
import { useWorkspaceViewModel } from "./useWorkspaceViewModel";
import type { AuthUser } from "@/models/auth";
export default function WorkspaceScreen({ user }: { user: AuthUser }) {
  const vm = useWorkspaceViewModel();
  return <WorkspaceView vm={vm} user={user} />;
}
