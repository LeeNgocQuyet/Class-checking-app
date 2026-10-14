import { AuthGate } from "@/features/auth/AuthGate";
export default function PortalPage() {
  return <AuthGate page="portal" />;
}
