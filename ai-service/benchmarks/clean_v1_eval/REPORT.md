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
| Nguồn câu hỏi: LLM / Deterministic Fallback | 8 LLM / 0 Fallback | 25 LLM (89.3%) / 3 Fallback (10.7%) |
| Request / câu phát được (Matrix) | 10.88 req/câu (87 req / 8 câu) | 2.91 req/câu |
| Độ trễ Q1 (Median / P95) | — | 5.67s / 8.07s |
| Chi phí trung bình / câu (Matrix) | 0.00192 USD / câu (chỉ phát 40%) | 0.000432 USD / câu |
| Sandbox Coding (Python/JS/SQL) | — | 3/3 có coding_spec hợp lệ |
| Java Auto-Downgrade (không compiled runner) | Crash | Đạt (non-sandbox CODING) |
| Giới hạn độ dài VOICE (max words) | — | 81 từ |
| Psychometric Guard (`needs_target_check`) | — | 3 ca được gắn cờ chống pass giả |

## 2. Độ chính xác chấm mù độc lập (Strictly Blind Grading)

### Grader: `deepseek` (`deepseek/deepseek-v4.1-flash-1017`)

| Tập đánh giá | N | Exact L | Exact D (3-tier) | Exact Both | Within-1 D | MAE(L) | MAE(D) | QWK(L) | QWK(D) | Spearman ρ(D) | Mean Blind D (D1/D2/D3) | Grounded/Aligned/Answerable |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `all_delivered` | 28 | 27/28 (96.4%) | 17/28 (60.7%) | 16/28 (57.1%) | 96.4% | 0.071 | 0.429 | 0.9252 | 0.5333 | 0.5523 | 1.5/2.2/2.38 | 92.9%/96.4%/96.4% |
| `matrix_all` | 23 | 22/23 (95.7%) | 14/23 (60.9%) | 13/23 (56.5%) | 95.7% | 0.087 | 0.435 | 0.9238 | 0.5018 | 0.5278 | 1.62/2.12/2.43 | 91.3%/95.7%/95.7% |
| `llm_only` | 25 | 24/25 (96.0%) | 16/25 (64.0%) | 15/25 (60.0%) | 96.0% | 0.08 | 0.4 | 0.9201 | 0.5342 | 0.5536 | 1.44/2.2/2.33 | 96.0%/100.0%/100.0% |
| `endtoend` | 5 | 5/5 (100.0%) | 3/5 (60.0%) | 3/5 (60.0%) | 100.0% | 0.0 | 0.4 | 1.0 | 0.6429 | 0.75 | 1.0/2.5/2.0 | 100.0%/100.0%/100.0% |
| `senior_d3` | 8 | 7/8 (87.5%) | 4/8 (50.0%) | 3/8 (37.5%) | 87.5% | 0.25 | 0.625 | 0.6098 | 0.0 | None | -/-/2.38 | 87.5%/87.5%/87.5% |

### Grader: `cross_judge` (`openai/gpt-4.1-mini`)

| Tập đánh giá | N | Exact L | Exact D (3-tier) | Exact Both | Within-1 D | MAE(L) | MAE(D) | QWK(L) | QWK(D) | Spearman ρ(D) | Mean Blind D (D1/D2/D3) | Grounded/Aligned/Answerable |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `all_delivered` | 28 | 26/28 (92.9%) | 12/28 (42.9%) | 11/28 (39.3%) | 100.0% | 0.071 | 0.571 | 0.9602 | 0.2727 | 0.3603 | 1.8/2.1/2.12 | 92.9%/92.9%/96.4% |
| `matrix_all` | 23 | 21/23 (91.3%) | 11/23 (47.8%) | 10/23 (43.5%) | 100.0% | 0.087 | 0.522 | 0.9591 | 0.3301 | 0.4459 | 1.75/2.0/2.14 | 91.3%/91.3%/95.7% |
| `llm_only` | 25 | 23/25 (92.0%) | 11/25 (44.0%) | 10/25 (40.0%) | 100.0% | 0.08 | 0.56 | 0.9576 | 0.2325 | 0.3261 | 1.89/2.1/2.17 | 96.0%/96.0%/100.0% |
| `endtoend` | 5 | 5/5 (100.0%) | 1/5 (20.0%) | 1/5 (20.0%) | 100.0% | 0.0 | 0.8 | 1.0 | 0.0909 | 0.1863 | 2.0/2.5/2.0 | 100.0%/100.0%/100.0% |
| `senior_d3` | 8 | 7/8 (87.5%) | 1/8 (12.5%) | 1/8 (12.5%) | 100.0% | 0.125 | 0.875 | 0.8889 | 0.0 | None | -/-/2.12 | 87.5%/87.5%/87.5% |

## 3. Chi tiết từng ca

