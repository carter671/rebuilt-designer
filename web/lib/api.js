export function getToken() {
  if (typeof window === "undefined") return "";
  return localStorage.getItem("rd_token") || "";
}

export function setToken(token) {
  localStorage.setItem("rd_token", token);
}

export function clearToken() {
  localStorage.removeItem("rd_token");
}

export async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const isForm = typeof FormData !== "undefined" && options.body instanceof FormData;
  if (!isForm && options.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401 && !path.startsWith("/api/auth/login") && !path.startsWith("/api/share")) {
    clearToken();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login") && !window.location.pathname.startsWith("/q/")) {
      window.location.href = "/login";
    }
  }
  return response;
}

export async function apiJson(path, options) {
  const response = await api(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.detail || response.statusText || "Request failed");
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}
