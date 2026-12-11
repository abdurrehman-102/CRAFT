import React, { useEffect, useMemo, useState } from "react";
import { fetchUserCertificate } from "../api/assessmentApi";

const SIGNATORY_AUTOGRAPH = "Abdur-Rehman";
const SIGNATORY_TITLE = "Creator & Lead Architect, CRAFT";

function formatDiplomaDate(isoStr) {
  const dateObj = isoStr ? new Date(isoStr) : new Date();
  if (Number.isNaN(dateObj.getTime())) return isoStr || "";
  return dateObj.toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function AutographSignature({ autograph, title }) {
  return (
    <div className="flex flex-col items-center sm:items-end">
      {/* Real signature-based typeface with tight tracking */}
      <div className="flex flex-col items-center px-2">
        <span
          style={{
            fontFamily: "'Herr Von Muellerhoff', cursive",
            letterSpacing: "-1.2px",
            transform: "rotate(-3deg)",
          }}
          className="inline-block select-none text-[44px] leading-none text-[#1E3A5F] sm:text-[52px]"
        >
          {autograph}
        </span>
        <svg
          viewBox="0 0 190 18"
          className="-mt-1.5 h-3.5 w-40"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M8 12 C 52 3, 108 16, 162 6 C 172 4, 180 8, 184 7"
            stroke="#1E3A5F"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
          <path
            d="M36 15 C 78 11, 122 14, 160 12"
            stroke="#B48A3E"
            strokeWidth="0.9"
            strokeLinecap="round"
            opacity="0.8"
          />
        </svg>
      </div>

      {/* Only Designation Printed Below the Line */}
      <div className="mt-1 w-52 border-t border-[#1E3A5F]/75 pt-1.5 text-center sm:text-right">
        <p className="text-[11px] font-semibold tracking-wide text-[#1E3A5F]">
          {title}
        </p>
      </div>
    </div>
  );
}
export default function CertificatePage({ token, onNavigate }) {
  const [certPayload, setCertPayload] = useState(null);
  const [selectedCertId, setSelectedCertId] = useState(null);
  const [copied, setCopied] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    document.title = "Official C++ Certifications - CRAFT";
  }, []);

  useEffect(() => {
    let active = true;
    async function loadCertificates() {
      if (!token) return;
      setLoading(true);
      setError("");
      try {
        const res = await fetchUserCertificate(token);
        if (active) setCertPayload(res);
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    loadCertificates();
    return () => {
      active = false;
    };
  }, [token]);

  // Scalable multi-certificate list so future courses automatically render here
  const certificatesList = useMemo(() => {
    if (!certPayload) return [];
    const rawList =
      Array.isArray(certPayload.certificates) && certPayload.certificates.length > 0
        ? certPayload.certificates
        : [
            {
              course_key: "cpp_core",
              course_title:
                certPayload.course_title ||
                "C++ Programming Fundamentals & Object-Oriented Programming",
              student_name: certPayload.student_name || "CRAFT Learner",
              certified: Boolean(certPayload.certified),
              certificate_id: certPayload.certificate_id || null,
              certified_tier: certPayload.certified_tier || "Beginner",
              certified_at: certPayload.certified_at || null,
              eligible_for_final_exam: Boolean(certPayload.eligible_for_final_exam),
              completed_chapters_count: Number(certPayload.completed_chapters_count || 0),
              total_chapters_count: Number(certPayload.total_chapters_count || 17),
            },
          ];

    return rawList.map((item) => ({
      ...item,
      course_title: (
        item.course_title ||
        "C++ Programming Fundamentals & Object-Oriented Programming"
      ).replace(/C\+\+\s*20/gi, "C++"),
    }));
  }, [certPayload]);

  const earnedCertificates = useMemo(
    () => certificatesList.filter((item) => item.certified),
    [certificatesList]
  );
  useEffect(() => {
    if (earnedCertificates.length > 0 && !selectedCertId) {
      setSelectedCertId(
        earnedCertificates[0].certificate_id || earnedCertificates[0].course_key
      );
    }
  }, [earnedCertificates, selectedCertId]);

  const activeDiploma = useMemo(() => {
    if (earnedCertificates.length === 0) return null;
    return (
      earnedCertificates.find(
        (c) => (c.certificate_id || c.course_key) === selectedCertId
      ) || earnedCertificates[0]
    );
  }, [earnedCertificates, selectedCertId]);

  const handleCopyId = async () => {
    if (!activeDiploma?.certificate_id) return;
    try {
      await navigator.clipboard.writeText(activeDiploma.certificate_id);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Ignore clipboard fallback
    }
  };

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-6xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="rounded-md border border-[#E2E8F0] bg-white p-8 text-center text-xs font-medium text-[#475569] dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
          Loading Academic Credentials...
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      {/* Alex Brush Autographic Font + A4 Landscape Print Styles */}
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Herr+Von+Muellerhoff&display=swap');
        @media print {
          @page {
            size: A4 landscape;
            margin: 0.35in;
          }
          body * {
            visibility: hidden;
          }
          #craft-diploma-sheet,
          #craft-diploma-sheet * {
            visibility: visible;
          }
          #craft-diploma-sheet {
            position: fixed;
            inset: 0;
            width: 100%;
            height: 100%;
            margin: 0;
            box-shadow: none !important;
            -webkit-print-color-adjust: exact;
            print-color-adjust: exact;
          }
        }
      `}</style>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
          {error}
        </div>
      )}

      {/* Portfolio Header & PDF Export Controls */}
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <div>
          <span className="rounded bg-[#EFF6FF] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#2563EB] dark:bg-blue-950/50 dark:text-blue-300">
            Academic Credentials Portfolio
          </span>
          <h1 className="mt-2 text-xl font-bold tracking-tight text-[#0F172A] sm:text-2xl dark:text-white">
            Certificates &amp; Verified Diplomas
          </h1>
          <p className="mt-1 text-xs text-[#475569] dark:text-slate-400">
            Complete all curriculum modules and pass the Final Certification Exam (≥ 80%) to earn your official credential.
          </p>
        </div>

        {activeDiploma && (
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={handleCopyId}
              className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2 text-xs font-semibold text-[#0F172A] hover:border-[#2563EB] dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
            >
              {copied ? "Copied ID!" : "Copy Credential ID"}
            </button>
            <button
              type="button"
              onClick={() => window.print()}
              className="rounded-md bg-[#1E3A5F] px-5 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#162C49]"
            >
              Print / Save as PDF
            </button>
          </div>
        )}
      </section>

      {/* Multi-Certificate Gallery Cards (Scalable for Future Courses) */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {certificatesList.map((cert) => {
          const itemKey = cert.certificate_id || cert.course_key;
          const isSelected =
            activeDiploma &&
            (activeDiploma.certificate_id || activeDiploma.course_key) === itemKey;
          const completed = cert.completed_chapters_count || 0;
          const total = cert.total_chapters_count || 17;
          const pct = Math.min(100, Math.round((completed / total) * 100));

          return (
            <div
              key={itemKey}
              onClick={() => {
                if (cert.certified) setSelectedCertId(itemKey);
              }}
              className={`rounded-md border p-5 transition-all ${
                cert.certified
                  ? isSelected
                    ? "cursor-pointer border-[#B48A3E] bg-[#FDFBF7] ring-2 ring-[#B48A3E]/25 dark:border-amber-600/70 dark:bg-slate-900"
                    : "cursor-pointer border-[#E2E8F0] bg-white hover:border-[#B48A3E]/60 dark:border-slate-800 dark:bg-slate-900"
                  : "border-[#E2E8F0] bg-white dark:border-slate-800 dark:bg-slate-900"
              }`}
            >
              <div>
                <span
                  className={`inline-block rounded px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider ${
                    cert.certified
                      ? "bg-emerald-50 text-[#16A34A] dark:bg-emerald-950/50 dark:text-emerald-400"
                      : cert.eligible_for_final_exam
                        ? "bg-blue-50 text-[#2563EB] dark:bg-blue-950/50 dark:text-blue-300"
                        : "bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300"
                  }`}
                >
                  {cert.certified
                    ? `Certified • ${cert.certified_tier} Tier`
                    : cert.eligible_for_final_exam
                      ? "Final Exam Unlocked"
                      : `In Progress (${completed}/${total} Chapters)`}
                </span>

                <h2 className="mt-2 text-sm font-bold text-[#0F172A] dark:text-white">
                  {cert.course_title}
                </h2>
              </div>

              {cert.certified ? (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0] pt-3 text-[11px] text-[#475569] dark:border-slate-800 dark:text-slate-400">
                  <span>
                    ID:{" "}
                    <strong className="font-mono text-[#0F172A] dark:text-slate-200">
                      {cert.certificate_id}
                    </strong>
                  </span>
                  <span>Issued: {formatDiplomaDate(cert.certified_at)}</span>
                </div>
              ) : (
                <div className="mt-4 space-y-3">
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                    <div
                      className="h-full rounded-full bg-[#2563EB] transition-all duration-300"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[11px] text-[#64748B] dark:text-slate-400">
                      {cert.eligible_for_final_exam
                        ? "All chapters passed. Pass the Final Exam (≥ 80%) to unlock diploma."
                        : `Complete all ${total} chapters and pass the Final Exam to earn diploma.`}
                    </span>
                    {onNavigate && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onNavigate(
                            cert.eligible_for_final_exam ? "assessments" : "curriculum"
                          );
                        }}
                        className="shrink-0 rounded bg-[#2563EB] px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-[#1D4ED8]"
                      >
                        {cert.eligible_for_final_exam ? "Take Final Exam →" : "Continue →"}
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </section>

      {/* Final Locked Template 1: Classic Ivory & Royal Navy Diploma */}
      {activeDiploma && (
        <section
          id="craft-diploma-sheet"
          className="relative overflow-hidden rounded-sm border-[6px] border-double border-[#1E3A5F] bg-[#FDFBF7] px-8 py-9 text-[#0F172A] shadow-md sm:px-14 sm:py-11"
        >
          {/* Ornamental Inner Frames */}
          <div className="pointer-events-none absolute inset-3 border-2 border-[#B48A3E]/75" />
          <div className="pointer-events-none absolute inset-[18px] border border-[#1E3A5F]/20" />

          <div className="relative z-10 mx-auto max-w-4xl">
            {/* Top Header Bar with Credential ID */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#B48A3E]/40 pb-3 text-[11px]">
              <span className="font-bold uppercase tracking-[0.22em] text-[#1E3A5F]">
                CRAFT • Adaptive AI C++ Tutoring System
              </span>
              <span className="rounded border border-[#B48A3E]/50 bg-[#FAF6EE] px-2.5 py-0.5 font-mono text-[11px] font-bold text-[#1E3A5F]">
                Credential ID: {activeDiploma.certificate_id}
              </span>
            </div>

            {/* Center Diploma Body */}
            <div className="py-8 text-center sm:py-10">
              <h2 className="font-serif text-3xl font-bold tracking-wide text-[#1E3A5F] sm:text-5xl">
                Certificate of Completion
              </h2>

              <p className="mt-5 font-serif text-sm italic text-[#475569]">
                This is to formally certify that
              </p>

              <div className="mx-auto mt-3 max-w-xl border-b-2 border-[#B48A3E]/80 pb-2">
                <p className="font-serif text-3xl font-bold tracking-wide text-[#0F172A] sm:text-4xl">
                  {activeDiploma.student_name}
                </p>
              </div>

              <p className="mx-auto mt-5 max-w-2xl font-serif text-xs leading-relaxed text-[#334155] sm:text-sm">
                has successfully completed all{" "}
                <strong>{activeDiploma.total_chapters_count} curriculum modules</strong> and passed the execution-verified capstone evaluation in
              </p>

              <h3 className="mt-3 font-serif text-xl font-bold text-[#1E3A5F] sm:text-2xl">
                {activeDiploma.course_title}
              </h3>
            </div>

            {/* Bottom Row: Compact Metadata Left | Official Seal Center | Autograph Signature Right */}
            <div className="mt-4 flex flex-col items-center justify-between gap-6 border-t border-[#B48A3E]/40 pt-5 sm:flex-row sm:items-end">
              {/* Left Side: Small Proficiency Tier & Short-Month Date */}
              <div className="space-y-1 text-center text-[11px] sm:text-left">
                <p className="text-[#475569]">
                  Proficiency Tier:{" "}
                  <strong className="font-semibold text-[#1E3A5F]">
                    {activeDiploma.certified_tier} Level
                  </strong>
                </p>
                <p className="text-[#475569]">
                  Date of Issue:{" "}
                  <strong className="font-semibold text-[#0F172A]">
                    {formatDiplomaDate(activeDiploma.certified_at)}
                  </strong>
                </p>
              </div>

              {/* Center: Gold & Navy Academic Seal */}
              <div className="flex h-[72px] w-[72px] shrink-0 flex-col items-center justify-center rounded-full border-2 border-[#B48A3E] bg-[#1E3A5F] p-1 text-center text-[#FDFBF7]">
                <div className="flex h-full w-full flex-col items-center justify-center rounded-full border border-dashed border-[#B48A3E]/80">
                  <span className="text-[7px] font-bold uppercase tracking-widest text-[#E6C885]">
                    OFFICIAL
                  </span>
                  <span className="font-serif text-[10px] font-bold">CRAFT</span>
                  <span className="text-[7px] uppercase tracking-wider text-[#E6C885]">
                    VERIFIED
                  </span>
                </div>
              </div>

              {/* Bottom-Right: Autographic Signature + Title Only */}
              <AutographSignature
                autograph={SIGNATORY_AUTOGRAPH}
                title={SIGNATORY_TITLE}
              />
            </div>
          </div>
        </section>
      )}
    </div>
  );
}