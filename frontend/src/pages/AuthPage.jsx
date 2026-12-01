import React, { useState, useEffect } from "react";
import { loginUser, signupUser, resetPassword } from "../api/authApi";
import WelcomeModal from "../components/WelcomeModal";

const SEMESTERS = ["1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th"];

function EyeToggleButton({ visible, onToggle, label }) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-label={label}
      className="absolute inset-y-0 right-0 flex items-center px-3 text-[#64748B] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
    >
      {visible ? (
        <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21"
          />
        </svg>
      ) : (
        <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2">
          <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"
          />
        </svg>
      )}
    </button>
  );
}

export default function AuthPage({ onAuthSuccess, themeMode = "system", onThemeChange }) {
  // mode: "login" | "signup" | "forgot"
  const [mode, setMode] = useState("login");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [successMsg, setSuccessMsg] = useState("");

  // Show/Hide Password States
  const [showLoginPass, setShowLoginPass] = useState(false);
  const [showSignupPass, setShowSignupPass] = useState(false);
  const [showSignupConfirm, setShowSignupConfirm] = useState(false);
  const [showResetPass, setShowResetPass] = useState(false);
  const [showResetConfirm, setShowResetConfirm] = useState(false);

  // Account Created Success Modal State
  const [showSuccessModal, setShowSuccessModal] = useState(false);
  const [createdUser, setCreatedUser] = useState(null);

  const [loginData, setLoginData] = useState({
    email: "",
    password: "",
  });

  const [signupData, setSignupData] = useState({
    full_name: "",
    email: "",
    university: "",
    roll_no: "",
    semester: "1st",
    password: "",
    confirm_password: "",
  });

  const [resetData, setResetData] = useState({
    email: "",
    roll_no: "",
    new_password: "",
    confirm_new_password: "",
  });

  useEffect(() => {
    if (mode === "login") document.title = "Log In - CRAFT";
    else if (mode === "signup") document.title = "Create Account - CRAFT";
    else document.title = "Reset Password - CRAFT";
  }, [mode]);

  const switchMode = (newMode) => {
    setMode(newMode);
    setErrorMsg("");
    setSuccessMsg("");
  };

  const handleLoginSubmit = async (e) => {
    e.preventDefault();
    setErrorMsg("");
    setSuccessMsg("");
    setLoading(true);

    try {
      const res = await loginUser(loginData);
      localStorage.setItem("craft_token", res.access_token);
      localStorage.setItem("craft_user", JSON.stringify(res.user));
      setSuccessMsg("Signed in successfully.");
      if (onAuthSuccess) onAuthSuccess(res);
    } catch (err) {
      setErrorMsg(
        err.message === "Failed to fetch"
          ? "Cannot connect to backend server. Ensure FastAPI is running on port 8000."
          : err.message
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSignupSubmit = async (e) => {
    e.preventDefault();
    setErrorMsg("");
    setSuccessMsg("");

    if (signupData.password !== signupData.confirm_password) {
      setErrorMsg("Passwords do not match.");
      return;
    }

    setLoading(true);
    try {
      const res = await signupUser(signupData);
      setCreatedUser(res.user);
      setShowSuccessModal(true);
      setSignupData({
        full_name: "",
        email: "",
        university: "",
        roll_no: "",
        semester: "1st",
        password: "",
        confirm_password: "",
      });
    } catch (err) {
      setErrorMsg(
        err.message === "Failed to fetch"
          ? "Cannot connect to backend server. Ensure FastAPI is running on port 8000."
          : err.message
      );
    } finally {
      setLoading(false);
    }
  };

  const handleProceedToLogin = () => {
    setShowSuccessModal(false);
    setMode("login");
    setErrorMsg("");
    setSuccessMsg("Account created. Please enter your password to log in.");
    if (createdUser?.email) {
      setLoginData({ email: createdUser.email, password: "" });
    }
  };

  const handleResetSubmit = async (e) => {
    e.preventDefault();
    setErrorMsg("");
    setSuccessMsg("");

    if (resetData.new_password !== resetData.confirm_new_password) {
      setErrorMsg("New passwords do not match.");
      return;
    }

    setLoading(true);
    try {
      const res = await resetPassword(resetData);
      setSuccessMsg(res.message);
      setResetData({
        email: "",
        roll_no: "",
        new_password: "",
        confirm_new_password: "",
      });
      setTimeout(() => {
        setMode("login");
      }, 1500);
    } catch (err) {
      setErrorMsg(
        err.message === "Failed to fetch"
          ? "Cannot connect to backend server. Ensure FastAPI is running on port 8000."
          : err.message
      );
    } finally {
      setLoading(false);
    }
  };

  const signupPasswordsMatch =
    signupData.confirm_password.length > 0 &&
    signupData.password === signupData.confirm_password;

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-white text-[#0F172A] dark:bg-slate-950 dark:text-slate-100">
      <div className="grid min-h-screen w-full grid-cols-1 lg:grid-cols-2">
        {/* LEFT PANEL: Deep Royal Blue Brand & 3D Floating C++ RAG Preview */}
        <div className="relative flex flex-col justify-between bg-gradient-to-br from-[#172554] via-[#1E3A8A] to-[#1D4ED8] p-8 text-white sm:p-12 lg:p-14">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-md border border-white/25 bg-white/10 font-mono text-xs font-bold tracking-tight text-white">
              C++
            </div>
            <span className="text-lg font-bold tracking-tight text-white">
              CRAFT
            </span>
          </div>

          <div className="my-auto py-10">
            <div className="craft-3d-stage mx-auto mb-12 flex max-w-md justify-center">
              <div className="craft-3d-card relative w-full rounded-md border border-white/15 bg-[#0F172A]/85 p-5 shadow-2xl backdrop-blur-md">
                <div className="pointer-events-none absolute -inset-2 -z-10 rounded-md border border-white/10 bg-white/5" />

                <div className="mb-3.5 flex items-center justify-between border-b border-white/10 pb-2.5 text-[11px] font-mono text-slate-400">
                  <span>CRAFT_Engine.cpp</span>
                  <span className="rounded bg-white/10 px-2 py-0.5 text-[10px] font-semibold text-blue-200">
                    
                  </span>
                </div>

<pre className="whitespace-pre-wrap break-words">
  <code>
    <span className="text-[#60A5FA]">#include</span>{" "}
    <span className="text-[#34D399]">&lt;iostream&gt;</span>
    {"\n"}
    <span className="text-[#60A5FA]">#include</span>{" "}
    <span className="text-[#34D399]">&lt;string&gt;</span>
    {"\n"}
    <span className="text-[#60A5FA]">using namespace</span> std;
    {"\n\n"}
    <span className="text-[#60A5FA]">int</span>{" "}
    <span className="text-[#93C5FD]">main</span>() {"{\n"}
    {"  "}
    <span className="text-[#FBBF24]">string</span> Welcome ={"\n"}
    {"    "}
    <span className="text-[#34D399]">
      "Welcome to CRAFT- A RAG-Grounded "
    </span>
    {"\n"}
    {"    "}
    <span className="text-[#34D399]">
      "Multi-Agent Tutoring System with "
    </span>
    {"\n"}
    {"    "}
    <span className="text-[#34D399]">
      "Execution-Verified Feedback for Learning"
    </span>
    ;{"\n"}
    {"  "}cout &lt;&lt; Welcome &lt;&lt; endl;{"\n"}
    {"  "}
    <span className="text-[#60A5FA]">return</span>{" "}
    <span className="text-[#FBBF24]">0</span>;{"\n}"}
  </code>
</pre>
                <div className="craft-3d-badge mt-4 ml-auto w-fit max-w-[260px] rounded-md border border-white/15 bg-[#0B1120] px-3.5 py-2.5 shadow-xl sm:-mr-6 sm:-mb-8">
  <div className="flex items-center gap-2">
    <span className="h-2 w-2 rounded-full bg-[#16A34A]" />
    <span className="text-xs font-semibold text-white">
      LIVE CODE SANDBOX
    </span>
  </div>
  <p className="mt-1 text-[11px] leading-snug text-slate-400">
    Compile and test your code with instant execution feedback.
  </p>
</div>
              </div>
            </div>

            <div className="mx-auto max-w-md text-center">
              <h1 className="text-2xl font-bold leading-snug tracking-tight text-white sm:text-3xl">
               Your Intelligent Coding Tutor for Deep Mastery
              </h1>
              <p className="mt-3 text-sm leading-relaxed text-blue-100/85">
                From Programming Fundamentals to Object-Oriented Programming—practice with instant code execution, clear feedback, and structured milestones.
              </p>
            </div>
          </div>

          <div className="flex items-center justify-between border-t border-white/15 pt-4 text-xs text-blue-200/80">
            <span> Academic Platform</span>
            <span>PF &amp; OOP C++20</span>
          </div>
        </div>

        {/* RIGHT PANEL: Clean White / Dark Auth Form */}
        <div className="flex flex-col justify-between bg-white p-6 sm:p-10 lg:p-14 dark:bg-slate-950">
          {/* Persistent 3-Way Theme Toggle */}
          <div className="flex justify-end">
            <div
              className="flex items-center rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-0.5 dark:border-slate-800 dark:bg-slate-900"
              role="group"
              aria-label="Theme preference"
            >
              {["light", "dark", "system"].map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => onThemeChange && onThemeChange(t)}
                  className={`rounded px-2.5 py-1 text-[11px] font-semibold capitalize transition-colors ${
                    themeMode === t
                      ? "bg-white text-[#2563EB] shadow-xs dark:bg-slate-800 dark:text-blue-400"
                      : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>
          </div>

          {/* Form Container */}
          <div className="mx-auto my-auto w-full max-w-[400px] py-6">
            <div>
              <h2 className="text-2xl font-bold tracking-tight text-[#0F172A] dark:text-white">
                {mode === "login" && "Log in to CRAFT"}
                {mode === "signup" && "Create your CRAFT account"}
                {mode === "forgot" && "Reset your password"}
              </h2>
              <p className="mt-1.5 text-xs text-[#475569] dark:text-slate-400">
                {mode === "login" && "Access your curriculum, workspace, and assessments."}
                {mode === "signup" && "Start in beginner-first guided mode with automatic behavioral adaptation."}
                {mode === "forgot" && "Verify your registered university email and roll number to update your password."}
              </p>
            </div>

            {mode !== "forgot" && (
              <div className="mt-6 grid grid-cols-2 rounded-md border border-[#E2E8F0] bg-[#F1F5F9] p-1 dark:border-slate-800 dark:bg-slate-900">
                <button
                  type="button"
                  onClick={() => switchMode("login")}
                  className={`rounded py-2 text-xs font-semibold transition-all ${
                    mode === "login"
                      ? "bg-white text-[#0F172A] shadow-xs dark:bg-slate-800 dark:text-white"
                      : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
                  }`}
                >
                  Log In
                </button>
                <button
                  type="button"
                  onClick={() => switchMode("signup")}
                  className={`rounded py-2 text-xs font-semibold transition-all ${
                    mode === "signup"
                      ? "bg-white text-[#0F172A] shadow-xs dark:bg-slate-800 dark:text-white"
                      : "text-[#475569] hover:text-[#0F172A] dark:text-slate-400 dark:hover:text-white"
                  }`}
                >
                  Create Account
                </button>
              </div>
            )}

            {errorMsg && (
              <div className="mt-4 rounded-md border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-[#DC2626] dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-400">
                {errorMsg}
              </div>
            )}

            {successMsg && (
              <div className="mt-4 rounded-md border border-green-200 bg-green-50 px-3.5 py-2.5 text-xs font-medium text-[#16A34A] dark:border-green-900/50 dark:bg-green-950/40 dark:text-green-400">
                {successMsg}
              </div>
            )}

            {/* LOGIN FORM */}
            {mode === "login" && (
              <form onSubmit={handleLoginSubmit} className="mt-6 space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                    Email Address
                  </label>
                  <input
                    type="email"
                    required
                    value={loginData.email}
                    onChange={(e) => setLoginData({ ...loginData, email: e.target.value })}
                    className="mt-1.5 w-full rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2.5 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                  />
                </div>

                <div>
                  <div className="flex items-center justify-between">
                    <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                      Password
                    </label>
                    <button
                      type="button"
                      onClick={() => switchMode("forgot")}
                      className="text-xs font-medium text-[#2563EB] hover:underline dark:text-blue-400"
                    >
                      Forgot password?
                    </button>
                  </div>
                  <div className="relative mt-1.5">
                    <input
                      type={showLoginPass ? "text" : "password"}
                      required
                      value={loginData.password}
                      onChange={(e) => setLoginData({ ...loginData, password: e.target.value })}
                      className="w-full rounded-md border border-[#E2E8F0] bg-white py-2.5 pl-3.5 pr-10 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                    />
                    <EyeToggleButton
                      visible={showLoginPass}
                      onToggle={() => setShowLoginPass(!showLoginPass)}
                      label={showLoginPass ? "Hide password" : "Show password"}
                    />
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={loading}
                  className="mt-2 w-full rounded-md bg-[#2563EB] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {loading ? "Logging in..." : "Log In"}
                </button>
              </form>
            )}

            {/* SIGN UP FORM */}
            {mode === "signup" && (
              <form onSubmit={handleSignupSubmit} className="mt-5 space-y-3.5">
                <div>
                  <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                    Full Name
                  </label>
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={signupData.full_name}
                    onChange={(e) => setSignupData({ ...signupData, full_name: e.target.value })}
                    className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                    Email Address
                  </label>
                  <input
                    type="email"
                    required
                    value={signupData.email}
                    onChange={(e) => setSignupData({ ...signupData, email: e.target.value })}
                    className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                    University
                  </label>
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={signupData.university}
                    onChange={(e) => setSignupData({ ...signupData, university: e.target.value })}
                    className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                  />
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                      Roll No.
                    </label>
                    <input
                      type="text"
                      required
                      value={signupData.roll_no}
                      onChange={(e) => setSignupData({ ...signupData, roll_no: e.target.value })}
                      className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                      Semester
                    </label>
                    <select
                      value={signupData.semester}
                      onChange={(e) => setSignupData({ ...signupData, semester: e.target.value })}
                      className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                    >
                      {SEMESTERS.map((sem) => (
                        <option key={sem} value={sem}>
                          {sem} Semester
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                      Password (8+ chars)
                    </label>
                    <div className="relative mt-1">
                      <input
                        type={showSignupPass ? "text" : "password"}
                        required
                        minLength={8}
                        value={signupData.password}
                        onChange={(e) => setSignupData({ ...signupData, password: e.target.value })}
                        className="w-full rounded-md border border-[#E2E8F0] bg-white py-2 pl-3 pr-9 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                      />
                      <EyeToggleButton
                        visible={showSignupPass}
                        onToggle={() => setShowSignupPass(!showSignupPass)}
                        label={showSignupPass ? "Hide password" : "Show password"}
                      />
                    </div>
                  </div>

                  <div>
                    <div className="flex items-center justify-between">
                      <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                        Confirm Password
                      </label>
                      {signupPasswordsMatch && (
                        <span className="text-[11px] font-semibold text-[#16A34A]">Match</span>
                      )}
                    </div>
                    <div className="relative mt-1">
                      <input
                        type={showSignupConfirm ? "text" : "password"}
                        required
                        minLength={8}
                        value={signupData.confirm_password}
                        onChange={(e) => setSignupData({ ...signupData, confirm_password: e.target.value })}
                        className="w-full rounded-md border border-[#E2E8F0] bg-white py-2 pl-3 pr-9 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                      />
                      <EyeToggleButton
                        visible={showSignupConfirm}
                        onToggle={() => setShowSignupConfirm(!showSignupConfirm)}
                        label={showSignupConfirm ? "Hide confirm password" : "Show confirm password"}
                      />
                    </div>
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={loading}
                  className="mt-2 w-full rounded-md bg-[#2563EB] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {loading ? "Creating Account..." : "Create Account"}
                </button>
              </form>
            )}

            {/* FORGOT / RESET PASSWORD FORM */}
            {mode === "forgot" && (
              <form onSubmit={handleResetSubmit} className="mt-5 space-y-3.5">
                <div>
                  <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                    Registered Email Address
                  </label>
                  <input
                    type="email"
                    required
                    value={resetData.email}
                    onChange={(e) => setResetData({ ...resetData, email: e.target.value })}
                    className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                    Registered Roll No.
                  </label>
                  <input
                    type="text"
                    required
                    value={resetData.roll_no}
                    onChange={(e) => setResetData({ ...resetData, roll_no: e.target.value })}
                    className="mt-1 w-full rounded-md border border-[#E2E8F0] bg-white px-3.5 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                    New Password (8+ chars)
                  </label>
                  <div className="relative mt-1">
                    <input
                      type={showResetPass ? "text" : "password"}
                      required
                      minLength={8}
                      value={resetData.new_password}
                      onChange={(e) => setResetData({ ...resetData, new_password: e.target.value })}
                      className="w-full rounded-md border border-[#E2E8F0] bg-white py-2 pl-3.5 pr-10 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                    />
                    <EyeToggleButton
                      visible={showResetPass}
                      onToggle={() => setShowResetPass(!showResetPass)}
                      label={showResetPass ? "Hide new password" : "Show new password"}
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#0F172A] dark:text-slate-200">
                    Confirm New Password
                  </label>
                  <div className="relative mt-1">
                    <input
                      type={showResetConfirm ? "text" : "password"}
                      required
                      minLength={8}
                      value={resetData.confirm_new_password}
                      onChange={(e) => setResetData({ ...resetData, confirm_new_password: e.target.value })}
                      className="w-full rounded-md border border-[#E2E8F0] bg-white py-2 pl-3.5 pr-10 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                    />
                    <EyeToggleButton
                      visible={showResetConfirm}
                      onToggle={() => setShowResetConfirm(!showResetConfirm)}
                      label={showResetConfirm ? "Hide confirm password" : "Show confirm password"}
                    />
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={loading}
                  className="mt-2 w-full rounded-md bg-[#2563EB] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {loading ? "Updating Password..." : "Update Password"}
                </button>

                <button
                  type="button"
                  onClick={() => switchMode("login")}
                  className="w-full rounded-md border border-[#E2E8F0] bg-white px-4 py-2 text-xs font-semibold text-[#475569] hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
                >
                  Back to Log In
                </button>
              </form>
            )}
          </div>

          <div className="text-center text-xs text-[#64748B] dark:text-slate-500">
            CRAFT FYP
          </div>
        </div>
      </div>

      {/* Account Created Success Modal */}
      <WelcomeModal
        isOpen={showSuccessModal}
        user={createdUser}
        onProceedToLogin={handleProceedToLogin}
      />
    </div>
  );
}