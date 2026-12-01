import { CheckCircle2 } from 'lucide-react';
import {
  CvMatchPreviewPanel,
  EvidenceReportPreviewPanel,
  InterviewSandboxPreviewPanel,
  PracticeRecheckPreviewPanel,
} from './FeatureMockPanels';
import { Reveal } from './HomeMotion';

function SectionHeading({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string;
  title: string;
  description: string;
}) {
  return (
    <Reveal className="mx-auto mb-14 max-w-2xl text-center">
      <p className="text-[10px] font-semibold uppercase tracking-[.18em] text-[#647a68] dark:text-muted-foreground">
        {eyebrow}
      </p>
      <h2 className="mt-2 font-sans text-3xl leading-tight tracking-[-0.01em] text-[#113426] dark:text-foreground sm:text-4xl">
        {title}
      </h2>
      <p className="mt-4 text-sm leading-6 text-[#68726b] dark:text-muted-foreground">{description}</p>
    </Reveal>
  );
}

function FeatureCopy({
  index,
  title,
  children,
  bullets,
}: {
  index: string;
  title: string;
  children: string;
  bullets: readonly string[];
}) {
  return (
    <div>
      <p className="text-[10px] font-semibold uppercase tracking-[.16em] text-[#70321b] dark:text-orange-300">
        Tính năng {index}
      </p>
      <h3 className="mt-2 font-sans text-2xl leading-snug text-[#113426] dark:text-foreground">{title}</h3>
      <p className="mt-3 text-sm leading-6 text-[#68726b] dark:text-muted-foreground">{children}</p>
      <ul className="mt-4 space-y-2">
        {bullets.map((bullet) => (
          <li key={bullet} className="flex items-start gap-2 text-xs leading-5 text-[#43564a] dark:text-foreground">
            <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-[#587060] dark:text-emerald-300" />
            {bullet}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function FeaturesSection() {
  return (
    <section id="tinh-nang" className="scroll-mt-20 bg-[#f7f2e8] dark:bg-muted/40 py-20 sm:py-24">
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <SectionHeading
          eyebrow="Kiến trúc & Trải nghiệm thực tế"
          title="Bốn trụ cột trong hệ thống Smile Interview"
          description="Mọi bước từ đối sánh CV–JD, phỏng vấn Văn bản/Giọng nói kèm Code Sandbox đến báo cáo bằng chứng và ôn tập Kanban đều liên kết trên cùng hồ sơ ứng tuyển."
        />
        <div className="space-y-20 sm:space-y-24">
          <div className="grid items-center gap-9 lg:grid-cols-12 lg:gap-14">
            <Reveal className="lg:col-span-5">
              <FeatureCopy
                index="01"
                title="Đối sánh CV–JD có dẫn chứng & Hồ sơ theo vị trí"
                bullets={[
                  'Trích dẫn nguyên văn yêu cầu JD và căn cứ đối chiếu tương ứng trong CV',
                  'Kiểm tra điều kiện ứng tuyển (Bắt buộc / Ưu tiên) và lưu hồ sơ để luyện nhiều lượt',
                ]}
              >
                Hệ thống kết hợp Module 1 (SBERT + GNN) và Module 2 (Skill-Gap) để đánh giá mức độ phù hợp, bóc tách
                từng nhiệm vụ trong JD và xếp hạng kỹ năng cốt lõi cần kiểm chứng.
              </FeatureCopy>
            </Reveal>
            <Reveal className="lg:col-span-7" delay={100}>
              <CvMatchPreviewPanel />
            </Reveal>
          </div>

          <div className="grid items-center gap-9 lg:grid-cols-12 lg:gap-14">
            <Reveal className="order-2 lg:col-span-7 lg:order-1">
              <InterviewSandboxPreviewPanel />
            </Reveal>
            <Reveal className="order-1 lg:col-span-5 lg:order-2" delay={100}>
              <FeatureCopy
                index="02"
                title="Phỏng vấn Văn bản, Giọng nói Simli & Code Sandbox 6 ngôn ngữ"
                bullets={[
                  'CodeMirror 6 chạy thử sample_tests & chấm hidden_tests cô lập (Python, JS, SQL, Java, C++, Go)',
                  'Phòng Giọng nói tích hợp Avatar Simli, TTS streaming, phụ đề trực tiếp & hỏi làm rõ (tối đa 2 lượt)',
                ]}
              >
                Trải nghiệm đầy đủ từ mở đầu, tự giới thiệu đến hỏi đáp chuyên sâu theo dạng Tổng hợp hoặc Chuyên
                biệt (Coding, Debugging, Design, Giải thích kỹ thuật, STAR).
              </FeatureCopy>
            </Reveal>
          </div>

          <div className="grid items-center gap-9 lg:grid-cols-12 lg:gap-14">
            <Reveal className="lg:col-span-5">
              <FeatureCopy
                index="03"
                title="Đánh giá theo bằng chứng trích dẫn & Trọng số Core"
                bullets={[
                  'Tính mức sẵn sàng theo trọng số Core (2×) và tách biệt phiên Luyện tập khỏi điểm chính thức',
                  'Kèm Coaching tổng hợp, đáp án tham khảo, ghi chú trình bày & xuất tài liệu ôn tập (.md)',
                ]}
              >
                Mọi kết luận năng lực đều gắn với trích đoạn câu trả lời gốc và kết quả chạy test thực tế. Trong chế
                độ Luyện tập, bạn có thể xin gợi ý nhỏ mà không ảnh hưởng hồ sơ năng lực.
              </FeatureCopy>
            </Reveal>
            <Reveal className="lg:col-span-7" delay={100}>
              <EvidenceReportPreviewPanel />
            </Reveal>
          </div>

          <div className="grid items-center gap-9 lg:grid-cols-12 lg:gap-14">
            <Reveal className="order-2 lg:col-span-7 lg:order-1">
              <PracticeRecheckPreviewPanel />
            </Reveal>
            <Reveal className="order-1 lg:col-span-5 lg:order-2" delay={100}>
              <FeatureCopy
                index="04"
                title="Kế hoạch ôn tập Kanban, Mind Map & Kiểm chứng lại"
                bullets={[
                  'Kéo thả lỗ hổng thành đầu việc Kanban hoặc sơ đồ Mind Map (xuất PNG) kèm checklist từng tiêu chí',
                  'Kiểm chứng lại (Recheck) qua Văn bản, Giọng nói hoặc Code để đối chiếu Trước – Sau',
                ]}
              >
                Biến các tiêu chí còn yếu từ kết quả phỏng vấn thành đầu việc cụ thể, đính kèm ghi chú và tài liệu ôn
                tập rồi kiểm chứng lại ngay để cập nhật biểu đồ tiến bộ đa phiên.
              </FeatureCopy>
            </Reveal>
          </div>
        </div>
      </div>
    </section>
  );
}
