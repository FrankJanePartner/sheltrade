import { api } from "@/apis/backend";
export interface CryptoTradeRequest {
  cryptoType: string;
  amount: number;
  tradeType: 'buy' | 'sell';
  walletAddress?: string;
  network?: string;
}

export interface CryptoTradeResponse {
  success: boolean;
  transactionId?: string;
  rate?: number;
  message: string;
}

export interface CryptoPrice {
  [key: string]: {
    usd: number;
    usd_24h_change?: number;
    ngn?: number;
  };
}

export async function getCryptoRates(coins = ["BTC", "ETH", "USDT", "BNB"], currency = "usd") {
  try {
    return await api<{ success: boolean; data: Record<string, number>; addresses: Record<string, string>; networks: Record<string, string> }>(
      "crypto/quotes?" + new URLSearchParams({ coins: coins.join(","), currency })
    );
  } catch {
    return { success: false, data: {}, addresses: {}, networks: {} };
  }
}

export async function getCryptoPrice(coin: string, currency = "usd") {
  const result = await getCryptoRates([coin], currency);
  return { success: result.success, price: result.data[coin.toUpperCase()] };
}

export const processCryptoTrade = (request: CryptoTradeRequest) => api<CryptoTradeResponse>("crypto/trades", request);
