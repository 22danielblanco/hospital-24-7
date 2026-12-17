import tempfile
import unittest
from pathlib import Path

from backend.agents.graph import AgentRuntime, HospitalAgentGraph
from backend.agents.knowledge import ProtocolKnowledgeBase
from backend.agents.workbench import AgentCouncilGraph, AgentToolbox


class EmbeddedProtocolRAGTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.kb = ProtocolKnowledgeBase(Path(self.tmp.name) / "rag.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_seeded_index_is_small_and_embedded(self):
        stats = self.kb.stats()
        self.assertEqual(stats["chunk_count"], 35)
        rows=self.kb.search("radiología trazabilidad", "xray", "operations")
        self.assertEqual(rows[0]["chunk_id"],"H24-UNIT-xray")
        self.assertFalse(stats["embeddings"])
        self.assertFalse(stats["external_services"])
        self.assertLessEqual(stats["max_results"], 2)

    def test_hl7_a01_query_retrieves_authoritative_reference_and_correct_definition(self):
        results = self.kb.search(
            "qué es un mensaje HL7 ADT^A01 para qué sirve admisión ingreso segmentos versión",
            agent_id="interop", domain="interop", limit=2
        )
        self.assertTrue(results)
        a01 = next((item for item in results if item["chunk_id"] == "H24-HL7-ADT-01"), None)
        self.assertIsNotNone(a01)
        self.assertEqual(a01["source_type"], "built_in_reference")
        self.assertIn("inicio de la estancia", a01["text"])
        self.assertIn("no versión HL7", a01["text"])
        self.assertIn("hl7.eu", a01["source_uri"])

    def test_hl7_a01_segments_query_retrieves_segment_reference(self):
        results = self.kb.search(
            "segmentos obligatorios MSH EVN PID PV1 de ADT A01",
            agent_id="interop", domain="interop", limit=2
        )
        self.assertTrue(results)
        self.assertEqual(results[0]["chunk_id"], "H24-HL7-ADT-02")

    def test_hl7_duplicate_query_retrieves_the_specific_playbook_first(self):
        results = self.kb.search(
            "mensaje HL7 duplicado MSH-10", agent_id="interop", domain="interop", limit=2
        )
        self.assertTrue(results)
        self.assertEqual(results[0]["chunk_id"], "H24-INT-01")
        self.assertIn("MSH-10", results[0]["text"])
        self.assertIn("source_ref", results[0])
        self.assertLessEqual(len(results[0]["text"]), 300)

    def test_pharmacy_retrieves_stock_playbook_but_lab_cannot(self):
        pharmacy = self.kb.search("stock reservado falta de existencias", "pharmacy", "pharmacy")
        lab = self.kb.search("stock reservado falta de existencias", "lab", "operations")
        self.assertEqual(pharmacy[0]["chunk_id"], "H24-PHA-01")
        self.assertEqual(lab, [])

    def test_spanish_synonym_expansion_retrieves_the_relevant_playbook(self):
        results = self.kb.search("caída del servicio", agent_id="it", domain="continuity")
        self.assertTrue(results)
        self.assertEqual(results[0]["chunk_id"], "H24-IT-01")
        self.assertTrue(results[0]["matched_synonyms"])

    def test_top_k_is_hard_capped_at_two(self):
        results = self.kb.search("hospital tarea paciente laboratorio HL7 FHIR", limit=20)
        self.assertLessEqual(len(results), 2)

    def test_lexical_fallback_works_without_fts5(self):
        self.kb.fts_available = False
        results = self.kb.search("mensaje HL7 duplicado MSH-10", "interop", "interop")
        self.assertTrue(results)
        self.assertEqual(results[0]["chunk_id"], "H24-INT-01")

    def test_user_document_is_chunked_persisted_and_retrievable_with_provenance(self):
        content = (
            "## Recepción y custodia\n"
            "Durante la recepción de una muestra, verifica la cadena de custodia, el embalaje, "
            "el sello y la hora de transporte. Registra el código de recepción y asigna una bandeja "
            "de procesamiento. Si el sello está dañado, retén la muestra y solicita revisión del "
            "responsable de laboratorio. No aceptes muestras sin trazabilidad.\n\n"
            "## Escalado\n"
            "La incidencia se documenta con el identificador de recepción y el estado del embalaje. "
            "El agente propone una revisión al responsable y conserva la trazabilidad del evento."
        )
        created = self.kb.add_document(
            "Procedimiento de cadena de custodia", content,
            domain="operations", agent_ids=["lab"], version="2.1",
        )
        self.assertTrue(created["created"])
        self.assertGreaterEqual(created["document"]["chunk_count"], 2)
        results = self.kb.search("cadena custodia embalaje sello transporte", "lab", "operations")
        self.assertTrue(results)
        self.assertEqual(results[0]["source_type"], "user_supplied")
        self.assertIn("NO VERIFICADO", results[0]["source_ref"])
        self.assertLessEqual(len(results[0]["text"]), 300)
        self.assertLessEqual(results[0]["score"], 1.0)
        self.assertEqual(self.kb.search("cadena custodia embalaje sello transporte", "nurse", "operations"), [])

    def test_council_agent_retrieves_user_document_with_unverified_source_label(self):
        self.kb.add_document(
            "Procedimiento de cadena de custodia",
            "Verifica la cadena de custodia, el embalaje, el sello y la hora de transporte. "
            "Registra el código de recepción y conserva la trazabilidad de la muestra.",
            domain="operations", agent_ids=["lab"], version="1.2",
        )
        runtime = AgentRuntime()
        runtime.mode = "deterministic"
        runtime._checked = True
        council = AgentCouncilGraph(runtime, knowledge_base=self.kb)
        result = council.run_mission(
            mission_id="MIS-USER-RAG-TEST",
            title="Revisar la cadena de custodia",
            objective="Revisar la cadena de custodia, embalaje, sello y transporte de la muestra.",
            domain="operations",
            participants=["lab", "nurse"],
            context={"messages": [], "resources": [], "tasks": [], "beds": [], "incidents": []},
        )
        sources = result["turns"][0]["protocol_sources"]
        self.assertTrue(sources)
        self.assertEqual(sources[0]["source_type"], "user_supplied")
        self.assertIn("NO VERIFICADO", sources[0]["source_ref"])

    def test_user_document_addition_is_idempotent_and_can_be_removed(self):
        kwargs = {
            "title": "Procedimiento de validación de agenda",
            "content": "Comprueba la cita, el profesional, la ubicación y el solapamiento horario antes de confirmar.",
            "domain": "operations",
            "agent_ids": ["admissions"],
            "version": "1.0",
        }
        first = self.kb.add_document(**kwargs)
        second = self.kb.add_document(**kwargs)
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(first["document"]["doc_id"], second["document"]["doc_id"])
        self.assertFalse(self.kb.delete_document("H24-OPS-01"))
        self.assertTrue(self.kb.delete_document(first["document"]["doc_id"]))
        self.assertFalse(self.kb.delete_document(first["document"]["doc_id"]))

    def test_v17_database_schema_is_migrated_without_losing_agent_memory(self):
        legacy_path = Path(self.tmp.name) / "legacy-v17.db"
        import sqlite3
        conn = sqlite3.connect(legacy_path)
        conn.execute("""CREATE TABLE protocol_chunks (
            chunk_id TEXT PRIMARY KEY,title TEXT NOT NULL,version TEXT NOT NULL,
            section TEXT NOT NULL,body TEXT NOT NULL,keywords TEXT NOT NULL,
            agent_ids TEXT NOT NULL,domains TEXT NOT NULL,updated_at TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE agent_memory_chunks (
            memory_id TEXT PRIMARY KEY,agent_id TEXT NOT NULL,task_type TEXT NOT NULL,
            task TEXT NOT NULL,summary TEXT NOT NULL,workflow_id TEXT,created_at TEXT NOT NULL
        )""")
        conn.execute(
            "INSERT INTO agent_memory_chunks VALUES(?,?,?,?,?,?,?)",
            ("MEM-LEGACY-001","lab","lab_result","Resultado anterior","Se preserva la memoria","WF-1","2026-12-09T10:00:00+00:00")
        )
        conn.commit()
        conn.close()

        migrated = ProtocolKnowledgeBase(legacy_path)
        self.assertEqual(migrated.stats()["document_count"], 35)
        self.assertEqual(migrated.stats()["chunk_count"], 35)
        memory = migrated.search_agent_memory("resultado anterior laboratorio", "lab")
        self.assertTrue(memory)
        self.assertEqual(memory[0]["memory_id"], "MEM-LEGACY-001")
        self.assertTrue(migrated.search("mensaje HL7 duplicado MSH-10", "interop", "interop"))

    def test_document_library_stats_distinguish_synthetic_and_user_sources(self):
        stats = self.kb.stats()
        self.assertEqual(stats["document_count"], 35)
        self.assertEqual(stats["built_in_document_count"], 35)
        self.assertEqual(stats["user_document_count"], 0)
        self.assertEqual(len(self.kb.list_documents()), 35)

    def test_document_size_and_scope_are_validated(self):
        with self.assertRaises(ValueError):
            self.kb.add_document("Documento válido", "Texto demasiado corto.", domain="operations")
        with self.assertRaises(ValueError):
            self.kb.add_document("Documento válido", "Contenido suficiente para indexar el documento.", domain="unknown")
        with self.assertRaises(ValueError):
            self.kb.add_document("Documento válido", "x" * 12001, domain="operations")

    def test_agent_toolbox_enforces_protocol_search_role_scope(self):
        toolbox = AgentToolbox(knowledge_base=self.kb)
        result = toolbox.execute("pharmacy", "search_protocols", {
            "objective": "Revisar falta de existencias y reservas",
            "agent_id": "pharmacy", "domain": "pharmacy"
        })
        self.assertEqual(result["tool"], "search_protocols")
        self.assertEqual(result["output"]["results"][0]["chunk_id"], "H24-PHA-01")
        with self.assertRaises(PermissionError):
            toolbox.execute("lab", "inspect_pharmacy_stock", {})

    def test_each_agent_gets_rag_plus_its_own_live_tool(self):
        toolbox = AgentToolbox(knowledge_base=self.kb)
        self.assertEqual(
            toolbox.allowed_for("pharmacy", "operations"),
            ["search_protocols", "inspect_pharmacy_stock"]
        )
        self.assertEqual(
            toolbox.allowed_for("lab", "operations")[0],
            "search_protocols"
        )

    def test_operational_hospital_agents_also_use_rag(self):
        runtime = AgentRuntime()
        runtime.mode = "deterministic"
        runtime._checked = True
        graph = HospitalAgentGraph(runtime, knowledge_base=self.kb)
        # Exercise the deterministic graph path even if LangGraph happens to be installed.
        graph.graph = None
        result = graph.run(
            "incident_duplicate_hl7",
            "Investigar un mensaje HL7 duplicado con el mismo MSH-10 y revisar el ACK.",
            {"domain": "interop", "messages": [], "resources": [], "tasks": [], "beds": [], "incidents": []},
        )
        self.assertIn("H24-INT-01", [item["chunk_id"] for item in result["protocol_sources"]])
        self.assertIn("H24-INT-02", [item["chunk_id"] for item in result["review"]["protocol_sources"]])
        specialist_note = next(item["text"] for item in result["notes"] if item["agent_id"] == "interop")
        self.assertIn("H24-INT-01", specialist_note)

    def test_interop_council_mission_retrieves_hl7_a01_reference(self):
        runtime = AgentRuntime()
        runtime.mode = "deterministic"
        runtime._checked = True
        council = AgentCouncilGraph(runtime, knowledge_base=self.kb)
        result = council.run_mission(
            mission_id="MIS-HL7-A01-RAG",
            title="Explicar ADT A01",
            objective="Explica qué es HL7 ADT^A01, para qué sirve y diferencia A01 del número de versión. Indica los segmentos base.",
            domain="interop",
            participants=["interop", "lab"],
            context={"messages": [], "resources": [], "tasks": [], "beds": [], "incidents": []},
        )
        interop_turn = next(turn for turn in result["turns"] if turn["agent_id"] == "interop")
        refs = {item["chunk_id"] for item in interop_turn["protocol_sources"]}
        self.assertIn("H24-HL7-ADT-01", refs)
        self.assertTrue(all(item["source_type"] == "built_in_reference" for item in interop_turn["protocol_sources"]))

    def test_interop_specialist_is_allowed_to_use_local_llm(self):
        runtime = AgentRuntime()
        runtime.mode = "local"
        runtime._checked = True
        calls = []
        def fake_deliberate(agent_id, objective, domain="operations", evidence=None,
                            previous_turns=None, memory=None, shared_context=None, use_llm=True):
            calls.append((agent_id, use_llm))
            return {"assessment": "A01 recuperado desde RAG.", "recommendation": "Citar fuente.",
                    "evidence": [], "risks": [], "confidence": 0.9,
                    "question_for_peer": "", "peer_response": "", "mode": "ollama" if use_llm else "deterministic"}
        runtime.deliberate = fake_deliberate
        graph = HospitalAgentGraph(runtime, knowledge_base=self.kb)
        graph.graph = None
        graph.run("incident_duplicate_hl7", "Revisar ADT A01 y MSH-12.", {"domain":"interop"})
        interop_calls = [flag for agent, flag in calls if agent == "interop"]
        self.assertTrue(interop_calls)
        self.assertTrue(interop_calls[0])

    def test_memory_rag_is_private_to_the_owning_agent(self):
        self.kb.index_agent_memory(
            "lab", "lab_delay", "resultado de laboratorio retrasado",
            "Se verificó la muestra y se escaló al responsable de Laboratorio.",
            "MIS-MEM-001",
        )
        lab_results = self.kb.search_agent_memory("laboratorio retrasado muestra", "lab")
        nurse_results = self.kb.search_agent_memory("laboratorio retrasado muestra", "nurse")
        self.assertTrue(lab_results)
        self.assertEqual(lab_results[0]["workflow_id"], "MIS-MEM-001")
        self.assertEqual(nurse_results, [])

    def test_council_includes_episodic_memory_in_agent_context(self):
        self.kb.index_agent_memory(
            "lab", "lab_delay", "resultado laboratorio retrasado ORU R01",
            "Se comprobó la correlación de la muestra y se escaló la demora.",
            "MIS-MEM-002",
        )
        runtime = AgentRuntime()
        runtime.mode = "deterministic"
        runtime._checked = True
        council = AgentCouncilGraph(runtime, knowledge_base=self.kb)
        result = council.run_mission(
            mission_id="MIS-MEM-TEST", title="Revisar demora de laboratorio",
            objective="Investigar un resultado de laboratorio retrasado y correlacionar muestra con ORU R01.",
            domain="operations", participants=["lab", "nurse"],
            context={"messages": [], "resources": [], "tasks": [], "beds": [], "incidents": []},
        )
        self.assertTrue(result["turns"][0]["memory_sources"])
        self.assertEqual(result["turns"][0]["memory_sources"][0]["workflow_id"], "MIS-MEM-002")

    def test_council_runs_exactly_one_second_round_after_challenge(self):
        runtime = AgentRuntime()
        runtime.mode = "deterministic"
        runtime._checked = True
        council = AgentCouncilGraph(runtime, knowledge_base=self.kb)
        result = council.run_mission(
            mission_id="MIS-ROUND-TEST", title="Revisión con objeción",
            objective="Revisar un problema de interoperabilidad HL7 y comprobar sus salvaguardas.",
            domain="interop", participants=["interop", "lab"],
            context={"messages": [], "resources": [], "tasks": [], "beds": [], "incidents": [],
                     "force_disagreement": True},
        )
        self.assertEqual(result["review"]["initial_decision"], "challenge")
        self.assertEqual(result["review"]["rounds"], 2)
        self.assertTrue(result["review"]["second_round"])
        self.assertTrue(result["turns"][0]["second_round_response"])
        self.assertEqual(result["review"]["decision"], "challenge")
        self.assertTrue(result["review"]["requires_human_review"])

    def test_council_attaches_citable_protocol_sources_to_turns(self):
        runtime = AgentRuntime()
        runtime.mode = "deterministic"
        runtime._checked = True
        council = AgentCouncilGraph(runtime, knowledge_base=self.kb)
        result = council.run_mission(
            mission_id="MIS-RAG-TEST",
            title="Resultado de laboratorio retrasado",
            objective="Investigar el retraso de un resultado de laboratorio y comprobar solicitud, muestra y ORU R01.",
            domain="operations",
            participants=["lab", "nurse"],
            context={"messages": [], "resources": [], "tasks": [], "beds": [], "incidents": []},
        )
        lab_turn = result["turns"][0]
        self.assertTrue(lab_turn["protocol_sources"])
        self.assertIn("H24-LAB-02", [item["chunk_id"] for item in lab_turn["protocol_sources"]])
        self.assertTrue(any(call["tool"] == "search_protocols" for call in lab_turn["tool_calls"]))
        self.assertTrue(any(call["tool"] == "search_protocols" for call in result["review"]["tool_calls"]))
        self.assertTrue(result["review"]["protocol_sources"])


if __name__ == "__main__":
    unittest.main()
