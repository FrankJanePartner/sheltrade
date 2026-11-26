import { api, payment } from "@/apis/backend";

// VTpass Network Service IDs
export const AIRTIME_SERVICES = {
  mtn: 'mtn',
  airtel: 'airtel',
  glo: 'glo',
  '9mobile': 'etisalat',
} as const;

export const DATA_SERVICES = {
  mtn: 'mtn-data',
  airtel: 'airtel-data',
  glo: 'glo-data',
  '9mobile': 'etisalat-data',
} as const;

export interface MobileTopUpRequest {
  phoneNumber: string;
  amount: number;
  networkProvider: string;
}

export interface DataTopUpRequest {
  phoneNumber: string;
  networkProvider: string;
  variationCode: string;
  amount: number;
}

export interface MobileTopUpResponse {
  success: boolean;
  transactionId?: string;
  message: string;
  data?: any;
}

export interface DataPlan {
  variation_code: string;
  name: string;
  variation_amount: string;
  fixedPrice: string;
}

export async function getDataPlans(network: string) {
  const serviceID = DATA_SERVICES[network as keyof typeof DATA_SERVICES];
  const result = await api<{data: { content?: {varations?: DataPlan[]} }}>("services", {action: "get-variations", serviceID});
  return {success: true, data: result.data.content?.varations || [], message: ""};
}

export const buyAirtime = (request: MobileTopUpRequest) => payment<MobileTopUpResponse>({
  action: "buy-airtime", serviceID: AIRTIME_SERVICES[request.networkProvider as keyof typeof AIRTIME_SERVICES],
  amount: request.amount, phone: request.phoneNumber,
});

export const buyData = (request: DataTopUpRequest) => payment<MobileTopUpResponse>({
  action: "buy-data", serviceID: DATA_SERVICES[request.networkProvider as keyof typeof DATA_SERVICES],
  amount: request.amount, phone: request.phoneNumber, variation_code: request.variationCode,
});

export const processMobileTopUp = buyAirtime;

export const queryTransaction = (requestId: string) => api<MobileTopUpResponse>("services", {
  action: "query-transaction", request_id: requestId,
});
