import { api, payment } from "@/apis/backend";

// VTpass Service IDs
export const ELECTRICITY_SERVICES = {
  'ikeja': 'ikeja-electric',
  'eko': 'eko-electric',
  'abuja': 'abuja-electric',
  'ibadan': 'ibadan-electric',
  'portharcourt': 'phed',
  'jos': 'jos-electric',
  'kaduna': 'kaduna-electric',
  'kano': 'kano-electric',
  'enugu': 'enugu-electric',
  'benin': 'benin-electric',
} as const;

export const CABLE_SERVICES = {
  'dstv': 'dstv',
  'gotv': 'gotv',
  'startimes': 'startimes',
  'showmax': 'showmax',
} as const;

export interface BillPaymentRequest {
  billType: 'electricity' | 'cable';
  accountNumber: string;
  amount: number;
  provider: string;
  meterType?: 'prepaid' | 'postpaid';
  variationCode?: string;
  phone?: string;
}

export interface BillPaymentResponse {
  success: boolean;
  transactionId?: string;
  message: string;
  data?: any;
}

export interface VerifyMeterResponse {
  success: boolean;
  data?: {
    Customer_Name?: string;
    Address?: string;
    MeterNumber?: string;
    [key: string]: any;
  };
  message: string;
}

export interface ServiceVariation {
  variation_code: string;
  name: string;
  variation_amount: string;
  fixedPrice: string;
}

export async function getServiceVariations(serviceID: string) {
  const result = await api<{data: { content?: { varations?: ServiceVariation[] } }}>("services", {action: "get-services", serviceID});
  return {success: true, data: result.data.content?.varations || []};
}

async function verify(body: Record<string, string>): Promise<VerifyMeterResponse> {
  const {data} = await api<{data: {content?: VerifyMeterResponse["data"]; response_description?: string}}>("services", body);
  return {success: !!data.content?.Customer_Name, data: data.content, message: data.response_description || "Verification unavailable"};
}

export const verifyMeter = (billersCode: string, provider: string, type: string) => verify({
  action: "verify-meter", billersCode, type, serviceID: ELECTRICITY_SERVICES[provider as keyof typeof ELECTRICITY_SERVICES],
});

export const verifySmartCard = (billersCode: string, provider: string) => verify({
  action: "verify-smartcard", billersCode, serviceID: CABLE_SERVICES[provider as keyof typeof CABLE_SERVICES],
});

export const processBillPayment = (request: BillPaymentRequest) => payment<BillPaymentResponse>({
  action: "pay", serviceID: request.billType === "electricity"
    ? ELECTRICITY_SERVICES[request.provider as keyof typeof ELECTRICITY_SERVICES]
    : CABLE_SERVICES[request.provider as keyof typeof CABLE_SERVICES],
  billersCode: request.accountNumber, variation_code: request.variationCode || request.meterType,
  amount: request.amount, phone: request.phone,
});
