import apiClient from './client';

const BASE_PATH = '/v1/tamrin-trading';

export const getTamrinCandidates = async () => {
  const response = await apiClient.get(`${BASE_PATH}/candidates`);
  return response.data;
};

export const getTamrinTrades = async (status) => {
  const response = await apiClient.get(`${BASE_PATH}/trades`, {
    params: status ? { status } : undefined,
  });
  return response.data;
};

export const getTamrinPositionSize = async (data) => {
  const response = await apiClient.post(`${BASE_PATH}/position-size`, data);
  return response.data;
};

export const createTamrinTrade = async (data) => {
  const response = await apiClient.post(`${BASE_PATH}/trades`, data);
  return response.data;
};

export const closeTamrinTrade = async (tradeId, data) => {
  const response = await apiClient.put(`${BASE_PATH}/trades/${tradeId}/close`, data);
  return response.data;
};
