const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

async function apiRequest(endpoint, options = {}, tokenKey = "access_token") {
  const token = sessionStorage.getItem(tokenKey);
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

function adminApiRequest(endpoint, options = {}) {
  return apiRequest(endpoint, options, "admin_access_token");
}

export function registerOrganization(organizationData) {
  return apiRequest("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(organizationData),
  });
}

export function getOrganizationProfile() {
  return apiRequest("/api/organization-profile/");
}

export function updateOrganizationProfile(profile) {
  return apiRequest("/api/organization-profile/", {
    method: "PATCH",
    body: JSON.stringify(profile),
  });
}

export function uploadOrganizationCertificate(file) {
  const query = new URLSearchParams({ filename: file.name });
  return apiRequest(`/api/organization-profile/certificates?${query}`, {
    method: "POST",
    headers: { "Content-Type": file.type },
    body: file,
  });
}

export function adminLogin(credentials) {
  return adminApiRequest("/api/admin/auth/login", {
    method: "POST",
    body: JSON.stringify(credentials),
  });
}

export function getCurrentAdmin() {
  return adminApiRequest("/api/admin/auth/me");
}

export function logoutAdmin() {
  return adminApiRequest("/api/admin/auth/logout", { method: "POST" });
}

export function getPendingOrganizations() {
  return adminApiRequest("/api/admin/organizations/pending");
}

export function getAdminOrganizations(status) {
  const query = new URLSearchParams({ status });
  return adminApiRequest(`/api/admin/organizations/directory?${query}`);
}

export function verifyOrganization(organizationId) {
  return adminApiRequest(`/api/admin/organizations/${organizationId}/verify`, {
    method: "POST",
  });
}

export function rejectOrganization(organizationId) {
  return adminApiRequest(`/api/admin/organizations/${organizationId}/reject`, {
    method: "POST",
  });
}

export async function downloadAdminCertificate(organizationId, certificate) {
  const token = sessionStorage.getItem("admin_access_token");
  let response;
  try {
    response = await fetch(
      `${API_BASE_URL}/api/admin/organizations/${organizationId}/certificates/${certificate.id}`,
      { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" }
    );
  } catch {
    throw new Error("Cannot connect to the backend. Check that FastAPI is running.");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || `Request failed with status ${response.status}.`);
  }

  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = certificate.filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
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

export function getOpenAiStatus() {
  return apiRequest("/api/ai/status");
}

export function sendOpenAiChat(messages, language) {
  return apiRequest("/api/ai/chat", {
    method: "POST",
    body: JSON.stringify({ messages, language }),
  });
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

export function previewInventoryImport(file) {
  const query = new URLSearchParams({ filename: file.name });
  return apiRequest(`/api/inventory/import/preview?${query}`, {
    method: "POST",
    headers: { "Content-Type": "text/csv" },
    body: file,
  });
}

export function importInventoryCsv(file) {
  const query = new URLSearchParams({ filename: file.name });
  return apiRequest(`/api/inventory/import?${query}`, {
    method: "POST",
    headers: { "Content-Type": "text/csv" },
    body: file,
  });
}

export async function downloadInventoryImportTemplate() {
  const token = sessionStorage.getItem("access_token");
  let response;
  try {
    response = await fetch(`${API_BASE_URL}/api/inventory/import-template`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
  } catch {
    throw new Error("Cannot connect to the backend. Check that FastAPI is running.");
  }
  if (!response.ok) {
    const responseText = await response.text();
    let detail;
    try {
      detail = JSON.parse(responseText).detail || "";
    } catch {
      detail = responseText;
    }
    throw new Error(detail || `Request failed with status ${response.status}.`);
  }

  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = "medconnect-inventory-template.csv";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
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
