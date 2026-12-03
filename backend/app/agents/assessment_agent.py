from typing import Any


class AssessmentAgent:
    """
    Assessment Agent (4th Core Agent in CRAFT):
    Aggregates longitudinal diagnostic error tags from Critic Agent workspace reviews
    to inform adaptive chapter assessments (Module 9).
    """

    def summarize_diagnostic_profile(
        self, submissions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        tag_counts: dict[str, int] = {}
        total_runs = len(submissions)
        passed_runs = 0

        for sub in submissions:
            if sub.get("status_verdict") == "passed":
                passed_runs += 1
            for tag in sub.get("error_tags", []):
                if tag and tag != "clean_execution":
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1

        sorted_weaknesses = sorted(
            tag_counts.items(), key=lambda item: item[1], reverse=True
        )
        return {
            "agent": "Assessment Agent",
            "total_workspace_runs": total_runs,
            "passed_runs": passed_runs,
            "recurring_error_tags": [
                {"tag": tag, "count": count} for tag, count in sorted_weaknesses[:5]
            ],
        }


assessment_agent = AssessmentAgent()