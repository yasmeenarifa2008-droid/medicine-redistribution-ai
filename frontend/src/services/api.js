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

export function getAiStatus() {
  return apiRequest("/api/ai/status");
}

export function sendAiChat(messages, language) {
  return apiRequest("/api/ai/chat", {
    method: "POST",
    body: JSON.stringify({ messages, language }),
  });
}

export function getOrganizations(filters = {}) {
  const params = new URLSearchParams();
  if (filters.search) params.set("search", filters.search);
  if (filters.role) params.set("role", filters.role);
  if (filters.location) params.set("location", filters.location);
  if (filters.has_offers === true || filters.has_offers === false) {
    params.set("has_offers", String(filters.has_offers));
  }
  const query = params.toString();
  return apiRequest(`/api/organizations/${query ? `?${query}` : ""}`);
}

export function getSupportedLanguages() {
  return apiRequest("/api/auth/languages");
}

export function updatePreferredLanguage(preferredLanguage) {
  return apiRequest("/api/organization-profile/language", {
    method: "PATCH",
    body: JSON.stringify({ preferred_language: preferredLanguage }),
  });
}

export function getMyAuditLogs(params = {}) {
  const query = new URLSearchParams(params).toString();
  return apiRequest(`/api/audit/my-activity${query ? `?${query}` : ""}`);
}

export function getAdminAuditLogs(params = {}) {
  const query = new URLSearchParams(params).toString();
  return adminApiRequest(`/api/admin/audit-logs/${query ? `?${query}` : ""}`);
}

export function getAdminPendingOffers() {
  return adminApiRequest("/api/admin/redistribution/offers/pending");
}

export function approveAdminBatchOffer(batchId) {
  return adminApiRequest(`/api/admin/redistribution/offers/${batchId}/approve`, {
    method: "POST",
  });
}

