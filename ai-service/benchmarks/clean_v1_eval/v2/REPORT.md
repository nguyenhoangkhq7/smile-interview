# Đánh giá khoa học Pipeline Calibrated V1 Tinh gọn (L1–L4 × D1–D3)

- **Model sinh & duyệt nội bộ**: `openrouter/deepseek/deepseek-v4.1-flash-1017`
- **Tổng số ca**: 28 (23 ca ma trận mở đầu + 5 ca End-to-End Blueprint→Q1)

## 1. Độ tin cậy & Hiệu năng (So sánh với P8–P9 cũ)

| Chỉ số | P8–P9 cũ (L1–L4 × D1–D5) | Clean V1 mới (L1–L4 × D1–D3) |
|---|---:|---:|
| Tỷ lệ phát câu thành công | 8/20 (40.0%) | 28/28 (100.0%) |
| Tỷ lệ lỗi crash | 12/20 (60.0%) | 0/28 (0.0%) |
| Ca Senior phát được | 0/4 (0.0%) | 8/8 |
| Tỷ lệ Blueprint thành công (E2E) | — | 5/5 (100.0%) |
| Nguồn câu hỏi: LLM / Deterministic Fallback | 8 LLM / 0 Fallback | 28 LLM (100.0%) / 0 Fallback (0.0%) |
| Request / câu phát được (Matrix) | 10.88 req/câu (87 req / 8 câu) | 2.7 req/câu |
| Độ trễ Q1 (Median / P95) | — | 6.61s / 15.46s |
| Chi phí trung bình / câu (Matrix) | 0.00192 USD / câu (chỉ phát 40%) | 0.000432 USD / câu |
| Sandbox Coding (Python/JS/SQL) | — | 3/3 có coding_spec hợp lệ |
| Java Auto-Downgrade (không compiled runner) | Crash | Đạt (non-sandbox CODING) |
| Giới hạn độ dài VOICE (max words) | — | 97 từ |
| Psychometric Guard (`needs_target_check`) | — | 3 ca được gắn cờ chống pass giả |

## 2. Độ chính xác chấm mù độc lập (Strictly Blind Grading)

### Grader: `deepseek` (`deepseek/deepseek-v4.1-flash-1017`)

| Tập đánh giá | N | Exact L | Exact D (3-tier) | Exact Both | Within-1 D | MAE(L) | MAE(D) | QWK(L) | QWK(D) | Spearman ρ(D) | Mean Blind D (D1/D2/D3) | Grounded/Aligned/Answerable |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `all_delivered` | 28 | 28/28 (100.0%) | 19/28 (67.9%) | 19/28 (67.9%) | 100.0% | 0.0 | 0.321 | 1.0 | 0.7028 | 0.7399 | 1.2/2.0/2.38 | 89.3%/89.3%/96.4% |
| `matrix_all` | 23 | 23/23 (100.0%) | 15/23 (65.2%) | 15/23 (65.2%) | 100.0% | 0.0 | 0.348 | 1.0 | 0.6892 | 0.7133 | 1.25/2.0/2.43 | 87.0%/87.0%/95.7% |
| `llm_only` | 28 | 28/28 (100.0%) | 19/28 (67.9%) | 19/28 (67.9%) | 100.0% | 0.0 | 0.321 | 1.0 | 0.7028 | 0.7399 | 1.2/2.0/2.38 | 89.3%/89.3%/96.4% |
| `endtoend` | 5 | 5/5 (100.0%) | 4/5 (80.0%) | 4/5 (80.0%) | 100.0% | 0.0 | 0.2 | 1.0 | 0.7619 | 0.9129 | 1.0/2.0/2.0 | 100.0%/100.0%/100.0% |
| `senior_d3` | 8 | 8/8 (100.0%) | 3/8 (37.5%) | 3/8 (37.5%) | 100.0% | 0.0 | 0.625 | 1.0 | 0.0 | None | -/-/2.38 | 100.0%/100.0%/100.0% |

### Grader: `cross_judge` (`openai/gpt-4.1-mini`)

| Tập đánh giá | N | Exact L | Exact D (3-tier) | Exact Both | Within-1 D | MAE(L) | MAE(D) | QWK(L) | QWK(D) | Spearman ρ(D) | Mean Blind D (D1/D2/D3) | Grounded/Aligned/Answerable |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `all_delivered` | 28 | 26/28 (92.9%) | 14/28 (50.0%) | 14/28 (50.0%) | 100.0% | 0.071 | 0.5 | 0.9649 | 0.4556 | 0.4975 | 1.6/2.0/2.25 | 96.4%/96.4%/100.0% |
| `matrix_all` | 23 | 21/23 (91.3%) | 12/23 (52.2%) | 12/23 (52.2%) | 100.0% | 0.087 | 0.478 | 0.9639 | 0.5181 | 0.5509 | 1.5/2.0/2.29 | 95.7%/95.7%/100.0% |
| `llm_only` | 28 | 26/28 (92.9%) | 14/28 (50.0%) | 14/28 (50.0%) | 100.0% | 0.071 | 0.5 | 0.9649 | 0.4556 | 0.4975 | 1.6/2.0/2.25 | 96.4%/96.4%/100.0% |
| `endtoend` | 5 | 5/5 (100.0%) | 2/5 (40.0%) | 2/5 (40.0%) | 100.0% | 0.0 | 0.6 | 1.0 | 0.0 | None | 2.0/2.0/2.0 | 100.0%/100.0%/100.0% |
| `senior_d3` | 8 | 7/8 (87.5%) | 2/8 (25.0%) | 2/8 (25.0%) | 100.0% | 0.125 | 0.75 | 0.92 | 0.0 | None | -/-/2.25 | 100.0%/100.0%/100.0% |

