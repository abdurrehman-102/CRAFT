import React from "react";

export default function WelcomeModal({ isOpen, user, onProceedToLogin }) {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 px-4">
      <div className="w-full max-w-md rounded-md border border-[#E2E8F0] bg-white p-6 text-center dark:border-slate-700 dark:bg-slate-900">
        {/* Success Icon */}
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-md border border-green-200 bg-green-50 text-[#16A34A] dark:border-green-900/50 dark:bg-green-950/40 dark:text-green-400">
          <svg className="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2.2">
            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
          </svg>
        </div>

        <h2 className="mt-4 text-xl font-bold text-[#0F172A] dark:text-white">
          Account Created Successfully
        </h2>

        <p className="mt-2 text-sm leading-relaxed text-[#475569] dark:text-slate-300">
          Welcome, <span className="font-semibold text-[#0F172A] dark:text-white">{user?.full_name}</span>. Your student profile has been registered in CRAFT. Please log in with your credentials to access your workspace.
        </p>

        <div className="mt-4 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 text-xs text-[#475569] dark:border-slate-800 dark:bg-slate-800/60 dark:text-slate-300">
          Registered Email: <span className="font-semibold text-[#0F172A] dark:text-white">{user?.email}</span>
        </div>

        <button
          type="button"
          onClick={onProceedToLogin}
          className="mt-6 w-full rounded-md bg-[#2563EB] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#1D4ED8]"
        >
          Continue to Log In
        </button>
      </div>
    </div>
  );
}