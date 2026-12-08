import json
import os
from pathlib import Path
import re
import httpx
from dotenv import load_dotenv
from app.agents.planner_agent import infer_learner_level

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"

EXCLUDED_MODEL_KEYWORDS = (
    "whisper", "tts", "guard", "safeguard", "embed", "moderation", "vision",
)


def _clean_plain_text(raw: str) -> str:
    txt = str(raw or "")
    txt = re.sub(r"```[\s\S]*?```", "", txt)
    txt = re.sub(r"\\text\{([^}]*)\}", r"\1", txt)
    txt = re.sub(r"\*\*([^*]+)\*\*", r"\1", txt)
    txt = re.sub(r"`([^`]+)`", r"\1", txt)
    txt = txt.replace("**", "").replace("##", "")
    return re.sub(r"\s+", " ", txt).strip()


def _clean_code_block(raw_code: str | None) -> str:
    if not raw_code or not isinstance(raw_code, str):
        return ""
    cleaned = raw_code.strip()
    if cleaned.lower() in ("null", "none", "n/a"):
        return ""
    cleaned = re.sub(r"^```[a-zA-Z0-9_+-]*\s*\n?", "", cleaned)
    cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    return cleaned.strip()


def _codes_are_equivalent(code_a: str, code_b: str) -> bool:
    norm_a = re.sub(r"\s+", "", code_a or "")
    norm_b = re.sub(r"\s+", "", code_b or "")
    return bool(norm_a) and norm_a == norm_b


def _strip_br_tags(text: str) -> str:
    return re.sub(r"<br\s*/?>", "\n", text or "", flags=re.IGNORECASE)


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


def _after_top_level_comma(expr: str) -> str | None:
    paren = 0
    bracket = 0
    for i, ch in enumerate(expr):
        if ch == "(":
            paren += 1
        elif ch == ")" and paren > 0:
            paren -= 1
        elif ch == "[":
            bracket += 1
        elif ch == "]" and bracket > 0:
            bracket -= 1
        elif ch == "," and paren == 0 and bracket == 0:
            return expr[i + 1:].strip()
    return None


def _detect_common_code_logic_issues(student_code: str) -> list[str]:
    without_comments = re.sub(r"/\*[\s\S]*?\*/", "", student_code or "")
    without_comments = re.sub(r"//.*$", "", without_comments, flags=re.MULTILINE)
    lines = without_comments.splitlines()
    issues: list[str] = []

    declared_uninit: dict[str, int] = {}
    initialized_vars: set[str] = set()

    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        cin_stmt = re.match(r"^(?:std::)?cin\s*>>([^;]+);", stripped)
        if cin_stmt:
            after_comma = _after_top_level_comma(cin_stmt.group(1))
            if after_comma:
                m_skip = re.match(r"^([a-zA-Z_]\w*)", after_comma)
                skipped_var = m_skip.group(1) if m_skip else "the next variable"
                issues.append(
                    f"Line {idx}: Using a comma ',' in std::cin only reads the first variable and leaves '{skipped_var}' uninitialized. Chain '>>' for each variable instead."
                )

        cout_stmt = re.match(r"^(?:std::)?cout\s*<<([^;]+);", stripped)
        if cout_stmt and _after_top_level_comma(cout_stmt.group(1)):
            issues.append(
                f"Line {idx}: Using a comma ',' in std::cout does not print the value after the comma. Chain '<<' for each output item."
            )

        if_match = re.match(r"^if\s*\((.+)\)", stripped)
        if if_match:
            cond = if_match.group(1)
            if re.search(r"(?<![=!<>])=(?!=)", cond):
                issues.append(
                    f"Line {idx}: Your 'if' condition uses single '=' (assignment) instead of '==' (comparison)."
                )

        if re.search(
            r"(?<!\()\b[a-zA-Z_]\w*\s*[+-]\s*[a-zA-Z_]\w*\s*/\s*[a-zA-Z_0-9.]+",
            stripped,
        ):
            issues.append(
                f"Line {idx}: Check operator precedence — group the addition/subtraction in parentheses before dividing."
            )

        decl_match = re.match(
            r"^(?:const\s+)?(?:(?:signed|unsigned|short|long)\s+)*(?:int|long|short|char|float|double|bool)\s+([^;]+);",
            stripped,
        )
        if decl_match and "(" not in stripped:
            for part in decl_match.group(1).split(","):
                token = part.strip()
                if not token or "[" in token or "*" in token:
                    continue
                if "=" in token or "{" in token:
                    var_name = re.split(r"[={]", token)[0].strip()
                    if re.match(r"^[a-zA-Z_]\w*$", var_name):
                        initialized_vars.add(var_name)
                elif re.match(r"^[a-zA-Z_]\w*$", token):
                    declared_uninit.setdefault(token, idx)

        if re.search(r"\b(?:std::)?cin\b", stripped) and ">>" in stripped:
            for seg in stripped.split(">>")[1:]:
                m_var = re.match(r"\s*([a-zA-Z_]\w*)", seg)
                if m_var:
                    initialized_vars.add(m_var.group(1))

        getline_match = re.search(
            r"\b(?:std::)?getline\s*\([^,]+,\s*([a-zA-Z_]\w*)", stripped
        )
        if getline_match:
            initialized_vars.add(getline_match.group(1))

        assign_match = re.match(r"^([a-zA-Z_]\w*)\s*(?:\+|-|\*|/|%)?=", stripped)
        if assign_match:
            initialized_vars.add(assign_match.group(1))

    if not issues:
        for var_name, decl_line in declared_uninit.items():
            if var_name not in initialized_vars:
                used_later = any(
                    re.search(rf"\b{re.escape(var_name)}\b", l)
                    for l in lines[decl_line:]
                )
                if used_later:
                    issues.append(
                        f"Line {decl_line}: Variable '{var_name}' is declared without an initial value and is never read via std::cin or assigned before use, causing garbage output."
                    )
                    break

    return issues[:2]


