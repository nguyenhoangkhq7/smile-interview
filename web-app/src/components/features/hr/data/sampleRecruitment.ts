export const positions = [
  { id: 'java', title: 'Backend Java Intern', code: 'SE-INT-02', skills: ['Java Core & OOP', 'SQL JOIN', 'Git'] },
  { id: 'frontend', title: 'Frontend React Developer', code: 'FE-MID-01', skills: ['React Hooks', 'TypeScript', 'Tailwind CSS'] },
  { id: 'devops', title: 'DevOps & Cloud Junior', code: 'OPS-JUN-04', skills: ['Docker', 'CI/CD', 'Linux Shell'] },
  { id: 'data', title: 'AI & Data Intern', code: 'AI-INT-01', skills: ['Python', 'PyTorch', 'Pandas & SQL'] },
] as const;

export type Position = (typeof positions)[number];
export const statusLabels = {
  analyzing: 'Đang phân tích',
  verify: 'Cần xác minh',
  ready: 'Sẵn sàng phỏng vấn',
  invited: 'Đã gửi lời mời',
} as const;
export type CandidateStatus = keyof typeof statusLabels;

export interface Candidate {
  id: string;
  name: string;
  position: Position['id'];
  status: CandidateStatus;
  score: number;
  file: string;
  evidence: string;
  followUp?: string;
  source?: { jd: string; cv: string };
}

export const candidates: Candidate[] = [
  {
    id: 'an', name: 'Nguyễn Minh An', position: 'java', status: 'analyzing', score: 74.5,
    file: 'Nguyen_Minh_An_Backend_CV.pdf',
    evidence: 'CV đề cập MySQL. Kinh nghiệm truy vấn nhiều bảng cần được xác minh.',
    source: {
      jd: 'Viết truy vấn SQL kết hợp dữ liệu từ nhiều bảng.',
      cv: 'Sử dụng MySQL để lưu trữ đơn hàng cho dự án bán sách.',
    },
    followUp: 'Bạn sẽ viết truy vấn thế nào để liệt kê cả khách hàng chưa từng đặt đơn?',
  },
  {
    id: 'mai-anh', name: 'Trần Thị Mai Anh', position: 'frontend', status: 'ready', score: 88.2,
    file: 'MaiAnh_Frontend_CV.pdf', evidence: 'Hồ sơ thể hiện kinh nghiệm với React, TypeScript và Redux.',
  },
  {
    id: 'bao', name: 'Lê Quốc Bảo', position: 'java', status: 'invited', score: 81,
    file: 'LeQuocBao_Java.pdf', evidence: 'Hồ sơ có kinh nghiệm với Spring Boot, Hibernate và MySQL.',
  },
  {
    id: 'trong', name: 'Vũ Đình Trọng', position: 'devops', status: 'verify', score: 54,
    file: 'TrongVu_DevOps.pdf', evidence: 'Cần làm rõ kinh nghiệm Kubernetes và vai trò của ứng viên trong quy trình CI/CD.',
    followUp: 'Bạn đã tham gia bước nào khi triển khai một ứng dụng lên Kubernetes?',
  },
  {
    id: 'nga', name: 'Đỗ Quỳnh Nga', position: 'data', status: 'ready', score: 79.5,
    file: 'NgaDo_Data_CV.pdf', evidence: 'Hồ sơ thể hiện kinh nghiệm với PyTorch, Pandas và SQL.',
  },
];

export interface Criterion {
  skill: string;
  priority: string;
  interview: string;
}

export function initialCriteria(position: Position): Criterion[] {
  return position.skills.map((skill, index) => ({
    skill,
    priority: index === 2 ? 'Ưu tiên' : 'Bắt buộc',
    interview: ['Luôn hỏi', 'Khi thiếu bằng chứng', 'Nếu còn thời gian'][index],
  }));
}
