const API_BASE_URL = "http://127.0.0.1:8000/api/study";

export async function fetchStudyOverview(token, chapterIndex = null) {
  const url =
    chapterIndex !== null && chapterIndex !== undefined
      ? `${API_BASE_URL}/overview?chapter_index=${chapterIndex}`
      : `${API_BASE_URL}/overview`;

  const response = await fetch(url, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "Failed to load guided study content.");
  }
  return data;
}

export async function markChapterVideoWatched(token, chapterIndex) {
  const response = await fetch(`${API_BASE_URL}/${chapterIndex}/video-watched`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "Failed to record video watch credit.");
  }
  return data;
}

export async function completeStudyLesson(
  token,
  chapterIndex,
  lessonId,
  timeSpentSeconds = 0,
  videoWatched = false
) {
  const response = await fetch(`${API_BASE_URL}/${chapterIndex}/complete-lesson`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({
      lesson_id: lessonId,
      time_spent_seconds: timeSpentSeconds,
      video_watched: videoWatched,
    }),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "Failed to save lesson progress.");
  }
  return data;
}

export function cancelStudySession(token) {
  if (!token) return;
  try {
    fetch(`${API_BASE_URL}/cancel-session`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      keepalive: true,
    }).catch(() => {});
  } catch {
    // Ignore background cancel errors
  }
}