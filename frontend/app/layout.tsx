import { vi } from "@/content/vi";
import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: vi.metadata.title,
  description: vi.metadata.description,
};
export default function Layout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="vi">
      <body>{children}</body>
    </html>
  );
}
