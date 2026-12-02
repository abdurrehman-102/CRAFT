const API_BASE_URL = "http://127.0.0.1:8000/api/curriculum";

export async function fetchCurriculumRoadmap(token) {
  const response = await fetch(`${API_BASE_URL}/roadmap`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "Unable to load curriculum roadmap.");
  }
  return data;
}

export async function unlockFirstChapter(token) {
  const response = await fetch(`${API_BASE_URL}/unlock-first`, {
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

export async function verifyChapterAccess(token, chapterIndex) {
  const response = await fetch(`${API_BASE_URL}/chapter/${chapterIndex}/access`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "Chapter access denied.");
  }
  return data;
}