import os
from pathlib import Path
import re
import time
import httpx
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

MAX_CODE_BYTES = 15 * 1024  # 15 KB strict code limit
MAX_STDIN_BYTES = 2 * 1024  # 2 KB strict stdin limit
MAX_OUTPUT_CHARS = 8000     # Prevent console flood
RATE_LIMIT_MAX_RUNS = 15    # Max 15 executions per user per 60 seconds
RATE_LIMIT_WINDOW_SEC = 60.0

PISTON_EXECUTE_URL = "https://emkc.org/api/v2/piston/execute"
WANDBOX_COMPILE_URL = "https://wandbox.org/api/compile.json"
JUDGE0_CE_URL = "https://ce.judge0.com/submissions?base64_encoded=false&wait=true"

# Dangerous headers, syscalls, inline assembly, and path traversal patterns
DANGEROUS_CODE_PATTERNS: list[tuple[str, str]] = [
    (r"#\s*include\s*[<\"](windows\.h|unistd\.h|sys/socket\.h|sys/ptrace\.h|sys/wait\.h|signal\.h|csignal|filesystem)[>\"]",
     "Restricted system header is not permitted in the educational sandbox."),
    (r"#\s*include\s*\"(\.\./|/etc/|/proc/|C:\\\\|\\\\)",
     "File-system path traversal inside #include directives is blocked."),
    (r"\b(system|popen|pclose|fork|vfork|execve|execl|execvp|execlp|CreateProcess[AW]?|ShellExecute[AW]?)\s*\(",
     "Operating-system process execution calls are blocked for sandbox security."),
    (r"\b(__asm__|asm)\s*[\(\{]",
     "Inline assembly instructions are disabled in the C++ practice sandbox."),
]


