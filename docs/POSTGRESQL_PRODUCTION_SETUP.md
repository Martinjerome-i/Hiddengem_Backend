# PostgreSQL Production Setup — Hidden Gem Cafe

---

## 1. Provider Selection (Free-Tier Verification)

| Provider | Storage | Persistence / Expiry | Idle Behavior | Recommendation |
| :--- | :--- | :--- | :--- | :--- |
| **Render Free Postgres** | 1 GB | **Expires 30 days after creation** (deleted after 14-day grace period) | Always on until expiry | **Do NOT use** for persistent production |
| **Supabase Free** | 500 MB | Persistent | **Pauses after 7 days** of zero DB requests (manual unpause) | Acceptable for low-traffic prototypes |
| **Neon Free** | **1 GB** | **Persistent** (no 30-day deletion) | Scales down on idle (auto-wakes on query) | **Recommended Free Option** |

---

## 2. Connection & SSL Configuration

Use `psycopg` v3 with SSL enforced:
```env
DATABASE_URL=postgresql+psycopg://<user>:<password>@<neon-host>/<dbname>?sslmode=require
```

---

## 3. Backup & Restore Instructions

Since free tiers do not include long-retention automated point-in-time backups, run periodic `pg_dump` backups locally or via CI:
```bash
pg_dump "$PRODUCTION_DATABASE_URL" --format=custom --file=hiddengem_backup_$(date +%F).dump
```
Restore to a fresh database:
```bash
pg_restore --clean --if-exists --dbname="$TARGET_DATABASE_URL" hiddengem_backup_YYYY-MM-DD.dump
```
