import json
import os
from pathlib import Path
import re
import httpx
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"

EXCLUDED_MODEL_KEYWORDS = (
    "whisper",
    "tts",
    "guard",
    "safeguard",
    "embed",
    "moderation",
    "vision",
)


def _clean_plain_text(raw: str) -> str:
    txt = str(raw or "")
    txt = re.sub(r"\\text\{([^}]*)\}", r"\1", txt)
    txt = re.sub(r"\*\*([^*]+)\*\*", r"\1", txt)
    txt = re.sub(r"`([^`]+)`", r"\1", txt)
    txt = txt.replace("**", "").replace("##", "")
    return re.sub(r"\s+", " ", txt).strip()


def _normalize_lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").strip().splitlines() if line.strip()]


def _output_matches_allowing_prompts(actual_stdout: str, expected_stdout: str) -> bool:
    actual_lines = _normalize_lines(actual_stdout)
    expected_lines = _normalize_lines(expected_stdout)

    if not expected_lines:
        return True
    if not actual_lines:
        return False

    if actual_lines == expected_lines:
        return True

    if len(actual_lines) > len(expected_lines):
        if actual_lines[-len(expected_lines):] == expected_lines:
            return True

    if len(expected_lines) == 1:
        exp = expected_lines[0]
        last_line = actual_lines[-1]
        if last_line == exp or last_line.endswith(f" {exp}") or last_line.endswith(f":{exp}"):
            return True

    if len(actual_lines) == len(expected_lines) and len(expected_lines) > 1:
        first_ok = (
            actual_lines[0] == expected_lines[0]
            or actual_lines[0].endswith(f" {expected_lines[0]}")
            or actual_lines[0].endswith(f":{expected_lines[0]}")
        )
        if first_ok and actual_lines[1:] == expected_lines[1:]:
            return True

    return False


def _detect_common_code_logic_issues(student_code: str) -> list[str]:
    """
    Detects common C++ logic traps in both Sandbox and Challenge modes, such as:
    - Assignment '=' instead of comparison '==' inside an if condition
    - Missing parentheses around sum before division (e.g., a + b + c / 3)
    """
    without_comments = re.sub(r"/\*[\s\S]*?\*/", "", student_code or "")
    without_comments = re.sub(r"//.*$", "", without_comments, flags=re.MULTILINE)
    lines = without_comments.splitlines()
    issues: list[str] = []

    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        # 1. Assignment '=' instead of equality '==' inside if (...)
        if_match = re.match(r"^if\s*\((.+)\)", stripped)
        if if_match:
            cond = if_match.group(1)
            # Match single '=' not part of '==', '!=', '<=', '>='
            if re.search(r"(?<![=!<>])=(?!=)", cond):
                issues.append(
                    f"Line {idx}: 'if' condition uses '=' (assignment) instead of '==' (comparison)."
                )

        # 2. Missing parentheses around sum before division (e.g., x + y + z / 3)
        if re.search(r"\b\w+\s*\+\s*\w+[^;=\n]*/\s*\d+", stripped):
            issues.append(
                f"Line {idx}: Add parentheses around the sum before dividing (e.g., '(a + b + c) / 3.0')."
            )

    return issues[:2]


