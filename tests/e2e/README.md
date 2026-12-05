# Kiểm thử E2E Smile Interview

E2E01 đăng nhập trên trình duyệt, tải CV, nhập JD, đối sánh, mở phiên phỏng vấn SQL, nhận câu hỏi đầu tiên và gửi câu trả lời. Sau khi mở lại phiên trong một tab mới, ca kiểm thử đối chiếu câu trả lời đã lưu với đúng lượt phỏng vấn.

Ca kiểm thử đọc `sample_cv_text` và `sample_jd_text` từ collection Postman trong thư mục `tests/api`. Playwright tạo PDF từ văn bản CV và dùng nguyên văn JD. Mỗi lần chạy tạo một tài khoản thử nghiệm riêng trong Backend kiểm thử.

Khởi động Web App, Backend, AI Service và cơ sở dữ liệu trước khi chạy. Từ thư mục chứa tài liệu này, chạy:

```powershell
npm.cmd ci
npx.cmd playwright install chromium
npm.cmd test
```

Nếu Microsoft Edge đã có sẵn, có thể đặt `$env:SMILE_E2E_BROWSER_CHANNEL = 'msedge'` trước khi chạy thay cho bước tải Chromium. Có thể đặt `SMILE_E2E_BASE_URL` và `SMILE_E2E_BACKEND_URL` để trỏ tới môi trường kiểm thử khác có cùng cấu hình Frontend và Backend.

Báo cáo JSON và ảnh minh chứng được lưu trong `test-results/`.
