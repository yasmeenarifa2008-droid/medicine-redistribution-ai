
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function apiRequest(endpoint, options = {}) {
  const { auth = true, ...requestOptions } = options;
  let response;

  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`, {
      ...requestOptions,
      headers: {
        "Content-Type": "application/json",
        ...(auth && sessionStorage.getItem("access_token")
          ? {
              Authorization: `Bearer ${sessionStorage.getItem("access_token")}`,
            }
          : {}),
        ...requestOptions.headers,
      },
    });
  } catch {
    throw new Error(
      "Cannot connect to the server. Please check whether the backend is running."
    );
  }

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    if (response.status === 401) {
      sessionStorage.removeItem("access_token");
    }

    const detail =
      typeof data.detail === "string"
        ? data.detail
        : data.detail
          ? JSON.stringify(data.detail)
          : data.message;

    throw new Error(
      detail || "Something went wrong. Please try again."
    );
  }

  return data;
}

export function getResponseList(response, ...keys) {
  if (Array.isArray(response)) {
    return response;
  }

  if (!response || typeof response !== "object") {
    return [];
  }

  for (const key of keys) {
    if (Array.isArray(response[key])) {
      return response[key];
    }
  }

  if (Array.isArray(response.data)) {
    return response.data;
  }

  return [];
}

// Organization registration
export function registerOrganization(organizationData) {
  return apiRequest("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(organizationData),
  });
}

// Organization login
export function loginOrganization(credentials) {
  return apiRequest("/api/auth/login", {
    method: "POST",
    auth: false,
    body: JSON.stringify(credentials),
  });
}

export function runAgentScan(payload = {}) {
  return apiRequest("/api/agent/scan", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function runAgentMatch(payload = {}) {
  return apiRequest("/api/agent/match", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getAgentTasks() {
  return apiRequest("/api/agent/tasks");
}

export function getAgentLogs() {
  return apiRequest("/api/agent/logs");
}

export function createBorrowingRequest(requestData) {
  return apiRequest("/api/borrowing/requests", {
    method: "POST",
    body: JSON.stringify(requestData),
  });
}

export function getBorrowingRequests() {
  return apiRequest("/api/borrowing/requests");
}

export function getBorrowingAgreements() {
  return apiRequest("/api/borrowing/agreements");
}

export function approveBorrowingRequest(requestId) {
  return apiRequest(`/api/borrowing/requests/${requestId}/approve`, {
    method: "PUT",
  });
}

export function rejectBorrowingRequest(requestId) {
  return apiRequest(`/api/borrowing/requests/${requestId}/reject`, {
    method: "PUT",
  });
}
