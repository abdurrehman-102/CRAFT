const API_BASE = "http://localhost:8000/api/assessments";

export async function fetchAssessmentsOverview(token) {
  const res = await fetch(`${API_BASE}/overview`, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || "Failed to load assessments overview.");
  }
  return data;
}

export async function startAssessmentSession(
  token,
  { mode = "guided", chapterIndex = null, questionCount = null }
) {
  const payload = {
    mode,
    chapter_index: mode === "final_exam" ? null : chapterIndex,
  };
  if (mode === "open" && questionCount) {
    payload.question_count = questionCount;
  }

  const res = await fetch(`${API_BASE}/start`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || "Could not start assessment.");
  }
  return data;
}

export async function submitAssessmentSession(
  token,
  { sessionId, mcqAnswers, partBResponse }
) {
  const res = await fetch(`${API_BASE}/submit`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({
      session_id: sessionId,
      mcq_answers: mcqAnswers,
      part_b_response: partBResponse,
    }),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || "Failed to submit assessment.");
  }
  return data;
}

export async function fetchUserCertificate(token) {
  const res = await fetch(`${API_BASE}/certificate`, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || "Failed to load certificates.");
  }
  return data;
}