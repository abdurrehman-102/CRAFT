import React, { useState, useEffect, useRef, useMemo, useCallback } from "react";
import {
  fetchAskChaptersScope,
  fetchAskSessions,
  fetchAskSessionDetail,
  deleteAskSession,
  streamAskCraftQuery,
} from "../api/askApi";

const ASK_HANDOFF_FLAG_KEY = "craft_in_ask_handoff_v2";

const CASUAL_GREETING_REGEX =
  /^(hi|hello|hey|salam|assalam|aoa|kaise ho|kaise hu|kesy ho|kya hal|kya haal|theek ho|thik ho|thek ho|mei thek|main theek|shukriya|thanks|ok|okay|bye|good morning|good evening|good night|tutor sab)\b/i;

const GENERAL_START_REGEX =
  /\b(start|shuru|kidhr|kahan|programming|begin|beginner|roadmap)\b/i;

function isCasualGreeting(text) {
  const clean = (text || "").trim().toLowerCase();
  if (!clean) return false;
  const words = clean.split(/\s+/).filter(Boolean);
  return words.length <= 6 && CASUAL_GREETING_REGEX.test(clean);
}

function isGeneralStartQuestion(text) {
  return GENERAL_START_REGEX.test((text || "").trim());
}

function sanitizeRawHtmlBreaks(rawText) {
  return String(rawText || "").replace(/<br\s*\/?>/gi, "\n");
}

function formatCitationTitle(rawTitle) {
  if (!rawTitle) return "Curriculum Reference";
  let cleaned = String(rawTitle).trim();
  cleaned = cleaned.replace(/^\d+(?:\.[0-9a-zA-Z]+)?\s*[—–\-:]\s*/i, "");
  cleaned = cleaned.replace(/\s*[—–\-]\s*Learn\s*C\+\+\s*$/i, "");
  return cleaned.trim() || rawTitle;
}

function detectIsRunnableCode(codeText, languageTag) {
  const langLower = (languageTag || "").trim().toLowerCase();
  const explicitOutputTags = new Set([
    "output",
    "console",
    "stdout",
    "text",
    "txt",
    "plaintext",
    "result",
    "terminal",
  ]);
  if (explicitOutputTags.has(langLower)) {
    return false;
  }

  const trimmed = (codeText || "").trim();
  if (!trimmed) return false;

  const codeSyntaxRegex =
    /(#include\b|\bint\s+main\s*\(|\bstd::|\bcout\b|\bcin\b|\bprintf\b|\breturn\s+0\s*;|\bclass\s+\w+|\bstruct\s+\w+|\bvoid\s+\w+\s*\(|\bdef\s+\w+\s*\(|\bprint\s*\(|[{};])/;
  return codeSyntaxRegex.test(trimmed);
}

function CodeSnippetCard({ code, language, onOpenInWorkspace }) {
  const [copied, setCopied] = useState(false);
  const langLower = (language || "").trim().toLowerCase();
  const cleanCode = sanitizeRawHtmlBreaks(code);
  const isRunnableCode = detectIsRunnableCode(cleanCode, language);

  const headerLabel = !isRunnableCode
    ? "Sample Program Output"
    : langLower === "python" || langLower === "py"
    ? "Python Example"
    : "C++ Example";

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(cleanCode);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="my-3 overflow-hidden rounded-md border border-slate-800 bg-slate-950 transition-all duration-200">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-slate-900 px-3.5 py-2">
        <span className="font-mono text-[11px] font-semibold text-slate-300">
          {headerLabel}
        </span>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleCopy}
            className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition-colors duration-150 hover:border-blue-500 hover:text-white"
          >
            {copied ? "Copied!" : isRunnableCode ? "Copy Code" : "Copy Output"}
          </button>

          {isRunnableCode && onOpenInWorkspace && (
            <button
              type="button"
              onClick={() => onOpenInWorkspace(cleanCode)}
              className="rounded bg-[#2563EB] px-2.5 py-1 text-[11px] font-semibold text-white transition-colors duration-150 hover:bg-[#1D4ED8]"
            >
              Open in Workspace
            </button>
          )}
        </div>
      </div>

      <pre className="overflow-x-auto p-3.5 font-mono text-xs leading-relaxed text-slate-100">
        <code>{cleanCode}</code>
      </pre>
    </div>
  );
}

