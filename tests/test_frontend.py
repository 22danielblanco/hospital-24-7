import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FrontendDesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        cls.theme = (ROOT / "frontend" / "theme.css").read_text(encoding="utf-8")
        cls.styles = (ROOT / "frontend" / "style.css").read_text(encoding="utf-8")
        cls.app = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

    def test_every_navigation_item_has_a_matching_view(self):
        nav_views = re.findall(r'data-view="([a-z0-9_-]+)"', self.html)
        view_ids = re.findall(r'<section class="view[^"]*" id="view-([a-z0-9_-]+)"', self.html)
        self.assertEqual(len(nav_views), len(set(nav_views)))
        self.assertEqual(set(nav_views), set(view_ids))
        self.assertEqual(len(nav_views), 13)

    def test_visual_theme_is_loaded_and_defines_shared_tokens(self):
        self.assertIn('href="/static/theme.css"', self.html)
        for token in ("--panel:", "--accent:", "--bg:", "--nav:"):
            self.assertIn(token, self.theme)

    def test_supplemental_stylesheet_is_css_and_contains_office_and_meeting_styles(self):
        self.assertTrue(self.styles.lstrip().startswith("/*"))
        self.assertNotIn("const state =", self.styles)
        for selector in (".office-arrival-panel", ".mission-queue-panel", ".agent-meeting-panel", ".mission-shared-board"):
            self.assertIn(selector, self.styles)

    def test_responsive_drawer_has_accessible_controls(self):
        self.assertIn('id="sidebar-toggle"', self.html)
        self.assertIn('id="sidebar-scrim"', self.html)
        self.assertIn("aria-expanded", self.html)
        self.assertIn("body.sidebar-open .sidebar", self.theme)
        self.assertIn("closeSidebarNavigation", self.app)

    def test_product_version_is_consistent_across_static_ui(self):
        self.assertIn("BUILD 1.0.0", self.html)
        self.assertIn("LOCAL PLATFORM", self.html)
        self.assertIn("overview-kpis", self.html)

    def test_workspace_shell_and_view_switching_have_required_layout_primitives(self):
        self.assertIn("display: grid", self.theme)
        self.assertIn("grid-template-columns: var(--sidebar-width)", self.theme)
        self.assertIn(".view { display: none", self.theme)
        self.assertIn(".view.active { display: block", self.theme)
        self.assertIn("el.hidden = !active", self.app)
        self.assertIn("document.addEventListener('click'", self.app)

    def test_realtime_connection_handles_back_forward_cache(self):
        self.assertIn("window.addEventListener('pagehide', suspendRealtime)", self.app)
        self.assertIn("window.addEventListener('pageshow'", self.app)
        self.assertIn("scheduleWebSocketReconnect", self.app)
        self.assertIn("startRealtimeLoops", self.app)
        self.assertIn('id="connection-label"', self.html)

    def test_favicon_is_served_and_linked(self):
        self.assertIn('href="/static/favicon.svg"', self.html)
        self.assertIn("async def favicon()", (ROOT / "backend" / "main.py").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "frontend" / "favicon.svg").exists())

    def test_rag_library_can_ingest_and_manage_unverified_documents(self):
        for element_id in ("agent-knowledge-import-form", "agent-knowledge-import-title",
                           "agent-knowledge-import-content", "agent-knowledge-import-agent",
                           "agent-knowledge-import-domain", "agent-knowledge-import-submit"):
            self.assertIn(f'id="{element_id}"', self.html)
        self.assertIn("/api/agents/knowledge/documents", self.app)
        self.assertIn("deleteAgentKnowledgeDocument", self.app)
        self.assertIn("APORTADO · NO VERIFICADO", self.app)
        self.assertIn(".agent-knowledge-import-grid", self.theme)

    def test_command_center_contains_collaboration_network_and_mailbox(self):
        self.assertIn('id="agent-network-map"', self.html)
        self.assertIn('id="agent-network-feed"', self.html)
        self.assertIn("renderAgentNetwork(s)", self.app)
        self.assertIn("network-edge-group", self.app)

    def test_hospital_view_contains_live_zone_and_patient_flow_panels(self):
        self.assertIn('id="hospital-zone-cards"', self.html)
        self.assertIn('id="hospital-focus-feed"', self.html)
        self.assertIn('id="hospital-agent-spotlight"', self.html)
        self.assertIn('id="hospital-handoff-list"', self.html)
        self.assertIn('id="patient-flow-list"', self.html)
        self.assertIn('renderHospitalVisualization', self.app)
        self.assertIn('renderHospitalSpotlight', self.app)
        self.assertIn('renderHospitalHandoffs', self.app)
        self.assertIn('renderHospitalScene', self.app)
        self.assertIn('renderPatientFlows', self.app)
        self.assertIn('patient_journeys', self.app)
        self.assertIn('El motor local se comparte entre agentes', self.html)
        self.assertIn('.hospital-zone-card', self.styles)
        self.assertIn('.hospital-agent-card', self.styles)
        self.assertIn('.hospital-handoff-card', self.styles)

    def test_agent_workbench_explains_bounded_specialist_referral(self):
        self.assertIn("tercer experto", self.html)
        self.assertIn("mission-referral-note", self.app)

    def test_directors_office_has_real_agent_visit_and_reply_controls(self):
        self.assertIn('id="office-visit-list"', self.html)
        self.assertIn('id="office-visitor-stage"', self.html)
        self.assertIn("renderOfficeVisits", self.app)
        self.assertIn("/api/agents/office-visits/", self.app)

    def test_committees_are_submitted_to_a_persistent_local_queue(self):
        self.assertIn('id="mission-queue-stats"', self.html)
        self.assertIn("renderMissionQueue", self.app)
        self.assertIn("añadido a la cola local", self.app)
        self.assertIn("mission-queue-state", self.app)

    def test_virtual_meeting_room_and_shared_context_are_visible(self):
        self.assertIn('id="agent-meeting-room"', self.html)
        self.assertIn("renderVirtualMeetingRoom", self.app)
        self.assertIn("mission-shared-board", self.app)
        self.assertIn("mission-dialogue-summary", self.app)
        self.assertIn("sala_reuniones", self.app)
        self.assertIn("sceneMeetingSlots", self.app)

    def test_dialogue_is_explicitly_bounded_and_cross_department_context_is_explained(self):
        self.assertIn("max_follow_up_turns", self.app)
        self.assertIn("tablero común interdepartamental", self.app.lower())

    def test_hospital_virtual_is_a_detailed_architectural_clinical_floorplan(self):
        for area in ("ADMISIONES", "URGENCIAS", "CONSULTAS", "LABORATORIO", "FARMACIA",
                     "HOSPITALIZACIÓN", "ENFERMERÍA", "INTEROPERABILIDAD", "CALIDAD Y AUDITORÍA",
                     "SALA DE REUNIONES", "DIRECCIÓN"):
            self.assertIn(area, self.app)
        for detail in ("sceneExamBed", "sceneBed", "sceneTrolley", "scene-nurse-station",
                       "scene-lab-bench", "scene-pharmacy-shelf", "scene-server-rack",
                       "scene-quality-board", "scene-office-display"):
            self.assertIn(detail, self.app)
        self.assertIn("hospital-trail-layer", self.html)
        self.assertIn("scene-door", self.app)

    def test_hospital_virtual_routes_arrivals_and_equipment_activity(self):
        self.assertIn("sceneBuildRoute", self.app)
        self.assertIn("sceneDoorAnchors", self.app)
        self.assertIn("initialZone:'entrada'", self.app)
        self.assertIn("initialPosition:arrivalSlot", self.app)
        self.assertIn("updateSceneTrail", self.app)
        self.assertIn("renderSceneEventStrip", self.app)
        self.assertIn("scene-furniture[data-zone]", self.app)
        self.assertIn("scene-centrifuge-spin", self.theme)
        self.assertIn("scene-vitals-trace", self.theme)
        self.assertIn("actor-chat-bubble", self.theme)
        self.assertIn("scene-leg-swing", self.theme)

    def test_hospital_virtual_uses_compact_overlaid_hud_and_event_strip(self):
        self.assertLess(self.html.index('class="scene-hud-row"'), self.html.index('class="hospital-scene-viewport"'))
        self.assertIn('id="scene-event-strip"', self.html)
        self.assertIn("sceneAutoFollow", self.app)
        self.assertIn("setSceneFocus", self.app)
        self.assertIn("position: absolute", self.theme)
        self.assertIn("grid-template-columns: minmax(0,1.05fr) minmax(0,.95fr) 154px", self.theme)
        self.assertIn("#hospital-scene.hide-routes #hospital-trail-layer", self.theme)

    def test_hospital_view_uses_immersive_vector_scene_and_help_centre(self):
        self.assertIn('id="hospital-scene"', self.html)
        self.assertIn('id="patient-flow-list"', self.html)
        self.assertIn('id="help-open-btn"', self.html)
        self.assertIn('id="help-overlay"', self.html)
        self.assertIn('id="scene-immersive"', self.html)
        self.assertIn('id="scene-follow"', self.html)
        self.assertIn('id="scene-hud-left"', self.html)
        self.assertIn('id="hospital-trail-layer"', self.html)
        self.assertIn('id="scene-event-strip"', self.html)
        self.assertIn('id="scene-hud-right"', self.html)
        self.assertIn('id="scene-inspector"', self.html)
        self.assertIn('data-scene-filter="agents"', self.html)
        self.assertIn('data-scene-filter="patients"', self.html)
        self.assertIn('renderHospitalScene', self.app)
        self.assertIn('renderPatientFlows', self.app)
        self.assertIn('renderSceneHud', self.app)
        self.assertIn('renderSceneEventStrip', self.app)
        self.assertIn('sceneBuildRoute', self.app)
        self.assertIn('updateSceneTrail', self.app)
        self.assertIn('setSceneFocus', self.app)
        self.assertIn('sceneAgentPropMarkup', self.app)
        self.assertIn('renderSceneInspector', self.app)
        self.assertIn('activateSceneElement', self.app)
        self.assertIn('applySceneFilters', self.app)
        self.assertIn('sceneSelectedZone', self.app)
        self.assertIn('toggleSceneImmersive', self.app)
        self.assertIn('MODULE_HELP', self.app)
        self.assertIn('.hospital-scene-panel', self.theme)
        self.assertIn('.scene-hud', self.theme)
        self.assertIn('.scene-trail', self.theme)
        self.assertIn('.scene-bed.is-demo-occupied', self.theme)
        self.assertIn('.scene-inspector', self.theme)
        self.assertIn('.scene-layer-toggle', self.theme)
        self.assertIn('.help-dialog', self.theme)


    def test_hospital_virtual_has_advanced_camera_and_live_bed_telemetry(self):
        for element_id in ("scene-zoom-level", "scene-center-selected", "scene-motion-toggle", "scene-minimap", "scene-minimap-window"):
            self.assertIn(f'id="{element_id}"', self.html)
        for function in ("setSceneViewBox", "zoomSceneAtPointer", "zoomSceneAround", "startScenePan", "moveScenePan", "centerSceneSelection", "setSceneMotionPaused"):
            self.assertIn(f"function {function}", self.app)
        self.assertIn("requestAnimationFrame(animateHospitalScene)", self.app)
        self.assertIn("deltaMs", self.app)
        self.assertIn("snapshot.beds", self.app)
        self.assertIn("data-bed-slot", self.app)
        self.assertIn("MED-201", self.app)
        self.assertIn("OBS-104", self.app)
        self.assertIn("scene-room-load-fill", self.app)
        self.assertIn("scene-selected-route", self.theme)
        self.assertIn(".scene-minimap", self.theme)
        self.assertIn(".scene-bed.is-cleaning", self.theme)
        self.assertIn(".scene-bed.is-blocked", self.theme)
        self.assertIn("scene-bed.is-selected", self.theme)
        self.assertIn("selection.type === 'bed'", self.app)
        self.assertIn("Inspeccionar cama", self.app)
        self.assertIn("Camas ocupadas", self.app)
        self.assertIn('"version": "1.0.0"', (ROOT / "backend" / "main.py").read_text(encoding="utf-8"))


    def test_hospital_virtual_has_isometric_cutaway_and_guided_presentation(self):
        for element_id in ("hospital-iso-static-layer", "hospital-iso-route-layer", "scene-projection-toggle", "scene-tour-toggle"):
            self.assertIn(f'id="{element_id}"', self.html)
        for function in ("projectIsoPoint", "isoRoomBase", "isoRoomLabel", "isoBedMarkup", "isoEquipmentMarkup",
                         "buildHospitalIsoScene", "setSceneProjection", "animateSceneCameraTo", "toggleSceneTour", "runSceneTourStep"):
            self.assertIn(f"function {function}", self.app)
        self.assertIn("sceneTourStops", self.app)
        self.assertIn("sceneProjection: 'isometric'", self.app)
        self.assertIn(".isometric-mode", self.theme)
        self.assertIn(".iso-room-wall", self.theme)
        self.assertIn(".iso-room-label-card", self.theme)
        self.assertIn(".iso-route-inpatient", self.theme)
        self.assertIn(".scene-tour-btn.active", self.theme)
        self.assertIn("miniIsoClip", self.html)



    def test_virtual_hospital_v119_has_visible_agent_roster_and_larger_presentation_camera(self):
        self.assertIn('id="scene-team-cards"', self.html)
        self.assertIn('id="scene-team-summary"', self.html)
        self.assertIn('function renderSceneTeamRail', self.app)
        self.assertIn("$('scene-team-cards')?.addEventListener('click'", self.app)
        self.assertIn("setSceneViewBox(135,79,1330,781)", self.app)
        self.assertIn('iso-ambulance', self.app)
        self.assertIn('.scene-team-card', self.theme)
        self.assertIn('.iso-ambulance-pad', self.theme)
        self.assertIn('opacity: 1 !important', self.theme)


    def test_v120_hospital_virtual_has_live_patient_episode_rail(self):
        self.assertIn('id="scene-patient-rail"', self.html)
        self.assertIn('id="scene-patient-cards"', self.html)
        self.assertIn('id="scene-patient-summary"', self.html)
        self.assertIn('function renderScenePatientRail', self.app)
        self.assertIn('data-patient-card', self.app)
        self.assertIn('journey.current_stage', self.app)
        self.assertIn('.scene-patient-card', self.theme)
        self.assertIn('.scene-patient-progress', self.theme)

    def test_v120_hospital_virtual_visualizes_real_agent_messages(self):
        self.assertIn('id="hospital-communication-layer"', self.html)
        self.assertIn('data-scene-filter="communications"', self.html)
        self.assertIn('function renderSceneCommunications', self.app)
        self.assertIn('snapshot.agent_messages', self.app)
        self.assertIn('scene-communication-packet', self.app)
        self.assertIn('#hospital-scene.hide-communications', self.theme)
        self.assertIn('.scene-communication-path', self.theme)

    def test_v120_agents_have_role_specific_task_animation_states(self):
        self.assertIn('function sceneAgentAction', self.app)
        self.assertIn("type:'registering'", self.app)
        self.assertIn("type:'analyzing'", self.app)
        self.assertIn("type:'dispensing'", self.app)
        self.assertIn('actor-action-mark', self.app)
        self.assertIn('@keyframes actor-pipette', self.theme)
        self.assertIn('@keyframes actor-exam-point', self.theme)
        self.assertIn('@keyframes actor-type-input', self.theme)

    def test_v120_presentation_mode_is_full_screen_and_escape_dismissible(self):
        self.assertIn('id="scene-presentation-toggle"', self.html)
        self.assertIn('function toggleScenePresentation', self.app)
        self.assertIn("event.key==='Escape'&&state.scenePresentation", self.app)
        self.assertIn('body.hospital-presentation-mode', self.theme)
        self.assertIn('.hospital-scene-panel.is-presentation', self.theme)
        self.assertIn('Salir de presentación', self.app)


if __name__ == "__main__":
    unittest.main()
