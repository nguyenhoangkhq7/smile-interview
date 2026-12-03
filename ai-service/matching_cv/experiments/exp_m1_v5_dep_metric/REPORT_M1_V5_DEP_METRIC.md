# Báo Cáo Thực Nghiệm Mô-đun 1 — Độ đo Tương đồng Ngữ nghĩa Phụ thuộc (`DepSim v5`)

Chạy **100% local trên CPU** (`0` lời gọi LLM, thời gian `1088.86s`), cùng giao thức khóa `80 train / 20 val / 112 test độc lập (14 JD thật từ resume-ats-score-v1-en)`, `seeds = [42, 102, 202, 302, 402]`.

- **Checkpoint sản phẩm được chọn**: `paper_aligned_hybrid_gnn_v5_dep_metric.pt` (`dep_metric_v5_hybrid`, seed `102`, SHA-256 `bdeaf7fb2b17be94...`, `calibration_status = CALIBRATED`, ngưỡng `no_fit < 0.27`, `good_fit > 0.54`).

## 1. Bảng so sánh tổng quát trên 112 cặp Test độc lập (14 JD thật)

| Cấu hình | Val MAE ↓ (20) | Test MAE ↓ (112) | Test NDCG@5 ↑ (112) | Test Spearman ↑ (112) | NE-82 NDCG@5 ↑ | Asym With-Rel ↑ (30) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| SBERT cosine thuần | 21.18 | 29.66 | 0.6425 | 0.0357 | 0.8535 | — |
| SBERT + Ridge | 12.95 | 21.75 | 0.6514 | 0.0566 | 0.8585 | — |
| Bipartite GNN (ICIT 2025, $w_j$) | 10.09 ± 0.27 | 19.87 ± 1.36 | 0.8349 ± 0.0150 | 0.5347 ± 0.0380 | 0.9223 ± 0.0161 | 42.0% |
| Dep-GNN v4 (MLP readout) | 10.34 ± 0.55 | 20.40 ± 1.18 | 0.8275 ± 0.0052 | 0.5244 ± 0.0246 | 0.9129 ± 0.0086 | 80.0% |
| **DepSim v5 Pure ($\alpha=0.0$)** | 18.29 ± 0.16 | 20.56 ± 0.15 | 0.6817 ± 0.0005 | 0.0803 ± 0.0017 | 0.9098 ± 0.0003 | 100.0% |
| **DepSim v5 Dual-Granularity ($\alpha=0.50$)** | 13.64 ± 0.41 | 20.91 ± 0.52 | 0.7224 ± 0.0264 | 0.2420 ± 0.0757 | 0.9127 ± 0.0052 | 100.0% |

## 2. Phân tích trên 82/112 cặp ATS thật có kỹ năng CV hợp lệ (`cv_edges > 0`)

| Cấu hình | Macro-MAE ↓ (82) | Macro-NDCG@5 ↑ (82) | Macro-Spearman ↑ (82) |
| :--- | :---: | :---: | :---: |
| SBERT cosine thuần | 26.66 | 0.8535 | 0.3858 |
| SBERT + Ridge | 17.41 | 0.8585 | 0.3696 |
| Dep-GNN v4 (MLP readout) | 18.29 ± 0.81 | 0.9129 ± 0.0086 | 0.5366 ± 0.0360 |
| **DepSim v5 Pure ($\alpha=0.0$)** | **16.04 ± 0.22** | 0.9098 ± 0.0003 | 0.4883 ± 0.0126 |
| **DepSim v5 Dual-Granularity ($\alpha=0.50$)** | **17.79 ± 0.56** | **0.9127 ± 0.0052** | **0.5320 ± 0.0055** |

## 3. Bảng Stress-Test Phụ thuộc Kỹ năng trong JD (4 nhóm bài toán)

| Cấu hình | A. Tiên quyết bất đối xứng (30/20) | B. Đồng sử dụng tác vụ (10) | C. Nhóm OR vs AND (20) | D1. Cầu nối ngoài DAG (10) | D2. Chặn nhầm cặp dễ lẫn (10) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| SBERT cosine thuần | 0.0% (đối xứng) | 0.0% | 0.0% | 100.0% | 0.0% |
| Dep-GNN v4 (trước nâng cấp) | 100.0% / 100.0% | 0.0% | 0.0% | 10.0% | 100.0% |
| **DepSim v5 Pure ($\alpha=0.0$)** | 100.0% / 95.0% | 100.0% (+0.275) | 100.0% (+0.378) | 90.0% | 100.0% |
| **DepSim v5 Dual-Granularity ($\alpha=0.50$)** | 100.0% / 98.0% | 100.0% (+0.169) | 100.0% (+0.213) | 90.0% | 100.0% |
