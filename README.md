# Shell Trade

Shell Trade is a React wallet and trading app with a Django JSON API. Customers can request deposits and withdrawals, trade crypto and gift cards, and pay Nigerian airtime, data, TV, and electricity bills. Supabase supplies sign-in, PostgreSQL, and realtime updates.

[Local development](#local-development) · [Configuration](#configuration) · [API reference](#api-reference) · [Production deployment](#production-deployment) · [Testing](#testing) · [Troubleshooting](#troubleshooting)

## How a transaction moves through the app

1. The customer signs in with Supabase Auth. React reads the session and sends its access token to Django on protected requests.
2. Django verifies the token with the configured Supabase project. The verified user ID determines which wallet, cards, and transactions the request can access.
3. Django writes financial changes through a PostgreSQL connection to the same project. Wallet reservations, purchase records, and inventory changes use database transactions. Providers supply market prices, exchange rates, or bill fulfillment.
4. The dashboard reads balances and history through Supabase under row-level security. Realtime subscriptions pick up wallet and transaction changes. Provider payments settle through a VTpass response or requery. Staff review manual transactions at `/admin/transactions`.

| Where to work | What lives there |
| --- | --- |
| [frontend/src](frontend/src) | React routes, screens, service forms, and hooks for authentication and realtime updates |
| [frontend/src/apis](frontend/src/apis) | The browser’s Django client, transaction retry keys, and service-specific calls |
| [backend/api/urls.py](backend/api/urls.py) | Complete HTTP route list |
| [backend/api](backend/api) | Authentication and retry receipts in `common.py`, wallet arithmetic in `ledger.py`, external HTTP clients in `providers.py`, and request handlers in `accounts.py`, `cards.py`, and `services.py` |
| [frontend/supabase/migrations](frontend/supabase/migrations) | Versioned schema, signup triggers, access policies, and realtime publication changes. Apply these with the Supabase CLI. |
| [backend/test_integration.py](backend/test_integration.py) | API tests against PostgreSQL and the actual migration files |

## Local development

Use Python 3.12 or newer, Node.js with npm (Node 24 is a tested option), and a Supabase development project. A separate development project lets you test signup and wallet operations with test balances. Install the Supabase CLI for the database steps. Commands below start from the repository root unless another directory is specified.

### 1. Prepare Supabase

From `frontend/`, link the development project, inspect the migration history, and apply pending migrations. Substitute your own project reference. For an existing project, resolve any difference between its recorded migration history and this repository before applying changes. [Supabase environment guide](https://supabase.com/docs/guides/deployment/managing-environments)

```sh
supabase login
supabase link --project-ref YOUR_DEV_PROJECT_REF
supabase migration list
supabase db push --dry-run
supabase db push
```

In Supabase Auth, allow `http://localhost:8080/dashboard` as a redirect URL. The signup confirmation and OAuth flows return to that route. Enable the sign-in providers you plan to test. A signup trigger creates the profile and wallet for a new user. For a fully local Supabase stack, run `supabase start` from `frontend/` with Docker running, then use the local API URL, public key, and database URL reported by `supabase status`.

### 2. Start Django

In one terminal, from `backend/`, create a virtual environment and copy the settings template. The following commands use PowerShell.

```powershell
python -m venv .venv
Copy-Item .env.example .env
.\.venv\Scripts\python -m pip install -r requirements.txt
```

On macOS or Linux, use `python3 -m venv .venv`, `cp .env.example .env`, and `.venv/bin/python` as the interpreter. Fill in `backend/.env` using the configuration table below. Then run the checks and server with that interpreter.

```powershell
.\.venv\Scripts\python manage.py check
.\.venv\Scripts\python manage.py runserver 127.0.0.1:8000
```

### 3. Start React

In a second terminal, from `frontend/`, copy `.env.example` to `.env`, fill in the two public Supabase values, and run:

```sh
npm ci
npm run dev
```

Open `http://localhost:8080`. Vite proxies `/api/*` to Django on port 8000. Open `http://localhost:8080/api/health` and expect `{"success":true,"status":"ok"}`. Then sign in and open the wallet to check authentication and database access. Health alone only checks that Django can answer a request.

## Configuration

| Location | Variable | Purpose |
| --- | --- | --- |
| Frontend build | `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` | Public project URL and browser key. Rebuild the frontend after changing these. |
| Django runtime | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | The same project and public key. Django calls its Auth API to verify the user. |
| Django runtime | `DATABASE_URL` | PostgreSQL connection string for that project. Use a server-side role with the required access to the public ledger and `sheltrade_private`. Use the host’s TLS connection settings. |
| Django runtime | `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` | Set a stable secret in production. List hostnames that reach Django, comma-separated without spaces, schemes, or paths. |
| VTpass | `VTPASS_BASE_URL`, `VTPASS_API_KEY`, `VTPASS_PUBLIC_KEY`, `VTPASS_SECRET_KEY` | The default URL is `https://sandbox.vtpass.com/api`. Use credentials for the chosen environment. Reads use the public key and payment requests use the secret key. |
| VTpass | `VTPASS_CASHBACK_PERCENT` | Percentage credited after confirmed delivery. Defaults to 5 and accepts 0–100. |
| ExchangeRate-API | `EXCHANGE_RATE_API_KEY` | USD-based exchange rates for display and conversion between a service currency and wallet currency. |
| Crypto sales | `CRYPTO_RECEIVE_<SYMBOL>`, `CRYPTO_NETWORK_<SYMBOL>` | Set both the receiving address and network for each coin accepted for sale. The template includes BTC, ETH, USDT, and BNB. CoinGecko quotes use a public endpoint. |
| Administration | `ADMIN_USER_IDS` | Comma-separated Supabase Auth user UUIDs without spaces. Users on this list can review transactions. |
| Test process | `SHELTRADE_TEST_DATABASE_URL` | Connection string for the disposable integration-test database. |

Keep database passwords, provider credentials, and the Django secret in the backend environment or host secret store. Values prefixed with `VITE_` can become public in the compiled app. Start from the checked-in templates. [Backend template](backend/.env.example) · [Frontend template](frontend/.env.example)

## API reference

Paths below are relative to the public app origin and have **no trailing slash**. POST requests take a JSON object with `Content-Type: application/json`. **User** routes require `Authorization: Bearer <Supabase access token>`. **Admin** routes also check the authenticated UUID against `ADMIN_USER_IDS`. The publishable key identifies the project; the access token identifies the signed-in user.

**Retry keys.** For routes marked **User + key**, send an `Idempotency-Key` header containing a UUID. Generate it once per intended operation. If the connection drops, retry with the same key and identical body to recover the saved result. Create a new key for a new order. VTpass purchases use a UUID in the JSON field `orderId` instead.

### Public and market data

| Method and path | Access | Request and response |
| --- | --- | --- |
| `GET /api/health` | Public | Returns `status: "ok"`. |
| `GET /api/exchange` | Public | Returns `rates`, a map of currency codes to units per USD. Cached for 30 minutes. |
| `POST /api/contact` | Public | Send `name`, `email`, `subject`, and `message` (up to 8,000 characters). Returns a confirmation and saves the message in `sheltrade_private.contacts` for staff follow-up. |
| `GET /api/crypto/quotes` | User | Optional `coins=BTC,ETH` and `currency=usd`. Returns prices under `data`, plus `addresses` and `networks` keyed by symbol. Defaults to BTC, ETH, USDT, and BNB in USD. Quotes are cached for 25 seconds. |

### Wallets, trades, gift cards, and review

| Method and path | Access | Required input and outcome |
| --- | --- | --- |
| `GET /api/wallet/banks` | User | Returns active deposit bank accounts under `data` and records the access. Use an account’s `id` as `bankId`. |
| `POST /api/wallet/requests` | User + key | **Deposit:** `type: "deposit"`, positive `amount` in wallet currency, `method` (`bank_transfer` or `bank_deposit`), `bankId`, and `narration`. **Withdrawal:** `type: "withdrawal"`, `amount`, `bank_name`, `account_name`, `account_number`, and `account_type`. Returns a pending `transactionId`. Withdrawals reserve funds immediately. |
| `POST /api/crypto/trades` | User + key | **Buy:** `tradeType: "buy"`, `cryptoType`, USD `amount`, and the buyer’s `walletAddress`. **Sell:** `tradeType: "sell"`, `cryptoType`, quantity in coin units as `amount`, and the receiving `walletAddress` and `network` from the quote. Returns a pending `transactionId` and USD `rate`. |
| `GET /api/cards/catalog` | User | Returns active gift cards with available issuer codes under `data`. Availability is capped by both catalog stock and unissued inventory. |
| `POST /api/cards/purchase` | User + key | Send `giftcardId` and integer `quantity` (1–100). Debits the wallet and returns a completed `transactionId` and purchased `codes`. |
| `POST /api/cards/sell` | User + key | Send `brand`, `code`, USD face value as `amount`, and optional `pin`. Returns a pending `transactionId`. The current payout is 85% of face value, converted to wallet currency and credited upon approval. |
| `POST /api/cards/inspect` | User | Send `code` to look up one of the user’s purchased cards. Returns brand, currency, denomination, expiry, status, and `isValid` under `data`. Adding `"redeem":true` marks an active card used locally after issuer redemption. |
| `GET /api/admin/transactions` | Admin | Returns the 50 most recent transactions across users, newest first, under `data`. |
| `POST /api/admin/review` | Admin | Send `transaction_id` and `new_status` of `completed`, `failed`, or `cancelled`. `approved` is an alias for `completed`. Confirm the external transfer or card verification before completing manual orders. Failure or cancellation releases reserved funds. VTpass orders settle through requery. |

### Airtime, data, TV, and electricity

All actions use **`POST /api/services`** with user authentication. `serviceID` is the provider service identifier. Common examples are `mtn` for airtime, `mtn-data` for data, `dstv` for TV, and `ikeja-electric` for electricity. The complete allowlists are in [services.py](backend/api/services.py).

| JSON `action` | Other fields | Result |
| --- | --- | --- |
| `get-services`, `get-variations` | `serviceID` | Fetch the provider’s current plans. Read plan codes and prices from `data.content.varations` (provider spelling). |
| `verify-meter` | `serviceID`, `billersCode` (meter number), `type` of `prepaid` or `postpaid` | Provider verification details under `data`. |
| `verify-smartcard` | `serviceID`, `billersCode` (smartcard number) | Provider verification details under `data`. |
| `buy-airtime` | `orderId`, `serviceID`, `phone`, `amount` in NGN | Reserve the converted wallet amount and dispatch the purchase. |
| `buy-data` | Airtime fields plus `variation_code` | Validates the selected plan and price before dispatch. |
| `pay` | `orderId`, `serviceID`, `phone`, NGN `amount`, `billersCode`, `variation_code` | For electricity, use the meter type as the variation. For TV, use a live plan code and its current price. |
| `query-transaction` | `request_id` set to the Shell Trade `transactionId` | Returns the user’s payment state. Pending orders are checked against VTpass using the stored provider reference. |

Send phone numbers as strings of 10–13 digits. A payment response contains `transactionId`, `status`, `success`, and `message`. **Pending means the wallet reservation remains active.** On a timeout, preserve the order ID and use **Check status** in transaction history or call `query-transaction`. A confirmed delivery applies cashback once. A confirmed failure or reversal releases the reservation. A business failure can return HTTP 200 with `success: false`; use the response body to decide what to show.

### Try a request

With Django running, set `BASE=http://127.0.0.1:8000` and `TOKEN` to a signed-in **development** user’s access token in a POSIX shell. The React client gets this value from `supabase.auth.getSession()`.

```sh
curl -sS "$BASE/api/health"
curl -sS -H "Authorization: Bearer $TOKEN" "$BASE/api/crypto/quotes?coins=BTC,ETH&currency=usd"
```

For a funded development wallet, the following request creates a pending USD 10 purchase. Keep `KEY` for a retry of this order.

```sh
KEY=$(python -c 'import uuid; print(uuid.uuid4())')
curl -sS -X POST "$BASE/api/crypto/trades" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Idempotency-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"tradeType":"buy","cryptoType":"BTC","amount":"10.00","walletAddress":"development-address"}'
```

The response contains `success`, `transactionId`, `rate`, and `message`. Validation and service errors normally return `{"success":false,"message":"..."}`. HTTP 400 covers invalid input, 401 a missing or expired session, 403 admin access, 404 an unavailable record, 405 a wrong method, 409 a conflict such as insufficient funds or changed stock, and 503 missing configuration or an unavailable dependency.

## Production deployment

The public site needs one HTTPS origin, a static host for React, a Python WSGI service for Django, and a Supabase project. The browser calls relative `/api/...` URLs. **Route those requests to Django before applying the React fallback.** This also applies when separate vendors host the static files and Python service.

| Host setting | Frontend | Backend |
| --- | --- | --- |
| Working directory | `frontend/` | `backend/` |
| Install and build | `npm ci && npm run build` | `python -m pip install -r requirements.txt`; install the WSGI server in the same environment |
| Artifact or entry point | Publish `dist/` relative to the working directory | `api.wsgi:application` |
| Environment | Set both `VITE_SUPABASE_*` values at build time | Set Django, database, Auth, and provider values at runtime |
| Routing | Serve existing assets directly and fall back to `/index.html` for app routes such as `/dashboard` | Preserve the full `/api/...` path, query string, body, bearer token, and retry header |

**Managed static host and Python service.** Set the working directories and commands above. On a Linux service, one option is to install Gunicorn alongside the requirements and start it with `gunicorn --bind "0.0.0.0:${PORT:-8000}" --timeout 90 api.wsgi:application` from `backend/` in a POSIX shell. Gunicorn is an additional deployment dependency. Set a static-host rewrite or gateway rule mapping `/api/<path>` to `https://your-api-host/api/<path>`. Use an internal proxy rewrite so the browser stays on the app origin. A static-only host requires a separate Python service and a proxy capable of forwarding POST requests. [Django WSGI guide](https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/gunicorn/) · [Vite static deployment](https://vite.dev/guide/static-deploy.html)

**VM or container.** Run the WSGI process under the host’s process manager. Serve the built files and proxy the API at the HTTPS ingress. For example, inside an existing TLS-enabled Nginx server block on a single VM, use the following locations. Replace the document root with the deployed build directory. For separate containers, use the API service’s internal hostname in the upstream. [Nginx proxy documentation](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

```nginx
root /srv/sheltrade/frontend/dist;

location /api/ {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 90s;
    proxy_cache off;
}

location / {
    try_files $uri $uri/ /index.html;
}
```

### Release sequence

1. Rehearse in staging with a separate Supabase project and VTpass sandbox credentials. Build the frontend with the staging project values. Confirm that the WSGI service can reach Supabase Auth, PostgreSQL, and the providers.
2. For production, set the public site URL and allowed `https://YOUR_APP_HOST/dashboard` redirect in Supabase Auth. Set the accepted hostnames in Django and configure HTTPS. Keep API responses carrying balances, bank details, and gift-card codes out of shared caches and request-body logs.
3. Back up the database and review pending migrations with `supabase migration list` and `supabase db push --dry-run` from the linked `frontend/` directory. Schedule a coordinated cutover when upgrading the legacy frontend. The API migrations revoke direct browser writes to financial tables.
4. Apply the migrations once with `supabase db push`, start the backend, and publish the matching static build. When upgrading a project with the old Edge Functions deployed, deploy the replacement handlers from `frontend/` using `supabase functions deploy handle-transaction-status`, `supabase functions deploy vtpass-bill-payment`, and `supabase functions deploy vtpass-mobile-topup`. The replacements return HTTP 410 to retire the old payment paths. Rotate previously tracked credentials before enabling live payments.
5. Configure active bank accounts in `public.sheltradeadmin_bankdetail`, catalog stock in `public.giftcards`, verified codes in `sheltrade_private.card_inventory`, and receiving networks and addresses for supported crypto sales. Assign staff UUIDs for manual review. Select the live VTpass base URL and matching credentials when ready for real fulfillment.
6. Check `/api/health` through the **public frontend hostname**, reload `/dashboard` directly, sign in with a designated account, and request a crypto quote. Confirm wallet and history reads. If a release fails after financial writes, preserve the ledger and provider references and deploy a compatible application revision before resuming payments. Restoring an old snapshot can discard transactions that a provider has already fulfilled.

## Testing

| Check | Directory | Command |
| --- | --- | --- |
| Frontend types | `frontend/` | `npx tsc --noEmit -p tsconfig.app.json` |
| Production bundle | `frontend/` | `npm run build` |
| Frontend lint | `frontend/` | `npm run lint` |
| Django configuration | `backend/` with virtual environment active | `python manage.py check` |
| Database integration | `backend/` with virtual environment active | `python -m unittest -v test_integration` |

**Run the database suite against an empty, disposable PostgreSQL database.** The suite creates an Auth schema and fixture users, sets up roles and a publication, and applies the repository’s SQL migrations. Use an isolated local PostgreSQL instance and a test role able to create those objects. From a shell configured for that instance, create the database with `createdb sheltrade_test`. Set the connection string in the same shell that runs the tests.

```powershell
# PowerShell, from backend/ with the virtual environment active
$env:SHELTRADE_TEST_DATABASE_URL = "postgresql://test_user:test_password@127.0.0.1:5432/sheltrade_test"
python -m unittest -v test_integration
```

For macOS or Linux use `export SHELTRADE_TEST_DATABASE_URL='postgresql://test_user:test_password@127.0.0.1:5432/sheltrade_test'`. Replace the example credentials with the local test role’s values. An unset variable skips the suite. For repeat runs, create a fresh database such as `sheltrade_test_run2` and update the URL. Check that the output reports six executed tests and `OK`.

The suite exercises authentication requirements, purchase reservations, duplicate requests, admin review, cards, wallet requests, contact submissions, and VTpass delivery, timeout, retry, and refund behavior. It uses real PostgreSQL and simulated authentication and provider responses. For a staging acceptance check, sign up through the browser, verify the profile and wallet, submit a test deposit, approve it with a separate staff account, and confirm the customer balance changes once. Then use a VTpass sandbox account to submit a payment and follow its status in transaction history.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| An API call returns HTML or a JSON parse error | Open `/api/health` on the frontend origin. HTML usually means the SPA fallback caught the request. Preserve the `/api` prefix in the proxy rule. |
| Reloading `/dashboard` returns a hosting 404 | Configure the static host’s SPA fallback after the API and asset rules. |
| Django returns HTTP 400 before the JSON handler runs | Compare the forwarded Host header with `DJANGO_ALLOWED_HOSTS`. |
| Login succeeds but protected API calls return 401 | Verify the browser and Django target the same Supabase project, the token is current, and the proxy forwards `Authorization`. |
| A request returns 503 | Read the response message. Check the named backend setting, database access and migrations, or provider connectivity. A live quote and an authenticated wallet read check different dependencies. |
| Bank selection or the gift-card catalog is empty | Check active bank rows. For cards, check the catalog stock and corresponding unissued inventory codes. |
| A VTpass payment stays pending | Use **Check status** with its original transaction ID. If it remains ambiguous, reconcile the stored provider reference before initiating another payment. |
| Integration tests skip or reject the database | Set the test variable in the test process and choose a fresh database named `sheltrade_test` or prefixed with `sheltrade_test_`. |
