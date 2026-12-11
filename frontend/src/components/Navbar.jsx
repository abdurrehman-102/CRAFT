import React, { useState } from "react";

const NAV_ITEMS = [
  { id: "dashboard", label: "Dashboard" },
  { id: "curriculum", label: "Curriculum" },
  { id: "study", label: "Study" },
  { id: "ask", label: "Ask CRAFT" },
  { id: "workspace", label: "Workspace" },
  { id: "assessments", label: "Assessments" },
  { id: "certificate", label: "Certificate" },
];

export default function Navbar({
  user,
  activePage,
  onNavigate,
  themeMode,
  onThemeChange,
  onLogout,
}) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const handleNavClick = (pageId) => {
    onNavigate(pageId);
    setMobileMenuOpen(false);
  };

  return (
    <header className="sticky top-0 z-40 w-full border-b border-[#E2E8F0] bg-white dark:border-slate-800 dark:bg-slate-900">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        {/* Left: Clickable Brand Logo + Desktop Nav Links */}
        <div className="flex items-center gap-8">
          <button
            type="button"
            onClick={() => handleNavClick("dashboard")}
            className="flex items-center gap-2.5 text-left focus:outline-none"
          >
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-[#2563EB] font-mono text-xs font-bold text-white">
              C++
            </div>
            <span className="text-lg font-bold tracking-tight text-[#0F172A] dark:text-white">
              CRAFT
            </span>
          </button>

          {/* Desktop Horizontal Navigation (No Left Sidebar) */}
          <nav className="hidden items-center gap-1 md:flex" aria-label="Main Navigation">
            {NAV_ITEMS.map((item) => {
              const isActive = activePage === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleNavClick(item.id)}
                  className={`rounded-md px-3 py-2 text-xs font-semibold transition-colors ${
                    isActive
                      ? "bg-[#EFF6FF] text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400"
                      : "text-[#475569] hover:bg-slate-50 hover:text-[#0F172A] dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>
        </div>

        {/* Right: 3-Way Theme Toggle, Student Info & Sign Out */}
        <div className="hidden items-center gap-3 md:flex">
          {/* 3-Way Theme Toggle: Light / Dark / System */}
          <div
            className="flex items-center rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-0.5 dark:border-slate-700 dark:bg-slate-950"
            role="group"
            aria-label="Theme preference"
          >
            {["light", "dark", "system"].map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => onThemeChange(mode)}
                className={`rounded px-2 py-1 text-[11px] font-semibold capitalize transition-colors ${
                  themeMode === mode
                    ? "bg-white text-[#2563EB] shadow-xs dark:bg-slate-800 dark:text-blue-400"
                    : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>

          <div className="h-5 w-px bg-[#E2E8F0] dark:bg-slate-800" />

          <div className="text-right">
            <p className="text-xs font-semibold text-[#0F172A] dark:text-white">
              {user?.full_name}
            </p>
            <p className="text-[11px] text-[#475569] dark:text-slate-400">
              {user?.roll_no} - {user?.semester} Sem
            </p>
          </div>

          <button
            type="button"
            onClick={onLogout}
            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-[#DC2626] hover:bg-red-50 dark:border-slate-700 dark:bg-slate-900 dark:text-red-400 dark:hover:bg-red-950/30"
          >
            Sign Out
          </button>
        </div>

        {/* Mobile Hamburger Button */}
        <div className="flex items-center md:hidden">
          <button
            type="button"
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            aria-label="Toggle navigation menu"
            className="rounded-md border border-[#E2E8F0] p-2 text-[#475569] hover:bg-slate-50 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            {mobileMenuOpen ? (
              <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            ) : (
              <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            )}
          </button>
        </div>
      </div>

      {/* Responsive Mobile Menu */}
      {mobileMenuOpen && (
        <div className="border-t border-[#E2E8F0] bg-white px-4 py-4 md:hidden dark:border-slate-800 dark:bg-slate-900">
          <div className="mb-3 border-b border-[#E2E8F0] pb-3 dark:border-slate-800">
            <p className="text-xs font-semibold text-[#0F172A] dark:text-white">
              {user?.full_name}
            </p>
            <p className="text-[11px] text-[#475569] dark:text-slate-400">
              {user?.university} ({user?.roll_no} - {user?.semester} Semester)
            </p>
          </div>

          <nav className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const isActive = activePage === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleNavClick(item.id)}
                  className={`block w-full rounded-md px-3 py-2 text-left text-xs font-semibold ${
                    isActive
                      ? "bg-[#EFF6FF] text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400"
                      : "text-[#475569] hover:bg-slate-50 dark:text-slate-300 dark:hover:bg-slate-800"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>

          <div className="mt-4 flex items-center justify-between border-t border-[#E2E8F0] pt-4 dark:border-slate-800">
            <div className="flex items-center rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-0.5 dark:border-slate-700 dark:bg-slate-950">
              {["light", "dark", "system"].map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => onThemeChange(mode)}
                  className={`rounded px-2.5 py-1 text-[11px] font-semibold capitalize ${
                    themeMode === mode
                      ? "bg-white text-[#2563EB] dark:bg-slate-800 dark:text-blue-400"
                      : "text-[#475569] dark:text-slate-400"
                  }`}
                >
                  {mode}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={onLogout}
              className="rounded-md border border-[#E2E8F0] px-3 py-1.5 text-xs font-semibold text-[#DC2626] dark:border-slate-700 dark:text-red-400"
            >
              Sign Out
            </button>
          </div>
        </div>
      )}
    </header>
  );
}