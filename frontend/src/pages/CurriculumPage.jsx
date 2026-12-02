import React, { useState, useEffect, useMemo } from "react";
import { fetchCurriculumRoadmap, unlockChapterOne } from "../api/curriculumApi";

export default function CurriculumPage({
  token,
  onSelectChapter,
  onNavigate,
}) {
  const [roadmap, setRoadmap] = useState(null);
  const [activeFilter, setActiveFilter] = useState("ALL");
  const [loading, setLoading] = useState(true);
  const [unlocking, setUnlocking] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    document.title = "Curriculum Roadmap - CRAFT";
  }, []);

  useEffect(() => {
    let mounted = true;
    async function loadRoadmap() {
      if (!token) return;
      setLoading(true);
      setError("");
      try {
        const data = await fetchCurriculumRoadmap(token);
        if (mounted) {
          setRoadmap(data);
        }
      } catch (err) {
        if (mounted) {
          setError(err.message);
        }
      } finally {
        if (mounted) {
          setLoading(false);
        }
      }
    }
    loadRoadmap();
    return () => {
      mounted = false;
    };
  }, [token]);

  const handleUnlockChapter1 = async () => {
    if (!token || unlocking) return;
    setUnlocking(true);
    setError("");
    try {
      const updated = await unlockChapterOne(token);
      setRoadmap(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setUnlocking(false);
    }
  };

  const handleOpenStudy = (chapter) => {
    if (onSelectChapter) {
      onSelectChapter(chapter);
    }
    if (onNavigate) {
      onNavigate("study");
    }
  };

  const handleOpenAssessment = (chapter) => {
    if (onSelectChapter) {
      onSelectChapter(chapter);
    }
    if (onNavigate) {
      onNavigate("assessments");
    }
  };

  const filteredChapters = useMemo(() => {
    const list = roadmap?.chapters || [];
    if (activeFilter === "PF") {
      return list.filter((ch) => ch.track === "PF");
    }
    if (activeFilter === "OOP") {
      return list.filter((ch) => ch.track === "OOP");
    }
    return list;
  }, [roadmap, activeFilter]);

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-7xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#E2E8F0] bg-white p-8 text-center text-xs font-medium text-[#475569] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          Loading C++ Curriculum Roadmap...
        </div>
      </div>
    );
  }

  const activeChapter = roadmap?.active_chapter || null;
  const allMastered = roadmap && roadmap.completed_count >= 17;

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      {/* Top Title + Track & Mastery Counters */}
      <section className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-[#0F172A] dark:text-white">
            C++ Curriculum Roadmap
          </h1>
          <p className="mt-1 text-xs text-[#475569] dark:text-slate-400">
            17 sequential chapters spanning Programming Fundamentals (Ch 1–9) and Object-Oriented Programming (Ch 10–17).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs dark:border-slate-800 dark:bg-slate-900">
            <span className="text-[#475569] dark:text-slate-400">PF Track: </span>
            <span className="font-mono font-bold text-[#0F172A] dark:text-white">
              {roadmap?.pf_completed ?? 0}/{roadmap?.pf_total ?? 9}
            </span>
          </div>

          <div className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs dark:border-slate-800 dark:bg-slate-900">
            <span className="text-[#475569] dark:text-slate-400">OOP Track: </span>
            <span className="font-mono font-bold text-[#0F172A] dark:text-white">
              {roadmap?.oop_completed ?? 0}/{roadmap?.oop_total ?? 8}
            </span>
          </div>

          <div className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs dark:border-slate-800 dark:bg-slate-900">
            <span className="text-[#475569] dark:text-slate-400">Completed: </span>
            <span className="font-mono font-bold text-[#2563EB] dark:text-blue-400">
              {roadmap?.completed_count ?? 0}/{roadmap?.total_chapters ?? 17} (
              {roadmap?.completion_percentage ?? 0}%)
            </span>
          </div>
        </div>
      </section>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
          {error}
        </div>
      )}

      {/* Dynamic Top Banner: Initial Setup -> Active Chapter Status -> All Mastered */}
      {!roadmap?.has_unlocked_any ? (
        <section className="rounded-md border border-[#2563EB]/30 bg-[#EFF6FF]/80 p-6 dark:border-blue-900/60 dark:bg-blue-950/30">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
            <div>
              <span className="inline-block rounded bg-[#2563EB] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
                Initial Setup Required
              </span>
              <h2 className="mt-2.5 text-base font-bold text-[#0F172A] dark:text-white">
                Begin Your Guided C++ Path
              </h2>
              <p className="mt-1 text-xs text-[#475569] dark:text-slate-300">
                All 17 chapters start locked to enforce structured mastery. Unlock Chapter 1 (Variables and data types) to start your first adapted lesson.
              </p>
            </div>

            <button
              type="button"
              disabled={unlocking}
              onClick={handleUnlockChapter1}
              className="shrink-0 rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8] disabled:opacity-60"
            >
              {unlocking ? "Unlocking..." : "Unlock Chapter 1"}
            </button>
          </div>
        </section>
      ) : allMastered ? (
        <section className="rounded-md border border-emerald-200 bg-emerald-50/80 p-6 dark:border-emerald-900/60 dark:bg-emerald-950/30">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
            <div>
              <span className="inline-block rounded bg-[#16A34A] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
                Curriculum Mastered • 17/17 Completed
              </span>
              <h2 className="mt-2.5 text-base font-bold text-[#0F172A] dark:text-white">
                All Programming Fundamentals &amp; OOP Chapters Verified
              </h2>
              <p className="mt-1 text-xs text-[#475569] dark:text-slate-300">
                You have completed 100% of guided study lessons and passed all 17 chapter assessments.
              </p>
            </div>

            <button
              type="button"
              onClick={() => onNavigate && onNavigate("workspace")}
              className="shrink-0 rounded-md bg-[#16A34A] px-5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-emerald-700"
            >
              Open C++ Workspace
            </button>
          </div>
        </section>
      ) : activeChapter ? (
        <section
          className={`rounded-md border p-6 ${
            activeChapter.study_gate_passed
              ? "border-emerald-200 bg-emerald-50/70 dark:border-emerald-900/60 dark:bg-emerald-950/30"
              : "border-[#2563EB]/30 bg-[#EFF6FF]/70 dark:border-blue-900/60 dark:bg-blue-950/30"
          }`}
        >
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
            <div>
              <span
                className={`inline-block rounded px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white ${
                  activeChapter.study_gate_passed ? "bg-[#16A34A]" : "bg-[#2563EB]"
                }`}
              >
                {activeChapter.study_gate_passed
                  ? `Ready for Assessment • Chapter ${activeChapter.chapter_index} (${activeChapter.track})`
                  : `Active Module • Chapter ${activeChapter.chapter_index} (${activeChapter.track})`}
              </span>

              <h2 className="mt-2.5 text-base font-bold text-[#0F172A] dark:text-white">
                {activeChapter.study_gate_passed
                  ? `Chapter ${activeChapter.chapter_index}: ${activeChapter.title} — 100% Study Complete`
                  : `Continue Chapter ${activeChapter.chapter_index}: ${activeChapter.title}`}
              </h2>

              <p className="mt-1 text-xs text-[#475569] dark:text-slate-300">
                {activeChapter.study_gate_passed
                  ? activeChapter.chapter_index < 17
                    ? `All guided lessons are complete. Pass the Chapter ${activeChapter.chapter_index} Assessment to verify mastery and unlock Chapter ${activeChapter.chapter_index + 1}.`
                    : "All guided lessons are complete. Pass the final Chapter 17 Assessment to complete the curriculum."
                  : `Current Study Progress: ${activeChapter.study_progress}%. Complete all guided lessons (100%) to unlock the Chapter ${activeChapter.chapter_index} Assessment.`}
              </p>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2.5">
              {activeChapter.study_gate_passed ? (
                <button
                  type="button"
                  onClick={() => handleOpenAssessment(activeChapter)}
                  className="rounded-md bg-[#16A34A] px-5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-emerald-700"
                >
                  Take Chapter {activeChapter.chapter_index} Assessment
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => handleOpenStudy(activeChapter)}
                  className="rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
                >
                  {activeChapter.study_progress > 0
                    ? `Continue Lesson (${activeChapter.study_progress}%)`
                    : "Start Lesson"}
                </button>
              )}
            </div>
          </div>
        </section>
      ) : null}

      {/* Filter Tabs + Status Legend */}
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div className="inline-flex flex-wrap items-center gap-1 rounded-md border border-[#E2E8F0] bg-white p-1 dark:border-slate-800 dark:bg-slate-900">
          <button
            type="button"
            onClick={() => setActiveFilter("ALL")}
            className={`rounded px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeFilter === "ALL"
                ? "bg-[#2563EB] text-white"
                : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
            }`}
          >
            All Chapters (17)
          </button>

          <button
            type="button"
            onClick={() => setActiveFilter("PF")}
            className={`rounded px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeFilter === "PF"
                ? "bg-[#2563EB] text-white"
                : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
            }`}
          >
            Programming Fundamentals (1–9)
          </button>

          <button
            type="button"
            onClick={() => setActiveFilter("OOP")}
            className={`rounded px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeFilter === "OOP"
                ? "bg-[#2563EB] text-white"
                : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
            }`}
          >
            Object-Oriented Programming (10–17)
          </button>
        </div>

        <div className="flex items-center gap-4 text-xs text-[#475569] dark:text-slate-400">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-[#16A34A]" />
            Completed
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-[#2563EB]" />
            Active
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-slate-300 dark:bg-slate-600" />
            Locked
          </span>
        </div>
      </div>

      {/* Sequential Chapter Cards */}
      <div className="space-y-3">
        {filteredChapters.map((ch) => {
          const isCompleted = ch.status === "completed";
          const isActive = ch.status === "active";
          const isLocked = ch.status === "locked";
          const readyForAssessment = isActive && ch.study_gate_passed;

          return (
            <div
              key={ch.chapter_index}
              className={`rounded-md border p-5 transition-colors ${
                isCompleted
                  ? "border-emerald-200 bg-white dark:border-emerald-900/60 dark:bg-slate-900"
                  : isActive
                  ? "border-[#2563EB] bg-white dark:border-blue-500 dark:bg-slate-900"
                  : "border-[#E2E8F0] bg-[#F8FAFC]/80 dark:border-slate-800 dark:bg-slate-900/60"
              }`}
            >
              <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                <div className="flex items-start gap-4">
                  {/* Left Chapter Number / Status Badge */}
                  <div
                    className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-md font-mono text-xs font-bold ${
                      isCompleted
                        ? "bg-[#16A34A] text-white"
                        : isActive
                        ? "bg-[#2563EB] text-white"
                        : "border border-[#E2E8F0] bg-white text-[#94A3B8] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-500"
                    }`}
                  >
                    {isCompleted
                      ? "✓"
                      : isLocked
                      ? "🔒"
                      : String(ch.chapter_index).padStart(2, "0")}
                  </div>

                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-medium text-[#64748B] dark:text-slate-400">
                        Chapter {ch.chapter_index}
                      </span>
                      <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#475569] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">
                        {ch.track}
                      </span>

                      {isCompleted && (
                        <span className="rounded bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-[#16A34A] dark:bg-emerald-950/60 dark:text-emerald-400">
                          Completed
                          {typeof ch.best_score === "number" ? ` • ${ch.best_score}%` : ""}
                        </span>
                      )}

                      {isActive && !readyForAssessment && (
                        <span className="rounded bg-[#EFF6FF] px-2 py-0.5 text-[11px] font-semibold text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                          Active Module
                        </span>
                      )}

                      {readyForAssessment && (
                        <span className="rounded bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-[#16A34A] dark:bg-emerald-950/60 dark:text-emerald-400">
                          100% Study Complete • Assessment Ready
                        </span>
                      )}

                      {isLocked && (
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-[#64748B] dark:bg-slate-800 dark:text-slate-400">
                          Locked
                        </span>
                      )}
                    </div>

                    <h3
                      className={`mt-1 text-base font-bold ${
                        isLocked
                          ? "text-[#475569] dark:text-slate-400"
                          : "text-[#0F172A] dark:text-white"
                      }`}
                    >
                      {ch.title}
                    </h3>

                    {isLocked ? (
                      <p className="mt-1 text-xs text-[#64748B] dark:text-slate-500">
                        {ch.chapter_index === 1
                          ? "Click 'Unlock Chapter 1' at the top to begin your guided C++ roadmap."
                          : `Complete Chapter ${ch.chapter_index - 1} study (100%) and pass its assessment to unlock.`}
                      </p>
                    ) : (
                      <div className="mt-2.5 flex items-center gap-3">
                        <div className="h-2 w-40 overflow-hidden rounded-full bg-[#E2E8F0] sm:w-52 dark:bg-slate-800">
                          <div
                            className={`h-full transition-all duration-300 ${
                              isCompleted || readyForAssessment
                                ? "bg-[#16A34A]"
                                : "bg-[#2563EB]"
                            }`}
                            style={{ width: `${ch.study_progress}%` }}
                          />
                        </div>
                        <span
                          className={`font-mono text-xs font-semibold ${
                            isCompleted || readyForAssessment
                              ? "text-[#16A34A] dark:text-emerald-400"
                              : "text-[#2563EB] dark:text-blue-400"
                          }`}
                        >
                          {isCompleted
                            ? "100% Verified"
                            : `${ch.study_progress}% Study Complete`}
                        </span>
                      </div>
                    )}
                  </div>
                </div>

                {/* Right Action Controls */}
                <div className="flex shrink-0 flex-wrap items-center gap-2.5">
                  {isLocked && (
                    <button
                      type="button"
                      disabled
                      className="cursor-not-allowed rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2 text-xs font-semibold text-[#94A3B8] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-600"
                    >
                      Locked
                    </button>
                  )}

                  {isActive && !readyForAssessment && (
                    <button
                      type="button"
                      onClick={() => handleOpenStudy(ch)}
                      className="rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
                    >
                      {ch.study_progress > 0 ? "Continue Lesson" : "Start Lesson"}
                    </button>
                  )}

                  {readyForAssessment && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleOpenStudy(ch)}
                        className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-semibold text-[#0F172A] transition-colors hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-blue-500"
                      >
                        Review Lessons
                      </button>
                      <button
                        type="button"
                        onClick={() => handleOpenAssessment(ch)}
                        className="rounded-md bg-[#16A34A] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-700"
                      >
                        Take Assessment
                      </button>
                    </>
                  )}

                  {isCompleted && (
                    <button
                      type="button"
                      onClick={() => handleOpenStudy(ch)}
                      className="rounded-md border border-[#E2E8F0] bg-white px-4 py-2 text-xs font-semibold text-[#0F172A] transition-colors hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-blue-500"
                    >
                      Review Lessons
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