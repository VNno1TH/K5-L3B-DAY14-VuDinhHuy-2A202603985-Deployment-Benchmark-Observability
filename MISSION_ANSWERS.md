# Day 14 Lab - Mission Answers

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns tìm thấy trong `01-localhost-vs-production/develop/app.py`

1. **Hardcode secrets trong source code (`app.py` dòng 17–18):**
   - `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `DATABASE_URL = "postgresql://admin:password123@localhost:5432/mydb"`.
   - Khi push code lên Git/GitHub, secret bị lộ ngay lập tức (kể cả trong lịch sử commit dù sau đó có xóa), đồng thời không thể tách cấu hình giữa dev/staging/production.
2. **Hardcode cấu hình ứng dụng trong code (`app.py` dòng 21–22):**
   - `DEBUG = True`, `MAX_TOKENS = 500` viết cứng thay vì đọc từ biến môi trường.
3. **Dùng `print()` để log và làm lộ secret ra stdout (`app.py` dòng 33–34, 38):**
   - `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` vừa in secret ra log, vừa không có cấu trúc JSON/timestamp/level nên khó lọc và phân tích trên các hệ thống log aggregator (Loki, Datadog, Cloud Logging).
4. **Không có health check / readiness endpoint (`app.py` không có `/health`, `/ready`):**
   - Thử gọi `GET /health` trả về `404 Not Found`. Khi triển khai lên cloud hoặc chạy sau load balancer, platform không có cách kiểm tra process còn sống hay đã sẵn sàng nhận traffic để tự động restart hoặc điều phối request.
5. **Bind `host="localhost"`, hardcode `port=8000` và bật `reload=True` (`app.py` dòng 49–54):**
   - `host="localhost"` (`127.0.0.1`) chỉ nhận kết nối từ chính máy đó, trong container Docker hoặc cloud sẽ không nhận được traffic từ bên ngoài.
   - `port=8000` cố định bỏ qua biến `PORT` do Railway/Render/Cloud Run cấp.
   - `reload=True` tiêu tốn tài nguyên theo dõi file và không an toàn ở môi trường production.
6. **Không quản lý lifecycle / graceful shutdown (`app.py`):**
   - Không có `lifespan` hay xử lý tín hiệu `SIGTERM`; khi platform dừng hoặc deploy phiên bản mới, các request đang xử lý có nguy cơ bị cắt ngang đột ngột.

**Ví dụ anti-pattern đã được sửa trong `01-localhost-vs-production/production/`:**
- **Config & Secrets:** Thay vì hardcode `OPENAI_API_KEY = "sk-..."` (`develop/app.py:17`) và `port=8000` (`develop/app.py:52`), `production/config.py:17-35` dùng `os.getenv(...)` (ví dụ `port: int = field(default_factory=lambda: int(os.getenv("PORT", "8000")))` và `openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))`), kết hợp `validate()` kiểm tra bắt buộc `AGENT_API_KEY` khi `ENVIRONMENT == "production"` (`production/config.py:42-43`).
- **Health check & Graceful shutdown:** `production/app.py` bổ sung `GET /health` (dòng 135–149), `GET /ready` (dòng 152–161) và `lifespan` + `signal.signal(signal.SIGTERM, handle_sigterm)` (dòng 39–67, 180–189).

---

### Exercise 1.2: Kết quả chạy và gọi thử bản `develop`

Chạy `python app.py` trong `01-localhost-vs-production/develop/` và kiểm tra các endpoint:

```bash
curl -s -i "http://localhost:8000/"
curl -s -i -X POST "http://localhost:8000/ask?question=Hello"
curl -s -i "http://localhost:8000/health"
```

Kết quả thực tế thu được:

```text
GET /: 200 {"message":"Hello! Agent is running on my machine :)"}
POST /ask?question=Hello: 200 {"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
GET /health: 404 {"detail":"Not Found"}
```

Log của server `develop` khi chạy (cho thấy bật reloader và in cả API key ra stdout):

```text
INFO:     Uvicorn running on http://localhost:8000 (Press CTRL+C to quit)
INFO:     Started reloader process [25] using WatchFiles
Starting agent on localhost:8000...
INFO:     127.0.0.1:58810 - "GET / HTTP/1.1" 200 OK
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this
```

Kết quả chạy thử bản `production` (`01-localhost-vs-production/production/app.py`) để đối chiếu:

```text
GET /health: 200 {"status":"ok","uptime_seconds":0.3,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T07:34:49.334852+00:00"}
GET /ready: 200 {"ready":true}
POST /ask (JSON): 200 {"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","model":"gpt-4o-mini"}
```

---

### Exercise 1.3: Bảng so sánh Develop vs Production

| Feature | Develop (`develop/app.py`) | Production (`production/app.py` + `config.py`) | Tại sao quan trọng? |
| --- | --- | --- | --- |
| **Config & Secrets** | Hardcode `OPENAI_API_KEY`, `DATABASE_URL`, `DEBUG=True` trong code | Đọc từ biến môi trường qua `os.getenv()` trong `Settings`, có `validate()` fail-fast khi production thiếu `AGENT_API_KEY` | Tránh lộ secret lên Git; cho phép dùng cùng 1 codebase/image cho nhiều môi trường (dev, staging, prod) chỉ bằng cách đổi env vars |
| **Host & Port** | Cố định `host="localhost"`, `port=8000`, `reload=True` | `host=0.0.0.0` và `port` lấy từ `PORT` env var, `reload` chỉ bật khi `DEBUG=true` | Container và cloud (Railway, Render, Cloud Run) inject động `PORT` và yêu cầu bind `0.0.0.0` để nhận traffic từ bên ngoài |
| **Health & Readiness** | Không có `/health`, `/ready` (`GET /health` trả 404) | Có `GET /health` (liveness) và `GET /ready` (readiness trả 503 nếu chưa sẵn sàng) | Platform dựa vào `/health` để tự restart container lỗi; load balancer dựa vào `/ready` để chỉ route traffic khi app sẵn sàng |
| **Logging** | `print("[DEBUG] ...")`, in trực tiếp secret ra log | `logging` với format JSON, không log secrets, ghi `event`, `question_length`, `response_length` | Structured JSON logs dễ parse, truy vấn và tạo cảnh báo trên hệ thống monitoring mà không làm rò rỉ thông tin nhạy cảm |
| **Shutdown** | Tắt đột ngột, không có lifecycle hook | Có `lifespan` (startup/shutdown) và đăng ký `SIGTERM` handler để hoàn thành request đang chạy | Khi scale down hoặc rolling deploy, server không cắt ngang request in-flight của người dùng và đóng kết nối sạch sẽ |
| **API Input & CORS** | Nhận `question` qua query string, không có CORS config | Nhận JSON body qua `POST /ask`, validate input (422 nếu thiếu), cấu hình `CORSMiddleware` | Chuẩn hóa API contract, kiểm soát nguồn gốc gọi API từ trình duyệt và từ chối sớm request không hợp lệ |

---

## Part 2: Docker

### Exercise 2.1: Trả lời các câu hỏi về `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11` (chứa Debian OS đầy đủ + Python 3.11 runtime + nhiều build tools đi kèm, dung lượng rất lớn ~1 GB+).
2. **Working directory:** `/app` (`WORKDIR /app` — mọi lệnh `COPY`, `RUN`, `CMD` sau đó thực thi tương đối trong thư mục này bên trong container).
3. **Tại sao `COPY requirements.txt` trước `COPY . .`?**
   - Docker build theo từng layer và cache theo thứ tự từ trên xuống dưới. Nếu một layer thay đổi, toàn bộ layer phía sau bị mất cache (cache invalidation) và phải build lại.
   - `requirements.txt` ít thay đổi hơn source code (`app.py`). Khi copy `requirements.txt` và chạy `pip install` trước, nếu chỉ sửa code Python mà không đổi dependencies thì Docker dùng lại cache layer đã cài sẵn packages → rebuild rất nhanh.
4. **`CMD` vs `ENTRYPOINT` khác nhau thế nào?**
   - `CMD` định nghĩa câu lệnh mặc định khi chạy container và **dễ dàng bị ghi đè** bởi tham số truyền sau tên image trong `docker run <image> <command>`.
   - `ENTRYPOINT` cố định file/lệnh thực thi chính của container; các tham số truyền ở `docker run` (hoặc ở `CMD`) sẽ được nối vào làm đối số cho `ENTRYPOINT` (muốn đổi hẳn phải dùng `--entrypoint`).

---

### Exercise 2.2: Build và chạy container `my-agent:develop`

Build từ thư mục gốc của repo:

```bash
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker run -d --rm --name test-dev -p 8000:8000 my-agent:develop
```

Kết quả gọi container (lưu ý bản `develop` nhận `question` qua query param):

```text
$ curl -s -i http://localhost:8000/health
HTTP/1.1 200 OK
server: uvicorn
content-type: application/json

{"status":"ok","uptime_seconds":0.4,"container":true}

$ curl -s -i -X POST "http://localhost:8000/ask?question=What%20is%20Docker%3F"
HTTP/1.1 200 OK
server: uvicorn
content-type: application/json

{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

---

### Exercise 2.3: Multi-stage build & so sánh kích thước image

**Phân tích `02-docker/production/Dockerfile`:**
- **Stage 1 (`builder`, `FROM python:3.11-slim AS builder`):** Cài trình biên dịch (`gcc`, `libpq-dev`) và chạy `pip install --no-cache-dir --user -r requirements.txt` để cài các package vào `/root/.local`.
- **Stage 2 (`runtime`, `FROM python:3.11-slim AS runtime`):** Tạo non-root user `appuser`, chỉ `COPY --from=builder /root/.local /home/appuser/.local` cùng `main.py` và `utils/mock_llm.py`, bổ sung `HEALTHCHECK` và chạy `uvicorn` dưới quyền `appuser`.
- **Vì sao image nhỏ hơn?** Loại bỏ hoàn toàn base image `python:3.11` nặng nề, cũng như bỏ hết compiler (`gcc`), header (`libpq-dev`), cache tải package từ stage `builder` khỏi image cuối cùng → gọn nhẹ hơn và giảm bề mặt tấn công bảo mật.

**Kết quả đo thực tế bằng `docker images` và `docker image inspect`:**

```text
REPOSITORY   TAG        SIZE
my-agent     develop    1.67GB   (1,667,783,941 bytes ≈ 1,590.5 MiB)
my-agent     advanced   240MB    (239,811,455 bytes ≈ 228.7 MiB)
```

- **Develop:** 1,667.8 MB (1.67 GB)
- **Production (multi-stage):** 239.8 MB (240 MB)
- **Chênh lệch:** giảm **85.6%** (nhẹ hơn ~1,428 MB / gần 7 lần).

---

### Exercise 2.4: Docker Compose stack & kiểm tra qua Nginx

**Sơ đồ kiến trúc các service trong `02-docker/production/docker-compose.yml` (network `internal`):**

```text
Client (HTTP :80 / :443)
   │
   ▼
┌──────────────────────────────┐
│ nginx (nginx:alpine)         │  Reverse proxy, rate limit 10r/s, security headers
└──────────────┬───────────────┘
               │ proxy_pass http://agent:8000
               ▼
┌──────────────────────────────┐
│ agent (runtime stage :8000)  │  FastAPI app (uvicorn --workers 2, non-root)
└──────┬───────────────┬───────┘
       │               │
       │ REDIS_URL     │ QDRANT_URL
       ▼               ▼
┌─────────────┐ ┌──────────────┐
│ redis :6379 │ │ qdrant :6333 │
│ (cache/RL)  │ │ (vector DB)  │
└─────────────┘ └──────────────┘
```

- `nginx` là cửa ngõ duy nhất mở port `80`/`443` ra host; `agent`, `redis`, `qdrant` nằm hoàn toàn trong bridge network `internal`.
- `agent` phụ thuộc `redis` và `qdrant` ở trạng thái `service_healthy` (`depends_on` + `condition: service_healthy`) trước khi khởi chạy, giao tiếp qua Docker DNS (`redis://redis:6379/0` và `http://qdrant:6333`).

**Kết quả test thực tế qua Nginx (`http://localhost`):**

```text
$ curl -s -i http://localhost/health
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"status":"ok","uptime_seconds":2.6,"version":"2.0.0","timestamp":"2026-11-26T08:05:23.148577"}

$ curl -s -i -X POST http://localhost/ask -H "Content-Type: application/json" -d '{"question": "Explain microservices"}'
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

---

## Part 3: Cloud Deployment

### Exercise 3.1 / 3.2: Deploy Agent Part 6 lên Render

- **Nền tảng chính:** Render (`Web Service` với `Root Directory = 06-lab-complete`, `Runtime = Docker`, kèm `Render Key Value` Redis miễn phí). *(Ghi chú: đã cài Railway CLI và kiểm tra trước đó nhưng workspace miễn phí trên Railway bị giới hạn bởi nền tảng, nên chuyển sang Render theo hướng dẫn trong README/RULES).*
- **Public URL:** `https://day14-production-agent-zb57.onrender.com`
- **Biến môi trường cấu hình trên Dashboard:** `ENVIRONMENT=production`, `REDIS_URL` (Internal Key Value URL), `AGENT_API_KEY` (secret không lưu trong Git), `RATE_LIMIT_PER_MINUTE=10`, `DAILY_BUDGET_USD=1.0`, và `PORT` do Render cấp tự động.
- **Screenshots:** `screenshots/dashboard.png`, `screenshots/running.png`, `screenshots/test.png` (chi tiết lệnh kiểm tra trong `DEPLOYMENT.md`).

**Kết quả kiểm tra URL public thực tế:**

```text
$ curl -sS -i "https://day14-production-agent-zb57.onrender.com/health"
HTTP/2 200
content-type: application/json
{"status":"ok","environment":"production"}

$ curl -sS -i "https://day14-production-agent-zb57.onrender.com/ready"
HTTP/2 200
content-type: application/json
{"status":"ready"}

$ curl -sS -i -X POST "https://day14-production-agent-zb57.onrender.com/ask" -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/2 401
content-type: application/json
{"detail":"Invalid or missing API key"}
```

*(Lệnh thứ 4 gửi kèm `-H "X-API-Key: $AGENT_API_KEY"` trả về `200` sau khi xác thực thành công với key cấu hình trên Render).*

### So sánh `railway.toml` với `render.yaml`

| Tiêu chí | `railway.toml` | `render.yaml` |
| --- | --- | --- |
| **Định dạng & phạm vi** | TOML, cấu hình **cho 1 service đơn lẻ** gắn trực tiếp với thư mục đó (`[build]`, `[deploy]`). | YAML (Blueprint / Infrastructure as Code), mô tả **toàn bộ stack nhiều service** (`web`, `redis`,...) trong cùng 1 file. |
| **Build & Runtime** | Khai báo ngắn gọn `builder = "DOCKERFILE"` (hoặc `"NIXPACKS"`), `dockerfilePath`, `startCommand`. | Khai báo chi tiết từng service: `type: web`, `runtime: docker` hoặc `python`, `region`, `plan`, `buildCommand`, `startCommand`, `autoDeploy`. |
| **Healthcheck & Restart** | `healthcheckPath = "/health"`, `healthcheckTimeout`, `restartPolicyType = "ON_FAILURE"`, `restartPolicyMaxRetries`. | `healthCheckPath: /health` trên service web; nền tảng tự quản lý restart theo healthcheck. |
| **Quản lý biến môi trường & Redis** | Không khai báo trực tiếp Redis hay secret trong file TOML; biến môi trường và Redis được tạo qua CLI (`railway variables set`, `railway add`) hoặc Dashboard (`${{Redis.REDIS_URL}}`). | Khai báo `envVars` ngay trong YAML với cơ chế an toàn cho secret (`generateValue: true` hoặc `sync: false`) và liên kết `REDIS_URL` trực tiếp từ service Redis cùng file qua `fromService`. |
| **Vì sao khác nhau?** | Triết lý của Railway ưu tiên quy trình nhanh gọn theo từng service (`railway up`), tự động phát hiện cấu hình và ghép service trên Dashboard/CLI. | Triết lý của Render Blueprint hướng tới IaC đồng bộ từ Git, chỉ cần connect repo là dựng lại toàn bộ hạ tầng (app + Redis + env). |

### Exercise 3.3: Pipeline CI/CD GCP Cloud Run (`03-cloud-deployment/production-cloud-run/`)

Đọc `cloudbuild.yaml` và `service.yaml`, pipeline CI/CD tự động khi push lên nhánh `main` đi qua 4 bước tuần tự:
1. **`test`:** Chạy container `python:3.11-slim`, cài `requirements.txt` cùng `pytest` và chạy toàn bộ unit test (`pytest tests/ -v`).
2. **`build`:** Sau khi test pass (`waitFor: [test]`), dùng `gcr.io/cloud-builders/docker` build image gắn tag `$COMMIT_SHA` và `latest` (tận dụng `--cache-from` để dùng layer cache).
3. **`push`:** Đẩy các image vừa build lên Google Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **`deploy`:** Dùng `gcloud run deploy` triển khai image `$COMMIT_SHA` lên Cloud Run (`asia-southeast1`, `min-instances=1` tránh cold start, `max-instances=10`, `512Mi` RAM, lấy secret từ Google Secret Manager). Ngoài ra `service.yaml` định nghĩa cấu hình Knative Service IaC (concurrency 80 req/instance, `livenessProbe` `/health` và `startupProbe` `/ready`).

---

## Part 4: API Security

### Exercise 4.1: API Key Authentication (`04-api-gateway/develop/app.py`)

- **API key được kiểm tra ở đâu?**
  - Biến `API_KEY = os.getenv("AGENT_API_KEY", "demo-key-change-in-production")` (dòng 35) và `api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)` (dòng 36).
  - Hàm dependency `verify_api_key` (dòng 39–54) được gắn vào route `/ask` qua `_key: str = Depends(verify_api_key)` (dòng 70).
- **Điều gì xảy ra nếu thiếu hoặc sai key?**
  - Thiếu header `X-API-Key` → trả về HTTP `401` (`Missing API key. Include header: X-API-Key: <your-key>`).
  - Có header nhưng sai giá trị → trả về HTTP `403` (`Invalid API key.`).
- **Làm sao rotate key mà không gián đoạn?**
  - Hỗ trợ danh sách các key hợp lệ (vd `AGENT_API_KEYS` chứa cả key cũ và key mới trong thời gian chuyển đổi), cập nhật client sang key mới, rồi mới gỡ key cũ khỏi env và restart/reload service.

**Kết quả test thực tế (`AGENT_API_KEY=secret-key-123 python app.py`):**

```text
# Không có key
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 401 Unauthorized
{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

# Sai key
$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: wrong-key" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 403 Forbidden
{"detail":"Invalid API key."}

# Đúng key
$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

---

### Exercise 4.2 & 4.3: JWT Authentication & Rate Limiting (`04-api-gateway/production/`)

**Phân tích luồng JWT (`auth.py`) và Rate Limiter (`rate_limiter.py`):**
- **JWT flow:** Client gửi `username`/`password` tới `POST /auth/token` → server kiểm tra `authenticate_user` và ký JWT HS256 (`sub`, `role`, `iat`, `exp` 60 phút) bằng `JWT_SECRET` → các request tới `/ask` gửi `Authorization: Bearer <token>` để `verify_token` giải mã và xác thực chữ ký mà không cần tra database.
- **Algorithm của Rate Limiter:** **Sliding Window Counter** (trong `rate_limiter.py` bản demo dùng `collections.deque` lưu timestamp trong RAM; lên production đa worker/đa instance phải chuyển sang **Redis sorted set** với `ZREMRANGEBYSCORE`, `ZCARD`, `ZADD`, `EXPIRE`).
- **Giới hạn request/phút:** Tài khoản `user` (`student`) giới hạn **10 requests / 60 giây** (`rate_limiter_user`); tài khoản `admin` (`teacher`) giới hạn **100 requests / 60 giây** (`rate_limiter_admin`).
- **Cách phân quyền / bypass limit cho admin:** Trong `app.py` (dòng 141), server đọc `role` từ payload JWT và chọn `rate_limiter_admin` nếu `role == "admin"`, ngược lại dùng `rate_limiter_user` (hoặc có thể `return` sớm bỏ qua bước check nếu muốn admin không giới hạn).

**Kết quả test thực tế với tài khoản `student` / `demo123` (token đã che):**

```text
# Gọi /ask khi không có JWT → 401
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 401 Unauthorized
{"detail":"Authentication required. Include: Authorization: Bearer <token>"}

# Đăng nhập lấy JWT tại POST /auth/token → 200
HTTP/1.1 200 OK
{"access_token":"eyJhbGciOiJIUzI1...***","token_type":"bearer","expires_in_minutes":60}

# Gửi liên tiếp 12 request với Authorization: Bearer eyJhbGciOiJIUzI1...***
Request  1: HTTP 200 -> {"question":"Test 1","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","usage":{"requests_remaining":9,"budget_remaining_usd":1.6e-05}}
Request  2..9: HTTP 200
Request 10: HTTP 200 -> {"question":"Test 10","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"requests_remaining":0,"budget_remaining_usd":0.000193}}
Request 11: HTTP 429 Too Many Requests (Retry-After: 59) -> {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
Request 12: HTTP 429 Too Many Requests (Retry-After: 59) -> {"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}

# Kiểm tra usage qua GET /me/usage → 200
{"user_id":"student","date":"2026-11-26","requests":10,"input_tokens":40,"output_tokens":312,"cost_usd":0.000193,"budget_usd":1.0,"budget_remaining_usd":0.999807,"budget_used_pct":0.0}
```

---

### Exercise 4.4: Cách triển khai Cost Guard (`04-api-gateway/production/cost_guard.py`)

- **Tại sao cần cả Rate Limit và Cost Guard:** Rate limit chặn gọi quá nhanh (bảo vệ CPU/network/QPS), còn Cost Guard giới hạn **tổng tiền tiêu thụ** (bảo vệ ngân sách LLM API khi một câu hỏi dài hoặc output dài tốn nhiều token dù tần suất gọi thấp).
- **Cơ chế hoạt động trong `cost_guard.py`:**
  1. **Trước khi gọi LLM (`check_budget`):** Kiểm tra tổng chi phí toàn cục (`global_daily_budget_usd = $10/ngày` → vượt trả `503`) và chi phí của user (`daily_budget_usd = $1/ngày` → vượt trả `402 Payment Required`), đồng thời ghi log cảnh báo khi đạt `80%` ngân sách (`warn_at_pct = 0.8`).
  2. **Sau khi gọi LLM (`record_usage`):** Tính chi phí theo số token: `cost = (input_tokens / 1000) * 0.00015 + (output_tokens / 1000) * 0.0006`, cộng dồn vào bản ghi trong ngày.
- **Triển khai cho production (stateless với Redis):** Thay `_records` in-memory bằng key trong Redis theo chu kỳ (vd `budget:daily:{user_id}:{YYYY-MM-DD}` hoặc `budget:{user_id}:{YYYY-MM}`), đọc bằng `GET` trước khi gọi LLM, cộng dồn nguyên tử bằng `INCRBYFLOAT` sau khi gọi LLM và đặt `EXPIRE` (vd 2 ngày cho daily hoặc 32 ngày cho monthly) để tự reset sang chu kỳ mới.

---

## Part 5: Scaling & Reliability

### Exercise 5.1: Health Check (`/health`) vs Readiness Check (`/ready`)

- **Liveness probe (`GET /health`):** Trả lời câu hỏi *"process/container còn sống không?"*. Chỉ kiểm tra nội tại process (hoặc trạng thái sống của app) để trả về `200 OK`; **không** phụ thuộc vào Redis/DB bên ngoài, tránh việc Redis chập chờn khiến platform restart hàng loạt container agent. Nếu `/health` fail/timeout → platform restart container.
- **Readiness probe (`GET /ready`):** Trả lời câu hỏi *"instance này đã sẵn sàng nhận traffic chưa?"*. Kiểm tra `_is_ready` và kết nối dependencies (như `redis.ping()`). Nếu chưa khởi động xong, đang shutdown hoặc mất Redis → trả `503 Service Unavailable` để Load Balancer tạm ngừng route traffic tới instance này (nhưng **không** restart container).

**Kết quả test thực tế trên `05-scaling-reliability/develop/app.py`:**

```text
GET /health: 200 {"status":"ok","uptime_seconds":0.4,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:09:20.609031+00:00","checks":{"memory":{"status":"ok","used_percent":37.8}}}
GET /ready: 200 {"ready":true,"in_flight_requests":1}
```

---

### Exercise 5.2: Graceful Shutdown với `SIGTERM`

- Khi container orchestrator (Docker/Kubernetes/Railway) muốn tắt hoặc deploy phiên bản mới, nó gửi tín hiệu **`SIGTERM`** (khác với `SIGKILL` không thể bắt được).
- Trong `05-scaling-reliability/develop/app.py`:
  1. Middleware `track_requests` đếm `_in_flight_requests`.
  2. `uvicorn` nhận `SIGTERM` → ngừng nhận kết nối mới, đợi request đang xử lý hoàn thành (`200 OK`).
  3. `lifespan` chuyển sang pha shutdown: đặt `_is_ready = False`, đợi `_in_flight_requests == 0` (tối đa 30s), đóng tài nguyên rồi thoát với exit code `0`.

**Kết quả test thực tế khi gửi `SIGTERM` ngay lúc `POST /ask?question=Long%20task` đang chạy:**

```text
In-flight POST /ask after SIGTERM: {'status': 200, 'body': '{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}'}
Exit code: 0
```

Log server ghi nhận đầy đủ thứ tự tắt êm:

```text
INFO:     Shutting down
INFO:     127.0.0.1:48028 - "POST /ask?question=Long%20task HTTP/1.1" 200 OK
INFO:     Waiting for application shutdown.
2026-11-26 15:09:23,768 INFO 🔄 Graceful shutdown initiated...
2026-11-26 15:09:23,768 INFO ✅ Shutdown complete
INFO:     Application shutdown complete.
INFO:     Finished server process [26]
2026-11-26 15:09:23,768 INFO Received signal 15 — uvicorn will handle graceful shutdown
```

---

### Exercise 5.3 – 5.5: Stateless Design & Load Balancing (`05-scaling-reliability/production/`)

- **Vì sao state trong RAM bị hỏng khi scale nhiều instance?**
  - Nếu lưu `conversation_history` trong biến dict trên RAM của process, mỗi container `agent` có vùng nhớ riêng. Nginx phân phối request theo round-robin: turn 1 vào `agent-1` (lưu history ở RAM `agent-1`), turn 2 sang `agent-2` sẽ không thấy history cũ.
- **Giải pháp stateless:** Toàn bộ session và lịch sử hội thoại được lưu tập trung trong Redis dưới key `session:{session_id}` (TTL 3600s, giữ 20 message gần nhất), nên bất kỳ instance nào cũng đọc/ghi được cùng một hội thoại.

**Kết quả chạy stack 3 instance + Nginx (:8080) + Redis và chạy `python test_stateless.py`:**

```text
docker compose -p k5-day14-scaling up -d --build --scale agent=3
```

Trạng thái các container (`docker compose -p k5-day14-scaling ps`):

```text
NAME                       SERVICE   STATUS
k5-day14-scaling-agent-1   agent     Up (healthy)
k5-day14-scaling-agent-2   agent     Up (healthy)
k5-day14-scaling-agent-3   agent     Up (healthy)
k5-day14-scaling-nginx-1   nginx     Up (0.0.0.0:8080->80/tcp)
k5-day14-scaling-redis-1   redis     Up (healthy)
```

Output thực tế của `python test_stateless.py`:

```text
============================================================
Stateless Scaling Demo
============================================================

Session ID: b2e6d690-07a9-47d3-b49b-410da7a37d1f

Request 1: [instance-5c51b8]
  Q: What is Docker?
  A: Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!...

Request 2: [instance-f1945c]
  Q: Why do we need containers?
  A: Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ O...

Request 3: [instance-5c51b8]
  Q: What is Kubernetes?
  A: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận....

Request 4: [instance-d1a99a]
  Q: How does load balancing work?
  A: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé....

Request 5: [instance-f1945c]
  Q: What is Redis used for?
  A: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận....

------------------------------------------------------------
Total requests: 5
Instances used: {'instance-d1a99a', 'instance-5c51b8', 'instance-f1945c'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
  [user]: What is Docker?...
  [assistant]: Container là cách đóng gói app để chạy ở mọi nơi. Build once...
  [user]: Why do we need containers?...
  [assistant]: Đây là câu trả lời từ AI agent (mock). Trong production, đây...
  [user]: What is Kubernetes?...
  [assistant]: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã đư...
  [user]: How does load balancing work?...
  [assistant]: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đ...
  [user]: What is Redis used for?...
  [assistant]: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã đư...

✅ Session history preserved across all instances via Redis!
```

- **Giải thích:** 5 request trong cùng một `session_id` được Nginx điều phối lần lượt qua cả 3 instance (`instance-5c51b8`, `instance-f1945c`, `instance-d1a99a`), nhưng khi gọi `GET /chat/{session_id}/history` vẫn còn đầy đủ cả **10 messages** (5 lượt hỏi/đáp) vì state nằm chung ở Redis. Sau khi kiểm tra đã dọn dẹp stack bằng `docker compose -p k5-day14-scaling down -v`.

---

## Part 6: Final Project (`06-lab-complete/`)

### Kết quả kiểm tra `python check_production_ready.py` (chế độ đầy đủ có Docker)

- Image size: **238 MB** (< 500 MB)
- `docker stop`: **exit code 0, 1.3s** (< 10s)
- Kết quả tổng hợp: **43/43 checks passed — PASS 12/12**

```text
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

---

## AI log

| Giai đoạn | Mục đích sử dụng AI | Công cụ / Model | Ghi chú xác minh |
| --- | --- | --- | --- |
| Part 1–5 | Hướng dẫn chạy thử nghiệm, đối chiếu log và tổng hợp câu trả lời vào `MISSION_ANSWERS.md` | Antigravity AI Assistant | Đã tự chạy lệnh trên máy local & Docker để lấy output thực tế |
| Part 6 | Hoàn thiện các `TODO` (`auth.py`, `rate_limiter.py`, `cost_guard.py`, `redis_client.py`, `Dockerfile`, `render.yaml`) và kiểm tra `check_production_ready.py` | Antigravity AI Assistant | Đã xác minh chạy `python check_production_ready.py` đạt `PASS 12/12` (43/43 checks) |
| Part 3 / CP6 | Hỗ trợ debug cấu hình deploy Render (`render.yaml`, `REDIS_URL`, kiểm tra `/health`, `/ready`, `/ask`) | Antigravity AI Assistant | Đã kiểm chứng trực tiếp bằng `curl` tới `https://day14-production-agent-zb57.onrender.com` |
| Part 7 (CP7–CP8) | Thêm metric `agent_question_length_chars`, bổ sung KB cho `mock_llm.py`, sửa `PYTHONUSERBASE` trong `Dockerfile`, chạy Locust/chaos và tổng hợp `BENCHMARK_REPORT.md` | Antigravity AI Assistant | Mọi con số đều đối chiếu trực tiếp từ `reports/*.json`, `benchmark-results/*.csv`, Prometheus & Jaeger |
