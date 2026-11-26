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

- [x] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals): [`screenshots/grafana-dashboard.png`](screenshots/grafana-dashboard.png)
- [x] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian): [`screenshots/jaeger-slow-trace.png`](screenshots/jaeger-slow-trace.png)
- [x] Một trace lỗi trong Jaeger (có event `exception`): [`screenshots/jaeger-error-trace.png`](screenshots/jaeger-error-trace.png)
- [x] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing**: [`screenshots/prometheus-alert-firing.png`](screenshots/prometheus-alert-firing.png)

**Trả lời Exercise 7.4 (Quan sát Grafana & Nginx):**
1. **p95 và avg & khoảng cách giữa chúng:** Ở trạng thái bình thường (`MOCK_SLOW_RATE=0.03`), `avg` khoảng `~220–240 ms` và `p95` khoảng `~250–290 ms`; khi bật chaos (`MOCK_SLOW_RATE=0.3`), `p95` vọt lên `1.89 s` (`1890 ms`) trong khi `avg` chỉ ở mức `~700–800 ms`. Khoảng cách lớn giữa `p95` và `avg` cho thấy phân phối latency lệch phải (right-skewed / có tail latency): đa số request nhanh kéo `avg` xuống thấp, nhưng 5–30% request chậm khiến trải nghiệm nhóm người dùng ở đuôi phân phối bị trễ gần 2 giây.
2. **Panel "Requests/s theo instance":** Có — trên Grafana ([`screenshots/grafana-dashboard.png`](screenshots/grafana-dashboard.png)), khi cả 2 instance (`172.21.0.2:8000` và `172.21.0.3:8000`) cùng chạy, hai đường RPS chồng khít nhau (~`18 req/s` mỗi instance) nhờ cơ chế round-robin của Nginx `upstream agent_cluster`.
3. **Vì sao input tokens/s thường lớn hơn output tokens/s:** Trong agent `v2` (RAG), mỗi request gửi vào LLM không chỉ có câu hỏi của user mà còn kèm **system prompt + đoạn context lấy từ retrieval**, nên số input token thường lớn hơn output token (câu trả lời ngắn gọn của agent). *(Lưu ý: riêng ở cấu hình `mock-llm-large` hoặc câu trả lời dài hơn context ngắn thì output/input có thể gần nhau hoặc đảo nhẹ tùy độ dài mock response).*
4. **`curl http://localhost:8080/metrics` trả về gì? Vì sao?** Trả về **HTTP `404 Not Found`**. Trong `nginx/nginx.conf`, block `location = /metrics { return 404; }` chủ động chặn truy cập `/metrics` từ bên ngoài; chỉ Prometheus trong mạng Docker nội bộ (`obs_net`) mới scrape trực tiếp `agent:8000/metrics` để tránh lộ thông tin hệ thống, route và lưu lượng ra public.

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
| --- | --- | --- | --- | --- |
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` (`severity: critical`, đo thực tế `19.64%` > ngưỡng `5%`) | ~1 phút 15 giây (`for: 1m` + scrape interval 15s) | `Error rate`, `Requests/s theo status code`, `LLM calls theo kết quả` |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` (`severity: warning`, đo thực tế `p95 = 1.95 s` > ngưỡng `1 s`) | ~2 phút 15 giây (`for: 2m` + scrape interval 15s) | `Latency p95`, `Latency /ask — p50 / p95 / p99` |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` (`severity: warning`, đo thực tế `$44.70/giờ` > ngưỡng `$2/giờ`) | ~2 phút 15 giây (`for: 2m` + scrape interval 15s) | `Cost burn rate (USD/giờ)`, `LLM cost (1h)`, `LLM latency p95 theo model` |
| D | `docker pause` 1 instance | `AgentInstanceDown` (`severity: critical`, `up{job="agent"} == 0`) | ~35–45 giây (`for: 30s` + scrape interval 15s) | `Instances up`, `Requests/s theo instance` |
| E | `AGENT_VERSION=v1` | Không có alert nào firing | — | `Phiên bản đang chạy` (chỉ thấy label `version="v1"`, nhưng Golden Signals vẫn bình thường) |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

Alert hạ tầng/SLO (error rate, latency, CPU, instance up) chỉ phát hiện được lỗi hệ thống chứ không biết câu trả lời của agent đúng hay sai (**silent quality regression**). Trong production, cần kết hợp:
1. **CI Quality Gate trước khi deploy:** Chạy `eval/run_eval.py --min-accuracy 0.85 --baseline reports/eval_v2.json` trong `.github/workflows/eval.yml` để chặn merge/release nếu accuracy tụt hoặc có regression.
2. **Online evaluation & feedback:** Gắn metric `agent_info{version=...}` để đối chiếu khi rollout canary, kết hợp lấy mẫu log/trace chạy LLM-as-a-Judge định kỳ và theo dõi tỷ lệ thumbs-down / fallback của người dùng cuối.

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất bạn tìm được:

- `trace_id`: `6ec3bed8bdda0bf0d4babb40518ca3df` (ví dụ trace lỗi tương ứng để đối chiếu: `8f48bda6b88359fd7d964e432a42a421`, HTTP `503`, `267.6 ms`)
- Tổng thời gian: `1997.84 ms` (span gốc `POST /ask`; dòng log `http_request` ghi `1996.7 ms`)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-large` (`1972.84 ms`, **98.7%** tổng thời gian; `agent.retrieve_context` chỉ mất `20.68 ms`, chiếm `1.0%`)
- Dòng log tương ứng (grep theo `trace_id`):

