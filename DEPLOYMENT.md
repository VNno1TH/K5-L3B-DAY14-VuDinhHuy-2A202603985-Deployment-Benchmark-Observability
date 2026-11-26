# Deployment Information

## Public URL
https://day14-production-agent-zb57.onrender.com

## Platform
Render (Web Service — Docker runtime, kết nối Render Key Value / Redis nội bộ)

## Test Commands

### Health & Readiness Check
```bash
curl -sS -o /dev/null -w '%{http_code}\n' "https://day14-production-agent-zb57.onrender.com/health"
# Expected: 200 ({"status":"ok","environment":"production"})

curl -sS -o /dev/null -w '%{http_code}\n' "https://day14-production-agent-zb57.onrender.com/ready"
# Expected: 200 ({"status":"ready"})
```

### API Test (without key → 401)
```bash
curl -sS -o /dev/null -w '%{http_code}\n' \
  -X POST "https://day14-production-agent-zb57.onrender.com/ask" \
  -H "Content-Type: application/json" \
  -d '{"question": "Hello"}'
# Expected: 401
```

### API Test (with authentication → 200)
```bash
curl -sS -o /dev/null -w '%{http_code}\n' \
  -X POST "https://day14-production-agent-zb57.onrender.com/ask" \
  -H "X-API-Key: YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
# Expected: 200
```

## Environment Variables Set
- `PORT` (Render cấp tự động cho Web Service)
- `ENVIRONMENT` (`production`)
- `REDIS_URL` (Internal Render Key Value / Redis URL)
- `AGENT_API_KEY` (Secret đặt trên Render Dashboard, không lưu trong code/Git)
- `RATE_LIMIT_PER_MINUTE` (`10`)
- `DAILY_BUDGET_USD` (`1.0`)

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
