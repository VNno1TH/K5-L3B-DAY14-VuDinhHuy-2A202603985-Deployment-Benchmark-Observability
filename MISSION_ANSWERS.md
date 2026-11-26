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
