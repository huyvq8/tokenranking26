# Cấu hình — cách đọc và quản lý

Repo có nhiều file JSON trong `config/`. Thay vì nhớ từng tên, dùng **hai trục**:

## Trục A — Ai sở hữu / vòng đời

| Loại | Ý nghĩa | Nên đặt ở đâu | Backup / git |
|------|---------|----------------|--------------|
| **U — User / operator** | Bạn chủ động sửa để định hướng bot | `config/*.json` (chính) + `.env` | Commit được (không secrets) hoặc `.gitignore` cho môi trường riêng |
| **S — System runtime** | Worker/dashboard **ghi** hoặc cập nhật theo thời gian | `data/`, `storage/` | Thường **không** commit (hoặc chỉ mẫu) |
| **P — Policy mặc định (repo)** | Mẫu / default từ codebase | `*.example.json`, default trong code | Luôn commit |

**Quy tắc nhanh:** cái gì mô tả **chính sách trading** (ngưỡng, strategy, risk) → thường là **U** trong `config/`. Cái gì là **trạng thái phiên** (snapshot, cooldown, log) → **S** trong `data/` hoặc `storage/`.

## Trục B — Chức năng (domain)

| Domain | File chính trong `config/` | Ghi chú |
|--------|----------------------------|---------|
| **Universe & watchlist** | `universe.active.json`, `correlation_sectors.v1.json` | Overrides tay: `data/manual_watchlist_overrides.json` (**S/U** tùy team) |
| **Risk & sizing** | `risk.active.json`, `candidate_quality.v1.json`, `capital_split.v1.json`, `scale_in.v1.json` | |
| **Profit / exit / edge** | `profit.active.json`, `bot_edge_modes.v1.json`, `entry_timing.v1.json`, `entry_timing.v2.json` | |
| **Strategy** | `strategy.active.json`, `strategy.candidate.json`, `strategy_routing.v1.json`, `strategy_runtime_governance.v1.json`, `regime_strategy.v1.json`, `hedge_strategy.v1.json`, `short_strategy.v1.json` | |
| **Entry gates** | `entry_context_gates.v1.json` | |
| **Mean reversion** | `mr_opportunity.v1.json`, `mr_guardrail_profiles.v1.json`, `mr_experiments.v1.json` | |
| **Brain / thesis** | `brain_v4.v1.json`, `brain_learning.v1.json`, `portfolio_brain.v1.json`, `proposal_governance.v1.json`, `thesis_management.v1.json` | |
| **Observability** | `reject_classification.v1.json`, `reject_log_dedupe.v1.json`, `telegram_signal_dedupe.v1.json` | |
| **Khác** | `promotion_rules.json`, `token_classification.v1.json` | |
| **Thử nghiệm** | `experiments/*.json` | Overlay / A-B |

## Bảng ánh xạ nhanh (file → U / P / và runtime liên quan)

| File `config/` | Gợi ý loại | Runtime / output thường gặp |
|-----------------|------------|-----------------------------|
| `universe.active.json` | U | `data/universe_snapshot.json`, `data/universe_*` (S) |
| `correlation_sectors.v1.json` | U | — |
| `candidate_quality.v1.json` | U | — |
| `profit.active.json` | U | — |
| `risk.active.json` | U | — |
| `strategy.active.json` | U | — |
| `mr_experiments.v1.json` | U | — |
| `entry_timing.v*.json` | U | `storage/entry_cooldown.json` (S) |
| `brain_v4.v1.json` | U | brain state có thể ở `storage/` (S) tùy module |
| `*.example.json` | P | Chỉ làm mẫu; copy → bỏ `.example` |

## Giảm “quá nhiều file” mà không phá code

1. **Không đổi path** trong code ngay — chỉ dùng README này + (nếu cần) checklist deploy.
2. **Gom logic** sau này: một file `config/manifest.v1.json` liệt kê `path`, `domain`, `owner: user|system`, `optional: true|false` — loader đọc manifest (tùy bước refactor).
3. **Merge JSON** theo domain chỉ khi đã có **một** `load_*` tập trung; tránh gộp tay hai file mà hai module vẫn đọc riêng.

## Liên quan ngoài `config/`

| Path | Loại |
|------|------|
| `.env` | U (secrets) |
| `dashboard_overrides.json` | U (runtime UI → worker) |
| `data/*.json(l)` | S |
| `storage/*.json`, `storage/watchlist.txt` | S hoặc U legacy |

---

*Cập nhật: thêm file mới vào bảng domain + cột runtime khi merge PR.*
