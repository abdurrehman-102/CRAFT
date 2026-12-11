import React, { useState, useEffect, useMemo, useRef } from "react";
import {
  fetchAssessmentsOverview,
  startAssessmentSession,
  submitAssessmentSession,
} from "../api/assessmentApi";

const TARGET_STUDY_CHAPTER_KEY = "craft_target_study_chapter";

const PART_B_LABELS = {
  scenario: {
    badge: "Practical Coding Scenario (C++20 Sandbox)",
    hint: "Write a complete C++20 program reading from std::cin and printing to std::cout.",
  },
  error_finding: {
    badge: "Error Finding & Bug Fix (C++20 Sandbox)",
    hint: "Identify and fix the bug(s) in the C++20 code below so it compiles and passes test cases.",
  },
  predict_output: {
    badge: "Trace & Predict Console Output",
    hint: "Trace the C++ snippet carefully and enter the exact output printed to the console.",
  },
  fill_in_the_blanks: {
    badge: "Fill in the Blanks",
    hint: "Enter the exact C++ keyword, operator, or expression that belongs in ____.",
  },
};

export default function AssessmentsPage({
  token,
  selectedChapter,
  onSelectChapter,
  autoStartChapter,
  onClearAutoStart,
  onNavigate,
}) {
  const [overview, setOverview] = useState(null);
  const [loadingOverview, setLoadingOverview] = useState(true);
  const [mode, setMode] = useState("guided");
  const [selectedGuidedChapter, setSelectedGuidedChapter] = useState(
    selectedChapter?.chapter_index || ""
  );
  const [selectedOpenChapter, setSelectedOpenChapter] = useState(0);
  const [questionCount, setQuestionCount] = useState(7);

  const [activeTest, setActiveTest] = useState(null);
  const [initialPartBCode, setInitialPartBCode] = useState("");
  const [startingTest, setStartingTest] = useState(false);
  const [mcqAnswers, setMcqAnswers] = useState({});
  const [partBResponse, setPartBResponse] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [gradedResult, setGradedResult] = useState(null);
  const [showRawCompilerLog, setShowRawCompilerLog] = useState(false);
  const [error, setError] = useState("");

  const autoStartedRef = useRef(false);

  useEffect(() => {
    document.title = "Adaptive C++ Assessments - CRAFT";
  }, []);

  const loadOverview = async () => {
    if (!token) return;
    setLoadingOverview(true);
    try {
      const data = await fetchAssessmentsOverview(token);
      setOverview(data);

      const readyChapters = (data.guided_chapters || []).filter(
        (c) => c.study_ready
      );
      if (readyChapters.length > 0) {
        const incoming = autoStartChapter || selectedChapter?.chapter_index;
        const matched = readyChapters.find((c) => c.chapter_index === incoming);
        setSelectedGuidedChapter(
          matched
            ? matched.chapter_index
            : readyChapters[readyChapters.length - 1].chapter_index
        );
      } else if (data.guided_state === "no_course_unlocked" && !autoStartChapter) {
        setMode("open");
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingOverview(false);
    }
  };

  useEffect(() => {
    loadOverview();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const launchTestSession = async (targetMode, targetChapterIdx = null) => {
    setError("");
    setGradedResult(null);
    setShowRawCompilerLog(false);
    setStartingTest(true);

    try {
      const session = await startAssessmentSession(token, {
        mode: targetMode,
        chapterIndex:
          targetMode === "guided"
            ? Number(targetChapterIdx ?? selectedGuidedChapter)
            : targetMode === "open"
              ? Number(selectedOpenChapter) || null
              : null,
        questionCount: targetMode === "open" ? Number(questionCount) : null,
      });

      setActiveTest(session);
      setMcqAnswers({});
      const pb = session.part_b;
      if (pb && (pb.type === "scenario" || pb.type === "error_finding")) {
        const starter = pb.starter_code || "";
        setInitialPartBCode(starter);
        setPartBResponse(starter);
      } else {
        setInitialPartBCode("");
        setPartBResponse("");
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(err.message);
    } finally {
      setStartingTest(false);
    }
  };

  useEffect(() => {
    if (!token || loadingOverview || autoStartedRef.current) return;
    if (autoStartChapter && Number(autoStartChapter) > 0) {
      autoStartedRef.current = true;
      const chNum = Number(autoStartChapter);
      setMode("guided");
      setSelectedGuidedChapter(chNum);
      if (onClearAutoStart) onClearAutoStart();
      launchTestSession("guided", chNum);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, loadingOverview, autoStartChapter]);

  const readyGuidedChapters = useMemo(
    () => (overview?.guided_chapters || []).filter((c) => c.study_ready),
    [overview]
  );

  const handleStartTest = () => {
    launchTestSession(mode);
  };

  const handleStartFinalExam = () => {
    launchTestSession("final_exam");
  };

  const handleSelectMcq = (questionId, optionIndex) => {
    setMcqAnswers((prev) => ({
      ...prev,
      [questionId]: optionIndex,
    }));
  };

  const allMcqsAnswered = useMemo(() => {
    if (!activeTest) return false;
    const mcqs = activeTest.mcqs || [];
    if (mcqs.length === 0) return Boolean(activeTest.part_b);
    return mcqs.every((m) => typeof mcqAnswers[m.id] === "number");
  }, [activeTest, mcqAnswers]);

  const partBAttempted = useMemo(() => {
    const pb = activeTest?.part_b;
    if (!pb) return true;
    const trimmed = partBResponse.trim();
    if (!trimmed) return false;
    if (pb.type === "error_finding" || pb.type === "scenario") {
      return trimmed !== initialPartBCode.trim();
    }
    return true;
  }, [activeTest, partBResponse, initialPartBCode]);

  const canSubmit = useMemo(() => {
    return allMcqsAnswered && partBAttempted && !submitting;
  }, [allMcqsAnswered, partBAttempted, submitting]);

  const handleSubmitTest = async () => {
    if (!activeTest || !canSubmit) return;
    setError("");
    setSubmitting(true);

    try {
      const report = await submitAssessmentSession(token, {
        sessionId: activeTest.session_id,
        mcqAnswers,
        partBResponse,
      });
      setGradedResult(report);
      setActiveTest(null);
      await loadOverview();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const nextChapterToStudy = useMemo(() => {
    if (!gradedResult?.passed || gradedResult?.mode !== "guided") return null;
    const unlocked = Number(gradedResult?.progression?.next_chapter_unlocked);
    if (unlocked >= 1 && unlocked <= 17) return unlocked;
    const currentCh = Number(gradedResult?.chapter_index);
    if (currentCh >= 1 && currentCh < 17) return currentCh + 1;
    return null;
  }, [gradedResult]);

  // Rule 7A: Issue & redirect to Certificate ONLY after passing the Final Certification Exam
  const shouldRedirectToCertificate = useMemo(() => {
    return Boolean(
      gradedResult?.passed &&
        gradedResult?.mode === "final_exam" &&
        gradedResult?.certification?.certificate_issued
    );
  }, [gradedResult]);

  // Rule 7A: Passing Chapter 17 unlocks the Final Exam (not direct certificate)
  const justUnlockedFinalExam = useMemo(() => {
    return Boolean(
      gradedResult?.passed &&
        gradedResult?.mode === "guided" &&
        (gradedResult?.progression?.all_chapters_completed ||
          Number(gradedResult?.chapter_index) === 17) &&
        !overview?.final_exam_status?.passed
    );
  }, [gradedResult, overview]);

  useEffect(() => {
    if (!shouldRedirectToCertificate || !onNavigate) return;
    const timer = setTimeout(() => {
      onNavigate("certificate");
    }, 2000);
    return () => clearTimeout(timer);
  }, [shouldRedirectToCertificate, onNavigate]);

  const handleProceedToNextChapter = (targetChapterIdx) => {
    const chNum = Number(targetChapterIdx);
    if (chNum >= 1 && chNum <= 17) {
      sessionStorage.setItem(TARGET_STUDY_CHAPTER_KEY, String(chNum));
      if (onSelectChapter) {
        onSelectChapter({ chapter_index: chNum });
      }
    }
    if (onNavigate) {
      onNavigate("study");
    }
  };

  if (loadingOverview && !overview) {
    return (
      <div className="mx-auto w-full max-w-6xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#E2E8F0] bg-white p-8 text-center text-xs font-medium text-[#475569] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          Loading Adaptive Assessment Engine...
        </div>
      </div>
    );
  }

  const metrics = overview?.learner_metrics || {};
  const finalExam = overview?.final_exam_status || {};
  const mcqCount = activeTest?.mcqs?.length || 0;
  const isFinalExamPassedResult = Boolean(
    gradedResult?.mode === "final_exam" && gradedResult?.passed
  );

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      {/* Top Header */}
      <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h1 className="mt-2 text-xl font-bold tracking-tight text-[#0F172A] sm:text-2xl dark:text-white">
              Adaptive C++ Assessments
            </h1>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="min-w-[130px] rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 dark:border-slate-800 dark:bg-slate-950">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                Adaptive Tier
              </p>
              <p className="mt-0.5 text-sm font-bold capitalize text-[#2563EB] dark:text-blue-400">
                {metrics.current_level || "beginner"}
              </p>
            </div>

            <div className="min-w-[130px] rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 dark:border-slate-800 dark:bg-slate-950">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                Daily Streak
              </p>
              <p className="mt-0.5 font-mono text-sm font-bold text-amber-600 dark:text-amber-400">
                {metrics.daily_streak || 0}{" "}
                {metrics.daily_streak === 1 ? "Day" : "Days"}
              </p>
            </div>
          </div>
        </div>
      </section>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
          {error}
        </div>
      )}

      {/* Graded Assessment Results Report */}
      {gradedResult && (
        <section className="space-y-5 rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#E2E8F0] pb-4 dark:border-slate-800">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded px-2.5 py-0.5 text-xs font-bold ${
                    gradedResult.passed
                      ? "bg-emerald-50 text-[#16A34A] dark:bg-emerald-950/50 dark:text-emerald-400"
                      : "bg-red-50 text-[#DC2626] dark:bg-red-950/50 dark:text-red-400"
                  }`}
                >
                  {gradedResult.passed
                    ? `PASSED (≥ ${gradedResult.pass_cutoff || 75}%)`
                    : `NEEDS REVISION (< ${gradedResult.pass_cutoff || 75}%)`}
                </span>
                <span className="rounded bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold uppercase text-[#475569] dark:bg-slate-800 dark:text-slate-300">
                  {gradedResult.mode === "final_exam"
                    ? "Final Certification Exam"
                    : gradedResult.mode === "guided"
                      ? "Guided Course Assessment"
                      : "Open Practice Mode"}
                </span>
              </div>
              <h2 className="mt-2 text-lg font-bold text-[#0F172A] dark:text-white">
                {gradedResult.chapter_title} — Score: {gradedResult.score_percent}%
              </h2>
              <p className="mt-1 text-xs text-[#475569] dark:text-slate-400">
                MCQs: {gradedResult.mcq_correct}/{gradedResult.mcq_total} correct
                {gradedResult.part_b_result && (
                  <>
                    {" "}
                    • Practical Challenge (
                    {gradedResult.part_b_result.type?.replace(/_/g, " ")}):{" "}
                    <strong>
                      {gradedResult.part_b_result.passed ? "Passed" : "Incorrect"}
                    </strong>
                  </>
                )}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              {/* Rule 10B: Lock retake once Final Certification Exam is passed */}
              {!isFinalExamPassedResult && (
                <button
                  type="button"
                  onClick={() =>
                    launchTestSession(gradedResult.mode, gradedResult.chapter_index)
                  }
                  disabled={startingTest}
                  className="rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
                >
                  {startingTest
                    ? "Generating Fresh Test..."
                    : "Retake with Fresh Questions"}
                </button>
              )}

              {shouldRedirectToCertificate && onNavigate && (
                <button
                  type="button"
                  onClick={() => onNavigate("certificate")}
                  className="rounded-md bg-[#16A34A] px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                >
                  View Official Certificate &rarr;
                </button>
              )}

              {justUnlockedFinalExam && (
                <button
                  type="button"
                  disabled={startingTest}
                  onClick={handleStartFinalExam}
                  className="rounded-md bg-[#16A34A] px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                >
                  {startingTest
                    ? "Preparing Final Exam..."
                    : "Start Final Certification Exam →"}
                </button>
              )}

              {!shouldRedirectToCertificate &&
                !justUnlockedFinalExam &&
                nextChapterToStudy &&
                onNavigate && (
                  <button
                    type="button"
                    onClick={() =>
                      handleProceedToNextChapter(nextChapterToStudy)
                    }
                    className="rounded-md bg-[#16A34A] px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    Study Chapter {nextChapterToStudy} &rarr;
                  </button>
                )}
            </div>
          </div>

          {/* Rule 7A: Final Exam Passed -> Official Certificate Issued Banner */}
          {shouldRedirectToCertificate && (
            <div className="rounded-md border border-emerald-300 bg-emerald-50/80 p-4 text-xs dark:border-emerald-800 dark:bg-emerald-950/40">
              <p className="font-bold text-[#16A34A] dark:text-emerald-400">
                Final Certification Exam Passed — Official Diploma Issued! Redirecting to your Certificates page...
              </p>
              {gradedResult.certification?.certificate_id && (
                <p className="mt-1 text-[#0F172A] dark:text-slate-200">
                  Credential ID:{" "}
                  <span className="font-mono font-bold">
                    {gradedResult.certification.certificate_id}
                  </span>{" "}
                  • Certified Tier: {gradedResult.certification.certified_tier}
                </p>
              )}
            </div>
          )}

          {/* Rule 7A: All 17 Chapters Passed -> Final Certification Exam Unlocked Banner */}
          {justUnlockedFinalExam && (
            <div className="rounded-md border border-[#2563EB]/40 bg-[#EFF6FF]/80 p-4 text-xs dark:border-blue-800 dark:bg-blue-950/40">
              <p className="font-bold text-[#2563EB] dark:text-blue-300">
                All 17 Chapters Completed — Final Certification Exam Unlocked!
              </p>
              <p className="mt-1 text-[#475569] dark:text-slate-300">
                Pass the comprehensive Final Certification Exam (15 MCQs + C++20 coding scenario, score ≥ 80%) to earn your official certificate.
              </p>
            </div>
          )}

          {/* Tier Adaptation Banner */}
          {gradedResult.progression?.adaptation_reason && (
            <div className="rounded-md border border-[#2563EB]/30 bg-[#EFF6FF]/60 p-4 text-xs font-semibold text-[#2563EB] dark:border-blue-900/50 dark:bg-blue-950/30 dark:text-blue-300">
              {gradedResult.progression.adaptation_reason}
            </div>
          )}

          {/* Part B Execution Verification & Verified Reference Solution */}
          {gradedResult.part_b_result && (
            <div className="space-y-4 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-5 dark:border-slate-800 dark:bg-slate-950">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                  Part B Verification: {gradedResult.part_b_result.title}
                </h3>
                <span
                  className={`rounded px-2.5 py-0.5 text-[11px] font-bold ${
                    gradedResult.part_b_result.passed
                      ? "bg-emerald-50 text-[#16A34A] dark:bg-emerald-950/50 dark:text-emerald-400"
                      : "bg-red-50 text-[#DC2626] dark:bg-red-950/50 dark:text-red-400"
                  }`}
                >
                  {gradedResult.part_b_result.passed
                    ? "Verified Passed"
                    : "Verification Failed"}
                </span>
              </div>

              {gradedResult.part_b_result.execution && (
                <div className="space-y-3">
                  {!gradedResult.part_b_result.execution.compiled ? (
                    <div className="space-y-3 rounded-md border border-red-200 bg-red-50/70 p-4 text-xs dark:border-red-900/50 dark:bg-red-950/30">
                      <div className="flex items-center justify-between">
                        <p className="font-bold text-[#DC2626] dark:text-red-400">
                          C++20 Compilation Issues Found:
                        </p>
                        {gradedResult.part_b_result.execution.stderr && (
                          <button
                            type="button"
                            onClick={() => setShowRawCompilerLog((v) => !v)}
                            className="text-[11px] font-semibold text-[#475569] underline hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
                          >
                            {showRawCompilerLog
                              ? "Hide Raw Compiler Log"
                              : "View Raw Compiler Log"}
                          </button>
                        )}
                      </div>

                      {gradedResult.part_b_result.execution.diagnostic_errors?.length >
                      0 ? (
                        <div className="space-y-2">
                          {gradedResult.part_b_result.execution.diagnostic_errors.map(
                            (errItem, eIdx) => (
                              <div
                                key={eIdx}
                                className="rounded border border-red-200/80 bg-white p-3 dark:border-red-900/40 dark:bg-slate-900"
                              >
                                <div className="flex items-center gap-2">
                                  {errItem.line && (
                                    <span className="rounded bg-red-100 px-2 py-0.5 font-mono text-[11px] font-bold text-[#DC2626] dark:bg-red-950 dark:text-red-400">
                                      Line {errItem.line}
                                    </span>
                                  )}
                                  <span className="font-semibold text-[#0F172A] dark:text-slate-100">
                                    {errItem.friendly_message}
                                  </span>
                                </div>
                                {errItem.code_line && (
                                  <pre className="mt-2 overflow-x-auto rounded bg-slate-950 px-3 py-1.5 font-mono text-[11px] text-amber-300">
                                    <code>{errItem.code_line}</code>
                                  </pre>
                                )}
                              </div>
                            )
                          )}
                        </div>
                      ) : (
                        <p className="text-[#0F172A] dark:text-slate-200">
                          Your C++20 code could not be compiled. Compare your code with the verified solution below.
                        </p>
                      )}

                      {showRawCompilerLog &&
                        gradedResult.part_b_result.execution.stderr && (
                          <pre className="overflow-x-auto whitespace-pre-wrap rounded border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] text-slate-300">
                            {gradedResult.part_b_result.execution.stderr}
                          </pre>
                        )}
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="rounded-md border border-[#E2E8F0] bg-white p-3.5 text-xs dark:border-slate-800 dark:bg-slate-900">
                        <p className="font-semibold text-[#64748B] dark:text-slate-400">
                          Your Program Output (stdout):
                        </p>
                        <pre className="mt-1.5 overflow-x-auto font-mono text-[#0F172A] dark:text-slate-200">
                          {gradedResult.part_b_result.execution.stdout || "(empty output)"}
                        </pre>
                      </div>

                      <div className="rounded-md border border-[#E2E8F0] bg-white p-3.5 text-xs dark:border-slate-800 dark:bg-slate-900">
                        <p className="font-semibold text-[#64748B] dark:text-slate-400">
                          Expected Output (stdout):
                        </p>
                        <pre className="mt-1.5 overflow-x-auto font-mono text-[#16A34A] dark:text-emerald-400">
                          {gradedResult.part_b_result.execution.expected_stdout ||
                            gradedResult.part_b_result.expected_answer}
                        </pre>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {!gradedResult.part_b_result.execution && (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="rounded-md border border-[#E2E8F0] bg-white p-3.5 text-xs dark:border-slate-800 dark:bg-slate-900">
                    <p className="font-semibold text-[#64748B] dark:text-slate-400">
                      Your Submitted Answer:
                    </p>
                    <pre className="mt-1.5 overflow-x-auto font-mono text-[#0F172A] dark:text-slate-200">
                      {gradedResult.part_b_result.user_response || "(blank)"}
                    </pre>
                  </div>
                  <div className="rounded-md border border-[#E2E8F0] bg-white p-3.5 text-xs dark:border-slate-800 dark:bg-slate-900">
                    <p className="font-semibold text-[#64748B] dark:text-slate-400">
                      Expected Verified Answer:
                    </p>
                    <pre className="mt-1.5 overflow-x-auto font-mono text-[#16A34A] dark:text-emerald-400">
                      {gradedResult.part_b_result.expected_answer}
                    </pre>
                  </div>
                </div>
              )}

              <div className="rounded-md border border-[#E2E8F0] bg-white p-3.5 text-xs leading-relaxed text-[#0F172A] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200">
                <span className="font-bold text-[#2563EB] dark:text-blue-400">
                  Explanation:{" "}
                </span>
                {gradedResult.part_b_result.feedback ||
                  gradedResult.part_b_result.explanation}
              </div>

              {gradedResult.part_b_result.reference_solution_cpp && (
                <div>
                  <p className="mb-1.5 text-[11px] font-bold uppercase tracking-wider text-[#16A34A] dark:text-emerald-400">
                    Verified C++20 Reference Solution
                  </p>
                  <pre className="overflow-x-auto rounded-md border border-slate-800 bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-100">
                    <code>{gradedResult.part_b_result.reference_solution_cpp}</code>
                  </pre>
                </div>
              )}
            </div>
          )}

          {/* MCQ Question-by-Question Review */}
          <div className="space-y-3">
            <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
              Part A Question Breakdown
            </h3>
            {gradedResult.mcq_results?.map((item, idx) => (
              <div
                key={item.id}
                className={`rounded-md border p-4 text-xs ${
                  item.is_correct
                    ? "border-emerald-200 bg-emerald-50/40 dark:border-emerald-900/50 dark:bg-emerald-950/20"
                    : "border-red-200 bg-red-50/40 dark:border-red-900/50 dark:bg-red-950/20"
                }`}
              >
                <p className="font-semibold text-[#0F172A] dark:text-white">
                  Q{idx + 1}. {item.question}
                </p>
                <p className="mt-1.5 text-[#475569] dark:text-slate-300">
                  Your Answer:{" "}
                  <strong>
                    {item.selected_index >= 0
                      ? item.options[item.selected_index]
                      : "Not answered"}
                  </strong>{" "}
                  • Correct Answer:{" "}
                  <strong className="text-[#16A34A] dark:text-emerald-400">
                    {item.options[item.correct_index]}
                  </strong>
                </p>
                {item.explanation && (
                  <p className="mt-1.5 text-[#64748B] dark:text-slate-400">
                    {item.explanation}
                  </p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Assessment Launcher Card */}
      {!activeTest && (
        <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex flex-wrap gap-2 border-b border-[#E2E8F0] pb-4 dark:border-slate-800">
            <button
              type="button"
              onClick={() => setMode("guided")}
              className={`rounded-md px-4 py-2 text-xs font-semibold transition-colors ${
                mode === "guided"
                  ? "bg-[#2563EB] text-white"
                  : "bg-[#F8FAFC] text-[#475569] hover:text-[#0F172A] dark:bg-slate-950 dark:text-slate-400 dark:hover:text-white"
              }`}
            >
              Guided Course Assessment
            </button>
            <button
              type="button"
              onClick={() => setMode("open")}
              className={`rounded-md px-4 py-2 text-xs font-semibold transition-colors ${
                mode === "open"
                  ? "bg-[#2563EB] text-white"
                  : "bg-[#F8FAFC] text-[#475569] hover:text-[#0F172A] dark:bg-slate-950 dark:text-slate-400 dark:hover:text-white"
              }`}
            >
              Open Practice Assessment
            </button>
          </div>

          {mode === "guided" ? (
            <div className="mt-5 space-y-5">
              {finalExam.eligible && (
                <div className="rounded-md border border-[#2563EB]/40 bg-[#EFF6FF]/60 p-5 dark:border-blue-800 dark:bg-blue-950/30">
                  <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                    <div>
                      <span className="rounded bg-[#2563EB] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
                        Complete Syllabus Capstone
                      </span>
                      <h2 className="mt-2 text-base font-bold text-[#0F172A] dark:text-white">
                        Final C++ Certification Exam (All 17 Chapters Completed)
                      </h2>
                      <p className="mt-1 text-xs text-[#475569] dark:text-slate-300">
                        {finalExam.passed
                          ? `✓ Passed (${finalExam.certified_tier} Tier) • Credential ID: ${finalExam.certificate_id}`
                          : "Comprehensive Final Exam (15 MCQs + C++20 Coding Scenario). Score ≥ 80% to earn your official certificate."}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {/* Rule 10B: Once passed, lock retake and show Open Certificate */}
                      {!finalExam.passed ? (
                        <button
                          type="button"
                          disabled={startingTest}
                          onClick={handleStartFinalExam}
                          className="rounded-md bg-[#2563EB] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8] disabled:opacity-50"
                        >
                          {startingTest
                            ? "Preparing Final Exam..."
                            : "Start Final Certification Exam"}
                        </button>
                      ) : (
                        onNavigate && (
                          <button
                            type="button"
                            onClick={() => onNavigate("certificate")}
                            className="rounded-md bg-[#16A34A] px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-700"
                          >
                            Open Official Certificate &rarr;
                          </button>
                        )
                      )}
                    </div>
                  </div>
                </div>
              )}

              {readyGuidedChapters.length === 0 ? (
                <div className="rounded-md border border-amber-200 bg-amber-50/70 p-5 dark:border-amber-900/50 dark:bg-amber-950/30">
                  <h2 className="text-sm font-bold text-[#0F172A] dark:text-white">
                    {overview?.guided_state === "study_in_progress"
                      ? "Complete Your Current Chapter's Guided Study First"
                      : "No Course Chapters Unlocked Yet"}
                  </h2>
                  <p className="mt-1.5 text-xs leading-relaxed text-[#475569] dark:text-slate-300">
                    {overview?.guided_state === "study_in_progress"
                      ? "Guided Course Assessments unlock automatically once you complete the chapter's Guided Study lessons. You can also switch to Open Practice Assessment anytime."
                      : "Unlock Chapter 1 in the Curriculum Roadmap to start your guided course track, or switch to Open Practice Assessment to test yourself on any topic right now."}
                  </p>
                  <div className="mt-4 flex flex-wrap gap-2.5">
                    {onNavigate && (
                      <button
                        type="button"
                        onClick={() =>
                          onNavigate(
                            overview?.guided_state === "study_in_progress"
                              ? "study"
                              : "curriculum"
                          )
                        }
                        className="rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
                      >
                        {overview?.guided_state === "study_in_progress"
                          ? "Continue Guided Study →"
                          : "Open Curriculum Roadmap →"}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setMode("open")}
                      className="rounded-md border border-[#E2E8F0] bg-white px-4 py-2 text-xs font-semibold text-[#0F172A] hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                    >
                      Try Open Practice Assessment
                    </button>
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <div>
                    <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                      Select Study-Completed Chapter
                    </label>
                    <select
                      value={selectedGuidedChapter}
                      onChange={(e) => setSelectedGuidedChapter(Number(e.target.value))}
                      className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5 text-xs font-medium text-[#0F172A] dark:border-slate-700 dark:bg-slate-950 dark:text-white"
                    >
                      {readyGuidedChapters.map((ch) => (
                        <option key={ch.chapter_index} value={ch.chapter_index}>
                          Chapter {ch.chapter_index}: {ch.title}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <button
                      type="button"
                      disabled={startingTest}
                      onClick={handleStartTest}
                      className="rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8] disabled:opacity-50"
                    >
                      {startingTest
                        ? "Generating Chapter Assessment..."
                        : "Start Guided Chapter Assessment"}
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                  Select Topic Scope (No Enrollment Required)
                </label>
                <select
                  value={selectedOpenChapter}
                  onChange={(e) => setSelectedOpenChapter(Number(e.target.value))}
                  className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5 text-xs font-medium text-[#0F172A] dark:border-slate-700 dark:bg-slate-950 dark:text-white"
                >
                  <option value={0}>
                    All Chapters (Comprehensive C++ Mix)
                  </option>
                  {(overview?.all_chapters || []).map((ch) => (
                    <option key={ch.chapter_index} value={ch.chapter_index}>
                      Chapter {ch.chapter_index}: {ch.title} ({ch.track})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                  MCQs Count (5–10)
                </label>
                <select
                  value={questionCount}
                  onChange={(e) => setQuestionCount(Number(e.target.value))}
                  className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5 text-xs font-medium text-[#0F172A] dark:border-slate-700 dark:bg-slate-950 dark:text-white"
                >
                  {[5, 6, 7, 8, 9, 10].map((num) => (
                    <option key={num} value={num}>
                      {num} MCQs + 1 Practical Task
                    </option>
                  ))}
                </select>
              </div>

              <div className="sm:col-span-3">
                <button
                  type="button"
                  disabled={startingTest}
                  onClick={handleStartTest}
                  className="rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8] disabled:opacity-50"
                >
                  {startingTest
                    ? "Generating Open Practice Assessment..."
                    : "Start Open Practice Assessment"}
                </button>
              </div>
            </div>
          )}
        </section>
      )}

      {/* Active Assessment Runner */}
      {activeTest && (
        <section className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#2563EB]/40 bg-[#EFF6FF] px-5 py-3.5 dark:border-blue-800 dark:bg-blue-950/30">
            <div>
              <h2 className="text-sm font-bold text-[#0F172A] dark:text-white">
                {activeTest.chapter_title}
              </h2>
              <p className="text-[11px] text-[#475569] dark:text-slate-300">
                Calibrated for{" "}
                <strong className="capitalize">{activeTest.adapted_level}</strong> Tier •{" "}
                {mcqCount > 0
                  ? activeTest.part_b
                    ? `${mcqCount} MCQs (70%) + 1 Practical Task (30%)`
                    : `${mcqCount} MCQs (100%)`
                  : "1 Practical Task (100%)"}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveTest(null)}
              className="rounded border border-[#CBD5E1] bg-white px-3 py-1.5 text-xs font-medium text-[#475569] hover:text-[#0F172A] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
            >
              Cancel Test
            </button>
          </div>

          {mcqCount > 0 && (
            <div className="space-y-4">
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#0F172A] dark:text-white">
                {activeTest.part_b
                  ? `Part A: Conceptual & Code-Trace MCQs (${mcqCount} Questions)`
                  : `Chapter Assessment MCQs (${mcqCount} Questions)`}
              </h3>

              {activeTest.mcqs?.map((m, idx) => (
                <div
                  key={m.id}
                  className="rounded-md border border-[#E2E8F0] bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
                >
                  <p className="text-sm font-semibold text-[#0F172A] dark:text-white">
                    {idx + 1}. {m.question}
                  </p>

                  {m.code_snippet && (
                    <pre className="mt-3 overflow-x-auto rounded-md border border-slate-800 bg-slate-950 p-3.5 font-mono text-xs leading-relaxed text-slate-100">
                      <code>{m.code_snippet}</code>
                    </pre>
                  )}

                  <div className="mt-3.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {m.options.map((opt, oIdx) => {
                      const checked = mcqAnswers[m.id] === oIdx;
                      return (
                        <button
                          key={oIdx}
                          type="button"
                          onClick={() => handleSelectMcq(m.id, oIdx)}
                          className={`flex items-start gap-2.5 rounded-md border p-3 text-left text-xs transition-colors ${
                            checked
                              ? "border-[#2563EB] bg-[#EFF6FF] font-semibold text-[#2563EB] dark:border-blue-500 dark:bg-blue-950/40 dark:text-blue-300"
                              : "border-[#E2E8F0] bg-[#F8FAFC] text-[#0F172A] hover:border-[#CBD5E1] dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200"
                          }`}
                        >
                          <span className="font-mono font-bold">
                            {String.fromCharCode(65 + oIdx)}.
                          </span>
                          <span>{opt}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}

          {activeTest.part_b && (
            <div className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="rounded bg-amber-50 px-2.5 py-0.5 text-[11px] font-bold text-amber-700 dark:bg-amber-950/50 dark:text-amber-300">
                  {PART_B_LABELS[activeTest.part_b.type]?.badge ||
                    "Part B Practical Challenge"}
                </span>
                <span className="text-[11px] font-semibold uppercase text-[#64748B] dark:text-slate-400">
                  {mcqCount > 0 ? "Weight: 30% of Total Score" : "Weight: 100% of Total Score"}
                </span>
              </div>

              <h3 className="mt-2.5 text-base font-bold text-[#0F172A] dark:text-white">
                {activeTest.part_b.title}
              </h3>
              <p className="mt-1.5 text-xs leading-relaxed text-[#0F172A] dark:text-slate-200">
                {activeTest.part_b.prompt}
              </p>
              <p className="mt-1 text-[11px] text-[#64748B] dark:text-slate-400">
                {PART_B_LABELS[activeTest.part_b.type]?.hint}
              </p>

              {activeTest.part_b.code_snippet && (
                <pre className="mt-4 overflow-x-auto rounded-md border border-slate-800 bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-100">
                  <code>{activeTest.part_b.code_snippet}</code>
                </pre>
              )}

              {(activeTest.part_b.type === "scenario" ||
                activeTest.part_b.type === "error_finding") && (
                <div className="mt-4 space-y-3">
                  {activeTest.part_b.sample_stdin && (
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs dark:border-slate-800 dark:bg-slate-950">
                        <span className="font-semibold text-[#64748B] dark:text-slate-400">
                          Sample Input (stdin):
                        </span>
                        <pre className="mt-1 font-mono text-[#0F172A] dark:text-slate-200">
                          {activeTest.part_b.sample_stdin}
                        </pre>
                      </div>
                      <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs dark:border-slate-800 dark:bg-slate-950">
                        <span className="font-semibold text-[#64748B] dark:text-slate-400">
                          Expected Output (stdout):
                        </span>
                        <pre className="mt-1 font-mono text-[#0F172A] dark:text-slate-200">
                          {activeTest.part_b.expected_stdout}
                        </pre>
                      </div>
                    </div>
                  )}

                  <textarea
                    rows={12}
                    value={partBResponse}
                    onChange={(e) => setPartBResponse(e.target.value)}
                    spellCheck={false}
                    className="w-full rounded-md border border-slate-700 bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-100 focus:border-[#2563EB] focus:outline-none"
                    placeholder="Write or fix your C++20 code here..."
                  />
                </div>
              )}

              {(activeTest.part_b.type === "predict_output" ||
                activeTest.part_b.type === "fill_in_the_blanks") && (
                <div className="mt-4">
                  <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
                    {activeTest.part_b.type === "predict_output"
                      ? "Your Predicted Console Output"
                      : "Your Answer for the Blank (____)"}
                  </label>
                  <textarea
                    rows={3}
                    value={partBResponse}
                    onChange={(e) => setPartBResponse(e.target.value)}
                    spellCheck={false}
                    className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 font-mono text-xs text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-white"
                    placeholder={
                      activeTest.part_b.type === "predict_output"
                        ? "Type the exact console output..."
                        : "Type the missing C++ keyword/expression..."
                    }
                  />
                </div>
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#E2E8F0] bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <span className="text-xs text-[#475569] dark:text-slate-400">
              {canSubmit
                ? "All sections attempted — ready to verify and grade!"
                : !allMcqsAnswered
                  ? "Answer all MCQs in Part A to continue."
                  : "Complete the Part B task above to unlock submission."}
            </span>
            <button
              type="button"
              disabled={!canSubmit}
              onClick={handleSubmitTest}
              className="rounded-md bg-[#16A34A] px-6 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting
                ? "Verifying & Grading..."
                : "Submit Assessment for Grading"}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}