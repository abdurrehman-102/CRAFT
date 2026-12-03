const API_BASE_URL = "http://127.0.0.1:8000/api/ask";
const CURRICULUM_API_URL = "http://127.0.0.1:8000/api/curriculum";

async function parseJsonSafe(response, defaultErrorMessage) {
  const rawText = await response.text();
  if (!rawText) {
    if (!response.ok) {
      throw new Error(defaultErrorMessage);
    }
    return {};
  }

  let data;
  try {
    data = JSON.parse(rawText);
  } catch {
    throw new Error(
      "Backend API returned an unexpected response. Please make sure the FastAPI server is running on port 8000."
    );
  }

  if (!response.ok) {
    throw new Error(data.detail || defaultErrorMessage);
  }
  return data;
}

export async function fetchAskChaptersScope(token) {
  try {
    const response = await fetch(`${API_BASE_URL}/chapters-scope`, {
      method: "GET",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
    });
    return await parseJsonSafe(response, "Failed to load chapter scope data.");
  } catch {
    // Fallback to /api/curriculum so unlocked chapters & titles always load
    const fallbackResp = await fetch(CURRICULUM_API_URL, {
      method: "GET",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
    });
    const currData = await parseJsonSafe(
      fallbackResp,
      "Failed to load curriculum chapters."
    );
    const rawChapters = currData.chapters || [];
    const mappedChapters = rawChapters.map((ch) => {
      const idx = Number(ch.chapter_index);
      const isUnlocked = ch.status === "active" || ch.status === "completed";
      return {
        chapter_index: idx,
        title: ch.title || `Chapter ${idx}`,
        track: ch.track || "Programming Fundamentals",
        language: "C++",
        unlocked: isUnlocked,
        suggested_questions: [
          `Explain the key concepts of ${ch.title || `Chapter ${idx}`} in C++ with an example.`,
        ],
      };
    });

    const unlockedList = mappedChapters.filter((c) => c.unlocked);
    const totalCount = mappedChapters.length || 17;
    return {
      all_unlocked: totalCount > 0 && unlockedList.length === totalCount,
      unlocked_count: unlockedList.length,
      total_count: totalCount,
      unlocked_indices: unlockedList.map((c) => c.chapter_index),
      open_suggested_questions: [
        "What is C++ and how does a basic C++ program work?",
        "What is the difference between variable initialization and assignment in C++?",
        "How do std::cout and std::cin work for input and output?",
      ],
      chapters: mappedChapters,
    };
  }
}

export async function fetchAskSessions(token) {
  const response = await fetch(`${API_BASE_URL}/sessions`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });

  const data = await parseJsonSafe(response, "Failed to load chat sessions.");
  return data.sessions || [];
}

export async function fetchAskSessionDetail(token, sessionId) {
  const response = await fetch(`${API_BASE_URL}/sessions/${sessionId}`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });

  return await parseJsonSafe(response, "Failed to load chat history.");
}

export async function deleteAskSession(token, sessionId) {
  const response = await fetch(`${API_BASE_URL}/sessions/${sessionId}`, {
    method: "DELETE",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
  });

  return await parseJsonSafe(response, "Failed to delete session.");
}

export async function streamAskCraftQuery({
  token,
  query,
  sessionId = null,
  scopeMode = "open",
  selectedChapter = null,
  signal,
  onSession,
  onStatus,
  onMetadata,
  onToken,
  onDone,
  onError,
}) {
  const response = await fetch(`${API_BASE_URL}/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({
      query,
      session_id: sessionId,
      scope_mode: scopeMode,
      selected_chapter: selectedChapter,
    }),
    signal,
  });

  if (!response.ok || !response.body) {
    let errText = "Failed to connect to Ask CRAFT streaming service.";
    try {
      const rawErr = await response.text();
      const errJson = JSON.parse(rawErr);
      errText = errJson.detail || errText;
    } catch {
      // Keep clean default message if non-JSON error returned
    }
    throw new Error(errText);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const processFrame = (rawFrame) => {
    const lines = rawFrame.split("\n");
    let eventName = "message";
    const dataLines = [];

    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }

    if (dataLines.length === 0) return;
    let parsed = {};
    try {
      parsed = JSON.parse(dataLines.join("\n"));
    } catch {
      return;
    }

    if (eventName === "session" && onSession) onSession(parsed);
    else if (eventName === "status" && onStatus) onStatus(parsed);
    else if (eventName === "metadata" && onMetadata) onMetadata(parsed);
    else if (eventName === "token" && onToken) onToken(parsed);
    else if (eventName === "done" && onDone) onDone(parsed);
    else if (eventName === "error" && onError) onError(parsed);
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() || "";

    for (const frame of frames) {
      const trimmed = frame.trim();
      if (trimmed) {
        processFrame(trimmed);
      }
    }
  }

  if (buffer.trim()) {
    processFrame(buffer.trim());
  }
}