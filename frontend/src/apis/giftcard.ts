import { api } from "@/apis/backend";
import { supabase } from "@/integrations/supabase/client";

export interface GiftCardPurchaseRequest {
  giftcardId: string;
  quantity: number;
}

export interface GiftCardPurchaseResponse {
  success: boolean;
  transactionId?: string;
  codes?: string[];
  message: string;
}

export interface GiftCardValidationRequest {
  code: string;
  brand?: string;
}

export interface GiftCardValidationResponse {
  success: boolean;
  data?: {
    brand: string;
    denomination: number;
    currency: string;
    status: string;
    expiresAt?: string;
    isValid: boolean;
  };
  message: string;
}

export const purchaseGiftCard = (request: GiftCardPurchaseRequest) =>
  api<GiftCardPurchaseResponse>("cards/purchase", request);

export const validateGiftCard = (request: GiftCardValidationRequest) =>
  api<GiftCardValidationResponse>("cards/inspect", request);

export const redeemGiftCard = (code: string) =>
  api<{success: boolean; amount?: number; message: string}>("cards/inspect", {code, redeem: true});

// Get available gift cards
export const getAvailableGiftCards = async (): Promise<{ success: boolean; data?: any[]; message?: string }> => {
  try {
    return await api<{success: boolean; data: any[]}>("cards/catalog");
  } catch (error) {
    console.error('Fetch gift cards error:', error);
    return {
      success: false,
      data: [],
      message: error instanceof Error ? error.message : 'Failed to fetch gift cards'
    };
  }
};

// Get user's purchased gift cards
export const getUserGiftCards = async (): Promise<{ success: boolean; data?: any[]; message?: string }> => {
  try {
    const { data, error } = await supabase
      .from('user_giftcards')
      .select(`
        *,
        giftcard:giftcards(brand, denomination, currency, category, image_url)
      `)
      .order('purchased_at', { ascending: false });

    if (error) throw error;

    return { success: true, data };
  } catch (error) {
    console.error('Fetch user gift cards error:', error);
    return {
      success: false,
      data: [],
      message: error instanceof Error ? error.message : 'Failed to fetch your gift cards'
    };
  }
};