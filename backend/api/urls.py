from django.urls import path
from . import accounts, cards, services

urlpatterns = [
    path("api/health", services.health),
    path("api/crypto/quotes", services.quotes),
    path("api/crypto/trades", services.crypto_trade),
    path("api/exchange", services.exchange_rates),
    path("api/services", services.service),
    path("api/cards/catalog", cards.catalog),
    path("api/cards/purchase", cards.purchase),
    path("api/cards/sell", cards.sell),
    path("api/cards/inspect", cards.inspect_card),
    path("api/wallet/banks", accounts.banks),
    path("api/wallet/requests", accounts.funds),
    path("api/admin/transactions", accounts.review_queue),
    path("api/admin/review", accounts.review),
    path("api/contact", accounts.contact),
]
