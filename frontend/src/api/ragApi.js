const API_BASE_URL = "http://127.0.0.1:8000/api/rag";

export async function fetchRagStatus(token) {
  const response = await fetch(`${API_BASE_URL}/status`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "Unable to fetch RAG engine status.");
  }
  return data;
}

export async function retrieveGroundedContext(
  token,
  { query, chapter_index = null, top_k = 4 }
) {
  const payload = {
    query,
    top_k,
  };

  if (chapter_index !== null && chapter_index !== "") {
    payload.chapter_index = Number(chapter_index);
  }

  const response = await fetch(`${API_BASE_URL}/retrieve`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "RAG retrieval request failed.");
  }
  return data;
}