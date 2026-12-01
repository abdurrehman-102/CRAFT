import React from "react";

export default function Footer({ onNavigate }) {
  const currentYear = new Date().getFullYear();

  return (
    <footer className="mt-auto w-full border-t border-[#E2E8F0] bg-white dark:border-slate-800 dark:bg-slate-900">
      <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-4 py-6 text-xs text-[#475569] sm:flex-row sm:px-6 lg:px-8 dark:text-slate-400">
        {/* Clickable Logo & Dynamic Copyright */}
        <div className="flex flex-wrap items-center justify-center gap-3 sm:justify-start">
          <button
            type="button"
            onClick={() => onNavigate("dashboard")}
            className="flex items-center gap-2 font-bold text-[#0F172A] hover:text-[#2563EB] dark:text-white dark:hover:text-blue-400"
          >
            <span className="flex h-6 w-6 items-center justify-center rounded bg-[#2563EB] font-mono text-[10px] font-bold text-white">
              C++
            </span>
            <span>CRAFT</span>
          </button>
          <span>|</span>
          <span>&copy; {currentYear} CRAFT Academic Platform. All rights reserved.</span>
        </div>

        {/* Contact & Legal Links */}
        <div className="flex flex-wrap items-center justify-center gap-4">
          <a
            href="mailto:support@craft-tutor.edu.pk"
            className="hover:text-[#2563EB] dark:hover:text-blue-400"
          >
            support@craft-tutor.edu.pk
          </a>
          <a
            href="tel:+923000000000"
            className="hover:text-[#2563EB] dark:hover:text-blue-400"
          >
            +92 300 0000000
          </a>
          <button
            type="button"
            onClick={() => onNavigate("privacy")}
            className="hover:text-[#2563EB] dark:hover:text-blue-400"
          >
            Privacy Policy
          </button>
          <button
            type="button"
            onClick={() => onNavigate("terms")}
            className="hover:text-[#2563EB] dark:hover:text-blue-400"
          >
            Terms and Conditions
          </button>
        </div>
      </div>
    </footer>
  );
}