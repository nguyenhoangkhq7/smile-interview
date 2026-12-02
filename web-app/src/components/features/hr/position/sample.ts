import { candidates, initialCriteria, type Position, type Criterion } from '../data/sampleRecruitment';

export const policies = ['Báo loại để HR duyệt', 'Xác minh khi phỏng vấn', 'Đào tạo sau khi nhận', 'Bỏ qua'] as const;
export const triggers = ['Luôn hỏi', 'Khi thiếu bằng chứng', 'Nếu còn thời gian'] as const;
export interface Requirement extends Criterion {
  id: string;
  jd: string;
  expected: string;
  missing: string;
  target: string;
  question: string;
}
export interface Config {
  rows: Requirement[];
}
export const blankRequirement: Requirement = {
  id: '', skill: '', priority: 'Bắt buộc', interview: triggers[1], jd: '', expected: '',
  missing: policies[1], target: '', question: '',
};

const javaDescriptions = [
  ['Thành thạo kiến thức cơ bản Java, tư duy OOP, các cấu trúc dữ liệu Collections.',
    'Áp dụng OOP và Collections trong dự án Java.', 'Giải thích được cách dùng kế thừa và đa hình.',
    'Bạn đã dùng kế thừa và đa hình như thế nào trong một dự án Java?'],
  ['Viết truy vấn SQL kết hợp dữ liệu từ nhiều bảng.', 'Mô tả một tác vụ truy vấn kết hợp nhiều bảng.',
    'Chọn được LEFT JOIN và giải thích vì sao khách hàng chưa có đơn vẫn xuất hiện.',
    'Bạn sẽ viết truy vấn thế nào để liệt kê cả khách hàng chưa từng đặt đơn?'],
  ['Biết sử dụng Git cơ bản để quản lý mã nguồn và làm việc nhóm.', 'Có ví dụ về branch, commit hoặc pull request.',
    'Biết cách xử lý xung đột khi hợp nhất nhánh.', 'Bạn xử lý thế nào khi hai nhánh cùng sửa một đoạn mã?'],
];

const baoCv = [
  'Xây dựng API đặt hàng bằng Spring Boot, áp dụng các lớp controller, service và repository.',
  'Viết truy vấn MySQL dùng LEFT JOIN liên kết bảng khách hàng và đơn hàng để tìm khách chưa phát sinh đơn.',
  'Dùng Git để tạo nhánh theo tính năng và gửi pull request cho nhóm duyệt.',
];

export function samplePosition(position: Position, candidate = candidates.find(item => item.position === position.id)!) {
  const rows = initialCriteria(position).map((row, index): Requirement => {
    const [jd, expected, target, question] = position.id === 'java' ? javaDescriptions[index] : [
      'Sử dụng ' + row.skill + ' trong dự án.', 'Ví dụ công việc sử dụng ' + row.skill + '.',
      'Giải thích được một quyết định khi dùng ' + row.skill + '.', 'Bạn đã dùng ' + row.skill + ' để giải quyết vấn đề nào?',
    ];
    return { ...row, id: position.id + '-' + index, jd, expected, target, question, missing: policies[index] };
  });
  const cv = candidate.id === 'an' ? [
    'Phát triển đồ án Quản lý sinh viên bằng Java Swing, áp dụng kế thừa, đa hình và ArrayList.',
    candidate.source!.cv, 'Git căn bản, Postman test API, Docker cơ bản (chạy container MySQL).',
  ] : candidate.id === 'bao' ? baoCv : [candidate.evidence];
  return { rows, cv, candidate };
}

export type Sample = ReturnType<typeof samplePosition>;

export function compare(row: Requirement, sample: Sample) {
  const original = sample.rows.find(seed => seed.id === row.id);
  const sameRule = original && original.skill === row.skill && original.expected === row.expected && original.jd === row.jd;
  const index = sameRule ? sample.rows.indexOf(original) : -1;
  if (index >= 0 && sample.candidate.id === 'an') {
    return { supported: index === 0, quote: sample.cv[index], note: [
      'CV mô tả ứng dụng OOP và ArrayList trong dự án Java.', sample.candidate.evidence,
      'CV có nhắc Git nhưng chưa mô tả quy trình làm việc theo nhánh.',
    ][index] };
  }
  if (index >= 0 && sample.candidate.id === 'bao') {
    return { supported: true, quote: sample.cv[index], note: 'CV mẫu mô tả một công việc đáp ứng yêu cầu.' };
  }
  return { supported: false, quote: '', note: 'Bộ dữ liệu mẫu chưa có đoạn CV đã đối chiếu cho yêu cầu này.' };
}