export function rejectAdminBatchOffer(batchId) {
  return adminApiRequest(`/api/admin/redistribution/offers/${batchId}/reject`, {
    method: "POST",
  });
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

// --- Phase 2 & 3: Multi-offer partial fulfilment, dispatch, receipt, comms, notifications ---
export function createMedicineRequirement(payload) {
  return apiRequest("/api/redistribution/v2/requests", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getOpenRequirementsV2() {
  return apiRequest("/api/redistribution/v2/requests/open");
}

export function getMyRequirementsV2() {
  return apiRequest("/api/redistribution/v2/requests/mine");
}

export function getRequirementDetailV2(requestId) {
  return apiRequest(`/api/redistribution/v2/requests/${requestId}`);
}

export function submitOfferForRequestV2(requestId, payload) {
  return apiRequest(`/api/redistribution/v2/requests/${requestId}/offers`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getMyAllocationsV2() {
  return apiRequest("/api/redistribution/v2/allocations");
}

export function acceptAllocationV2(allocationId) {
  return apiRequest(`/api/redistribution/v2/allocations/${allocationId}/accept`, {
    method: "POST",
  });
}

export function rejectAllocationV2(allocationId) {
  return apiRequest(`/api/redistribution/v2/allocations/${allocationId}/reject`, {
    method: "POST",
  });
}

export function counterAllocationV2(allocationId, payload) {
  return apiRequest(`/api/redistribution/v2/allocations/${allocationId}/counter`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function acceptCounterAllocationV2(allocationId) {
  return apiRequest(`/api/redistribution/v2/allocations/${allocationId}/accept-counter`, {
    method: "POST",
  });
}

export function cancelAllocationV2(allocationId) {
  return apiRequest(`/api/redistribution/v2/allocations/${allocationId}/cancel`, {
    method: "POST",
  });
}

export function getTransfersV2() {
  return apiRequest("/api/redistribution/v2/transfers");
}

export function dispatchTransferV2(transferId, payload) {
  return apiRequest(`/api/redistribution/v2/transfers/${transferId}/dispatch`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function confirmTransferReceiptV2(transferId, payload) {
  return apiRequest(`/api/redistribution/v2/transfers/${transferId}/confirm-receipt`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getStockMovementsV2() {
  return apiRequest("/api/redistribution/v2/stock-movements");
}

export function getRequestMessages(requestId) {
  return apiRequest(`/api/messages/requests/${requestId}`);
}

export function sendRequestMessage(requestId, payload) {
  return apiRequest(`/api/messages/requests/${requestId}`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getNotifications(params = {}) {
  const query = new URLSearchParams(params).toString();
  return apiRequest(`/api/notifications/${query ? `?${query}` : ""}`);
}

export function markNotificationRead(id) {
  return apiRequest(`/api/notifications/${id}/read`, { method: "POST" });
}

export function markAllNotificationsRead() {
  return apiRequest("/api/notifications/read-all", { method: "POST" });
}

// --- Phase 4: Blood Bank & NGO ---
export function getBloodBankReference() {
  return apiRequest("/api/blood-bank/reference");
}

export function searchBloodAvailability(params = {}) {
  const query = new URLSearchParams(params).toString();
  return apiRequest(`/api/blood-bank/availability${query ? `?${query}` : ""}`);
}

export function upsertBloodAvailability(payload) {
  return apiRequest("/api/blood-bank/availability", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getBloodRequests(params = {}) {
  const query = new URLSearchParams(params).toString();
  return apiRequest(`/api/blood-bank/requests${query ? `?${query}` : ""}`);
}

export function createBloodRequest(payload) {
  return apiRequest("/api/blood-bank/requests", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getNgoCamps(params = {}) {
  const query = new URLSearchParams(params).toString();
  return apiRequest(`/api/ngo/camps${query ? `?${query}` : ""}`);
}

export function createNgoCamp(payload) {
  return apiRequest("/api/ngo/camps", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// --- Phase 5: Emergency Specialist Coordination ---
function specialistApiRequest(endpoint, options = {}) {
  return apiRequest(endpoint, options, "specialist_access_token");
}

export function registerSpecialist(payload) {
  return apiRequest("/api/specialists/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function loginSpecialist(credentials) {
  return apiRequest("/api/specialists/login", {
    method: "POST",
    body: JSON.stringify(credentials),
  });
}

export function getCurrentSpecialist() {
  return specialistApiRequest("/api/specialists/me");
}

export function updateSpecialistProfile(payload) {
  return specialistApiRequest("/api/specialists/me", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function logoutSpecialist() {
  return specialistApiRequest("/api/specialists/logout", { method: "POST" });
}

export function getIncomingSpecialistRequests() {
  return specialistApiRequest("/api/specialists/requests/incoming");
}

export function respondToSpecialistRequest(requestId, payload) {
  return specialistApiRequest(`/api/specialists/requests/${requestId}/respond`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getSpecialistEngagements() {
  return specialistApiRequest("/api/specialists/my-engagements");
}

export function searchSpecialists(params = {}) {
  const query = new URLSearchParams(params).toString();
  return apiRequest(`/api/specialists/directory${query ? `?${query}` : ""}`);
}

export function createSpecialistRequest(payload) {
  return apiRequest("/api/specialists/requests", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getHospitalSpecialistRequests() {
  return apiRequest("/api/specialists/requests/hospital");
}

export function getSpecialistRequestMatches(requestId) {
  return apiRequest(`/api/specialists/requests/${requestId}/matches`);
}

export function confirmSpecialistEngagement(responseId, payload) {
  return apiRequest(`/api/specialists/responses/${responseId}/confirm`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateSpecialistPaymentStatus(responseId, payload) {
  return apiRequest(`/api/specialists/responses/${responseId}/payment-status`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function getAdminPendingSpecialists() {
  return adminApiRequest("/api/admin/specialists/pending");
}

export function verifyAdminSpecialist(id) {
  return adminApiRequest(`/api/admin/specialists/${id}/verify`, { method: "POST" });
}

export function rejectAdminSpecialist(id) {
  return adminApiRequest(`/api/admin/specialists/${id}/reject`, { method: "POST" });
}

// --- Phase 7 & 8: Bulk Imports, Catalogue, Agent Recommendations & Metrics ---
export function getImportJobs() {
  return apiRequest("/api/imports/jobs");
}

export function uploadBulkImport(file, datasetType = "inventory", mapping = null) {
  const params = new URLSearchParams({ filename: file.name, dataset_type: datasetType });
  if (mapping) params.set("mapping_json", JSON.stringify(mapping));
  return apiRequest(`/api/imports/upload?${params}`, {
    method: "POST",
    headers: { "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
}

export function previewBulkImport(file, datasetType = "inventory") {
  const params = new URLSearchParams({ filename: file.name, dataset_type: datasetType });
  return apiRequest(`/api/imports/preview?${params}`, {
    method: "POST",
    headers: { "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
}

export async function downloadImportErrorsCsv(jobId) {
  const token = sessionStorage.getItem("access_token");
  const response = await fetch(`${API_BASE_URL}/api/imports/jobs/${jobId}/errors.csv`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error("Failed to download error report.");
  const url = URL.createObjectURL(await response.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `import-job-${jobId}-errors.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export async function downloadBulkImportTemplate(datasetType = "inventory") {
  const token = sessionStorage.getItem("access_token");
  const response = await fetch(`${API_BASE_URL}/api/imports/template/${datasetType}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error("Failed to download template.");
  const url = URL.createObjectURL(await response.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `medconnect-${datasetType}-template.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export function searchCatalogue(paramsOrQuery = "") {
  if (typeof paramsOrQuery === "string") {
    return apiRequest(`/api/imports/catalogue?${new URLSearchParams({ q: paramsOrQuery })}`);
  }
  const clean = new URLSearchParams();
  Object.entries(paramsOrQuery).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== "") {
      clean.set(k, String(v).trim());
    }
  });
  return apiRequest(`/api/imports/catalogue?${clean.toString()}`);
}

export function getCatalogueItem(itemId) {
  return apiRequest(`/api/imports/catalogue/${itemId}`);
}

// --- Hospital Oxygen Cylinder Resource Exchange (HOSPITAL role only) ---
export function getOxygenAvailability(params = {}) {
  const clean = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== "") {
      clean.set(k, String(v));
    }
  });
  const q = clean.toString();
  return apiRequest(`/api/oxygen/availability${q ? `?${q}` : ""}`);
}

export function publishOxygenAvailability(payload) {
  return apiRequest("/api/oxygen/availability", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateOxygenAvailability(availabilityId, payload) {
  return apiRequest(`/api/oxygen/availability/${availabilityId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteOxygenAvailability(availabilityId) {
  return apiRequest(`/api/oxygen/availability/${availabilityId}`, {
    method: "DELETE",
  });
}

export function getOxygenRequests(scope = "all") {
  return apiRequest(`/api/oxygen/requests?${new URLSearchParams({ scope })}`);
}

export function createOxygenRequest(payload) {
  return apiRequest("/api/oxygen/requests", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getOxygenMatches(requestId) {
  return apiRequest(`/api/oxygen/requests/${requestId}/matches`);
}

export function getOxygenOffers() {
  return apiRequest("/api/oxygen/offers");
}

export function submitOxygenOffer(requestId, payload) {
  return apiRequest(`/api/oxygen/requests/${requestId}/offers`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function acceptOxygenOffer(offerId) {
  return apiRequest(`/api/oxygen/offers/${offerId}/accept`, {
    method: "POST",
  });
}

export function declineOxygenOffer(offerId) {
  return apiRequest(`/api/oxygen/offers/${offerId}/decline`, {
    method: "POST",
  });
}

export function withdrawOxygenOffer(offerId) {
  return apiRequest(`/api/oxygen/offers/${offerId}/withdraw`, {
    method: "POST",
  });
}

export function getOxygenTransfers() {
  return apiRequest("/api/oxygen/transfers");
}

export function dispatchOxygenTransfer(transferId, payload) {
  return apiRequest(`/api/oxygen/transfers/${transferId}/dispatch`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function confirmOxygenReceipt(transferId, payload) {
  return apiRequest(`/api/oxygen/transfers/${transferId}/confirm-receipt`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getOxygenMessages(requestId) {
  return apiRequest(`/api/oxygen/requests/${requestId}/messages`);
}

export function sendOxygenMessage(requestId, payload) {
  return apiRequest(`/api/oxygen/requests/${requestId}/messages`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// --- Central Organization-to-Organization Messaging Workspace ---
export function getMessagingDirectory(params = {}) {
  const clean = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== "") {
      clean.set(k, String(v).trim());
    }
  });
  const q = clean.toString();
  return apiRequest(`/api/messages/directory${q ? `?${q}` : ""}`);
}

export function getConversations(search = "") {
  const q = search.trim() ? `?${new URLSearchParams({ search: search.trim() })}` : "";
  return apiRequest(`/api/messages/conversations${q}`);
}

export function createOrGetConversation(payload) {
  return apiRequest("/api/messages/conversations", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getConversationDetail(conversationId) {
  return apiRequest(`/api/messages/conversations/${conversationId}`);
}

export function sendConversationMessage(conversationId, body) {
  return apiRequest(`/api/messages/conversations/${conversationId}/messages`, {
    method: "POST",
    body: JSON.stringify({ body }),
  });
}

export function markConversationRead(conversationId) {
  return apiRequest(`/api/messages/conversations/${conversationId}/read`, {
    method: "POST",
  });
}

export function removeBloodAvailability(recordId) {
  return apiRequest(`/api/blood-bank/availability/${recordId}`, { method: "DELETE" });
}

export function respondToBloodRequest(requestId, payload) {
  return apiRequest(`/api/blood-bank/requests/${requestId}/respond`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function submitNgoBloodLead(payload) {
  return apiRequest("/api/blood-bank/leads", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getNgoAssistanceRequests(params = {}) {
  const query = new URLSearchParams(params).toString();
  return apiRequest(`/api/ngo/assistance-requests${query ? `?${query}` : ""}`);
}

export function createNgoAssistanceRequest(payload) {
  return apiRequest("/api/ngo/assistance-requests", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function respondToNgoAssistance(requestId, payload) {
  return apiRequest(`/api/ngo/assistance-requests/${requestId}/respond`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function decideNgoAssistanceResponse(responseId, decision) {
  return apiRequest(`/api/ngo/assistance-responses/${responseId}/${decision}`, { method: "POST" });
}

export function updateNgoAssistanceStatus(requestId, status) {
  return apiRequest(`/api/ngo/assistance-requests/${requestId}/status/${status}`, { method: "PATCH" });
}

export function getNgoAssistanceMessages(requestId) {
  return apiRequest(`/api/ngo/assistance-requests/${requestId}/messages`);
}

export function sendNgoAssistanceMessage(requestId, body) {
  return apiRequest(`/api/ngo/assistance-requests/${requestId}/messages`, {
    method: "POST",
    body: JSON.stringify({ body }),
  });
}

export function getAgentRecommendations() {
  return apiRequest("/api/agent/recommendations");
}

export function getAgentMetrics() {
  return apiRequest("/api/agent/metrics");
}