function renderInlineFormatting(text) {
  if (!text) return null;
  const cleaned = sanitizeRawHtmlBreaks(text);
  const lines = cleaned.split("\n");

  return lines.map((lineStr, lineIdx) => {
    const tokens = lineStr.split(/(`[^`]+`|\*\*[^*]+\*\*|\*[^*\n]+\*)/g);
    const renderedLine = tokens.map((part, idx) => {
      if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
        return (
          <code
            key={idx}
            className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#2563EB] dark:bg-slate-800 dark:text-blue-400"
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
        return (
          <strong key={idx} className="font-bold text-[#0F172A] dark:text-white">
            {part.slice(2, -2)}
          </strong>
        );
      }
      if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
        return (
          <em key={idx} className="italic text-[#0F172A] dark:text-slate-100">
            {part.slice(1, -1)}
          </em>
        );
      }
      return <React.Fragment key={idx}>{part}</React.Fragment>;
    });

    return (
      <React.Fragment key={lineIdx}>
        {lineIdx > 0 && <br />}
        {renderedLine}
      </React.Fragment>
    );
  });
}

function parseTableCells(rowLine) {
  let trimmed = rowLine.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
  return trimmed.split("|").map((cell) => cell.trim());
}

function isMarkdownTableSeparator(line) {
  const trimmed = line.trim();
  if (!trimmed.includes("|")) return false;
  const cells = parseTableCells(trimmed);
  return (
    cells.length > 0 &&
    cells.every((cell) => /^:?-{2,}:?$/.test(cell.replace(/\s+/g, "")))
  );
}

function MarkdownTableCard({ headerRow, bodyRows }) {
  return (
    <div className="my-3 overflow-x-auto rounded-md border border-[#E2E8F0] bg-white transition-all duration-200 dark:border-slate-800 dark:bg-slate-900">
      <table className="min-w-full border-collapse text-left text-xs">
        <thead>
          <tr className="border-b border-[#E2E8F0] bg-[#F1F5F9] dark:border-slate-800 dark:bg-slate-950">
            {headerRow.map((headCell, hIdx) => (
              <th
                key={hIdx}
                className="border-r border-[#E2E8F0] px-3.5 py-2.5 font-bold text-[#0F172A] last:border-r-0 dark:border-slate-800 dark:text-white"
              >
                {renderInlineFormatting(headCell)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-[#E2E8F0] dark:divide-slate-800">
          {bodyRows.map((row, rIdx) => (
            <tr
              key={rIdx}
              className="odd:bg-white even:bg-[#F8FAFC]/70 dark:odd:bg-slate-900 dark:even:bg-slate-950/50"
            >
              {headerRow.map((_, cIdx) => (
                <td
                  key={cIdx}
                  className="border-r border-[#E2E8F0] px-3.5 py-2.5 align-top leading-relaxed text-[#0F172A] last:border-r-0 dark:border-slate-800 dark:text-slate-200"
                >
                  {renderInlineFormatting(row[cIdx] || "")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function renderTextAndTablesSegment(segment, segKey) {
  const rawLines = sanitizeRawHtmlBreaks(segment).split("\n");
  const elements = [];
  let i = 0;

  while (i < rawLines.length) {
    const line = rawLines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    if (
      trimmed.includes("|") &&
      i + 1 < rawLines.length &&
      isMarkdownTableSeparator(rawLines[i + 1])
    ) {
      const headerRow = parseTableCells(trimmed);
      i += 2;
      const bodyRows = [];
      while (i < rawLines.length) {
        const rowTrimmed = rawLines[i].trim();
        if (!rowTrimmed || !rowTrimmed.includes("|")) break;
        if (!isMarkdownTableSeparator(rowTrimmed)) {
          bodyRows.push(parseTableCells(rowTrimmed));
        }
        i += 1;
      }
      elements.push(
        <MarkdownTableCard
          key={`${segKey}-tbl-${i}`}
          headerRow={headerRow}
          bodyRows={bodyRows}
        />
      );
      continue;
    }

    if (/^(-{3,}|\*{3,})$/.test(trimmed)) {
      elements.push(
        <hr
          key={`${segKey}-hr-${i}`}
          className="my-3 border-[#E2E8F0] dark:border-slate-800"
        />
      );
      i += 1;
      continue;
    }

    if (trimmed.startsWith("### ")) {
      elements.push(
        <h4
          key={`${segKey}-h4-${i}`}
          className="pt-2 text-sm font-bold text-[#0F172A] dark:text-white"
        >
          {renderInlineFormatting(trimmed.slice(4))}
        </h4>
      );
      i += 1;
      continue;
    }

    if (trimmed.startsWith("## ")) {
      elements.push(
        <h3
          key={`${segKey}-h3-${i}`}
          className="pt-2 text-base font-bold text-[#0F172A] dark:text-white"
        >
          {renderInlineFormatting(trimmed.slice(3))}
        </h3>
      );
      i += 1;
      continue;
    }

    if (trimmed.startsWith("> ")) {
      elements.push(
        <blockquote
          key={`${segKey}-bq-${i}`}
          className="rounded-r-md border-l-2 border-[#2563EB] bg-[#EFF6FF]/60 px-3 py-2 text-xs text-[#475569] dark:border-blue-500 dark:bg-blue-950/30 dark:text-slate-300"
        >
          {renderInlineFormatting(trimmed.slice(2))}
        </blockquote>
      );
      i += 1;
      continue;
    }

    if (/^[-*]\s+/.test(trimmed)) {
      elements.push(
        <div key={`${segKey}-ul-${i}`} className="flex items-start gap-2 pl-2">
          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#2563EB]" />
          <p className="flex-1">
            {renderInlineFormatting(trimmed.replace(/^[-*]\s+/, ""))}
          </p>
        </div>
      );
      i += 1;
      continue;
    }

    if (/^\d+\.\s+/.test(trimmed)) {
      elements.push(
        <p key={`${segKey}-ol-${i}`} className="pl-1">
          {renderInlineFormatting(trimmed)}
        </p>
      );
      i += 1;
      continue;
    }

    elements.push(
      <p key={`${segKey}-p-${i}`}>{renderInlineFormatting(line)}</p>
    );
    i += 1;
  }

  return (
    <div key={segKey} className="space-y-1.5">
      {elements}
    </div>
  );
}

function FormattedAssistantBody({ content, isStreaming, onOpenInWorkspace }) {
  const safeContent = sanitizeRawHtmlBreaks(content);

  if (!safeContent && isStreaming) {
    return (
      <div className="flex items-center gap-2 py-1 text-xs text-[#64748B] dark:text-slate-400">
        <span className="h-2 w-2 animate-pulse rounded-full bg-[#2563EB]" />
        <span>Generating explanation...</span>
      </div>
    );
  }

  const segments = safeContent.split(/(```[\s\S]*?```)/g);
  let lastRenderedOutputText = "";

  return (
    <div className="space-y-2.5 text-xs leading-relaxed text-[#0F172A] sm:text-[13px] dark:text-slate-200">
      {segments.map((segment, segIdx) => {
        if (!segment) return null;

        if (segment.startsWith("```") && segment.endsWith("```")) {
          const match = segment.match(/^```([a-zA-Z0-9_+-]*)\n?([\s\S]*?)```$/);
          const lang = match ? match[1] : "cpp";
          const codeBody = match ? match[2].trim() : segment.slice(3, -3).trim();
          const isRunnable = detectIsRunnableCode(codeBody, lang);

          if (!isRunnable) {
            const normalizedOut = codeBody.replace(/\s+/g, " ").trim();
            if (normalizedOut && normalizedOut === lastRenderedOutputText) {
              return null;
            }
            lastRenderedOutputText = normalizedOut;
          } else {
            lastRenderedOutputText = "";
          }

          return (
            <CodeSnippetCard
              key={segIdx}
              code={codeBody}
              language={lang}
              onOpenInWorkspace={onOpenInWorkspace}
            />
          );
        }

        if (segment.startsWith("```") && isStreaming) {
          const lines = segment.split("\n");
          const lang = lines[0].replace("```", "").trim() || "cpp";
          const partialCode = lines.slice(1).join("\n");
          return (
            <CodeSnippetCard
              key={segIdx}
              code={partialCode}
              language={lang}
              onOpenInWorkspace={null}
            />
          );
        }

        return renderTextAndTablesSegment(segment, `seg-${segIdx}`);
      })}
      {isStreaming && (
        <span className="inline-block h-3.5 w-1.5 animate-pulse bg-[#2563EB] align-middle" />
      )}
    </div>
  );
}

