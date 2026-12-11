import React, { useState, useEffect } from "react";
import AuthPage from "./pages/AuthPage";
import Navbar from "./components/Navbar";
import Footer from "./components/Footer";
import DashboardPage from "./pages/DashboardPage";
import CurriculumPage from "./pages/CurriculumPage";
import StudyPage from "./pages/StudyPage";
import AskCraftPage from "./pages/AskCraftPage";
import WorkspacePage from "./pages/WorkspacePage";
import AssessmentsPage from "./pages/AssessmentsPage";
import CertificatePage from "./pages/CertificatePage";

const ACTIVE_PAGE_STORAGE_KEY = "craft_active_page_v1";
const STUDY_CHAPTER_STORAGE_KEY = "craft_selected_study_chapter_v1";
const VALID_PAGES = new Set([
  "dashboard",
  "curriculum",
  "study",
  "ask",
  "workspace",
  "assessments",
  "certificate",
  "privacy",
  "terms",
]);

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem("craft_token") || "");
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem("craft_user");
    return saved ? JSON.parse(saved) : null;
  });

  const [activePage, setActivePage] = useState(() => {
    try {
      const savedPage = localStorage.getItem(ACTIVE_PAGE_STORAGE_KEY);
      if (savedPage && VALID_PAGES.has(savedPage)) {
        return savedPage;
      }
    } catch {
      // Ignore storage access error
    }
    return "dashboard";
  });

  const [themeMode, setThemeMode] = useState(() => {
    return localStorage.getItem("craft_theme") || "system";
  });

  const [pendingAskQuery, setPendingAskQuery] = useState("");
  const [selectedStudyChapter, setSelectedStudyChapter] = useState(() => {
    try {
      const savedChapter = localStorage.getItem(STUDY_CHAPTER_STORAGE_KEY);
      return savedChapter ? JSON.parse(savedChapter) : null;
    } catch {
      return null;
    }
  });
  const [workspaceCodeSnippet, setWorkspaceCodeSnippet] = useState("");

  const navigateToPage = (nextPage) => {
    const target = VALID_PAGES.has(nextPage) ? nextPage : "dashboard";
    setActivePage(target);
    try {
      localStorage.setItem(ACTIVE_PAGE_STORAGE_KEY, target);
    } catch {
      // Ignore storage error
    }
  };

  const handleSelectStudyChapter = (chapterObj) => {
    setSelectedStudyChapter(chapterObj);
    try {
      if (chapterObj) {
        localStorage.setItem(
          STUDY_CHAPTER_STORAGE_KEY,
          JSON.stringify(chapterObj)
        );
      } else {
        localStorage.removeItem(STUDY_CHAPTER_STORAGE_KEY);
      }
    } catch {
      // Ignore storage error
    }
  };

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
    navigateToPage("dashboard");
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
    try {
      localStorage.removeItem(ACTIVE_PAGE_STORAGE_KEY);
      localStorage.removeItem(STUDY_CHAPTER_STORAGE_KEY);
    } catch {
      // Ignore storage error
    }
    setToken("");
    setUser(null);
    setSelectedStudyChapter(null);
    setWorkspaceCodeSnippet("");
    setActivePage("dashboard");
  };

  const handleQuickAskSubmit = (questionText) => {
    setPendingAskQuery(questionText);
    navigateToPage("ask");
  };

  const handleOpenStudyChapter = (chapterObj) => {
    handleSelectStudyChapter(chapterObj);
    navigateToPage("study");
  };

  const handleOpenInWorkspace = (codeText) => {
    setWorkspaceCodeSnippet(codeText || "");
    navigateToPage("workspace");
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
        onNavigate={navigateToPage}
        themeMode={themeMode}
        onThemeChange={handleThemeChange}
        onLogout={handleLogout}
      />

      <main className="flex-1">
        {activePage === "dashboard" && (
          <DashboardPage
            token={token}
            onSelectChapter={handleSelectStudyChapter}
            onNavigate={navigateToPage}
            onAskAboutTopic={handleQuickAskSubmit}
            onQuickAskSubmit={handleQuickAskSubmit}
            onOpenStudyChapter={handleOpenStudyChapter}
          />
        )}

        {activePage === "curriculum" && (
          <CurriculumPage
            token={token}
            onUserUpdated={handleUserUpdated}
            onSelectChapter={handleSelectStudyChapter}
            onOpenStudyChapter={handleOpenStudyChapter}
            onNavigate={navigateToPage}
          />
        )}

        {activePage === "study" && (
          <StudyPage
            token={token}
            selectedChapter={selectedStudyChapter}
            onSelectChapter={handleSelectStudyChapter}
            onNavigate={navigateToPage}
            onAskAboutTopic={handleQuickAskSubmit}
            onOpenInWorkspace={handleOpenInWorkspace}
          />
        )}

        {activePage === "ask" && (
          <AskCraftPage
            token={token}
            initialQuery={pendingAskQuery}
            onClearInitialQuery={() => setPendingAskQuery("")}
            onOpenInWorkspace={handleOpenInWorkspace}
            onNavigate={navigateToPage}
          />
        )}

        {activePage === "workspace" && (
          <WorkspacePage
            token={token}
            initialCode={workspaceCodeSnippet}
            onClearInitialCode={() => setWorkspaceCodeSnippet("")}
            themeMode={themeMode}
            onAskAboutTopic={handleQuickAskSubmit}
          />
        )}

        {activePage === "assessments" && (
          <AssessmentsPage
            token={token}
            selectedChapter={selectedStudyChapter}
            onSelectChapter={handleSelectStudyChapter}
            onNavigate={navigateToPage}
          />
        )}

        {activePage === "certificate" && (
          <CertificatePage token={token} onNavigate={navigateToPage} />
        )}

        {activePage !== "dashboard" &&
          activePage !== "curriculum" &&
          activePage !== "study" &&
          activePage !== "ask" &&
          activePage !== "workspace" &&
          activePage !== "assessments" &&
          activePage !== "certificate" && (
            <div className="mx-auto w-full max-w-4xl px-4 py-12 sm:px-6 lg:px-8">
              <div className="rounded-md border border-[#E2E8F0] bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
                <span className="rounded bg-[#EFF6FF] px-2.5 py-1 text-xs font-semibold uppercase text-[#2563EB] dark:bg-blue-950/60 dark:text-blue-400">
                  {activePage} Module
                </span>
                <h2 className="mt-3 text-lg font-bold text-[#0F172A] dark:text-white">
                  {activePage === "privacy" && "Privacy Policy"}
                  {activePage === "terms" && "Terms and Conditions"}
                </h2>
                <button
                  type="button"
                  onClick={() => navigateToPage("dashboard")}
                  className="mt-5 rounded-md bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
                >
                  Back to Dashboard
                </button>
              </div>
            </div>
          )}
      </main>

      <Footer onNavigate={navigateToPage} />
    </div>
  );
}