def _build_level_aware_hint_instruction(level: str, hint_scaffolding: str) -> str:
    """Build hint guidance without accidentally making every beginner hint overly direct."""
    level = str(level or "beginner").strip().lower()
    hint_scaffolding = str(hint_scaffolding or "moderate").strip().lower()

    if level == "beginner":
        if hint_scaffolding == "high":
            return (
                "HINT STYLE FOR BEGINNER (HIGH SUPPORT): Identify the exact line when evidence allows, "
                "explain the relevant concept in simple language, and suggest one concrete check. "
                "Do not write the corrected statement or solution inside hints. Max 2 hints, each under 40 words."
            )
        if hint_scaffolding == "low":
            return (
                "HINT STYLE FOR BEGINNER (LOW SUPPORT): Give a short clue naming the relevant line "
                "or concept, then ask one guiding question. Do not explain the fix. Max 2 hints, each under 25 words."
            )
        return (
            "HINT STYLE FOR BEGINNER (MODERATE SUPPORT): Use a guided Socratic hint. "
            "When evidence allows, identify the exact line or expression; explain the relevant C++ concept "
            "in simple language; then give one practical thing to inspect or one guiding question. "
            "Do not provide corrected code inside hints. Max 2 hints, each under 35 words."
        )

    if level == "intermediate":
        return (
            "HINT STYLE FOR INTERMEDIATE: Point to the exact line or expression when evidence allows, "
            "name the relevant concept, and ask a reasoning question. Do not give corrected code in hints. "
            "Max 2 hints, each under 30 words."
        )
    return (
        "HINT STYLE FOR ADVANCED: Give only the supported error category and general code area, "
        "then ask a concise reasoning question. Do not reveal the fix in hints. Provide 1 hint under 20 words."
    )


