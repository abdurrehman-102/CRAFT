import React, { useState, useEffect, useMemo } from "react";
import { retrieveGroundedContext } from "../api/ragApi";
import { fetchCurriculumRoadmap } from "../api/curriculumApi";
import RagCitationsPanel, { formatLessonTitle } from "./RagCitationsPanel";

const CHAPTER_SUGGESTED_QUESTIONS = {
  1: [
    "What is the difference between variable initialization and assignment in C++?",
    "Why should uninitialized variables be avoided in C++?",
    "How does static_cast convert between fundamental data types?",
  ],
  2: [
    "What is the difference between if-else chains and switch statements?",
    "Why is the break statement important inside a switch block?",
    "What is variable scoping inside switch case labels?",
  ],
  3: [
    "When should I use a while loop versus a for loop in C++?",
    "How does a do-while loop differ from a standard while loop?",
    "What is the difference between break and continue inside loops?",
  ],
  4: [
    "What is the difference between function parameters and arguments?",
    "Why do we use forward declarations and header files in C++?",
    "How does function overloading resolve matching function calls?",
  ],
  5: [
    "What is the difference between std::array and C-style arrays?",
    "Why do C-style arrays decay into pointers when passed to functions?",
    "How do multidimensional arrays store elements in memory?",
  ],
  6: [
    "What is the difference between std::string and std::string_view?",
    "Why are C-style null-terminated strings prone to buffer issues?",
    "When should I pass std::string_view instead of const std::string&?",
  ],
  7: [
    "What is the difference between a pointer and an lvalue reference?",
    "Why should nullptr be used instead of NULL or 0 in modern C++?",
    "When should I pass arguments by const reference versus by address?",
  ],
  8: [
    "How do new and delete manage dynamic memory on the heap?",
    "What causes memory leaks and dangling pointers in C++?",
    "How do you dynamically allocate and deallocate an array in C++?",
  ],
  9: [
    "How do structs group related member variables in C++?",
    "What is the difference between unscoped enums and enum classes?",
    "How do you access struct members through a pointer versus a reference?",
  ],
  10: [
    "What is the difference between public and private access specifiers?",
    "Why are member initializer lists preferred in C++ constructors?",
    "How does the hidden this pointer work inside member functions?",
  ],
  11: [
    "How does public inheritance differ from protected and private inheritance?",
    "In what order are base and derived class constructors executed?",
    "How do derived classes override inherited base class functions?",
  ],
  12: [
    "How do virtual functions enable runtime polymorphism in C++?",
    "What is the purpose of the virtual table (vtable) and virtual destructors?",
    "What are pure virtual functions and abstract base classes?",
  ],
  13: [
    "How do function templates work with multiple template type parameters?",
    "What is the difference between a class template and template specialization?",
    "How does Class Template Argument Deduction (CTAD) work in C++?",
  ],
  14: [
    "How does std::vector manage dynamic resizing and capacity?",
    "What is the role of iterators in traversing STL containers?",
    "How do you pass and return std::vector efficiently in C++?",
  ],
  15: [
    "How do try, throw, and catch blocks handle runtime exceptions?",
    "What happens during stack unwinding when an exception is thrown?",
    "What does the noexcept specifier guarantee in C++?",
  ],
  16: [
    "What is the difference between ifstream, ofstream, and fstream?",
    "How do you validate input stream states in C++?",
    "How does random file I/O seek to specific positions in a file?",
  ],
  17: [
    "What is the difference between syntax errors and semantic errors?",
    "How do assert and static_assert help catch bugs early?",
    "How do you handle invalid std::cin user input safely?",
  ],
};

