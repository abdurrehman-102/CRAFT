import React, { useState, useEffect } from "react";
import { fetchDashboardOverview } from "../api/dashboardApi";

const PACE_LABELS = {
  guided_slow: "Guided Slow",
  balanced: "Balanced",
  accelerated: "Accelerated",
};

const STYLE_LABELS = {
  analogy_and_dry_run: "Analogy and Dry-Run",
  step_by_step: "Step-by-Step Structured",
  concise_technical: "Concise Technical",
};

const SCAFFOLDING_LABELS = {
  high: "High Scaffolding",
  medium: "Medium Scaffolding",
  low: "Low Scaffolding",
};

const DEPTH_LABELS = {
  level_1: "Level 1 - Foundational",
  level_2: "Level 2 - Applied",
  level_3: "Level 3 - Deep / Edge-Case",
};

export default function DashboardPage({
  token,
  onNavigate,
  onQuickAskSubmit,
  onOpenStudyChapter,
}) {
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");
  const [quickQuestion, setQuickQuestion] = useState("");

  useEffect(() => {
    document.title = "Dashboard - CRAFT";
  }, []);

  useEffect(() => {
    let isMounted = true;
    async function loadDashboard() {
      setLoading(true);
      setErrorMsg("");
      try {
        const data = await fetchDashboardOverview(token);
        if (isMounted) setOverview(data);
      } catch (err) {
        if (isMounted) setErrorMsg(err.message);
      } finally {
        if (isMounted) setLoading(false);
      }
    }
    if (token) loadDashboard();
    return () => {
      isMounted = false;
    };
  }, [token]);

  const handleQuickAsk = (e) => {
    e.preventDefault();
    const trimmed = quickQuestion.trim();
    if (!trimmed) return;
    if (onQuickAskSubmit) {
      onQuickAskSubmit(trimmed);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#E2E8F0] bg-white p-8 text-sm text-[#475569] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          Loading your learner profile and active progress...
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

  if (!overview) return null;

  const { user, active_chapter, completed_chapters, stats, learner_profile } = overview;
  const hasStarted = Boolean(user.learning_started || active_chapter || completed_chapters.length > 0);
  const isActiveChapterPF = active_chapter && active_chapter.chapter_index <= 9;
  const readyForQuiz = active_chapter && active_chapter.learning_percentage >= 100;

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      {/* Top Student Greeting Header */}
      <div className="flex flex-col justify-between gap-3 border-b border-[#E2E8F0] pb-5 sm:flex-row sm:items-center dark:border-slate-800">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-[#0F172A] dark:text-white">
            Welcome back, {user.full_name}
          </h1>
          <p className="mt-1 text-xs text-[#475569] dark:text-slate-400">
            {user.university} | Roll No: {user.roll_no} | {user.semester} Semester
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onNavigate("curriculum")}
            className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-semibold text-[#0F172A] hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-white dark:hover:bg-slate-800"
          >
            View Full Curriculum
          </button>
          <button
            type="button"
            onClick={() => onNavigate("workspace")}
            className="rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-xs font-semibold text-[#0F172A] hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-white dark:hover:bg-slate-800"
          >
            Open C++ Workspace
          </button>
        </div>
      </div>

      {/* Quick Ask CRAFT Input Bar */}
      <section className="rounded-md border border-[#E2E8F0] bg-white p-5 sm:p-6 dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-bold text-[#0F172A] dark:text-white">
              Quick Ask CRAFT
            </h2>
            <p className="mt-0.5 text-xs text-[#475569] dark:text-slate-400">
              Ask any C++ Programming Fundamentals or OOP question to launch a syllabus-grounded session.
            </p>
          </div>
          <span className="hidden rounded bg-[#EFF6FF] px-2.5 py-1 font-mono text-[11px] font-semibold text-[#2563EB] sm:inline-block dark:bg-blue-950/60 dark:text-blue-400">
            RAG Guarded
          </span>
        </div>

        <form onSubmit={handleQuickAsk} className="flex flex-col gap-2.5 sm:flex-row">
          <label htmlFor="quick-ask-input" className="sr-only">
            Enter your C++ question
          </label>
          <input
            id="quick-ask-input"
            type="text"
            required
            value={quickQuestion}
            onChange={(e) => setQuickQuestion(e.target.value)}
            aria-label="Enter your C++ question"
            className="w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 text-sm text-[#0F172A] focus:border-[#2563EB] focus:bg-white dark:focus:bg-slate-950 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-white dark:focus:bg-slate-950"
          />
          <button
            type="submit"
            className="shrink-0 rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
          >
            Ask CRAFT
          </button>
        </form>
      </section>

      {/* Main Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left 7 Columns */}
        <div className="space-y-6 lg:col-span-7">
          {/* Continue Learning / Unlock Prompt Card */}
          <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3.5 dark:border-slate-800">
              <span className="text-xs font-bold uppercase tracking-wider text-[#2563EB] dark:text-blue-400">
                {hasStarted ? "Continue Learning" : "Getting Started"}
              </span>
              {active_chapter && (
                <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-0.5 text-[11px] font-semibold text-[#475569] dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">
                  {isActiveChapterPF ? "Programming Fundamentals" : "Object-Oriented Programming"}
                </span>
              )}
            </div>

            {active_chapter ? (
              <div className="mt-5">
                <div className="flex items-baseline justify-between gap-4">
                  <h3 className="text-xl font-bold text-[#0F172A] dark:text-white">
                    Chapter {active_chapter.chapter_index}: {active_chapter.chapter_key}
                  </h3>
                  <span className="shrink-0 font-mono text-xs font-bold text-[#2563EB] dark:text-blue-400">
                    {active_chapter.learning_percentage}% Learned
                  </span>
                </div>

                <div className="mt-3 h-2 w-full overflow-hidden rounded-xs bg-[#F1F5F9] dark:bg-slate-800">
                  <div
                    className="h-full bg-[#2563EB] transition-all duration-300"
                    style={{ width: `${active_chapter.learning_percentage}%` }}
                  />
                </div>

                <div className="mt-4 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 dark:border-slate-800 dark:bg-slate-950/70">
                  <p className="text-[11px] font-bold uppercase tracking-wide text-[#475569] dark:text-slate-400">
                    Personalized Focus Recommendation
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-[#0F172A] dark:text-slate-200">
                    {learner_profile.focus_recommendation}
                  </p>
                </div>

               <div className="mt-5 flex flex-wrap items-center gap-3">
                  {readyForQuiz ? (
                    <button
                      type="button"
                      onClick={() => onNavigate("assessments")}
                      className="rounded-md bg-[#16A34A] px-4 py-2.5 text-xs font-semibold text-white hover:bg-green-700"
                    >
                      Start Chapter Assessment
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onOpenStudyChapter(active_chapter)}
                      className="rounded-md bg-[#2563EB] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
                    >
                      {active_chapter.learning_percentage > 0 ? "Resume Lesson" : "Start Lesson"}
                    </button>
                  )}
                  <span className="text-xs text-[#475569] dark:text-slate-400">
                    {readyForQuiz
                      ? "100% study gate completed. Pass the quiz to unlock the next chapter."
                      : "Reach 100% study completion to unlock the chapter assessment."}
                  </span>
                </div>
              </div>
            ) : stats.completed_count === 17 ? (
              <div className="mt-5">
                <h3 className="text-lg font-bold text-[#16A34A]">
                  All 17 Chapters Completed
                </h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#475569] dark:text-slate-400">
                  You have completed the full Programming Fundamentals and Object-Oriented Programming curriculum.
                </p>
                <button
                  type="button"
                  onClick={() => onNavigate("certificate")}
                  className="mt-4 rounded-md bg-[#2563EB] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
                >
                  View Completion Certificate
                </button>
              </div>
            ) : (
              <div className="mt-5">
                <h3 className="text-lg font-bold text-[#0F172A] dark:text-white">
                  No Chapter Unlocked Yet
                </h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#475569] dark:text-slate-400">
                  Open the Curriculum roadmap to review the structured C++ modules and unlock Chapter 1 to begin your guided learning path.
                </p>
                <button
                  type="button"
                  onClick={() => onNavigate("curriculum")}
                  className="mt-4 rounded-md bg-[#2563EB] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
                >
                  Open Curriculum Roadmap
                </button>
              </div>
            )}
          </section>

          {/* Completed Chapters (Only shown once learning has started) */}
          {hasStarted && (
            <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3.5 dark:border-slate-800">
                <h2 className="text-sm font-bold text-[#0F172A] dark:text-white">
                  Completed Chapters ({completed_chapters.length})
                </h2>
                <span className="text-xs text-[#475569] dark:text-slate-400">
                  Verified Mastery
                </span>
              </div>

              {completed_chapters.length === 0 ? (
                <p className="mt-4 text-xs leading-relaxed text-[#475569] dark:text-slate-400">
                  No chapters completed yet. Complete your active lesson and pass its assessment to record mastery here.
                </p>
              ) : (
                <ul className="mt-4 divide-y divide-[#E2E8F0] dark:divide-slate-800">
                  {completed_chapters.map((ch) => (
                    <li
                      key={ch.chapter_index}
                      className="flex items-center justify-between py-2.5 text-xs"
                    >
                      <div className="flex items-center gap-2.5">
                        <span className="flex h-5 w-5 items-center justify-center rounded bg-green-50 text-[#16A34A] dark:bg-green-950/50 dark:text-green-400">
                          <svg className="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2.5">
                            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                          </svg>
                        </span>
                        <span className="font-semibold text-[#0F172A] dark:text-white">
                          Chapter {ch.chapter_index}: {ch.chapter_key}
                        </span>
                      </div>
                      <span className="rounded bg-green-50 px-2 py-0.5 text-[11px] font-semibold text-[#16A34A] dark:bg-green-950/40 dark:text-green-400">
                        Passed
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </div>

        {/* Right 5 Columns */}
        <div className="space-y-6 lg:col-span-5">
          {/* Live Behavioral Learner Profile Telemetry */}
          <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3.5 dark:border-slate-800">
              <div>
                <h2 className="text-sm font-bold text-[#0F172A] dark:text-white">
                  Adaptive Learner State
                </h2>
                <p className="mt-0.5 text-[11px] text-[#475569] dark:text-slate-400">
                  Updated automatically from your study and coding signals
                </p>
              </div>
              <span className="rounded bg-[#EFF6FF] px-2 py-0.5 text-[11px] font-semibold text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                Live Model
              </span>
            </div>

            <div className="mt-4 space-y-3 text-xs">
              <div className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 dark:border-slate-800 dark:bg-slate-950/70">
                <span className="font-medium text-[#475569] dark:text-slate-400">
                  Learning Pace
                </span>
                <span className="font-semibold text-[#0F172A] dark:text-white">
                  {PACE_LABELS[learner_profile.learning_pace] || learner_profile.learning_pace}
                </span>
              </div>

              <div className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 dark:border-slate-800 dark:bg-slate-950/70">
                <span className="font-medium text-[#475569] dark:text-slate-400">
                  Explanation Style
                </span>
                <span className="font-semibold text-[#0F172A] dark:text-white">
                  {STYLE_LABELS[learner_profile.explanation_style] || learner_profile.explanation_style}
                </span>
              </div>

              <div className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 dark:border-slate-800 dark:bg-slate-950/70">
                <span className="font-medium text-[#475569] dark:text-slate-400">
                  Hint Scaffolding
                </span>
                <span className="font-semibold text-[#0F172A] dark:text-white">
                  {SCAFFOLDING_LABELS[learner_profile.hint_scaffolding] || learner_profile.hint_scaffolding}
                </span>
              </div>

              <div className="flex items-center justify-between rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 dark:border-slate-800 dark:bg-slate-950/70">
                <span className="font-medium text-[#475569] dark:text-slate-400">
                  Question Cognitive Depth
                </span>
                <span className="font-semibold text-[#0F172A] dark:text-white">
                  {DEPTH_LABELS[learner_profile.dominant_depth] || learner_profile.dominant_depth}
                </span>
              </div>

              {learner_profile.repeated_doubts && learner_profile.repeated_doubts.length > 0 && (
                <div className="rounded-md border border-amber-200 bg-amber-50/70 p-3 dark:border-amber-900/50 dark:bg-amber-950/30">
                  <p className="text-[11px] font-semibold text-[#D97706]">
                    Flagged Concepts for Reinforcement
                  </p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {learner_profile.repeated_doubts.map((topic) => (
                      <span
                        key={topic}
                        className="rounded border border-amber-300 bg-white px-2 py-0.5 text-[11px] font-medium text-[#0F172A] dark:border-amber-800 dark:bg-slate-900 dark:text-slate-200"
                      >
                        {topic}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </section>

          {/* Curriculum Progress Summary (Only shown once learning has started) */}
          {hasStarted && (
            <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3.5 dark:border-slate-800">
                <h2 className="text-sm font-bold text-[#0F172A] dark:text-white">
                  Curriculum Progress Summary
                </h2>
                <span className="font-mono text-xs font-bold text-[#0F172A] dark:text-white">
                  {stats.completed_count} / {stats.total_chapters} ({stats.overall_percentage}%)
                </span>
              </div>

              <div className="mt-4 space-y-4">
                <div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[#0F172A] dark:text-slate-200">
                      Programming Fundamentals (Ch 1-9)
                    </span>
                    <span className="font-mono text-[#475569] dark:text-slate-400">
                      {stats.pf_completed} / {stats.pf_total}
                    </span>
                  </div>
                  <div className="mt-1.5 h-2 w-full overflow-hidden rounded-xs bg-[#F1F5F9] dark:bg-slate-800">
                    <div
                      className="h-full bg-[#2563EB] transition-all duration-300"
                      style={{ width: `${Math.round((stats.pf_completed / stats.pf_total) * 100)}%` }}
                    />
                  </div>
                </div>

                <div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[#0F172A] dark:text-slate-200">
                      Object-Oriented Programming (Ch 10-17)
                    </span>
                    <span className="font-mono text-[#475569] dark:text-slate-400">
                      {stats.oop_completed} / {stats.oop_total}
                    </span>
                  </div>
                  <div className="mt-1.5 h-2 w-full overflow-hidden rounded-xs bg-[#F1F5F9] dark:bg-slate-800">
                    <div
                      className="h-full bg-[#16A34A] transition-all duration-300"
                      style={{ width: `${Math.round((stats.oop_completed / stats.oop_total) * 100)}%` }}
                    />
                  </div>
                </div>
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}