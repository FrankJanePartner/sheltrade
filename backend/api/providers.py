import os
import re
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from django.core.cache import cache

from .common import Problem, config, positive

COINS = dict(BTC="bitcoin", ETH="ethereum", USDT="tether", BNB="binancecoin", SOL="solana",
             XRP="ripple", USDC="usd-coin", ADA="cardano", DOGE="dogecoin", TRX="tron")


def prices(symbols, currency):
    if not symbols or any(s not in COINS for s in symbols) or not re.fullmatch("[a-z]{3}", currency):
        raise Problem("Unsupported cryptocurrency or currency.")
    key = "prices-" + currency + "-" + "-".join(sorted(set(symbols)))
    result = cache.get(key)
    if result is None:
        response = requests.get("https://api.coingecko.com/api/v3/simple/price",
                                params={"ids": ",".join(COINS[s] for s in symbols), "vs_currencies": currency},
                                timeout=10)
        response.raise_for_status()
        data = response.json()
        if any(not data.get(COINS[s], {}).get(currency) for s in symbols):
            raise Problem("Quote unavailable.", 503)
        result = {s: float(positive(data[COINS[s]][currency])) for s in symbols}
        cache.set(key, result, 25)
    return result


def exchange():
    rates = cache.get("exchange-usd")
    if rates is None:
        response = requests.get("https://v6.exchangerate-api.com/v6/" + config("EXCHANGE_RATE_API_KEY") + "/latest/USD", timeout=10)
        response.raise_for_status()
        rates = response.json().get("conversion_rates")
        if not rates:
            raise Problem("Exchange rates unavailable.", 503)
        cache.set("exchange-usd", rates, 1800)
    return rates


def vtpass(path, payload, read=False):
    base = os.getenv("VTPASS_BASE_URL", "https://sandbox.vtpass.com/api").rstrip("/")
    headers = {"api-key": config("VTPASS_API_KEY")}
    if read:
        headers["public-key"] = config("VTPASS_PUBLIC_KEY")
        response = requests.get(f"{base}/{path}", params=payload, headers=headers, timeout=15)
    else:
        headers["secret-key"] = config("VTPASS_SECRET_KEY")
        response = requests.post(f"{base}/{path}", json=payload, headers=headers, timeout=20)
    response.raise_for_status()
    return response.json()


def reference():
    return datetime.now(ZoneInfo("Africa/Lagos")).strftime("%Y%m%d%H%M") + secrets.token_hex(10)
