const API_BASE_URL = "http://127.0.0.1:8000/api/dashboard";

export async function fetchDashboardOverview(token) {
  const response = await fetch(`${API_BASE_URL}/overview`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "Failed to load dashboard summary.");
  }
  return data;
}

export const fetchDashboardSummary = fetchDashboardOverview;