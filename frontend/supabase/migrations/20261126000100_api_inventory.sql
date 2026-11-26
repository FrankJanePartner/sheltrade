CREATE SCHEMA IF NOT EXISTS sheltrade_private;
REVOKE ALL ON SCHEMA sheltrade_private FROM PUBLIC, anon, authenticated;
CREATE TABLE sheltrade_private.card_inventory (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    giftcard_id uuid NOT NULL REFERENCES public.giftcards(id),
    code text NOT NULL UNIQUE,
    issued boolean NOT NULL DEFAULT false
);
CREATE TABLE sheltrade_private.card_submissions (
    transaction_id uuid PRIMARY KEY REFERENCES public.transactions(id),
    brand text NOT NULL,
    code text NOT NULL,
    pin text NOT NULL,
    UNIQUE (brand, code)
);
REVOKE ALL ON ALL TABLES IN SCHEMA sheltrade_private FROM PUBLIC, anon, authenticated;
