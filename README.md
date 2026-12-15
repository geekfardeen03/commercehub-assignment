# CommerceHub

A Django and Django REST Framework e-commerce platform built around reliable checkout, auditable inventory, and role-based access.

## What is included

- `accounts`: customer registration, JWT/session authentication, profiles, password reset/change, addresses, and roles.
- `catalog`: categories, products, image fields, filtering, search, ordering, and pagination.
- `inventory`: on-hand/reserved stock, locked reservations, audited adjustments, and an immutable movement ledger.
- `cart`: persistent carts and server-calculated coupon discounts.
- `orders`: idempotent checkout, immutable address/price snapshots, status transitions, and history.
- `payments`: simulated payments, refunds, idempotency, and webhook event deduplication.
- `analytics`: database-backed KPIs, sales reports, and CSV export.

Money uses `Decimal`; submitted prices and totals are not trusted. Order creation and inventory changes run in database transactions.

## Run locally from WSL

From the repository root (`~/projects/commercehub`):

```bash
cp -n .env.example .env
```

Edit `.env`: replace `SECRET_KEY` and `PAYMENT_WEBHOOK_SECRET` with random values. Generate them with:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

For local password-reset testing, set `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend`. Reset instructions will be written to the web container log. Configure real SMTP credentials before using email in a hosted environment.

Start the app and apply migrations explicitly:

```bash
docker compose up --build -d
docker compose exec web python manage.py migrate
docker compose exec web python manage.py seed_demo
docker compose exec web python manage.py createsuperuser
```

The Compose stack uses PostgreSQL, Gunicorn, and Nginx. PostgreSQL, static files, and media files use Docker volumes. The health endpoint is `/health/`.

## Pages and API

| Purpose | Local URL |
| --- | --- |
| Storefront | `http://localhost/` |
| Register / sign in | `/register/` / `/login/` |
| Profile and addresses | `/account/` |
| Cart and checkout | `/cart/` |
| Customer orders | `/orders/` |
| Admin dashboard | `/dashboard/` |
| Admin stock adjustments | `/dashboard/inventory/` |
| Django model admin | `/admin/` |
| Interactive API docs | `/api/docs/` |
| OpenAPI schema | `/api/schema/` |

The dashboard is available to `ADMIN`, `SUPER_ADMIN`, and Django superusers. Use a Django superuser for `/admin/`. The admin interface supports product/category/customer/coupon management; order records and payments are read-only there. Make stock changes through the dashboard adjustment form so each adjustment is recorded in the ledger.

API groups are rooted at `/api/auth/`, `/api/catalog/`, `/api/inventory/`, `/api/cart/`, `/api/orders/`, `/api/payments/`, and `/api/analytics/`.

## Data model

```text
Browser / API client
        │
        ▼
      Nginx ──► Gunicorn / Django + DRF
                         │
                         ▼
                    PostgreSQL
              static/media Docker volumes
```

```text
User ──< Address
  ├── 1 Cart ──< CartItem >── Product ──> Category
  ├──< Order ──< OrderItem
  │      └──< OrderStatusHistory
  └──< Payment ──< WebhookEventLog (deduplicated by event ID)

Product ── 1 StockItem ──< StockMovement
Cart ── optional Coupon
```

## Reliability and security decisions

- Checkout recalculates totals, snapshots product/address data, and reserves stock within a transaction. PostgreSQL row locks prevent concurrent checkouts from reserving the same last unit.
- Checkout and payment operations use idempotency keys; webhook events are deduplicated.
- Product and order queries use `select_related`/`prefetch_related`; indexes support active catalogue filters, order status/customer history, and stock movement lookups.
- Customer APIs scope orders, payments, and addresses to their owner. Customer registration always creates a `CUSTOMER`; only a superuser/Super Admin can change a user's role.
- Inventory edits go through the adjustment service and create immutable movement records.
- Webhook requests use an HMAC-SHA256 signature in `X-Webhook-Signature` over the exact request body. Configure a strong `PAYMENT_WEBHOOK_SECRET` in hosted environments. Unsigned callbacks are accepted only in `DEBUG` mode for local simulation.
- Password reset tokens are emailed and are not returned in API responses. Configure SMTP for hosted use.
- For deployment, provide a unique secret, exact `ALLOWED_HOSTS`, HTTPS, secure session/CSRF cookies, HSTS, and trusted CSRF origins. Do not deploy with `DEBUG=True`.
- Enable HSTS for subdomains or browser preload only when every affected hostname is permanently HTTPS.

## Example API calls

Register a customer, then exchange credentials for a JWT:

```bash
curl -X POST http://localhost/api/auth/register/ \
  -H 'Content-Type: application/json' \
  -d '{"username":"demo-customer","email":"demo@example.com","password":"ReplaceThis123!"}'

curl -X POST http://localhost/api/auth/login/ \
  -H 'Content-Type: application/json' \
  -d '{"username":"demo-customer","password":"ReplaceThis123!"}'
```

Browse products without authentication:

```bash
curl 'http://localhost/api/catalog/products/?search=cookware&ordering=price'
```

Use the returned access token with `Authorization: Bearer <access-token>` for cart, address, checkout, and order endpoints. The interactive docs at `/api/docs/` list request schemas and available filters.

## Tests

Run the suite from the source directory:

```bash
cd src
python manage.py test
```

Tests use Django's isolated test database. SQLite is sufficient for most business-flow tests; run the suite against PostgreSQL as well to exercise the actual row-lock behavior.

## Deployment and known limitations

Docker/Nginx configuration is included, but a public deployment URL/provider and a backup/restore procedure are not configured in this repository yet. Before submission, deploy the stack, configure HTTPS and persistent database/media storage, verify backups, then record the public app, dashboard, API, and Swagger URLs.

Payments are simulated; the HMAC scheme is a safe boundary for this demo, not a substitute for provider-specific signature verification and retry handling. Reservation expiry is not scheduled yet. Full analytics are available through the reports API; the dashboard shows a concise daily-sales view.