## 3. Chi tiết từng ca

| Case ID | Channel | Mode | Target | Source | Obs D (Internal) | Blind L/D | Fit (G/A/Ans) | Reqs | Time |
|---|---|---|---|---|---:|---|---|---:|---:|
| `m-text-L1-D1-java` | TEXT | TECHNICAL_EXPLANATION | L1-D1 | LLM | 1 | L1-D1 | 1/1/1 | 2 | 6.809s |
| `m-text-L1-D2-sql` | TEXT | TECHNICAL_EXPLANATION | L1-D2 | LLM | 2 | L1-D2 | 1/1/1 | 2 | 6.87s |
| `m-text-L2-D1-python` | TEXT | CODING | L2-D1 | LLM | 1 | L2-D1 | 1/1/1 | 2 | 7.462s |
| `m-text-L2-D2-sql` | TEXT | CODING | L2-D2 | LLM | 2 | L2-D2 | 1/1/1 | 4 | 14.011s |
| `m-text-L2-D3-javascript` | TEXT | CODING | L2-D3 | LLM | 2 | L2-D2 | 1/1/1 | 4 | 17.445s |
| `m-text-L3-D1-http` | TEXT | DEBUGGING | L3-D1 | LLM | 1 | L3-D1 | 0/0/1 | 2 | 4.217s |
| `m-text-L3-D2-postgresql` | TEXT | DEBUGGING | L3-D2 | LLM | 3 | L3-D2 | 1/1/1 | 4 | 9.418s |
| `m-text-L3-D3-git` | TEXT | DEBUGGING | L3-D3 | LLM | 2 | L3-D2 | 1/1/1 | 4 | 10.205s |
| `m-text-L4-D1-javascript` | TEXT | DESIGN | L4-D1 | LLM | 1 | L4-D2 | 1/1/1 | 2 | 3.925s |
| `m-text-L4-D2-docker` | TEXT | DESIGN | L4-D2 | LLM | 3 | L4-D3 | 0/0/1 | 4 | 9.39s |
| `m-text-L4-D3-java` | TEXT | DESIGN | L4-D3 | LLM | 3 | L4-D3 | 1/1/1 | 2 | 5.759s |
| `m-voice-L1-D1-sql` | VOICE | TECHNICAL_EXPLANATION | L1-D1 | LLM | 1 | L1-D1 | 1/1/1 | 2 | 4.064s |
| `m-voice-L1-D2-redis` | VOICE | TECHNICAL_EXPLANATION | L1-D2 | LLM | 2 | L1-D2 | 1/1/1 | 2 | 4.075s |
| `m-voice-L2-D1-react` | VOICE | TECHNICAL_EXPLANATION | L2-D1 | LLM | 1 | L2-D1 | 1/1/1 | 4 | 8.995s |
| `m-voice-L2-D2-python` | VOICE | TECHNICAL_EXPLANATION | L2-D2 | LLM | 2 | L2-D1 | 1/1/1 | 2 | 3.883s |
| `m-voice-L2-D3-http` | VOICE | TECHNICAL_EXPLANATION | L2-D3 | LLM | 1 | L2-D2 | 1/1/1 | 4 | 10.764s |
| `m-voice-L3-D1-postgresql` | VOICE | DEBUGGING | L3-D1 | LLM | 1 | L3-D1 | 1/1/1 | 2 | 4.525s |
| `m-voice-L3-D2-git` | VOICE | DEBUGGING | L3-D2 | LLM | 2 | L3-D2 | 0/0/0 | 2 | 6.611s |
| `m-voice-L3-D3-javascript` | VOICE | DEBUGGING | L3-D3 | LLM | 3 | L3-D3 | 1/1/1 | 2 | 6.341s |
| `m-voice-L4-D1-docker` | VOICE | DESIGN | L4-D1 | LLM | 1 | L4-D2 | 1/1/1 | 2 | 4.307s |
| `m-voice-L4-D2-java` | VOICE | DESIGN | L4-D2 | LLM | 2 | L4-D2 | 1/1/1 | 4 | 11.273s |
| `m-voice-L4-D3-sql` | VOICE | DESIGN | L4-D3 | LLM | 3 | L4-D3 | 1/1/1 | 2 | 5.583s |
| `m-text-L2-D3-java-autodowngrade` | TEXT | CODING | L2-D3 | LLM | 3 | L2-D2 | 1/1/1 | 2 | 5.595s |
| `e2e-intern` | TEXT | DEBUGGING | L3-D1 | LLM | 1 | L3-D1 | 1/1/1 | 8 | 23.56s |
| `e2e-fresher` | TEXT | DEBUGGING | L3-D1 | LLM | 1 | L3-D1 | 1/1/1 | 8 | 22.559s |
| `e2e-junior` | TEXT | DEBUGGING | L3-D2 | LLM | 2 | L3-D2 | 1/1/1 | 8 | 32.826s |
| `e2e-middle` | TEXT | DEBUGGING | L3-D2 | LLM | 2 | L3-D2 | 1/1/1 | 8 | 24.927s |
| `e2e-senior` | TEXT | DEBUGGING | L3-D3 | LLM | 3 | L3-D2 | 1/1/1 | 8 | 34.072s |
