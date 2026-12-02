import React from "react";

export function formatLessonTitle(rawTitle) {
  if (!rawTitle) return "C++ Curriculum Lesson";
  return rawTitle
    .replace(/^\d+(\.\d+|x)?\s*[—–-]\s*/i, "")
    .replace(/\s*[–—-]\s*Learn C\+\+\s*$/i, "")
    .trim();
}

export default function RagCitationsPanel({ result }) {
  if (!result) return null;

  // Out-of-Scope / Guardrail Notice
  if (!result.in_scope) {
    return (
      <div className="rounded-md border border-amber-300 bg-amber-50/80 p-5 dark:border-amber-900/60 dark:bg-amber-950/30">
        <div className="flex items-center gap-2">
          <span className="rounded bg-amber-600 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
            Out of Syllabus Scope
          </span>
        </div>
        <p className="mt-2.5 text-sm leading-relaxed text-[#0F172A] dark:text-slate-200">
          {result.message}
        </p>
      </div>
    );
  }

  // Clean Source Links Footer (placed inside the main answer card)
  if (!result.citations || result.citations.length === 0) return null;

  return (
    <div className="mt-6 border-t border-[#E2E8F0] pt-4 dark:border-slate-800">
      <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B] dark:text-slate-400">
        Official Lesson Reference
      </p>
      <div className="mt-2.5 flex flex-wrap gap-2">
        {result.citations.map((cite, idx) => (
          <a
            key={`${cite.source_url}-${idx}`}
            href={cite.source_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5 text-xs font-medium text-[#0F172A] transition-colors hover:border-[#2563EB] hover:text-[#2563EB] dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200 dark:hover:border-blue-500 dark:hover:text-blue-400"
          >
            <span>{formatLessonTitle(cite.title)}</span>
            <span className="text-[#2563EB] dark:text-blue-400">&rarr;</span>
          </a>
        ))}
      </div>
    </div>
  );
}