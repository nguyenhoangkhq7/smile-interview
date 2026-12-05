# Kiểm thử tải Smile Interview với Apache JMeter

Hai kế hoạch chạy trên một bản Smile Interview cục bộ riêng. Mỗi kế hoạch dùng 200 người dùng ảo mặc định, mỗi người có tài khoản và tài nguyên riêng. JMeter đồng bộ các luồng trước khi gửi yêu cầu đầu tiên. Mỗi người thực hiện một lượt.

| Ca | Phạm vi đo | Kiểm tra tự động |
| --- | --- | --- |
| PERF01 | Từ yêu cầu đối sánh đến khi API trả kết quả. Hỏi trạng thái mỗi 2 giây, tối đa 600 giây. | Tác vụ hoàn tất, kết quả thuộc đúng hồ sơ, có điểm từ 0 đến 1 và SQL được xác định là kỹ năng còn thiếu. |
| PERF02 | Yêu cầu lấy câu hỏi kỹ thuật đầu tiên sau khi phiên phỏng vấn được chuẩn bị. | HTTP 200, đúng phiên, câu hỏi lập trình dùng SQL, mục tiêu kèm trích dẫn SQL từ JD mẫu. |

`prepare.mjs` đọc dữ liệu CV và JD dạng văn bản trực tiếp từ các biến `sample_cv_text` và `sample_jd_text` của collection TC04 và TC07. Tạo hồ sơ, đăng ký tài khoản, kích hoạt và chuẩn bị phiên là các bước trước khi đo tải.

## Chạy lại cục bộ

Chuẩn bị JMeter 5.6.3, Java, Node.js, Docker Desktop, các image Backend, AI Service, Code Runner của repo và PostgreSQL 17. Môi trường này dùng checkpoint GNN và cache embedding sẵn có của repo. Compose chỉ cho dịch vụ AI truy cập mạng Docker nội bộ. Backend nhận tải qua cổng loopback 18081.

```powershell
Set-Location tests/performance
$env:SMILE_PERF_CHECKPOINTS = (Resolve-Path ../../ai-service/matching_cv/data/checkpoints/paper_aligned_gnn).Path
docker compose --project-name smile-perf -f compose.yml up -d --no-build --pull never
docker compose --project-name smile-perf -f compose.yml ps
docker network inspect smile-perf_isolated --format '{{.Internal}}'
```

Khi Backend và AI đã sẵn sàng, chạy tuần tự hai ca. Nếu giải nén các kế hoạch ra ngoài repo, thêm `-Collection` với đường dẫn tuyệt đối tới collection đang dùng. Mỗi lượt chạy dùng một thư mục kết quả mới. Hai lệnh dùng chung thư mục dữ liệu tạm để PERF02 chuẩn bị phiên từ hồ sơ đã phân tích ở PERF01.

```powershell
$perfJMeter = (Resolve-Path 'C:\tools\apache-jmeter-5.6.3\bin\jmeter.bat').Path
$perfResults = Join-Path $env:TEMP ('smile-results-' + [guid]::NewGuid())
$perfFixtures = Join-Path $env:TEMP ('smile-fixtures-' + [guid]::NewGuid())
./run.ps1 -Scenario PERF01 -JMeter $perfJMeter -OutputDirectory $perfResults -FixtureDirectory $perfFixtures
./run.ps1 -Scenario PERF02 -JMeter $perfJMeter -OutputDirectory $perfResults -FixtureDirectory $perfFixtures
```

Tệp dữ liệu tạm chứa token của tài khoản dùng một lần. Giữ chúng ở máy chạy tải. Kết quả JMeter lưu thời gian, mã phản hồi tổng hợp và trạng thái kiểm tra. JTL ghi một mẫu cho mỗi nghiệp vụ. Với PERF01, HTTP 202 và các lần hỏi trạng thái nằm trong mẫu tổng hợp.

## Mô phỏng LLM

`smile_perf_ai.py` thay thế các phản hồi tại những điểm gọi LLM với độ trễ cố định 150 ms mỗi lần mô phỏng. Backend, PostgreSQL, xử lý hàng đợi, bước tính đối sánh sau trích xuất và luồng phỏng vấn sử dụng ứng dụng cục bộ. Nội dung và thời gian phản hồi của LLM thật nằm ngoài phạm vi đo.

Đọc số lượt gọi bộ mô phỏng trước và sau mỗi kịch bản bằng điểm kiểm tra nằm trong container.

```powershell
$perfProof = 'import urllib.request; print(urllib.request.urlopen(''http://127.0.0.1:8000/__perf/proof'').read().decode())'
docker exec smile-perf-ai-1 python -c $perfProof
docker compose --project-name smile-perf -f compose.yml stop
```

p95 là mốc mà ít nhất 95% lượt đo hoàn tất trong khoảng thời gian tương ứng. Mức tải này là một đợt gửi đồng thời, với cùng mẫu CV–JD và mỗi người thực hiện một lượt. Đánh giá khả năng đáp ứng SLA cần đối chiếu số liệu với ngưỡng p95 và tỷ lệ lỗi đã thống nhất.

Với PERF01, lượt chạy xác minh ban đầu làm nóng bộ nhớ đệm phân tích cho đúng mẫu CV–JD. Các tài khoản và hồ sơ tạo tác vụ riêng, còn hệ thống có thể dùng lại các kết quả trung gian cho nội dung giống nhau. Với PERF02, ứng dụng có thể chuẩn bị câu hỏi ở bước trước khi đồng hồ JMeter bắt đầu. Hai điều kiện này thuộc phạm vi diễn giải của số liệu.
