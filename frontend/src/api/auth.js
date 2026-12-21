import apiClient from './client';

export const loginServer = async ({ email, password, mfa_code }) => {
  const response = await apiClient.post('/v1/auth/login', { email, password, mfa_code });
  return response.data;
};

export const bootstrapAdmin = async ({ server_password, email, password }) => {
  const response = await apiClient.post('/v1/auth/bootstrap', {
    server_password,
    email,
    password,
  });
  return response.data;
};

export const acceptInvitation = async ({ token, password }) => {
  const response = await apiClient.post('/v1/auth/invitations/accept', { token, password });
  return response.data;
};

export const completeMfaEnrollment = async ({ enrollment_token, code }) => {
  const response = await apiClient.post('/v1/auth/mfa/enrollment/complete', {
    enrollment_token,
    code,
  });
  return response.data;
};

export const getAuthUsers = async () => {
  const response = await apiClient.get('/v1/auth/users');
  return response.data;
};

export const createAuthInvitation = async ({ email, role }) => {
  const response = await apiClient.post('/v1/auth/invitations', { email, role });
  return response.data;
};

export const deactivateAuthUser = async (userId) => {
  const response = await apiClient.delete(`/v1/auth/users/${userId}`);
  return response.data;
};

export const logoutServer = async () => {
  const response = await apiClient.post('/v1/auth/logout');
  return response.data;
};