export default function AskCraftPage({
  token,
  initialQuery = "",
  onClearInitialQuery,
  onOpenInWorkspace,
  onNavigate,
}) {
  const [sessions, setSessions] = useState([]);
  const [scopeMetadata, setScopeMetadata] = useState({
    all_unlocked: false,
    unlocked_count: 1,
    total_count: 17,
    unlocked_indices: [1],
    open_suggested_questions: [],
    chapters: [],
  });

  const [scopeMode, setScopeMode] = useState("open");
  const [selectedChapter, setSelectedChapter] = useState(null);
  const [chapterDropdownOpen, setChapterDropdownOpen] = useState(false);

  const [activeSessionId, setActiveSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [inputQuery, setInputQuery] = useState("");
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [loadingChat, setLoadingChat] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const [agentStatus, setAgentStatus] = useState("");
  const [error, setError] = useState("");
  const [hasActiveStudyTimer, setHasActiveStudyTimer] = useState(false);

  const abortControllerRef = useRef(null);
  const chatScrollContainerRef = useRef(null);
  const userScrolledUpRef = useRef(false);
  const smoothScrollRafRef = useRef(null);
  const initialDispatchedRef = useRef(false);
  const dropdownRef = useRef(null);

  useEffect(() => {
    document.title = "Ask CRAFT";
    try {
      setHasActiveStudyTimer(sessionStorage.getItem(ASK_HANDOFF_FLAG_KEY) === "1");
    } catch {
      setHasActiveStudyTimer(false);
    }
  }, []);

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setChapterDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  useEffect(() => {
    let mounted = true;
    async function loadInitialData() {
      if (!token) return;
      setLoadingSessions(true);
      setError("");

      fetchAskChaptersScope(token)
        .then((scopeInfo) => {
          if (mounted && scopeInfo) {
            setScopeMetadata(scopeInfo);
          }
        })
        .catch(() => {});

      try {
        const list = await fetchAskSessions(token);
        if (!mounted) return;
        setSessions(list);

        if (!initialQuery && list.length > 0 && !activeSessionId) {
          const latestId = list[0].session_id;
          setActiveSessionId(latestId);
          const detail = await fetchAskSessionDetail(token, latestId);
          if (mounted) {
            setMessages(detail.messages || []);
          }
        }
      } catch (err) {
        if (mounted) setError(err.message);
      } finally {
        if (mounted) setLoadingSessions(false);
      }
    }
    loadInitialData();
    return () => {
      mounted = false;
    };
  }, [token]);

  useEffect(() => {
    if (!token || !initialQuery || initialDispatchedRef.current) return;
    initialDispatchedRef.current = true;

    const queryToSend = initialQuery.trim();
    if (onClearInitialQuery) {
      onClearInitialQuery();
    }

    if (queryToSend) {
      startNewChatAndSend(queryToSend, "open", null);
    }
  }, [token, initialQuery]);

  const glideToBottom = useCallback(() => {
    if (smoothScrollRafRef.current) return;

    const step = () => {
      const el = chatScrollContainerRef.current;
      if (!el || userScrolledUpRef.current) {
        smoothScrollRafRef.current = null;
        return;
      }

      const target = el.scrollHeight - el.clientHeight;
      const diff = target - el.scrollTop;

      if (diff <= 1) {
        el.scrollTop = target;
        smoothScrollRafRef.current = null;
        return;
      }

      el.scrollTop += Math.max(1, diff * 0.22);
      smoothScrollRafRef.current = requestAnimationFrame(step);
    };

    smoothScrollRafRef.current = requestAnimationFrame(step);
  }, []);

  useEffect(() => {
    return () => {
      if (smoothScrollRafRef.current) {
        cancelAnimationFrame(smoothScrollRafRef.current);
      }
    };
  }, []);

  const handleUserWheel = (e) => {
    if (e.deltaY < 0) {
      userScrolledUpRef.current = true;
      if (smoothScrollRafRef.current) {
        cancelAnimationFrame(smoothScrollRafRef.current);
        smoothScrollRafRef.current = null;
      }
    }
  };

  const handleChatScroll = () => {
    const el = chatScrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    if (distanceFromBottom <= 24) {
      userScrolledUpRef.current = false;
    }
  };

  useEffect(() => {
    if (!userScrolledUpRef.current) {
      glideToBottom();
    }
  }, [messages, agentStatus, glideToBottom]);

  const activeSuggestedQuestions = useMemo(() => {
    if (scopeMode === "open") {
      return scopeMetadata.open_suggested_questions || [];
    }

    if (selectedChapter) {
      const chObj = (scopeMetadata.chapters || []).find(
        (c) => c.chapter_index === selectedChapter
      );
      return chObj?.suggested_questions || [];
    }

    const unlockedList = (scopeMetadata.chapters || []).filter((c) => c.unlocked);
    const collected = [];
    for (const ch of [...unlockedList].reverse()) {
      for (const q of ch.suggested_questions || []) {
        if (!collected.includes(q)) collected.push(q);
        if (collected.length >= 5) break;
      }
      if (collected.length >= 5) break;
    }
    return collected;
  }, [scopeMode, selectedChapter, scopeMetadata]);

  const selectedChapterLabel = useMemo(() => {
    if (!selectedChapter) {
      return "All Unlocked Chapters";
    }

    const found = (scopeMetadata.chapters || []).find(
      (c) => c.chapter_index === selectedChapter
    );
    return found
      ? `Chapter ${found.chapter_index}: ${found.title}`
      : `Chapter ${selectedChapter}`;
  }, [selectedChapter, scopeMetadata]);

  const handleSelectSession = async (sessionId) => {
    if (isStreaming || sessionId === activeSessionId) return;
    setLoadingChat(true);
    setError("");
    userScrolledUpRef.current = false;
    try {
      const detail = await fetchAskSessionDetail(token, sessionId);
      setActiveSessionId(sessionId);
      setMessages(detail.messages || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingChat(false);
    }
  };

  const handleNewChat = () => {
    if (isStreaming && abortControllerRef.current) {
      abortControllerRef.current.abort();
      setIsStreaming(false);
    }
    userScrolledUpRef.current = false;
    setActiveSessionId(null);
    setMessages([]);
    setAgentStatus("");
    setError("");
  };

  const handleDeleteSession = async (e, sessionId) => {
    e.stopPropagation();
    if (isStreaming) return;
    try {
      await deleteAskSession(token, sessionId);
      setSessions((prev) => prev.filter((s) => s.session_id !== sessionId));
      if (activeSessionId === sessionId) {
        setActiveSessionId(null);
        setMessages([]);
      }
    } catch (err) {
      setError(err.message);
    }
  };

  const executeStreamingQuery = async (
    questionText,
    targetSessionId,
    overrideMode = scopeMode,
    overrideChapter = selectedChapter
  ) => {
    const trimmed = questionText.trim();
    if (!trimmed || isStreaming) return;

    setError("");
    setInputQuery("");
    setIsStreaming(true);
    userScrolledUpRef.current = false;
    setAgentStatus("Understanding your question...");

    const isGreeting = isCasualGreeting(trimmed);

    const userMsg = {
      role: "user",
      content: trimmed,
      timestamp: new Date().toISOString(),
    };

    const assistantPlaceholder = {
      role: "assistant",
      content: "",
      in_scope: true,
      citations: [],
      isGreeting,
      locked_chapter_notice: null,
      chapter_scope_mismatch: null,
      isStreaming: true,
    };

    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);

    const controller = new AbortController();
    abortControllerRef.current = controller;
    let resolvedSessionId = targetSessionId;

    try {
      await streamAskCraftQuery({
        token,
        query: trimmed,
        sessionId: targetSessionId,
        scopeMode: overrideMode,
        selectedChapter: overrideMode === "chapters" ? overrideChapter : null,
        signal: controller.signal,
        onSession: (sessData) => {
          resolvedSessionId = sessData.session_id;
          setActiveSessionId(sessData.session_id);
          setSessions((prev) => {
            const exists = prev.some((s) => s.session_id === sessData.session_id);
            const updatedEntry = {
              session_id: sessData.session_id,
              title: sessData.title || trimmed.slice(0, 50),
              updated_at: new Date().toISOString(),
            };
            if (exists) {
              return [
                updatedEntry,
                ...prev.filter((s) => s.session_id !== sessData.session_id),
              ];
            }
            return [updatedEntry, ...prev];
          });
        },
        onStatus: (st) => {
          setAgentStatus(st.message || "");
        },
        onMetadata: (meta) => {
          setMessages((prev) => {
            const copy = [...prev];
            const lastIdx = copy.length - 1;
            if (lastIdx >= 0 && copy[lastIdx].role === "assistant") {
              copy[lastIdx] = {
                ...copy[lastIdx],
                in_scope: meta.in_scope !== false,
                citations: isGreeting ? [] : meta.citations || [],
                locked_chapter_notice: meta.locked_chapter_notice || null,
                chapter_scope_mismatch: meta.chapter_scope_mismatch || null,
              };
            }
            return copy;
          });
        },
        onToken: (tok) => {
          const piece = tok.text || "";
          setMessages((prev) => {
            const copy = [...prev];
            const lastIdx = copy.length - 1;
            if (lastIdx >= 0 && copy[lastIdx].role === "assistant") {
              copy[lastIdx] = {
                ...copy[lastIdx],
                content: sanitizeRawHtmlBreaks((copy[lastIdx].content || "") + piece),
              };
            }
            return copy;
          });
        },
        onDone: (doneData) => {
          setMessages((prev) => {
            const copy = [...prev];
            const lastIdx = copy.length - 1;
            if (lastIdx >= 0 && copy[lastIdx].role === "assistant") {
              copy[lastIdx] = {
                ...copy[lastIdx],
                content: sanitizeRawHtmlBreaks(
                  doneData.full_text || copy[lastIdx].content
                ),
                in_scope: doneData.in_scope !== false,
                citations: isGreeting
                  ? []
                  : doneData.citations || copy[lastIdx].citations,
                locked_chapter_notice:
                  doneData.locked_chapter_notice || copy[lastIdx].locked_chapter_notice,
                chapter_scope_mismatch:
                  doneData.chapter_scope_mismatch || copy[lastIdx].chapter_scope_mismatch,
                isStreaming: false,
              };
            }
            return copy;
          });
          setAgentStatus("");
        },
        onError: (errObj) => {
          setError(errObj.message || "Unable to complete response.");
        },
      });
    } catch (err) {
      if (err.name !== "AbortError") {
        setError(err.message);
      }
      setMessages((prev) => {
        const copy = [...prev];
        const lastIdx = copy.length - 1;
        if (lastIdx >= 0 && copy[lastIdx].role === "assistant") {
          copy[lastIdx] = { ...copy[lastIdx], isStreaming: false };
        }
        return copy;
      });
    } finally {
      setIsStreaming(false);
      setAgentStatus("");
      abortControllerRef.current = null;
      if (resolvedSessionId) {
        setActiveSessionId(resolvedSessionId);
      }
    }
  };

  const startNewChatAndSend = (
    questionText,
    overrideMode = scopeMode,
    overrideChapter = selectedChapter
  ) => {
    setActiveSessionId(null);
    setMessages([]);
    executeStreamingQuery(questionText, null, overrideMode, overrideChapter);
  };

  const handleSwitchToOpenAndAsk = (originalQuestion) => {
    setScopeMode("open");
    setSelectedChapter(null);
    executeStreamingQuery(originalQuestion, activeSessionId, "open", null);
  };

  const handleFormSubmit = (e) => {
    e.preventDefault();
    if (!inputQuery.trim() || isStreaming) return;
    executeStreamingQuery(inputQuery, activeSessionId, scopeMode, selectedChapter);
  };

  return (
    <div className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
      {hasActiveStudyTimer && onNavigate && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#2563EB]/30 bg-[#EFF6FF] px-4 py-2.5 text-xs transition-all duration-200 dark:border-blue-800 dark:bg-blue-950/40">
          <span className="font-medium text-[#0F172A] dark:text-slate-200">
            Your Guided Study lesson timer is running in the background while you explore this topic.
          </span>
          <button
            type="button"
            onClick={() => onNavigate("study")}
            className="rounded bg-[#2563EB] px-3 py-1 text-[11px] font-semibold text-white transition-colors duration-150 hover:bg-[#1D4ED8]"
          >
            &larr; Return to Active Study Lesson
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left Sidebar */}
        <aside className="lg:col-span-3">
          <div className="flex h-[calc(100vh-9.5rem)] min-h-[560px] flex-col rounded-md border border-[#E2E8F0] bg-white p-4 transition-colors duration-200 dark:border-slate-800 dark:bg-slate-900">
            <button
              type="button"
              onClick={handleNewChat}
              disabled={isStreaming}
              className="w-full shrink-0 rounded-md bg-[#2563EB] px-4 py-2.5 text-xs font-semibold text-white transition-all duration-150 hover:bg-[#1D4ED8] disabled:opacity-50"
            >
              + New Question
            </button>

            <div className="mt-4 flex min-h-0 flex-1 flex-col border-t border-[#E2E8F0] pt-3 dark:border-slate-800">
              <p className="shrink-0 text-[11px] font-bold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                Recent Sessions
              </p>

              {loadingSessions ? (
                <p className="mt-3 text-xs text-[#64748B] dark:text-slate-400">
                  Loading history...
                </p>
              ) : sessions.length === 0 ? (
                <p className="mt-3 text-xs leading-relaxed text-[#64748B] dark:text-slate-400">
                  No saved sessions yet. Ask a question to start your first thread.
                </p>
              ) : (
                <div className="mt-2.5 flex-1 space-y-1.5 overflow-y-auto pr-1">
                  {sessions.map((sess) => {
                    const isSelected = sess.session_id === activeSessionId;
                    return (
                      <div
                        key={sess.session_id}
                        onClick={() => handleSelectSession(sess.session_id)}
                        role="button"
                        tabIndex={0}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") handleSelectSession(sess.session_id);
                        }}
                        className={`group flex cursor-pointer items-center justify-between gap-2 rounded-md border px-3 py-2.5 text-left text-xs transition-all duration-150 ${
                          isSelected
                            ? "border-[#2563EB] bg-[#EFF6FF] font-semibold text-[#2563EB] dark:border-blue-500 dark:bg-blue-950/40 dark:text-blue-400"
                            : "border-transparent bg-[#F8FAFC] text-[#0F172A] hover:border-[#E2E8F0] hover:bg-white dark:bg-slate-950/60 dark:text-slate-200 dark:hover:border-slate-800 dark:hover:bg-slate-950"
                        }`}
                      >
                        <span className="truncate">{sess.title}</span>
                        <button
                          type="button"
                          title="Delete session"
                          onClick={(e) => handleDeleteSession(e, sess.session_id)}
                          className="shrink-0 rounded px-1.5 py-0.5 text-[11px] text-[#94A3B8] opacity-0 transition-opacity duration-150 hover:bg-red-50 hover:text-[#DC2626] group-hover:opacity-100 dark:hover:bg-red-950/50"
                        >
                          &times;
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </aside>

        {/* Right Main Chat Area */}
        <section className="flex h-[calc(100vh-9.5rem)] min-h-[560px] flex-col rounded-md border border-[#E2E8F0] bg-white transition-colors duration-200 dark:border-slate-800 dark:bg-slate-900 lg:col-span-9">
          {/* Clean Header */}
          <div className="shrink-0 border-b border-[#E2E8F0] px-6 py-4 dark:border-slate-800">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h1 className="text-base font-bold text-[#0F172A] dark:text-white">
                Ask CRAFT
              </h1>

              <div className="flex flex-wrap items-center gap-2">
                {agentStatus && (
                  <span className="inline-flex items-center gap-2 rounded-md border border-[#2563EB]/30 bg-[#EFF6FF] px-3 py-1.5 text-[11px] font-semibold text-[#2563EB] transition-all duration-200 dark:border-blue-800 dark:bg-blue-950/50 dark:text-blue-400">
                    <span className="h-2 w-2 animate-ping rounded-full bg-[#2563EB]" />
                    {agentStatus}
                  </span>
                )}

                <div className="inline-flex rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-0.5 dark:border-slate-800 dark:bg-slate-950">
                  <button
                    type="button"
                    onClick={() => {
                      setScopeMode("open");
                      setChapterDropdownOpen(false);
                    }}
                    className={`rounded px-3 py-1.5 text-xs font-semibold transition-all duration-150 ${
                      scopeMode === "open"
                        ? "bg-[#2563EB] text-white shadow-xs"
                        : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
                    }`}
                  >
                    Open Curriculum
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setScopeMode("chapters");
                      setChapterDropdownOpen(true);
                    }}
                    className={`rounded px-3 py-1.5 text-xs font-semibold transition-all duration-150 ${
                      scopeMode === "chapters"
                        ? "bg-[#2563EB] text-white shadow-xs"
                        : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
                    }`}
                  >
                    Course Chapters
                  </button>
                </div>
              </div>
            </div>

            {scopeMode === "chapters" && (
              <div
                ref={dropdownRef}
                className="relative mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 transition-all duration-200 dark:border-slate-800 dark:bg-slate-950"
              >
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="font-semibold text-[#64748B] dark:text-slate-400">
                    Selected Scope:
                  </span>
                  <span className="font-bold text-[#0F172A] dark:text-white">
                    {selectedChapterLabel}
                  </span>
                </div>

                <button
                  type="button"
                  onClick={() => setChapterDropdownOpen((prev) => !prev)}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded border border-[#E2E8F0] bg-white px-3 py-1 text-xs font-semibold text-[#2563EB] transition-colors duration-150 hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-900 dark:text-blue-400"
                >
                  <span>Change Chapter</span>
                  <span className="transition-transform duration-150">
                    {chapterDropdownOpen ? "▲" : "▼"}
                  </span>
                </button>

                {chapterDropdownOpen && (
                  <div className="absolute right-0 top-full z-30 mt-1.5 max-h-80 w-full max-w-lg overflow-y-auto rounded-md border border-[#E2E8F0] bg-white p-2 shadow-lg transition-all duration-200 dark:border-slate-800 dark:bg-slate-900">
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedChapter(null);
                        setChapterDropdownOpen(false);
                      }}
                      className={`mb-1.5 flex w-full items-center justify-between gap-2 rounded-md border px-3 py-2 text-left text-xs transition-all duration-150 ${
                        selectedChapter === null
                          ? "border-[#2563EB] bg-[#EFF6FF] font-bold text-[#2563EB] dark:border-blue-500 dark:bg-blue-950/50 dark:text-blue-400"
                          : "border-transparent bg-[#F8FAFC] font-semibold text-[#0F172A] hover:border-[#E2E8F0] dark:bg-slate-950 dark:text-slate-200"
                      }`}
                    >
                      <span className="leading-snug">All Unlocked Chapters</span>
                      <span className="shrink-0 rounded bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-400">
                        ACTIVE
                      </span>
                    </button>

                    <div className="my-1.5 border-t border-[#E2E8F0] dark:border-slate-800" />

                    <div className="space-y-1">
                      {(scopeMetadata.chapters || []).map((ch) => {
                        const isSelected = selectedChapter === ch.chapter_index;
                        return (
                          <button
                            key={ch.chapter_index}
                            type="button"
                            disabled={!ch.unlocked}
                            onClick={() => {
                              if (!ch.unlocked) return;
                              setSelectedChapter(ch.chapter_index);
                              setChapterDropdownOpen(false);
                            }}
                            className={`flex w-full items-center justify-between gap-2 rounded-md border px-3 py-2 text-left text-xs transition-all duration-150 ${
                              !ch.unlocked
                                ? "cursor-not-allowed border-transparent bg-slate-50/60 text-[#94A3B8] opacity-65 dark:bg-slate-950/40 dark:text-slate-500"
                                : isSelected
                                ? "border-[#2563EB] bg-[#EFF6FF] font-bold text-[#2563EB] dark:border-blue-500 dark:bg-blue-950/50 dark:text-blue-400"
                                : "border-transparent text-[#0F172A] hover:bg-[#F8FAFC] dark:text-slate-200 dark:hover:bg-slate-950"
                            }`}
                          >
                            <span className="truncate">
                              Ch {ch.chapter_index}: {ch.title}
                            </span>

                            {ch.unlocked ? (
                              <span className="shrink-0 rounded bg-blue-50 px-2 py-0.5 text-[10px] font-bold text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                                Unlocked
                              </span>
                            ) : (
                              <span className="shrink-0 rounded bg-slate-200/80 px-2 py-0.5 text-[10px] font-semibold text-[#64748B] dark:bg-slate-800 dark:text-slate-400">
                                Locked
                              </span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Continuous Inner Scrollable Messages Container */}
          <div
            ref={chatScrollContainerRef}
            onWheel={handleUserWheel}
            onScroll={handleChatScroll}
            className="min-h-0 flex-1 space-y-5 overflow-y-auto p-6"
          >
            {loadingChat ? (
              <div className="py-16 text-center text-xs text-[#64748B] dark:text-slate-400">
                Loading conversation history...
              </div>
            ) : messages.length === 0 ? (
              <div className="mx-auto max-w-2xl py-6 transition-all duration-200">
                <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-5 dark:border-slate-800 dark:bg-slate-950">
                  <h2 className="text-sm font-bold text-[#0F172A] dark:text-white">
                    {scopeMode === "chapters"
                      ? `Practice & Ask — ${selectedChapterLabel}`
                      : "Ask Any Curriculum Concept Question"}
                  </h2>
                  <p className="mt-1 text-xs leading-relaxed text-[#475569] dark:text-slate-400">
                    {scopeMode === "chapters"
                      ? "Your questions and practice quizzes are focused strictly on your selected unlocked chapter scope."
                      : "Explore any programming concept from basic definitions to step-by-step code walkthroughs, edge cases, and interactive practice quizzes."}
                  </p>

                  {activeSuggestedQuestions.length > 0 && (
                    <div className="mt-4">
                      <p className="text-[11px] font-bold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                        Suggested Questions
                      </p>
                      <div className="mt-2.5 space-y-2">
                        {activeSuggestedQuestions.map((qText, idx) => (
                          <button
                            key={idx}
                            type="button"
                            onClick={() => executeStreamingQuery(qText, null)}
                            className="flex w-full items-center justify-between rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2.5 text-left text-xs font-medium text-[#0F172A] transition-all duration-150 hover:border-[#2563EB] hover:text-[#2563EB] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-blue-500 dark:hover:text-blue-400"
                          >
                            <span>{qText}</span>
                            <span className="ml-2 shrink-0 text-[#2563EB]">&rarr;</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              messages.map((msg, mIdx) => {
                if (msg.role === "user") {
                  return (
                    <div
                      key={mIdx}
                      className="flex justify-end transition-all duration-200"
                    >
                      <div className="max-w-2xl rounded-md bg-[#2563EB] px-4 py-3 text-xs leading-relaxed text-white shadow-xs sm:text-[13px]">
                        {msg.content}
                      </div>
                    </div>
                  );
                }

                const prevUserPrompt =
                  mIdx > 0 && messages[mIdx - 1]?.role === "user"
                    ? messages[mIdx - 1].content
                    : "";
                const hideCitationsForGreeting =
                  Boolean(msg.isGreeting) || isCasualGreeting(prevUserPrompt);
                const hideGeneralChapterNotice =
                  isGeneralStartQuestion(prevUserPrompt);

                return (
                  <div
                    key={mIdx}
                    className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC]/80 p-5 transition-all duration-200 dark:border-slate-800 dark:bg-slate-950/70"
                  >
                    {msg.locked_chapter_notice && !hideGeneralChapterNotice && (
                      <div className="mb-3 rounded-md border border-amber-200 bg-amber-50 px-3.5 py-2 text-[11px] font-medium text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300">
                        {msg.locked_chapter_notice.message}
                      </div>
                    )}

                    {msg.in_scope === false && (
                      <div className="mb-3 inline-block rounded bg-amber-100 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-amber-800 dark:bg-amber-950/70 dark:text-amber-300">
                        Syllabus Scope Guardrail
                      </div>
                    )}

                    <FormattedAssistantBody
                      content={msg.content}
                      isStreaming={Boolean(msg.isStreaming)}
                      onOpenInWorkspace={onOpenInWorkspace}
                    />

                    {msg.chapter_scope_mismatch && !msg.isStreaming && (
                      <div className="mt-3">
                        <button
                          type="button"
                          onClick={() =>
                            handleSwitchToOpenAndAsk(
                              msg.chapter_scope_mismatch.original_query
                            )
                          }
                          className="rounded-md bg-[#2563EB] px-3.5 py-2 text-xs font-semibold text-white transition-colors duration-150 hover:bg-[#1D4ED8]"
                        >
                          Switch to Open Curriculum &amp; Ask &rarr;
                        </button>
                      </div>
                    )}

                    {!hideCitationsForGreeting &&
                      msg.in_scope !== false &&
                      msg.citations?.length > 0 &&
                      !msg.isStreaming && (
                        <div className="mt-4 border-t border-[#E2E8F0] pt-3 dark:border-slate-800">
                          <p className="text-[10px] font-bold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                            Verified Syllabus Sources
                          </p>
                          <div className="mt-1.5 flex flex-wrap gap-2">
                            {msg.citations.map((cit, cIdx) => (
                              <a
                                key={cIdx}
                                href={cit.source_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-white px-2.5 py-1 text-[11px] font-medium text-[#2563EB] transition-colors duration-150 hover:border-[#2563EB] dark:border-slate-800 dark:bg-slate-900 dark:text-blue-400"
                              >
                                <span>{formatCitationTitle(cit.title)}</span>
                                <span>&rarr;</span>
                              </a>
                            ))}
                          </div>
                        </div>
                      )}
                  </div>
                );
              })
            )}

            {error && (
              <div className="rounded-md border border-red-200 bg-red-50 p-3.5 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
                {error}
              </div>
            )}
          </div>

          {/* Bottom Question Input Bar */}
          <form
            onSubmit={handleFormSubmit}
            className="shrink-0 border-t border-[#E2E8F0] bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
          >
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
              <input
                type="text"
                value={inputQuery}
                onChange={(e) => setInputQuery(e.target.value)}
                disabled={isStreaming}
                placeholder={
                  scopeMode === "chapters"
                    ? `Ask a concept question or say 'quiz me' within ${selectedChapterLabel}...`
                    : "Ask a concept question or say 'quiz me'..."
                }
                className="w-full flex-1 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 text-xs text-[#0F172A] placeholder:text-[#94A3B8] transition-colors duration-150 focus:border-[#2563EB] focus:bg-white focus:outline-none disabled:opacity-60 dark:border-slate-700 dark:bg-slate-950 dark:text-white dark:placeholder:text-slate-500 dark:focus:border-blue-500 dark:focus:bg-slate-950"
              />
              <button
                type="submit"
                disabled={isStreaming || !inputQuery.trim()}
                className="shrink-0 rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white transition-all duration-150 hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isStreaming ? "Streaming..." : "Send"}
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}