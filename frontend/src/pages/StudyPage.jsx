import React, { useState, useEffect, useMemo, useRef } from "react";
import {
  fetchStudyOverview,
  completeStudyLesson,
  cancelStudySession,
} from "../api/studyApi";

const ASK_HANDOFF_FLAG_KEY = "craft_in_ask_handoff_v2";
const OTHER_NAV_LABELS = new Set([
  "dashboard",
  "curriculum",
  "workspace",
  "assessments",
  "sign out",
]);

function formatMinutesSeconds(totalSeconds) {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function CodeOrOutputCard({ block, index, onOpenInWorkspace }) {
  const [copied, setCopied] = useState(false);

  const codeText = typeof block === "string" ? block : block.code;
  const isRunnableCpp = typeof block === "string" ? true : block.kind === "cpp";

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(codeText);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="overflow-hidden rounded-md border border-slate-800 bg-slate-950">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-slate-900 px-3.5 py-2">
        <span className="font-mono text-[11px] font-semibold text-slate-300">
          {isRunnableCpp ? `C++ Example ${index + 1}` : "Expected Program Output"}
        </span>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleCopy}
            className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition-colors hover:border-blue-500 hover:text-white"
          >
            {copied ? "Copied!" : isRunnableCpp ? "Copy Code" : "Copy Output"}
          </button>

          {isRunnableCpp && onOpenInWorkspace && (
            <button
              type="button"
              onClick={() => onOpenInWorkspace(codeText)}
              className="rounded bg-[#2563EB] px-2.5 py-1 text-[11px] font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
            >
              Open in C++ Workspace
            </button>
          )}
        </div>
      </div>

      <pre className="overflow-x-auto p-4 font-mono text-xs leading-relaxed text-slate-100">
        <code>{codeText}</code>
      </pre>
    </div>
  );
}

