# Uptime Monitoring Guide — UptimeRobot Free

---

## 1. Recommended Monitors (UptimeRobot Free)

UptimeRobot Free provides up to 50 monitors at a fixed **5-minute** check interval:

1. **Frontend Availability:** `HTTPS` check on `https://hiddengemcafe.com/` (or Vercel URL).
2. **Backend Liveness:** `HTTPS` check on `https://<render-service>.onrender.com/api/v1/health` (expects HTTP `200`).
3. **Backend + PostgreSQL Readiness (Optional):** `HTTPS` check on `https://<render-service>.onrender.com/api/v1/health/ready` (expects HTTP `200`).

---

## 2. Important Operational Limitations

- **Does NOT guarantee permanent availability or webhook delivery:** HTTP `200` on `/health` only confirms the FastAPI process responded; it does not verify XoftAPI webhook delivery or handset receipt.
- **Does NOT eliminate Render free-tier constraints:** Render Free Web Services spin down after 15 minutes of inactivity and remain subject to Render's 750 free hours/month and 512 MB RAM limits. Do not rely on monitoring pings as a substitute for paid always-on hosting.
