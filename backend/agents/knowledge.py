from __future__ import annotations

"""Tiny local RAG for operational hospital playbooks.

No embeddings, vector database, external API or extra package is required.
SQLite FTS5 is used when available; a bounded lexical fallback is provided.
All included playbooks are synthetic operational guidance, not clinical protocols.
"""

import hashlib
from contextlib import contextmanager
import json
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from ..config import DATABASE_PATH
from ..services import SPECIALISTS as CLINICAL_UNITS


PLAYBOOK_VERSION = "1.0"
MAX_CHUNK_CHARS = 300
DEFAULT_TOP_K = 2

PLAYBOOKS: list[dict[str, Any]] = [
    *[dict(chunk_id='H24-UNIT-'+key,title=role,section='Circuito de especialidad',
           agent_ids=key+'|interop|auditor',domains='operations|quality|interop',
           keywords=role.lower()+' episodio solicitud resultado procedimiento trazabilidad',
           body=task+' Comprueba que PID y PV1 identifican el episodio. Si hay una petición, contrasta OBR-2 con ServiceRequest y verifica el vínculo del resultado antes de enviarlo a auditoría.')
      for key,(_,role,task) in CLINICAL_UNITS.items()],
    {
        "chunk_id": "H24-OPS-01", "title": "Discrepancia de identidad",
        "section": "Verificación administrativa", "agent_ids": "admissions|nurse|auditor",
        "domains": "operations|quality",
        "keywords": "identidad identificador paciente duplicado mismatch demographic merge patient id",
        "body": "Si dos registros no coinciden, detén la vinculación automática. Compara los identificadores disponibles y registra la discrepancia. No fusiones pacientes por similitud de nombre. Escala a Admisiones para revisión humana."
    },
    {
        "chunk_id": "H24-OPS-02", "title": "Traslado intrahospitalario",
        "section": "Movimiento de cama", "agent_ids": "admissions|nurse|auditor",
        "domains": "operations|quality",
        "keywords": "traslado cama ADT A02 transfer location encounter bed move",
        "body": "Antes de trasladar, comprueba que la cama destino esté disponible. Registra el ADT^A02 y verifica el ACK. Actualiza Encounter.location solo tras aceptar el movimiento. La cama anterior pasa a limpieza; no la reasignes hasta marcarla disponible."
    },
    {
        "chunk_id": "H24-LAB-01", "title": "Correlación de laboratorio",
        "section": "Solicitud, muestra y resultado", "agent_ids": "doctor|nurse|lab|interop|auditor",
        "domains": "operations|interop|quality",
        "keywords": "laboratorio muestra specimen order ORC OBR placer filler observation diagnostic report resultado",
        "body": "Relaciona cada resultado con la solicitud, el paciente y la muestra correctos. Comprueba los identificadores de orden y la referencia de Specimen. No cierres la solicitud si falta la correlación o el resultado no está asociado al episodio."
    },
    {
        "chunk_id": "H24-LAB-02", "title": "Resultado de laboratorio retrasado",
        "section": "Gestión de demora", "agent_ids": "doctor|nurse|lab|supervisor|auditor",
        "domains": "operations|quality",
        "keywords": "retraso demora laboratorio ORU R01 pending timeout result delay",
        "body": "Comprueba si la solicitud sigue activa, si existe muestra y si llegó ORU^R01. Distingue demora de ausencia de mensaje. Registra la hora de la última transición y escala al responsable de Laboratorio. No inventes resultados ni marques la tarea como completada."
    },
    {
        "chunk_id": "H24-INT-01", "title": "Mensaje HL7 duplicado",
        "section": "Control de duplicidad", "agent_ids": "lab|interop|auditor|it",
        "domains": "interop|quality|continuity",
        "keywords": "HL7 duplicado duplicate MSH 10 control id replay idempotency MSA AR",
        "body": "Usa MSH-10 como identificador de control. Si ya fue procesado, no repitas el efecto de negocio. Compara el contenido y revisa el ACK del receptor. Registra la duplicidad; no interpretes un ACK sin comprobar el código y el registro local."
    },
    {
        "chunk_id": "H24-INT-02", "title": "ACK HL7 no aceptado",
        "section": "Tratamiento de rechazo", "agent_ids": "lab|interop|it|auditor",
        "domains": "interop|continuity|quality",
        "keywords": "HL7 ACK MSA AA AE AR reject error application accept MLLP",
        "body": "Ante un ACK distinto de aceptación, conserva el mensaje original, el MSH-10 y el texto MSA. No marques la operación como completada. Comprueba validación y receptor; reintenta solo con control de idempotencia y registra la causa."
    },
    {
        "chunk_id": "H24-INT-03", "title": "Referencias FHIR",
        "section": "Consistencia del repositorio", "agent_ids": "doctor|lab|interop|auditor",
        "domains": "interop|quality",
        "keywords": "FHIR reference referencia Patient Encounter ServiceRequest Observation Specimen Bundle",
        "body": "Comprueba que cada referencia local resuelva a un recurso existente y que Patient y Encounter correspondan al mismo episodio. No inventes referencias ni sustituyas IDs automáticamente. Registra el recurso origen, la referencia rota y la versión."
    },
    {
        "chunk_id": "H24-PHA-01", "title": "Falta de existencias",
        "section": "Reserva y dispensación", "agent_ids": "pharmacy|doctor|supervisor|auditor",
        "domains": "pharmacy|operations|quality",
        "keywords": "farmacia stock inventario existencias reserva backorder MedicationRequest MedicationDispense",
        "body": "Comprueba stock físico, reservado y disponible. Reserva antes de dispensar. Si no hay unidades, no hagas una reserva parcial: deja la orden pendiente y comunica la falta. Tras una entrada, vuelve a comprobar disponibilidad antes de reanudar."
    },
    {
        "chunk_id": "H24-OPS-03", "title": "Ciclo de vida de tareas",
        "section": "Cola de trabajo", "agent_ids": "supervisor|admissions|doctor|nurse|lab|pharmacy|interop|it|auditor",
        "domains": "operations|interop|pharmacy|continuity|quality",
        "keywords": "Task queued in progress completed failed retry lease tarea cola reintento",
        "body": "Una tarea sigue queued hasta que un agente la reclama. Solo entonces pasa a in_progress. Completa cuando exista evidencia del resultado; si falla, registra causa y usa reintento limitado. Evita crear tareas descendientes duplicadas."
    },
    {
        "chunk_id": "H24-OPS-04", "title": "Autorización humana",
        "section": "Human-in-the-loop", "agent_ids": "supervisor|admissions|doctor|nurse|pharmacy|interop|auditor|it",
        "domains": "operations|interop|pharmacy|continuity|quality",
        "keywords": "aprobación autorización human loop human in the loop alta discharge irreversible decision",
        "body": "El agente puede analizar y recomendar, pero no aprobar altas ni acciones administrativas sensibles. Presenta evidencia, riesgo y acción propuesta a Dirección. Espera una decisión explícita y registra aprobador, resultado y comentario."
    },
    {
        "chunk_id": "H24-IT-01", "title": "Indisponibilidad de un servicio",
        "section": "Continuidad local", "agent_ids": "it|interop|supervisor|auditor",
        "domains": "continuity|interop|quality",
        "keywords": "caída outage servicio Ollama MLLP SQLite timeout unavailable recovery",
        "body": "Identifica qué componente falla y conserva los datos pendientes. Evita reintentos rápidos en bucle. Comprueba recuperación antes de reanudar y procesa la cola con idempotencia. Escala si hay pérdida de datos o integridad no verificable."
    },
    {
        "chunk_id": "H24-QUAL-01", "title": "Calidad de la evidencia",
        "section": "Auditoría de propuestas", "agent_ids": "auditor|supervisor|doctor|interop",
        "domains": "quality|operations|interop",
        "keywords": "auditoría evidencia fuente incertidumbre confidence hallucination verify",
        "body": "Separa hechos observados, fragmentos de protocolo e hipótesis. Cita el identificador de la fuente. Si faltan datos o la fuente no aplica, indícalo. No conviertas una recomendación del modelo en un hecho ni eleves la confianza sin evidencia."
    },
    {
        "chunk_id": "H24-HL7-ADT-01", "title": "HL7 v2.5.1 · Mensaje ADT^A01 — Admisión",
        "section": "Capítulo 3 · §3.3.1 · Evento A01", "version": "2.5.1",
        "source_type": "built_in_reference",
        "source_uri": "https://www.hl7.eu/HL7v2x/v251/hl7v251msgtypADT.htm",
        "agent_ids": "interop|auditor|supervisor|lab|nurse",
        "domains": "interop|quality",
        "keywords": "HL7 mensaje message ADT A01 ADT^A01 admit visit notification admision ingreso hospitalizacion inpatient admitted admission trigger event evento disparador cama bed estancia que significa para que sirve funcion proposito version",
        "body": "ADT^A01 (Admit/Visit Notification) comunica la admisión de un paciente ingresado; se emite al asignar cama e indica el inicio de la estancia. Segmentos base: MSH, EVN, PID y PV1. A01 es evento, no versión HL7. Fuente: HL7 v2.5.1 §3.3.1."
    },
    {
        "chunk_id": "H24-HL7-ADT-02", "title": "HL7 v2.5.1 · Segmentos de ADT^A01",
        "section": "Estructura del mensaje A01", "version": "2.5.1",
        "source_type": "built_in_reference",
        "source_uri": "https://www.hl7.eu/HL7v2x/v251/hl7v251msgstruct.htm",
        "agent_ids": "interop|auditor|supervisor|lab|nurse",
        "domains": "interop|quality",
        "keywords": "HL7 ADT A01 segmentos estructura MSH EVN PID PV1 cabecera evento identificacion paciente visita episodio PV2",
        "body": "Estructura base de ADT^A01: MSH (cabecera), EVN (evento), PID (identificación del paciente) y PV1 (visita/episodio). Otros segmentos dependen de la versión y del perfil de implementación. Fuente: HL7 v2.5.1 §3.3.1."
    },
    {
        "chunk_id": "H24-HL7-MSH-01", "title": "HL7 v2.5.1 · Tipo de mensaje y versión",
        "section": "Segmento MSH · Campos 9 y 12", "version": "2.5.1",
        "source_type": "built_in_reference",
        "source_uri": "https://www.hl7.eu/HL7v2x/v251/hl7v251segmMSH.htm",
        "agent_ids": "interop|auditor|supervisor|lab",
        "domains": "interop|quality",
        "keywords": "HL7 MSH MSH-9 MSH.9 message type tipo mensaje MSH-12 MSH.12 version id version versionado A01",
        "body": "En HL7 v2, MSH-9 identifica el tipo de mensaje y el evento (p. ej., ADT^A01); MSH-12 identifica la versión del estándar usada por el mensaje. Por tanto, A01 no es el número de versión. Fuente: HL7 v2.5.1, segmento MSH."
    },
    {
        "chunk_id": "H24-HL7-ADT-03", "title": "HL7 v2.5.1 · Diferencias entre eventos ADT",
        "section": "Eventos A01, A03, A04 y A08", "version": "2.5.1",
        "source_type": "built_in_reference",
        "source_uri": "https://www.hl7.eu/HL7v2x/v251/hl7v251msgtypADT.htm",
        "agent_ids": "interop|auditor|supervisor|lab|nurse",
        "domains": "interop|quality",
        "keywords": "HL7 ADT A01 A03 A04 A08 admision alta fin visita registrar paciente actualizar datos diferencias event trigger event",
        "body": "Eventos ADT: A01 = admisión/ingreso; A03 = alta o fin de visita; A04 = registro de paciente; A08 = actualización de información del paciente. Son códigos de evento desencadenante, no versiones del estándar. Fuente: HL7 v2.5.1, capítulo 3."
    },
    {
        "chunk_id": "H24-PRIV-01", "title": "Datos de entrenamiento",
        "section": "Uso seguro del simulador", "agent_ids": "supervisor|admissions|doctor|nurse|lab|pharmacy|interop|auditor|it",
        "domains": "operations|interop|pharmacy|continuity|quality",
        "keywords": "privacidad datos sintéticos paciente real PHI personal information training",
        "body": "Este hospital usa únicamente datos sintéticos. No introduzcas nombres, identificadores, informes ni datos de pacientes reales. Los playbooks describen operaciones del simulador y no sustituyen protocolos clínicos aprobados."
    },
]

