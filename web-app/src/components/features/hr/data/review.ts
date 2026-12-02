import type { Candidate } from './sampleRecruitment';

export const findings = ['Đủ bằng chứng', 'Cần xác minh', 'Cần phân tích lại'] as const;
export type Finding = (typeof findings)[number];

export const decisions = ['Mời vòng tiếp theo', 'Cần đánh giá thêm', 'Dừng quy trình'] as const;
export type Decision = (typeof decisions)[number];

export const reviewers = ['HR Test · Tuyển dụng', 'Phạm Thu Linh · Tuyển dụng', 'Trần Minh · Chuyên môn'] as const;

interface InterviewExcerpt {
  question: string;
  answer: string;
  criterion: string;
  assessment: string;
}

export const interviewExcerpts: Partial<Record<Candidate['id'], InterviewExcerpt>> = {
  bao: {
    question: 'Bạn sẽ viết truy vấn thế nào để liệt kê cả khách hàng chưa từng đặt đơn?',
    answer: 'Em dùng LEFT JOIN từ customers sang orders theo customer_id. Khách chưa có đơn vẫn xuất hiện vì LEFT JOIN giữ các dòng phía customers. Các cột bên orders sẽ là NULL.',
    criterion: 'Chọn đúng loại JOIN và giải thích vì sao khách chưa có đơn vẫn xuất hiện.',
    assessment: 'Đạt yêu cầu',
  },
};