def _validate_pedagogical_hints(
    hints: list[str],
    student_code: str,
    stderr: str,
    combined_issues: list[str] | None = None,
    max_hints: int = 2,
) -> list[str]:
    """Remove vague or unsupported hints while preserving evidence-based guidance."""
    combined_issues = combined_issues or []
    code_line_count = max(1, len((student_code or "").splitlines()))
    compiler_evidence = (stderr or "").lower()
    spelling_is_supported = any(
        marker in compiler_evidence
        for marker in (
            "was not declared", "not declared in this scope", "undeclared identifier",
            "did you mean", "no member named", "no such member",
        )
    ) or any("spell" in str(issue).lower() or "undeclared" in str(issue).lower() for issue in combined_issues)

    vague_patterns = (
        r"^check your code[.! ]*$",
        r"^check the syntax[.! ]*$",
        r"^check spelling[.! ]*$",
        r"^check variable spelling[.! ]*$",
        r"^look for errors[.! ]*$",
        r"^review your program[.! ]*$",
    )

    validated: list[str] = []
    for raw_hint in hints or []:
        hint = _clean_plain_text(raw_hint)
        if not hint:
            continue
        if any(re.fullmatch(pattern, hint, flags=re.IGNORECASE) for pattern in vague_patterns):
            continue

        line_numbers = [int(n) for n in re.findall(r"\bline\s+(\d+)\b", hint, flags=re.IGNORECASE)]
        if line_numbers and any(n < 1 or n > code_line_count for n in line_numbers):
            continue

        if re.search(r"\bspell(?:ing|ed)?\b", hint, flags=re.IGNORECASE) and not spelling_is_supported:
            continue

        if hint not in validated:
            validated.append(hint)
        if len(validated) >= max_hints:
            break

    if validated:
        return validated

    for issue in combined_issues:
        clean_issue = _clean_plain_text(issue)
        if clean_issue and clean_issue not in validated:
            validated.append(clean_issue)
        if len(validated) >= max_hints:
            break
    return validated


