# API cần biết

[Mục lục](README.md) · [Kiến trúc](architecture.md)

## Quy ước tích hợp

Frontend gọi **backend** ở `http://localhost:8081` khi chạy local. API nghiệp vụ cần `Authorization: Bearer <access_token>`, ngoại trừ endpoint công khai theo cấu hình Spring Security. Các ID như `profileId`, `sessionId`, `jobId` là các thực thể khác nhau, không dùng thay thế nhau.

Backend dùng cả camelCase và snake_case tùy hợp đồng. Giữ đúng tên field từ DTO/schema; ví dụ tạo draft dùng `cvText`, còn trả lời phỏng vấn dùng `candidate_response`.

Bảng bên dưới tập trung luồng ứng viên chính. DTO/controller được liên kết là nguồn chính xác cho toàn bộ field và validation.

## Tài khoản

Prefix `/api/auth`, xem [AuthController](../backend/src/main/java/fit/iuh/modules/auth/controller/AuthController.java).

| Method | Đường dẫn | Mục đích |
| --- | --- | --- |
| POST | `/register-otp` | Yêu cầu OTP cho email |
| POST | `/register` | Tạo tài khoản với `username`, `email`, `password`, `otp` |
| POST | `/login` | Đăng nhập |
| POST | `/refresh` | Đổi refresh cookie lấy access token mới và luân chuyển refresh token |
| POST | `/logout`, `/logout-all` | Đăng xuất phiên hiện tại hoặc mọi phiên |
| GET | `/me` | Đọc tài khoản hiện tại |

Refresh token là cookie `HttpOnly`, mặc định tên `smile_refresh_token`; client cần gửi cookie trong request refresh. Mặc định access token sống 1 giờ, refresh token 30 ngày. Khi frontend và API khác site trên HTTPS, kiểm tra `JWT_REFRESH_COOKIE_SECURE` và `JWT_REFRESH_COOKIE_SAME_SITE` cùng cấu hình CORS.

## Hồ sơ và phân tích CV/JD

| Method | Đường dẫn | Hành vi |
| --- | --- | --- |
| POST | `/api/v1/application-profiles/drafts` | Tạo hồ sơ nháp bằng multipart |
| POST | `/api/v1/application-profiles/{profileId}/analysis` | Gửi phân tích; `202` khi tạo job, `200` khi trả kết quả cache |
| GET | `/api/v1/application-profiles/{profileId}/analysis/{jobId}` | Theo dõi job và lấy kết quả |
| GET | `/api/v1/application-profiles/{profileId}` | Đọc hồ sơ và các lần phỏng vấn |
| GET | `/api/v1/application-profiles/{profileId}/documents` | Đọc tài liệu nguồn của hồ sơ |
| POST | `/api/v1/application-profiles/{profileId}/activate` | Kích hoạt hồ sơ đã phân tích và mở lần phỏng vấn đầu |
| POST | `/api/v1/application-profiles/{profileId}/attempts` | Tạo lần phỏng vấn tiếp theo |

Draft nhận `cvFile`/`jdFile`, `cvText`/`jdText` hoặc `resumeId`/`jdId` để dùng lại tài liệu; có thể gửi `roleTitle`. Response tạo draft có `profileId`, chưa phải `sessionId`. Endpoint phân tích nhận query `forceRefresh=true` khi cần bỏ qua kết quả phân tích đã lưu. Response job dùng `job_id`, `status`, `result`, `phase`, `step`; trạng thái gồm `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`.

Kích hoạt nhận `title`, tùy chọn `company`, `analysisVersion`, `targetSeniority`; lấy ID phiên từ kết quả hồ sơ/lần phỏng vấn. Khi phân tích được cập nhật, dùng phiên bản phân tích hiện tại để tránh kích hoạt trên dữ liệu cũ.

Nguồn hợp đồng: [DocumentUploadController](../backend/src/main/java/fit/iuh/modules/session/controller/DocumentUploadController.java), [SkillGapController](../backend/src/main/java/fit/iuh/modules/skillgap/controller/SkillGapController.java), [ApplicationProfileService](../backend/src/main/java/fit/iuh/modules/application/ApplicationProfileService.java).

## Phỏng vấn V2

Prefix: `/api/v2/sessions/{sessionId}/interview`. Xem [EvidenceController](../backend/src/main/java/fit/iuh/modules/evidence/EvidenceController.java) và [EvidenceDtos](../backend/src/main/java/fit/iuh/modules/evidence/EvidenceDtos.java).

