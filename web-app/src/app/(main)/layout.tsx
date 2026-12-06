import type { Metadata } from 'next';
import Navbar from '@/components/layout/Navbar/Navbar';
import Footer from '@/components/layout/Footer/Footer';

export const metadata: Metadata = {
  title: 'Smile Interview — Phỏng Vấn Giả Lập Bằng AI',
  description:
    'Nền tảng luyện phỏng vấn thích nghi theo bằng chứng: đối chiếu CV–JD bằng SBERT & GNN, phỏng vấn Văn bản kèm Code Sandbox 6 ngôn ngữ hoặc Giọng nói với Avatar Simli, và ôn tập Kanban/Mind Map có kiểm chứng lại.',
  keywords: [
    'AI phỏng vấn',
    'phỏng vấn theo bằng chứng',
    'đối chiếu CV JD',
    'code sandbox',
    'mock interview',
    'lộ trình ôn tập',
  ],
};

/**
 * Layout for all main app routes (home, login, register, interview, etc.)
 * Includes the shared Navbar and Footer.
 */
export default function MainLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <>
      <Navbar />
      <main style={{ flex: 1 }}>
        {children}
      </main>
      <Footer />
    </>
  );
}
