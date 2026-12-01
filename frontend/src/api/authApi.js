const API_BASE_URL = "http://127.0.0.1:8000/api/auth";

export async function signupUser(payload) {
  const response = await fetch(`${API_BASE_URL}/signup`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    const errorDetail = Array.isArray(data.detail)
      ? data.detail[0]?.msg
      : data.detail;
    throw new Error(errorDetail || "Registration failed. Please verify your inputs.");
  }
  return data;
}

export async function loginUser(payload) {
  const response = await fetch(`${API_BASE_URL}/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "Invalid email or password.");
  }
  return data;
}

export async function resetPassword(payload) {
  const response = await fetch(`${API_BASE_URL}/reset-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    const errorDetail = Array.isArray(data.detail)
      ? data.detail[0]?.msg
      : data.detail;
    throw new Error(errorDetail || "Unable to reset password.");
  }
  return data;
}

export async function startLearning(token) {
  const response = await fetch(`${API_BASE_URL}/start-learning`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "Unable to unlock Chapter 1.");
  }
  return data;
}