export default function RagGuardrailTester({
  token,
  initialQuery = "",
  onClearInitialQuery,
}) {
  const [allChapters, setAllChapters] = useState([]);
  const [unlockedChapters, setUnlockedChapters] = useState([]);
  const [loadingChapters, setLoadingChapters] = useState(true);
  const [query, setQuery] = useState(initialQuery || "");
  const [chapterIndex, setChapterIndex] = useState("");
  const [loading, setLoading] = useState(false);
  const [retrievalResult, setRetrievalResult] = useState(null);
  const [retrieveError, setRetrieveError] = useState("");

  useEffect(() => {
    document.title = "Ask CRAFT - CRAFT";
  }, []);

  useEffect(() => {
    let mounted = true;
    async function loadChapterScope() {
      setLoadingChapters(true);
      try {
        const roadmap = await fetchCurriculumRoadmap(token);
        if (!mounted) return;
        const chapters = roadmap.chapters || [];
        const unlocked = chapters.filter(
          (ch) => ch.status === "active" || ch.status === "completed"
        );
        setAllChapters(chapters);
        setUnlockedChapters(unlocked);

        if (unlocked.length === 1) {
          setChapterIndex(String(unlocked[0].chapter_index));
        } else {
          setChapterIndex("");
        }
      } catch (err) {
        if (mounted) setRetrieveError(err.message);
      } finally {
        if (mounted) setLoadingChapters(false);
      }
    }
    if (token) loadChapterScope();
    return () => {
      mounted = false;
    };
  }, [token]);

  const executeRetrieval = async (searchQuery, selectedChapter = chapterIndex) => {
    const trimmed = (searchQuery || "").trim();
    if (!trimmed) {
      setRetrievalResult(null);
      setRetrieveError("");
      return;
    }

    setLoading(true);
    setRetrieveError("");
    try {
      const data = await retrieveGroundedContext(token, {
        query: trimmed,
        chapter_index: selectedChapter === "" ? null : Number(selectedChapter),
        top_k: 4,
      });
      setRetrievalResult(data);
    } catch (err) {
      setRetrieveError(err.message);
      setRetrievalResult(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!loadingChapters && initialQuery && initialQuery.trim()) {
      const defaultScope =
        unlockedChapters.length === 1 ? String(unlockedChapters[0].chapter_index) : "";
      setQuery(initialQuery);
      setChapterIndex(defaultScope);
      executeRetrieval(initialQuery, defaultScope);
      if (onClearInitialQuery) onClearInitialQuery();
    }
  }, [initialQuery, loadingChapters]);

  const handleQueryChange = (e) => {
    const nextValue = e.target.value;
    setQuery(nextValue);

    if (nextValue.trim() === "") {
      setRetrievalResult(null);
      setRetrieveError("");
    }
  };

  const handleChapterChange = (e) => {
    const nextChapter = e.target.value;
    setChapterIndex(nextChapter);

    if (query.trim() !== "" && (retrievalResult || retrieveError)) {
      executeRetrieval(query, nextChapter);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    executeRetrieval(query, chapterIndex);
  };

  const handleSuggestionClick = (questionText) => {
    setQuery(questionText);
    executeRetrieval(questionText, chapterIndex);
  };

  const hasUnlockedAny = unlockedChapters.length > 0;
  const dropdownChapters = hasUnlockedAny ? unlockedChapters : allChapters;

  // Dynamic Suggested Questions matching exact dropdown selection
  const dynamicSuggestions = useMemo(() => {
    if (loadingChapters) return [];

    // Case 1: Specific chapter selected (e.g. Chapter 1 or Chapter 2)
    if (chapterIndex !== "") {
      const idx = Number(chapterIndex);
      return CHAPTER_SUGGESTED_QUESTIONS[idx] || [];
    }

    // Case 2: "All Unlocked Chapters (Ch 1–N)" selected
    if (hasUnlockedAny) {
      const pool = [];
      for (const ch of unlockedChapters) {
        const list = CHAPTER_SUGGESTED_QUESTIONS[ch.chapter_index] || [];
        if (list.length > 0) {
          pool.push(list[0]);
        }
      }
      return pool.slice(0, 4);
    }

    // Case 3: "All 17 Chapters" selected (when 0 chapters are unlocked)
    return [
      CHAPTER_SUGGESTED_QUESTIONS[1][0],
      CHAPTER_SUGGESTED_QUESTIONS[4][1],
      CHAPTER_SUGGESTED_QUESTIONS[7][0],
      CHAPTER_SUGGESTED_QUESTIONS[12][0],
    ];
  }, [loadingChapters, chapterIndex, hasUnlockedAny, unlockedChapters]);

  const synthesizedExplanation = useMemo(() => {
    if (!retrievalResult?.in_scope || !retrievalResult.chunks?.length) {
      return null;
    }

    const primaryChunk = retrievalResult.chunks[0];
    const cleanTitle = formatLessonTitle(primaryChunk.title);
    const trackName =
      primaryChunk.module === "OOP"
        ? "Object-Oriented Programming"
        : "Programming Fundamentals";

    const seenTexts = new Set();
    const orderedChunks = [...retrievalResult.chunks]
      .slice(0, 3)
      .sort((a, b) => (a.chunk_index || 0) - (b.chunk_index || 0));

    const paragraphs = [];
    for (const item of orderedChunks) {
      const text = (item.content || "").trim();
      if (text && !seenTexts.has(text)) {
        seenTexts.add(text);
        paragraphs.push(text);
      }
    }

    return {
      title: cleanTitle,
      trackName,
      paragraphs,
    };
  }, [retrievalResult]);

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      {/* Clean Page Header */}
      <div className="border-b border-[#E2E8F0] pb-5 dark:border-slate-800">
        <h1 className="text-2xl font-bold tracking-tight text-[#0F172A] dark:text-white">
          Ask CRAFT
        </h1>
        <p className="mt-1 text-xs text-[#475569] dark:text-slate-400">
          Ask any programming question and get verified, syllabus-grounded explanations.
        </p>
      </div>

      {/* Clean Search & Scope Card */}
      <section className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="lg:col-span-8">
              <label
                htmlFor="rag-query-input"
                className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200"
              >
                Concept Query
              </label>
              <input
                id="rag-query-input"
                type="text"
                required
                maxLength={1000}
                value={query}
                onChange={handleQueryChange}
                className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 text-sm text-[#0F172A] focus:border-[#2563EB] focus:bg-white dark:focus:bg-slate-950 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-white dark:focus:border-blue-500 dark:focus:bg-slate-950"
              />
            </div>

            <div className="lg:col-span-4">
              <label
                htmlFor="rag-chapter-select"
                className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200"
              >
                {hasUnlockedAny ? "Unlocked Chapter Scope" : "Chapter Scope"}
              </label>
              <select
                id="rag-chapter-select"
                value={chapterIndex}
                onChange={handleChapterChange}
                disabled={loadingChapters}
                className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5 text-xs font-medium text-[#0F172A] focus:border-[#2563EB] focus:bg-white dark:focus:bg-slate-950 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-white dark:focus:border-blue-500 dark:focus:bg-slate-950"
              >
                {!hasUnlockedAny && (
                  <option value="">All 17 Chapters</option>
                )}
                {hasUnlockedAny && unlockedChapters.length > 1 && (
                  <option value="">
                    All Unlocked Chapters (Ch 1–{unlockedChapters.length})
                  </option>
                )}
                {dropdownChapters.map((ch) => (
                  <option key={ch.chapter_index} value={String(ch.chapter_index)}>
                    Chapter {ch.chapter_index}: {ch.chapter_key}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex justify-end pt-1">
            <button
              type="submit"
              disabled={loading || loadingChapters || query.trim() === ""}
              className="rounded-md bg-[#2563EB] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loading ? "Finding Answer..." : "Ask CRAFT"}
            </button>
          </div>
        </form>

        {/* Scope-Matched Suggested Questions */}
        {!retrievalResult && !loading && dynamicSuggestions.length > 0 && (
          <div className="mt-6 border-t border-[#E2E8F0] pt-4 dark:border-slate-800">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
              Suggested Questions
            </p>
            <div className="mt-2.5 flex flex-col gap-2">
              {dynamicSuggestions.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => handleSuggestionClick(q)}
                  className="w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 text-left text-xs font-medium text-[#0F172A] transition-colors hover:border-[#2563EB] hover:bg-white dark:hover:bg-slate-900 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200 dark:hover:border-blue-500 dark:hover:bg-slate-900"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      {retrieveError && (
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
          {retrieveError}
        </div>
      )}

      {/* Out-of-Scope Guardrail Banner */}
      {retrievalResult && !retrievalResult.in_scope && (
        <RagCitationsPanel result={retrievalResult} />
      )}

      {/* Clean Syllabus-Grounded Explanation Card */}
      {retrievalResult?.in_scope && synthesizedExplanation && (
        <section className="rounded-md border border-[#E2E8F0] bg-white p-6 sm:p-7 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-4 dark:border-slate-800">
            <div>
              <span className="rounded bg-[#EFF6FF] px-2.5 py-0.5 text-[11px] font-semibold text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                {retrievalResult.chapter_scope
                  ? `Chapter ${retrievalResult.chapter_scope.chapter_index}: ${retrievalResult.chapter_scope.chapter_title}`
                  : synthesizedExplanation.trackName}
              </span>
              <h2 className="mt-2 text-lg font-bold text-[#0F172A] dark:text-white">
                {synthesizedExplanation.title}
              </h2>
            </div>
          </div>

          <div className="mt-5 space-y-4 text-sm leading-relaxed text-[#0F172A] dark:text-slate-200">
            {synthesizedExplanation.paragraphs.map((para, idx) => (
              <p key={idx} className="whitespace-pre-line">
                {para}
              </p>
            ))}
          </div>

          <RagCitationsPanel result={retrievalResult} />
        </section>
      )}
    </div>
  );
}