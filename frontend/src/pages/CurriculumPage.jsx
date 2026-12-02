import React, { useState, useEffect } from "react";
import {
  fetchCurriculumRoadmap,
  unlockFirstChapter,
  verifyChapterAccess,
} from "../api/curriculumApi";

export default function CurriculumPage({
  token,
  onUserUpdated,
  onOpenStudyChapter,
  onNavigate,
}) {
  const [roadmap, setRoadmap] = useState(null);
  const [loading, setLoading] = useState(true);
  const [unlocking, setUnlocking] = useState(false);
  const [checkingChapter, setCheckingChapter] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [lockNotice, setLockNotice] = useState("");
  const [trackFilter, setTrackFilter] = useState("ALL"); // "ALL" | "PF" | "OOP"

  useEffect(() => {
    document.title = "Curriculum Roadmap - CRAFT";
  }, []);

  const loadRoadmap = async () => {
    setLoading(true);
    setErrorMsg("");
    try {
      const data = await fetchCurriculumRoadmap(token);
      setRoadmap(data);
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (token) {
      loadRoadmap();
    }
  }, [token]);

  const handleUnlockChapter1 = async () => {
    setUnlocking(true);
    setErrorMsg("");
    setLockNotice("");
    try {
      await unlockFirstChapter(token);
      if (onUserUpdated) {
        onUserUpdated({ learning_started: true });
      }
      await loadRoadmap();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setUnlocking(false);
    }
  };

  const handleLockedClick = (chapter) => {
    setLockNotice(
      chapter.unlock_requirement ||
        `Chapter ${chapter.chapter_index} is locked. Complete the previous chapter first.`
    );
  };

  const handleOpenChapter = async (chapter) => {
    setCheckingChapter(chapter.chapter_index);
    setLockNotice("");
    try {
      const res = await verifyChapterAccess(token, chapter.chapter_index);
      if (res.allowed && onOpenStudyChapter) {
        onOpenStudyChapter(res.chapter);
      }
    } catch (err) {
      setLockNotice(err.message);
    } finally {
      setCheckingChapter(null);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#E2E8F0] bg-white p-8 text-sm text-[#475569] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          Loading 17-chapter C++ curriculum roadmap...
        </div>
      </div>
    );
  }

  if (errorMsg) {
    return (
      <div className="mx-auto w-full max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
          {errorMsg}
        </div>
      </div>
    );
  }

  if (!roadmap) return null;

  const { learning_started, summary, chapters } = roadmap;

  const filteredChapters = chapters.filter((ch) => {
    if (trackFilter === "PF") return ch.track_code === "PF";
    if (trackFilter === "OOP") return ch.track_code === "OOP";
    return true;
  });

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      {/* Header & Track Counters */}
      <div className="flex flex-col justify-between gap-4 border-b border-[#E2E8F0] pb-5 lg:flex-row lg:items-center dark:border-slate-800">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-[#0F172A] dark:text-white">
            C++ Curriculum Roadmap
          </h1>
          <p className="mt-1 text-xs text-[#475569] dark:text-slate-400">
            17 sequential chapters spanning Programming Fundamentals (Ch 1–9) and Object-Oriented Programming (Ch 10–17).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <div className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 dark:border-slate-800 dark:bg-slate-900">
            <span className="text-[#475569] dark:text-slate-400">PF Track: </span>
            <span className="font-mono font-bold text-[#0F172A] dark:text-white">
              {summary.pf_completed}/{summary.pf_total}
            </span>
          </div>
          <div className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 dark:border-slate-800 dark:bg-slate-900">
            <span className="text-[#475569] dark:text-slate-400">OOP Track: </span>
            <span className="font-mono font-bold text-[#0F172A] dark:text-white">
              {summary.oop_completed}/{summary.oop_total}
            </span>
          </div>
          <div className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 dark:border-slate-800 dark:bg-slate-900">
            <span className="text-[#475569] dark:text-slate-400">Completed: </span>
            <span className="font-mono font-bold text-[#2563EB] dark:text-blue-400">
              {summary.completed_count}/{summary.total_chapters} ({summary.overall_percentage}%)
            </span>
          </div>
        </div>
      </div>

      {/* UC-01: First-Time Explicit Unlock Banner */}
      {!learning_started && (
        <section className="rounded-md border border-[#2563EB]/40 bg-[#EFF6FF] p-5 sm:p-6 dark:border-blue-800 dark:bg-blue-950/30">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
            <div>
              <span className="rounded bg-[#2563EB] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
                Initial Setup Required
              </span>
              <h2 className="mt-2 text-base font-bold text-[#0F172A] dark:text-white">
                Begin Your Guided C++ Path
              </h2>
              <p className="mt-1 text-xs leading-relaxed text-[#475569] dark:text-slate-300">
                All 17 chapters start locked to enforce structured mastery. Unlock Chapter 1 (Variables and data types) to start your first adapted lesson.
              </p>
            </div>
            <button
              type="button"
              onClick={handleUnlockChapter1}
              disabled={unlocking}
              className="shrink-0 rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {unlocking ? "Unlocking Chapter 1..." : "Unlock Chapter 1"}
            </button>
          </div>
        </section>
      )}

      {/* UC-02: Sequential Lock Alert Banner */}
      {lockNotice && (
        <div className="flex items-center justify-between rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-xs font-medium text-[#D97706] dark:border-amber-900/50 dark:bg-amber-950/30">
          <div className="flex items-center gap-2">
            <svg className="h-4 w-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
              />
            </svg>
            <span>{lockNotice}</span>
          </div>
          <button
            type="button"
            onClick={() => setLockNotice("")}
            className="ml-4 text-xs font-bold underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Track Filter Tabs & Status Legend */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-md border border-[#E2E8F0] bg-white p-1 dark:border-slate-800 dark:bg-slate-900">
          {[
            { id: "ALL", label: "All Chapters (17)" },
            { id: "PF", label: "Programming Fundamentals (1–9)" },
            { id: "OOP", label: "Object-Oriented Programming (10–17)" },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setTrackFilter(tab.id)}
              className={`rounded px-3 py-1.5 text-xs font-semibold transition-colors ${
                trackFilter === tab.id
                  ? "bg-[#2563EB] text-white"
                  : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-4 text-[11px] font-medium text-[#475569] dark:text-slate-400">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-[#16A34A]" /> Completed
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-[#2563EB]" /> Active
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-slate-300 dark:bg-slate-700" /> Locked
          </span>
        </div>
      </div>

      {/* Sequential 17-Chapter List */}
      <div className="space-y-3">
        {filteredChapters.map((ch) => {
          const isCompleted = ch.status === "completed";
          const isActive = ch.status === "active";
          const isLocked = ch.status === "locked";
          const readyForQuiz = isActive && ch.learning_percentage >= 100;
          const isCheckingThis = checkingChapter === ch.chapter_index;

          return (
            <div
              key={ch.chapter_index}
              className={`rounded-md border p-4 sm:p-5 transition-colors ${
                isActive
                  ? "border-[#2563EB] bg-white dark:border-blue-500 dark:bg-slate-900"
                  : isCompleted
                  ? "border-[#E2E8F0] bg-white dark:border-slate-800 dark:bg-slate-900"
                  : "border-[#E2E8F0] bg-[#F8FAFC]/80 dark:border-slate-800/80 dark:bg-slate-900/50"
              }`}
            >
              <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                {/* Left Info */}
                <div className="flex items-start gap-3.5">
                  <div
                    className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-md font-mono text-xs font-bold ${
                      isCompleted
                        ? "border border-green-200 bg-green-50 text-[#16A34A] dark:border-green-900/60 dark:bg-green-950/50 dark:text-green-400"
                        : isActive
                        ? "bg-[#2563EB] text-white"
                        : "border border-[#E2E8F0] bg-white text-[#64748B] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-400"
                    }`}
                  >
                    {isCompleted ? (
                      <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2.5">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                      </svg>
                    ) : isLocked ? (
                      <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
                        />
                      </svg>
                    ) : (
                      String(ch.chapter_index).padStart(2, "0")
                    )}
                  </div>

                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[11px] font-semibold text-[#475569] dark:text-slate-400">
                        Chapter {ch.chapter_index}
                      </span>
                      <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[10px] font-semibold text-[#475569] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">
                        {ch.track_code}
                      </span>
                      {isCompleted && (
                        <span className="rounded bg-green-50 px-2 py-0.5 text-[10px] font-semibold text-[#16A34A] dark:bg-green-950/40 dark:text-green-400">
                          Completed
                        </span>
                      )}
                      {isActive && (
                        <span className="rounded bg-[#EFF6FF] px-2 py-0.5 text-[10px] font-semibold text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                          Active Module
                        </span>
                      )}
                      {isLocked && (
                        <span className="rounded bg-slate-200/70 px-2 py-0.5 text-[10px] font-semibold text-[#64748B] dark:bg-slate-800 dark:text-slate-400">
                          Locked
                        </span>
                      )}
                    </div>

                    <h3
                      className={`mt-1 text-base font-bold ${
                        isLocked
                          ? "text-[#64748B] dark:text-slate-400"
                          : "text-[#0F172A] dark:text-white"
                      }`}
                    >
                      {ch.chapter_key}
                    </h3>

                    {isLocked && ch.unlock_requirement && (
                      <p className="mt-1 text-xs text-[#64748B] dark:text-slate-500">
                        {ch.unlock_requirement}
                      </p>
                    )}

                    {isActive && (
                      <div className="mt-2.5 flex items-center gap-3">
                        <div className="h-1.5 w-40 overflow-hidden rounded-xs bg-[#F1F5F9] dark:bg-slate-800">
                          <div
                            className="h-full bg-[#2563EB]"
                            style={{ width: `${ch.learning_percentage}%` }}
                          />
                        </div>
                        <span className="font-mono text-[11px] font-semibold text-[#2563EB] dark:text-blue-400">
                          {ch.learning_percentage}% Study Complete
                        </span>
                      </div>
                    )}
                  </div>
                </div>

                {/* Right Action Button */}
                <div className="flex shrink-0 items-center gap-2 sm:justify-end">
                  {isActive && (
                    <>
                      <button
                        type="button"
                        disabled={isCheckingThis}
                        onClick={() => handleOpenChapter(ch)}
                        className="rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1D4ED8] disabled:opacity-60"
                      >
                        {isCheckingThis
                          ? "Opening..."
                          : ch.learning_percentage > 0
                          ? "Continue Lesson"
                          : "Start Lesson"}
                      </button>
                      {readyForQuiz && (
                        <button
                          type="button"
                          onClick={() => onNavigate("assessments")}
                          className="rounded-md bg-[#16A34A] px-4 py-2 text-xs font-semibold text-white hover:bg-green-700"
                        >
                          Take Quiz
                        </button>
                      )}
                    </>
                  )}

                  {isCompleted && (
                    <button
                      type="button"
                      disabled={isCheckingThis}
                      onClick={() => handleOpenChapter(ch)}
                      className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-semibold text-[#0F172A] hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:bg-slate-800 dark:text-white dark:hover:bg-slate-700"
                    >
                      {isCheckingThis ? "Opening..." : "Review Lesson"}
                    </button>
                  )}

                  {isLocked && (
                    <button
                      type="button"
                      onClick={() => handleLockedClick(ch)}
                      className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-semibold text-[#64748B] hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400 dark:hover:bg-slate-800"
                    >
                      Locked
                    </button>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}