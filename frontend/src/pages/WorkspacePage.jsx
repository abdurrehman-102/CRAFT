import React, { useState, useEffect, useRef } from "react";
import Editor from "@monaco-editor/react";
import {
  fetchWorkspaceContext,
  runAndAnalyzeCpp,
  generateChapterPracticeTask,
  clarifyPracticeTask,
} from "../api/workspaceApi";

const DEFAULT_STARTER_CPP = `#include <iostream>

int main() {
    std::cout << "Hello, CRAFT!" << '\\n';
    return 0;
}
`;

function createSandboxSessionId() {
  return `sbx_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

function getUserStorageSuffix(token) {
  if (!token) return "guest";
  let hash = 0;
  for (let i = 0; i < token.length; i += 1) {
    hash = (hash * 31 + token.charCodeAt(i)) >>> 0;
  }
  return hash.toString(36);
}

function detectRuntimeInputPrompt(cppSource) {
  const withoutComments = (cppSource || "")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\/\/.*$/gm, "");

  const cinMatch = withoutComments.match(
    /\b(std::cin|cin|std::getline|getline|scanf|getchar)\b/
  );
  if (!cinMatch) {
    return null;
  }

  const beforeCin = withoutComments.slice(0, cinMatch.index);
  const coutStrings = [...beforeCin.matchAll(/cout\s*<<[\s\S]*?"([^"]+)"/g)];
  if (coutStrings.length > 0) {
    return coutStrings[coutStrings.length - 1][1];
  }
  return "Enter program input values:";
}

export default function WorkspacePage({
  token,
  initialCode = "",
  onClearInitialCode,
  themeMode = "system",
  onAskAboutTopic,
}) {
  const storageSuffix = getUserStorageSuffix(token);
  const codeStorageKey = `craft_workspace_code_${storageSuffix}`;
  const goalStorageKey = `craft_workspace_goal_${storageSuffix}`;
  const seenChallengesStorageKey = `craft_seen_challenge_titles_${storageSuffix}`;

  const [code, setCode] = useState(() => {
    try {
      return localStorage.getItem(codeStorageKey) ?? DEFAULT_STARTER_CPP;
    } catch {
      return DEFAULT_STARTER_CPP;
    }
  });

  const [sandboxGoal, setSandboxGoal] = useState(() => {
    try {
      return localStorage.getItem(goalStorageKey) ?? "";
    } catch {
      return "";
    }
  });

  const [sandboxSessionId, setSandboxSessionId] = useState(() =>
    createSandboxSessionId()
  );
  const [workspaceMode, setWorkspaceMode] = useState("sandbox");
  const [unlockedChapters, setUnlockedChapters] = useState([]);
  const [isLoadingContext, setIsLoadingContext] = useState(true);
  const [selectedChapter, setSelectedChapter] = useState("");
  const [activeTask, setActiveTask] = useState(null);
  const [seenTaskTitles, setSeenTaskTitles] = useState(() => {
    try {
      const saved = JSON.parse(
        localStorage.getItem(seenChallengesStorageKey) || "[]"
      );
      return Array.isArray(saved) ? saved : [];
    } catch {
      return [];
    }
  });

  const [clarifyQuery, setClarifyQuery] = useState("");
  const [clarifyReply, setClarifyReply] = useState("");
  const [isClarifying, setIsClarifying] = useState(false);

  const [awaitingTerminalInput, setAwaitingTerminalInput] = useState(false);
  const [terminalPromptText, setTerminalPromptText] = useState("");
  const [runtimeInputBuffer, setRuntimeInputBuffer] = useState("");
  const [lastRuntimeInputUsed, setLastRuntimeInputUsed] = useState("");
  const terminalInputRef = useRef(null);

  const [isRunning, setIsRunning] = useState(false);
  const [isGeneratingTask, setIsGeneratingTask] = useState(false);
  const [executionResult, setExecutionResult] = useState(null);
  const [critiqueResult, setCritiqueResult] = useState(null);
  const [showRawCompilerLog, setShowRawCompilerLog] = useState(false);
  const [showReferenceSolution, setShowReferenceSolution] = useState(false);
  const [copiedFix, setCopiedFix] = useState(false);
  const [error, setError] = useState("");
  const [isDarkTheme, setIsDarkTheme] = useState(false);

  const hasUnlockedChapters = !isLoadingContext && unlockedChapters.length > 0;
  const isSandboxView = workspaceMode === "sandbox" || !hasUnlockedChapters;

  useEffect(() => {
    document.title = "Practice Workspace — CRAFT";
  }, []);

  useEffect(() => {
    const checkDark = () => {
      setIsDarkTheme(document.documentElement.classList.contains("dark"));
    };
    checkDark();
    const observer = new MutationObserver(checkDark);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    });
    return () => observer.disconnect();
  }, [themeMode]);

  useEffect(() => {
    if (awaitingTerminalInput && terminalInputRef.current) {
      terminalInputRef.current.focus();
    }
  }, [awaitingTerminalInput]);

  useEffect(() => {
    try {
      const savedCode = localStorage.getItem(codeStorageKey);
      setCode(savedCode !== null ? savedCode : DEFAULT_STARTER_CPP);
    } catch {
      setCode(DEFAULT_STARTER_CPP);
    }

    try {
      const savedGoal = localStorage.getItem(goalStorageKey);
      setSandboxGoal(savedGoal ?? "");
    } catch {
      setSandboxGoal("");
    }

    try {
      const savedSeen = JSON.parse(
        localStorage.getItem(seenChallengesStorageKey) || "[]"
      );
      setSeenTaskTitles(Array.isArray(savedSeen) ? savedSeen : []);
    } catch {
      setSeenTaskTitles([]);
    }

    setSandboxSessionId(createSandboxSessionId());
    setWorkspaceMode("sandbox");
    setActiveTask(null);
    setClarifyQuery("");
    setClarifyReply("");
    setExecutionResult(null);
    setCritiqueResult(null);
    setShowReferenceSolution(false);
    setAwaitingTerminalInput(false);
    setRuntimeInputBuffer("");
    setShowRawCompilerLog(false);
    setError("");
  }, [codeStorageKey, goalStorageKey, seenChallengesStorageKey]);

  useEffect(() => {
    if (initialCode && initialCode.trim()) {
      setSandboxSessionId(createSandboxSessionId());
      setWorkspaceMode("sandbox");
      setCode(initialCode);
      setSandboxGoal("");
      setActiveTask(null);
      setClarifyReply("");
      setExecutionResult(null);
      setCritiqueResult(null);
      setShowReferenceSolution(false);
      setAwaitingTerminalInput(false);
      setRuntimeInputBuffer("");
      try {
        localStorage.setItem(codeStorageKey, initialCode);
        localStorage.setItem(goalStorageKey, "");
      } catch {
        // Ignore storage errors
      }
      if (onClearInitialCode) {
        onClearInitialCode();
      }
    }
  }, [initialCode, onClearInitialCode, codeStorageKey, goalStorageKey]);

  useEffect(() => {
    let mounted = true;
    async function loadContext() {
      if (!token) {
        setUnlockedChapters([]);
        setSelectedChapter("");
        setWorkspaceMode("sandbox");
        setIsLoadingContext(false);
        return;
      }
      setIsLoadingContext(true);
      try {
        const ctx = await fetchWorkspaceContext(token);
        if (!mounted) return;
        const chapters = Array.isArray(ctx?.unlocked_chapters)
          ? ctx.unlocked_chapters
          : [];
        setUnlockedChapters(chapters);
        if (chapters.length > 0) {
          setSelectedChapter(chapters[chapters.length - 1].chapter_index);
        } else {
          setSelectedChapter("");
          setWorkspaceMode("sandbox");
          setActiveTask(null);
        }
      } catch {
        if (mounted) {
          setUnlockedChapters([]);
          setSelectedChapter("");
          setWorkspaceMode("sandbox");
          setActiveTask(null);
        }
      } finally {
        if (mounted) {
          setIsLoadingContext(false);
        }
      }
    }
    loadContext();
    return () => {
      mounted = false;
    };
  }, [token]);

  useEffect(() => {
    if (!isLoadingContext && unlockedChapters.length === 0 && workspaceMode === "challenge") {
      setWorkspaceMode("sandbox");
      setActiveTask(null);
      setClarifyReply("");
      setShowReferenceSolution(false);
    }
  }, [isLoadingContext, unlockedChapters, workspaceMode]);

  const handleCodeChange = (nextVal) => {
    const updated = nextVal ?? "";
    setCode(updated);
    if (awaitingTerminalInput) {
      setAwaitingTerminalInput(false);
    }
    try {
      localStorage.setItem(codeStorageKey, updated);
    } catch {
      // Ignore storage error
    }
  };

  const handleSandboxGoalChange = (nextGoal) => {
    setSandboxGoal(nextGoal);
    setSandboxSessionId(createSandboxSessionId());
    try {
      localStorage.setItem(goalStorageKey, nextGoal);
    } catch {
      // Ignore storage error
    }
  };

  const handleResetTemplate = () => {
    const isChallenge = hasUnlockedChapters && workspaceMode === "challenge";
    const targetCode = isChallenge ? "" : DEFAULT_STARTER_CPP;
    if (!isChallenge) {
      setSandboxSessionId(createSandboxSessionId());
      setSandboxGoal("");
      try {
        localStorage.setItem(goalStorageKey, "");
      } catch {
        // Ignore storage error
      }
    }
    handleCodeChange(targetCode);
    setExecutionResult(null);
    setCritiqueResult(null);
    setShowReferenceSolution(false);
    setAwaitingTerminalInput(false);
    setRuntimeInputBuffer("");
    setShowRawCompilerLog(false);
    setError("");
  };

  const handleGeneratePracticeTask = async () => {
    if (!hasUnlockedChapters || isGeneratingTask || isRunning || !selectedChapter) {
      return;
    }
    setIsGeneratingTask(true);
    setError("");
    setClarifyQuery("");
    setClarifyReply("");
    setShowReferenceSolution(false);

    try {
      const res = await generateChapterPracticeTask({
        token,
        chapterIndex: Number(selectedChapter),
        excludeTitles: seenTaskTitles,
      });
      if (res.practice_task) {
        const newTask = res.practice_task;
        setActiveTask(newTask);
        if (newTask.title) {
          setSeenTaskTitles((prev) => {
            const next = prev.includes(newTask.title)
              ? prev
              : [...prev.slice(-24), newTask.title];
            try {
              localStorage.setItem(
                seenChallengesStorageKey,
                JSON.stringify(next)
              );
            } catch {
              // Ignore storage error
            }
            return next;
          });
        }
        handleCodeChange("");
        setExecutionResult(null);
        setCritiqueResult(null);
        setAwaitingTerminalInput(false);
        setRuntimeInputBuffer("");
        setShowRawCompilerLog(false);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setIsGeneratingTask(false);
    }
  };

  const handleClarifyScenario = async (e) => {
    e.preventDefault();
    if (!activeTask || !clarifyQuery.trim() || isClarifying) return;
    setIsClarifying(true);
    setError("");

    try {
      const res = await clarifyPracticeTask({
        token,
        taskContext: activeTask,
        question: clarifyQuery.trim(),
      });
      setClarifyReply(res.clarification || "");
      setClarifyQuery("");
    } catch (err) {
      setError(err.message);
    } finally {
      setIsClarifying(false);
    }
  };

  const executeWithStdin = async (stdinPayload) => {
    setIsRunning(true);
    setError("");
    setShowRawCompilerLog(false);
    setShowReferenceSolution(false);
    setLastRuntimeInputUsed(stdinPayload);

    const isChallengeRun = hasUnlockedChapters && workspaceMode === "challenge";

    try {
      const res = await runAndAnalyzeCpp({
        token,
        code,
        stdin: stdinPayload,
        chapterIndex:
          isChallengeRun && selectedChapter ? Number(selectedChapter) : null,
        taskContext: isChallengeRun ? activeTask : null,
        mode: isChallengeRun ? "challenge" : "sandbox",
        sandboxSessionId: isChallengeRun ? null : sandboxSessionId,
        sandboxGoal: isChallengeRun ? "" : sandboxGoal.trim(),
      });
      setExecutionResult(res.execution || null);
      setCritiqueResult(res.critique || null);
    } catch (err) {
      setError(err.message);
    } finally {
      setIsRunning(false);
    }
  };

  const handleRunClick = async () => {
    if (isRunning || !code.trim()) return;
    setError("");

    if (hasUnlockedChapters && workspaceMode === "challenge" && activeTask) {
      setAwaitingTerminalInput(false);
      const sampleStdin = (activeTask.sample_stdin || "").trim();
      await executeWithStdin(sampleStdin ? `${sampleStdin}\n` : "");
      return;
    }

    const promptStr = detectRuntimeInputPrompt(code);
    if (promptStr !== null) {
      setExecutionResult(null);
      setCritiqueResult(null);
      setShowReferenceSolution(false);
      setTerminalPromptText(promptStr);
      setRuntimeInputBuffer("");
      setAwaitingTerminalInput(true);
      return;
    }

    setAwaitingTerminalInput(false);
    await executeWithStdin("");
  };

  const handleOpenCustomInputForChallenge = () => {
    if (isRunning) return;
    const promptStr = detectRuntimeInputPrompt(code) || "Enter custom test input:";
    setExecutionResult(null);
    setCritiqueResult(null);
    setShowReferenceSolution(false);
    setTerminalPromptText(promptStr);
    setRuntimeInputBuffer("");
    setAwaitingTerminalInput(true);
  };

  const handleTerminalInputSubmit = async (e) => {
    e.preventDefault();
    if (isRunning) return;
    const entered = runtimeInputBuffer;
    setAwaitingTerminalInput(false);
    await executeWithStdin(entered.endsWith("\n") ? entered : `${entered}\n`);
  };

  const handleApplyUnlockedFix = (fixedCode) => {
    if (!fixedCode) return;
    handleCodeChange(fixedCode);
    setCopiedFix(true);
    setTimeout(() => setCopiedFix(false), 1800);
  };

  const verdictStyle = (verdict) => {
    if (verdict === "passed") {
      return "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300";
    }
    return "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/50 dark:text-amber-200";
  };

  const displayAttemptCount = critiqueResult
    ? Math.min(Number(critiqueResult.attempt_number || 1), 3)
    : 1;

  return (
    <div className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
      <div className="mb-5 rounded-md border border-[#E2E8F0] bg-white px-5 py-4 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <h1 className="text-base font-bold text-[#0F172A] dark:text-white">
              Practice Workspace
            </h1>
            <span className="rounded bg-[#EFF6FF] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
              C++
            </span>
          </div>

          <div className="inline-flex rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-0.5 dark:border-slate-800 dark:bg-slate-950">
            <button
              type="button"
              onClick={() => {
                setWorkspaceMode("sandbox");
                setSandboxSessionId(createSandboxSessionId());
                setActiveTask(null);
                setClarifyReply("");
                setShowReferenceSolution(false);
              }}
              className={`rounded px-3 py-1.5 text-xs font-semibold transition-colors ${
                isSandboxView
                  ? "bg-[#2563EB] text-white"
                  : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
              }`}
            >
              Free Sandbox
            </button>

            {hasUnlockedChapters && (
              <button
                type="button"
                onClick={() => setWorkspaceMode("challenge")}
                className={`rounded px-3 py-1.5 text-xs font-semibold transition-colors ${
                  workspaceMode === "challenge"
                    ? "bg-[#2563EB] text-white"
                    : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
                }`}
              >
                Practice Challenges
              </button>
            )}
          </div>
        </div>

        {isSandboxView && (
          <div className="mt-3 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 dark:border-slate-800 dark:bg-slate-950">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <label
                htmlFor="sandbox-goal-input"
                className="shrink-0 text-xs font-semibold text-[#0F172A] dark:text-slate-200"
              >
                Expected Behavior / Goal{" "}
                <span className="font-normal text-[#64748B] dark:text-slate-400">
                  (Optional):
                </span>
              </label>

              <div className="flex flex-1 items-center gap-2">
                <input
                  id="sandbox-goal-input"
                  type="text"
                  maxLength={300}
                  value={sandboxGoal}
                  onChange={(e) => handleSandboxGoalChange(e.target.value)}
                  disabled={isRunning}
                  placeholder="e.g., Check if a number is prime, or reverse an array without extra space..."
                  className="w-full flex-1 rounded border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#2563EB] focus:outline-none disabled:opacity-60 dark:border-slate-700 dark:bg-slate-900 dark:text-white dark:placeholder:text-slate-500"
                />

                {sandboxGoal.trim() && (
                  <button
                    type="button"
                    onClick={() => handleSandboxGoalChange("")}
                    disabled={isRunning}
                    className="shrink-0 rounded border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[11px] font-medium text-[#64748B] hover:border-[#2563EB] hover:text-[#2563EB] disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400"
                  >
                    Clear
                  </button>
                )}
              </div>
            </div>
            <p className="mt-1.5 text-[11px] text-[#64748B] dark:text-slate-400">
              Leave blank to auto-detect syntax/runtime issues, or describe what your program should do so Tutor Feedback can verify your logic and build a matching reference solution.
            </p>
          </div>
        )}

        {hasUnlockedChapters && workspaceMode === "challenge" && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 dark:border-slate-800 dark:bg-slate-950">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-semibold text-[#64748B] dark:text-slate-400">
                Select Unlocked Chapter:
              </span>
              <select
                value={selectedChapter}
                onChange={(e) => setSelectedChapter(Number(e.target.value))}
                disabled={isGeneratingTask || isRunning}
                className="rounded border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-[#0F172A] focus:border-[#2563EB] focus:outline-none disabled:opacity-60 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
              >
                {unlockedChapters.map((ch) => (
                  <option key={ch.chapter_index} value={ch.chapter_index}>
                    Ch {ch.chapter_index}: {ch.title}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              onClick={handleGeneratePracticeTask}
              disabled={isGeneratingTask || isRunning || !selectedChapter}
              className="rounded-md bg-[#2563EB] px-3.5 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isGeneratingTask ? "Generating Live Challenge..." : "Generate Challenge"}
            </button>
          </div>
        )}
      </div>

      {hasUnlockedChapters && workspaceMode === "challenge" && activeTask && (
        <div className="mb-5 rounded-md border border-[#2563EB]/30 bg-[#EFF6FF]/60 p-4 dark:border-blue-800 dark:bg-blue-950/30">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-[#2563EB] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
                  Chapter {activeTask.chapter_index} Challenge
                </span>
                {activeTask.adapted_pace && (
                  <span className="rounded border border-[#2563EB]/30 bg-white px-2 py-0.5 text-[10px] font-semibold text-[#2563EB] dark:border-blue-800 dark:bg-slate-900 dark:text-blue-400">
                    Adapted to your profile: {activeTask.adapted_pace}
                  </span>
                )}
              </div>
              <h2 className="mt-1.5 text-sm font-bold text-[#0F172A] dark:text-white">
                {activeTask.title}
              </h2>
              <p className="mt-1 text-xs leading-relaxed text-[#334155] dark:text-slate-300">
                {activeTask.problem_statement}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setActiveTask(null);
                setClarifyReply("");
                setShowReferenceSolution(false);
              }}
              className="rounded border border-[#E2E8F0] bg-white px-2.5 py-1 text-[11px] font-medium text-[#64748B] hover:text-[#0F172A] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400"
            >
              Close
            </button>
          </div>

          {(activeTask.input_format || activeTask.output_format) && (
            <div className="mt-3 grid grid-cols-1 gap-3 border-t border-[#2563EB]/20 pt-3 text-xs sm:grid-cols-2 dark:border-blue-800/60">
              <div>
                <span className="font-bold text-[#0F172A] dark:text-slate-200">
                  Input Format:{" "}
                </span>
                <span className="text-[#475569] dark:text-slate-300">
                  {activeTask.input_format || "Standard input"}
                </span>
              </div>
              <div>
                <span className="font-bold text-[#0F172A] dark:text-slate-200">
                  Output Format:{" "}
                </span>
                <span className="text-[#475569] dark:text-slate-300">
                  {activeTask.output_format || "Standard output"}
                </span>
              </div>
            </div>
          )}

          <div className="mt-3 grid grid-cols-1 gap-3 border-t border-[#2563EB]/20 pt-3 text-xs sm:grid-cols-3 dark:border-blue-800/60">
            <div>
              <span className="font-bold text-[#0F172A] dark:text-slate-200">
                Sample Input:{" "}
              </span>
              <code className="font-mono text-[#2563EB] dark:text-blue-400">
                {activeTask.sample_stdin?.trim() || "(none)"}
              </code>
            </div>
            <div>
              <span className="font-bold text-[#0F172A] dark:text-slate-200">
                Expected Output:{" "}
              </span>
              <code className="font-mono text-emerald-700 dark:text-emerald-400">
                {activeTask.expected_stdout?.trim().replace(/\n/g, " | ") ||
                  activeTask.output_format}
              </code>
            </div>
            <div>
              <span className="font-bold text-[#0F172A] dark:text-slate-200">
                Edge Case Tip:{" "}
              </span>
              <span className="text-[#475569] dark:text-slate-300">
                {activeTask.edge_case_note}
              </span>
            </div>
          </div>

          <div className="mt-3 border-t border-[#2563EB]/20 pt-3 dark:border-blue-800/60">
            <form
              onSubmit={handleClarifyScenario}
              className="flex flex-col gap-2 sm:flex-row sm:items-center"
            >
              <input
                type="text"
                value={clarifyQuery}
                onChange={(e) => setClarifyQuery(e.target.value)}
                disabled={isClarifying}
                placeholder="Ask about this scenario..."
                className="w-full flex-1 rounded-md border border-[#E2E8F0] bg-white px-3 py-2 text-xs text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#2563EB] focus:outline-none disabled:opacity-60 dark:border-slate-700 dark:bg-slate-900 dark:text-white dark:placeholder:text-slate-500"
              />
              <button
                type="submit"
                disabled={isClarifying || !clarifyQuery.trim()}
                className="shrink-0 rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isClarifying ? "Clarifying..." : "Clarify Scenario"}
              </button>
            </form>

            {clarifyReply && (
              <div className="mt-2.5 rounded-md border border-[#2563EB]/25 bg-white p-3 text-xs leading-relaxed text-[#0F172A] dark:border-blue-800/60 dark:bg-slate-900 dark:text-slate-200">
                <span className="font-bold text-[#2563EB] dark:text-blue-400">
                  Scenario Clarification:{" "}
                </span>
                {clarifyReply}
              </div>
            )}
          </div>
        </div>
      )}

      {error && (
        <div className="mb-5 rounded-md border border-red-200 bg-red-50 p-3.5 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="flex flex-col rounded-md border border-[#E2E8F0] bg-white dark:border-slate-800 dark:bg-slate-900 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] px-4 py-3 dark:border-slate-800">
            <span className="font-mono text-xs font-bold text-[#0F172A] dark:text-white">
              main.cpp
            </span>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleResetTemplate}
                disabled={isRunning}
                className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5 text-xs font-medium text-[#475569] hover:border-[#2563EB] hover:text-[#2563EB] disabled:opacity-50 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-300"
              >
                {hasUnlockedChapters && workspaceMode === "challenge"
                  ? "Clear"
                  : "Reset"}
              </button>

              {hasUnlockedChapters && workspaceMode === "challenge" && activeTask && (
                <button
                  type="button"
                  onClick={handleOpenCustomInputForChallenge}
                  disabled={isRunning || !code.trim()}
                  className="rounded border border-[#2563EB] bg-white px-3 py-1.5 text-xs font-semibold text-[#2563EB] transition-colors hover:bg-[#EFF6FF] disabled:opacity-50 dark:border-blue-500 dark:bg-slate-950 dark:text-blue-400"
                >
                  Custom Input
                </button>
              )}

              <button
                type="button"
                onClick={handleRunClick}
                disabled={isRunning || !code.trim()}
                className="rounded-md bg-[#2563EB] px-5 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isRunning ? "Running..." : "Run"}
              </button>
            </div>
          </div>

          <div className="h-[490px] w-full overflow-hidden rounded-b-md">
            <Editor
              height="100%"
              defaultLanguage="cpp"
              language="cpp"
              value={code}
              onChange={handleCodeChange}
              theme={isDarkTheme ? "vs-dark" : "light"}
              options={{
                minimap: { enabled: false },
                fontSize: 13,
                lineNumbers: "on",
                scrollBeyondLastLine: false,
                automaticLayout: true,
                tabSize: 4,
                wordWrap: "on",
                padding: { top: 14, bottom: 14 },
              }}
            />
          </div>
        </div>

        <div className="flex flex-col gap-5 lg:col-span-5">
          <div className="rounded-md border border-[#E2E8F0] bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-2.5 dark:border-slate-800">
              <h2 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                Console Output
              </h2>

              {executionResult && (
                <span
                  className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                    executionResult.compiled && executionResult.exit_code === 0
                      ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-400"
                      : "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                  }`}
                >
                  {executionResult.compiled && executionResult.exit_code === 0
                    ? `Executed (${executionResult.execution_time_ms} ms)`
                    : "Build Stopped"}
                </span>
              )}
            </div>

            {awaitingTerminalInput ? (
              <form
                onSubmit={handleTerminalInputSubmit}
                className="mt-3 rounded-md border border-slate-800 bg-slate-950 p-3.5 font-mono text-xs text-slate-100"
              >
                <p className="text-[11px] text-blue-400">
                  Enter runtime values for std::cin and press Enter:
                </p>
                <div className="mt-2.5 flex flex-wrap items-center gap-2">
                  <span className="text-emerald-400">{terminalPromptText}</span>
                  <input
                    ref={terminalInputRef}
                    type="text"
                    value={runtimeInputBuffer}
                    onChange={(e) => setRuntimeInputBuffer(e.target.value)}
                    placeholder="e.g. 1200 1350"
                    className="min-w-[120px] flex-1 border-b border-blue-500 bg-transparent px-1 py-0.5 font-mono text-xs text-white placeholder:text-slate-500 focus:outline-none"
                  />
                  <button
                    type="submit"
                    className="rounded bg-[#2563EB] px-3 py-1 text-[11px] font-semibold text-white hover:bg-[#1D4ED8]"
                  >
                    Enter
                  </button>
                </div>
              </form>
            ) : !executionResult ? (
              <div className="mt-3 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-center text-xs text-[#64748B] dark:border-slate-800 dark:bg-slate-950 dark:text-slate-400">
                {hasUnlockedChapters && workspaceMode === "challenge" && activeTask
                  ? "Click Run to verify your code against sample and hidden test cases, or Custom Input to test your own values."
                  : "Click Run to execute your C++ program."}
              </div>
            ) : executionResult.compiled && executionResult.exit_code === 0 ? (
              <div className="mt-3 space-y-2.5">
                <div className="rounded-md border border-slate-800 bg-slate-950 p-3.5 font-mono text-xs text-slate-100">
                  {lastRuntimeInputUsed.trim() && (
                    <div className="mb-1.5 text-[11px] text-slate-400">
                      <span className="text-emerald-400">&gt; Test Input: </span>
                      {lastRuntimeInputUsed.trim()}
                    </div>
                  )}
                  <pre className="max-h-44 overflow-auto whitespace-pre-wrap leading-relaxed">
                    {executionResult.stdout || "(Program finished with no output)"}
                  </pre>
                </div>

                {hasUnlockedChapters &&
                  workspaceMode === "challenge" &&
                  activeTask &&
                  critiqueResult?.test_summary && (
                    <div className="flex flex-wrap items-center gap-2 text-[11px]">
                      <span
                        className={`rounded px-2 py-0.5 font-semibold ${
                          critiqueResult.test_summary.sample_passed
                            ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-400"
                            : "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                        }`}
                      >
                        Sample Test:{" "}
                        {critiqueResult.test_summary.sample_passed
                          ? "Passed"
                          : "Mismatch"}
                      </span>

                      {critiqueResult.test_summary.has_hidden_test && (
                        <span
                          className={`rounded px-2 py-0.5 font-semibold ${
                            critiqueResult.test_summary.hidden_passed
                              ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-400"
                              : "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                          }`}
                        >
                          Hidden Edge Test:{" "}
                          {critiqueResult.test_summary.hidden_passed
                            ? "Passed"
                            : "Failed"}
                        </span>
                      )}
                    </div>
                  )}
              </div>
            ) : (
              <div className="mt-3 space-y-2">
                <div className="rounded-md border border-amber-200 bg-amber-50/80 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
                  Compilation did not complete. Follow the step-by-step Tutor Hints below to fix the issue.
                </div>

                {executionResult.stderr && (
                  <div>
                    <button
                      type="button"
                      onClick={() => setShowRawCompilerLog((prev) => !prev)}
                      className="text-[11px] font-medium text-[#64748B] hover:text-[#2563EB] dark:text-slate-400"
                    >
                      {showRawCompilerLog
                        ? "Hide compiler log"
                        : "Show raw compiler log"}
                    </button>

                    {showRawCompilerLog && (
                      <pre className="mt-1.5 max-h-36 overflow-auto rounded-md border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] text-slate-300">
                        <code>{executionResult.stderr}</code>
                      </pre>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="flex-1 rounded-md border border-[#E2E8F0] bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-2.5 dark:border-slate-800">
              <h2 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                Tutor Feedback
              </h2>

              {critiqueResult && critiqueResult.status_verdict !== "passed" && (
                <span className="rounded bg-[#EFF6FF] px-2 py-0.5 text-[10px] font-bold text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                  Attempt {displayAttemptCount} of 3
                </span>
              )}
            </div>

            {!critiqueResult ? (
              <div className="py-10 text-center text-xs leading-relaxed text-[#64748B] dark:text-slate-400">
                Run your code to get line-by-line hints and C++ feedback tailored to your learning pace.
              </div>
            ) : (
              <div className="mt-3 space-y-3.5 text-xs">
                <div
                  className={`rounded-md border px-3.5 py-2.5 ${verdictStyle(
                    critiqueResult.status_verdict
                  )}`}
                >
                  <p className="font-bold">{critiqueResult.verdict_title}</p>
                  <p className="mt-1 leading-relaxed">
                    {critiqueResult.diagnosis_summary}
                  </p>
                </div>

                {critiqueResult.pedagogical_hints?.length > 0 && (
                  <ul className="space-y-2">
                    {critiqueResult.pedagogical_hints.map((hint, idx) => (
                      <li
                        key={idx}
                        className="flex items-start gap-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 leading-relaxed text-[#0F172A] dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200"
                      >
                        <span className="font-bold text-[#2563EB]">
                          {idx + 1}.
                        </span>
                        <span>{hint}</span>
                      </li>
                    ))}
                  </ul>
                )}

                {critiqueResult.edge_case_review && (
                  <p className="rounded-md bg-[#F8FAFC] px-3 py-2 text-[11px] leading-relaxed text-[#475569] dark:bg-slate-950 dark:text-slate-300">
                    {critiqueResult.edge_case_review}
                  </p>
                )}

                {critiqueResult.full_solution_code &&
                  critiqueResult.status_verdict !== "passed" && (
                    <div className="pt-1">
                      {!showReferenceSolution ? (
                        <button
                          type="button"
                          onClick={() => setShowReferenceSolution(true)}
                          className="w-full rounded-md border border-emerald-500 bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-emerald-800 transition-colors hover:bg-emerald-100 dark:border-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300 dark:hover:bg-emerald-950/80"
                        >
                          Show Reference Solution (Attempt 3 Reached)
                        </button>
                      ) : (
                        <div className="overflow-hidden rounded-md border border-emerald-300 bg-slate-950 dark:border-emerald-800">
                          <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900 px-3 py-2">
                            <span className="text-[11px] font-bold text-emerald-400">
                              Reference Solution
                            </span>
                            <div className="flex items-center gap-2">
                              <button
                                type="button"
                                onClick={() =>
                                  handleApplyUnlockedFix(
                                    critiqueResult.full_solution_code
                                  )
                                }
                                className="rounded bg-[#2563EB] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#1D4ED8]"
                              >
                                {copiedFix ? "Loaded!" : "Load in Editor"}
                              </button>
                              <button
                                type="button"
                                onClick={() => setShowReferenceSolution(false)}
                                className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-300 hover:text-white"
                              >
                                Hide
                              </button>
                            </div>
                          </div>
                          <pre className="overflow-x-auto p-3 font-mono text-xs leading-relaxed text-slate-100">
                            <code>{critiqueResult.full_solution_code}</code>
                          </pre>
                        </div>
                      )}
                    </div>
                  )}

                {onAskAboutTopic && critiqueResult.status_verdict !== "passed" && (
                  <div className="border-t border-[#E2E8F0] pt-2.5 dark:border-slate-800">
                    <button
                      type="button"
                      onClick={() =>
                        onAskAboutTopic(
                          `Explain the C++ rule behind: ${critiqueResult.verdict_title}`
                        )
                      }
                      className="text-xs font-semibold text-[#2563EB] hover:underline dark:text-blue-400"
                    >
                      Ask CRAFT about this concept &rarr;
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}