| Method | Hậu tố | Mục đích |
| --- | --- | --- |
| GET | *(rỗng)* | Đọc public state hiện tại |
| POST | `/start` | Bắt đầu với cấu hình phiên |
| POST | `/conversation` | Điều khiển phần hội thoại mở đầu/chuyển tiếp |
| POST | `/respond` | Nộp câu trả lời |
| POST | `/next-question` | Lấy câu hỏi tiếp theo; có thể chọn ngôn ngữ coding |
| POST | `/clarify` | Yêu cầu giải thích đề hoặc hint |
| POST | `/candidate-intent` | Phân loại ý định từ nội dung ứng viên |
| POST | `/run-code` | Chạy thử mã đồng bộ |
| POST | `/run-code/jobs` | Tạo job chạy thử |
| GET | `/run-code/jobs/{jobId}?turn_id={turnId}` | Đọc trạng thái job chạy thử |
| POST | `/stop` | Kết thúc phiên |
| GET | `/report` | Đọc báo cáo theo trạng thái phiên |

Ví dụ cấu hình `/start`:

```json
{
  "max_questions": 10,
  "duration_seconds": 900,
  "interaction_mode": "TEXT",
  "session_purpose": "ASSESSMENT"
}
```

Ví dụ body `/respond` (dùng ID/version thực tế từ public state):

```json
{
  "request_id": "9e0fe397-f4bb-4903-9ffd-cb155094b917",
  "turn_id": "<turn_id hiện tại>",
  "expected_state_version": 3,
  "candidate_response": "Nội dung câu trả lời"
}
```

`submitted_code` là tùy chọn cho bài coding. Mỗi thao tác mới dùng `request_id` mới; retry cùng thao tác phải giữ ID để tận dụng cơ chế chống xử lý lặp. Lấy `expected_state_version` từ public state mới nhất. Nếu gặp xung đột trạng thái, đọc lại phiên trước khi quyết định gửi tiếp; không tự tăng version ở client.

`/stop` nhận `request_id` và `expected_state_version`. `/run-code` nhận `turn_id`, `code`, `language`; preview bất đồng bộ bọc nội dung đó trong `execution` cùng `request_id`.

Voice nằm dưới prefix `/voice`: `GET /config`, `POST /transcribe`, `/speech`, `/feedback-speech`, `/avatar-session`, `/ack`. Xem [EvidenceVoiceController](../backend/src/main/java/fit/iuh/modules/evidence/EvidenceVoiceController.java) cho định dạng audio và request; nội dung được nói phải khớp trạng thái phiên.

API kế hoạch học tập bắt đầu từ `/api/v1/application-profiles/{profileId}/study-plan`; xem [StudyPlanController](../backend/src/main/java/fit/iuh/modules/study/controller/StudyPlanController.java). Preset và giới hạn phỏng vấn có API `/api/v2/interview/presets` và `/api/v2/interview/limits`.

## API AI nội bộ

Chỉ backend/công cụ nội bộ gọi AI. Các đường `/api/v1/*`, `/api/v2/*`, `/internal/*` cần `X-Smile-Runtime-Token` hợp lệ. Không đưa token hoặc khóa runtime ra trình duyệt.

| Endpoint AI | Input chính | Output chính |
| --- | --- | --- |
| `POST /api/v1/match` | JSON `cv_text`, `jd_text` hoặc multipart `cv_file`/`jd_file` | Output matching Module 1 |
| `POST /api/v1/pipeline/analyze` | CV/JD như trên, tùy chọn `analysis_id` | `analysis_id`, `skills[]`, `report` |
| `POST /api/v1/skill-gap/analyze` | Văn bản và `cv_skills`, `jd_skills`, `match_results` từ Module 1 | Output Module 2 |
| `POST /api/v2/interview/blueprint` | Văn bản/skill gap/cấu hình theo schema | Blueprint |
| `POST /api/v2/interview/start`, `/respond`, `/next-question`, `/stop` | Cấu hình hoặc snapshot theo thao tác | `snapshot` và `public` |
| `GET /health` | Không cần token | Trạng thái tiến trình |

`/pipeline/analyze` hỗ trợ `Accept: application/x-ndjson` để nhận tiến độ và kết quả cuối; không đọc stream này như một JSON duy nhất. `/skill-gap/analyze-with-report` là alias của `/skill-gap/analyze`.

Swagger `/docs`, ReDoc `/redoc` và `/openapi.json` chỉ bật khi `DEBUG=true`. Root Compose không publish AI port; dùng mạng nội bộ hoặc môi trường phát triển riêng để tra schema. Entrypoint và route mounting: [app/main.py](../ai-service/app/main.py).

## Xử lý lỗi

Phân biệt `400`/`422` (input/schema/validation, tùy endpoint), `401` (thiếu/sai xác thực), `403` (không đủ quyền), `409` (xung đột trạng thái) và `503` (AI/runtime/nhà cung cấp chưa sẵn sàng). AI có thể gửi mã nguyên nhân trong header `X-AI-Error-Code`; giữ mã này trong log điều tra. Không biến một lỗi phân tích thành kết quả điểm 0 hoặc tự coi job đã hoàn tất.
