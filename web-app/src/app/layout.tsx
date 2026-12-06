import type { Metadata } from 'next';
import localFont from 'next/font/local';
import { JetBrains_Mono } from 'next/font/google';
import { ThemeProvider } from 'next-themes';
import '../globals.css';
import 'katex/dist/katex.min.css';
import { cn } from "@/lib/utils";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Toaster } from "@/components/ui/sonner";
import AuthSessionMonitor from '@/components/auth/AuthSessionMonitor';

const atlassianSans = localFont({
  src: './fonts/Atlassian-Sans.ttf',
  variable: '--font-atlassian-sans',
  weight: '100 900',
  display: 'swap',
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ['latin', 'vietnamese'],
  variable: '--font-jetbrains-mono',
  weight: ['400', '500', '600'],
  display: 'swap',
});

export const metadata: Metadata = {
  title: {
    template: '%s — Smile Interview',
    default: 'Smile Interview — Phỏng Vấn Giả Lập Bằng AI',
  },
  description:
    'Nền tảng luyện phỏng vấn thích nghi theo bằng chứng: đối chiếu CV–JD bằng SBERT & GNN, phỏng vấn Văn bản kèm Code Sandbox 6 ngôn ngữ hoặc Giọng nói với Avatar Simli, và ôn tập Kanban/Mind Map có kiểm chứng lại.',
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi" suppressHydrationWarning className={cn("font-sans", atlassianSans.variable, jetbrainsMono.variable)}>
      <body className="flex min-h-screen flex-col font-sans bg-background">
        <ThemeProvider
          attribute="class"
          defaultTheme="light"
          storageKey="smile-interview-theme"
          enableSystem
          enableColorScheme={false}
          disableTransitionOnChange
        >
          <TooltipProvider>
            <AuthSessionMonitor />
            {children}
            <Toaster position="top-center" richColors />
          </TooltipProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
