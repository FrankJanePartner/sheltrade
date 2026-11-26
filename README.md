# Shell Trade

The React app lives in `frontend/`. The Django JSON API in `backend/` handles wallet requests, crypto trades, airtime, data, TV, electricity, gift cards, transaction review, and contact submissions. Existing users sign in with Supabase. Django verifies their access tokens with the same Supabase project and writes to its PostgreSQL ledger. The dashboard reads that ledger and receives Supabase realtime updates.

## Run locally

1. Use Python 3.12 or newer. From `backend/`, install `python -m pip install -r requirements.txt` in a virtual environment. Copy `.env.example` to `.env`. Set the Supabase URL and publishable key, a PostgreSQL connection URL for the same project, and the provider settings for the services you want to run. The database role needs read/write access to the ledger and the `sheltrade_private` schema.
2. Apply the migrations in `frontend/supabase/migrations/` in timestamp order. For a linked Supabase project, run `supabase db push` from `frontend/`. The new migrations add private inventory, sale submissions, contact messages, and retry receipts. They move financial writes behind the API.
3. From `backend/`, run `python manage.py runserver 127.0.0.1:8000`.
4. From `frontend/`, copy `.env.example` to `.env` if needed, set the matching public Supabase values, and run `npm ci` and `npm run dev`. Open `http://localhost:8080`. Vite forwards `/api/` to Django.

## Service configuration

- **Crypto.** CoinGecko supplies quotes. A buy reserves the wallet amount and records the customer's receiving address. A sale records the coin quantity and exchange rate for manual settlement. Set each receiving address and network before accepting sales for that coin. Operators confirm the actual transfer before completing the order.
- **VTpass.** Airtime, data, electricity, and TV use VTpass service variations, verification, payment, and requery. The default endpoint is the sandbox. Use matching sandbox credentials. Payments reserve the wallet amount before dispatch and credit the configured cashback once delivery is confirmed. The default 5% matches Shell Trade Web. Ambiguous responses stay pending. Customers can use **Check status** in transaction history. Reconciliation uses the stored provider reference and refunds a confirmed reversal once.
- **Currencies.** Configure the ExchangeRate-API key for conversions between the provider currency and wallet currency. Nigeria-based services are priced in NGN, and crypto is quoted in USD.
- **Gift cards.** Add catalog entries to `public.giftcards` and corresponding verified issuer codes to `sheltrade_private.card_inventory`. Purchases require both stock and an available code. The buyer can view purchased codes in the gift card form. Sale submissions go into `sheltrade_private.card_submissions` for manual verification. The legacy project supplied no working issuer verification API.
- **Wallets and review.** Configure active deposit accounts in `public.sheltradeadmin_bankdetail`. Deposits and withdrawals use manual bank settlement. Authorized staff can review transactions at `/admin/transactions` after their Supabase UUIDs are listed in `ADMIN_USER_IDS`. A completion records the operator’s confirmation of settlement.
- **Contact.** The contact form stores messages in `sheltrade_private.contacts` for staff follow-up.

## Production and verification

Build the frontend with `npm run build` in `frontend/` and serve `frontend/dist/` with SPA fallback. Route `/api/*` on the same HTTPS origin to a WSGI server running `api.wsgi:application` from `backend/`. Set `DJANGO_ALLOWED_HOSTS` and `DJANGO_SECRET_KEY` on the server. Coordinate the migration, frontend, and backend rollout. Deploy the three retired Supabase Edge Function handlers in `frontend/supabase/functions/` to deactivate the previous payment and status paths. Rotate provider credentials previously tracked in the old repositories.

Run `python manage.py check` in `backend/` and `npx tsc --noEmit -p tsconfig.app.json` in `frontend/`. For the PostgreSQL integration suite, point `SHELTRADE_TEST_DATABASE_URL` at an empty, disposable local database named `sheltrade_test` using a role able to create the test roles and publication. Run `python -m unittest -v test_integration` in `backend/`. The suite applies the migrations and exercises the ledger with simulated authentication and provider responses.
