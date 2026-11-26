# Benchmark & Observability Report — Day 14

> Mọi con số dưới đây được đo trực tiếp từ các file trong `reports/` và `benchmark-results/`.

**Họ tên:** Vũ Đình Huy (`2A202603985`)
**Ngày chạy:** 2026-11-26
**Môi trường:** Ubuntu (WSL2 Linux), Python 3.11.18, Docker 29.9.2

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
| --- | --- | --- |
| p95 latency `/ask` | `< 500 ms` | Request bình thường mất ~180–225 ms (retrieval + mock LLM); ngưỡng 500 ms đủ chứa jitter và các spike nhẹ nhưng bắt kịp khi tail latency hoặc quá tải concurrency làm chậm 5% request chậm nhất |
| Error rate `/ask` | `< 2.0 %` | Mock LLM có tỷ lệ lỗi upstream mặc định 1%; ngưỡng 2% cho phép nhiễu lỗi ngẫu nhiên trong error budget mà không gây báo động giả (alert fatigue) |
| Accuracy trên golden dataset | `≥ 85 %` (mục tiêu `100%` không regression) | Đảm bảo agent v2 (RAG) trả lời đúng các câu hỏi cốt lõi trước khi merge/deploy, không bị suy giảm chất lượng so với bản baseline |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

Chạy `--requests 300` với các mức `--concurrency` 1, 10, 50, 100 (`reports/load_v2_c*.json`):

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 4.08 | 192.4 | 221.1 | 1700.6 | 1.00% | PASS |
| 10 | 37.60 | 190.5 | 221.3 | 1708.7 | 1.00% | PASS |
| 50 | 112.72 | 200.2 | 257.7 | 1722.6 | 2.00% | PASS |
| 100 | 74.76 | 379.3 | 3215.1 | 3589.6 | 0.33% | FAIL |

**Nhận xét:** RPS **không** tăng tuyến tính theo concurrency.
- Từ concurrency 1 → 10 → 50, RPS tăng mạnh (`4.08` → `37.60` → `112.72` req/s) nhờ xử lý I/O bất đồng bộ (`async/await`), trong khi `p95` chỉ tăng nhẹ lên `257.7 ms`.
- Đến concurrency = 100, RPS **giảm ngược** còn `74.76` req/s, `p50` tăng gần gấp đôi lên `379.3 ms` và `p95` vọt lên `3215.1 ms` (vi phạm SLO 500 ms) do vượt điểm bão hòa của 1 process uvicorn (nghẽn event loop, hàng đợi kết nối và chi phí context-switch coroutine tăng cao).

### 2.2 Tail latency

Chạy `--requests 300 --concurrency 20` khi thay đổi `MOCK_SLOW_RATE` (`reports/load_v2_slow_*.json`):

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
| --- | --- | --- | --- |
| 0 | 188.7 | 218.5 | 222.7 |
| 0.03 (mặc định) | 237.3 | 219.8 | 1715.0 |
| 0.1 | 308.5 | 1676.3 | 1701.4 |

**Nhận xét:**
- **p99 và p95** nhạy nhất với request chậm: ở `MOCK_SLOW_RATE=0.03` (3% request chậm), `avg` chỉ tăng từ `188.7 ms` lên `237.3 ms` (+48.6 ms) và `p95` gần như đứng yên (`219.8 ms`), nhưng `p99` nhảy vọt lên `1715.0 ms` (gấp ~7.7 lần). Khi tăng lên `0.1` (10% request chậm > ngưỡng 5%), cả `p95` (`1676.3 ms`) và `p99` (`1701.4 ms`) đều vượt xa SLO 500 ms trong khi `avg` mới là `308.5 ms` (vẫn dưới 500 ms!).
- **Vì sao SLO không nên đặt theo average:** Average bị kéo xuống bởi 90–97% request nhanh nên **che giấu** hoàn toàn trải nghiệm của nhóm người dùng bị chậm gần 2 giây. Đặt SLO theo `p95`/`p99` mới kiểm soát được tail latency.

### 2.3 Instrument metrics (`Exercise 7.1`)

- Đã thêm Histogram `agent_question_length_chars` (`buckets=(20, 50, 100, 200, 500, 1000, 2000)`) vào `06-lab-complete/benchmark-observability/develop/app.py`.
- Ví dụ thực tế đọc từ `GET /metrics`:
  - **Counter:** `http_requests_total{method="POST",route="/ask",status="200"} 23.0`
  - **Gauge:** `agent_in_flight_requests 0.0`, `agent_info{model="mock-llm-small",version="v2"} 1.0`
  - **Histogram:** `agent_question_length_chars_bucket{le="50.0"} 16.0`, `http_request_duration_seconds_bucket{le="0.2",...}`