STOP_WORDS = {
    "para", "como", "desde", "donde", "sobre", "entre", "cuando", "cual", "cuales",
    "este", "esta", "estos", "estas", "ante", "tras", "con", "sin", "por", "una",
    "uno", "unos", "unas", "que", "del", "las", "los", "de", "la", "el", "en",
    "al", "y", "o", "un", "se", "su", "sus", "es", "son", "ser", "hay", "muy",
    "the", "and", "for", "with", "from", "into", "this", "that", "are", "was",
    "datos", "disponibles", "consulta", "consultar", "procedimiento", "aplicable",
    "propone", "proponer", "propuesta", "recuperacion", "segura", "repetir",
    "efectos", "investiga", "investigar", "tarea", "fallida", "verifica",
    "verificar", "comprueba", "comprobar", "analiza", "analizar", "revisa",
    "revisar", "causa", "medida", "medidas", "acciones", "accion", "sistema",
    "local", "operativo", "operativa", "responsable", "informa", "informe",
    "recuperación", "continúa", "determina", "investigación", "investigaciones",
    "task", "failed", "tarea", "fallida",
}


class ProtocolKnowledgeBase:
    """Small, editable SQLite RAG index with FTS5 and a lexical fallback.

    User-supplied documents are stored locally and labelled as unverified.
    No embeddings, vector database, external API or extra package is required.
    """

    VALID_AGENTS = {
        *CLINICAL_UNITS, "welcome", "capacity", "records", "porter",
        "supervisor", "admissions", "doctor", "nurse", "lab",
        "pharmacy", "interop", "auditor", "it",
    }
    VALID_DOMAINS = {"operations", "interop", "pharmacy", "quality", "continuity"}
    MAX_DOCUMENTS = 100
    MAX_DOCUMENT_CHARS = 12000
    MAX_DOCUMENT_CHUNKS = 40

    QUERY_SYNONYMS = {
        "duplicado": {"duplicate", "duplicidad", "replay"},
        "duplicidad": {"duplicado", "duplicate", "replay"},
        "retraso": {"demora", "delayed", "delay"},
        "demora": {"retraso", "delayed", "delay"},
        "stock": {"existencias", "inventario"},
        "existencias": {"stock", "inventario"},
        "falta": {"stock", "ausencia", "escasez"},
        "traslado": {"transfer", "movimiento", "cama"},
        "cama": {"bed", "traslado"},
        "rechazado": {"reject", "rechazo", "error"},
        "rechazo": {"reject", "rejected", "ack"},
        "caida": {"outage", "indisponibilidad", "fallo"},
        "indisponibilidad": {"outage", "caida", "fallo"},
        "muestra": {"specimen", "sample"},
        "resultado": {"observation", "result", "oru"},
        "referencia": {"reference", "fhir"},
        "identidad": {"identity", "identificacion"},
        "agenda": {"appointment", "siu"},
        "cita": {"appointment", "siu"},
    }

    def __init__(self, path: Path | str = DATABASE_PATH):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.fts_available = False
        self.initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Close every short-lived SQLite connection deterministically."""
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _normalise(value: str) -> str:
        value = unicodedata.normalize("NFKD", str(value or "").lower())
        return "".join(char for char in value if not unicodedata.combining(char))

    @classmethod
    def _tokens(cls, query: str) -> list[str]:
        values = re.findall(r"[a-z0-9]{2,}", cls._normalise(query or ""))
        return list(dict.fromkeys(token for token in values if token not in STOP_WORDS))[:24]

    @classmethod
    def _expanded_tokens(cls, tokens: list[str]) -> list[str]:
        expanded = list(tokens)
        for token in tokens:
            expanded.extend(sorted(cls.QUERY_SYNONYMS.get(token, set())))
        return list(dict.fromkeys(expanded))[:36]

    def _eligible(self, row: sqlite3.Row, agent_id: str | None, domain: str | None) -> bool:
        if agent_id and agent_id not in str(row["agent_ids"]).split("|"):
            return False
        if domain and domain not in str(row["domains"]).split("|"):
            return False
        return True

    @staticmethod
    def _rebuild_fts(conn: sqlite3.Connection) -> bool:
        try:
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS protocol_fts USING fts5(
                    chunk_id UNINDEXED, title, section, body, keywords,
                    tokenize='unicode61 remove_diacritics 2'
                )
            """)
            conn.execute("DELETE FROM protocol_fts")
            conn.execute("""
                INSERT INTO protocol_fts(chunk_id,title,section,body,keywords)
                SELECT chunk_id,title,section,body,keywords FROM protocol_chunks
            """)
            return True
        except sqlite3.OperationalError:
            return False

    def initialize(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS protocol_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    version TEXT NOT NULL,
                    section TEXT NOT NULL,
                    body TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    agent_ids TEXT NOT NULL,
                    domains TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            chunk_columns = {row[1] for row in conn.execute("PRAGMA table_info(protocol_chunks)").fetchall()}
            migrations = {
                "doc_id": "TEXT NOT NULL DEFAULT ''",
                "source_type": "TEXT NOT NULL DEFAULT 'built_in_synthetic'",
                "chunk_index": "INTEGER NOT NULL DEFAULT 1",
                "chunk_count": "INTEGER NOT NULL DEFAULT 1",
                "source_uri": "TEXT NOT NULL DEFAULT ''",
            }
            for column, definition in migrations.items():
                if column not in chunk_columns:
                    conn.execute(f"ALTER TABLE protocol_chunks ADD COLUMN {column} {definition}")
            conn.execute("""
                UPDATE protocol_chunks SET doc_id=chunk_id
                WHERE doc_id IS NULL OR doc_id=''
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_documents (
                    doc_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    version TEXT NOT NULL,
                    agent_ids TEXT NOT NULL,
                    domains TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    source_uri TEXT NOT NULL DEFAULT ''
                )
            """)
            document_columns = {row[1] for row in conn.execute("PRAGMA table_info(knowledge_documents)").fetchall()}
            if "source_uri" not in document_columns:
                conn.execute("ALTER TABLE knowledge_documents ADD COLUMN source_uri TEXT NOT NULL DEFAULT ''")

            for item in PLAYBOOKS:
                stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
                conn.execute("""
                    INSERT INTO protocol_chunks
                    (chunk_id,title,version,section,body,keywords,agent_ids,domains,updated_at,
                     doc_id,source_type,chunk_index,chunk_count,source_uri)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(chunk_id) DO UPDATE SET
                    title=excluded.title, version=excluded.version, section=excluded.section,
                    body=excluded.body, keywords=excluded.keywords, agent_ids=excluded.agent_ids,
                    domains=excluded.domains, updated_at=excluded.updated_at,
                    doc_id=excluded.doc_id, source_type=excluded.source_type,
                    chunk_index=1, chunk_count=1, source_uri=excluded.source_uri
                """, (
                    item["chunk_id"], item["title"], item.get("version", PLAYBOOK_VERSION), item["section"],
                    item["body"][:MAX_CHUNK_CHARS], item["keywords"], item["agent_ids"],
                    item["domains"], stamp, item["chunk_id"], item.get("source_type", "built_in_synthetic"),
                    1, 1, item.get("source_uri", "")
                ))
                conn.execute("""
                    INSERT INTO knowledge_documents
                    (doc_id,title,source_type,version,agent_ids,domains,chunk_count,created_at,updated_at,source_uri)
                    VALUES(?,?,?,?,?,?,1,?,?,?)
                    ON CONFLICT(doc_id) DO UPDATE SET
                    title=excluded.title,source_type=excluded.source_type,version=excluded.version,
                    agent_ids=excluded.agent_ids,domains=excluded.domains,chunk_count=1,
                    updated_at=excluded.updated_at,source_uri=excluded.source_uri
                """, (
                    item["chunk_id"], item["title"], item.get("source_type", "built_in_synthetic"),
                    item.get("version", PLAYBOOK_VERSION), item["agent_ids"], item["domains"],
                    stamp, stamp, item.get("source_uri", "")
                ))

            # Backfill document metadata for databases created before document-level RAG.
            legacy_rows = conn.execute("""
                SELECT doc_id,MIN(title),MIN(source_type),MIN(version),MIN(agent_ids),MIN(domains),
                       COUNT(*),MIN(updated_at),MAX(updated_at)
                FROM protocol_chunks GROUP BY doc_id
            """).fetchall()
            for row in legacy_rows:
                conn.execute("""
                    INSERT OR IGNORE INTO knowledge_documents
                    (doc_id,title,source_type,version,agent_ids,domains,chunk_count,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?)
                """, tuple(row))
            conn.execute("""
                UPDATE knowledge_documents
                SET chunk_count=(SELECT COUNT(*) FROM protocol_chunks c WHERE c.doc_id=knowledge_documents.doc_id)
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS agent_memory_chunks (
                    memory_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    task TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    workflow_id TEXT,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_agent_memory_agent_created ON agent_memory_chunks(agent_id, created_at DESC)")
            self.fts_available = self._rebuild_fts(conn)

    @staticmethod
    def _split_long_text(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
        remaining = str(text or "").strip()
        parts: list[str] = []
        while len(remaining) > limit:
            cut = remaining.rfind(" ", 0, limit + 1)
            punctuation = max(remaining.rfind(". ", 0, limit + 1),
                              remaining.rfind("; ", 0, limit + 1),
                              remaining.rfind(": ", 0, limit + 1))
            if punctuation > int(limit * 0.55):
                cut = punctuation + 1
            if cut < int(limit * 0.45):
                cut = limit
            part = remaining[:cut].strip()
            if part:
                parts.append(part[:limit])
            remaining = remaining[cut:].strip()
        if remaining:
            parts.append(remaining[:limit])
        return parts

    @classmethod
    def _document_chunks(cls, content: str) -> list[tuple[str, str]]:
        section = "Contenido general"
        chunks: list[tuple[str, str]] = []
        for raw_paragraph in re.split(r"\n\s*\n", content):
            paragraph = raw_paragraph.strip()
            if not paragraph:
                continue
            heading = re.match(r"^#{1,4}\s+(.+)$", paragraph)
            if heading:
                section = heading.group(1).strip()[:100] or section
                paragraph = paragraph[heading.end():].strip()
                if not paragraph:
                    continue
            paragraph = re.sub(r"\s+", " ", paragraph).strip()
            # Prefer sentence boundaries, then split unusually long sentences safely.
            sentences = re.split(r"(?<=[.!?;])\s+", paragraph)
            buffer = ""
            for sentence in sentences:
                sentence = sentence.strip()
                if not sentence:
                    continue
                if len(sentence) > MAX_CHUNK_CHARS:
                    if buffer:
                        chunks.append((section, buffer))
                        buffer = ""
                    chunks.extend((section, part) for part in cls._split_long_text(sentence))
                    continue
                candidate = f"{buffer} {sentence}".strip()
                if len(candidate) <= MAX_CHUNK_CHARS:
                    buffer = candidate
                else:
                    if buffer:
                        chunks.append((section, buffer))
                    buffer = sentence
            if buffer:
                chunks.append((section, buffer))
        return chunks

    def add_document(self, title: str, content: str, *, domain: str = "operations",
                     agent_ids: list[str] | None = None, version: str = "1.0") -> dict[str, Any]:
        title = re.sub(r"\s+", " ", str(title or "")).strip()[:120]
        content = str(content or "").replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").strip()
        version = re.sub(r"[^A-Za-z0-9._-]", "", str(version or "1.0"))[:20] or "1.0"
        if len(title) < 3:
            raise ValueError("El título debe contener al menos 3 caracteres.")
        if len(content) < 30:
            raise ValueError("El documento debe contener al menos 30 caracteres.")
        if len(content) > self.MAX_DOCUMENT_CHARS:
            raise ValueError(f"El documento supera el límite de {self.MAX_DOCUMENT_CHARS} caracteres.")
        if domain not in self.VALID_DOMAINS:
            raise ValueError("Dominio documental no válido.")
        selected_agents = list(dict.fromkeys(agent_ids or sorted(self.VALID_AGENTS)))
        if not selected_agents or any(agent not in self.VALID_AGENTS for agent in selected_agents):
            raise ValueError("El ámbito de agentes contiene un rol no válido.")
        chunks = self._document_chunks(content)
        if not chunks:
            raise ValueError("No se han podido extraer fragmentos del documento.")
        if len(chunks) > self.MAX_DOCUMENT_CHUNKS:
            raise ValueError(f"El documento genera más de {self.MAX_DOCUMENT_CHUNKS} fragmentos.")

        identity = json.dumps({
            "title": title, "version": version, "content": content,
            "domain": domain, "agents": selected_agents,
        }, ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12].upper()
        doc_id = f"DOC-{digest}"
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        agents_value = "|".join(selected_agents)
        domains_value = domain

        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            existing = conn.execute("SELECT * FROM knowledge_documents WHERE doc_id=?", (doc_id,)).fetchone()
            if existing:
                return {"created": False, "document": self._document_dict(existing)}
            user_count = int(conn.execute(
                "SELECT COUNT(*) FROM knowledge_documents WHERE source_type='user_supplied'"
            ).fetchone()[0])
            if user_count >= self.MAX_DOCUMENTS:
                raise ValueError(f"La biblioteca admite un máximo de {self.MAX_DOCUMENTS} documentos aportados.")
            conn.execute("""
                INSERT INTO knowledge_documents
                (doc_id,title,source_type,version,agent_ids,domains,chunk_count,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?)
            """, (doc_id, title, "user_supplied", version, agents_value, domains_value,
                  len(chunks), stamp, stamp))
            total = len(chunks)
            for index, (section, body) in enumerate(chunks, 1):
                chunk_id = f"{doc_id}-{index:03d}"
                keywords = f"{title} {section} {domain} {' '.join(selected_agents)}"
                conn.execute("""
                    INSERT INTO protocol_chunks
                    (chunk_id,title,version,section,body,keywords,agent_ids,domains,updated_at,
                     doc_id,source_type,chunk_index,chunk_count)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (chunk_id, title, version, section, body[:MAX_CHUNK_CHARS], keywords,
                      agents_value, domains_value, stamp, doc_id, "user_supplied", index, total))
            self.fts_available = self._rebuild_fts(conn)
            document = conn.execute("SELECT * FROM knowledge_documents WHERE doc_id=?", (doc_id,)).fetchone()
            return {"created": True, "document": self._document_dict(document)}

    @staticmethod
    def _document_dict(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        value = dict(row)
        value["agent_ids"] = str(value.get("agent_ids") or "").split("|")
        value["domains"] = str(value.get("domains") or "").split("|")
        if value.get("source_type") == "user_supplied":
            value["source_label"] = "Aportado · no verificado"
        elif value.get("source_type") == "built_in_reference":
            value["source_label"] = "Referencia técnica externa"
        else:
            value["source_label"] = "Procedimiento sintético incluido"
        return value

    def delete_document(self, doc_id: str) -> bool:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT source_type FROM knowledge_documents WHERE doc_id=?", (str(doc_id),)).fetchone()
            if not row or row["source_type"] != "user_supplied":
                return False
            conn.execute("DELETE FROM protocol_chunks WHERE doc_id=?", (str(doc_id),))
            conn.execute("DELETE FROM knowledge_documents WHERE doc_id=?", (str(doc_id),))
            self.fts_available = self._rebuild_fts(conn)
            return True

    def search(self, query: str, agent_id: str | None = None,
               domain: str | None = None, limit: int = DEFAULT_TOP_K) -> list[dict[str, Any]]:
        query = (query or "").strip()[:500]
        tokens = self._tokens(query)
        if not tokens:
            return []
        expanded = self._expanded_tokens(tokens)
        query_set = set(tokens)
        expanded_set = set(expanded)
        limit = max(1, min(int(limit), DEFAULT_TOP_K))
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            candidate_rows: list[sqlite3.Row] = []
            fts_search_ok = False
            if self.fts_available:
                match = " OR ".join(f'"{token.replace(chr(34), "")}"*' for token in expanded)
                try:
                    candidate_rows = conn.execute("""
                        SELECT c.*, bm25(protocol_fts) AS rank
                        FROM protocol_fts f
                        JOIN protocol_chunks c ON c.chunk_id=f.chunk_id
                        WHERE protocol_fts MATCH ?
                        ORDER BY rank LIMIT 80
                    """, (match,)).fetchall()
                    fts_search_ok = True
                except sqlite3.OperationalError:
                    self.fts_available = False

            # If FTS5 is unavailable or yields no applicable candidates, use the same
            # transparent scorer over the small embedded corpus.
            if not candidate_rows:
                candidate_rows = conn.execute("SELECT * FROM protocol_chunks").fetchall()

            ranked: list[tuple[float, sqlite3.Row, list[str], list[str]]] = []
            for row in candidate_rows:
                if not self._eligible(row, agent_id, domain):
                    continue
                title_tokens = set(self._tokens(row["title"]))
                section_tokens = set(self._tokens(row["section"]))
                body_tokens = set(self._tokens(row["body"]))
                keyword_tokens = set(self._tokens(row["keywords"]))
                corpus_tokens = title_tokens | section_tokens | body_tokens | keyword_tokens
                exact_hits = query_set.intersection(corpus_tokens)
                synonym_hits = (expanded_set - query_set).intersection(corpus_tokens)
                coverage = (len(exact_hits) + 0.35 * len(synonym_hits)) / max(1, len(query_set))
                title_rate = len(query_set.intersection(title_tokens)) / max(1, min(2, len(query_set)))
                keyword_rate = len(query_set.intersection(keyword_tokens)) / max(1, min(3, len(query_set)))
                score = min(1.0, 0.65 * min(1.0, coverage) +
                            0.20 * min(1.0, title_rate) + 0.15 * min(1.0, keyword_rate))
                if score >= 0.20:
                    matched = sorted(exact_hits)
                    matched_synonyms = sorted(synonym_hits)
                    ranked.append((score, row, matched, matched_synonyms))

            ranked.sort(key=lambda item: (item[0], -int(item[1]["chunk_index"])), reverse=True)
            results = []
            for score, row, matched, matched_synonyms in ranked[:limit]:
                if row["source_type"] == "user_supplied":
                    source_ref = (
                        f"APORTADO · NO VERIFICADO · {row['doc_id']} · {row['title']} · "
                        f"§ {row['section']} · v{row['version']} · frag. {row['chunk_index']}/{row['chunk_count']}"
                    )
                elif row["source_type"] == "built_in_reference":
                    source_ref = f"{row['chunk_id']} · {row['section']} · HL7 v{row['version']}"
                else:
                    source_ref = f"{row['chunk_id']} · § {row['section']} · v{row['version']}"
                results.append({
                    "chunk_id": row["chunk_id"],
                    "source_uri": row["source_uri"] if "source_uri" in row.keys() else "",
                    "document_id": row["doc_id"],
                    "source_type": row["source_type"],
                    "source_title": row["title"],
                    "title": row["title"],
                    "section": row["section"],
                    "version": row["version"],
                    "chunk_index": int(row["chunk_index"]),
                    "chunk_count": int(row["chunk_count"]),
                    "source_ref": source_ref,
                    "text": str(row["body"])[:MAX_CHUNK_CHARS],
                    "score": round(float(score), 3),
                    "matched_terms": matched[:8],
                    "matched_synonyms": matched_synonyms[:5],
                })
            return results

    def index_agent_memory(self, agent_id: str, task_type: str, task: str,
                           summary: str, workflow_id: str | None = None,
                           created_at: str | None = None) -> str:
        """Store one compact episodic memory, isolated to its owning agent."""
        agent_id = str(agent_id or "")[:40]
        task_type = str(task_type or "task")[:80]
        task = str(task or "")[:180]
        summary = str(summary or "")[:240]
        workflow_id = str(workflow_id or "")[:100] or None
        if not agent_id or not (task or summary):
            return ""
        stamp = created_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        identity = "|".join((agent_id, workflow_id or "", task_type, task, summary))
        memory_id = "MEM-" + hashlib.sha1(identity.encode("utf-8")).hexdigest()[:14].upper()
        with self._connect() as conn:
            conn.execute("""
                INSERT INTO agent_memory_chunks
                (memory_id,agent_id,task_type,task,summary,workflow_id,created_at)
                VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(memory_id) DO UPDATE SET
                task_type=excluded.task_type,task=excluded.task,summary=excluded.summary,
                workflow_id=excluded.workflow_id,created_at=excluded.created_at
            """, (memory_id, agent_id, task_type, task, summary, workflow_id, stamp))
            conn.execute("""
                DELETE FROM agent_memory_chunks WHERE agent_id=?
                AND memory_id NOT IN (
                    SELECT memory_id FROM agent_memory_chunks
                    WHERE agent_id=? ORDER BY created_at DESC LIMIT 40
                )
            """, (agent_id, agent_id))
        return memory_id

    def index_saved_agent_memories(self, records: list[dict[str, Any]]) -> int:
        """Backfill the compact index from the existing per-agent JSON memories."""
        count = 0
        for record in records or []:
            agent_id = str(record.get("agent_id") or "")
            memory = record.get("memory") if isinstance(record.get("memory"), dict) else {}
            history = memory.get("recent_tasks", []) if isinstance(memory.get("recent_tasks"), list) else []
            for item in history[-8:]:
                if not isinstance(item, dict):
                    continue
                memory_id = self.index_agent_memory(
                    agent_id=agent_id,
                    task_type=str(item.get("task_type") or "task"),
                    task=str(item.get("task") or ""),
                    summary=str(item.get("summary") or ""),
                    workflow_id=item.get("workflow_id"),
                    created_at=item.get("created_at"),
                )
                count += bool(memory_id)
        return count

    def search_agent_memory(self, query: str, agent_id: str,
                            limit: int = DEFAULT_TOP_K) -> list[dict[str, Any]]:
        """Lexical episodic RAG; an agent can only retrieve its own past work."""
        tokens = self._tokens((query or "")[:500])
        if not tokens or not agent_id:
            return []
        limit = max(1, min(int(limit), DEFAULT_TOP_K))
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT * FROM agent_memory_chunks
                WHERE agent_id=? ORDER BY created_at DESC LIMIT 40
            """, (str(agent_id)[:40],)).fetchall()
        query_set = set(tokens)
        ranked: list[tuple[float, sqlite3.Row]] = []
        for row in rows:
            task_tokens = set(self._tokens(row["task"]))
            summary_tokens = set(self._tokens(row["summary"]))
            type_tokens = set(self._tokens(row["task_type"]))
            overlap = len(query_set.intersection(task_tokens | summary_tokens | type_tokens))
            task_hits = len(query_set.intersection(task_tokens))
            score = min(1.0, 0.85 * overlap / max(1, len(query_set)) +
                        0.15 * task_hits / max(1, min(2, len(query_set))))
            if score >= 0.20:
                ranked.append((score, row))
        ranked.sort(key=lambda pair: (pair[0], pair[1]["created_at"]), reverse=True)
        return [{
            "memory_id": row["memory_id"],
            "source_ref": f"{row['memory_id']} · memoria de {agent_id}",
            "agent_id": row["agent_id"],
            "task_type": row["task_type"],
            "task": str(row["task"])[:140],
            "summary": str(row["summary"])[:200],
            "workflow_id": row["workflow_id"],
            "created_at": row["created_at"],
            "score": round(float(score), 3),
        } for score, row in ranked[:limit]]

    def memory_stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM agent_memory_chunks").fetchone()[0])
            agents = int(conn.execute("SELECT COUNT(DISTINCT agent_id) FROM agent_memory_chunks").fetchone()[0])
        return {"memory_chunks": total, "agents_with_memory": agents, "max_per_agent": 40,
                "max_results": DEFAULT_TOP_K, "embeddings": False}

    def list_documents(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT * FROM knowledge_documents
                ORDER BY CASE source_type WHEN 'user_supplied' THEN 0 ELSE 1 END, title COLLATE NOCASE
            """).fetchall()
        return [self._document_dict(row) for row in rows]

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            count = int(conn.execute("SELECT COUNT(*) FROM protocol_chunks").fetchone()[0])
            documents = int(conn.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0])
            user_documents = int(conn.execute(
                "SELECT COUNT(*) FROM knowledge_documents WHERE source_type='user_supplied'"
            ).fetchone()[0])
        return {
            "chunk_count": count,
            "document_count": documents,
            "user_document_count": user_documents,
            "built_in_document_count": documents - user_documents,
            "retrieval": "sqlite_fts5" if self.fts_available else "sqlite_lexical_fallback",
            "embeddings": False,
            "external_services": False,
            "max_results": DEFAULT_TOP_K,
            "max_chunk_chars": MAX_CHUNK_CHARS,
            "max_document_chars": self.MAX_DOCUMENT_CHARS,
            "version": PLAYBOOK_VERSION,
        }