class CriticAgent:
    """
    Critic Agent (Execution-Verified Pedagogical Tutor):
    - Evaluates real compiler/runtime output alongside student C++20 code.
    - Verifies BOTH Sample Test Case and Hidden Edge-Case Test Case when a Practice Challenge is active.
    - Also flags obvious C++ logic bugs (like '=' in 'if' or missing parentheses around sums).
    - Gives short, simple, beginner-friendly hints without code-dumping before Attempt 3.
    """

    def _get_api_key(self) -> str:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        return (os.getenv("GROQ_API_KEY") or "").strip().strip('"').strip("'")

    async def _discover_available_models(self, api_key: str) -> list[str]:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        configured = (
            (os.getenv("GROQ_MODEL") or "")
            .strip()
            .strip('"')
            .strip("'")
        )

        discovered: list[str] = []
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.get(
                    GROQ_MODELS_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if resp.status_code == 200:
                    for item in resp.json().get("data", []):
                        mid = str(item.get("id") or "").strip()
                        if not mid:
                            continue
                        low = mid.lower()
                        if any(bad in low for bad in EXCLUDED_MODEL_KEYWORDS):
                            continue
                        discovered.append(mid)
        except Exception:
            pass

        preferred_order = [
            configured,
            "llama-3.3-70b-versatile",
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "qwen/qwen3-32b",
            "meta-llama/llama-4-scout-17b-16e-instruct",
            "gemma2-9b-it",
        ]

        ordered: list[str] = []
        if discovered:
            for pref in preferred_order:
                if pref and pref in discovered and pref not in ordered:
                    ordered.append(pref)
            for mid in discovered:
                if mid not in ordered:
                    ordered.append(mid)
        else:
            for pref in preferred_order:
                if pref and pref not in ordered:
                    ordered.append(pref)

        return ordered[:5]

    @staticmethod
    def _verify_challenge_requirements(
        student_code: str,
        stdout: str,
        task_context: dict | None,
        used_custom_stdin: bool = False,
        hidden_stdout: str | None = None,
    ) -> tuple[bool, list[str], dict]:
        test_summary = {
            "sample_passed": True,
            "hidden_passed": True,
            "has_hidden_test": False,
        }

        if not task_context or not task_context.get("problem_statement"):
            return True, [], test_summary

        issues: list[str] = []
        sample_stdin = (task_context.get("sample_stdin") or "").strip()
        expected_stdout = (task_context.get("expected_stdout") or "").strip()
        hidden_stdin = (task_context.get("hidden_stdin") or "").strip()
        hidden_expected = (task_context.get("hidden_expected_stdout") or "").strip()

        without_comments = re.sub(r"/\*[\s\S]*?\*/", "", student_code or "")
        without_comments = re.sub(r"//.*$", "", without_comments, flags=re.MULTILINE)

        has_cin = bool(
            re.search(r"\b(std::cin|cin|std::getline|getline|scanf)\b", without_comments)
        )
        if sample_stdin and not has_cin:
            test_summary["sample_passed"] = False
            test_summary["hidden_passed"] = False
            issues.append(
                "Use cin >> to read the input values instead of typing fixed numbers or printing plain text only."
            )

        if expected_stdout and not used_custom_stdin:
            sample_ok = _output_matches_allowing_prompts(stdout, expected_stdout)
            test_summary["sample_passed"] = sample_ok
            if not sample_ok:
                actual_preview = " | ".join(_normalize_lines(stdout)) or "(no output)"
                expected_preview = " | ".join(_normalize_lines(expected_stdout))
                issues.append(
                    f"Output got '{actual_preview}', expected '{expected_preview}'. Check your calculation and cout format."
                )

        if hidden_stdin and hidden_expected and not used_custom_stdin and hidden_stdout is not None:
            test_summary["has_hidden_test"] = True
            hidden_ok = _output_matches_allowing_prompts(hidden_stdout, hidden_expected)
            test_summary["hidden_passed"] = hidden_ok
            if not hidden_ok and test_summary["sample_passed"]:
                issues.append(
                    f"Sample passed, but second test ({hidden_stdin}) did not match. Make sure your formula works for any input."
                )

        return len(issues) == 0, issues, test_summary

    async def evaluate_execution(
        self,
        student_code: str,
        stdin_data: str,
        sandbox_result: dict,
        planner_plan: dict,
        rag_chunks: list[dict],
        task_context: dict | None = None,
        used_custom_stdin: bool = False,
        hidden_sandbox_result: dict | None = None,
    ) -> dict:
        api_key = self._get_api_key()
        attempt_number = int(planner_plan.get("attempt_number", 1))
        unlock_full_solution = bool(planner_plan.get("unlock_full_solution", False))
        granularity = planner_plan.get("hint_granularity", "balanced_pedagogical")
        learner_state = planner_plan.get("learner_state") or {}
        pace = str(learner_state.get("learning_pace", "moderate")).lower()

        compiled = bool(sandbox_result.get("compiled", False))
        exit_code = int(sandbox_result.get("exit_code", -1))
        stdout = (sandbox_result.get("stdout") or "")[:3000]
        stderr = (sandbox_result.get("stderr") or "")[:3000]
        hidden_stdout = (
            (hidden_sandbox_result.get("stdout") or "")[:3000]
            if hidden_sandbox_result and hidden_sandbox_result.get("compiled")
            else None
        )

        logic_traps = (
            _detect_common_code_logic_issues(student_code)
            if compiled and exit_code == 0
            else []
        )

        challenge_passed, challenge_issues, test_summary = (
            self._verify_challenge_requirements(
                student_code=student_code,
                stdout=stdout,
                task_context=task_context,
                used_custom_stdin=used_custom_stdin,
                hidden_stdout=hidden_stdout,
            )
            if compiled and exit_code == 0
            else (
                False,
                [],
                {"sample_passed": False, "hidden_passed": False, "has_hidden_test": False},
            )
        )

        combined_issues = list(challenge_issues)
        for trap in logic_traps:
            if trap not in combined_issues:
                combined_issues.append(trap)

        has_logic_problem = bool(
            compiled
            and exit_code == 0
            and ((task_context and not challenge_passed) or len(logic_traps) > 0)
        )

        syllabus_rules = "\n\n".join(
            f"[{c.get('title', 'Syllabus Rule')}]\n{c.get('content', '')[:500]}"
            for c in rag_chunks[:3]
        )

        if api_key and not api_key.startswith("yahan_"):
            llm_response = await self._call_groq_critic(
                api_key=api_key,
                student_code=student_code,
                stdin_data=stdin_data,
                compiled=compiled,
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                attempt_number=attempt_number,
                unlock_full_solution=unlock_full_solution,
                granularity=granularity,
                pace=pace,
                syllabus_rules=syllabus_rules,
                task_context=task_context,
                has_logic_problem=has_logic_problem,
                combined_issues=combined_issues,
                test_summary=test_summary,
            )
            if llm_response is not None:
                return llm_response

        return self._code_aware_local_critique(
            student_code=student_code,
            compiled=compiled,
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            attempt_number=attempt_number,
            unlock_full_solution=unlock_full_solution,
            granularity=granularity,
            pace=pace,
            task_context=task_context,
            has_logic_problem=has_logic_problem,
            combined_issues=combined_issues,
            test_summary=test_summary,
        )

    async def _call_groq_critic(
        self,
        api_key: str,
        student_code: str,
        stdin_data: str,
        compiled: bool,
        exit_code: int,
        stdout: str,
        stderr: str,
        attempt_number: int,
        unlock_full_solution: bool,
        granularity: str,
        pace: str,
        syllabus_rules: str,
        task_context: dict | None,
        has_logic_problem: bool,
        combined_issues: list[str],
        test_summary: dict,
    ) -> dict | None:
        task_block = ""
        if task_context and task_context.get("problem_statement"):
            task_block = (
                "<practice_task>\n"
                f"Title: {task_context.get('title', '')}\n"
                f"Problem: {task_context.get('problem_statement', '')}\n"
                f"Input Format: {task_context.get('input_format', '')}\n"
                f"Expected Output Format: {task_context.get('output_format', '')}\n"
                f"Sample Stdin: {task_context.get('sample_stdin', '')}\n"
                f"Expected Sample Output: {task_context.get('expected_stdout', '')}\n"
                "</practice_task>\n\n"
            )

        spoon_feeding_rule = (
            "Provide short beginner-friendly hints AND put complete C++20 code in 'full_solution_code'."
            if unlock_full_solution
            else (
                f"Attempt {attempt_number} of 3: Do NOT put full code in hints or 'full_solution_code' (set 'full_solution_code' to null). "
                "Keep each hint short (max 15-20 words), plain, and easy for a beginner to understand."
            )
        )

        logic_rule = (
            "LOGIC BUG DETECTED: You MUST set 'status_verdict' to 'needs_revision' (NEVER 'passed') "
            "and point out the logic mistake in simple beginner terms."
            if has_logic_problem
            else ""
        )

        numbered_lines = "\n".join(
            f"{idx + 1}: {line}"
            for idx, line in enumerate(student_code[:12000].splitlines())
        )

        system_prompt = (
            "You are CRAFT's Critic Agent—a simple, beginner-friendly C++20 tutor.\n"
            "Write short, clear, everyday hints that a beginner student immediately understands (no heavy jargon, no ** markdown).\n"
            f"{spoon_feeding_rule}\n"
            f"{logic_rule}\n\n"
            "Return STRICT JSON with these exact keys:\n"
            '- "status_verdict": "passed" | "compilation_error" | "runtime_error" | "needs_revision"\n'
            '- "verdict_title": short headline (3-6 words)\n'
            '- "diagnosis_summary": 1 short sentence\n'
            '- "pedagogical_hints": array of 1 to 2 short, simple beginner hints\n'
            '- "edge_case_review": 1 short sentence or empty string\n'
            '- "code_quality_tips": array of 0 to 1 short tip\n'
            '- "error_tags": array of 1 to 2 short tags\n'
            '- "full_solution_code": null unless unlock_full_solution is true and status_verdict is not "passed"\n\n'
            f"SYLLABUS CONTEXT:\n{syllabus_rules}"
        )

        user_payload = (
            f"{task_block}"
            f"Attempt: {attempt_number}\n"
            f"Compiled: {compiled}, Exit Code: {exit_code}\n"
            f"Detected Logic Issues: {json.dumps(combined_issues)}\n\n"
            f"<student_code>\n{numbered_lines}\n</student_code>\n\n"
            f"<user_stdin>\n{stdin_data[:1500]}\n</user_stdin>\n\n"
            f"<compiler_stderr>\n{stderr}\n</compiler_stderr>\n\n"
            f"<program_stdout>\n{stdout}\n</program_stdout>"
        )

        models_to_try = await self._discover_available_models(api_key)

        for model_name in models_to_try:
            try:
                async with httpx.AsyncClient(timeout=24.0) as client:
                    resp = await client.post(
                        GROQ_CHAT_URL,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model_name,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_payload},
                            ],
                            "temperature": 0.2,
                            "max_tokens": 900,
                            "response_format": {"type": "json_object"},
                        },
                    )
                    if resp.status_code != 200:
                        continue

                    raw = (
                        resp.json()
                        .get("choices", [{}])[0]
                        .get("message", {})
                        .get("content", "{}")
                    )
                    parsed = json.loads(raw)

                    verdict = parsed.get("status_verdict") or (
                        "passed" if compiled and exit_code == 0 else "compilation_error"
                    )
                    if has_logic_problem:
                        verdict = "needs_revision"

                    solution_code = None
                    if unlock_full_solution and verdict != "passed":
                        solution_code = (
                            parsed.get("full_solution_code")
                            or (task_context or {}).get("reference_solution_cpp")
                            or self._build_fallback_fix(student_code)
                        )

                    raw_hints = parsed.get("pedagogical_hints") or combined_issues
                    clean_hints = [
                        _clean_plain_text(h) for h in raw_hints if _clean_plain_text(h)
                    ][:2]
                    if not clean_hints and combined_issues:
                        clean_hints = combined_issues[:2]

                    return {
                        "status_verdict": verdict,
                        "verdict_title": _clean_plain_text(
                            parsed.get("verdict_title")
                            or ("Logic Issue Found" if has_logic_problem else "Tutor Review")
                        ),
                        "diagnosis_summary": _clean_plain_text(
                            parsed.get("diagnosis_summary")
                            or (
                                "Code ran, but there is a logic mistake to check."
                                if has_logic_problem
                                else ""
                            )
                        ),
                        "pedagogical_hints": clean_hints,
                        "edge_case_review": _clean_plain_text(
                            parsed.get("edge_case_review") or ""
                        ),
                        "code_quality_tips": [],
                        "error_tags": parsed.get("error_tags")
                        or (["logic_bug"] if has_logic_problem else ["review"]),
                        "full_solution_code": solution_code,
                        "attempt_number": attempt_number,
                        "solution_unlocked": bool(solution_code),
                        "adapted_pace": pace,
                        "test_summary": test_summary,
                    }
            except Exception:
                continue

        return None

    @staticmethod
    def _build_fallback_fix(student_code: str) -> str:
        fixed_lines: list[str] = []
        for raw_line in (student_code or "").splitlines():
            line = raw_line
            if re.search(r"\b(std::cin|cin)\s*>>", line) and "<<" in line:
                line = re.sub(r"<<\s*(std::endl|endl|'\\n'|\"\\n\")\s*;?", ";", line)
            stripped = line.rstrip()
            if (
                stripped
                and not stripped.endswith((";", "{", "}", ":", ">"))
                and not stripped.lstrip().startswith(("#", "//", "if", "for", "while", "else"))
            ):
                line = f"{stripped};"
            fixed_lines.append(line)

        result = "\n".join(fixed_lines).strip()
        if result:
            return result + "\n"
        return (
            "#include <iostream>\n\n"
            "int main() {\n"
            "    std::cout << \"Hello, CRAFT!\" << '\\n';\n"
            "    return 0;\n"
            "}\n"
        )

    def _code_aware_local_critique(
        self,
        student_code: str,
        compiled: bool,
        exit_code: int,
        stdout: str,
        stderr: str,
        attempt_number: int,
        unlock_full_solution: bool,
        granularity: str,
        pace: str,
        task_context: dict | None = None,
        has_logic_problem: bool = False,
        combined_issues: list[str] | None = None,
        test_summary: dict | None = None,
    ) -> dict:
        combined_issues = combined_issues or []
        test_summary = test_summary or {
            "sample_passed": compiled and exit_code == 0,
            "hidden_passed": compiled and exit_code == 0,
            "has_hidden_test": False,
        }

        unlocked_code = (
            (
                (task_context or {}).get("reference_solution_cpp")
                or self._build_fallback_fix(student_code)
            )
            if unlock_full_solution
            else None
        )

        if not compiled:
            line_match = re.search(r":(\d+):\d+:\s*error:\s*(.+)", stderr)
            err_line = int(line_match.group(1)) if line_match else None
            err_msg = line_match.group(2).strip() if line_match else ""

            if "expected ';'" in err_msg and err_line:
                hints = [f"Add a semicolon ';' at the end of line {max(1, err_line - 1)} or {err_line}."]
            elif "no match for 'operator" in err_msg and err_line:
                hints = [f"Check line {err_line}: use '>>' with cin and '<<' with cout."]
            elif err_line:
                hints = [f"Check line {err_line} for a missing semicolon ';', bracket, or typo."]
            else:
                hints = ["Check for a missing semicolon ';' or bracket."]

            return {
                "status_verdict": "compilation_error",
                "verdict_title": f"Syntax Error on Line {err_line}" if err_line else "Syntax Error",
                "diagnosis_summary": "Code could not compile yet.",
                "pedagogical_hints": hints,
                "edge_case_review": "",
                "code_quality_tips": [],
                "error_tags": ["compilation_error"],
                "full_solution_code": unlocked_code,
                "attempt_number": attempt_number,
                "solution_unlocked": bool(unlocked_code),
                "adapted_pace": pace,
                "test_summary": test_summary,
            }

        if exit_code != 0:
            return {
                "status_verdict": "runtime_error",
                "verdict_title": "Runtime Error",
                "diagnosis_summary": "Program stopped while running.",
                "pedagogical_hints": ["Check your input values and avoid dividing by zero."],
                "edge_case_review": "",
                "code_quality_tips": [],
                "error_tags": ["runtime_error"],
                "full_solution_code": unlocked_code,
                "attempt_number": attempt_number,
                "solution_unlocked": bool(unlocked_code),
                "adapted_pace": pace,
                "test_summary": test_summary,
            }

        if has_logic_problem:
            hints = [_clean_plain_text(x) for x in combined_issues[:2]]
            return {
                "status_verdict": "needs_revision",
                "verdict_title": "Logic Issue Found — Needs Revision",
                "diagnosis_summary": (
                    "Your output does not match the challenge yet."
                    if task_context
                    else "Code ran, but there is a logic mistake in your code."
                ),
                "pedagogical_hints": hints or ["Check your formula and condition logic."],
                "edge_case_review": "",
                "code_quality_tips": [],
                "error_tags": ["logic_bug"],
                "full_solution_code": unlocked_code,
                "attempt_number": attempt_number,
                "solution_unlocked": bool(unlocked_code),
                "adapted_pace": pace,
                "test_summary": test_summary,
            }

        return {
            "status_verdict": "passed",
            "verdict_title": "Challenge Passed!" if task_context else "Ran Successfully",
            "diagnosis_summary": "Your output matches the expected result.",
            "pedagogical_hints": ["Clean job! Your logic and output are right."],
            "edge_case_review": "",
            "code_quality_tips": [],
            "error_tags": ["clean_execution"],
            "full_solution_code": None,
            "attempt_number": attempt_number,
            "solution_unlocked": False,
            "adapted_pace": pace,
            "test_summary": test_summary,
        }


critic_agent = CriticAgent()