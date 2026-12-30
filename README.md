# Notification Dispatch Service — Travel

Queue-backed notification dispatch API built with FastAPI, SQLAlchemy, Alembic, and SQLite for a boutique travel agency. It sends Email, SMS, and WhatsApp notifications from templates with per-channel rate limiting, exponential backoff retries, dead-letter handling, and full state-change audit logging.

## Features
- **Templates:** Create and list templates for `email`, `sms`, and `whatsapp` with dynamic `{placeholder}` rendering.
- **Job Queue & Retries:** DB-backed notification queue with exponential backoff (`2^attempts` seconds).
- **Per-Channel Rate Limiting:** Sliding 60-second window limits (`email: 10/min`, `sms: 3/min`, `whatsapp: 5/min`).
- **Dead-Letter Handling:** Notifications reaching `max_attempts` move to `dead_letter` and can be manually requeued.
- **Audit Logging:** Every status change records `actor`, `changed_at`, `previous_status`, and `new_status`.
- **Auth, Pagination & Consistent Errors:** API key protection via `x-api-key` header, paginated listing, and unified error JSON format.
- **OpenAPI / Swagger Docs:** Auto-generated interactive docs at `/docs`.

## Setup & Run

1. **Create and activate virtual environment**
   ```powershell
   python -m venv venv
   venv\Scripts\activate
