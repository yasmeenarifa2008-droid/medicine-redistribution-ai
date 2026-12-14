const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

async function apiRequest(endpoint, options = {}) {
  const token = sessionStorage.getItem("access_token");
  const headers = {
    "Content-Type": "application/json",
    ...options.headers,
  };

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`, {
      ...options,
      headers,
    });
  } catch {
    throw new Error(
      "Cannot connect to the backend. Check that FastAPI is running."
    );
  }

  const responseText = await response.text();
  let data = {};
  if (responseText) {
    try {
      data = JSON.parse(responseText);
    } catch {
      throw new Error("The backend returned an unreadable response.");
    }
  }

  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((item) => item.msg).join("; ")
      : data.detail || data.message;
    throw new Error(detail || `Request failed with status ${response.status}.`);
  }

  return data;
}

export function registerOrganization(organizationData) {
  return apiRequest("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(organizationData),
  });
}

export function loginOrganization(credentials) {
  return apiRequest("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(credentials),
  });
}

export function getCurrentOrganization() {
  return apiRequest("/api/auth/me");
}

export function logoutOrganization() {
  return apiRequest("/api/auth/logout", { method: "POST" });
}

export function getHealth() {
  return apiRequest("/health");
}

export function getOrganizations() {
  return apiRequest("/api/organizations/");
}

export function getInventory() {
  return apiRequest("/api/inventory/");
}

export function addInventoryBatch(batch) {
  return apiRequest("/api/inventory/", {
    method: "POST",
    body: JSON.stringify(batch),
  });
}

export function updateInventoryBatch(batchId, batch) {
  return apiRequest(`/api/inventory/${batchId}`, {
    method: "PUT",
    body: JSON.stringify(batch),
  });
}

export function addConsumptionRecord(record) {
  return apiRequest("/api/consumption/", {
    method: "POST",
    body: JSON.stringify(record),
  });
}

export function getConsumptionRecords(medicineName) {
  const query = medicineName
    ? `?${new URLSearchParams({ medicine_name: medicineName })}`
    : "";
  return apiRequest(`/api/consumption/${query}`);
}

export function getExpiryAlerts() {
  return apiRequest("/api/expiry/alerts");
}

export function seedDemoConsumption() {
  return apiRequest("/api/forecast/seed-demo-data", { method: "POST" });
}

export function getDemandForecast(medicineName, organizationId, forecastDays) {
  const query = new URLSearchParams({
    medicine_name: medicineName,
    organization_id: String(organizationId),
    forecast_days: String(forecastDays),
  });
  return apiRequest(`/api/forecast/demand?${query}`);
}

export function getSurplus(organizationId, forecastDays) {
  const query = new URLSearchParams({
    organization_id: String(organizationId),
    forecast_days: String(forecastDays),
  });
  return apiRequest(`/api/forecast/surplus?${query}`);
}

export function getAvailableBatches() {
  return apiRequest("/api/redistribution/available-batches");
}

export function submitRedistributionOffer(batchId, offeredQuantity) {
  return apiRequest(`/api/redistribution/offers/${batchId}`, {
    method: "POST",
    body: JSON.stringify({ offered_quantity: offeredQuantity }),
  });
}

export function getRedistributionRequests() {
  return apiRequest("/api/redistribution/requests");
}

export function getOpenRedistributionRequests() {
  return apiRequest("/api/redistribution/requests/open");
}

export function createRedistributionRequest(request) {
  return apiRequest("/api/redistribution/requests", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

export function matchRedistributionRequest(requestId, batchId) {
  return apiRequest(`/api/redistribution/requests/${requestId}/match`, {
    method: "POST",
    body: JSON.stringify({ batch_id: batchId }),
  });
}

export function cancelRedistributionRequest(requestId) {
  return apiRequest(`/api/redistribution/requests/${requestId}/cancel`, {
    method: "POST",
  });
}

export function getTransfers() {
  return apiRequest("/api/redistribution/transfers");
}

export function completeTransfer(transferId) {
  return apiRequest(
    `/api/redistribution/transfers/${transferId}/complete`,
    { method: "POST" }
  );
}
