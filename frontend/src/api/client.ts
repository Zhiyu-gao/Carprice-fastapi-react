// src/api/client.ts
import axios from "axios";
import { getToken, clearToken } from "../auth/token";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "/api";

export const api = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: false,
});

export type ApiError = {
  detail?: string;
  message?: string;
};

export function getErrorMessage(err: unknown, fallback = "请求失败") {
  const maybeError = err as {
    response?: { data?: ApiError };
    message?: string;
  };
  return (
    maybeError?.response?.data?.detail ||
    maybeError?.response?.data?.message ||
    maybeError?.message ||
    fallback
  );
}


// 请求拦截：自动加 Authorization 头
api.interceptors.request.use(
  (config) => {
    const token = getToken();
    if (token) {
      config.headers = config.headers || {};
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// 响应拦截：遇到 401 自动跳登录页
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response && error.response.status === 401) {
      clearToken();
      // 简单粗暴跳转
      window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);
