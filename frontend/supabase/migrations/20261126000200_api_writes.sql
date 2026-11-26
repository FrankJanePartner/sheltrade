CREATE TABLE sheltrade_private.contacts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL, email text NOT NULL, subject text NOT NULL, message text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON sheltrade_private.contacts FROM PUBLIC, anon, authenticated;
REVOKE INSERT, UPDATE, DELETE ON public.wallets, public.transactions, public.wallet_deposit,
    public.wallet_withdrawal, public.user_giftcards, public.giftcards FROM anon, authenticated;

CREATE TABLE sheltrade_private.receipts (
    id uuid PRIMARY KEY, user_id uuid NOT NULL, operation text NOT NULL,
    digest text NOT NULL, response jsonb NOT NULL
);
REVOKE ALL ON sheltrade_private.receipts FROM PUBLIC, anon, authenticated;
