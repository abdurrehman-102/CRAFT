import React, { useState, useEffect } from "react";
import AuthPage from "./pages/AuthPage";
import Navbar from "./components/Navbar";
import Footer from "./components/Footer";
import DashboardPage from "./pages/DashboardPage";

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem("craft_token") || "");
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem("craft_user");
    return saved ? JSON.parse(saved) : null;
  });

  // Always land on Dashboard after login
  const [activePage, setActivePage] = useState("dashboard");

  // Persistent theme across AuthPage, Dashboard, and Sign Out
  const [themeMode, setThemeMode] = useState(() => {
    return localStorage.getItem("craft_theme") || "system";
  });

  const [pendingAskQuery, setPendingAskQuery] = useState("");
  const [selectedStudyChapter, setSelectedStudyChapter] = useState(null);

  useEffect(() => {
    const root = document.documentElement;
    const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");

    const applyTheme = () => {
      const isDark =
        themeMode === "dark" || (themeMode === "system" && mediaQuery.matches);
      if (isDark) root.classList.add("dark");
      else root.classList.remove("dark");
    };

    applyTheme();
    localStorage.setItem("craft_theme", themeMode);

    mediaQuery.addEventListener("change", applyTheme);
    return () => mediaQuery.removeEventListener("change", applyTheme);
  }, [themeMode]);

  const handleAuthSuccess = (sessionData) => {
    setToken(sessionData.access_token);
    setUser(sessionData.user);
    setActivePage("dashboard");
  };

  const handleLogout = () => {
    localStorage.removeItem("craft_token");
    localStorage.removeItem("craft_user");
    // Note: craft_theme is intentionally kept in localStorage so theme stays continuous
    setToken("");
    setUser(null);
    setActivePage("dashboard");
  };

  const handleQuickAskSubmit = (questionText) => {
    setPendingAskQuery(questionText);
    setActivePage("ask");
  };

  const handleOpenStudyChapter = (chapterObj) => {
    setSelectedStudyChapter(chapterObj);
    setActivePage("study");
  };

  if (!token || !user) {
    return (
      <AuthPage
        onAuthSuccess={handleAuthSuccess}
        themeMode={themeMode}
        onThemeChange={setThemeMode}
      />
    );
  }

  return (
    <div className="flex min-h-screen w-full flex-col overflow-x-hidden bg-[#F8FAFC] text-[#0F172A] dark:bg-slate-950 dark:text-slate-100">
      <Navbar
        user={user}
        activePage={activePage}
        onNavigate={setActivePage}
        themeMode={themeMode}
        onThemeChange={setThemeMode}
        onLogout={handleLogout}
      />

      <main className="flex-1">
        {activePage === "dashboard" && (
          <DashboardPage
            token={token}
            onNavigate={setActivePage}
            onQuickAskSubmit={handleQuickAskSubmit}
            onOpenStudyChapter={handleOpenStudyChapter}
          />
        )}

        {activePage !== "dashboard" && (
          <div className="mx-auto w-full max-w-4xl px-4 py-12 sm:px-6 lg:px-8">
            <div className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
              <span className="rounded bg-[#EFF6FF] px-2.5 py-1 text-xs font-semibold uppercase text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                {activePage} Module
              </span>
              <h2 className="mt-3 text-lg font-bold text-[#0F172A] dark:text-white">
                {activePage === "curriculum" && "17-Chapter Curriculum Roadmap (Module 4 Next)"}
                {activePage === "study" &&
                  `Guided Study: ${selectedStudyChapter?.chapter_key || "Active Chapter"} (Module 6 Next)`}
                {activePage === "ask" && "Ask CRAFT - Open C++ Q&A (Module 7 Next)"}
                {activePage === "workspace" && "C++ Coding Workspace (Module 8 Next)"}
                {activePage === "assessments" && "Chapter Assessment Engine (Module 10 Next)"}
                {activePage === "certificate" && "Course Completion Certificate (Module 11 Next)"}
                {activePage === "privacy" && "Privacy Policy"}
                {activePage === "terms" && "Terms and Conditions"}
              </h2>
              {activePage === "ask" && pendingAskQuery && (
                <div className="mt-3 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs text-[#0F172A] dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200">
                  Forwarded Question from Dashboard:{" "}
                  <span className="font-semibold">{pendingAskQuery}</span>
                </div>
              )}
              <button
                type="button"
                onClick={() => setActivePage("dashboard")}
                className="mt-5 rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
              >
                Back to Dashboard
              </button>
            </div>
          </div>
        )}
      </main>

      <Footer onNavigate={setActivePage} />
    </div>
  );
}