- **Vì sao `observe_requests` dùng `route.path` (`unmatched`) thay vì `request.url.path`?** Nếu bot quét hàng nghìn URL lạ (`/wp-admin`, `/.env`, `/a1b2c3`...), dùng URL thật làm label sẽ gây bùng nổ cardinality (hàng nghìn/triệu time series mới), làm Prometheus tốn RAM và chậm truy vấn.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
| --- | --- | --- | --- |
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100.0% (23/23) |
| Avg tokens / câu | 56.7 | 109.1 | 113.7 |
| Tổng cost (USD) | $0.000399 | $0.000762 | $0.000790 |
| Cost / câu đúng (USD) | $0.00039915 | $0.00003627 | $0.00003436 |
| Quality gate | FAIL | PASS | PASS |

**Những câu v2 trả lời sai ban đầu và cách sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
| --- | --- | --- |
| `security-02` | `token`, `hết hạn`, `chữ ký` | Thêm entry `(["jwt"], "API key là chuỗi bí mật cố định, không tự hết hạn. JWT là token có chữ ký số, chứa thông tin user và thời điểm hết hạn; server xác minh chữ ký mà không cần tra database.")` vào `KNOWLEDGE_BASE` trong `utils/mock_llm.py` |
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Thêm entry `(["hpa", "kubernetes", "autoscal"], "Kubernetes HPA (Horizontal Pod Autoscaler) scale số pod dựa trên CPU, memory hoặc custom metrics như RPS hay độ dài hàng đợi.")` vào `KNOWLEDGE_BASE` trong `utils/mock_llm.py` |

- Kết quả chạy lại với `--min-accuracy 1.0 --baseline reports/eval_v2.json --out reports/eval_v2_fixed.json`: **23/23 (100.0%)**, cải thiện 2 câu, **0 regression**, Quality gate `✅ PASS` (exit code `0`).

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**
- **Chất lượng:** v2 dùng retrieval (RAG) nâng accuracy từ `4.3%` lên `91.3%` (và `100.0%` sau khi bổ sung KB).
- **Chi phí:** Mỗi câu của v2 tốn gấp ~2 lần token (`113.7` vs `56.7`) nên tổng chi phí tăng từ `$0.000399` lên `$0.000790`, nhưng tính theo **cost / câu đúng** thì v2 rẻ hơn tới **~11.6 lần** (`$0.00003436` so với `$0.00039915`) vì hầu hết câu trả lời của v1 bị sai.
- **Latency:** v2 có `p95` cao hơn nhẹ (`209.5–221.8 ms` so với `186.6 ms` của v1) do thêm bước retrieval (~20 ms) và prompt dài hơn; đánh đổi này hoàn toàn hợp lý.

**Quality gate trong CI (`Exercise 7.3`):**
- Khi chạy thử agent `v1` với `--baseline reports/eval_v2.json --min-accuracy 0.85`, script phát hiện regression ở 20 câu, in `Quality gate: ❌ FAIL` và trả về **exit code `1`**.
- Đã tạo CI workflow `.github/workflows/eval.yml` chạy `eval/run_eval.py --min-accuracy 0.85` trên mỗi Pull Request; khi accuracy dưới ngưỡng hoặc có regression, exit code `1` làm bước CI fail và chặn merge PR.

---

## 4. Observability stack (production)

### 4.1 Screenshot

- [ ] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals)
- [ ] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian)
- [ ] Một trace lỗi trong Jaeger (có event `exception`)
- [ ] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing**

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
| --- | --- | --- | --- | --- |
| A | `MOCK_ERROR_RATE=0.2` | | | |
| B | `MOCK_SLOW_RATE=0.3` | | | |
| C | `LLM_MODEL=mock-llm-large` | | | |
| D | `docker pause` 1 instance | | | |
| E | `AGENT_VERSION=v1` | | | |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

...

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất bạn tìm được:

- `trace_id`: ...
- Tổng thời gian: ... ms
- Span chiếm nhiều thời gian nhất: ... (... ms, ...%)
- Dòng log tương ứng (grep theo `trace_id`):

```json

```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
| --- | --- | --- | --- | --- | --- |
| 1 | | | | | |
| 3 | | | | | |

**Giải thích kết quả:** Scale có cải thiện p95 không? Nút thắt nằm ở đâu?

...

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. ...
  2. ...
  3. ...
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?

...