```json
{"ts": "2026-11-26T15:05:01.781687+00:00", "level": "INFO", "service": "observable-agent", "instance": "4fe9c62f42f2", "event": "http_request", "trace_id": "6ec3bed8bdda0bf0d4babb40518ca3df", "span_id": "1c568bd5720a3b69", "request_id": "e7fe9836e39c", "method": "POST", "route": "/ask", "status": 200, "ms": 1996.7}
```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
| --- | --- | --- | --- | --- | --- |
| 1 | 59.69 (`POST /ask`; Aggregated: 65.83) | 200 | 290 | 1700 | 61 / 7124 (0.86%) |
| 3 | 59.72 (`POST /ask`; Aggregated: 65.76) | 190 | 250 | 1700 | 61 / 7115 (0.86%) |

**Giải thích kết quả:** Scale có cải thiện p95 không? Nút thắt nằm ở đâu?

- Scale từ 1 lên 3 instance chỉ giảm nhẹ `p95` từ `290 ms` xuống `250 ms` (và `p50` từ `200 ms` xuống `190 ms`), trong khi RPS gần như giữ nguyên (`59.69` vs `59.72` req/s) và `p99` vẫn là `1700 ms`.
- **Nút thắt nằm ở thời gian chờ I/O của mock LLM (`asyncio.sleep`) và `wait_time` cố định phía Locust (`100 users` gửi ở tốc độ ~60 RPS):** Mỗi coroutine FastAPI xử lý I/O bất đồng bộ rất nhẹ nên 1 instance đã dư sức phục vụ 60 RPS mà chưa chạm ngưỡng bão hòa CPU/event loop (như đã đo ở mục 2.1, 1 process chịu được tới >110 RPS ở concurrency 50). Do đó, phần lớn độ trễ (`~190 ms` bình thường và `~1700 ms` tail latency) đến từ upstream mock LLM chứ không phải CPU của agent; thêm instance chỉ giảm nhẹ nhiễu queueing ở `p95` chứ không thể rút ngắn thời gian chờ LLM hay cải thiện `p99`.

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. **Average che giấu tail latency:** Chỉ 3–10% request chậm đã đẩy `p99`/`p95` vượt 1.6 giây trong khi `avg` vẫn dưới 310 ms, nên SLO bắt buộc phải đặt theo `p95`/`p99`.
  2. **Observability cần đủ 3 trụ cột (Metrics + Traces + Structured Logs):** Prometheus & Grafana phát hiện *khi nào* hệ thống bất thường (Golden Signals + Alert), Jaeger trace chỉ ra *bước nào* chậm (`chat mock-llm` chiếm 98.7%), còn JSON log gắn `trace_id` giúp grep chi tiết request cụ thể.
  3. **Hạ tầng tốt không thay thế được Quality Gate:** Alert hạ tầng không phát hiện được model/prompt regression (`AGENT_VERSION=v1`); cần eval tự động (`run_eval.py`) chặn trên CI trước khi deploy.
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?
  - **Metrics:** Tỷ lệ cache hit (Redis), số request bị rate-limit (`429`) hoặc vượt budget (`402`), phân bố độ dài context/retrieval score, và token usage theo từng `user_id`/tenant.
  - **Alerts:** Alert khi Redis readiness fail / latency Redis tăng cao, alert khi tỷ lệ `429`/`402` tăng đột biến (dấu hiệu bị abuse hoặc budget sắp cạn), và alert chất lượng dựa trên online eval / user feedback tụt dưới ngưỡng SLO.