class SecureCodeSandboxService:
    def __init__(self) -> None:
        self._user_run_timestamps: dict[str, list[float]] = {}

    def check_rate_limit(self, user_key: str) -> None:
        now = time.monotonic()
        history = self._user_run_timestamps.get(user_key, [])
        recent = [ts for ts in history if now - ts < RATE_LIMIT_WINDOW_SEC]
        if len(recent) >= RATE_LIMIT_MAX_RUNS:
            raise ValueError(
                "Rate limit reached (max 15 code runs per minute). Please wait a few seconds before running again."
            )
        recent.append(now)
        self._user_run_timestamps[user_key] = recent

    def validate_and_sanitize_payload(self, code: str, stdin_data: str) -> tuple[str, str]:
        if not code or not code.strip():
            raise ValueError("Please write some C++ code in the editor before running.")

        code_bytes = len(code.encode("utf-8"))
        if code_bytes > MAX_CODE_BYTES:
            raise ValueError(
                f"Source code exceeds the 15 KB security limit ({code_bytes} bytes provided)."
            )

        stdin_safe = stdin_data or ""
        stdin_bytes = len(stdin_safe.encode("utf-8"))
        if stdin_bytes > MAX_STDIN_BYTES:
            raise ValueError(
                f"Custom Input (stdin) exceeds the 2 KB security limit ({stdin_bytes} bytes provided)."
            )

        for pattern, reason in DANGEROUS_CODE_PATTERNS:
            if re.search(pattern, code, flags=re.IGNORECASE):
                raise ValueError(f"Security Guardrail Blocked Execution: {reason}")

        return code, stdin_safe

    async def execute_cpp20(
        self,
        code: str,
        stdin_data: str,
        user_key: str,
    ) -> dict:
        self.check_rate_limit(user_key)
        clean_code, clean_stdin = self.validate_and_sanitize_payload(code, stdin_data)

        started = time.perf_counter()

        # Provider 1: Judge0 (uses RapidAPI key if configured in .env, or public Judge0 CE)
        judge0_result = await self._try_judge0(clean_code, clean_stdin)
        if judge0_result is not None:
            judge0_result["execution_time_ms"] = int((time.perf_counter() - started) * 1000)
            return judge0_result

        # Provider 2: Free Piston Cloud Sandbox (Zero API key required)
        piston_result = await self._try_piston(clean_code, clean_stdin)
        if piston_result is not None:
            piston_result["execution_time_ms"] = int((time.perf_counter() - started) * 1000)
            return piston_result

        # Provider 3: Free Wandbox C++20 Cloud Compiler (Zero API key backup)
        wandbox_result = await self._try_wandbox(clean_code, clean_stdin)
        if wandbox_result is not None:
            wandbox_result["execution_time_ms"] = int((time.perf_counter() - started) * 1000)
            return wandbox_result

        raise RuntimeError(
            "Cloud C++20 compiler services are temporarily unreachable. Please check your internet connection and try again."
        )

    async def _try_judge0(self, code: str, stdin_data: str) -> dict | None:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        rapidapi_key = (os.getenv("JUDGE0_API_KEY") or "").strip()
        custom_url = (os.getenv("JUDGE0_API_URL") or "").strip()

        if rapidapi_key:
            url = custom_url or "https://judge0-ce.p.rapidapi.com/submissions?base64_encoded=false&wait=true"
            headers = {
                "Content-Type": "application/json",
                "X-RapidAPI-Key": rapidapi_key,
                "X-RapidAPI-Host": "judge0-ce.p.rapidapi.com",
            }
        elif custom_url:
            url = custom_url
            headers = {"Content-Type": "application/json"}
        else:
            # Skip unauthenticated Judge0 if not configured so free Piston/Wandbox respond immediately
            return None

        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    url,
                    headers=headers,
                    json={
                        "language_id": 54,  # C++ (GCC 9.2.0+)
                        "source_code": code,
                        "stdin": stdin_data,
                        "cpu_time_limit": 3.0,
                        "wall_time_limit": 5.0,
                    },
                )
                if resp.status_code not in (200, 201):
                    return None
                data = resp.json()
                compile_out = (data.get("compile_output") or "").strip()
                stderr = (data.get("stderr") or "").strip()
                stdout = (data.get("stdout") or "")[:MAX_OUTPUT_CHARS]
                status_id = int(data.get("status", {}).get("id", 3))

                if status_id == 6 or compile_out:
                    return {
                        "provider": "Judge0 Cloud Sandbox",
                        "compiled": False,
                        "exit_code": 1,
                        "stdout": "",
                        "stderr": (compile_out or stderr)[:MAX_OUTPUT_CHARS],
                    }

                exit_code = 0 if status_id == 3 else 1
                return {
                    "provider": "Judge0 Cloud Sandbox",
                    "compiled": True,
                    "exit_code": exit_code,
                    "stdout": stdout,
                    "stderr": stderr[:MAX_OUTPUT_CHARS],
                }
        except Exception:
            return None

    async def _try_piston(self, code: str, stdin_data: str) -> dict | None:
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    PISTON_EXECUTE_URL,
                    headers={"Content-Type": "application/json"},
                    json={
                        "language": "c++",
                        "version": "*",
                        "files": [{"name": "main.cpp", "content": code}],
                        "stdin": stdin_data,
                        "compile_timeout": 5000,
                        "run_timeout": 3000,
                    },
                )
                if resp.status_code != 200:
                    return None
                data = resp.json()
                compile_stage = data.get("compile") or {}
                run_stage = data.get("run") or {}

                compile_code = int(compile_stage.get("code", 0) or 0)
                compile_stderr = (
                    compile_stage.get("stderr") or compile_stage.get("output") or ""
                ).strip()

                if compile_code != 0:
                    return {
                        "provider": "Piston Cloud C++20 Sandbox",
                        "compiled": False,
                        "exit_code": compile_code,
                        "stdout": "",
                        "stderr": compile_stderr[:MAX_OUTPUT_CHARS],
                    }

                run_code = int(run_stage.get("code", 0) or 0)
                run_stdout = (run_stage.get("stdout") or "")[:MAX_OUTPUT_CHARS]
                run_stderr = (run_stage.get("stderr") or "")[:MAX_OUTPUT_CHARS]

                return {
                    "provider": "Piston Cloud C++20 Sandbox",
                    "compiled": True,
                    "exit_code": run_code,
                    "stdout": run_stdout,
                    "stderr": run_stderr,
                }
        except Exception:
            return None

    async def _try_wandbox(self, code: str, stdin_data: str) -> dict | None:
        try:
            async with httpx.AsyncClient(timeout=14.0) as client:
                resp = await client.post(
                    WANDBOX_COMPILE_URL,
                    headers={"Content-Type": "application/json"},
                    json={
                        "compiler": "gcc-head",
                        "code": code,
                        "stdin": stdin_data,
                        "options": "warning,gnu++2a",
                        "compiler-option-raw": "-std=c++20",
                    },
                )
                if resp.status_code != 200:
                    return None
                data = resp.json()
                compiler_err = (data.get("compiler_error") or "").strip()
                program_err = (data.get("program_error") or "").strip()
                program_out = (data.get("program_output") or "")[:MAX_OUTPUT_CHARS]
                status_str = str(data.get("status", "0")).strip()
                exit_code = int(status_str) if status_str.lstrip("-").isdigit() else 1

                if compiler_err and exit_code != 0 and not program_out:
                    return {
                        "provider": "Wandbox Cloud C++20 Sandbox",
                        "compiled": False,
                        "exit_code": exit_code,
                        "stdout": "",
                        "stderr": compiler_err[:MAX_OUTPUT_CHARS],
                    }

                return {
                    "provider": "Wandbox Cloud C++20 Sandbox",
                    "compiled": True,
                    "exit_code": exit_code,
                    "stdout": program_out,
                    "stderr": program_err[:MAX_OUTPUT_CHARS],
                }
        except Exception:
            return None


code_sandbox_service = SecureCodeSandboxService()