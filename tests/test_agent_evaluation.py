import unittest

from backend.agents.evaluation import evaluate_mission, summarize_evaluations


class AgentEvaluationTests(unittest.TestCase):
    def _mission(self, decision="concur", human=False, citation=True):
        turn_one = {
            "agent_id": "lab", "assessment": "Se revisa H24-LAB-02 y se comprueba la muestra.",
            "recommendation": "Escalar la demora con H24-LAB-02.",
            "tool_calls": [{"tool": "search_protocols", "output": {"results": [{"chunk_id": "H24-LAB-02"}]}}],
            "protocol_sources": [{"chunk_id": "H24-LAB-02"}],
        }
        if not citation:
            turn_one["assessment"] = "Se revisa la muestra."
            turn_one["recommendation"] = "Escalar la demora."
        return {
            "turns": [turn_one, {
                "agent_id": "nurse", "assessment": "Contraste operativo.",
                "recommendation": "Mantener seguimiento.",
                "tool_calls": [{"tool": "inspect_department_load", "output": {"queued": 1}}],
            }],
            "review": {"decision": decision, "requires_human_review": human, "rounds": 2 if decision == "challenge" else 1},
            "synthesis": {"recommendation": "Verificar el resultado y documentar el escalado."},
        }

    def test_consistent_mission_gets_full_checklist_score(self):
        result = evaluate_mission(self._mission())
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["label"], "Consistente")
        self.assertEqual(result["source_citation_rate"], 1.0)

    def test_challenge_requires_human_review(self):
        good = evaluate_mission(self._mission("challenge", human=True))
        bad = evaluate_mission(self._mission("challenge", human=False))
        self.assertEqual(good["score"], 100)
        self.assertLess(bad["score"], good["score"])

    def test_summary_aggregates_scores_and_rounds(self):
        missions = [
            {"result": {"evaluation": evaluate_mission(self._mission())}},
            {"result": {"evaluation": evaluate_mission(self._mission("challenge", human=True))}},
        ]
        summary = summarize_evaluations(missions)
        self.assertEqual(summary["mission_count"], 2)
        self.assertEqual(summary["average_score"], 100)
        self.assertEqual(summary["second_round_rate"], 0.5)


if __name__ == "__main__":
    unittest.main()