export default function StudyPage({
  token,
  selectedChapter,
  onSelectChapter,
  onNavigate,
  onAskAboutTopic,
  onOpenInWorkspace,
}) {
  const [activeChapterIndex, setActiveChapterIndex] = useState(
    selectedChapter?.chapter_index || null
  );
  const [studyData, setStudyData] = useState(null);
  const [activeLessonIndex, setActiveLessonIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [markingLesson, setMarkingLesson] = useState(false);
  const [error, setError] = useState("");
  const [gateNotification, setGateNotification] = useState("");

  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [hasScrolledToBottom, setHasScrolledToBottom] = useState(false);
  const lessonBottomRef = useRef(null);
  const tokenRef = useRef(token);

  useEffect(() => {
    tokenRef.current = token;
  }, [token]);

  useEffect(() => {
    document.title = "Guided Study - CRAFT";
  }, []);

  useEffect(() => {
    if (selectedChapter?.chapter_index) {
      setActiveChapterIndex(selectedChapter.chapter_index);
    }
  }, [selectedChapter]);

  // Cancel backend timer on browser refresh/close OR when leaving StudyPage without Ask-CRAFT handoff
  useEffect(() => {
    const handleUnload = () => {
      try {
        sessionStorage.removeItem(ASK_HANDOFF_FLAG_KEY);
      } catch {
        // Ignore
      }
      cancelStudySession(tokenRef.current);
    };

    window.addEventListener("beforeunload", handleUnload);
    return () => {
      window.removeEventListener("beforeunload", handleUnload);
      let inAskHandoff = false;
      try {
        inAskHandoff = sessionStorage.getItem(ASK_HANDOFF_FLAG_KEY) === "1";
      } catch {
        inAskHandoff = false;
      }
      if (!inAskHandoff) {
        cancelStudySession(tokenRef.current);
      }
    };
  }, []);

  useEffect(() => {
    let mounted = true;
    async function loadStudyOverview() {
      if (!token) return;
      setLoading(true);
      setError("");
      setGateNotification("");

      try {
        sessionStorage.removeItem(ASK_HANDOFF_FLAG_KEY);
      } catch {
        // Ignore
      }

      try {
        const data = await fetchStudyOverview(token, activeChapterIndex);
        if (!mounted) return;
        setStudyData(data);

        if (data.has_unlocked_chapter) {
          if (!activeChapterIndex && data.chapter_index) {
            setActiveChapterIndex(data.chapter_index);
          }
          const firstIncompleteIdx = (data.lessons || []).findIndex(
            (l) => !l.is_completed
          );
          setActiveLessonIndex(firstIncompleteIdx >= 0 ? firstIncompleteIdx : 0);
        }
      } catch (err) {
        if (mounted) {
          setError(err.message);
          setStudyData(null);
        }
      } finally {
        if (mounted) setLoading(false);
      }
    }

    loadStudyOverview();
    return () => {
      mounted = false;
    };
  }, [token, activeChapterIndex]);

  const currentLesson = useMemo(() => {
    if (!studyData?.lessons?.length) return null;
    return studyData.lessons[activeLessonIndex] || studyData.lessons[0];
  }, [studyData, activeLessonIndex]);

  // Sequential lesson unlock boundary: only completed lessons + current active lesson are accessible
  const maxUnlockedLessonIndex = useMemo(() => {
    if (!studyData?.lessons?.length) return 0;
    const firstIncomplete = studyData.lessons.findIndex((l) => !l.is_completed);
    return firstIncomplete === -1 ? studyData.lessons.length - 1 : firstIncomplete;
  }, [studyData]);

  // Initialize elapsedSeconds from live backend timer & continue ticking every second
  useEffect(() => {
    if (!currentLesson) return;

    const backendElapsed = Number(currentLesson.server_elapsed_seconds || 0);
    setElapsedSeconds(backendElapsed);
    setHasScrolledToBottom(false);
    window.scrollTo({ top: 0, behavior: "smooth" });

    if (currentLesson.is_completed) return;

    const timer = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);

    return () => clearInterval(timer);
  }, [
    currentLesson?.lesson_id,
    currentLesson?.is_completed,
    currentLesson?.server_elapsed_seconds,
  ]);

  // Detect when student scrolls to the bottom of the active lesson
  useEffect(() => {
    if (!currentLesson || currentLesson.is_completed) return;

    const checkScrollCompletion = () => {
      if (!lessonBottomRef.current) return;
      const rect = lessonBottomRef.current.getBoundingClientRect();
      if (rect.top <= window.innerHeight + 40) {
        setHasScrolledToBottom(true);
      }
    };

    checkScrollCompletion();
    window.addEventListener("scroll", checkScrollCompletion, { passive: true });
    window.addEventListener("resize", checkScrollCompletion);

    return () => {
      window.removeEventListener("scroll", checkScrollCompletion);
      window.removeEventListener("resize", checkScrollCompletion);
    };
  }, [currentLesson]);

  const unlockedChapters = studyData?.unlocked_chapters || [];
  const totalLessons = studyData?.lessons?.length || 0;
  const isLastLessonInChapter =
    totalLessons > 0 && activeLessonIndex >= totalLessons - 1;

  const nextUnlockedChapter = useMemo(() => {
    if (!studyData?.chapter_index) return null;
    return (
      unlockedChapters.find(
        (c) => c.chapter_index === studyData.chapter_index + 1
      ) || null
    );
  }, [unlockedChapters, studyData?.chapter_index]);

  const minRequiredSeconds = currentLesson?.min_read_seconds || 60;
  const remainingSeconds = Math.max(0, minRequiredSeconds - elapsedSeconds);
  const canMarkAsRead =
    Boolean(currentLesson) &&
    !currentLesson.is_completed &&
    hasScrolledToBottom &&
    remainingSeconds === 0;

  const canAdvanceBottomButton = useMemo(() => {
    if (!currentLesson || !currentLesson.is_completed) return false;
    if (!isLastLessonInChapter) return true;
    // On the last lesson of a chapter (Ch 1..16), enable moving to Ch N+1 or Assessment
    return (studyData?.chapter_index || 17) < 17;
  }, [currentLesson, isLastLessonInChapter, studyData?.chapter_index]);

  const bottomNextButtonLabel = useMemo(() => {
    if (!currentLesson) return "Next Lesson →";
    if (!currentLesson.is_completed) {
      return "Mark as Read to Unlock Next →";
    }
    if (!isLastLessonInChapter) {
      return "Next Lesson →";
    }
    const chIdx = studyData?.chapter_index || 1;
    if (chIdx >= 17) {
      return "All 17 Chapters Studied ✓";
    }
    if (nextUnlockedChapter) {
      return `Next Chapter (Ch ${chIdx + 1}: Lesson 1) →`;
    }
    return `Pass Ch ${chIdx} Assessment for Ch ${chIdx + 1} →`;
  }, [
    currentLesson,
    isLastLessonInChapter,
    studyData?.chapter_index,
    nextUnlockedChapter,
  ]);

  const handleBottomNextClick = () => {
    if (!canAdvanceBottomButton) return;

    if (!isLastLessonInChapter) {
      setActiveLessonIndex((prev) => Math.min(totalLessons - 1, prev + 1));
      return;
    }

    // Last lesson of the current chapter is completed
    if (nextUnlockedChapter) {
      cancelStudySession(token);
      setActiveLessonIndex(0);
      setActiveChapterIndex(nextUnlockedChapter.chapter_index);
      if (onSelectChapter) {
        onSelectChapter(nextUnlockedChapter);
      }
    } else if (onNavigate) {
      onNavigate("assessments");
    }
  };

  const handleChapterSwitch = (e) => {
    const nextIdx = Number(e.target.value);
    if (!nextIdx) return;
    cancelStudySession(token);
    setActiveChapterIndex(nextIdx);
    const matched = unlockedChapters.find((c) => c.chapter_index === nextIdx);
    if (matched && onSelectChapter) {
      onSelectChapter(matched);
    }
  };

  const handleAskCraftAboutLesson = () => {
    if (!currentLesson || !onAskAboutTopic) return;

    if (!currentLesson.is_completed) {
      try {
        sessionStorage.setItem(ASK_HANDOFF_FLAG_KEY, "1");
      } catch {
        // Ignore
      }

      // While on Ask CRAFT, backend timer keeps running.
      // If user navigates from Ask CRAFT to Dashboard/Curriculum/Workspace/Assessments, cancel & reset timer.
      const handleLeaveAskCraftGuard = (event) => {
        const clickable = event.target?.closest?.("button, a");
        if (!clickable) return;
        const label = (clickable.textContent || "").trim().toLowerCase();
        if (OTHER_NAV_LABELS.has(label)) {
          try {
            sessionStorage.removeItem(ASK_HANDOFF_FLAG_KEY);
          } catch {
            // Ignore
          }
          cancelStudySession(tokenRef.current);
          document.removeEventListener("click", handleLeaveAskCraftGuard, true);
        } else if (label === "study") {
          document.removeEventListener("click", handleLeaveAskCraftGuard, true);
        }
      };

      document.removeEventListener("click", handleLeaveAskCraftGuard, true);
      document.addEventListener("click", handleLeaveAskCraftGuard, true);
    }

    onAskAboutTopic(
      `Explain ${currentLesson.title} in C++ with a clear example.`
    );
  };

  const handleMarkAsRead = async () => {
    if (!studyData || !currentLesson || !canMarkAsRead || markingLesson) return;

    setMarkingLesson(true);
    setError("");
    setGateNotification("");

    try {
      const updated = await completeStudyLesson(
        token,
        studyData.chapter_index,
        currentLesson.lesson_id,
        elapsedSeconds
      );

      const completedSet = new Set(updated.completed_lessons || []);
      const updatedLessons = studyData.lessons.map((lesson) => ({
        ...lesson,
        is_completed: completedSet.has(lesson.lesson_id),
        server_elapsed_seconds: 0,
      }));

      setStudyData((prev) => ({
        ...prev,
        study_progress: updated.study_progress,
        study_gate_passed: updated.study_gate_passed,
        completed_count: updated.completed_count,
        completed_lessons: updated.completed_lessons,
        lessons: updatedLessons,
      }));

      if (updated.study_gate_passed) {
        setGateNotification(
          "100% Study-Gate Complete! You can now proceed to the Chapter Assessment or C++ Workspace."
        );
      } else if (activeLessonIndex < updatedLessons.length - 1) {
        setActiveLessonIndex(activeLessonIndex + 1);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setMarkingLesson(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-7xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#E2E8F0] bg-white p-8 text-center text-xs font-medium text-[#475569] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          Loading personalized study lessons...
        </div>
      </div>
    );
  }

  if (studyData && !studyData.has_unlocked_chapter) {
    return (
      <div className="mx-auto w-full max-w-4xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#2563EB]/40 bg-[#EFF6FF] p-6 sm:p-8 dark:border-blue-800 dark:bg-blue-950/30">
          <span className="rounded bg-[#2563EB] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
            Guided Study Locked
          </span>
          <h1 className="mt-3 text-xl font-bold text-[#0F172A] dark:text-white">
            Unlock Chapter 1 to Begin Guided Study
          </h1>
          <p className="mt-2 text-xs leading-relaxed text-[#475569] dark:text-slate-300">
            Open the Curriculum Roadmap to unlock Chapter 1 (Variables and data types) and begin your personalized C++ study path.
          </p>
          {onNavigate && (
            <button
              type="button"
              onClick={() => onNavigate("curriculum")}
              className="mt-5 rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
            >
              Go to Curriculum Roadmap
            </button>
          )}
        </div>
      </div>
    );
  }

  const isCodeFirst = (currentLesson?.explanation_style || "").includes("code");

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      {/* Top Study Progress Header */}
      {studyData?.has_unlocked_chapter && (
        <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-[#EFF6FF] px-2.5 py-0.5 text-[11px] font-semibold text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                  {studyData.track === "OOP"
                    ? "Object-Oriented Programming"
                    : "Programming Fundamentals"}
                </span>
                <span
                  className={`rounded px-2.5 py-0.5 text-[11px] font-semibold ${
                    studyData.study_gate_passed
                      ? "bg-emerald-50 text-[#16A34A] dark:bg-emerald-950/50 dark:text-emerald-400"
                      : "bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-400"
                  }`}
                >
                  {studyData.study_gate_passed
                    ? "Study-Gate Passed (100%)"
                    : "Study-Gate In Progress"}
                </span>
              </div>

              <h1 className="mt-2 text-xl font-bold tracking-tight text-[#0F172A] sm:text-2xl dark:text-white">
                Chapter {studyData.chapter_index}: {studyData.chapter_title}
              </h1>
            </div>

            {unlockedChapters.length > 1 && (
              <div className="w-full sm:w-72">
                <label
                  htmlFor="study-chapter-switcher"
                  className="block text-[11px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400"
                >
                  Switch Unlocked Chapter
                </label>
                <select
                  id="study-chapter-switcher"
                  value={activeChapterIndex || ""}
                  onChange={handleChapterSwitch}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-xs font-medium text-[#0F172A] focus:border-[#2563EB] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-white dark:focus:border-blue-500 dark:focus:bg-slate-950"
                >
                  {unlockedChapters.map((ch) => (
                    <option key={ch.chapter_index} value={ch.chapter_index}>
                      Chapter {ch.chapter_index}: {ch.chapter_key}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {/* Study-Gate Progress Meter */}
          <div className="mt-5 border-t border-[#E2E8F0] pt-4 dark:border-slate-800">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-[#0F172A] dark:text-slate-200">
                Chapter Study-Gate Progress: {studyData.completed_count} of{" "}
                {studyData.total_lessons} Lessons Completed
              </span>
              <span className="font-mono font-bold text-[#2563EB] dark:text-blue-400">
                {studyData.study_progress}%
              </span>
            </div>

            <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-[#E2E8F0] dark:bg-slate-800">
              <div
                className={`h-full transition-all duration-300 ${
                  studyData.study_gate_passed ? "bg-[#16A34A]" : "bg-[#2563EB]"
                }`}
                style={{ width: `${studyData.study_progress}%` }}
              />
            </div>

            {studyData.study_gate_passed ? (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-md border border-emerald-200 bg-emerald-50/80 p-3.5 dark:border-emerald-900/60 dark:bg-emerald-950/30">
                <p className="text-xs font-semibold text-[#16A34A] dark:text-emerald-400">
                  100% Study-Gate Unlocked! Practice in the C++ Workspace or take the Chapter Assessment.
                </p>
                <div className="flex flex-wrap items-center gap-2.5">
                  {onNavigate && (
                    <button
                      type="button"
                      onClick={() => onNavigate("workspace")}
                      className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-semibold text-[#0F172A] hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-blue-500"
                    >
                      Open C++ Workspace
                    </button>
                  )}
                  {onNavigate && (
                    <button
                      type="button"
                      onClick={() => onNavigate("assessments")}
                      className="rounded-md bg-[#16A34A] px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      Proceed to Chapter Assessment
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[#475569] dark:text-slate-400">
                <span>
                  Read each lesson sequentially and mark as read to unlock the next lesson and Assessment Gate.
                </span>
                {onNavigate && (
                  <button
                    type="button"
                    onClick={() => onNavigate("workspace")}
                    className="font-semibold text-[#2563EB] hover:underline dark:text-blue-400"
                  >
                    Open C++ Practice Workspace &rarr;
                  </button>
                )}
              </div>
            )}
          </div>
        </section>
      )}

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
          {error}
        </div>
      )}

      {gateNotification && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 p-4 text-xs font-semibold text-[#16A34A] dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-400">
          {gateNotification}
        </div>
      )}

      {/* Main Two-Column Study Workspace */}
      {studyData?.has_unlocked_chapter && currentLesson && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Left Sidebar: Sequential Structured Lessons */}
          <aside className="lg:col-span-4">
            <div className="rounded-md border border-[#E2E8F0] bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3 dark:border-slate-800">
                <h2 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                  Chapter Syllabus ({studyData.total_lessons} Lessons)
                </h2>
                <span className="text-[11px] font-medium text-[#64748B] dark:text-slate-400">
                  {studyData.completed_count}/{studyData.total_lessons} Read
                </span>
              </div>

              <div className="mt-3 space-y-2">
                {studyData.lessons.map((lesson, idx) => {
                  const isSelected = idx === activeLessonIndex;
                  const isLockedAhead = idx > maxUnlockedLessonIndex;

                  return (
                    <button
                      key={lesson.lesson_id}
                      type="button"
                      disabled={isLockedAhead}
                      onClick={() => !isLockedAhead && setActiveLessonIndex(idx)}
                      className={`flex w-full items-start gap-3 rounded-md border p-3 text-left transition-colors ${
                        isLockedAhead
                          ? "cursor-not-allowed border-transparent bg-[#F8FAFC]/60 opacity-60 dark:bg-slate-950/40"
                          : isSelected
                          ? "border-[#2563EB] bg-[#EFF6FF] dark:border-blue-500 dark:bg-blue-950/40"
                          : "border-transparent bg-[#F8FAFC] hover:border-[#E2E8F0] hover:bg-white dark:bg-slate-950/70 dark:hover:border-slate-800 dark:hover:bg-slate-950"
                      }`}
                    >
                      <span
                        className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[10px] font-bold ${
                          lesson.is_completed
                            ? "bg-[#16A34A] text-white"
                            : isLockedAhead
                            ? "border border-[#CBD5E1] bg-slate-100 text-[#94A3B8] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-600"
                            : isSelected
                            ? "bg-[#2563EB] text-white"
                            : "border border-[#CBD5E1] bg-white text-[#475569] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400"
                        }`}
                      >
                        {lesson.is_completed ? "✓" : isLockedAhead ? "🔒" : lesson.lesson_number}
                      </span>

                      <div className="min-w-0 flex-1">
                        <p
                          className={`text-xs font-semibold leading-snug ${
                            isSelected
                              ? "text-[#2563EB] dark:text-blue-400"
                              : "text-[#0F172A] dark:text-slate-200"
                          }`}
                        >
                          {lesson.title}
                        </p>
                        <p className="mt-1 text-[10px] text-[#64748B] dark:text-slate-400">
                          ~{lesson.estimated_minutes} min read
                          {lesson.is_completed
                            ? " • Completed"
                            : isLockedAhead
                            ? " • Complete previous lesson first"
                            : ""}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </aside>

          {/* Right Main Panel: Personalized Lesson Reader */}
          <article className="lg:col-span-8">
            <div className="rounded-md border border-[#E2E8F0] bg-white p-6 sm:p-7 dark:border-slate-800 dark:bg-slate-900">
              {/* Top Lesson Header: Title + Ask CRAFT + Mark as Read */}
              <div className="flex flex-col justify-between gap-4 border-b border-[#E2E8F0] pb-4 dark:border-slate-800">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2 text-[11px] font-semibold text-[#64748B] dark:text-slate-400">
                      <span>
                        Lesson {currentLesson.lesson_number} of {studyData.total_lessons}
                      </span>
                      <span>•</span>
                      <span>~{currentLesson.estimated_minutes} min read</span>
                      <span>•</span>
                      <span className="capitalize text-[#2563EB] dark:text-blue-400">
                        {(currentLesson.explanation_style || "step_by_step").replace(/_/g, " ")} •{" "}
                        {(currentLesson.learning_pace || "moderate").replace(/_/g, " ")} pace
                      </span>
                    </div>
                    <h2 className="mt-1.5 text-lg font-bold text-[#0F172A] sm:text-xl dark:text-white">
                      {currentLesson.title}
                    </h2>
                  </div>

                  {/* Top-Right Controls: Ask CRAFT + Mark as Read */}
                  <div className="flex shrink-0 flex-col items-start sm:items-end">
                    <div className="flex flex-wrap items-center gap-2">
                      {onAskAboutTopic && (
                        <button
                          type="button"
                          onClick={handleAskCraftAboutLesson}
                          className="rounded-md border border-[#2563EB]/40 bg-[#EFF6FF] px-3 py-2 text-xs font-semibold text-[#2563EB] transition-colors hover:bg-blue-100 dark:border-blue-800 dark:bg-blue-950/50 dark:text-blue-400 dark:hover:bg-blue-950"
                        >
                          Ask CRAFT About This Lesson
                        </button>
                      )}

                      {currentLesson.is_completed ? (
                        <span className="rounded-md bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-[#16A34A] dark:bg-emerald-950/50 dark:text-emerald-400">
                          ✓ Marked as Read
                        </span>
                      ) : (
                        <button
                          type="button"
                          disabled={!canMarkAsRead || markingLesson}
                          onClick={handleMarkAsRead}
                          className={`rounded-md px-4 py-2 text-xs font-semibold text-white transition-colors ${
                            canMarkAsRead
                              ? "bg-[#2563EB] hover:bg-[#1D4ED8]"
                              : "cursor-not-allowed bg-slate-400 dark:bg-slate-700 dark:text-slate-400"
                          }`}
                        >
                          {markingLesson ? "Saving..." : "Mark as Read"}
                        </button>
                      )}
                    </div>

                    {!currentLesson.is_completed && !canMarkAsRead && (
                      <span className="mt-1.5 font-mono text-[11px] font-medium text-[#64748B] dark:text-slate-400">
                        {remainingSeconds > 0 && !hasScrolledToBottom
                          ? `Scroll to end & read (${formatMinutesSeconds(remainingSeconds)} left)`
                          : remainingSeconds > 0
                          ? `Reading time remaining: ${formatMinutesSeconds(remainingSeconds)}`
                          : "Scroll to bottom of lesson to unlock"}
                      </span>
                    )}
                  </div>
                </div>
              </div>

              {/* Adaptive Personalization Banner */}
              {currentLesson.adaptive_intro && (
                <div className="mt-4 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 text-xs text-[#475569] dark:border-slate-800 dark:bg-slate-950 dark:text-slate-300">
                  {currentLesson.adaptive_intro}
                </div>
              )}

              {/* Code-First Ordering */}
              {isCodeFirst && currentLesson.code_examples?.length > 0 && (
                <div className="mt-6 space-y-3">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                    C++ Code Implementation
                  </h3>
                  {currentLesson.code_examples.map((blk, cIdx) => (
                    <CodeOrOutputCard
                      key={cIdx}
                      block={blk}
                      index={cIdx}
                      onOpenInWorkspace={onOpenInWorkspace}
                    />
                  ))}
                </div>
              )}

              {/* Section 1: Structured Concept Explanation */}
              <div className="mt-6 space-y-5">
                {currentLesson.sections?.map((sec, sIdx) => (
                  <div key={sIdx} className="space-y-2.5">
                    <h3 className="text-base font-bold text-[#0F172A] dark:text-white">
                      {sIdx + 1}. {sec.heading}
                    </h3>
                    {sec.paragraphs?.map((para, pIdx) => (
                      <p
                        key={pIdx}
                        className="text-sm leading-relaxed text-[#0F172A] dark:text-slate-200"
                      >
                        {para}
                      </p>
                    ))}
                  </div>
                ))}
              </div>

              {/* Section 2: C++ Code Examples & Program Outputs */}
              {!isCodeFirst && currentLesson.code_examples?.length > 0 && (
                <div className="mt-6 space-y-3 border-t border-[#E2E8F0] pt-5 dark:border-slate-800">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                    C++ Code Examples &amp; Outputs
                  </h3>
                  {currentLesson.code_examples.map((blk, cIdx) => (
                    <CodeOrOutputCard
                      key={cIdx}
                      block={blk}
                      index={cIdx}
                      onOpenInWorkspace={onOpenInWorkspace}
                    />
                  ))}
                </div>
              )}

              {/* Section 3: Key Rules & Takeaways Box */}
              {currentLesson.key_takeaways?.length > 0 && (
                <div className="mt-6 rounded-md border border-[#2563EB]/30 bg-[#EFF6FF]/70 p-4 dark:border-blue-900/60 dark:bg-blue-950/30">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-[#2563EB] dark:text-blue-400">
                    Key Rules &amp; Takeaways
                  </h3>
                  <ul className="mt-2.5 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-[#0F172A] dark:text-slate-200">
                    {currentLesson.key_takeaways.map((rule, rIdx) => (
                      <li key={rIdx}>{rule}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Official LearnCpp References */}
              {currentLesson.references?.length > 0 && (
                <div className="mt-6 border-t border-[#E2E8F0] pt-4 dark:border-slate-800">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                    Verified Syllabus References
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {currentLesson.references.map((ref, idx) => (
                      <a
                        key={idx}
                        href={ref.source_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-[11px] font-medium text-[#2563EB] hover:border-[#2563EB] dark:border-slate-800 dark:bg-slate-950 dark:text-blue-400"
                      >
                        <span>{ref.title}</span>
                        <span>&rarr;</span>
                      </a>
                    ))}
                  </div>
                </div>
              )}

              {/* Bottom Scroll Sentinel + Gated Previous/Next Lesson & Next Chapter Navigation */}
              <div
                ref={lessonBottomRef}
                className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-[#E2E8F0] pt-5 dark:border-slate-800"
              >
                <button
                  type="button"
                  disabled={activeLessonIndex === 0}
                  onClick={() => setActiveLessonIndex((prev) => Math.max(0, prev - 1))}
                  className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2 text-xs font-semibold text-[#0F172A] transition-colors hover:border-[#2563EB] hover:bg-white disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200 dark:hover:border-blue-500 dark:hover:bg-slate-900"
                >
                  &larr; Previous Lesson
                </button>

                <button
                  type="button"
                  disabled={!canAdvanceBottomButton}
                  onClick={handleBottomNextClick}
                  className={`rounded-md px-4 py-2 text-xs font-semibold transition-colors ${
                    canAdvanceBottomButton && isLastLessonInChapter
                      ? "bg-[#16A34A] text-white hover:bg-emerald-700"
                      : "border border-[#E2E8F0] bg-[#F8FAFC] text-[#0F172A] hover:border-[#2563EB] hover:bg-white disabled:cursor-not-allowed disabled:opacity-50 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200 dark:hover:border-blue-500 dark:hover:bg-slate-900"
                  }`}
                >
                  {bottomNextButtonLabel}
                </button>
              </div>
            </div>
          </article>
        </div>
      )}
    </div>
  );
}