| Case ID | Channel | Mode | Target | Source | Obs D (Internal) | Blind L/D | Fit (G/A/Ans) | Reqs | Time |
|---|---|---|---|---|---:|---|---|---:|---:|
| `m-text-L1-D1-java` | TEXT | TECHNICAL_EXPLANATION | L1-D1 | LLM | 1 | L1-D1 | 1/1/1 | 2 | 4.229s |
| `m-text-L1-D2-sql` | TEXT | TECHNICAL_EXPLANATION | L1-D2 | LLM | 3 | L1-D2 | 1/1/1 | 4 | 7.699s |
| `m-text-L2-D1-python` | TEXT | CODING | L2-D1 | Fallback | None | L2-D2 | 1/1/1 | 2 | 5.009s |
| `m-text-L2-D2-sql` | TEXT | CODING | L2-D2 | LLM | 2 | L2-D2 | 1/1/1 | 3 | 8.072s |
| `m-text-L2-D3-javascript` | TEXT | CODING | L2-D3 | Fallback | None | L2-D2 | 1/1/1 | 2 | 6.34s |
| `m-text-L3-D1-http` | TEXT | DEBUGGING | L3-D1 | LLM | 3 | L3-D1 | 1/1/1 | 4 | 7.286s |
| `m-text-L3-D2-postgresql` | TEXT | DEBUGGING | L3-D2 | LLM | 3 | L3-D2 | 1/1/1 | 4 | 7.511s |
| `m-text-L3-D3-git` | TEXT | DEBUGGING | L3-D3 | LLM | 3 | L3-D2 | 1/1/1 | 2 | 3.849s |
| `m-text-L4-D1-javascript` | TEXT | DESIGN | L4-D1 | LLM | 3 | L4-D2 | 1/1/1 | 3 | 4.181s |
| `m-text-L4-D2-docker` | TEXT | DESIGN | L4-D2 | LLM | 3 | L4-D3 | 0/1/1 | 4 | 7.689s |
| `m-text-L4-D3-java` | TEXT | DESIGN | L4-D3 | LLM | 3 | L4-D3 | 1/1/1 | 2 | 3.497s |
| `m-voice-L1-D1-sql` | VOICE | TECHNICAL_EXPLANATION | L1-D1 | LLM | 1 | L1-D2 | 1/1/1 | 2 | 3.867s |
| `m-voice-L1-D2-redis` | VOICE | TECHNICAL_EXPLANATION | L1-D2 | LLM | 2 | L1-D2 | 1/1/1 | 4 | 10.165s |
| `m-voice-L2-D1-react` | VOICE | TECHNICAL_EXPLANATION | L2-D1 | LLM | 1 | L2-D2 | 1/1/1 | 2 | 2.664s |
| `m-voice-L2-D2-python` | VOICE | TECHNICAL_EXPLANATION | L2-D2 | LLM | 2 | L2-D2 | 1/1/1 | 2 | 3.22s |
| `m-voice-L2-D3-http` | VOICE | TECHNICAL_EXPLANATION | L2-D3 | LLM | 3 | L4-D3 | 1/1/1 | 4 | 7.33s |
| `m-voice-L3-D1-postgresql` | VOICE | DEBUGGING | L3-D1 | LLM | 3 | L3-D1 | 1/1/1 | 4 | 7.172s |
| `m-voice-L3-D2-git` | VOICE | DEBUGGING | L3-D2 | LLM | 3 | L3-D2 | 1/1/1 | 4 | 6.992s |
| `m-voice-L3-D3-javascript` | VOICE | DEBUGGING | L3-D3 | LLM | 3 | L3-D1 | 1/1/1 | 2 | 2.763s |
| `m-voice-L4-D1-docker` | VOICE | DESIGN | L4-D1 | LLM | 3 | L4-D2 | 1/1/1 | 4 | 7.877s |
| `m-voice-L4-D2-java` | VOICE | DESIGN | L4-D2 | LLM | 3 | L4-D2 | 1/1/1 | 3 | 4.255s |
| `m-voice-L4-D3-sql` | VOICE | DESIGN | L4-D3 | LLM | 3 | L4-D3 | 1/1/1 | 2 | 3.059s |
| `m-text-L2-D3-java-autodowngrade` | TEXT | CODING | L2-D3 | Fallback | None | L2-D3 | 0/0/0 | 2 | 3.286s |
| `e2e-intern` | TEXT | DEBUGGING | L3-D1 | LLM | 1 | L3-D1 | 1/1/1 | 10 | 14.975s |
| `e2e-fresher` | TEXT | DEBUGGING | L3-D1 | LLM | 3 | L3-D1 | 1/1/1 | 9 | 11.542s |
| `e2e-junior` | TEXT | DEBUGGING | L3-D2 | LLM | 3 | L3-D2 | 1/1/1 | 9 | 12.318s |
| `e2e-middle` | TEXT | DEBUGGING | L3-D2 | LLM | 3 | L3-D3 | 1/1/1 | 10 | 17.291s |
| `e2e-senior` | TEXT | DEBUGGING | L3-D3 | LLM | 3 | L3-D2 | 1/1/1 | 10 | 19.111s |
