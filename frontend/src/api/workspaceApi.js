const BASE_URL = "http://127.0.0.1:8000";

async function parseJsonSafe(response, fallbackMsg) {
  const raw = await response.text();
  if (!raw) {
    if (!response.ok) throw new Error(fallbackMsg);
    return {};
  }
  let data;
  try {
    data = JSON.parse(raw);
  } catch {
    throw new Error(
      "Backend server returned an unexpected response. Make sure FastAPI is running on port 8000."
    );
  }
  if (!response.ok) {
    throw new Error(data.detail || fallbackMsg);
  }
  return data;
}

export async function fetchWorkspaceContext(token) {
  const resp = await fetch(`${BASE_URL}/api/workspace/context`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });
  return await parseJsonSafe(resp, "Failed to load workspace context.");
}

export async function runAndAnalyzeCpp({
  token,
  code,
  stdin = "",
  chapterIndex = null,
  taskContext = null,
  mode = "sandbox",
  sandboxSessionId = null,
  sandboxGoal = "",
}) {
  const resp = await fetch(`${BASE_URL}/api/orchestrate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({
      action: "run_and_analyze",
      code,
      stdin,
      chapter_index: chapterIndex,
      task_context: taskContext,
      mode,
      sandbox_session_id: sandboxSessionId,
      sandbox_goal: sandboxGoal,
    }),
  });
  return await parseJsonSafe(resp, "Failed to run and analyze C++ code.");
}

export async function generateChapterPracticeTask({
  token,
  chapterIndex = null,
  excludeTitles = [],
}) {
  const resp = await fetch(`${BASE_URL}/api/orchestrate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({
      action: "practice_task",
      chapter_index: chapterIndex,
      exclude_titles: excludeTitles,
    }),
  });
  return await parseJsonSafe(resp, "Failed to generate practice challenge.");
}

export async function clarifyPracticeTask({
  token,
  taskContext,
  question,
}) {
  const resp = await fetch(`${BASE_URL}/api/orchestrate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({
      action: "clarify_task",
      task_context: taskContext,
      query: question,
    }),
  });
  return await parseJsonSafe(resp, "Failed to clarify practice scenario.");
}