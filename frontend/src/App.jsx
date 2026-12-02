import React, { useState, useEffect } from "react";
import AuthPage from "./pages/AuthPage";
import Navbar from "./components/Navbar";
import Footer from "./components/Footer";
import DashboardPage from "./pages/DashboardPage";
import CurriculumPage from "./pages/CurriculumPage";
import StudyPage from "./pages/StudyPage";
import RagGuardrailTester from "./components/RagGuardrailTester";

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem("craft_token") || "");
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem("craft_user");
    return saved ? JSON.parse(saved) : null;
  });

  const [activePage, setActivePage] = useState("dashboard");

  const [themeMode, setThemeMode] = useState(() => {
    return localStorage.getItem("craft_theme") || "system";
  });

  const [pendingAskQuery, setPendingAskQuery] = useState("");
  const [selectedStudyChapter, setSelectedStudyChapter] = useState(null);
  const [workspaceCodeSnippet, setWorkspaceCodeSnippet] = useState("");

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

  const handleThemeChange = async (newTheme) => {
    setThemeMode(newTheme);
    localStorage.setItem("craft_theme", newTheme);

    if (token && user) {
      const updatedUser = { ...user, theme_preference: newTheme };
      setUser(updatedUser);
      localStorage.setItem("craft_user", JSON.stringify(updatedUser));

      try {
        await fetch("http://127.0.0.1:8000/api/auth/theme", {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ theme_preference: newTheme }),
        });
      } catch (err) {
        console.error("Failed to sync theme preference with database:", err);
      }
    }
  };

  const handleAuthSuccess = (sessionData) => {
    setToken(sessionData.access_token);
    setUser(sessionData.user);
    if (sessionData.user?.theme_preference) {
      setThemeMode(sessionData.user.theme_preference);
    }
    setActivePage("dashboard");
  };

  const handleUserUpdated = (partialUpdates) => {
    setUser((prev) => {
      if (!prev) return prev;
      const updated = { ...prev, ...partialUpdates };
      localStorage.setItem("craft_user", JSON.stringify(updated));
      return updated;
    });
  };

  const handleLogout = () => {
    localStorage.removeItem("craft_token");
    localStorage.removeItem("craft_user");
    setToken("");
    setUser(null);
    setSelectedStudyChapter(null);
    setWorkspaceCodeSnippet("");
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

  const handleOpenInWorkspace = (codeText) => {
    setWorkspaceCodeSnippet(codeText || "");
    setActivePage("workspace");
  };

  if (!token || !user) {
    return (
      <AuthPage
        onAuthSuccess={handleAuthSuccess}
        themeMode={themeMode}
        onThemeChange={handleThemeChange}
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
        onThemeChange={handleThemeChange}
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

        {activePage === "curriculum" && (
          <CurriculumPage
            token={token}
            onUserUpdated={handleUserUpdated}
            onOpenStudyChapter={handleOpenStudyChapter}
            onNavigate={setActivePage}
          />
        )}

        {activePage === "study" && (
          <StudyPage
            token={token}
            selectedChapter={selectedStudyChapter}
            onSelectChapter={setSelectedStudyChapter}
            onNavigate={setActivePage}
            onAskAboutTopic={handleQuickAskSubmit}
            onOpenInWorkspace={handleOpenInWorkspace}
          />
        )}

        {activePage === "ask" && (
          <RagGuardrailTester
            token={token}
            initialQuery={pendingAskQuery}
            onClearInitialQuery={() => setPendingAskQuery("")}
          />
        )}

        {activePage !== "dashboard" &&
          activePage !== "curriculum" &&
          activePage !== "study" &&
          activePage !== "ask" && (
            <div className="mx-auto w-full max-w-4xl px-4 py-12 sm:px-6 lg:px-8">
              <div className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                <span className="rounded bg-[#EFF6FF] px-2.5 py-1 text-xs font-semibold uppercase text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                  {activePage} Module
                </span>
                <h2 className="mt-3 text-lg font-bold text-[#0F172A] dark:text-white">
                  {activePage === "workspace" && "C++ Coding Workspace (Module 8 Next)"}
                  {activePage === "assessments" && "Chapter Assessment Engine (Module 10 Next)"}
                  {activePage === "certificate" && "Course Completion Certificate (Module 11 Next)"}
                  {activePage === "privacy" && "Privacy Policy"}
                  {activePage === "terms" && "Terms and Conditions"}
                </h2>
                {activePage === "workspace" && workspaceCodeSnippet && (
                  <pre className="mt-4 overflow-x-auto rounded-md border border-slate-800 bg-slate-950 p-4 font-mono text-xs text-slate-100">
                    <code>{workspaceCodeSnippet}</code>
                  </pre>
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