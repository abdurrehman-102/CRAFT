import React, { useState, useEffect } from "react";
import { fetchDashboardOverview } from "../api/dashboardApi";

const LEVEL_BADGE_STYLES = {
  beginner:
    "border-emerald-200 bg-emerald-50 text-[#16A34A] dark:border-emerald-800/70 dark:bg-emerald-950/50 dark:text-emerald-400",
  intermediate:
    "border-blue-200 bg-[#EFF6FF] text-[#2563EB] dark:border-blue-800/70 dark:bg-blue-950/50 dark:text-blue-400",
  advanced:
    "border-purple-200 bg-purple-50 text-purple-700 dark:border-purple-800/70 dark:bg-purple-950/50 dark:text-purple-300",
};

export default function DashboardPage({
  token,
  onSelectChapter,
  onNavigate,
  onAskAboutTopic,
}) {
  const [dashboard, setDashboard] = useState(null);
  const [quickQuestion, setQuickQuestion] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    document.title = "Dashboard - CRAFT";
  }, []);

  useEffect(() => {
    let mounted = true;

    async function loadDashboard(silent = false) {
      if (!token) return;
      if (!silent) {
        setLoading(true);
      }
      setError("");
      try {
        const data = await fetchDashboardOverview(token);
        if (mounted) {
          setDashboard(data);
        }
      } catch (err) {
        if (mounted && !silent) {
          setError(err.message);
        }
      } finally {
        if (mounted && !silent) {
          setLoading(false);
        }
      }
    }

    loadDashboard(false);

    const handleFocusRefresh = () => {
      loadDashboard(true);
    };

    const handleVisibilityRefresh = () => {
      if (document.visibilityState === "visible") {
        loadDashboard(true);
      }
    };

    window.addEventListener("focus", handleFocusRefresh);
    document.addEventListener("visibilitychange", handleVisibilityRefresh);

    return () => {
      mounted = false;
      window.removeEventListener("focus", handleFocusRefresh);
      document.removeEventListener("visibilitychange", handleVisibilityRefresh);
    };
  }, [token]);

  const handleQuickAskSubmit = (e) => {
    e.preventDefault();
    const trimmed = quickQuestion.trim();
    if (onAskAboutTopic) {
      onAskAboutTopic(trimmed);
    } else if (onNavigate) {
      onNavigate("ask");
    }
  };

  const handleOpenStudy = (chapter) => {
    if (chapter && onSelectChapter) {
      onSelectChapter(chapter);
    }
    if (onNavigate) {
      onNavigate("study");
    }
  };

  const handleOpenAssessment = (chapter) => {
    if (chapter && onSelectChapter) {
      onSelectChapter(chapter);
    }
    if (onNavigate) {
      onNavigate("assessments");
    }
  };

  const handleOpenWorkspace = (chapter) => {
    if (chapter && onSelectChapter) {
      onSelectChapter(chapter);
    }
    if (onNavigate) {
      onNavigate("workspace");
    }
  };

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-7xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#E2E8F0] bg-white p-8 text-center text-xs font-medium text-[#475569] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          Loading student dashboard...
        </div>
      </div>
    );
  }

  const activeChapter = dashboard?.active_chapter || null;
  const completedChapters = dashboard?.completed_chapters || [];
  const completedCount = dashboard?.completed_count ?? 0;
  const completionPercentage = dashboard?.completion_percentage ?? 0;
  const pfCompleted = dashboard?.pf_completed ?? 0;
  const oopCompleted = dashboard?.oop_completed ?? 0;
  const learnerState = dashboard?.learner_state || {
    inferred_level: "beginner",
    level_label: "Beginner",
    tier_summary:
      "Guided step-by-step lessons, everyday analogies, line-by-line dry runs, and direct Socratic hints.",
    learning_pace: "Guided Step-by-Step",
    explanation_style: "Analogy and Dry-Run",
    hint_scaffolding: "High (Line-Level Hints)",
    question_cognitive_depth: "Tier 1 — Foundational",
    adaptation_reason:
      "Calibrated to Beginner tier from your profile — automatically adapts after 3 consecutive workspace passes or failures.",
  };

  const diagnosticInsights = dashboard?.diagnostic_insights || {
    total_workspace_runs: 0,
    passed_runs: 0,
    accuracy_percentage: null,
    recurring_error_tags: [],
  };

  const levelKey = (learnerState.inferred_level || "beginner").toLowerCase();
  const levelBadgeClass =
    LEVEL_BADGE_STYLES[levelKey] || LEVEL_BADGE_STYLES.beginner;
  const weakTags = diagnosticInsights.recurring_error_tags || [];

  const pfWidth = Math.round((pfCompleted / 9) * 100);
  const oopWidth = Math.round((oopCompleted / 8) * 100);
  const allMastered = completedCount >= 17;

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
          {error}
        </div>
      )}

      {/* Top Row: Quick Ask CRAFT */}
      <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h1 className="text-base font-bold text-[#0F172A] dark:text-white">
              Quick Ask CRAFT
            </h1>
            <p className="mt-1 text-xs text-[#475569] dark:text-slate-400">
              Ask any C++ Programming Fundamentals or OOP question — answers automatically adapt to your{" "}
              <span className="font-semibold text-[#0F172A] dark:text-slate-200">
                {learnerState.level_label}
              </span>{" "}
              profile.
            </p>
          </div>
          <span
            className={`rounded border px-2.5 py-1 text-[11px] font-semibold ${levelBadgeClass}`}
          >
            {learnerState.level_label} Tier Active
          </span>
        </div>

        <form
          onSubmit={handleQuickAskSubmit}
          className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center"
        >
          <input
            type="text"
            value={quickQuestion}
            onChange={(e) => setQuickQuestion(e.target.value)}
            placeholder="Ask a C++ question (e.g., How do variables and data types work?)..."
            className="w-full flex-1 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 text-xs text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#2563EB] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-white dark:placeholder:text-slate-500 dark:focus:border-blue-500 dark:focus:bg-slate-950"
          />
          <button
            type="submit"
            className="shrink-0 rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
          >
            Ask CRAFT
          </button>
        </form>
      </section>

      {/* Middle Row: Continue Learning + Adaptive Learner State */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Continue Learning Card */}
        <section className="flex flex-col justify-between rounded-md border border-[#E2E8F0] bg-white p-6 lg:col-span-7 dark:border-slate-800 dark:bg-slate-900">
          {!dashboard?.has_unlocked_any ? (
            <div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold uppercase tracking-wider text-[#2563EB] dark:text-blue-400">
                  Guided C++ Roadmap
                </span>
                <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-[11px] font-medium text-[#475569] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">
                  Initial Setup
                </span>
              </div>

              <h2 className="mt-3 text-xl font-bold text-[#0F172A] dark:text-white">
                Unlock Chapter 1 to Start Learning
              </h2>
              <p className="mt-2 text-xs leading-relaxed text-[#475569] dark:text-slate-300">
                Open the Curriculum Roadmap to unlock Chapter 1 (Variables and data types) and begin your personalized{" "}
                {learnerState.level_label}-level C++ lessons.
              </p>

              <div className="mt-6">
                <button
                  type="button"
                  onClick={() => onNavigate && onNavigate("curriculum")}
                  className="rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
                >
                  Open Curriculum Roadmap
                </button>
              </div>
            </div>
          ) : allMastered ? (
            <div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold uppercase tracking-wider text-[#16A34A] dark:text-emerald-400">
                  Curriculum Mastered
                </span>
                <span className="rounded border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-[#16A34A] dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-400">
                  17 / 17 Completed
                </span>
              </div>

              <h2 className="mt-3 text-xl font-bold text-[#0F172A] dark:text-white">
                All C++ Chapters Verified
              </h2>
              <p className="mt-2 text-xs leading-relaxed text-[#475569] dark:text-slate-300">
                You have completed all Programming Fundamentals and Object-Oriented Programming chapters and passed every assessment.
              </p>

              <div className="mt-6">
                <button
                  type="button"
                  onClick={() => onNavigate && onNavigate("workspace")}
                  className="rounded-md bg-[#16A34A] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-700"
                >
                  Open C++ Workspace
                </button>
              </div>
            </div>
          ) : activeChapter ? (
            <>
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold uppercase tracking-wider text-[#2563EB] dark:text-blue-400">
                    Continue Learning
                  </span>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${levelBadgeClass}`}
                    >
                      {learnerState.level_label} Mode
                    </span>
                    <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-0.5 text-[11px] font-medium text-[#475569] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">
                      {activeChapter.track_label}
                    </span>
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-baseline justify-between gap-2">
                  <h2 className="text-lg font-bold text-[#0F172A] sm:text-xl dark:text-white">
                    Chapter {activeChapter.chapter_index}: {activeChapter.title}
                  </h2>
                  <span
                    className={`font-mono text-xs font-bold ${
                      activeChapter.study_gate_passed
                        ? "text-[#16A34A] dark:text-emerald-400"
                        : "text-[#2563EB] dark:text-blue-400"
                    }`}
                  >
                    {activeChapter.study_progress}% Learned
                  </span>
                </div>

                {/* Study Progress Bar */}
                <div className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-[#E2E8F0] dark:bg-slate-800">
                  <div
                    className={`h-full transition-all duration-300 ${
                      activeChapter.study_gate_passed
                        ? "bg-[#16A34A]"
                        : "bg-[#2563EB]"
                    }`}
                    style={{ width: `${activeChapter.study_progress}%` }}
                  />
                </div>

                {/* Personalized Focus Recommendation Box */}
                <div className="mt-4 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-4 dark:border-slate-800 dark:bg-slate-950">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-slate-400">
                    Personalized Focus Recommendation ({learnerState.level_label})
                  </p>
                  <p className="mt-1.5 text-xs leading-relaxed text-[#0F172A] dark:text-slate-200">
                    {activeChapter.focus_recommendation}
                  </p>
                </div>

                {/* Weak-Topic Diagnostic Alert (if AssessmentAgent detected recurring errors) */}
                {weakTags.length > 0 && (
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 dark:border-amber-900/50 dark:bg-amber-950/25">
                    <div className="text-xs text-amber-900 dark:text-amber-300">
                      <span className="font-bold">Remedial Focus Detected:</span>{" "}
                      {weakTags
                        .slice(0, 2)
                        .map((t) => `${t.tag.replace(/_/g, " ")} (${t.count}x)`)
                        .join(", ")}
                    </div>
                    <button
                      type="button"
                      onClick={() => handleOpenWorkspace(activeChapter)}
                      className="rounded border border-amber-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-amber-900 transition-colors hover:bg-amber-100 dark:border-amber-800 dark:bg-slate-900 dark:text-amber-300 dark:hover:bg-amber-950/60"
                    >
                      Practice Remedial Drill
                    </button>
                  </div>
                )}
              </div>

              {/* Bottom CTA Row */}
              <div className="mt-5 flex flex-wrap items-center gap-3">
                {activeChapter.study_gate_passed ? (
                  <>
                    <button
                      type="button"
                      onClick={() => handleOpenAssessment(activeChapter)}
                      className="rounded-md bg-[#16A34A] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-700"
                    >
                      Take Assessment
                    </button>
                    <button
                      type="button"
                      onClick={() => handleOpenStudy(activeChapter)}
                      className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-semibold text-[#0F172A] transition-colors hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-blue-500"
                    >
                      Review Lessons
                    </button>
                    <span className="text-xs text-[#475569] dark:text-slate-400">
                      100% study complete! Pass the assessment to unlock{" "}
                      {activeChapter.chapter_index < 17
                        ? `Chapter ${activeChapter.chapter_index + 1}`
                        : "curriculum mastery"}
                      .
                    </span>
                  </>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => handleOpenStudy(activeChapter)}
                      className="rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
                    >
                      {activeChapter.study_progress > 0
                        ? "Continue Lesson"
                        : "Start Lesson"}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleOpenWorkspace(activeChapter)}
                      className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-semibold text-[#0F172A] transition-colors hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-blue-500"
                    >
                      Practice in Workspace
                    </button>
                  </>
                )}
              </div>
            </>
          ) : null}
        </section>

        {/* Right: Adaptive Learner State (3-Tier Live Model) */}
        <section className="rounded-md border border-[#E2E8F0] bg-white p-6 lg:col-span-5 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 className="text-base font-bold text-[#0F172A] dark:text-white">
                Adaptive Learner State
              </h2>
              <p className="mt-0.5 text-xs text-[#475569] dark:text-slate-400">
                3-tier closed-loop personalization model
              </p>
            </div>
            <span
              className={`shrink-0 rounded border px-2.5 py-1 text-[11px] font-bold ${levelBadgeClass}`}
            >
              {learnerState.level_label}
            </span>
          </div>

          {/* Tier Strategy Summary */}
          <p className="mt-3 text-xs leading-relaxed text-[#475569] dark:text-slate-300">
            {learnerState.tier_summary}
          </p>

          <div className="mt-4 space-y-2">
            <div className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2 text-xs dark:border-slate-800 dark:bg-slate-950">
              <span className="text-[#475569] dark:text-slate-400">
                Active Tier
              </span>
              <span className="font-bold text-[#0F172A] dark:text-white">
                {learnerState.level_label} ({learnerState.question_cognitive_depth})
              </span>
            </div>

            <div className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2 text-xs dark:border-slate-800 dark:bg-slate-950">
              <span className="text-[#475569] dark:text-slate-400">
                Learning Pace
              </span>
              <span className="font-semibold text-[#0F172A] dark:text-white">
                {learnerState.learning_pace}
              </span>
            </div>

            <div className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2 text-xs dark:border-slate-800 dark:bg-slate-950">
              <span className="text-[#475569] dark:text-slate-400">
                Explanation Style
              </span>
              <span className="font-semibold text-[#0F172A] dark:text-white">
                {learnerState.explanation_style}
              </span>
            </div>

            <div className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2 text-xs dark:border-slate-800 dark:bg-slate-950">
              <span className="text-[#475569] dark:text-slate-400">
                Socratic Hint Scaffolding
              </span>
              <span className="font-semibold text-[#0F172A] dark:text-white">
                {learnerState.hint_scaffolding}
              </span>
            </div>
          </div>

          {/* Live Auto-Adaptation Log */}
          <div className="mt-3 rounded-md border border-[#2563EB]/20 bg-[#EFF6FF]/60 p-3 text-[11px] leading-relaxed text-[#1E3A8A] dark:border-blue-900/50 dark:bg-blue-950/30 dark:text-blue-300">
            <span className="font-bold">Adaptation Status: </span>
            {learnerState.adaptation_reason}
          </div>
        </section>
      </div>

      {/* Bottom Row: Completed Chapters + Curriculum Progress Summary */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Completed Chapters (Assessment-Verified Only) */}
        <section className="rounded-md border border-[#E2E8F0] bg-white p-6 lg:col-span-7 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base font-bold text-[#0F172A] dark:text-white">
              Completed Chapters ({completedCount})
            </h2>
            <span className="text-xs font-medium text-[#64748B] dark:text-slate-400">
              Verified Mastery
            </span>
          </div>

          {completedChapters.length === 0 ? (
            <p className="mt-4 text-xs leading-relaxed text-[#475569] dark:text-slate-400">
              No chapters completed yet. Complete your active lesson and pass its assessment to record mastery here.
            </p>
          ) : (
            <div className="mt-4 space-y-2.5">
              {completedChapters.map((ch) => (
                <div
                  key={ch.chapter_index}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-emerald-200 bg-emerald-50/40 px-4 py-2.5 dark:border-emerald-900/50 dark:bg-emerald-950/20"
                >
                  <div className="flex items-center gap-2.5">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[#16A34A] text-[11px] font-bold text-white">
                      ✓
                    </span>
                    <div>
                      <p className="text-xs font-bold text-[#0F172A] dark:text-white">
                        Chapter {ch.chapter_index}: {ch.title}
                      </p>
                      <p className="text-[11px] text-[#475569] dark:text-slate-400">
                        {ch.track} Track
                        {typeof ch.best_score === "number"
                          ? ` • Assessment Score: ${ch.best_score}%`
                          : " • Assessment Passed"}
                      </p>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => handleOpenStudy(ch)}
                    className="rounded border border-[#E2E8F0] bg-white px-3 py-1 text-[11px] font-semibold text-[#0F172A] transition-colors hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-blue-500"
                  >
                    Review
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Right: Curriculum Progress Summary (Assessment-Verified Only) */}
        <section className="rounded-md border border-[#E2E8F0] bg-white p-6 lg:col-span-5 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base font-bold text-[#0F172A] dark:text-white">
              Curriculum Progress Summary
            </h2>
            <span className="font-mono text-xs font-bold text-[#2563EB] dark:text-blue-400">
              {completedCount} / 17 ({completionPercentage}%)
            </span>
          </div>

          <div className="mt-5 space-y-4">
            <div>
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-[#0F172A] dark:text-slate-200">
                  Programming Fundamentals (Ch 1-9)
                </span>
                <span className="font-mono font-semibold text-[#475569] dark:text-slate-400">
                  {pfCompleted} / 9
                </span>
              </div>
              <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-[#E2E8F0] dark:bg-slate-800">
                <div
                  className="h-full bg-[#16A34A] transition-all duration-300"
                  style={{ width: `${pfWidth}%` }}
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-[#0F172A] dark:text-slate-200">
                  Object-Oriented Programming (Ch 10-17)
                </span>
                <span className="font-mono font-semibold text-[#475569] dark:text-slate-400">
                  {oopCompleted} / 8
                </span>
              </div>
              <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-[#E2E8F0] dark:bg-slate-800">
                <div
                  className="h-full bg-[#16A34A] transition-all duration-300"
                  style={{ width: `${oopWidth}%` }}
                />
              </div>
            </div>

            {diagnosticInsights.total_workspace_runs > 0 && (
              <div className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 text-xs dark:border-slate-800 dark:bg-slate-950">
                <div className="flex items-center justify-between">
                  <span className="text-[#475569] dark:text-slate-400">
                    Workspace Execution Accuracy
                  </span>
                  <span className="font-mono font-bold text-[#0F172A] dark:text-white">
                    {diagnosticInsights.passed_runs}/{diagnosticInsights.total_workspace_runs} ({diagnosticInsights.accuracy_percentage}%)
                  </span>
                </div>
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}