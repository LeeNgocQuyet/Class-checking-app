import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'LectureFlow · Không gian giảng dạy', description: 'Từ nội dung bài giảng đến câu hỏi đánh giá có nguồn.' };
export default function Layout({children}: Readonly<{children: React.ReactNode}>) {
  return <html lang="vi"><body>{children}</body></html>;
}
