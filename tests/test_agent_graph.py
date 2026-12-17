import unittest

from backend.agents.graph import LANGGRAPH_AVAILABLE, HumanApprovalGraph, AgentRuntime, HospitalAgentGraph


@unittest.skipUnless(LANGGRAPH_AVAILABLE, "LangGraph dependencies are not installed in this runtime")
class LangGraphTests(unittest.TestCase):
    def test_specialist_workflow_runs(self):
        graph = HospitalAgentGraph(AgentRuntime())
        result = graph.run("admission", "Registrar un ingreso sintético", {"patient_id": "P-TEST"})
        self.assertTrue(result.get("notes"))
        self.assertEqual(result.get("route"), "admissions")
        self.assertTrue(result.get("result", {}).get("approved_by_audit"))

    def test_human_approval_interrupt_and_resume(self):
        graph = HumanApprovalGraph()
        approval = {"id": "APR-TEST", "title": "Test approval", "description": "Aprobar o rechazar."}
        paused = graph.request("thread-test", approval)
        self.assertIn("__interrupt__", paused)
        resumed = graph.resume("thread-test", "approve", "Test")
        self.assertEqual(resumed.get("outcome"), "approved")


class AgentCollaborationFallbackTests(unittest.TestCase):
    def test_graph_returns_directed_handoffs_and_peer_review(self):
        runtime = AgentRuntime()
        runtime.mode = "deterministic"
        runtime._checked = True
        graph = HospitalAgentGraph(runtime)
        result = graph.run("incident_bed_capacity", "Revisar capacidad de camas", {
            "incident_type": "bed_capacity", "force_disagreement": True,
            "agent_memory": {"tasks_completed": 2, "last_topic": "admission"},
        })
        self.assertEqual(result.get("route"), "admissions")
        self.assertEqual(result.get("review", {}).get("decision"), "challenge")
        self.assertTrue(result.get("result", {}).get("requires_human_review"))
        self.assertTrue(any(item["sender"] == "admissions" and item["recipient"] == "nurse"
                            for item in result.get("handoffs", [])))
        self.assertTrue(any(item["sender"] == "nurse" and item["recipient"] == "supervisor"
                            for item in result.get("handoffs", [])))


if __name__ == "__main__":
    unittest.main()

class ApprovalLifecycleTests(unittest.TestCase):
    def test_close_waits_for_checkpoint_writer(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import Mock,patch
        with patch('backend.agents.graph.LANGGRAPH_AVAILABLE',False):
            gate=HumanApprovalGraph()
        started,release,closing=threading.Event(),threading.Event(),threading.Event()
        def write(*args,**kwargs):
            started.set()
            release.wait(3)
        gate.graph=Mock()
        gate.graph.invoke.side_effect=write
        stack=gate._checkpointer_stack=Mock()
        def close():
            closing.set()
            gate.close()
        with ThreadPoolExecutor(2) as pool:
            worker=pool.submit(gate.request,'thread',dict(id='x',title='test',description='test'))
            self.assertTrue(started.wait(2))
            shutdown=pool.submit(close)
            self.assertTrue(closing.wait(2))
            try:
                self.assertFalse(shutdown.done())
                stack.close.assert_not_called()
            finally:
                release.set()
            worker.result()
            shutdown.result()
        stack.close.assert_called_once()
        self.assertFalse(gate.available)