class CriticAgent:
    """
    Critic Agent (The Socratic Debugger):
    - Analyzes raw compiler and runtime logs alongside student C++20 code.
    - Adapts Socratic hint granularity to the student's 3-tier level ('beginner', 'intermediate', 'advanced').
    - Unlocks a complete, question-aligned C++20 reference solution on Attempt 3+.
    """

    def _get_api_key(self) -> str:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        return (os.getenv("GROQ_API_KEY") or "").strip().strip('"').strip("'")

    async def _discover_available_models(self, api_key: str) -> list[str]:
        load_dotenv(dotenv_path=BACKEND_DIR / ".env", override=True)
        configured = (os.getenv("GROQ_MODEL") or "").strip().strip('"').strip("'")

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

    def build_ask_debug_messages(
        self,
        original_query: str,
        plan: dict,
        chunks: list[dict],
        chat_history: list[dict],
        session_language: str,
        learner_state: dict | None = None,
    ) -> list[dict[str, str]]:
        learner_state = learner_state or {}
        level = plan.get("inferred_level") or infer_learner_level(learner_state)
        hint_scaffolding = str(
            plan.get("hint_scaffolding")
            or learner_state.get("hint_scaffolding", "moderate")
        ).lower()

        context_blocks = [
            f"[Syllabus Reference {i}: {ch.get('title', 'Curriculum')}]\n{ch.get('content', '')}"
            for i, ch in enumerate(chunks[:3], start=1)
        ]
        grounded_context = "\n\n---\n\n".join(context_blocks)
        static_traps = _detect_common_code_logic_issues(original_query)
        traps_note = (
            f"\nStatic Pre-Check Findings: {json.dumps(static_traps)}\n"
            if static_traps
            else ""
        )

        hint_instruction = _build_level_aware_hint_instruction(level, hint_scaffolding)

        system_prompt = (
            "You are CRAFT's Critic Agent (The Socratic Debugger).\n"
            "STRICT SOCRATIC GUARDRAIL: Do NOT give the student a full corrected C++ program (no spoon-feeding). "
            "Guide them with hints pointing to the exact line or logic rule so they fix it themselves.\n"
            "NEVER use raw HTML tags like `<br>` or `<b>`, and NEVER begin with meta-announcements.\n"
            f"{hint_instruction}\n"
            "HINT QUALITY RULES: Every hint must be grounded in the student's code, detected findings, or retrieved syllabus. "
            "Avoid generic feedback such as 'check spelling' or 'check syntax'. Mention spelling only when the code/compiler evidence supports an identifier typo. "
            "Prefer a focused location, the relevant C++ concept, and one practical next debugging action. "
            "If the cause is uncertain, do not guess; explain what is known and ask the student to inspect a specific available clue. "
            "Keep syntax, runtime, and logic issues distinct. Do not provide corrected code.\n"
            f"**Structure:** {plan['structure_hint']}\n"
            f"**Language & Adaptation:** {plan['adaptation_directive']}\n"
            f"{traps_note}\n"
            f"RETRIEVED SYLLABUS CONTEXT:\n{grounded_context}"
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        recent_turns = chat_history[-4:]
        for idx, turn in enumerate(recent_turns):
            role = turn.get("role")
            content = _strip_br_tags((turn.get("content") or "").strip())
            if role in ("user", "assistant") and content:
                is_latest_turn = idx == len(recent_turns) - 1
                limit = 3600 if is_latest_turn else 1600
                messages.append({"role": role, "content": content[-limit:]})

        user_msg_content = original_query.strip()
        if session_language == "Roman Urdu":
            user_msg_content = f"{user_msg_content}\n(Reply strictly in Roman Urdu)"

        messages.append({"role": "user", "content": user_msg_content})
        return messages

    @staticmethod
    def _verify_challenge_requirements(
        student_code: str,
        stdout: str,
        task_context: dict | None,
        used_custom_stdin: bool = False,
        hidden_stdout: str | None = None,
        has_specific_code_trap: bool = False,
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
                "Read input values dynamically from standard input instead of hardcoding fixed numbers."
            )

        if expected_stdout and not used_custom_stdin:
            sample_ok = _output_matches_allowing_prompts(stdout, expected_stdout)
            test_summary["sample_passed"] = sample_ok
            if not sample_ok and not has_specific_code_trap:
                actual_preview = " | ".join(_normalize_lines(stdout)) or "(no output)"
                expected_preview = " | ".join(_normalize_lines(expected_stdout))
                issues.append(
                    f"Output was '{actual_preview}' instead of '{expected_preview}'. Trace each variable from input through your calculation."
                )

        if hidden_stdin and hidden_expected and not used_custom_stdin and hidden_stdout is not None:
            test_summary["has_hidden_test"] = True
            hidden_ok = _output_matches_allowing_prompts(hidden_stdout, hidden_expected)
            test_summary["hidden_passed"] = hidden_ok
            if not hidden_ok and test_summary["sample_passed"] and not has_specific_code_trap:
                issues.append(
                    f"Sample passed, but hidden edge test ({hidden_stdin}) failed. Ensure your logic generalizes to any valid input."
                )

        return (
            test_summary["sample_passed"] and test_summary["hidden_passed"] and len(issues) == 0,
            issues,
            test_summary,
        )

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
        level = planner_plan.get("inferred_level") or infer_learner_level(learner_state)
        hint_scaffolding = str(learner_state.get("hint_scaffolding", "moderate")).lower()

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
                has_specific_code_trap=len(logic_traps) > 0,
            )
            if compiled and exit_code == 0
            else (
                False,
                [],
                {"sample_passed": False, "hidden_passed": False, "has_hidden_test": False},
            )
        )

        combined_issues = list(logic_traps)
        for issue in challenge_issues:
            if issue not in combined_issues:
                combined_issues.append(issue)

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
                level=level,
                hint_scaffolding=hint_scaffolding,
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
            level=level,
            task_context=task_context,
            has_logic_problem=has_logic_problem,
            combined_issues=combined_issues,
            test_summary=test_summary,
        )

    async def _generate_reference_solution_for_question(
        self,
        api_key: str,
        models_to_try: list[str],
        student_code: str,
        task_context: dict | None,
        diagnosis_summary: str,
    ) -> str:
        """
        Generates a complete, compilable C++20 reference solution strictly aligned
        with the stated question/goal when Attempt 3+ unlocks the solution.
        """
        question_text = (task_context or {}).get("problem_statement", "").strip()
        input_fmt = (task_context or {}).get("input_format", "").strip()
        output_fmt = (task_context or {}).get("output_format", "").strip()
        sample_in = (task_context or {}).get("sample_stdin", "").strip()
        expected_out = (task_context or {}).get("expected_stdout", "").strip()

        prompt_parts = [
            "Write a complete, clean, compilable C++20 solution program.",
            f"Question / Goal: {question_text}"
            if question_text
            else "Infer the intended task from the student's code and fix all syntax, runtime, and logical errors.",
        ]
        if input_fmt:
            prompt_parts.append(f"Input Format: {input_fmt}")
        if output_fmt:
            prompt_parts.append(f"Output Format: {output_fmt}")
        if sample_in:
            prompt_parts.append(f"Sample Input: {sample_in}")
        if expected_out:
            prompt_parts.append(f"Expected Output: {expected_out}")
        if diagnosis_summary:
            prompt_parts.append(f"Bug to resolve: {diagnosis_summary}")

        prompt_parts.append(
            f"Student's attempt (for variable/style reference only — DO NOT repeat its bugs):\n{student_code[:4000]}"
        )
        prompt_parts.append(
            'Return STRICT JSON: {"full_solution_code": "<complete C++20 code>"}'
        )

        for model_name in models_to_try[:3]:
            try:
                async with httpx.AsyncClient(timeout=20.0) as client:
                    resp = await client.post(
                        GROQ_CHAT_URL,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model_name,
                            "messages": [
                                {
                                    "role": "system",
                                    "content": (
                                        "You are an expert C++20 instructor. Output ONLY valid JSON containing "
                                        "'full_solution_code' with a complete, working C++20 program that solves "
                                        "the given question/goal accurately."
                                    ),
                                },
                                {"role": "user", "content": "\n\n".join(prompt_parts)},
                            ],
                            "temperature": 0.15,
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
                    candidate = _clean_code_block(json.loads(raw).get("full_solution_code"))
                    if candidate and not _codes_are_equivalent(candidate, student_code):
                        return candidate
            except Exception:
                continue

        return ""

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
        level: str = "beginner",
        hint_scaffolding: str = "moderate",
        syllabus_rules: str = "",
        task_context: dict | None = None,
        has_logic_problem: bool = False,
        combined_issues: list[str] | None = None,
        test_summary: dict | None = None,
    ) -> dict | None:
        combined_issues = combined_issues or []
        test_summary = test_summary or {}

        has_question = bool(task_context and task_context.get("problem_statement"))
        task_block = ""
        if has_question:
            task_block = (
                "<practice_task>\n"
                f"Title: {task_context.get('title', '')}\n"
                f"Question / Goal: {task_context.get('problem_statement', '')}\n"
                f"Input Format: {task_context.get('input_format', '')}\n"
                f"Expected Output Format: {task_context.get('output_format', '')}\n"
                f"Sample Stdin: {task_context.get('sample_stdin', '')}\n"
                f"Expected Sample Output: {task_context.get('expected_stdout', '')}\n"
                "</practice_task>\n\n"
            )

        spoon_feeding_rule = (
            "SOCRATIC GUARDRAIL (STRICT): Never write corrected C++ code lines inside 'diagnosis_summary' or 'pedagogical_hints'. "
            "Inspect EVERY line of <student_code> to pinpoint the TRUE root-cause line."
        )

        question_verification_rule = (
            "QUESTION & GOAL VERIFICATION: Verify whether <student_code> and <program_stdout> completely and accurately solve "
            "the Question / Goal in <practice_task>. If the code uses the wrong arithmetic/logical operator, misses edge cases, "
            "or produces output that does not satisfy the Question / Goal, you MUST set 'status_verdict' to 'needs_revision' (NEVER 'passed')."
            if has_question
            else ""
        )

        logic_rule = (
            "LOGIC BUG DETECTED: You MUST set 'status_verdict' to 'needs_revision' (NEVER 'passed') "
            "and guide the student directly to the exact faulty line."
            if has_logic_problem
            else ""
        )

        if unlock_full_solution:
            solution_schema_line = (
                '- "full_solution_code": string containing a COMPLETE, clean, compilable C++20 program that accurately solves '
                "the Question / Goal in <practice_task> (or fixes all syntax, runtime, and logical bugs according to the program's "
                "intended purpose if no Question / Goal is given). Must NOT be identical to the buggy <student_code>. Set to null ONLY if status_verdict is 'passed'.\n\n"
            )
        else:
            solution_schema_line = '- "full_solution_code": null\n\n'

        hint_instruction = _build_level_aware_hint_instruction(level, hint_scaffolding)
        max_hints = 1 if level == "advanced" else 2

        numbered_lines = "\n".join(
            f"{idx + 1}: {line}"
            for idx, line in enumerate(student_code[:12000].splitlines())
        )

        system_prompt = (
            "You are CRAFT's Critic Agent (The Socratic Debugger) — a C++20 tutor.\n"
            "Analyze raw compiler/runtime logs and every line of student code to provide accurate Socratic hints without code spoon-feeding.\n"
            f"{spoon_feeding_rule}\n"
            f"{question_verification_rule}\n"
            f"{logic_rule}\n"
            f"{hint_instruction}\n\n"
            "HINT QUALITY CONTRACT (MANDATORY):\n"
            "1. Every hint must be grounded in the supplied student code, compiler/runtime output, test results, or detected logic findings. Never invent an error.\n"
            "2. Prefer this sequence in each hint: (a) precise line/expression when reliably known, (b) the relevant C++ concept, (c) one concrete inspection step or guiding question.\n"
            "3. Do not use vague feedback such as 'check spelling', 'check your syntax', 'review your code', or 'look for mistakes'. Name the specific evidence and location instead.\n"
            "4. Mention a spelling/identifier typo ONLY when compiler diagnostics or a reliable code comparison supports it (for example, an undeclared identifier or a compiler 'did you mean' message).\n"
            "5. If the exact cause is uncertain, say what the available evidence establishes and ask the student to inspect a focused area; do not guess a cause.\n"
            "6. Keep compilation errors, runtime errors, and logic/output mismatches distinct. Do not suggest unrelated causes such as division by zero without supporting evidence.\n"
            "7. Use the learner-level style above. For beginner moderate support, explain the concept simply and provide one next debugging action, but never write the corrected line inside hints.\n"
            "8. Each hint must be actionable and non-repetitive. Do not add generic spelling or formatting advice as filler.\n\n"
            "Return STRICT JSON with these exact keys:\n"
            '- "status_verdict": "passed" | "compilation_error" | "runtime_error" | "needs_revision"\n'
            '- "verdict_title": short headline (3-6 words)\n'
            '- "diagnosis_summary": 1 short plain sentence identifying the exact issue without code\n'
            '- "pedagogical_hints": array of 1 to 2 short Socratic hints (level-appropriate, NO C++ code)\n'
            '- "edge_case_review": 1 short sentence or empty string\n'
            '- "code_quality_tips": array of 0 to 1 short tip\n'
            '- "error_tags": array of 1 to 2 short tags\n'
            f"{solution_schema_line}"
            f"SYLLABUS CONTEXT:\n{syllabus_rules}"
        )

        user_payload = (
            f"{task_block}"
            f"Attempt: {attempt_number}, Unlock Reference Solution: {unlock_full_solution}, "
            f"Hint Granularity: {granularity}, User Level: {level}\n"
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
                            "max_tokens": 1400 if unlock_full_solution else 900,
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

                    diagnosis_text = _clean_plain_text(
                        parsed.get("diagnosis_summary")
                        or (
                            "Code ran, but review the logic issue highlighted below."
                            if has_logic_problem
                            else ""
                        )
                    )

                    solution_code = None
                    if unlock_full_solution and verdict != "passed":
                        preset_ref = _clean_code_block(
                            (task_context or {}).get("reference_solution_cpp")
                        )
                        llm_ref = _clean_code_block(parsed.get("full_solution_code"))

                        if preset_ref and not _codes_are_equivalent(preset_ref, student_code):
                            solution_code = preset_ref
                        elif llm_ref and not _codes_are_equivalent(llm_ref, student_code):
                            solution_code = llm_ref
                        else:
                            regenerated = await self._generate_reference_solution_for_question(
                                api_key=api_key,
                                models_to_try=models_to_try,
                                student_code=student_code,
                                task_context=task_context,
                                diagnosis_summary=diagnosis_text,
                            )
                            solution_code = (
                                regenerated
                                or preset_ref
                                or llm_ref
                                or self._build_fallback_fix(student_code)
                            )

                    raw_hints = parsed.get("pedagogical_hints") or []
                    clean_hints = _validate_pedagogical_hints(
                        hints=raw_hints,
                        student_code=student_code,
                        stderr=stderr,
                        combined_issues=combined_issues,
                        max_hints=max_hints,
                    )

                    return {
                        "status_verdict": verdict,
                        "verdict_title": _clean_plain_text(
                            parsed.get("verdict_title")
                            or ("Logic Issue Found" if has_logic_problem else "Socratic Review")
                        ),
                        "diagnosis_summary": diagnosis_text,
                        "pedagogical_hints": clean_hints,
                        "edge_case_review": _clean_plain_text(parsed.get("edge_case_review") or ""),
                        "code_quality_tips": [],
                        "error_tags": parsed.get("error_tags")
                        or (["logic_bug"] if has_logic_problem else ["review"]),
                        "full_solution_code": solution_code,
                        "attempt_number": attempt_number,
                        "solution_unlocked": bool(solution_code),
                        "adapted_pace": pace,
                        "adapted_level": level,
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
        level: str = "beginner",
        task_context: dict | None = None,
        has_logic_problem: bool = False,
        combined_issues: list[str] | None = None,
        test_summary: dict | None = None,
    ) -> dict:
        combined_issues = combined_issues or []
        max_hints = 1 if level == "advanced" else 2
        test_summary = test_summary or {
            "sample_passed": compiled and exit_code == 0,
            "hidden_passed": compiled and exit_code == 0,
            "has_hidden_test": False,
        }

        unlocked_code = (
            (
                _clean_code_block((task_context or {}).get("reference_solution_cpp"))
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
                hints = [
                    f"Look closely at the end of line {max(1, err_line - 1)} or {err_line} — did you terminate the statement with a semicolon?"
                ]
            elif "no match for 'operator" in err_msg and err_line:
                hints = [
                    f"Inspect the stream arrows on line {err_line} — which direction does data flow for input versus output?"
                ]
            elif err_line and any(token in err_msg.lower() for token in ("was not declared", "not declared in this scope", "undeclared identifier")):
                hints = [
                    f"The compiler cannot find an identifier used near line {err_line}. Compare its spelling with the declaration and check whether it is in scope."
                ]
            elif err_line and "expected '}'" in err_msg:
                hints = [f"The compiler expected a closing brace near line {err_line}. Trace the opening and closing braces of the surrounding block."]
            elif err_line and "expected '('" in err_msg:
                hints = [f"The compiler expected an opening parenthesis near line {err_line}. Check the syntax immediately before the reported location."]
            elif err_line:
                hints = [
                    f"The compiler reports: {err_msg}. Inspect the expression or statement on line {err_line} and compare it with the required C++ syntax."
                ]
            else:
                hints = [
                    "The compiler output does not identify a reliable line. Read the first error message and inspect the statement it references before changing unrelated code."
                ]

            return {
                "status_verdict": "compilation_error",
                "verdict_title": f"Syntax Issue on Line {err_line}" if err_line else "Syntax Issue",
                "diagnosis_summary": "The compiler stopped before running your program.",
                "pedagogical_hints": hints[:max_hints],
                "edge_case_review": "",
                "code_quality_tips": [],
                "error_tags": ["compilation_error"],
                "full_solution_code": unlocked_code,
                "attempt_number": attempt_number,
                "solution_unlocked": bool(unlocked_code),
                "adapted_pace": pace,
                "adapted_level": level,
                "test_summary": test_summary,
            }

        if exit_code != 0:
            return {
                "status_verdict": "runtime_error",
                "verdict_title": "Runtime Issue",
                "diagnosis_summary": "Program terminated unexpectedly during execution.",
                "pedagogical_hints": [
                    "The program compiled but terminated while running. Check the last operation reached and the input values used immediately before termination; use the runtime message if one is available."
                ][:max_hints],
                "edge_case_review": "",
                "code_quality_tips": [],
                "error_tags": ["runtime_error"],
                "full_solution_code": unlocked_code,
                "attempt_number": attempt_number,
                "solution_unlocked": bool(unlocked_code),
                "adapted_pace": pace,
                "adapted_level": level,
                "test_summary": test_summary,
            }

        if has_logic_problem:
            hints = [_clean_plain_text(x) for x in combined_issues[:max_hints]]
            return {
                "status_verdict": "needs_revision",
                "verdict_title": "Logic Issue Found — Needs Revision",
                "diagnosis_summary": (
                    "Your output does not match the expected challenge result yet."
                    if task_context
                    else "Code compiled, but check the logic issue highlighted below."
                ),
                "pedagogical_hints": hints or ["Trace your input variables and calculation logic step by step."],
                "edge_case_review": "",
                "code_quality_tips": [],
                "error_tags": ["logic_bug"],
                "full_solution_code": unlocked_code,
                "attempt_number": attempt_number,
                "solution_unlocked": bool(unlocked_code),
                "adapted_pace": pace,
                "adapted_level": level,
                "test_summary": test_summary,
            }

        return {
            "status_verdict": "passed",
            "verdict_title": "Challenge Passed!" if task_context else "Ran Successfully",
            "diagnosis_summary": "Execution verified and output matches expected behavior.",
            "pedagogical_hints": ["Well done! Your logic and output are verified."],
            "edge_case_review": "",
            "code_quality_tips": [],
            "error_tags": ["clean_execution"],
            "full_solution_code": None,
            "attempt_number": attempt_number,
            "solution_unlocked": False,
            "adapted_pace": pace,
            "adapted_level": level,
            "test_summary": test_summary,
        }


critic_agent = CriticAgent()