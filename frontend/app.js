const state = {
  snapshot: null,
  agentCatalog: null,
  selectedMessage: null,
  selectedResource: null,
  selectedAgent: null,
  activeView: 'hospital',
  ws: null,
  refreshTimer: null,
  positions: {},
  resourceHistoryCache: {},
  resourceHistoryLoading: {},
  networkSignature: null,
  officeDrafts: {},
  officeSignature: null,
  hospitalVisualization: null,
  sceneActors: {},
  sceneStaticReady: false,
  sceneZoom: 1,
  sceneViewBox: {x:0,y:0,width:1600,height:940},
  scenePointer: null,
  sceneSuppressClick: false,
  sceneMotionPaused: false,
  sceneLastFrame: 0,
  sceneImmersive: false,
  scenePresentation: false,
  sceneCommunicationSignature: null,
  sceneProjection: 'isometric',
  sceneIsoReady: false,
  sceneTourActive: false,
  sceneTourTimer: null,
  sceneTourIndex: 0,
  sceneCameraTween: null,
  sceneAutoFollow: false,
  sceneFollowZone: null,
  sceneSelectedZone: null,
  sceneInspector: null,
  sceneFilters: {agents:true, patients:true, routes:true, communications:true, labels:true},
  apiConnected: false,
  wsConnected: false,
  wsReconnectTimer: null,
  wsPingTimer: null,
  pollTimer: null,
  signalTimer: null,
  evaluationTimer: null,
  pageSuspended: false,
  refreshInFlight: null,
};
state.sceneMotionPaused = !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

const $ = (id) => document.getElementById(id);
const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const timeOnly = (iso) => { try { return new Date(iso).toLocaleTimeString('es-ES',{hour:'2-digit',minute:'2-digit',second:'2-digit'}); } catch { return ''; } };
const dateTime = (iso) => { try { return new Date(iso).toLocaleString('es-ES',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'}); } catch { return ''; } };

async function api(path, options={}) {
  const response = await fetch(path, {headers:{'Content-Type':'application/json'}, ...options});
  if (!response.ok) {
    let detail = response.statusText;
    try { const body = await response.json(); detail = body.detail || detail; } catch {}
    throw new Error(detail);
  }
  return response.json();
}

function toast(message, type='') {
  const item = document.createElement('div');
  item.className = `toast ${type}`;
  item.textContent = message;
  $('toast-stack').appendChild(item);
  setTimeout(() => item.remove(), 3900);
}

function closeSidebarNavigation() {
  document.body.classList.remove('sidebar-open');
  const toggle = $('sidebar-toggle');
  if (toggle && window.matchMedia('(max-width: 850px)').matches) toggle.setAttribute('aria-expanded', 'false');
}

const MODULE_HELP = {
  system: {
    group:'PRIMEROS PASOS', nav:'Cómo funciona la plataforma', title:'Cómo funciona Hospital 24/7',
    purpose:'Hospital 24/7 es un simulador local de operaciones hospitalarias, interoperabilidad HL7/FHIR y coordinación de agentes IA. Utiliza datos sintéticos y se ejecuta en tu ordenador.',
    how:['Inicia el servidor con run_windows.bat y abre http://127.0.0.1:8000.','Comprueba el estado de conexión en la parte superior.','En Hospital virtual pulsa Iniciar simulación para ejecutar el circuito principal y los recorridos demostrativos.','Abre los módulos para inspeccionar camas, tareas, incidencias, mensajes HL7, recursos FHIR y actividad de los agentes.','Utiliza Reiniciar para limpiar el escenario actual. La memoria y los comités pueden tener persistencia independiente.'],
    outputs:['Un episodio principal vinculado a recursos FHIR y mensajes HL7.','Tres recorridos adicionales de tráfico sintético, trazados como eventos pero sin crear episodios FHIR ni modificar camas o inventario.','Eventos, tareas, mensajes, recursos, aprobaciones y resultados de comités almacenados localmente.'],
    notes:'El backend determinista controla las transiciones y operaciones. Ollama aporta generación de texto y análisis acotado cuando está disponible; no controla directamente camas, identificadores, stock ni decisiones clínicas. No es un HIS, no está validado clínicamente y no debe recibir datos reales.'
  },
  glossary: {
    group:'PRIMEROS PASOS', nav:'Glosario técnico', title:'Glosario de conceptos',
    purpose:'Reúne los términos técnicos que aparecen en la interfaz para que puedas interpretar correctamente los módulos y los resultados.',
    how:['Consulta esta sección cuando aparezca un término técnico en los paneles.','Utiliza Monitor HL7 para inspeccionar mensajes y sus segmentos.','Utiliza Recursos FHIR para inspeccionar los recursos resultantes.','Utiliza Transformación para ver cómo se transforma la información entre ambos estándares.'],
    outputs:['HL7 v2: estándar de mensajería sanitaria. ADT comunica eventos administrativos; ORM solicitudes; ORU resultados.','FHIR R4: modelo de recursos e interfaces para representar información sanitaria estructurada. Patient identifica al paciente; Encounter representa el episodio; Observation representa una observación o resultado.','MLLP: transporte de mensajes HL7 v2 sobre una conexión TCP. ACK confirma recepción o aceptación; NACK/AE/AR indican rechazo o error según el caso.','RAG: recuperación de fragmentos documentales para aportar contexto al modelo antes de generar una respuesta.','HITL: Human-in-the-Loop; una persona revisa y decide antes de autorizar una acción sensible.','LangGraph: orquestación del flujo de agentes, estados, herramientas y puntos de interrupción.'],
    notes:'Los conceptos se explican con finalidad formativa. La interpretación exacta de cada mensaje, perfil FHIR o ACK depende de la versión del estándar y del acuerdo de implementación del sistema receptor.'
  },
  hospital:{group:'VISIÓN GENERAL',nav:'Hospital virtual',title:'Hospital virtual · centro de operaciones',purpose:'Es la representación visual del hospital. Muestra las áreas, los agentes, el recorrido de los pacientes y el estado de la simulación.',how:['En Mayor complejidad se simulan más hallazgos importantes. Prueba Estudio de un nódulo y selecciona los resultados para ensayar el seguimiento oncológico. Las citas de Primaria y consultas se reservan mediante SIU. El A04 posterior registra la visita y PV1-2 indica su clase. En Atención adaptativa elige la entrada y el motivo de la primera persona o déjalos al azar. El nivel 1 tiene la mayor prioridad. Las visitas se crean según las observaciones y decisiones de los agentes.','Activa Elegir los resultados simulados para ensayar qué pasa si cambia un informe. Solo se detiene esa persona. Sigue las decisiones en su ficha y autoriza cada alta para que se reserve la siguiente cita, si hay una derivación.','En Práctica de ADT selecciona el máximo de pacientes y el ritmo. Cada barra indica cuántas personas llegaron juntas. Elige un primer caso para ensayar un evento concreto. La semilla permite repetir la combinación.','Puedes cambiar el ritmo, adelantar un grupo o cerrar las entradas y terminar los episodios abiertos. En el plano, +2 significa que hay dos pacientes más en la misma sala. Usa el selector para seguirlos.','En Historia longitudinal elige de 2 a 8 personas y aprueba cada cierre para abrir la siguiente visita. En Turno por especialidades elige entre 2 y 24 pacientes. El primer caso inicia la rotación clásica de doce circuitos o la de nueve servicios nuevos a partir de UCI. La planta clásica admite hasta ocho pacientes. Inicia el turno y ajusta la velocidad. Avanzar un paso deja el reloj en pausa.','Pulsa un agente para conocer su función, leer sus intervenciones y preguntarle por el episodio seleccionado.','Selecciona un paciente para consultar las etapas registradas. El color naranja identifica pacientes y el verde identifica agentes.','Abre Mi despacho para resolver solicitudes. Las conversaciones de los comités continúan en Dirección.','Debajo del plano, pulsa un mensaje HL7 o un recurso FHIR para abrir su ficha técnica.','El hospital se abre en 3D si el navegador dispone de WebGL 2. Selecciona una sala o un personaje para acercarte. Arrastra para moverte y usa Mayús al arrastrar para girar e inclinar la cámara. Seguir paciente mantiene el foco en su recorrido. Pulsa Vista ilustrada para cambiar al plano en dos dimensiones.'],outputs:['Tres plantas con 27 salas, 31 agentes y vistas ilustrada y 3D.','Registro por agente y cronología por paciente.','Relación entre mensajes y versiones de recursos FHIR.'],notes:'La repetición reconstruye el plano sin alterar la base de datos. Pausa primero si quieres detener el turno real. En el caso guiado, Alex García (P-000124) es el paciente principal del flujo FHIR/HL7. Los tres recorridos SIM-* son tráfico demostrativo, persistido en la tabla de recorridos y en el registro de eventos, pero no generan recursos clínicos ni alteran camas, farmacia o mensajería HL7.'},
  agents:{group:'VISIÓN GENERAL',nav:'Agentes y comités',title:'Agentes y comités',purpose:'Permite convocar comités multidisciplinares para analizar problemas del hospital, consultar herramientas locales, recuperar conocimiento RAG y elevar conclusiones a Dirección.',how:['Escribe un título y un objetivo concreto y verificable.','Selecciona el dominio de trabajo.','Elige dos especialistas distintos.','Añade el comité a la cola.','Consulta las intervenciones, fuentes RAG, herramientas, crítica independiente y síntesis de Dirección.','Si se solicita una acción con efectos en el simulador, revisa la aprobación HITL correspondiente.'],outputs:['Deliberación de especialistas y mensajes dirigidos.','Consultas de solo lectura a herramientas y biblioteca RAG.','Revisión independiente y síntesis.','Memoria operativa de resultados y evaluación de calidad.'],notes:'El modelo local es compartido y las inferencias se serializan. Los agentes no pueden ejecutar escrituras arbitrarias: las operaciones sensibles siguen controladas por Python y por aprobación humana cuando corresponde. El modelo puede equivocarse; sus conclusiones deben verificarse.'},
  command:{group:'VISIÓN GENERAL',nav:'Resumen del hospital',title:'Resumen del hospital · rendimiento operativo',purpose:'Consolida indicadores de capacidad, carga de trabajo, interoperabilidad, incidencias y colaboración entre agentes.',how:['Abre el módulo después de iniciar una o varias simulaciones.','Revisa los indicadores de actividad y los cambios de rendimiento.','Inspecciona la red de colaboración: sus enlaces representan mensajes reales registrados, no relaciones inferidas.','Utiliza el feed para saltar a los módulos con detalle.'],outputs:['KPIs calculados a partir de datos locales.','Red dirigida de mensajes entre agentes.','Tendencias operativas y resumen de actividad.'],notes:'Los indicadores se calculan sobre datos sintéticos y el historial de la base local. No son métricas de rendimiento de un hospital real.'},
  pharmacy:{group:'OPERACIONES',nav:'Farmacia',title:'Farmacia e inventario',purpose:'Permite observar y gestionar el inventario sintético, las reservas y las dispensaciones utilizadas en los escenarios.',how:['Consulta existencias, cantidades reservadas y umbrales de reposición.','Utiliza los formularios para ajustar stock o crear reservas de demostración.','Revisa los movimientos y el estado de las reservas.','Durante el escenario estándar, Pablo comprueba existencias y registra la dispensación sintética.'],outputs:['Saldo disponible y reservado.','Historial de movimientos.','Reservas vinculadas a órdenes y episodios simulados.'],notes:'Los artículos y cantidades son ficticios. No representa una farmacia real ni debe utilizarse para gestionar medicamentos.'},
  scenarios:{group:'OPERACIONES',nav:'Escenarios',title:'Escenarios de simulación',purpose:'Permite ejecutar variantes controladas del flujo hospitalario para observar cómo responden los agentes y los controles operativos ante condiciones diferentes.',how:['Selecciona un escenario disponible.','Lee la descripción y el evento que introduce.','Ejecuta el escenario.','Observa el recorrido del paciente, los agentes, las tareas y los mensajes.','Inspecciona la incidencia o resultado asociado al finalizar.'],outputs:['Flujo estándar de ingreso, analítica, farmacia y alta.','Pruebas de estrés de interoperabilidad, demora de laboratorio y revisión de capacidad.','Incidencias y eventos de seguimiento.'],notes:'Los escenarios son ejercicios sintéticos. No reproducen protocolos clínicos completos ni predicen resultados reales.'},
  operations:{group:'OPERACIONES',nav:'Camas y agenda',title:'Camas y agenda',purpose:'Permite consultar ocupación, estado de camas, traslados y citas programadas.',how:['Consulta la disponibilidad y el estado de cada cama.','Utiliza el formulario de citas para reservar una franja con paciente y profesional.','Revisa conflictos de agenda.','Usa el formulario de traslado para mover un episodio a una cama disponible.','Comprueba los mensajes SIU/ADT y las actualizaciones FHIR generadas.'],outputs:['Estado de camas disponibles, ocupadas, en limpieza o bloqueadas.','Agenda de citas y eventos de programación.','Trazabilidad de traslados y cambios de ubicación.'],notes:'Los pacientes, episodios, camas y citas son sintéticos. Los traslados validan reglas administrativas del simulador, no decisiones de asignación clínica.'},
  tasks:{group:'OPERACIONES',nav:'Tareas',title:'Cola de tareas',purpose:'Es el tablero de trabajo operativo. Permite registrar tareas, asignarlas a departamentos y seguir su ejecución.',how:['Crea una tarea con título, descripción, agente y prioridad.','Asocia opcionalmente un paciente o episodio sintético.','Pulsa Procesar en la ficha de la tarea y comprueba el resultado.','Reintenta tareas fallidas cuando la política lo permita.'],outputs:['Tareas persistidas y su responsable.','Intentos, resultados y errores.','Eventos de asignación y finalización.'],notes:'La cola es distinta de la cola de comités IA. Las tareas operativas tienen estados y reglas propios.'},
  incidents:{group:'OPERACIONES',nav:'Incidencias',title:'Centro de incidencias',purpose:'Permite inyectar incidencias técnicas u operativas y observar su investigación, revisión y escalado.',how:['Selecciona un tipo de incidencia sintética.','Describe el contexto y crea la incidencia.','Observa el agente responsable y el revisor.','Consulta las evidencias, comunicaciones y propuesta.','Cuando corresponda, Dirección debe autorizar la respuesta.','Al cerrar, revisa el informe post-incidencia.'],outputs:['Tablero de incidencias por estado y severidad.','Investigación y revisión por pares.','Solicitudes de aprobación y postmortems.'],notes:'Las incidencias son ejercicios de continuidad y calidad. No son alertas conectadas a infraestructura real.'},
  hl7:{group:'INTEROPERABILIDAD',nav:'Monitor HL7',title:'Monitor HL7 v2',purpose:'Permite inspeccionar los mensajes HL7 v2.5.1 creados por los flujos, su transporte MLLP, validación y ACK/NACK.',how:['Inicia un escenario que genere mensajes.','Selecciona un mensaje de la cola.','Inspecciona MSH, EVN, PID, PV1 y los segmentos propios del tipo de mensaje.','Comprueba el ACK/NACK y el resultado de validación.','En Comparar dos mensajes, elige dos envíos distintos y revisa los cambios campo a campo.'],outputs:['Mensaje original y su estructura.','Control ID MSH-10, tipo MSH-9 y versión MSH-12.','ACK/NACK, detección de duplicados y diff de secuencias.'],notes:'El transporte MLLP está limitado a loopback. La mensajería y sus validaciones son de laboratorio, no una conexión con un HIS externo.'},
  fhir:{group:'INTEROPERABILIDAD',nav:'Recursos FHIR',title:'Recursos FHIR',purpose:'Permite explorar los recursos FHIR R4 creados a partir de los eventos del hospital y consultar su versión e historial.',how:['Inicia una simulación para generar recursos.','Selecciona un recurso de la lista.','Inspecciona su JSON, referencias, estado y validez.','Consulta el historial de versiones cuando exista.','Exporta un Bundle para análisis o pruebas externas.'],outputs:['Patient, Encounter, ServiceRequest, Observation y otros recursos del escenario.','Historial de versiones.','Bundle FHIR de exportación.'],notes:'Los recursos son sintéticos. La exportación es útil para pruebas de interoperabilidad, no para intercambio clínico real.'},
  mapping:{group:'INTEROPERABILIDAD',nav:'Transformación',title:'Transformación · HL7 a FHIR',purpose:'Permite elegir perfiles locales de transformación y entender cómo se asignan campos HL7 a elementos FHIR.',how:['Abre Perfiles y reglas para seleccionar un perfil de transformación.','Revisa las reglas y transformaciones.','Aplica el perfil cuando no haya un flujo activo.','En Analizar mensaje, selecciona un envío para ver la traza campo a campo.'],outputs:['Reglas de origen y destino.','Transformaciones aplicadas.','Trazas de mapping por mensaje.'],notes:'Los perfiles incluidos son ejemplos configurables. Deben validarse con las especificaciones y acuerdos de implementación del sistema receptor antes de cualquier uso real.'},
  activity:{group:'SEGUIMIENTO',nav:'Registro',title:'Registro de actividad',purpose:'Es la cronología de auditoría funcional de la simulación. Reúne eventos, cambios de estado y comunicaciones entre agentes.',how:['Abre el módulo después de ejecutar operaciones o comités.','Revisa las acciones más recientes y filtra por identificador de flujo.','Inspecciona mensajes de agentes y su origen/destino.','Usa los identificadores de workflow para relacionar eventos.'],outputs:['Eventos de backend con categoría, agente, severidad y workflow.','Mensajes dirigidos entre agentes.','Trazabilidad de cambios y decisiones.'],notes:'El registro permite reconstruir la actividad del simulador. No equivale a una auditoría legal o clínica certificada.'},
  office:{group:'SEGUIMIENTO',nav:'Mi despacho',title:'Despacho de Dirección · supervisión humana',purpose:'Es el punto de control Human-in-the-Loop. Los agentes elevan propuestas, solicitudes y decisiones que requieren supervisión.',how:['Revisa las visitas y mensajes pendientes.','Abre la solicitud de autorización y lee su alcance.','Autoriza la solicitud o indica el motivo de rechazo.','Comprueba cómo cambia el flujo después de la decisión.'],outputs:['Bandeja de aprobaciones.','Correo interno de agentes.','Visitas al despacho y decisiones persistidas.'],notes:'Una aprobación autoriza únicamente la operación indicada dentro del simulador. No representa una autorización asistencial real.'}
};
function renderHelpNav(active='system') {
  const nav = $('help-nav');
  const groups = [...new Set(Object.values(MODULE_HELP).map(item => item.group))];
  nav.innerHTML = groups.map(group => `<div class="help-nav-group">${escapeHtml(group)}</div>${Object.entries(MODULE_HELP).filter(([,item])=>item.group===group).map(([id,item])=>`<button type="button" data-help-topic="${id}" class="${id===active?'active':''}">${escapeHtml(item.nav)}</button>`).join('')}`).join('');
}
function renderHelpArticle(view='system') {
  const doc = MODULE_HELP[view] || MODULE_HELP.system;
  const paths={agents:'Agentes y comités',command:'Resumen y registro → Indicadores',activity:'Resumen y registro → Registro',hl7:'HL7 y FHIR → Mensajes HL7',mapping:'HL7 y FHIR → Transformación',fhir:'HL7 y FHIR → Recursos FHIR',office:'Mi despacho',tasks:'Tareas',scenarios:'Incidencias y práctica → Escenarios',incidents:'Incidencias y práctica → Incidencias',operations:'Camas y agenda',pharmacy:'Farmacia'};
  $('help-title').textContent = paths[view]||doc.title;
  $('help-article').innerHTML = `<h3>${escapeHtml(doc.title)}</h3><h4>¿Para qué sirve?</h4><p>${escapeHtml(doc.purpose)}</p><h4>¿Cómo se utiliza?</h4><ol>${doc.how.map(item=>`<li>${escapeHtml(item)}</li>`).join('')}</ol><h4>¿Qué puedes obtener?</h4><ul>${doc.outputs.map(item=>`<li>${escapeHtml(item)}</li>`).join('')}</ul><div class="help-callout"><b>Alcance y limitaciones.</b> ${escapeHtml(doc.notes)}</div>`;
  renderHelpNav(view);
}
function openHelp(view='system') {
  const overlay = $('help-overlay');
  if (!overlay) return;
  state.helpReturnFocus = document.activeElement;
  overlay.hidden = false;
  document.body.classList.add('help-open');
  renderHelpArticle(view in MODULE_HELP ? view : 'system');
  $('help-close-btn').focus();
}
function closeHelp() {
  const overlay = $('help-overlay');
  if (!overlay || overlay.hidden) return;
  overlay.hidden = true;
  document.body.classList.remove('help-open');
  if (state.helpReturnFocus && typeof state.helpReturnFocus.focus === 'function') state.helpReturnFocus.focus();
}

function setView(view, pane) {
  if (view !== 'hospital' && state.scenePresentation) toggleScenePresentation(false);
  if (view !== 'hospital' && state.sceneTourActive) stopSceneTour(false);
  if (view !== 'hospital' && state.sceneImmersive) toggleSceneImmersive(false);
  const target = $(`view-${view}`);
  if (!target) {
    console.warn(`Unknown Hospital 24/7 view: ${view}`);
    return false;
  }
  state.activeView = view;
  document.querySelectorAll('.view').forEach(el => {
    const active = el === target;
    el.classList.toggle('active', active);
    el.hidden = !active;
    el.setAttribute('aria-hidden', String(!active));
  });
  document.querySelectorAll('.nav-item[data-view]').forEach(el => {
    const active = el.dataset.view === (areas.parent[view] || view);
    el.classList.toggle('active', active);
    if (active) el.setAttribute('aria-current', 'page');
    else el.removeAttribute('aria-current');
  });
  const labels = {hospital:'Hospital virtual',agents:'Agentes y comités',command:'Resumen del hospital',pharmacy:'Farmacia e inventario',scenarios:'Escenarios',operations:'Camas y agenda',tasks:'Cola de tareas',incidents:'Centro de incidencias',hl7:'Monitor HL7',fhir:'Recursos FHIR',mapping:'Transformación',activity:'Actividad',office:'Dirección'};
  const label = target.querySelector('.area-copy h1')?.textContent || labels[view] || 'Hospital';
  $('view-title').textContent = label;
  document.title = `${label} · Hospital 24/7`;
  areas.pane(view,pane);
  areas.refresh();
  closeSidebarNavigation();
  window.scrollTo(0, 0);
  return true;
}

// Delegated navigation survives dynamic content updates and avoids stale handlers.
document.addEventListener('click', event => {
  const nav = event.target.closest('[data-view]');
  if (nav) { event.preventDefault(); setView(nav.dataset.view); return; }
  const shortcut = event.target.closest('[data-goto]');
  if (shortcut) { event.preventDefault(); setView(shortcut.dataset.goto,shortcut.dataset.openPane); return; }
  const helpButton = event.target.closest('[data-help-for]');
  if (helpButton) { event.preventDefault(); openHelp(helpButton.dataset.helpFor); return; }
  const helpTopic = event.target.closest('[data-help-topic]');
  if (helpTopic) { event.preventDefault(); renderHelpArticle(helpTopic.dataset.helpTopic); return; }
});
$('help-open-btn').addEventListener('click', () => openHelp(state.activeView || 'hospital'));
$('help-close-btn').addEventListener('click', closeHelp);
$('help-close-footer').addEventListener('click', closeHelp);
$('help-overlay').addEventListener('click', event => { if (event.target.id === 'help-overlay') closeHelp(); });
document.addEventListener('keydown', event => { if (event.key === 'Escape') closeHelp(); if (event.key === 'Escape' && state.sceneTourActive) stopSceneTour(false); if (event.key === 'Escape' && state.sceneImmersive) toggleSceneImmersive(false); });
$('scene-zoom-in').addEventListener('click', () => { state.sceneAutoFollow = false; updateSceneFollowButton(); setSceneZoom(Math.min(2.4, state.sceneZoom + .16)); });
$('scene-zoom-out').addEventListener('click', () => { state.sceneAutoFollow = false; updateSceneFollowButton(); setSceneZoom(Math.max(1, state.sceneZoom - .16)); });
$('scene-fit').addEventListener('click', () => { state.sceneAutoFollow = false; state.sceneFollowZone = null; updateSceneFollowButton(); setSceneZoom(1); });
$('scene-center-selected')?.addEventListener('click', centerSceneSelection);
$('scene-motion-toggle')?.addEventListener('click', () => setSceneMotionPaused(!state.sceneMotionPaused));
function updateSceneFollowButton() {
  const button = $('scene-follow');
  if (!button) return;
  button.classList.toggle('active', state.sceneAutoFollow);
  button.setAttribute('aria-pressed', String(state.sceneAutoFollow));
  button.textContent = state.sceneAutoFollow ? 'Siguiendo actividad' : 'Seguir actividad';
}
$('scene-follow')?.addEventListener('click', () => {
  state.sceneAutoFollow = !state.sceneAutoFollow;
  state.sceneFollowZone = null;
  updateSceneFollowButton();
  if (state.sceneAutoFollow && state.snapshot) setSceneFocus(focusZoneFromStep(state.snapshot.simulation?.current_step || ''));
  else setSceneZoom(1);
});
function toggleSceneImmersive(force=null) {
  if (!scenePanel) return;
  if (force===false && state.sceneTourActive) stopSceneTour(false);
  state.sceneImmersive = force === null ? !state.sceneImmersive : !!force;
  scenePanel.classList.toggle('is-immersive', state.sceneImmersive);
  document.body.classList.toggle('scene-immersive-open', state.sceneImmersive);
  const button = $('scene-immersive');
  if (button) button.textContent = state.sceneImmersive ? 'Salir de inmersivo' : 'Modo inmersivo';
}
$('scene-immersive').addEventListener('click', () => toggleSceneImmersive());

$('sidebar-toggle').addEventListener('click', () => {
  const shell = document.querySelector('.app-shell');
  const toggle = $('sidebar-toggle');
  if (window.matchMedia('(max-width: 850px)').matches) {
    const open = document.body.classList.toggle('sidebar-open');
    toggle.setAttribute('aria-expanded', String(open));
    toggle.title = open ? 'Cerrar navegación' : 'Abrir navegación';
  } else {
    const collapsed = shell.classList.toggle('sidebar-collapsed');
    toggle.setAttribute('aria-expanded', String(!collapsed));
    toggle.title = collapsed ? 'Expandir navegación' : 'Contraer navegación';
  }
});
$('sidebar-scrim').addEventListener('click', closeSidebarNavigation);
document.addEventListener('keydown', event => { if (event.key === 'Escape') closeSidebarNavigation(); });
window.addEventListener('resize', () => {
  if (!window.matchMedia('(max-width: 850px)').matches) closeSidebarNavigation();
  else document.querySelector('.app-shell').classList.remove('sidebar-collapsed');
});
$('start-btn').addEventListener('click', async () => {
  try {
    const count=Number($('tsize').value);
    const adaptive=$('longMode').value==='adaptive',randomized=adaptive||$('longMode').value==='random', seedText=$('seed').value.trim();
    if(randomized && !/^[0-9]{0,9}$/.test(seedText)){toast('Usa hasta nueve cifras para la semilla.','error');return}
    const result = await api(count?'/api/shift/start':'/api/simulation/start',{method:'POST',body:JSON.stringify({count,randomized,cadence:$('rate').value,scenario:adaptive?'adaptive':$('pattern').value,portal:$('portal').value,complaint:$('complaint').value,level:$('portal').value==='urgencias'?Number($('level').value):0,complexity:$('complexity').value,interactive:$('handsOn').checked,seed:randomized&&seedText?Number(seedText):null,longitudinal:$('longMode').value==='story',first:$('tfirst').value===''?null:Number($('tfirst').value)})});
    if (result.started) toast('Simulación iniciada · ' + result.workflow_id);
    else toast(result.reason || 'La simulación ya está activa.');
    await refresh();
  } catch (e) { toast(`No se pudo iniciar: ${e.message}`,'error'); }
});
$('reset-btn').addEventListener('click', async () => {
  try { await api('/api/simulation/reset',{method:'POST',body:'{}'}); state.selectedMessage=null; state.selectedResource=null; state.resourceHistoryCache={}; state.resourceHistoryLoading={}; state.detailVersion=null; state.hl7DetailVersion=null; document.querySelectorAll('[data-find]').forEach(input=>areas.clear(input.dataset.find)); toast('Hospital reiniciado.'); await refresh(); }
  catch(e) { toast(`No se pudo reiniciar: ${e.message}`,'error'); }
});
$('compare-btn').addEventListener('click', compareSelectedMessages);
$('apply-mapping-btn').addEventListener('click', applyMappingProfile);
$('trace-mapping-btn').addEventListener('click', traceSelectedMapping);
$('export-bundle-btn').addEventListener('click', exportFhirBundle);
$('appointment-form').addEventListener('submit', createAppointment);
$('incident-form').addEventListener('submit', injectIncident);
$('task-form').addEventListener('submit', createWorkTask);
$('transfer-form').addEventListener('submit', transferPatient);
$('pharmacy-stock-form').addEventListener('submit', adjustPharmacyStock);
$('pharmacy-reservation-form').addEventListener('submit', createPharmacyReservation);
$('agent-mission-form').addEventListener('submit', createAgentMission);
$('agent-proactive-scan').addEventListener('click', scanAgentSignals);
$('agent-knowledge-search').addEventListener('click', searchAgentKnowledge);
$('agent-knowledge-import-form').addEventListener('submit', addAgentKnowledgeDocument);
$('agent-knowledge-documents').addEventListener('click', (event) => {
  const button = event.target.closest('[data-delete-knowledge-doc]');
  if (button) deleteAgentKnowledgeDocument(button.dataset.deleteKnowledgeDoc, button);
});
$('agent-knowledge-query').addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); searchAgentKnowledge(); } });

function updateConnectionStatus() {
  const box = $('connection-status');
  const label = $('connection-label');
  const dot = $('connection-dot');
  if (!box || !label || !dot) return;
  box.classList.toggle('offline', !state.apiConnected);
  box.classList.toggle('live', state.apiConnected && state.wsConnected);
  label.textContent = !state.apiConnected ? 'API SIN CONEXIÓN' : state.wsConnected ? 'EN VIVO' : 'API CONECTADA';
  dot.title = state.wsConnected ? 'WebSocket conectado' : state.apiConnected ? 'Actualización HTTP activa' : 'No se puede conectar con el backend';
}

async function refresh() {
  if (state.refreshInFlight) return state.refreshInFlight;
  state.refreshInFlight = (async () => {
    try {
      const snapshot = await api('/api/state');
      state.snapshot = snapshot;
      state.apiConnected = true;
      updateConnectionStatus();
      renderAll();
      return snapshot;
    } catch (e) {
      state.apiConnected = false;
      updateConnectionStatus();
      const step = $('simulation-step');
      if (step && !state.snapshot) step.textContent = 'No se puede cargar el hospital. Comprueba que el servidor sigue abierto en PowerShell.';
      console.warn('Refresh failed', e);
      return null;
    } finally {
      state.refreshInFlight = null;
    }
  })();
  return state.refreshInFlight;
}

function queueRefresh() {
  if (state.pageSuspended || state.refreshTimer) return;
  state.refreshTimer = setTimeout(() => { state.refreshTimer = null; refresh(); }, 140);
}

function connectWebSocket() {
  if (state.pageSuspended || document.visibilityState === 'hidden') return;
  if (state.ws && (state.ws.readyState === WebSocket.OPEN || state.ws.readyState === WebSocket.CONNECTING)) return;
  if (state.wsReconnectTimer) { clearTimeout(state.wsReconnectTimer); state.wsReconnectTimer = null; }
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  let ws;
  try { ws = new WebSocket(`${protocol}//${location.host}/ws`); }
  catch (error) { console.warn('WebSocket creation failed', error); scheduleWebSocketReconnect(); return; }
  state.ws = ws;
  ws.onopen = () => {
    if (state.ws !== ws) return;
    state.wsConnected = true;
    updateConnectionStatus();
    if (state.wsPingTimer) clearInterval(state.wsPingTimer);
    state.wsPingTimer = setInterval(() => {
      if (state.ws === ws && ws.readyState === WebSocket.OPEN) {
        try { ws.send(JSON.stringify({type:'ping', at:Date.now()})); } catch {}
      }
    }, 25000);
  };
  ws.onmessage = (event) => {
    try {
      const message = JSON.parse(event.data);
      if (message.type === 'snapshot') { state.snapshot = message.data; state.apiConnected = true; updateConnectionStatus(); renderAll(); }
      else queueRefresh();
    } catch { queueRefresh(); }
  };
  ws.onclose = () => {
    if (state.ws === ws) state.ws = null;
    state.wsConnected = false;
    if (state.wsPingTimer) { clearInterval(state.wsPingTimer); state.wsPingTimer = null; }
    updateConnectionStatus();
    scheduleWebSocketReconnect();
  };
  ws.onerror = () => { try { ws.close(); } catch {} };
}

function scheduleWebSocketReconnect() {
  if (state.pageSuspended || document.visibilityState === 'hidden' || state.wsReconnectTimer) return;
  state.wsReconnectTimer = setTimeout(() => {
    state.wsReconnectTimer = null;
    connectWebSocket();
  }, 1800);
}

function startRealtimeLoops() {
  if (!state.pollTimer) state.pollTimer = setInterval(refresh, 2600);
  if (!state.signalTimer) state.signalTimer = setInterval(loadAgentSignals, 30000);
  if (!state.evaluationTimer) state.evaluationTimer = setInterval(loadAgentEvaluation, 45000);
}

function suspendRealtime() {
  state.pageSuspended = true;
  if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  if (state.signalTimer) { clearInterval(state.signalTimer); state.signalTimer = null; }
  if (state.evaluationTimer) { clearInterval(state.evaluationTimer); state.evaluationTimer = null; }
  if (state.refreshTimer) { clearTimeout(state.refreshTimer); state.refreshTimer = null; }
  if (state.wsReconnectTimer) { clearTimeout(state.wsReconnectTimer); state.wsReconnectTimer = null; }
  if (state.wsPingTimer) { clearInterval(state.wsPingTimer); state.wsPingTimer = null; }
  const ws = state.ws;
  state.ws = null;
  state.wsConnected = false;
  if (ws && ws.readyState < WebSocket.CLOSING) { try { ws.close(1000, 'pagehide'); } catch {} }
  updateConnectionStatus();
}

function resumeRealtime() {
  state.pageSuspended = false;
  startRealtimeLoops();
  refresh();
  connectWebSocket();
}

window.addEventListener('pagehide', suspendRealtime);
window.addEventListener('pageshow', event => { if (event.persisted) resumeRealtime(); });
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible' && !state.pageSuspended) {
    connectWebSocket();
    refresh();
  }
});

function renderAll() {
  if (!state.snapshot) return;
  const s = state.snapshot;
  renderHeader(s);
  window.renderWard?.(s);
  renderOverviewMetrics(s);
  renderHospitalVisualization(s);
  ensureSelectedAgent(s.agents || []);
  renderAgents(s.agents || []);
  renderPatientFlows(s);
  renderHospitalSpotlight(s);
  renderHospitalHandoffs(s);
  renderHospitalScene(s);
  renderEvents(s.events || []);
  renderAgentMessages(s.agent_messages || []);
  renderMessages(s.messages || []);
  renderResources(s.resources || []);
  renderApprovals(s.approvals || []);
  renderMail(s.mail || []);
  renderOfficeVisits(s.office_visits || [], s.agent_missions || [], s.approvals || []);
  renderOperations(s.beds || [], s.appointments || []);
  renderTasks(s.tasks || []);
  renderIncidents(s.incidents || []);
  renderAgentMemories(s.agent_memories || []);
  renderAgentWorkbench(s);
  renderPostmortems(s.postmortems || []);
  renderAnalytics(s.analytics || {});
  renderAgentNetwork(s);
  renderPharmacy(s.pharmacy_inventory || [], s.pharmacy_reservations || [], s.pharmacy_movements || []);
  renderMapping(s.mapping || {profiles:[],active_profile:'h24_default'}, s.messages || []);
  areas.refresh();
  $('hl7-count').textContent = (s.messages || []).length;
  $('fhir-count').textContent = (s.resources || []).length;
  $('incident-count').textContent = (s.incidents || []).filter(i => ['open','investigating','waiting_approval'].includes(i.status)).length;
  $('task-count').textContent = (s.tasks || []).filter(t => ['queued','in_progress','failed'].includes(t.status)).length;
  $('event-count').textContent = (s.events || []).length;
  $('hl7-total').textContent = (s.messages || []).length;
  $('mllp-accepted').textContent = (s.messages||[]).filter(m=>m.status==='accepted').length;
  $('mllp-problems').textContent = (s.messages||[]).filter(m=>['rejected','duplicate'].includes(m.status)).length;
  $('fhir-total').textContent = (s.resources || []).length;
  $('activity-total').textContent = $('event-timeline').querySelectorAll('.timeline-item').length;
  $('agent-active-count').textContent = (s.agents || []).filter(a => !['idle'].includes(a.status)).length;
  $('llm-label').textContent = s.runtime?.ollama_available ? `Ollama · ${s.runtime.model}` : 'Modo local determinista';
  $('graph-label').textContent = s.runtime?.langgraph_available ? `LangGraph · ${s.runtime?.checkpoint_mode || 'activo'}` : 'Modo compatible';
  if (s.runtime?.last_error && !s.runtime?.ollama_available) $('llm-label').title = s.runtime.last_error;
}

function renderOverviewMetrics(s) {
  const beds = s.beds || [];
  const occupied = beds.filter(bed => bed.status === 'occupied').length;
  const occupancy = beds.length ? Math.round((occupied / beds.length) * 100) : null;
  $('overview-occupancy').textContent = occupancy == null ? '—' : `${occupancy}%`;
  $('overview-beds-note').textContent = beds.length ? `${occupied} de ${beds.length} camas ocupadas` : 'Sin camas registradas';

  const tasks = s.tasks || [];
  const queued = tasks.filter(task => task.status === 'queued').length;
  const inProgress = tasks.filter(task => task.status === 'in_progress').length;
  $('overview-active-tasks').textContent = queued + inProgress;
  $('overview-tasks-note').textContent = `${queued} en cola · ${inProgress} en curso`;

  const messages = s.messages || [];
  $('overview-hl7-total').textContent = Number(s.mllp?.received_count ?? messages.length);
  $('overview-hl7-note').textContent = `${Number(s.mllp?.accepted_count || 0)} ACK positivos`;

  const activeSignals = (s.proactive_signals || []).filter(signal => ['open','investigating','mission_created'].includes(signal.status));
  const activeIncidents = (s.incidents || []).filter(incident => ['open','investigating','waiting_approval'].includes(incident.status)).length;
  $('overview-open-signals').textContent = activeSignals.length;
  $('overview-signals-note').textContent = `${activeIncidents} incidencias en seguimiento`;
}

function renderHeader(s) {
  const sim = s.simulation || {};
  const status = sim.status || 'idle';
  const pill = document.querySelector('.scenario-pill');
  pill.classList.toggle('running', status === 'running');
  pill.classList.toggle('waiting', status === 'waiting_approval');
  const labels = {idle:'EN ESPERA',running:'EN EJECUCIÓN',waiting_approval:'REQUIERE APROBACIÓN',completed:'COMPLETADO',paused:'PAUSADO',error:'ERROR'};
  $('simulation-status').textContent = labels[status] || status.toUpperCase();
  const idleHint = 'Pulsa «Iniciar simulación» para activar el recorrido de admisión, laboratorio, farmacia e interoperabilidad.';
  $('simulation-step').textContent = sim.current_step || (status === 'idle' ? idleHint : 'Preparado para iniciar');
  $('start-btn').disabled = status === 'running' || status === 'waiting_approval';
  $('start-btn').innerHTML = status === 'running' ? '<span>◌</span> En ejecución' : status === 'waiting_approval' ? '<span>Ⅱ</span> Esperando aprobación' : status === 'completed' ? '<span>↻</span> Repetir simulación' : '<span>▶</span> Iniciar simulación';
  updateConnectionStatus();
}

const toolLabel = key => ({
  inspect_department_load:'Carga y camas',inspect_active_incidents:'Incidencias abiertas',
  inspect_interoperability:'Mensajes y recursos',inspect_pharmacy_stock:'Existencias',
  validate_latest_hl7:'Validar el último HL7',inspect_fhir_consistency:'Coherencia FHIR',
  inspect_runtime_health:'Estado del sistema',search_protocols:'Buscar procedimientos'
})[key] || String(key||'Herramienta').replaceAll('_',' ');
const agentColors = {...Object.fromEntries(units.map(k=>[k,'#487764'])),welcome:'#bc775c',capacity:'#567a6e',porter:'#9075a2',records:'#55728b',supervisor:'#8b77b8',admissions:'#4b91a1',doctor:'#5d85b7',nurse:'#4c9b82',lab:'#b17d55',pharmacy:'#a58b4c',interop:'#5c8e9d',auditor:'#7a8791',it:'#6d8294'};
const agentInitials = {...Object.fromEntries(units.map(k=>[k,specialists[k][0].slice(0,2).toUpperCase()])),welcome:'AL',capacity:'BR',porter:'LE',records:'VE',supervisor:'DV',admissions:'LU',doctor:'AM',nurse:'MA',lab:'IR',pharmacy:'PA',interop:'NO',auditor:'AX',it:'HU'};
const statusLabels = {idle:'DISPONIBLE',working:'TRABAJANDO',communicating:'COMUNICANDO',waiting:'ESPERANDO'};
const agentNames = {...Object.fromEntries(units.map(k=>[k,specialists[k][0]])),welcome:'Alma',capacity:'Bruno',porter:'Leo',records:'Vera',supervisor:'Dr. Vega',admissions:'Lucía',doctor:'Dra. Martín',nurse:'Marcos',lab:'Irene',pharmacy:'Pablo',interop:'Nora',auditor:'Álex',it:'Hugo'};
const personNameToAgentId = {Dirección:'supervisor','Dr. Vega':'supervisor','Lucía':'admissions','Dra. Martín':'doctor','Marcos':'nurse','Irene':'lab','Pablo':'pharmacy','Nora':'interop','Álex':'auditor','Hugo':'it'};
const hospitalZoneMeta = {
  admisiones:{title:'Admisiones', hint:'registros y citas', accent:'#699b9a'},
  urgencias:{title:'Urgencias', hint:'triaje y valoración', accent:'#6e91b0'},
  hospitalizacion:{title:'Hospitalización', hint:'camas y cuidados', accent:'#6d9d8b'},
  laboratorio:{title:'Laboratorio', hint:'muestras y resultados', accent:'#8d9eaa'},
  farmacia:{title:'Farmacia', hint:'stock y dispensación', accent:'#aa966e'},
  interoperabilidad:{title:'Interoperabilidad', hint:'HL7 / FHIR', accent:'#6c929e'},
  direccion:{title:'Dirección', hint:'HITL y decisiones', accent:'#897eaa'},
  sala_reuniones:{title:'Sala de reuniones', hint:'comités en curso', accent:'#6d9d8b'},
};
const agentZoneById = {supervisor:'direccion',admissions:'admisiones',doctor:'urgencias',nurse:'hospitalizacion',lab:'laboratorio',pharmacy:'farmacia',interop:'interoperabilidad',auditor:'interoperabilidad',it:'interoperabilidad'};
const incidentZoneByType = {duplicate_hl7:'interoperabilidad',lab_delay:'laboratorio',bed_capacity:'hospitalizacion',identity_mismatch:'admisiones',fhir_validation:'interoperabilidad',system_outage:'interoperabilidad'};
const domainZoneMap = {operations:'hospitalizacion',interop:'interoperabilidad',pharmacy:'farmacia',quality:'direccion',continuity:'interoperabilidad'};
function shortTaskLabel(value, limit=28) { const text = String(value || '').trim(); return text.length > limit ? `${text.slice(0, Math.max(0, limit - 1)).trim()}…` : text; }
function locationToZone(location) { return location === 'office' ? 'direccion' : (location || 'admisiones'); }
function prettifyLocation(location) {
  return ({admisiones:'Admisiones',urgencias:'Urgencias',hospitalizacion:'Hospitalización',laboratorio:'Laboratorio',farmacia:'Farmacia',interoperabilidad:'Interoperabilidad',direccion:'Dirección',office:'Dirección',sala_reuniones:'Sala de reuniones'})[location] || 'Hospital';
}
function prettyTaskStatus(status) {
  return ({queued:'en cola',in_progress:'en curso',failed:'con incidencias',completed:'completada'})[status] || 'activa';
}
function agentIdFromDisplayName(name='') {
  if (personNameToAgentId[name]) return personNameToAgentId[name];
  const normalized = String(name || '').trim().toLowerCase();
  return Object.entries(agentNames).find(([,label]) => label.toLowerCase() === normalized)?.[0] || null;
}
function ensureSelectedAgent(agents=[]) {
  const visible = (agents || []).filter(agent => agent.id !== 'auditor');
  if (!visible.length) { state.selectedAgent = null; return null; }
  const current = visible.find(agent => agent.id === state.selectedAgent);
  if (current) return current.id;
  const active = visible.find(agent => agent.status !== 'idle');
  state.selectedAgent = (active || visible[0]).id;
  return state.selectedAgent;
}
function buildHospitalHandoffs(snapshot, {limit=6}={}) {
  const handoffs = [];
  const messages = [...(snapshot.agent_messages || [])].reverse();
  messages.forEach(message => {
    const fromId = agentIdFromDisplayName(message.sender);
    const toId = agentIdFromDisplayName(message.recipient);
    if (!fromId && !toId) return;
    handoffs.push({
      kind:'Mensaje',
      fromId: fromId || 'supervisor',
      toId: toId || 'supervisor',
      route: `${message.sender} → ${message.recipient}`,
      summary: shortTaskLabel(message.subject ? `${message.subject} · ${message.body}` : message.body, 90),
      time: timeOnly(message.timestamp),
      tags:[message.workflow_id ? `WF ${String(message.workflow_id).slice(-4)}` : 'directo', 'agente'],
    });
  });
  const missions = [...(snapshot.agent_missions || [])].filter(mission => ['running','pending_review','queued'].includes(mission.status));
  missions.forEach(mission => {
    const participants = mission.participants || [];
    if (!participants.length) return;
    const first = participants[0];
    const last = participants[participants.length - 1];
    handoffs.push({
      kind:'Comité',
      fromId:first,
      toId:mission.status === 'pending_review' ? 'supervisor' : last,
      route: mission.status === 'pending_review'
        ? `${agentNames[first] || first} → Dirección`
        : participants.map(id => agentNames[id] || id).join(' ↔ '),
      summary: shortTaskLabel(mission.title || mission.objective || 'Comité en curso', 90),
      time: timeOnly(mission.updated_at || mission.created_at),
      tags:[missionStatusNames[mission.status] || mission.status, domainNames[mission.domain] || mission.domain],
    });
  });
  const tasks = [...(snapshot.tasks || [])].filter(task => ['in_progress','failed'].includes(task.status));
  tasks.forEach(task => {
    const assignee = task.assignee;
    if (!assignee) return;
    handoffs.push({
      kind:'Tarea',
      fromId:assignee,
      toId:assignee,
      route:`${agentNames[assignee] || assignee} · ${prettyTaskStatus(task.status)}`,
      summary: shortTaskLabel(task.title || task.description || 'Actividad operativa', 90),
      time: timeOnly(task.updated_at || task.created_at),
      tags:[task.priority || 'routine', task.department || 'hospital'],
    });
  });
  const unique = [];
  const seen = new Set();
  handoffs.forEach(item => {
    const key = `${item.kind}|${item.route}|${item.summary}`;
    if (seen.has(key)) return;
    seen.add(key);
    unique.push(item);
  });
  return unique.slice(0, limit);
}
function buildHospitalVisualization(snapshot) {
  const agents = snapshot.agents || [];
  const tasks = (snapshot.tasks || []).filter(task => ['queued','in_progress','failed'].includes(task.status));
  const incidents = (snapshot.incidents || []).filter(item => ['open','investigating','waiting_approval','error'].includes(item.status));
  const signals = (snapshot.proactive_signals || []).filter(item => ['open','investigating','mission_created'].includes(item.status));
  const appointments = snapshot.appointments || [];
  const beds = snapshot.beds || [];
  const messages = snapshot.messages || [];
  const resources = snapshot.resources || [];
  const approvals = (snapshot.approvals || []).filter(item => item.status === 'pending');
  const missions = snapshot.agent_missions || [];
  const queue = snapshot.mission_queue || {};
  const medBeds = beds.filter(bed => String(bed.bed_id || '').startsWith('MED-'));
  const obsBeds = beds.filter(bed => String(bed.bed_id || '').startsWith('OBS-'));
  const intensive=beds.filter(b=>b.ward_code==='UCI');
  const occupiedMed = medBeds.filter(bed => bed.status === 'occupied').length;
  const occupiedObs = obsBeds.filter(bed => bed.status === 'occupied').length;
  const lowStock = (snapshot.pharmacy_inventory || []).filter(item => item.low_stock).length;
  const activeMeeting = missions.find(mission => mission.status === 'running');
  const bedStatuses = Object.fromEntries(beds.map(bed => [bed.bed_id, bed]));
  const handoffs = buildHospitalHandoffs(snapshot, {limit:6});
  const communicationPairs = handoffs.filter(item => item.fromId && item.toId).map(item => ({
    from:item.fromId, to:item.toId, kind:item.kind, label:item.kind === 'Comité' ? 'COMITÉ' : item.kind === 'Mensaje' ? 'MSG' : 'TASK'
  }));
  const zones = {};
  Object.entries(hospitalZoneMeta).forEach(([zoneId, meta]) => {
    const zoneAgents = agents.filter(agent => zoneId === 'sala_reuniones' ? agent.location === 'sala_reuniones' : locationToZone(agent.location) === zoneId);
    const zoneTasks = tasks.filter(task => agentZoneById[task.assignee] === zoneId);
    const zoneIncidents = incidents.filter(item => (agentZoneById[item.assigned_agent] || agentZoneById[item.reviewer_agent] || incidentZoneByType[item.incident_type]) === zoneId);
    const zoneSignals = signals.filter(item => (agentZoneById[item.agent_id] || domainZoneMap[item.domain]) === zoneId);
    let summary = `${zoneTasks.length} tarea(s) activas`;
    let primary = `${zoneAgents.length} agente(s)`;
    if (zoneId === 'admisiones') { primary = `${appointments.length} cita(s)`; summary = `${zoneTasks.length} tareas · ${approvals.length} aprobaciones pendientes`; }
    else if (zoneId === 'urgencias') { primary = `${zoneTasks.length} tarea(s)`; summary = `${zoneAgents.filter(agent => agent.status !== 'idle').length} agente(s) en movimiento`; }
    else if (zoneId === 'hospitalizacion') { primary = `${occupiedMed}/${medBeds.length || 0} camas`; summary = `${occupiedObs}/${obsBeds.length || 0} observación · ${intensive.filter(b=>b.status==="occupied").length}/${intensive.length} UCI`; }
    else if (zoneId === 'laboratorio') { primary = `${zoneTasks.length} cola`; summary = `${messages.filter(msg => String(msg.message_type || '').startsWith('ORU') || String(msg.message_type || '').startsWith('ORM')).length} HL7 clínicos`; }
    else if (zoneId === 'farmacia') { primary = `${lowStock} bajo mínimo`; summary = `${zoneTasks.length} tareas · ${(snapshot.pharmacy_reservations || []).filter(item => item.status === 'reserved').length} reservas`; }
    else if (zoneId === 'interoperabilidad') { primary = `${messages.length} HL7`; summary = `${resources.length} FHIR · ${zoneTasks.length} tareas`; }
    else if (zoneId === 'direccion') { primary = `${approvals.length} HITL`; summary = `${Number(queue.pending_review || 0)} comité(s) en Dirección`; }
    else if (zoneId === 'sala_reuniones') { primary = activeMeeting ? '1 comité en curso' : `${Number(queue.queued || 0)} en cola`; summary = activeMeeting ? shortTaskLabel(activeMeeting.title, 44) : 'Comités en espera del motor local'; }
    const tone = zoneIncidents.length ? 'alert' : zoneSignals.length ? 'warning' : (zoneTasks.length || zoneAgents.some(agent => agent.status !== 'idle') || zoneId === 'sala_reuniones' && activeMeeting) ? 'active' : 'idle';
    const stateLabel = tone === 'alert' ? 'Alerta' : tone === 'warning' ? 'Atención' : tone === 'active' ? 'Activo' : 'Estable';
    const load = Math.max(0.08, Math.min(1, (zoneTasks.length + zoneSignals.length + zoneIncidents.length * 2 + zoneAgents.filter(agent => agent.status !== 'idle').length) / 6));
    zones[zoneId] = { ...meta, zoneId, activeAgents: zoneAgents.length, activeTasks: zoneTasks.length, alerts: zoneIncidents.length + zoneSignals.length, stateLabel, tone, load, primary, summary };
  });
  const focusCards = [
    {title:'Cola de comités', eyebrow:'CONSEJO DE AGENTES', tag:`${Number(queue.queued || 0)} EN COLA`, detail: activeMeeting ? `Comité en curso: ${shortTaskLabel(activeMeeting.title, 54)}` : 'Sin comité en ejecución en este momento.', pills:[`${Number(queue.running || 0)} deliberando`, `${Number(queue.pending_review || 0)} en Dirección`, '1 motor local']},
    {title:'Interoperabilidad en vivo', eyebrow:'HL7 / FHIR', tag:`${messages.length} HL7`, detail: messages[0] ? `Último mensaje: ${messages[0].message_type || 'HL7'} · ${messages[0].control_id || 'sin control ID'}` : 'Todavía no se han recibido mensajes HL7 en la sesión.', pills:[`${Number(snapshot.mllp?.accepted_count || 0)} ACK OK`, `${resources.length} recursos`, `${Number(snapshot.mllp?.duplicate_count || 0)} duplicados`]},
    {title:'Riesgos operativos', eyebrow:'RADAR', tag:`${signals.length + incidents.length} ABIERTOS`, detail: incidents[0]?.title || signals[0]?.title || 'No hay alertas críticas abiertas.', pills:[`${signals.length} señales`, `${incidents.length} incidencias`, `${approvals.length} decisiones HITL`] },
    {title:'Modelo local compacto', eyebrow:'PRESUPUESTO IA', tag:(snapshot.runtime?.ollama_available ? 'OLLAMA' : 'DETERMINISTA'), detail:`${snapshot.runtime?.model || 'motor local'} · inferencia serializada para proteger memoria y latencia.`, pills:['2 herramientas / turno','2 fragmentos RAG','2 rondas de contraste','1 tercer experto']}
  ];
  return { zones, focusCards, bedStatuses, communicationPairs, handoffs, ticker: handoffs[0] || null };
}
function renderHospitalVisualization(snapshot) {
  const viz = buildHospitalVisualization(snapshot);
  state.hospitalVisualization = viz;
  const zoneTarget = $('hospital-zone-cards');
  if (zoneTarget) {
    const order = ['admisiones','urgencias','hospitalizacion','laboratorio','farmacia','interoperabilidad','direccion'];
    zoneTarget.innerHTML = order.map(zoneId => {
      const zone = viz.zones[zoneId];
      return `<article class="hospital-zone-card"><div class="hospital-zone-head"><div><strong>${escapeHtml(zone.title)}</strong><small>${escapeHtml(zone.hint)}</small></div><span class="hospital-zone-state ${escapeHtml(zone.tone)}">${escapeHtml(zone.stateLabel)}</span></div><div class="hospital-zone-summary"><b>${escapeHtml(zone.primary)}</b> · ${escapeHtml(zone.summary)}</div><div class="hospital-zone-metrics"><div><b>${Number(zone.activeAgents || 0)}</b><span>agentes</span></div><div><b>${Number(zone.activeTasks || 0)}</b><span>tareas</span></div><div><b>${Number(zone.alerts || 0)}</b><span>alertas</span></div></div><div class="hospital-zone-bar"><span style="width:${Math.round(zone.load * 100)}%"></span></div></article>`;
    }).join('');
  }
  const focusTarget = $('hospital-focus-feed');
  if (focusTarget) focusTarget.innerHTML = viz.focusCards.map(card => `<article class="hospital-focus-card"><div class="hospital-focus-card-head"><div><strong>${escapeHtml(card.title)}</strong><small>${escapeHtml(card.eyebrow)}</small></div><span class="hospital-zone-state active">${escapeHtml(card.tag)}</span></div><p>${escapeHtml(card.detail)}</p><div class="hospital-focus-pills">${(card.pills || []).map(item => `<span>${escapeHtml(item)}</span>`).join('')}</div></article>`).join('');
}
function buildHospitalSpotlight(snapshot) {
  const agents = (snapshot.agents || []).filter(agent => agent.id !== 'auditor');
  if (!agents.length) return null;
  ensureSelectedAgent(agents);
  const agent = agents.find(item => item.id === state.selectedAgent) || agents[0];
  if (!agent) return null;
  const tasks = snapshot.tasks || [];
  const events = snapshot.events || [];
  const messages = snapshot.agent_messages || [];
  const missions = snapshot.agent_missions || [];
  const task = [...tasks].reverse().find(item => item.assignee === agent.id) || null;
  const latestEvent = [...events].reverse().find(item => item.agent_id === agent.id) || null;
  const latestMessage = [...messages].reverse().find(item => item.sender === agent.name || item.recipient === agent.name || (agent.id === 'supervisor' && (item.sender === 'Dirección' || item.recipient === 'Dirección'))) || null;
  const mission = [...missions].reverse().find(item => (item.participants || []).includes(agent.id)) || null;
  const zoneId = agent.location === 'sala_reuniones' ? 'sala_reuniones' : locationToZone(agent.location);
  const zone = state.hospitalVisualization?.zones?.[zoneId] || null;
  const runtime = state.agentCatalog?.runtime || snapshot.runtime || {};
  const limits = runtime.constraints || {};
  const nextAction = agent.status === 'waiting'
    ? 'Esperando decisión humana o aprobación HITL para continuar.'
    : agent.status === 'communicating'
      ? 'Intercambiando información y dejando contexto útil para otros agentes.'
      : agent.status === 'working'
        ? 'Ejecutando una tarea operativa con contexto acotado para el modelo local.'
        : 'Disponible para asumir la siguiente tarea del hospital.';
  return {
    agent, task, latestEvent, latestMessage, mission, zone,
    pills:[
      `${Number(limits.max_tool_calls_per_turn || 2)} herramientas`,
      `${Number(limits.max_rag_chunks_per_query || 2)} fragmentos RAG`,
      `${Number(limits.max_follow_up_turns || 2)} rondas`,
      `${Number(limits.max_additional_specialists || 1)} tercer experto`
    ],
    nextAction,
  };
}
function renderHospitalSpotlight(snapshot) {
  const target = $('hospital-agent-spotlight');
  if (!target) return;
  const spotlight = buildHospitalSpotlight(snapshot);
  if (!spotlight) {
    target.innerHTML = '<div class="empty-state">No hay agentes para mostrar.</div>';
    return;
  }
  const { agent, task, latestEvent, latestMessage, mission, zone, pills, nextAction } = spotlight;
  target.innerHTML = `<article class="hospital-agent-card"><div class="hospital-agent-top"><div class="hospital-agent-ident"><span class="agent-avatar" style="background:${agentColors[agent.id] || '#71858d'}">${agentInitials[agent.id] || 'AG'}</span><div><strong>${escapeHtml(agent.name)}</strong><small>${escapeHtml([...new Set([agent.role,agent.department])].filter(Boolean).join(" · "))}</small></div></div><span class="hospital-agent-status ${escapeHtml(agent.status)}">${escapeHtml(statusLabels[agent.status] || agent.status)}</span></div><div class="hospital-agent-task"><b>Tarea actual</b><p>${escapeHtml(task?.title || agent.task || 'Sin tarea activa en este momento.')}</p></div><div class="hospital-agent-grid"><div><b>${escapeHtml(prettifyLocation(agent.location))}</b><span>ubicación</span></div><div><b>${escapeHtml(zone?.stateLabel || 'Estable')}</b><span>estado del área</span></div><div><b>${task ? escapeHtml(prettyTaskStatus(task.status)) : '—'}</b><span>estado de la tarea</span></div><div><b>${escapeHtml(mission?.title ? shortTaskLabel(mission.title, 20) : 'Sin comité')}</b><span>comité</span></div></div><div class="hospital-agent-note"><b>Último movimiento</b><p>${escapeHtml(latestEvent?.detail || latestEvent?.title || 'Sin eventos recientes registrados para este agente.')}</p></div><div class="hospital-agent-note"><b>Último handoff</b><p>${escapeHtml(latestMessage ? `${latestMessage.sender} → ${latestMessage.recipient} · ${shortTaskLabel(latestMessage.subject || latestMessage.body, 80)}` : 'Aún no hay intercambio reciente asociado a este agente.')}</p></div><div class="hospital-agent-note"><b>Próxima acción probable</b><p>${escapeHtml(nextAction)}</p></div><div class="hospital-agent-pills">${pills.map(item => `<span>${escapeHtml(item)}</span>`).join('')}</div></article>`;
}
function renderHospitalHandoffs(snapshot) {
  const target = $('hospital-handoff-list');
  if (!target) return;
  const handoffs = state.hospitalVisualization?.handoffs || buildHospitalHandoffs(snapshot, {limit:6});
  if (!handoffs.length) {
    target.innerHTML = '<div class="empty-state">Esperando intercambios entre agentes…</div>';
    return;
  }
  target.innerHTML = handoffs.map(item => `<article class="hospital-handoff-card"><div class="hospital-handoff-head"><span class="hospital-handoff-route">${escapeHtml(item.route)}</span><span class="hospital-handoff-meta">${escapeHtml(item.kind)} · ${escapeHtml(item.time || 'ahora')}</span></div><p>${escapeHtml(item.summary)}</p><div class="hospital-handoff-tags">${(item.tags || []).map(tag => `<span>${escapeHtml(tag)}</span>`).join('')}</div></article>`).join('');
}
function renderAgents(agents) {
  const active = agents.filter(a => a.id !== 'auditor');
  ensureSelectedAgent(active);
  $('agent-list').innerHTML = active.map(a => `
    <button class="agent-row ${state.selectedAgent === a.id ? 'active' : ''}" data-agent="${escapeHtml(a.id)}">
      <span class="agent-avatar" style="background:${agentColors[a.id] || '#71858d'}">${agentInitials[a.id] || 'AG'}</span>
      <span class="agent-copy"><strong>${escapeHtml(a.name)}</strong><small>${escapeHtml(a.department)}</small></span>
      <span class="agent-state ${escapeHtml(a.status)}">${statusLabels[a.status] || a.status.toUpperCase()}</span>
    </button>`).join('') || '<div class="empty-state">No hay agentes.</div>';
  document.querySelectorAll('[data-agent]').forEach(btn => btn.addEventListener('click', () => {
    const agent = agents.find(a => a.id === btn.dataset.agent);
    state.selectedAgent = agent?.id || null;
    renderAgents(agents);
    renderHospitalSpotlight(state.snapshot || {agents});
    renderHospitalHandoffs(state.snapshot || {});
    renderHospitalScene(state.snapshot || {agents});
    if (agent) toast(`${agent.name} · ${agent.task || agent.role}`);
  }));
}

const domainNames = {operations:'Operaciones',interop:'HL7 / FHIR',pharmacy:'Farmacia',quality:'Calidad',continuity:'Continuidad'};
const missionStatusNames = {queued:'En cola',running:'Deliberando',pending_review:'Pendiente de Dirección',approved:'Aprobado',rejected:'Rechazado',approving:'Procesando aprobación',rejecting:'Procesando rechazo',failed:'Error de ejecución'};

function renderAgentWorkbench(snapshot) {
  const catalog = state.agentCatalog || {};
  const agents = catalog.agents || {};
  const tools = catalog.tools || {};
  const runtime = catalog.runtime || snapshot.runtime || {};
  const ollama = runtime.ollama_available ? 'Ollama disponible' : 'Modo determinista / Ollama no disponible';
  const graph = runtime.langgraph_available ? 'LangGraph activo' : 'Orquestación secuencial de respaldo';
  const limits = runtime.constraints || {};
  const compactBudget = [
    `${Number(limits.max_tool_calls_per_turn || 2)} herramientas/turno`,
    `${Number(limits.max_rag_chunks_per_query || 2)} fragmentos RAG`,
    `${Number(limits.max_follow_up_turns || 2)} rondas`,
    `${Number(limits.max_additional_specialists || 1)} tercer experto`,
  ].join(' · ');
  $('agent-runtime-strip').innerHTML = `<span class="runtime-indicator ${runtime.ollama_available?'online':'offline'}"></span><b>${escapeHtml(ollama)}</b><span class="runtime-separator">·</span><span>${escapeHtml(runtime.model || 'Sin modelo configurado')}</span><span class="runtime-separator">·</span><b>${escapeHtml(graph)}</b><span class="runtime-separator">·</span><span>Inferencia serializada · una sola instancia local</span><span class="runtime-separator">·</span><span>${escapeHtml(compactBudget)}</span>`;
  const roster = Object.entries(agents);
  const rosterTarget=$('agent-workbench-roster');
  const signature=JSON.stringify(roster);
  if(rosterTarget.dataset.signature!==signature){
  rosterTarget.dataset.signature=signature;
  rosterTarget.innerHTML = roster.map(([id, agent]) => {
    const permitted = (agent.tool_permissions || []).map(name => `<span class="agent-tool-chip" title="${escapeHtml(tools[name]?.description || '')}">${escapeHtml(toolLabel(name))}</span>`).join('');
    const capabilities = (agent.capabilities || []).map(value => `<span class="agent-capability">${escapeHtml(value)}</span>`).join('');
    return `<article class="agent-profile-card" id="profile-${escapeHtml(id)}"><div class="agent-profile-head">${areas.portrait(id)}<div><strong>${escapeHtml(agent.name)}</strong><small>${escapeHtml([...new Set([agent.role,agent.department])].filter(Boolean).join(" · "))}</small></div></div><p>${escapeHtml(agent.focus || '')}</p><div class="agent-capabilities">${capabilities}</div><details><summary>Herramientas disponibles</summary><div class="agent-tool-list">${permitted || '<span class="agent-tool-chip">Sin herramientas</span>'}</div></details><button class="mini-action" data-profile-agent="${escapeHtml(id)}">Ver actividad en el hospital →</button></article>`;
  }).join('') || '<div class="empty-state">No se ha podido cargar el catálogo de agentes.</div>';
  }
  const missions = snapshot.agent_missions || [];
  $('agent-mission-total').textContent = missions.length;
  $('mission-count').textContent = missions.filter(m => ['queued','running','pending_review'].includes(m.status)).length;
  renderMissionQueue(snapshot.mission_queue || {});
  renderAgentLearning(snapshot.agent_learning || []);
  renderAgentMissions(missions);
  renderVirtualMeetingRoom(snapshot);
}

function renderVirtualMeetingRoom(snapshot) {
  const target = $('agent-meeting-room');
  if (!target) return;
  const missions = snapshot.agent_missions || [];
  const active = missions.find(mission => mission.status === 'running');
  const queue = snapshot.mission_queue || {};
  const queued = Number(queue.queued || 0);
  const pending = Number(queue.pending_review || 0);
  const status = $('agent-meeting-status');
  target.closest('.agent-meeting-panel').hidden=!active;
  if (!active) {
    status.textContent = queued ? 'COMITÉ EN ESPERA' : pending ? 'ESPERANDO DIRECCIÓN' : 'SALA DISPONIBLE';
    target.replaceChildren();
    return;
  }
  status.textContent = 'REUNIÓN EN CURSO';
  const result = active.result || {};
  const progress = result.progress || [];
  const latest = progress[progress.length - 1] || {};
  const participants = [...(active.participants || [])];
  const progressAgents = progress.map(item => item.agent_id).filter(Boolean);
  if (progressAgents.includes('auditor') && !participants.includes('auditor')) participants.push('auditor');
  if (progressAgents.includes('supervisor') && !participants.includes('supervisor')) participants.push('supervisor');
  const attendeeIds = [...new Set(participants)].slice(0,5);
  const currentSpeaker = latest.agent_id || attendeeIds[0];
  const stageNames = {meeting_started:'Constitución del comité',agent_started:'Consulta de herramientas',deliberation:'Exposición de análisis',peer_message:'Intercambio entre especialistas',dialogue_round:'Ronda de aclaraciones',shared_context:'Actualización del contexto común',agent_referral:'Consulta especializada',peer_review:'Auditoría independiente',second_round:'Respuesta a auditoría',synthesis:'Síntesis de Dirección'};
  const attendees = attendeeIds.map(id => `<div class="meeting-attendee ${id === currentSpeaker ? 'speaking' : ''}">${areas.portrait(id)}<b>${escapeHtml(agentNames[id] || id)}</b><small>${id === currentSpeaker ? 'INTERVIENE' : id === 'auditor' ? 'AUDITORÍA' : id === 'supervisor' ? 'DIRECCIÓN' : 'ESPECIALISTA'}</small></div>`).join('');
  target.innerHTML = `<div class="meeting-room-scene"><div class="meeting-room-topline"><span>HOSPITAL 24/7 · SALA 02</span><span class="meeting-live-dot">● EN DIRECTO</span></div><div class="meeting-whiteboard"><small>AGENDA DEL COMITÉ</small><b>${escapeHtml(active.title)}</b><span>${escapeHtml(stageNames[latest.stage] || latest.stage || 'Deliberación')}</span></div><div class="meeting-table"><div class="meeting-table-top"></div><div class="meeting-table-base"></div></div><div class="meeting-attendees">${attendees}</div><div class="meeting-room-lower"><div class="meeting-room-current"><small>ÚLTIMA INTERVENCIÓN</small><b>${escapeHtml(agentNames[currentSpeaker] || 'Comité')}</b><span>${escapeHtml(latest.summary || 'El comité está preparando su primera intervención.')}</span></div><div class="meeting-room-meta"><span>${attendeeIds.length} asistentes</span><span>${progress.length} hitos</span><span>${queued} en cola</span></div></div></div>`;
}

function renderAgentLearning(profiles) {
  const target = $('agent-learning-cards');
  if (!target) return;
  if (!profiles || !profiles.length) {
    target.innerHTML = '<div class="empty-state">No hay perfiles de experiencia disponibles.</div>';
    return;
  }
  target.innerHTML = profiles.map(profile => {
    const outcomes = profile.outcomes || {};
    const completed = Number(outcomes.completed || 0);
    const failed = Number(outcomes.failed || 0);
    const approved = Number(outcomes.approved || 0);
    const rejected = Number(outcomes.rejected || 0);
    const cancelled = Number(outcomes.cancelled || 0);
    const domains = (profile.domains || []).slice(0, 3);
    const recent = (profile.recent_outcomes || [])[0];
    const levelClass = profile.total_outcomes >= 6 ? 'established' : profile.total_outcomes >= 3 ? 'growing' : profile.total_outcomes ? 'initial' : 'empty';
    const recentLabel = recent ? `${recent.outcome === 'completed' ? 'Tarea completada' : recent.outcome === 'failed' ? 'Tarea fallida' : recent.outcome === 'approved' ? 'Plan aprobado' : recent.outcome === 'rejected' ? 'Plan rechazado' : 'Tarea cancelada'} · ${escapeHtml(recent.title || '')}` : 'Aún no hay resultados registrados';
    return `<article class="agent-learning-card"><div class="agent-learning-card-head"><span class="agent-avatar" style="background:${agentColors[profile.agent_id] || '#71858d'}">${agentInitials[profile.agent_id] || 'AG'}</span><div class="agent-learning-name"><strong>${escapeHtml(profile.name)}</strong><small>${escapeHtml(profile.role || profile.department || '')}</small></div><span class="agent-experience-level ${levelClass}">${escapeHtml(profile.experience_level)}</span></div><div class="agent-learning-stats"><div><b>${Number(profile.total_outcomes || 0)}</b><small>resultados</small></div><div><b>${completed}</b><small>completadas</small></div><div><b>${failed}</b><small>fallidas</small></div><div><b>${approved + rejected}</b><small>decisiones</small></div></div><div class="agent-learning-domains">${domains.length ? domains.map(item => `<span>${escapeHtml(item.label)} <b>${item.count}</b></span>`).join('') : '<span class="no-domain">Sin especialización observada</span>'}</div><div class="agent-learning-recent"><i class="${recent && ['failed','rejected'].includes(recent.outcome) ? 'negative' : recent && ['completed','approved'].includes(recent.outcome) ? 'positive' : ''}"></i><small>${recentLabel}</small></div>${cancelled ? `<span class="agent-learning-neutral">${cancelled} canceladas · resultado neutral</span>` : ''}</article>`;
  }).join('');
}

function renderMissionQueue(counts={}) {
  const values = [['queued','En cola'],['running','Deliberando'],['pending_review','Dirección'],['failed','Con error']];
  $('mission-queue-stats').innerHTML = values.map(([key,label]) =>
    `<div class="mission-queue-stat ${key}"><b>${Number(counts[key] || 0)}</b><small>${label}</small></div>`
  ).join('');
  const queued = Number(counts.queued || 0);
  const running = Number(counts.running || 0);
  const pending = Number(counts.pending_review || 0);
  $('mission-queue-note').textContent = queued
    ? `${queued===1?'Un comité espera turno.':queued+' comités esperan turno.'} ${running ? 'El motor local está procesando otro comité; ' : ''}el hospital y sus operaciones siguen respondiendo.`
    : running
      ? 'El motor local está deliberando. Los nuevos comités pueden añadirse sin bloquear la interfaz.'
      : `${pending===1?'Un comité espera tu decisión.':pending?pending+' comités esperan tu decisión.':'No hay comités pendientes.'}`;
}

function renderOfficeVisits(visits=[], missions=[], approvals=[]) {
  const openVisits = visits.filter(visit => ['pending','replied'].includes(visit.status));
  const pendingApprovals = approvals.filter(item => item.status === 'pending').length;
  $('pending-count').textContent = openVisits.length + pendingApprovals;
  $('office-count').textContent = openVisits.length + pendingApprovals;
  $('approval-dot').classList.toggle('visible', openVisits.length + pendingApprovals > 0);
  $('office-visit-status').textContent = openVisits.length ? `${openVisits.length} VISITA(S)` : 'SIN VISITAS';
  const signature = approvals.map(a=>a.id+a.status).join('|')+`${visits.map(v=>`${v.visit_id}:${v.status}:${v.response || ''}:${v.agent_response || ''}`).join('|')}::${missions.map(m=>`${m.mission_id}:${m.status}`).join('|')}::${pendingApprovals}`;
  if (signature === state.officeSignature) return;
  state.officeSignature = signature;
  const arrivals = [...openVisits];
  for(const a of approvals.filter(a=>a.status==='pending')){
    const name=(a.requested_by||'').split(' ·')[0];
    const id=Object.keys(agentNames).find(id=>agentNames[id]===name);
    if(id&&!arrivals.some(v=>v.agent_id===id))arrivals.push({agent_id:id,agent_name:name});
  }
  $('office-visitor-stage').innerHTML = arrivals.slice(0,3).map((visit,index) =>
    `<div class="office-visitor" style="--visitor-delay:${index*110}ms">${areas.portrait(visit.agent_id)}<small>${escapeHtml(visit.agent_name || agentNames[visit.agent_id] || 'Agente')}</small><i></i></div>`
  ).join('') || '<span class="office-empty-visitor">Tu despacho está tranquilo</span>';

  $('office-visit-list').classList.toggle('empty-state', !openVisits.length);
  $('office-visit-list').innerHTML = openVisits.map(visit => {
    const mission = missions.find(item => item.mission_id === visit.mission_id);
    const missionStatus = mission?.status || 'unknown';
    const canDecide = missionStatus === 'pending_review';
    const stateLabel = missionStatusNames[missionStatus] || missionStatus;
    const responseDraft = state.officeDrafts[visit.visit_id] || '';
    const actionHtml = canDecide
      ? `<div class="office-visit-actions"><button class="btn btn-approve" data-office-decision="${escapeHtml(visit.mission_id)}" data-decision="approve">✓ Aprobar y crear tarea</button><button class="btn btn-reject" data-office-decision="${escapeHtml(visit.mission_id)}" data-decision="reject">Rechazar</button></div>`
      : `<div class="office-visit-state"><span class="status-pill ${missionStatus==='failed'?'error':'warning'}">${escapeHtml(stateLabel)}</span>${['queued','running'].includes(missionStatus) ? '<small>El agente volverá con el resultado cuando termine la deliberación.</small>' : ''}</div>`;
    const replyHtml = `<div class="office-visit-reply"><textarea rows="2" data-office-reply-input="${escapeHtml(visit.visit_id)}" placeholder="Escribe una indicación o pide una aclaración…">${escapeHtml(responseDraft)}</textarea><button class="btn btn-secondary" data-office-reply="${escapeHtml(visit.visit_id)}">Enviar y recibir respuesta</button></div>`;
    return `<article class="office-visit-card"><div class="office-visit-card-head"><span class="agent-avatar" style="background:${agentColors[visit.agent_id] || '#0f8178'}">${agentInitials[visit.agent_id] || 'DV'}</span><div><strong>${escapeHtml(visit.agent_name || agentNames[visit.agent_id] || 'Agente')}</strong><small>${dateTime(visit.created_at)} · ${escapeHtml(visit.mission_id)}</small></div><span class="status-pill ${visit.status==='replied'?'success':'warning'}">${visit.status==='replied'?'RESPONDIDO':'TE ESPERA'}</span></div><h3>${escapeHtml(visit.subject)}</h3><p>${escapeHtml(visit.body)}</p>${visit.response ? `<div class="office-previous-reply"><b>Dirección</b><span>${escapeHtml(visit.response)}</span></div>` : ''}${visit.agent_response ? `<div class="office-agent-reply"><b>${escapeHtml(visit.agent_name || 'Agente')} responde</b><span>${escapeHtml(visit.agent_response)}</span></div>` : ''}${actionHtml}${replyHtml}</article>`;
  }).join('') || '<div class="office-no-visits"><span>✦</span><b>No hay agentes esperando</b><small>Cuando un comité necesite una decisión, Dr. Vega acudirá a tu despacho.</small></div>';

  document.querySelectorAll('[data-office-decision]').forEach(button => button.addEventListener('click', () =>
    decideAgentMission(button.dataset.officeDecision, button.dataset.decision)));
  document.querySelectorAll('[data-office-reply-input]').forEach(input => input.addEventListener('input', () => {
    state.officeDrafts[input.dataset.officeReplyInput] = input.value;
  }));
  document.querySelectorAll('[data-office-reply]').forEach(button => button.addEventListener('click', () =>
    sendOfficeVisitReply(button.dataset.officeReply, button)));
}

async function sendOfficeVisitReply(visitId, button) {
  const input = [...document.querySelectorAll('[data-office-reply-input]')]
    .find(item => item.dataset.officeReplyInput === visitId);
  const message = (input?.value || '').trim();
  if (message.length < 3) { toast('Escribe una respuesta de al menos tres caracteres.', 'error'); return; }
  button.disabled = true;
  try {
    await api(`/api/agents/office-visits/${encodeURIComponent(visitId)}/reply`,
      {method:'POST', body:JSON.stringify({message})});
    state.officeDrafts[visitId] = '';
    toast('Respuesta enviada al agente y registrada en el buzón.');
    await refresh();
  } catch (error) {
    toast(`No se pudo enviar la respuesta: ${error.message}`, 'error');
  } finally { button.disabled = false; }
}

function renderAgentMissions(missions) {
  const signature=JSON.stringify(missions);
  if(state.committeeRender===signature)return;
  state.committeeRender=signature;
  $('agent-mission-list').classList.toggle('empty-state', !missions.length);
  $('agent-mission-list').innerHTML = missions.map(mission => {
    const result = mission.result || {};
    const turns = result.turns || [];
    const review = result.review || {};
    const synthesis = result.synthesis || {};
    const status = missionStatusNames[mission.status] || mission.status;
    const statusClass = mission.status === 'approved' ? 'success' : mission.status === 'rejected' || mission.status === 'failed' ? 'error' : ['queued','running'].includes(mission.status) ? 'info' : 'warning';
    const turnHtml = turns.map((turn, index) => {
      const tools = (turn.tool_calls || []).map(call => `<span class="agent-tool-chip">${escapeHtml(toolLabel(call.tool))}${call.error ? ' · error' : ' · consultado'}</span>`).join('');
      const toolDetails = (turn.tool_calls || []).map(call => `<details><summary>Salida · ${escapeHtml(toolLabel(call.tool))}</summary><pre>${escapeHtml(JSON.stringify(call.output || {error:call.error}, null, 2).slice(0,1800))}</pre></details>`).join('');
      const evidence = (turn.evidence || []).map(item => `<li>${escapeHtml(item)}</li>`).join('');
      const risks = (turn.risks || []).map(item => `<li>${escapeHtml(item)}</li>`).join('');
      const protocolSources = (turn.protocol_sources || []).slice(0,2);
      const memorySources = (turn.memory_sources || []).slice(0,2);
      const protocolHtml = protocolSources.length ? `<details class="mission-rag-sources"><summary>Fuentes RAG (${protocolSources.length})</summary>${protocolSources.map(source => `<div class="mission-rag-source"><b>${escapeHtml(source.source_ref || source.chunk_id || 'Fuente local')}</b><p>${escapeHtml(source.text || '')}</p>${source.source_uri ? `<a href="${escapeHtml(source.source_uri)}" target="_blank" rel="noopener noreferrer">Consultar referencia ↗</a>` : ''}</div>`).join('')}</details>` : '';
      const memoryHtml = memorySources.length ? `<details class="mission-rag-sources mission-memory-sources"><summary>Experiencias previas recuperadas (${memorySources.length})</summary>${memorySources.map(source => `<div class="mission-rag-source"><b>${escapeHtml(source.source_ref || source.memory_id || 'Memoria local')}</b><p><strong>${escapeHtml(source.task || source.task_type || 'Tarea anterior')}</strong><br>${escapeHtml(source.summary || '')}</p></div>`).join('')}</details>` : '';
      const sharedNoteHtml = turn.shared_note ? `<div class="mission-shared-note"><b>Contexto compartido · ${escapeHtml(agentNames[turn.agent_id] || turn.agent_id)}</b><span>${escapeHtml(turn.shared_note)}</span></div>` : '';
      const dialogueLabel = turn.dialogue_round ? `<span class="mission-dialogue-round">Ronda de aclaración ${Number(turn.dialogue_round)}</span>` : '';
      const second = turn.second_round_response;
      const secondHtml = second ? `<div class="mission-second-round"><b>2ª ronda · Respuesta a auditoría</b><p>${escapeHtml(second.assessment || '')}</p><small>${escapeHtml(second.recommendation || '')}</small></div>` : '';
      const referral = turn.collaboration?.kind === 'specialist_referral';
      const referralHtml = referral ? `<div class="mission-referral-note"><span>↗ CONSULTA ESPECIALIZADA</span><p>${escapeHtml(turn.collaboration.reason || 'Apoyo solicitado por el coordinador.')}</p></div>` : '';
      return `<article class="mission-turn ${referral ? 'mission-turn-referred' : ''}"><div class="mission-turn-head"><span class="agent-avatar" style="background:${agentColors[turn.agent_id] || '#71858d'}">${agentInitials[turn.agent_id] || 'AG'}</span><div><strong>${escapeHtml(turn.name || agentNames[turn.agent_id] || turn.agent_id)}</strong><small>${escapeHtml(turn.role || '')} · ${turn.mode === 'ollama' ? 'LLM local' : 'modo determinista'}</small></div>${referral ? '<span class="mission-referral-tag">APOYO</span>' : ''}<span class="mission-confidence">${Math.round(Number(turn.confidence || 0)*100)}% confianza</span></div>${referralHtml}${dialogueLabel}<p>${escapeHtml(turn.assessment || '')}</p><div class="mission-recommendation"><b>Recomendación</b><span>${escapeHtml(turn.recommendation || 'Sin recomendación.')}</span></div>${turn.question_for_peer ? `<div class="mission-peer-question"><b>Pregunta al siguiente agente</b><span>${escapeHtml(turn.question_for_peer)}</span></div>` : ''}${turn.peer_response ? `<div class="mission-peer-answer"><b>Respuesta al compañero</b><span>${escapeHtml(turn.peer_response)}</span></div>` : ''}${sharedNoteHtml}${protocolHtml}${memoryHtml}${secondHtml}${evidence ? `<details><summary>Evidencias declaradas</summary><ul>${evidence}</ul></details>` : ''}${risks ? `<details><summary>Riesgos señalados</summary><ul>${risks}</ul></details>` : ''}<div class="mission-tools">${tools || '<span class="agent-tool-chip">Sin herramientas ejecutadas</span>'}</div>${toolDetails}</article>`;
    }).join('');
    const reviewTools = (review.tool_calls || []).map(call => `<span class="agent-tool-chip">${escapeHtml(toolLabel(call.tool))}</span>`).join('');
    const auditorSources = (review.protocol_sources || []).slice(0,2);
    const auditorMemory = (review.memory_sources || []).slice(0,2);
    const auditorRagHtml = auditorSources.length ? `<details class="mission-rag-sources"><summary>Fuentes RAG del auditor (${auditorSources.length})</summary>${auditorSources.map(source => `<div class="mission-rag-source"><b>${escapeHtml(source.source_ref || source.chunk_id || 'Fuente local')}</b><p>${escapeHtml(source.text || '')}</p>${source.source_uri ? `<a href="${escapeHtml(source.source_uri)}" target="_blank" rel="noopener noreferrer">Consultar referencia ↗</a>` : ''}</div>`).join('')}</details>` : '';
    const auditorMemoryHtml = auditorMemory.length ? `<details class="mission-rag-sources mission-memory-sources"><summary>Memoria del auditor (${auditorMemory.length})</summary>${auditorMemory.map(source => `<div class="mission-rag-source"><b>${escapeHtml(source.source_ref || source.memory_id || 'Memoria local')}</b><p>${escapeHtml(source.task || '')}<br>${escapeHtml(source.summary || '')}</p></div>`).join('')}</details>` : '';
    const roundLabel = Number(review.rounds || 1) > 1 ? ' · 2 rondas' : ' · 1 ronda';
    const reviewHtml = review.decision ? `<div class="mission-review"><div class="mission-review-head"><b>Álex · Auditoría independiente${roundLabel}</b><span class="status-pill ${review.decision === 'challenge' ? 'warning' : 'success'}">${review.decision === 'challenge' ? 'CUESTIONA' : 'CONFORME'}</span></div><p>${escapeHtml(review.rationale || '')}</p>${(review.risks || []).length ? `<ul>${review.risks.map(r=>`<li>${escapeHtml(r)}</li>`).join('')}</ul>` : ''}${review.alternative ? `<p><b>Alternativa:</b> ${escapeHtml(review.alternative)}</p>` : ''}${auditorRagHtml}${auditorMemoryHtml}<div class="mission-tools">${reviewTools}</div></div>` : '';
    const synthesisHtml = synthesis.summary ? `<div class="mission-synthesis"><div class="mission-synthesis-head"><b>Dr. Vega · Síntesis de Dirección</b><span>${Math.round(Number(synthesis.confidence || 0)*100)}% confianza</span></div><p>${escapeHtml(synthesis.summary)}</p><p><b>Propuesta:</b> ${escapeHtml(synthesis.recommendation || '')}</p><small>Responsable propuesto: ${escapeHtml(agentNames[synthesis.owner_agent] || synthesis.owner_agent || '—')}</small></div>` : '';
    const collaboration = result.collaboration || {};
    const referral = collaboration.referral || review.specialist_referral;
    const referralBanner = referral ? `<div class="mission-collaboration-banner"><span class="collaboration-icon">↗</span><div><b>El comité incorporó a ${escapeHtml(referral.name || agentNames[referral.agent_id] || referral.agent_id)}</b><small>${escapeHtml(referral.reason || 'Consulta especializada basada en el contexto.')}</small></div><span class="collaboration-limit">1 experto adicional</span></div>` : '';
    const sharedContext = mission.shared_context || result.shared_context || [];
    const sharedContextHtml = sharedContext.length ? `<details class="mission-shared-board"><summary>Tablero común interdepartamental · ${sharedContext.length} aportaciones</summary><div>${sharedContext.map(item => `<article><small>${escapeHtml(item.department || 'Departamento')} · ${escapeHtml(agentNames[item.agent_id || item.source_agent_id] || item.agent_id || item.source_agent_id || 'Agente')}${item.historical ? ' · EXPERIENCIA PREVIA' : ' · MISIÓN ACTUAL'} · Ref. ${escapeHtml(item.source_ref || item.mission_id || '—')}</small><p>${escapeHtml(item.note || '')}</p></article>`).join('')}</div></details>` : '';
    const dialogue = result.dialogue || {};
    const dialogueStopLabels = {pregunta_repetida:'se detuvo una pregunta repetida',limite_de_intercambios:'se alcanzó el límite de intercambios',respuesta_recibida:'respuesta recibida',sin_pregunta_adicional:'no había más preguntas',destinatario_no_disponible:'destinatario no disponible'};
    const dialogueHtml = dialogue.max_follow_up_turns != null ? `<div class="mission-dialogue-summary"><b>Diálogo acotado</b><span>${Number(dialogue.follow_up_turns || 0)} intercambio(s) adicional(es) · máximo ${Number(dialogue.max_follow_up_turns || 2)} · ${escapeHtml(dialogueStopLabels[dialogue.stop_reason] || 'intercambio finalizado')}</span></div>` : '';
    const progress = result.progress || [];
    const progressHtml = progress.length ? `<div class="mission-live-progress"><b>Actividad del comité</b>${progress.slice(-5).map(item => `<div><i></i><span><strong>${escapeHtml(agentNames[item.agent_id] || item.agent_id)}</strong> · ${escapeHtml(item.summary || item.stage || '')}</span><small>${timeOnly(item.timestamp)}</small></div>`).join('')}</div>` : '';
    const queueStateHtml = mission.status === 'queued' || mission.status === 'running'
      ? `<div class="mission-queue-state"><span class="mission-spinner"></span><div><b>${mission.status==='queued'?'Esperando al motor local':'Comité en deliberación'}</b><small>${escapeHtml(result.queue_note || 'El hospital continúa operativo mientras se procesa esta misión.')}</small></div></div>`
      : mission.status === 'failed' ? `<div class="mission-failed-state"><b>No se pudo completar el comité</b><span>${escapeHtml(result.error || 'Error de ejecución. Consulta el despacho de Dirección.')}</span></div>` : '';
    const evaluation = result.evaluation || {};
    const consultationMeta = evaluation.consultation_used ? `<li><b>Consulta especializada</b> · ${escapeHtml(agentNames[evaluation.consultant_agent] || evaluation.consultant_agent || 'Experto adicional')}</li>` : '';
    const evaluationHtml = Number.isFinite(Number(evaluation.score)) ? `<div class="mission-evaluation"><div><b>Índice de comprobaciones</b><strong>${Math.round(Number(evaluation.score))}/100</strong></div><span>${escapeHtml(evaluation.label || '')}</span><details><summary>Ver controles</summary><ul>${(evaluation.checks || []).map(check => `<li><b>${escapeHtml(check.label)}</b> · ${check.points}/${check.max_points} · ${escapeHtml(check.detail)}</li>`).join('')}${consultationMeta}</ul><small>${escapeHtml(evaluation.disclaimer || '')}</small></details></div>` : '';
    const actions = mission.status === 'pending_review' ? `<div class="mission-decision-actions"><button class="btn btn-approve" data-mission-approve="${escapeHtml(mission.mission_id)}">✓ Aprobar plan y crear tarea</button><button class="btn btn-reject" data-mission-reject="${escapeHtml(mission.mission_id)}">✕ Rechazar</button><button class="btn btn-secondary" data-open-office="1">Abrir despacho</button></div>` : ['queued','running','failed'].includes(mission.status) ? '' : `<div class="mission-decision-result">DECISIÓN · ${escapeHtml(mission.decision || mission.status)}${mission.task_id ? ` · Tarea ${escapeHtml(mission.task_id)}` : ''}${mission.comment ? ` · ${escapeHtml(mission.comment)}` : ''}</div>`;
    return `<article class="agent-mission-card" data-mission-card="${escapeHtml(mission.mission_id)}"><div class="agent-mission-card-head"><div><span class="tiny-tag">${escapeHtml(domainNames[mission.domain] || mission.domain)}</span><h3>${escapeHtml(mission.title)}</h3><p>${escapeHtml(mission.objective)}</p><small>${escapeHtml(mission.mission_id)} · ${dateTime(mission.created_at)} · ${escapeHtml(result.graph_backend || (mission.status==='queued'?'cola local':'orquestación'))}</small></div><span class="status-pill ${statusClass}">${escapeHtml(status)}</span></div>${queueStateHtml}${synthesisHtml}${referralBanner}${reviewHtml}${turns.length?'<details class="mission-summary"><summary>Intervenciones, fuentes y controles del comité</summary>':''}${progressHtml}${dialogueHtml}${sharedContextHtml}<div class="mission-turns">${turnHtml}</div>${evaluationHtml}${turns.length?'</details>':''}<div class="mission-footer"><span>${turns.length} especialistas · ${escapeHtml(result.mode === 'ollama' ? 'Inferencia local Ollama' : 'Ejecución determinista')} · ${(result.tool_calls || []).length} consultas de herramientas · ${escapeHtml(result.graph_backend || '')}</span></div>${actions}</article>`;
  }).join('') || 'Todavía no se han convocado comités. Crea una misión para que dos especialistas analicen el contexto local, consulten herramientas y reciban una crítica independiente.';
  document.querySelectorAll('[data-mission-approve]').forEach(btn => btn.addEventListener('click', () => decideAgentMission(btn.dataset.missionApprove, 'approve')));
  document.querySelectorAll('[data-mission-reject]').forEach(btn => btn.addEventListener('click', () => decideAgentMission(btn.dataset.missionReject, 'reject')));
  document.querySelectorAll('[data-open-office]').forEach(btn => btn.addEventListener('click', () => setView('office')));
}

async function createAgentMission(event) {
  event.preventDefault();
  const first = $('agent-participant-one').value;
  const second = $('agent-participant-two').value;
  if (first === second) { toast('Selecciona dos agentes distintos.', 'error'); return; }
  const button = $('agent-mission-submit');
  button.disabled = true;
  button.textContent = 'Añadiendo a la cola…';
  try {
    const payload = {title:$('agent-mission-title').value.trim(), objective:$('agent-mission-objective').value.trim(), domain:$('agent-mission-domain').value, participants:[first, second]};
    const result = await api('/api/agents/missions', {method:'POST', body:JSON.stringify(payload)});
    toast(`Comité ${result.mission.mission_id} añadido a la cola local. Puedes seguir usando el hospital.`);
    if(state.activeView==='agents')areas.pane('agents','meetings');
    await refresh();
  } catch (e) { toast(`No se pudo convocar el comité: ${e.message}`, 'error'); }
  finally { button.disabled = false; button.textContent = '✧ Añadir comité a la cola'; }
}

async function decideAgentMission(id, decision) {
  const comment = decision === 'approve' ? 'Plan aprobado por Dirección; crear tarea de seguimiento.' : (prompt('Motivo del rechazo (opcional):') || 'Plan rechazado; solicitar una nueva propuesta.');
  try {
    const result = await api(`/api/agents/missions/${encodeURIComponent(id)}/decision`, {method:'POST', body:JSON.stringify({decision, comment})});
    toast(decision === 'approve' ? `Plan aprobado. Tarea ${result.task?.task_id || ''} creada.` : 'Plan rechazado. No se ha creado ninguna tarea.');
    await refresh();
  } catch (e) { toast(`No se pudo registrar la decisión: ${e.message}`, 'error'); }
}

function renderAgentProactiveSignals(signals) {
  const active = (signals || []).filter(item => ['open','investigating','mission_created'].includes(item.status));
  $('agent-proactive-meta').textContent = `${active.length} señales activas · monitor determinista · última consulta ${new Date().toLocaleTimeString()}`;
  if (!active.length) {
    $('agent-proactive-signals').innerHTML = '<div class="empty-state">No se han detectado señales que requieran atención.</div>';
    return;
  }
  const signalGlyphs = {failed_task:'!',stale_task:'◷',pharmacy_low_stock:'＋',invalid_fhir_resource:'◇',bed_capacity:'▦',hl7_rejections:'⌘',hl7_duplicates:'⇄',critical_incident_open:'⚑',local_runtime_error:'⌁'};
  const severityLabels = {critical:'Crítica',high:'Alta',warning:'Atención',info:'Informativa'};
  $('agent-proactive-signals').innerHTML = active.slice(0,8).map(signal => {
    const severity = signal.severity || 'warning';
    const status = signal.status === 'mission_created' ? `Misión ${signal.mission_id || 'creada'}` :
                   signal.status === 'investigating' ? 'Investigando' : 'Pendiente';
    const action = signal.status === 'open'
      ? `<button class="btn btn-secondary" data-signal-mission="${escapeHtml(signal.signal_id)}">Investigar con comité</button>`
      : `<span class="agent-signal-state">${escapeHtml(status)}</span>`;
    return `<article class="agent-signal-card severity-${escapeHtml(severity)}"><div class="agent-signal-head"><span class="agent-signal-symbol">${signalGlyphs[signal.signal_type] || '•'}</span><span class="agent-signal-severity">${escapeHtml(severityLabels[severity] || severity)}</span><span class="agent-signal-owner">${escapeHtml(agentNames[signal.agent_id] || signal.agent_id)} · ${escapeHtml(domainNames[signal.domain] || signal.domain)}</span></div><b>${escapeHtml(signal.title)}</b><p>${escapeHtml(signal.detail)}</p><div class="agent-signal-foot"><small>${escapeHtml(status)} · ${Number(signal.occurrences || 1)} detecciones</small>${action}</div></article>`;
  }).join('');
  document.querySelectorAll('[data-signal-mission]').forEach(btn => btn.addEventListener('click', () => investigateAgentSignal(btn.dataset.signalMission, btn)));
}

async function loadAgentSignals() {
  try {
    const data = await api('/api/agents/proactive/signals');
    renderAgentProactiveSignals(data.signals || []);
  } catch (error) {
    $('agent-proactive-meta').textContent = `Radar no disponible: ${error.message}`;
  }
}

async function scanAgentSignals() {
  const button = $('agent-proactive-scan');
  button.disabled = true;
  button.textContent = 'Analizando…';
  try {
    const data = await api('/api/agents/proactive/scan', {method:'POST', body:'{}'});
    renderAgentProactiveSignals(data.signals || []);
    toast(`Escaneo completado: ${data.active_count || 0} señales activas. No se han consumido tokens.`);
  } catch (error) {
    toast(`No se pudo ejecutar el radar: ${error.message}`, 'error');
  } finally {
    button.disabled = false;
    button.textContent = 'Escanear ahora';
  }
}

async function investigateAgentSignal(signalId, button) {
  if (button) { button.disabled = true; button.textContent = 'Convocando…'; }
  try {
    const data = await api(`/api/agents/proactive/signals/${encodeURIComponent(signalId)}/mission`, {method:'POST', body:'{}'});
    toast(`Investigación iniciada: ${data.mission.mission_id}. La decisión seguirá siendo humana.`);
    if(state.activeView==='agents')areas.pane('agents','meetings');
    await Promise.all([loadAgentSignals(), loadAgentEvaluation(), refresh()]);
  } catch (error) {
    toast(`No se pudo investigar la señal: ${error.message}`, 'error');
    if (button) { button.disabled = false; button.textContent = 'Investigar con comité'; }
  }
}

async function loadAgentEvaluation() {
  try {
    const data = await api('/api/agents/evaluation');
    const average = data.average_score == null ? null : Math.max(0, Math.min(100, Math.round(data.average_score)));
    const citation = data.citation_rate == null ? '—' : `${Math.round(data.citation_rate*100)}%`;
    $('agent-quality-summary').innerHTML = data.mission_count
      ? `<div class="agent-quality-overview"><div class="agent-quality-ring" style="--quality-score:${average ?? 0}"><div><strong>${average ?? '—'}</strong><small>/100</small></div></div><div class="agent-quality-overview-copy"><span class="quality-overline">CONTROLES SUPERADOS</span><strong>${average == null ? 'Sin puntuación disponible' : average >= 85 ? 'Comportamiento consistente' : average >= 65 ? 'Con margen de mejora' : 'Necesita revisión'}</strong><p>Indicador técnico agregado de las misiones evaluadas.</p><div class="agent-quality-mini-stats"><div><b>${data.mission_count}</b><small>misiones</small></div><div><b>${citation}</b><small>fuentes RAG</small></div><div><b>${Math.round((data.second_round_rate || 0)*100)}%</b><small>2ª ronda</small></div></div></div></div><div class="agent-quality-checks">${(data.check_pass_rates || []).map(item => `<div><span>${escapeHtml(item.label)}</span><b>${item.rate == null ? '—' : Math.round(item.rate*100)+'%'}</b><i><em style="width:${item.rate == null ? 0 : Math.max(0,Math.min(100,item.rate*100))}%"></em></i></div>`).join('')}</div><small class="agent-quality-disclaimer">${escapeHtml(data.disclaimer || '')}</small>`
      : '<div class="agent-quality-empty"><span class="agent-quality-empty-icon">✧</span><strong>Aún no hay misiones evaluadas</strong><p>Cuando completes el primer comité, aquí aparecerán la consistencia de las deliberaciones y las comprobaciones de calidad.</p></div>';
  } catch (error) {
    $('agent-quality-summary').innerHTML = `<div class="empty-state">Evaluación no disponible: ${escapeHtml(error.message)}</div>`;
  }
}

function renderAgentKnowledgeResults(results) {
  const target = $('agent-knowledge-results');
  if (!results || !results.length) {
    target.innerHTML = '<div class="empty-state">No se han encontrado fragmentos aplicables a este rol y dominio. Prueba con otros términos o revisa el ámbito de acceso del documento.</div>';
    return;
  }
  target.innerHTML = results.map(item => {
    const supplied = item.source_type === 'user_supplied';
    const reference = item.source_type === 'built_in_reference';
    const matches = (item.matched_terms || []).slice(0,5).map(term => `<span class="knowledge-match">${escapeHtml(term)}</span>`).join('');
    const synonyms = (item.matched_synonyms || []).slice(0,3).map(term => `<span class="knowledge-match knowledge-match-synonym">${escapeHtml(term)}</span>`).join('');
    const sourceLabel = supplied ? '<span class="knowledge-source-warning">APORTADO · NO VERIFICADO</span>' : reference ? '<span class="knowledge-source-reference">REFERENCIA TÉCNICA</span>' : '<span class="knowledge-source-built-in">PLAYBOOK SINTÉTICO</span>';
    const sourceLink = reference && item.source_uri ? `<a class="knowledge-source-link" href="${escapeHtml(item.source_uri)}" target="_blank" rel="noopener noreferrer">Consultar estándar ↗</a>` : '';
    return `<article class="agent-knowledge-result ${supplied ? 'agent-knowledge-result-supplied' : ''} ${reference ? 'agent-knowledge-result-reference' : ''}">
      <div class="agent-knowledge-result-head"><b>${escapeHtml(item.title || item.chunk_id)}</b><span class="tiny-tag">${escapeHtml(item.chunk_id)}</span></div>
      <div class="agent-knowledge-result-meta">${sourceLabel}<small>${escapeHtml(item.source_ref || '')}</small>${sourceLink}</div>
      <p>${escapeHtml(item.text || '')}</p>
      <div class="agent-knowledge-result-foot"><span>Relevancia ${Math.round(Math.max(0,Math.min(1,Number(item.score || 0)))*100)}%</span><div class="knowledge-match-list">${matches}${synonyms}</div></div>
    </article>`;
  }).join('');
}

function renderAgentKnowledgeDocuments(documents) {
  const target = $('agent-knowledge-documents');
  if (!documents || !documents.length) {
    target.innerHTML = '<div class="empty-state">No hay documentos indexados.</div>';
    return;
  }
  target.innerHTML = documents.map(item => {
    const supplied = item.source_type === 'user_supplied';
    const scopes = (item.agent_ids || []).length >= Object.keys(agentNames).length ? 'Todos los agentes' : (item.agent_ids || []).map(id => agentNames[id] || id).join(', ');
    const domains = (item.domains || []).map(domain => ({operations:'Operaciones',interop:'HL7 / FHIR',pharmacy:'Farmacia',quality:'Calidad',continuity:'Continuidad'}[domain] || domain).toString()).join(' · ');
    return `<div class="agent-knowledge-doc ${supplied ? 'agent-knowledge-doc-supplied' : ''}">
      <div class="agent-knowledge-doc-main"><b>${escapeHtml(item.doc_id)}</b><span>${escapeHtml(item.title)}</span><small>${escapeHtml(item.source_label || '')} · v${escapeHtml(item.version)} · ${Number(item.chunk_count || 0)} fragmentos</small><small>${escapeHtml(domains)} · ${escapeHtml(scopes)}</small></div>
      ${supplied ? `<button class="knowledge-delete-btn" type="button" data-delete-knowledge-doc="${escapeHtml(item.doc_id)}" title="Retirar documento" aria-label="Retirar ${escapeHtml(item.title)}">Retirar</button>` : '<span class="knowledge-lock">Incluido</span>'}
    </div>`;
  }).join('');
}

async function searchAgentKnowledge() {
  const query = $('agent-knowledge-query').value.trim();
  if (query.length < 2) { toast('Introduce al menos dos caracteres para buscar.', 'warning'); return; }
  const agent = $('agent-knowledge-agent').value;
  const domain = $('agent-knowledge-domain').value;
  const params = new URLSearchParams({q:query, agent_id:agent, domain});
  const button = $('agent-knowledge-search');
  button.disabled = true;
  button.textContent = 'Buscando…';
  try {
    const data = await api(`/api/agents/knowledge/search?${params.toString()}`);
    renderAgentKnowledgeResults(data.results || []);
    $('agent-knowledge-meta').textContent = `${(data.results || []).length} fragmentos recuperados · ${data.stats?.retrieval || 'índice local'} · ${data.stats?.document_count || 0} documentos · máximo 2 fragmentos por consulta`;
  } catch (error) {
    $('agent-knowledge-results').innerHTML = `<div class="empty-state">No se pudo consultar la base documental: ${escapeHtml(error.message)}</div>`;
  } finally {
    button.disabled = false;
    button.textContent = 'Buscar fragmentos';
  }
}

async function addAgentKnowledgeDocument(event) {
  event.preventDefault();
  const form = $('agent-knowledge-import-form');
  const button = $('agent-knowledge-import-submit');
  const payload = {
    title: $('agent-knowledge-import-title').value.trim(),
    version: $('agent-knowledge-import-version').value.trim() || '1.0',
    domain: $('agent-knowledge-import-domain').value,
    agent_id: $('agent-knowledge-import-agent').value,
    content: $('agent-knowledge-import-content').value.trim(),
  };
  if (payload.content.length < 30) { toast('El documento debe contener al menos 30 caracteres.', 'warning'); return; }
  button.disabled = true;
  button.textContent = 'Indexando…';
  try {
    const result = await api('/api/agents/knowledge/documents', {method:'POST', body:JSON.stringify(payload)});
    form.reset();
    $('agent-knowledge-import-version').value = '1.0';
    $('agent-knowledge-import-domain').value = payload.domain;
    $('agent-knowledge-import-agent').value = payload.agent_id;
    await loadAgentKnowledge();
    const count = result.document?.chunk_count || 0;
    toast(result.created ? `Documento indexado · ${count} fragmentos · no verificado.` : 'Ese documento ya estaba indexado.');
  } catch (error) {
    toast(`No se pudo indexar el documento: ${error.message}`, 'error');
  } finally {
    button.disabled = false;
    button.textContent = 'Indexar documento';
  }
}

async function deleteAgentKnowledgeDocument(docId, button) {
  if (!docId || !window.confirm('¿Retirar este documento de la biblioteca RAG? Las misiones ya registradas conservarán sus evidencias.')) return;
  button.disabled = true;
  try {
    await api(`/api/agents/knowledge/documents/${encodeURIComponent(docId)}`, {method:'DELETE'});
    await loadAgentKnowledge();
    toast('Documento retirado de la biblioteca local.');
  } catch (error) {
    toast(`No se pudo retirar el documento: ${error.message}`, 'error');
    button.disabled = false;
  }
}

async function loadAgentKnowledge() {
  try {
    const data = await api('/api/agents/knowledge');
    const stats = data.stats || {};
    $('agent-knowledge-meta').textContent = `${stats.document_count || 0} documentos · ${stats.chunk_count || 0} fragmentos · ${stats.user_document_count || 0} aportados · ${data.memory?.memory_chunks || 0} experiencias indexadas · ${stats.retrieval || 'SQLite'} · sin embeddings ni servicios externos`;
    renderAgentKnowledgeDocuments(data.documents || []);
    await searchAgentKnowledge();
  } catch (error) {
    $('agent-knowledge-meta').textContent = `Base documental no disponible: ${error.message}`;
  }
}

async function loadAgentCatalog() {
  try { state.agentCatalog = await api('/api/agents/catalog'); if (state.snapshot) renderAgentWorkbench(state.snapshot); }
  catch (e) { console.warn('Agent catalog unavailable', e); }
}

function renderEvents(events) {
  const recent = [...events].slice(-7).reverse();
  $('mini-events').innerHTML = recent.map(e => `<div class="mini-event"><i class="event-dot ${escapeHtml(e.severity)}"></i><div><strong>${escapeHtml(e.title)}</strong><small>${timeOnly(e.timestamp)} · ${escapeHtml(e.category)}</small></div></div>`).join('') || '<div class="empty-state">A la espera de actividad.</div>';
  const audit=(state.snapshot?.ward_history?.entries||[...events].reverse()).filter(e=>!['communication','agent_message'].includes(e.category));
  $('event-timeline').classList.toggle('empty-state',!audit.length);
  $('event-timeline').innerHTML = audit.map(e => `
    <div class="timeline-item"><div class="timeline-time">${timeOnly(e.timestamp)}</div><div class="timeline-line"><i class="timeline-dot ${escapeHtml(e.severity)}"></i></div>
    <div class="timeline-copy"><strong>${escapeHtml(e.title)}</strong><p>${escapeHtml(e.detail)}</p><small>${escapeHtml(e.category.toUpperCase())}${e.agent_id ? ' · '+escapeHtml(agentNames[e.agent_id]||e.agent_id) : ''}${e.workflow_id ? ' · '+escapeHtml(e.workflow_id) : ''}</small></div></div>`).join('') || '<div class="empty-state">El registro está vacío.</div>';
}

function renderAgentMessages(messages) {
  $('agent-message-list').classList.toggle('empty-state', !messages.length);
  $('agent-message-list').innerHTML = [...messages].reverse().map(m => `
    <div class="agent-message-row"><div class="agent-message-route"><strong>${escapeHtml(m.sender)}</strong><span>→</span><strong>${escapeHtml(m.recipient)}</strong></div>
    <div class="agent-message-copy"><b>${escapeHtml(m.subject)}</b><p>${escapeHtml(m.body)}</p><small>${dateTime(m.timestamp)} · ${escapeHtml(m.workflow_id || '')}</small></div></div>`).join('') || 'Todavía no hay mensajes entre agentes.';
}

async function injectIncident(event) {
  event.preventDefault();
  const incidentType = $('incident-type').value;
  const description = $('incident-description').value.trim();
  try {
    const result = await api('/api/incidents/inject', {method:'POST', body:JSON.stringify({incident_type:incidentType, description})});
    $('incident-description').value = '';
    toast(`Incidencia enviada a ${result.incident.assigned_agent}.`);
    areas.clear('incident-list');
    setView('incidents');
    await refresh();
  } catch (e) { toast(`No se pudo inyectar la incidencia: ${e.message}`, 'error'); }
}

async function createWorkTask(event) {
  event.preventDefault();
  const payload = {
    title: $('task-title').value.trim(), description: $('task-description').value.trim(),
    assignee: $('task-assignee').value, priority: $('task-priority').value,
    patient_id: $('task-patient').value.trim() || null,
    encounter_id: $('task-encounter').value.trim() || null,
  };
  try {
    const result = await api('/api/tasks', {method:'POST', body:JSON.stringify(payload)});
    $('task-title').value = ''; $('task-description').value = '';
    areas.clear('task-list');
    toast(`Tarea ${result.task.task_id} añadida a la cola.`);
    await refresh();
  } catch (e) { toast(`No se pudo crear la tarea: ${e.message}`, 'error'); }
}

function renderTasks(tasks) {
  const queued = tasks.filter(t => t.status === 'queued').length;
  const active = tasks.filter(t => t.status === 'in_progress').length;
  const completed = tasks.filter(t => t.status === 'completed').length;
  $('tasks-queued').textContent = queued;
  $('tasks-active').textContent = active;
  $('tasks-completed').textContent = completed;
  const statusLabels = {queued:'En cola',in_progress:'En curso',completed:'Completada',failed:'Fallida',cancelled:'Cancelada'};
  const priorityLabels = {routine:'Rutinaria',urgent:'Urgente',asap:'Lo antes posible',stat:'Inmediata'};
  const agentLabels = {admissions:'Lucía · Admisiones',doctor:'Dra. Martín · Medicina',nurse:'Marcos · Enfermería',lab:'Irene · Laboratorio',pharmacy:'Pablo · Farmacia',interop:'Nora · Interoperabilidad',it:'Hugo · Sistemas'};
  $('task-list').classList.toggle('empty-state', !tasks.length);
  $('task-list').innerHTML = tasks.map(task => {
    const actions = task.status === 'queued'
      ? `<button class="mini-action" data-task-run="${escapeHtml(task.task_id)}">Procesar</button><button class="mini-action danger" data-task-cancel="${escapeHtml(task.task_id)}">Cancelar</button>`
      : task.status === 'failed'
        ? `<button class="mini-action" data-task-retry="${escapeHtml(task.task_id)}">↻ Reintentar</button><button class="mini-action danger" data-task-cancel="${escapeHtml(task.task_id)}">Cancelar</button>` : '';
    return `<article class="task-card ${escapeHtml(task.status)}">
      <div class="task-card-head"><div><span class="task-priority ${escapeHtml(task.priority)}">${priorityLabels[task.priority] || task.priority}</span><strong>${escapeHtml(task.title)}</strong></div><span class="status-pill ${task.status==='completed'?'success':task.status==='in_progress'?'info':task.status==='failed'?'error':task.status==='queued'?'warning':'neutral'}">${statusLabels[task.status] || task.status}</span></div>
      <p>${escapeHtml(task.description || 'Sin descripción adicional.')}</p>
      <div class="task-meta"><span>${escapeHtml(task.task_id)}</span><span>${escapeHtml(agentLabels[task.assignee] || task.assignee)}</span><span>Intentos ${task.attempts}/${task.max_attempts}</span>${task.patient_id ? `<span>Paciente ${escapeHtml(task.patient_id)}</span>` : ''}</div>
      ${task.result?.summary ? `<div class="task-result"><b>Resultado del agente</b><p>${escapeHtml(task.result.summary)}</p></div>` : ''}
      ${task.error ? `<div class="task-error">${escapeHtml(task.error)}</div>` : ''}
      ${actions ? `<div class="task-actions">${actions}</div>` : ''}
    </article>`;
  }).join('') || 'Todavía no hay tareas. Crea una o realiza un traslado para generar una tarea de limpieza.';
  document.querySelectorAll('[data-task-run]').forEach(btn => btn.addEventListener('click', async () => {
    btn.disabled = true;
    try { await api(`/api/tasks/${encodeURIComponent(btn.dataset.taskRun)}/run`, {method:'POST',body:'{}'}); toast('El agente ha procesado la tarea.'); await refresh(); }
    catch(e) { toast(`No se pudo procesar: ${e.message}`,'error'); await refresh(); }
  }));
  document.querySelectorAll('[data-task-retry]').forEach(btn => btn.addEventListener('click', async () => {
    try { await api(`/api/tasks/${encodeURIComponent(btn.dataset.taskRetry)}/retry`, {method:'POST',body:'{}'}); toast('Tarea devuelta a la cola.'); await refresh(); }
    catch(e) { toast(e.message,'error'); }
  }));
  document.querySelectorAll('[data-task-cancel]').forEach(btn => btn.addEventListener('click', async () => {
    if (!confirm('¿Cancelar esta tarea?')) return;
    try { await api(`/api/tasks/${encodeURIComponent(btn.dataset.taskCancel)}/cancel`, {method:'POST',body:'{}'}); toast('Tarea cancelada.'); await refresh(); }
    catch(e) { toast(e.message,'error'); }
  }));
}

async function transferPatient(event) {
  event.preventDefault();
  const encounterId = $('transfer-encounter').value.trim();
  const targetBed = $('transfer-target').value;
  if (!targetBed) { toast('Selecciona una cama de destino disponible.', 'error'); return; }
  try {
    const result = await api(`/api/encounters/${encodeURIComponent(encounterId)}/transfer`, {
      method:'POST', body:JSON.stringify({target_bed_id:targetBed})
    });
    toast(`Traslado realizado: ${result.previous_bed.bed_id} → ${result.current_bed.bed_id} · ADT^A02.`);
    await refresh();
  } catch (e) { toast(`No se pudo trasladar: ${e.message}`, 'error'); }
}

function renderPostmortems(reports) {
  const signature=JSON.stringify(reports);
  if(state.reportRender===signature)return;
  state.reportRender=signature;
  $('postmortem-list').classList.toggle('empty-state', !reports.length);
  $('postmortem-list').innerHTML = reports.map(report => `
    <article class="postmortem-card">
      <div class="postmortem-head"><div><strong>${escapeHtml(report.title)}</strong><small>${escapeHtml(report.incident_id)} · ${dateTime(report.created_at)}</small></div><span class="status-pill ${report.final_status==='resolved'?'success':'warning'}">${escapeHtml(report.final_status)}</span></div>
      <p>${escapeHtml(report.summary)}</p>
      <details><summary>Ver hallazgos, cronología y acciones correctivas</summary>
        <div class="postmortem-columns"><div><b>Hallazgos</b><ul>${(report.findings || []).map(item=>`<li>${escapeHtml(item)}</li>`).join('')}</ul></div><div><b>Acciones correctivas</b><ul>${(report.corrective_actions || []).map(item=>`<li>${escapeHtml(item)}</li>`).join('')}</ul></div></div>
        <div class="postmortem-timeline">${(report.timeline || []).map(item=>`<div><small>${escapeHtml(item.stage)} · ${dateTime(item.timestamp)}</small><p>${escapeHtml(item.detail)}</p></div>`).join('')}</div>
      </details>
    </article>`).join('') || 'Los informes aparecerán cuando se cierre una incidencia.';
}

function renderIncidents(incidents) {
  const open = incidents.filter(i => ['open','investigating','waiting_approval'].includes(i.status)).length;
  $('incident-open-count').textContent = open;
  $('incident-list').classList.toggle('empty-state', !incidents.length);
  const labels = {open:'Abierta',investigating:'Investigando',waiting_approval:'Pendiente de Dirección',resolved:'Resuelta',rejected:'Rechazada'};
  const severity = {low:'Baja',medium:'Media',high:'Alta',critical:'Crítica'};
  $('incident-list').innerHTML = [...incidents].reverse().map(i => {
    const review = i.review || {};
    const metadata = i.metadata || {};
    const duplicate = metadata.duplicate_test;
    const validation = metadata.validation_evidence;
    return `<article class="incident-card ${escapeHtml(i.severity)}">
      <div class="incident-card-head"><div><span class="incident-severity ${escapeHtml(i.severity)}">${severity[i.severity] || i.severity}</span><strong>${escapeHtml(i.title)}</strong></div><span class="status-pill ${i.status==='resolved'?'success':i.status==='waiting_approval'?'warning':i.status==='rejected'?'error':'neutral'}">${labels[i.status] || i.status}</span></div>
      <p>${escapeHtml(i.description)}</p>
      <div class="incident-meta"><span>${escapeHtml(i.incident_id)}</span><span>Responsable: ${escapeHtml(agentNames[i.assigned_agent]||i.assigned_agent || '—')}</span><span>Revisión: ${escapeHtml(agentNames[i.reviewer_agent]||i.reviewer_agent || '—')}</span><span>${dateTime(i.created_at)}</span></div>
      ${i.recommendation ? `<div class="incident-recommendation"><b>Propuesta coordinada</b><p>${escapeHtml(i.recommendation)}</p></div>` : ''}
      ${review.decision ? `<div class="incident-review"><b>Revisión por pares · ${review.decision==='challenge'?'Cuestionada':'Conforme'}</b><p>${escapeHtml(review.review_rationale || '')}</p></div>` : ''}
      ${duplicate ? `<small class="incident-evidence">Control MSH-10 · MSA-${escapeHtml(duplicate.ack_code || '??')} · ${escapeHtml(duplicate.control_id || '')}</small>` : ''}
      ${validation ? `<small class="incident-evidence">Validación FHIR · ${escapeHtml((validation.errors || []).join(' · '))}</small>` : ''}
      ${i.status==='waiting_approval' ? `<button class="mini-action" data-incident-office="${escapeHtml(i.incident_id)}">Revisar en Dirección ↗</button>` : ''}
    </article>`;
  }).join('') || 'Sin incidencias. Simula una para ver la investigación.';
  document.querySelectorAll('[data-incident-office]').forEach(btn => btn.addEventListener('click', () => setView('office')));
}

function renderAgentMemories(memories) {
  const names = {supervisor:'Dr. Vega',admissions:'Lucía',doctor:'Dra. Martín',nurse:'Marcos',lab:'Irene',pharmacy:'Pablo',interop:'Nora',auditor:'Álex',it:'Hugo'};
  $('agent-memory-list').innerHTML = memories.map(item => {
    const memory = item.memory || {};
    const recent = memory.recent_tasks || [];
    return `<article class="memory-card"><div class="memory-card-head"><strong>${escapeHtml(names[item.agent_id] || item.agent_id)}</strong><span>${Number(memory.tasks_completed || 0)} tareas</span></div><small>${escapeHtml(item.agent_id)} · ${item.updated_at ? dateTime(item.updated_at) : 'Sin actividad'}</small><p><b>Último ámbito:</b> ${escapeHtml(memory.last_topic || 'Sin experiencia registrada')}</p><p><b>Último resumen:</b> ${escapeHtml(memory.last_summary || 'Todavía no hay memoria de trabajo.')}</p><div class="memory-history">${recent.slice(-3).map(task => `<span>${escapeHtml(task.task_type || 'tarea')}</span>`).join('')}</div></article>`;
  }).join('') || '<div class="empty-state">La memoria se irá construyendo conforme trabajen los agentes.</div>';
}

function parseSegments(raw) {
  return String(raw || '').split(/\r?\n|\r/).filter(Boolean).map(line => {
    const fields = line.split('|'); return {name:fields[0],fields:fields.slice(1),raw:line};
  });
}
function visitLabel(message){
  const pv=message.raw?.split(/\r|\n/).find(s=>s.startsWith('PV1|'))?.split('|');
  if(!pv)return '';
  const code=pv[3]?.split('^')[0]||'';
  const unit=specialists[code.toLowerCase()]?.[1]||({OBS:'Observación',MED:'Planta',UCI:'UCI'})[code]||code;
  const kind=({E:'Urgencias',O:'Ambulatorio',I:'Ingreso'})[pv[2]];
  return kind?' · '+kind+(unit&&pv[2]!=='E'?' · '+unit:''):'';
}
function renderMessages(messages) {
  if(!messages.length){
    state.selectedMessage=null; state.hl7DetailVersion=null;
    $('message-detail').classList.add('empty-state');
    $('message-detail').textContent='Inicia la simulación para ver el primer ingreso y su respuesta.';
    $('message-detail-subtitle').textContent='Sin mensaje seleccionado';
    $('message-status').textContent='En espera';
    $('message-status').className='status-pill neutral';
  }
  if(messages.length&&!messages.some(m=>m.id===state.selectedMessage))state.selectedMessage=messages.at(-1).id;
  $('message-list').classList.toggle('empty-state', !messages.length);
  $('message-list').innerHTML = messages.map(m => `
    <button class="message-item ${state.selectedMessage === m.id ? 'selected':''}" data-search="${escapeHtml(m.raw)}" data-message="${escapeHtml(m.id)}">
      <span class="type-icon">${escapeHtml((m.message_type || 'HL7').split('^')[0])}</span>
      <span class="item-copy"><strong>${escapeHtml(m.message_type)}</strong><small>${escapeHtml(m.source+visitLabel(m))} · ${escapeHtml(m.control_id)}</small></span>
      <span class="item-meta">${timeOnly(m.timestamp)}<br><span class="status-pill ${m.status==='accepted'?'success':'error'}">${escapeHtml(({accepted:'Aceptado',rejected:'Rechazado',duplicate:'Duplicado'})[m.status]||m.status)}</span></span>
    </button>`).join('') || 'Todavía no hay mensajes. Inicia una simulación.';
  document.querySelectorAll('[data-message]').forEach(btn => btn.addEventListener('click', () => { state.selectedMessage=btn.dataset.message; renderMessages(messages); areas.refresh(); if(matchMedia('(max-width:950px)').matches)$('message-detail').parentElement.scrollIntoView(); }));
  const selected = messages.find(m => m.id === state.selectedMessage) || messages[messages.length-1];
  if (selected) { state.selectedMessage = selected.id; renderMessageDetail(selected); }
}
function renderMessageDetail(message) {
  if (!message) return;
  const signature=JSON.stringify([message,state.snapshot?.ward_history?.links?.filter(link=>link.source_message_id===message.id)]);
  if(state.hl7DetailVersion===signature)return;
  state.hl7DetailVersion=signature;
  $('message-detail-subtitle').textContent = `${message.message_type}${visitLabel(message)} · ${message.control_id} · ${dateTime(message.timestamp)}`;
  $('message-status').className = `status-pill ${message.status==='accepted'?'success':'error'}`;
  $('message-status').textContent = ({accepted:'Aceptado',rejected:'Rechazado',duplicate:'Duplicado'})[message.status]||message.status;
  const segments = parseSegments(message.raw);
  const rows = segments.map(s => `<tr><td class="segment-name">${escapeHtml(s.name)}</td><td>${s.fields.map((f,i)=>{const fieldNo=i+(s.name==='MSH'?2:1);return `<span class="field-chip" title="Campo ${fieldNo}">${fieldNo}: ${escapeHtml(f || '∅')}</span>`}).join('')}</td></tr>`).join('');
  const validation = message.validation || {};
  const validationHtml = `<div class="detail-section"><h3>Validación estructural</h3><p>${validation.engine==='hl7apy'?'hl7apy · análisis estricto con agrupación':validation.engine==='local'?'Solo reglas locales · hl7apy no instalado':'Registro histórico · motor sin identificar'}</p><div class="resource-summary"><span class="status-pill ${validation.valid?'success':'error'}">${validation.valid?'VÁLIDO':'CON ERRORES'}</span>${(validation.errors||[]).map(e=>`<span>${escapeHtml(e)}</span>`).join('')}</div></div>`;
  const links=(state.snapshot?.ward_history?.links||[]).filter(r=>r.source_message_id===message.id);
  const derived=links.length?links.map(r=>({resourceType:r.resource_type,id:r.resource_id,version:r.version})):
    (state.snapshot?.resources || []).filter(r=>r.source_message_id===message.id);
  const derivedHtml = derived.length ? derived.map(r => `<button class="reference-link" data-derived-resource="${escapeHtml(r.resourceType+'/'+r.id)}">${escapeHtml(r.resourceType+'/'+r.id)} · v${r.version}</button>`).join('') : '<span class="field-chip">Sin recursos derivados</span>';
  $('message-detail').classList.remove('empty-state');
  $('message-detail').innerHTML = `
    <div class="detail-section"><button class="mini-action" data-trace-from="${escapeHtml(message.id)}">Ver transformación de este mensaje →</button><h3>Estructura de segmentos</h3><table class="segment-table"><thead><tr><th>SEG</th><th>CAMPOS</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="detail-section"><h3>Mensaje original · pipe-delimited</h3><pre class="raw-message">${escapeHtml(message.raw)}</pre></div>
    ${validationHtml}
    <div class="detail-section"><h3>ACK / NACK recibido · MLLP local</h3><pre class="ack-box">${escapeHtml(message.ack || 'Sin ACK')}</pre></div>
    <div class="detail-section"><h3>Recursos FHIR derivados</h3><div class="reference-list">${derivedHtml}</div></div>
    <div class="resource-summary"><span>Control ID: ${escapeHtml(message.control_id)}</span><span>Origen: ${escapeHtml(message.source)}</span><span>Dirección: ${escapeHtml(message.direction)}</span></div>`;
  document.querySelectorAll('[data-derived-resource]').forEach(btn => btn.addEventListener('click', () => {
    areas.clear('resource-list'); state.selectedResource = btn.dataset.derivedResource; setView('fhir'); renderResources(state.snapshot.resources);
  }));
}

const resourceSymbols = {Patient:'◉',Encounter:'▣',ServiceRequest:'↗',Specimen:'◌',Observation:'⌁',DiagnosticReport:'▤',Organization:'⌂',Practitioner:'♙',Location:'⌖',Appointment:'◷',MedicationRequest:'Rx',MedicationDispense:'Rx',Task:'☷',CareTeam:'✚',Provenance:'P',AuditEvent:'A',Bundle:'B'};
function renderResources(resources) {
  if(!resources.length){
    state.detailVersion=null;state.selectedResource=null;
    $('resource-title').textContent='Detalle del recurso';
    $('resource-subtitle').textContent='Sin selección';
    $('resource-validity').textContent='—';
    $('resource-detail').textContent='Aquí verás las referencias y las versiones de cada recurso.';
  }
  if(resources.length&&!resources.some(r=>r.resourceType+'/'+r.id===state.selectedResource)){
    const initial=resources.find(r=>r.resourceType==='Patient')||resources[0];
    state.selectedResource=initial.resourceType+'/'+initial.id;
  }
  $('resource-list').classList.toggle('empty-state', !resources.length);
  $('resource-list').innerHTML = resources.map(r => `
    <button class="resource-item ${state.selectedResource===r.resourceType+'/'+r.id?'selected':''}" data-resource="${escapeHtml(r.resourceType+'/'+r.id)}">
      <span class="resource-icon">${resourceSymbols[r.resourceType] || '◇'}</span>
      <span class="item-copy"><strong>${escapeHtml(r.resourceType)}/${escapeHtml(r.id)}</strong><small>Versión ${r.version} · ${escapeHtml(r.updated_at ? timeOnly(r.updated_at) : '')}</small></span>
      <span class="item-meta"><span class="status-pill ${r.status==='valid'?'success':'error'}">${escapeHtml(({valid:'Válido',invalid:'No válido'})[r.status]||r.status)}</span></span>
    </button>`).join('') || 'Los recursos aparecerán cuando comience la actividad.';
  document.querySelectorAll('[data-resource]').forEach(btn => btn.addEventListener('click', () => {
    state.selectedResource = btn.dataset.resource; renderResources(resources);
    areas.refresh(); if(matchMedia('(max-width:950px)').matches)$('resource-detail').parentElement.scrollIntoView();
  }));
  const selected = resources.find(r=>r.resourceType+'/'+r.id===state.selectedResource) || resources[resources.length-1];
  if (selected) { state.selectedResource = selected.resourceType+'/'+selected.id; renderResourceDetail(selected); }
}
function collectReferences(value, refs=[]) {
  if (!value || typeof value !== 'object') return refs;
  if (typeof value.reference === 'string' && value.reference.includes('/')) refs.push(value.reference);
  for (const child of Object.values(value)) if (child && typeof child === 'object') collectReferences(child, refs);
  return [...new Set(refs)];
}
function renderResourceDetail(record) {
  if (!record) return;
  const resource = record.resource;
  const signature=JSON.stringify(record);
  if(state.detailVersion===signature)return;
  state.detailVersion=signature;
  $('resource-title').textContent = `${record.resourceType}/${record.id}`;
  $('resource-subtitle').textContent = `FHIR R4 · versión ${record.version} · ${record.updated_at ? dateTime(record.updated_at) : ''}`;
  $('resource-validity').className = `status-pill ${record.status==='valid'?'success':'error'}`;
  $('resource-validity').textContent = ({valid:'Válido',invalid:'No válido'})[record.status]||record.status;
  const refs = collectReferences(resource);
  const refsHtml = refs.length ? refs.map(ref => `<button class="reference-link" data-ref="${escapeHtml(ref)}">${escapeHtml(ref)}</button>`).join('') : '<span class="field-chip">Sin referencias</span>';
  $('resource-detail').classList.remove('empty-state');
  $('resource-detail').innerHTML = `
    <div class="resource-summary"><span>${escapeHtml(record.resourceType)}</span><span>ID: ${escapeHtml(record.id)}</span><span>Estado: ${escapeHtml(resource.status || '—')}</span></div>
    ${record.resourceType==='ServiceRequest' && ['active','on-hold'].includes(resource.status) ? `<div class="detail-section"><button class="mini-action danger" id="cancel-service-request">Cancelar solicitud · ORM^O01 / ORC-1=CA</button><small class="form-hint">La cancelación revoca la ServiceRequest y conserva la traza HL7/FHIR.</small></div>` : ''}
    <div class="detail-section"><h3>Referencias relacionadas</h3><div class="reference-list">${refsHtml}</div></div>
    <div class="detail-section"><h3>JSON FHIR</h3><pre class="json-view">${escapeHtml(JSON.stringify(resource,null,2))}</pre></div>
    <div class="detail-section"><h3>Procedencia</h3><div class="resource-summary"><span>Mensaje HL7: ${escapeHtml(record.source_message_id || 'Creación directa del simulador')}</span>${record.source_message_id ? `<button class="reference-link" data-source-message="${escapeHtml(record.source_message_id)}">Abrir mensaje HL7 ↗</button>` : ''}</div></div>
    <div class="detail-section"><h3>Historial de versiones</h3><div id="resource-history" class="history-list">Consultando historial…</div></div>`;
  loadResourceHistory(record);
  const cancelButton = $('cancel-service-request');
  if (cancelButton) cancelButton.addEventListener('click', async () => {
    const reason = prompt('Motivo de cancelación de la solicitud (simulado):', 'Solicitud cancelada por decisión del equipo.');
    if (!reason || reason.trim().length < 3) return;
    try { await api(`/api/service-requests/${encodeURIComponent(record.id)}/cancel`, {method:'POST', body:JSON.stringify({reason:reason.trim()})}); toast('ServiceRequest revocada · ORM^O01 CA emitido.'); await refresh(); }
    catch(e) { toast(`No se pudo cancelar: ${e.message}`,'error'); }
  });
  document.querySelectorAll('[data-source-message]').forEach(btn => btn.addEventListener('click', () => {
    const message = state.snapshot.messages.find(m => m.id === btn.dataset.sourceMessage);
    if (message) { areas.clear('message-list'); state.selectedMessage = message.id; setView('hl7'); renderMessages(state.snapshot.messages); }
  }));
  document.querySelectorAll('[data-ref]').forEach(btn => btn.addEventListener('click', () => {
    const [type,id] = btn.dataset.ref.split('/');
    const target = state.snapshot.resources.find(r=>r.resourceType===type && r.id===id);
    if (target) { areas.clear('resource-list'); state.selectedResource=btn.dataset.ref; setView('fhir'); renderResources(state.snapshot.resources); }
    else toast(`Referencia ${btn.dataset.ref} no incluida en el repositorio visible.`);
  }));
}

async function loadResourceHistory(record) {
  const target = $('resource-history');
  if (!target) return;
  const key = `${record.resourceType}/${record.id}`;
  const renderHistory = versions => {
    if (state.selectedResource !== key || !$('resource-history')) return;
    $('resource-history').innerHTML = versions.map(version => `
      <div class="history-row"><span class="history-version">v${version.version}</span><span>${dateTime(version.updated_at)}</span><span class="status-pill ${version.status==='valid'?'success':'error'}">${escapeHtml(version.status)}</span></div>`).join('') || 'Sin versiones registradas.';
  };
  const cached = state.resourceHistoryCache[key];
  const cachedVersion = cached?.length ? Math.max(...cached.map(item => item.version)) : 0;
  if (cached && cachedVersion >= record.version) { renderHistory(cached); return; }
  if (state.resourceHistoryLoading[key]) return;
  state.resourceHistoryLoading[key] = true;
  try {
    const data = await api(`/api/resources/${encodeURIComponent(record.resourceType)}/${encodeURIComponent(record.id)}/history`);
    state.resourceHistoryCache[key] = data.versions || [];
    renderHistory(state.resourceHistoryCache[key]);
  } catch { if (state.selectedResource === key && $('resource-history')) $('resource-history').textContent = 'No hay historial disponible.'; }
  finally { delete state.resourceHistoryLoading[key]; }
}

const networkNodes = {
  welcome:{x:120,y:62,name:'Alma',dept:'Acogida'},
  capacity:{x:330,y:265,name:'Bruno',dept:'Gestión de camas'},
  porter:{x:570,y:418,name:'Leo',dept:'Transporte interno'},
  records:{x:891,y:82,name:'Vera',dept:'Documentación'},
  supervisor:{x:500,y:250,name:'Dr. Vega',dept:'Dirección'},
  auditor:{x:500,y:55,name:'Álex',dept:'Auditoría'},
  admissions:{x:165,y:170,name:'Lucía',dept:'Admisiones'},
  doctor:{x:290,y:65,name:'Dra. Martín',dept:'Medicina'},
  nurse:{x:720,y:95,name:'Marcos',dept:'Enfermería'},
  lab:{x:165,y:390,name:'Irene',dept:'Laboratorio'},
  pharmacy:{x:390,y:405,name:'Pablo',dept:'Farmacia'},
  interop:{x:720,y:390,name:'Nora',dept:'Interoperabilidad'},
  it:{x:860,y:240,name:'Hugo',dept:'Sistemas'},
};
for(const id of units)networkNodes[id]={name:specialists[id][0],dept:specialists[id][1]};
Object.values(networkNodes).forEach((n,i)=>{n.x=90+i%7*180+(i>=28?360:0);n.y=50+Math.floor(i/7)*100});
const networkNameToId = Object.fromEntries(Object.entries(networkNodes).map(([id,node])=>[node.name.toLowerCase(),id]));

function renderAgentNetwork(snapshot) {
  const messages = snapshot.agent_messages || [];
  const missions = snapshot.agent_missions || [];
  const agents = snapshot.agents || [];
  const signature = `${messages.slice(-40).map(m=>m.id || `${m.timestamp}:${m.sender}:${m.recipient}`).join('|')}::${agents.map(a=>`${a.id}:${a.status}`).join('|')}`;
  if (signature === state.networkSignature) return;
  state.networkSignature = signature;

  const recent = messages.slice(-40);
  const edges = new Map();
  for (const message of recent) {
    const from = networkNameToId[String(message.sender || '').toLowerCase()];
    const to = networkNameToId[String(message.recipient || '').toLowerCase()];
    if (!from || !to || from === to) continue;
    const key = `${from}|${to}`;
    const edge = edges.get(key) || {from,to,count:0,last:message.timestamp,subject:message.subject || ''};
    edge.count += 1;
    if (!edge.last || new Date(message.timestamp) > new Date(edge.last)) { edge.last = message.timestamp; edge.subject = message.subject || ''; }
    edges.set(key,edge);
  }
  const edgeList = [...edges.values()].sort((a,b)=>new Date(b.last)-new Date(a.last)).slice(0,18);
  const activeIds = new Set();
  for (const edge of edgeList) { activeIds.add(edge.from); activeIds.add(edge.to); }
  for (const agent of agents) if (agent.status && agent.status !== 'idle') activeIds.add(agent.id);

  const paths = edgeList.map((edge,index)=>{
    const a=networkNodes[edge.from], b=networkNodes[edge.to];
    const dx=b.x-a.x, dy=b.y-a.y, length=Math.max(1,Math.hypot(dx,dy));
    const bend=(index%2===0?1:-1)*Math.min(42,14+edge.count*4);
    const cx=(a.x+b.x)/2-(dy/length)*bend, cy=(a.y+b.y)/2+(dx/length)*bend;
    const id=`network-edge-${index}`;
    const stroke=edge.count>1?'#0e9286':'#5c9ab4';
    return `<g class="network-edge-group"><path id="${id}" d="M ${a.x} ${a.y} Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${b.x} ${b.y}" fill="none" stroke="${stroke}" stroke-width="${Math.min(4,1.8+edge.count*.65)}" stroke-linecap="round" opacity=".78" marker-end="url(#network-arrow)"/><circle r="3.5" fill="#13a18e"><animateMotion dur="${Math.max(2.2,5-edge.count*.35)}s" repeatCount="indefinite"><mpath href="#${id}"/></animateMotion></circle><title>${escapeHtml(networkNodes[edge.from].name)} → ${escapeHtml(networkNodes[edge.to].name)} · ${edge.count} mensaje(s)</title></g>`;
  }).join('');

  const nodes = Object.entries(networkNodes).map(([id,node])=>{
    const active=activeIds.has(id), color=agentColors[id] || '#71858d';
    return `<g class="network-node ${active?'is-active':''} ${['supervisor','auditor'].includes(id)?'is-lead':''}" data-network-agent="${id}" tabindex="0" role="button" aria-label="Ver agente ${escapeHtml(node.name)}"><rect x="${node.x-76}" y="${node.y-31}" width="152" height="62" rx="13" fill="#ffffff" stroke="${active?color:'#dce7e9'}" stroke-width="${active?2:1.2}"/><circle cx="${node.x-51}" cy="${node.y}" r="14" fill="${color}"/><text x="${node.x-51}" y="${node.y+3.5}" text-anchor="middle" class="network-initial">${agentInitials[id] || 'AG'}</text><text x="${node.x-29}" y="${node.y-3}" class="network-name">${escapeHtml(node.name)}</text><text x="${node.x-29}" y="${node.y+13}" class="network-dept">${escapeHtml(node.dept)}</text>${active?`<circle cx="${node.x+62}" cy="${node.y-18}" r="4" fill="#19a386" class="network-live-dot"/>`:''}<title>${escapeHtml(node.name)} · ${escapeHtml(node.dept)} · ${active?'Con comunicación reciente':'Sin comunicación reciente'}</title></g>`;
  }).join('');
  $('agent-network-map').innerHTML = `<svg viewBox="0 0 1260 500" role="img" aria-label="Red dirigida de mensajes entre agentes"><defs><marker id="network-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#5c9ab4"/></marker><pattern id="network-grid" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M28 0H0V28" fill="none" stroke="#eaf0f1" stroke-width="1"/></pattern></defs><rect x="0" y="0" width="1000" height="500" rx="16" fill="url(#network-grid)"/>${paths}${nodes}</svg>`;
  document.querySelectorAll('[data-network-agent]').forEach(node=>{
    const open=()=>{
      setView('agents');
      const card=$('profile-'+node.dataset.networkAgent);
      if(card){card.tabIndex=-1;card.focus();card.scrollIntoView({block:'center'});}
    };
    node.addEventListener('click',open);
    node.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();open();}});
  });

  const connected = new Set(edgeList.flatMap(edge=>[edge.from,edge.to]));
  $('network-message-count').textContent = messages.length;
  $('network-agent-count').textContent = connected.size;
  $('network-mission-count').textContent = missions.length;
  $('agent-network-feed').innerHTML = recent.slice(-6).reverse().map(message=>{
    const from=networkNameToId[String(message.sender || '').toLowerCase()];
    const to=networkNameToId[String(message.recipient || '').toLowerCase()];
    return `<article class="network-message"><div class="network-message-route"><span class="agent-avatar" style="background:${agentColors[from] || '#71858d'}">${agentInitials[from] || 'AG'}</span><i>→</i><span class="agent-avatar" style="background:${agentColors[to] || '#71858d'}">${agentInitials[to] || 'AG'}</span><div><b>${escapeHtml(message.sender)}</b><small>para ${escapeHtml(message.recipient)}</small></div></div><strong>${escapeHtml(message.subject || 'Comunicación interna')}</strong><small>${timeOnly(message.timestamp)} · ${escapeHtml(message.workflow_id || 'Hospital')}</small></article>`;
  }).join('') || '<div class="network-empty"><span>⌁</span><b>La red está en calma</b><small>Convoca un comité para ver cómo se comunican, contrastan y solicitan apoyo los agentes.</small></div>';
}

function renderAnalytics(a) {
  const tasks = a.tasks || {}, beds = a.beds || {}, hl7 = a.hl7 || {}, fhir = a.fhir || {}, incidents = a.incidents || {}, approvals = a.approvals || {}, pharmacy = a.pharmacy || {};
  const status = tasks.by_status || {};
  const cards = [
    ['Ocupación', `${beds.occupancy_percent ?? 0}%`, `${beds.by_status?.occupied || 0} / ${beds.total || 0} camas ocupadas`],
    ['Tareas activas', `${(status.queued || 0) + (status.in_progress || 0)}`, `${status.completed || 0} completadas · ${status.failed || 0} fallidas`],
    ['ACK positivos', hl7.ack_success_percent == null ? '—' : `${hl7.ack_success_percent}%`, `${hl7.accepted || 0} aceptados de ${hl7.total || 0} mensajes`],
    ['Recursos FHIR', `${fhir.total || 0}`, `${fhir.invalid || 0} con estado de validación no válido`],
    ['Incidencias activas', `${incidents.active || 0}`, `${incidents.critical || 0} críticas en el histórico`],
    ['Stock bajo', `${pharmacy.low_stock_items || 0}`, `${pharmacy.active_reservations || 0} reservas activas`],
  ];
  const destinations=['operations','tasks','hl7','fhir','incidents','pharmacy'];
  const target = $('analytics-kpis');
  if (target) target.innerHTML = cards.map(([label,value,detail],i) => `<button data-goto="${destinations[i]}" class="analytics-kpi"><small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong><span>${escapeHtml(detail)}</span></button>`).join('');
  if ($('analytics-updated')) $('analytics-updated').textContent = a.generated_at ? timeOnly(a.generated_at) : '—';
  const departments = tasks.by_department || [];
  $('department-metrics').innerHTML = departments.length ? departments.map(d => {
    const max = Math.max(1, d.total || 0);
    const pct = Math.round(100 * (d.completed || 0) / max);
    return `<div class="department-row"><div class="department-row-head"><strong>${escapeHtml(d.department)}</strong><span>${d.completed || 0}/${d.total || 0} completadas</span></div><div class="department-track"><i style="width:${pct}%"></i></div><small>${d.queued || 0} en cola · ${d.in_progress || 0} en curso · ${d.failed || 0} fallidas</small></div>`;
  }).join('') : '<div class="empty-state">Aún no hay tareas suficientes para calcular carga departamental.</div>';
  const fhirTypes = Object.entries(fhir.by_type || {}).sort((a,b)=>b[1]-a[1]);
  $('interop-metrics').innerHTML = `<div class="interop-stat"><span>Mensajes HL7</span><strong>${hl7.total || 0}</strong><small>${hl7.accepted || 0} AA · ${hl7.rejected || 0} AE · ${hl7.duplicates || 0} AR</small></div><div class="interop-stat"><span>FHIR R4</span><strong>${fhir.total || 0}</strong><small>${fhirTypes.map(([k,v])=>`${escapeHtml(k)} ${v}`).join(' · ') || 'Sin recursos'}</small></div><div class="interop-stat"><span>Decisiones HITL</span><strong>${approvals.pending || 0}</strong><small>Solicitudes pendientes de Dirección</small></div>`;
  const wait = tasks.mean_queue_wait_seconds, p90 = tasks.p90_queue_wait_seconds, processing = tasks.mean_processing_seconds;
  $('queue-performance').innerHTML = `<div><small>Espera media en cola</small><strong>${wait == null ? '—' : `${wait.toFixed(1)} s`}</strong></div><div><small>Percentil 90 de espera</small><strong>${p90 == null ? '—' : `${p90.toFixed(1)} s`}</strong></div><div><small>Procesamiento medio</small><strong>${processing == null ? '—' : `${processing.toFixed(1)} s`}</strong></div><div><small>Mediana de espera</small><strong>${tasks.median_queue_wait_seconds == null ? '—' : `${tasks.median_queue_wait_seconds.toFixed(1)} s`}</strong></div>`;
}

function renderPharmacy(items, reservations, movements) {
  const itemSelects = [$('pharmacy-stock-item'), $('pharmacy-reserve-item')];
  itemSelects.forEach(select => {
    if (!select) return;
    const previous = select.value;
    select.innerHTML = items.map(item => `<option value="${escapeHtml(item.item_id)}">${escapeHtml(item.item_id)} · ${escapeHtml(item.display)}</option>`).join('');
    if (items.some(item => item.item_id === previous)) select.value = previous;
  });
  $('pharmacy-low-count').textContent = items.filter(item => item.low_stock).length;
  $('pharmacy-items').innerHTML = items.map(item => `<article class="pharmacy-item ${item.low_stock?'low-stock':''}"><div class="pharmacy-item-head"><span>${escapeHtml(item.item_id)}</span><b class="${item.low_stock?'stock-warning':'stock-ok'}">${item.low_stock?'BAJO MÍNIMO':'NORMAL'}</b></div><strong>${escapeHtml(item.display)}</strong><small>${escapeHtml(item.category)} · ${escapeHtml(item.unit)}</small><div class="stock-numbers"><div><b>${item.on_hand}</b><small>Físico</small></div><div><b>${item.reserved}</b><small>Reservado</small></div><div><b>${item.available}</b><small>Disponible</small></div><div><b>${item.reorder_level}</b><small>Mínimo</small></div></div></article>`).join('') || '<div class="empty-state">No hay artículos de inventario.</div>';
  $('pharmacy-reservations').innerHTML = reservations.length ? reservations.map(r => `<article class="pharmacy-reservation"><div><strong>${escapeHtml(r.order_id)}</strong><small>${escapeHtml(r.item_id)} · ${r.quantity} uds. · ${escapeHtml(r.patient_id || 'Sin paciente')}</small><small>${escapeHtml(({reserved:'Reservado',dispensed:'Dispensado',cancelled:'Cancelado'})[r.status]||r.status)} · ${dateTime(r.created_at)}</small></div>${r.status==='reserved'?`<div class="pharmacy-actions"><button class="mini-action" data-pharm-dispense="${escapeHtml(r.reservation_id)}">Dispensar</button><button class="mini-action danger" data-pharm-cancel="${escapeHtml(r.reservation_id)}">Liberar</button></div>`:''}</article>`).join('') : '<div class="empty-state">Todavía no hay reservas.</div>';
  $('pharmacy-movements').innerHTML = movements.length ? movements.slice(0,30).map(m => `<div class="movement-row"><span>${dateTime(m.created_at)}</span><strong>${escapeHtml(m.item_id)}</strong><span>${escapeHtml(({adjust:'Ajuste',reserve:'Reserva',dispense:'Dispensación',release:'Liberación',stock_in:'Entrada'})[m.movement_type]||m.movement_type)}</span><b>${m.quantity>0?'+':''}${m.quantity}</b><small>${escapeHtml(m.notes || '')}</small></div>`).join('') : '<div class="empty-state">Todavía no hay movimientos.</div>';
  document.querySelectorAll('[data-pharm-dispense]').forEach(btn => btn.addEventListener('click', async () => {
    try { await api(`/api/pharmacy/reservations/${encodeURIComponent(btn.dataset.pharmDispense)}/dispense`,{method:'POST',body:'{}'}); toast('Dispensación registrada y stock actualizado.'); await refresh(); }
    catch(e) { toast(e.message,'error'); }
  }));
  document.querySelectorAll('[data-pharm-cancel]').forEach(btn => btn.addEventListener('click', async () => {
    try { await api(`/api/pharmacy/reservations/${encodeURIComponent(btn.dataset.pharmCancel)}/cancel`,{method:'POST',body:'{}'}); toast('Reserva liberada.'); await refresh(); }
    catch(e) { toast(e.message,'error'); }
  }));
}

async function adjustPharmacyStock(event) {
  event.preventDefault();
  const payload = {item_id:$('pharmacy-stock-item').value, quantity:Number($('pharmacy-stock-quantity').value), reason:$('pharmacy-stock-reason').value.trim()};
  try { await api('/api/pharmacy/stock',{method:'POST',body:JSON.stringify(payload)}); toast('Movimiento de inventario registrado.'); $('pharmacy-stock-reason').value=''; await refresh(); }
  catch(e) { toast(`No se pudo actualizar el stock: ${e.message}`,'error'); }
}

async function createPharmacyReservation(event) {
  event.preventDefault();
  const payload = {item_id:$('pharmacy-reserve-item').value, quantity:Number($('pharmacy-reserve-quantity').value), order_id:$('pharmacy-order-id').value.trim(), patient_id:$('pharmacy-patient-id').value.trim()||null, encounter_id:$('pharmacy-encounter-id').value.trim()||null};
  try { await api('/api/pharmacy/reservations',{method:'POST',body:JSON.stringify(payload)}); toast('Existencias reservadas correctamente.'); $('pharmacy-order-id').value=''; await refresh(); }
  catch(e) { toast(`No se pudo reservar: ${e.message}`,'error'); }
}

async function loadScenarios() {
  try {
    const data = await api('/api/scenarios');
    $('scenario-cards').innerHTML = (data.scenarios || []).map(s => `<article class="scenario-card"><div class="scenario-card-top"><span class="scenario-symbol">${s.scenario_id==='standard'?'▦':s.scenario_id==='interop_stress'?'⇄':s.scenario_id==='lab_delay'?'◷':'▤'}</span><span class="tiny-tag">${s.incident_type ? 'EJERCICIO CON INCIDENCIA' : 'FLUJO COMPLETO'}</span></div><h3>${escapeHtml(s.name)}</h3><p>${escapeHtml(s.description)}</p><button class="btn btn-primary" data-scenario-run="${escapeHtml(s.scenario_id)}">Iniciar escenario</button></article>`).join('');
    document.querySelectorAll('[data-scenario-run]').forEach(btn => btn.addEventListener('click', async () => {
      btn.disabled = true;
      try { const result = await api(`/api/scenarios/${encodeURIComponent(btn.dataset.scenarioRun)}/start`,{method:'POST',body:'{}'}); if (result.started) { toast(`Escenario iniciado: ${result.scenario.name}`); setView('hospital'); await refresh(); } else toast(result.reason || 'No se pudo iniciar.','error'); }
      catch(e) { toast(e.message,'error'); }
      finally { btn.disabled = false; }
    }));
  } catch(e) { $('scenario-cards').textContent = `No se pudieron cargar los escenarios: ${e.message}`; }
}

function renderOperations(beds, appointments) {
  const targetSelect = $('transfer-target');
  if (targetSelect) {
    const previous = targetSelect.value;
    const availableBeds = beds.filter(b => b.status === 'available');
    targetSelect.innerHTML = '<option value="">Selecciona una cama disponible</option>' + availableBeds.map(b => `<option value="${escapeHtml(b.bed_id)}">${escapeHtml(b.bed_id)} · ${escapeHtml(b.ward_name)}</option>`).join('');
    if (availableBeds.some(b => b.bed_id === previous)) targetSelect.value = previous;
  }
  const occupied = beds.filter(b => b.status === 'occupied').length;
  const available = beds.filter(b => b.status === 'available').length;
  $('beds-occupied').textContent = occupied;
  $('beds-available').textContent = available;
  $('appointments-total').textContent = appointments.length;
  $('bed-grid').innerHTML = beds.map(bed => {
    const labels = {available:'Disponible',occupied:'Ocupada',cleaning:'Limpieza',blocked:'Bloqueada'};
    const actions = bed.status === 'cleaning' || bed.status === 'blocked'
      ? `<button class="mini-action" data-bed-ready="${escapeHtml(bed.bed_id)}">${bed.status === 'cleaning' ? 'Marcar limpia' : 'Habilitar'}</button>`
      : bed.status === 'available' ? `<button class="mini-action muted" data-bed-block="${escapeHtml(bed.bed_id)}">Bloquear</button>` : '';
    return `<article class="bed-card ${escapeHtml(bed.status)}"><div class="bed-card-top"><span class="bed-symbol">▤</span><span class="status-pill ${bed.status==='available'?'success':bed.status==='occupied'?'info':bed.status==='cleaning'?'warning':'error'}">${labels[bed.status] || bed.status}</span></div><strong>${escapeHtml(bed.bed_id)}</strong><small>${escapeHtml(bed.ward_name)} · Hab. ${escapeHtml(bed.room)}</small><div class="bed-patient">${bed.patient_id ? `Paciente ${escapeHtml(bed.patient_id)}<br><small>${escapeHtml(bed.encounter_id || '')}</small>` : 'Sin paciente asignado'}</div>${actions}</article>`;
  }).join('') || '<div class="empty-state">No hay camas configuradas.</div>';
  document.querySelectorAll('[data-bed-ready]').forEach(btn => btn.addEventListener('click', async () => {
    try { await api(`/api/beds/${encodeURIComponent(btn.dataset.bedReady)}/turnover`, {method:'POST',body:'{}'}); toast('Cama disponible para nuevos ingresos.'); await refresh(); }
    catch(e) { toast(e.message,'error'); }
  }));
  document.querySelectorAll('[data-bed-block]').forEach(btn => btn.addEventListener('click', async () => {
    try { await api(`/api/beds/${encodeURIComponent(btn.dataset.bedBlock)}/block`, {method:'POST',body:'{}'}); toast('Cama retirada de disponibilidad.'); await refresh(); }
    catch(e) { toast(e.message,'error'); }
  }));
  $('appointment-list').classList.toggle('empty-state', !appointments.length);
  $('appointment-list').innerHTML = appointments.map(a => `
    <article class="appointment-card"><div class="appointment-card-head"><strong>${escapeHtml(a.reason)}</strong><span class="status-pill ${a.status==='booked'?'success':'neutral'}">${({booked:'Reservada',arrived:'En atención',fulfilled:'Atendida',cancelled:'Cancelada'})[a.status]||'Pendiente'}</span></div>
    <div class="appointment-meta"><span>${escapeHtml(a.appointment_id)}</span><span>${dateTime(a.start)}</span><span>${escapeHtml(a.location_id)}</span><span>Paciente ${escapeHtml(a.patient_id)}</span></div>
    ${a.status==='booked' && !a.appointment_id.startsWith('APT-T') ? `<div class="appointment-actions"><button class="mini-action" data-appt-move="${escapeHtml(a.appointment_id)}">Reprogramar +24 h</button><button class="mini-action danger" data-appt-cancel="${escapeHtml(a.appointment_id)}">Cancelar</button></div>` : ''}
    </article>`).join('') || 'Todavía no hay citas programadas.';
  document.querySelectorAll('[data-appt-cancel]').forEach(btn => btn.addEventListener('click', async () => {
    if (!confirm('¿Cancelar esta cita? Se emitirá SIU^S14.')) return;
    try { await api(`/api/appointments/${encodeURIComponent(btn.dataset.apptCancel)}/cancel`, {method:'POST',body:'{}'}); toast('Cita cancelada · SIU^S14 emitido.'); await refresh(); }
    catch(e) { toast(e.message,'error'); }
  }));
  document.querySelectorAll('[data-appt-move]').forEach(btn => btn.addEventListener('click', async () => {
    const appointment = appointments.find(a => a.appointment_id === btn.dataset.apptMove);
    if (!appointment) return;
    const start = new Date(new Date(appointment.start).getTime() + 24*60*60*1000);
    const end = new Date(new Date(appointment.end).getTime() + 24*60*60*1000);
    try { await api(`/api/appointments/${encodeURIComponent(appointment.appointment_id)}`, {method:'PATCH',body:JSON.stringify({start:start.toISOString(),end:end.toISOString()})}); toast('Cita reprogramada · SIU^S13 emitido.'); await refresh(); }
    catch(e) { toast(e.message,'error'); }
  }));
}

async function createAppointment(event) {
  event.preventDefault();
  const startValue = $('appt-start').value;
  const endValue = $('appt-end').value;
  if (!startValue || !endValue) { toast('Indica inicio y fin de la cita.','error'); return; }
  const payload = {
    patient_id: $('appt-patient').value.trim(),
    practitioner_id: $('appt-practitioner').value,
    location_id: $('appt-location').value,
    start: new Date(startValue).toISOString(),
    end: new Date(endValue).toISOString(),
    reason: $('appt-reason').value.trim(),
  };
  try {
    const result = await api('/api/appointments', {method:'POST',body:JSON.stringify(payload)});
    toast(`Cita ${result.appointment.appointment_id} creada · SIU^S12 emitido.`);
    await refresh();
  } catch(e) { toast(`No se pudo programar: ${e.message}`,'error'); }
}

function setDefaultAppointmentDates() {
  const toLocal = date => {
    const local = new Date(date.getTime() - date.getTimezoneOffset()*60000);
    return local.toISOString().slice(0,16);
  };
  const start = new Date(Date.now() + 60*60*1000);
  start.setMinutes(Math.ceil(start.getMinutes()/15)*15,0,0);
  const end = new Date(start.getTime() + 30*60*1000);
  $('appt-start').value = toLocal(start);
  $('appt-end').value = toLocal(end);
}

function renderMapping(mapping, messages) {
  const profiles = mapping.profiles || [];
  const active = mapping.active_profile || 'h24_default';
  const profileSelect = $('mapping-profile-select');
  if (profileSelect) {
    const currentValue = profileSelect.value;
    profileSelect.innerHTML = profiles.map(p => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)} · v${escapeHtml(p.version)}</option>`).join('');
    profileSelect.value = profiles.some(p => p.id === currentValue) ? currentValue : active;
  }
  const profile = profiles.find(p => p.id === active) || profiles[0];
  if (profile) {
    $('mapping-rule-count').textContent = (profile.rules || []).length;
    $('mapping-profile-description').textContent = `${profile.description || ''} · Perfil activo: ${profile.name}`;
    $('mapping-rules').innerHTML = (profile.rules || []).map(rule => `<tr><td><span class="mapping-resource">${escapeHtml(rule.resourceType)}</span></td><td><code>${escapeHtml(rule.target)}</code></td><td><code>${escapeHtml(rule.source)}${rule.fallback ? ` <small>fallback ${escapeHtml(rule.fallback)}</small>` : ''}</code></td><td>${escapeHtml(rule.transform || 'identity')}</td><td>${escapeHtml(rule.description || '')}</td></tr>`).join('');
  } else {
    $('mapping-rule-count').textContent = '0';
    $('mapping-profile-description').textContent = 'No hay perfiles de mapping disponibles.';
    $('mapping-rules').innerHTML = '';
  }
  const messageOptions = messages.map(m => `<option value="${escapeHtml(m.id)}">${escapeHtml(m.message_type)} · ${escapeHtml(m.control_id)}</option>`).join('');
  const previousTrace=$('mapping-message-select').value;
  $('mapping-message-select').innerHTML = messageOptions || '<option value="">No hay mensajes HL7</option>';
  if(messages.some(m=>m.id===previousTrace))$('mapping-message-select').value=previousTrace;
  else $('mapping-trace').textContent='Selecciona un mensaje y pulsa Analizar mensaje.';
  const diffLeft = $('diff-left'), diffRight = $('diff-right');
  const options = messages.map(m => `<option value="${escapeHtml(m.id)}">${escapeHtml(m.message_type)} · ${escapeHtml(m.control_id)}</option>`).join('');
  const previousLeft = diffLeft.value, previousRight = diffRight.value;
  if(!messages.some(m=>m.id===previousLeft)||!messages.some(m=>m.id===previousRight)){
    $('diff-results').replaceChildren();
    $('diff-summary').textContent=messages.length<2?'Necesitas dos mensajes. Inicia una simulación y espera a que se registre la petición de analítica.':'Selecciona dos mensajes para identificar diferencias.';
  }
  $('compare-btn').disabled=messages.length<2;
  $('trace-mapping-btn').disabled=!messages.length;
  diffLeft.innerHTML = options; diffRight.innerHTML = options;
  if (messages.length) {
    diffLeft.value = messages.some(m=>m.id===previousLeft) ? previousLeft : messages[0].id;
    diffRight.value = messages.some(m=>m.id===previousRight) ? previousRight : messages[messages.length-1].id;
  }
}

async function applyMappingProfile() {
  const profileId = $('mapping-profile-select').value;
  if (!profileId) return;
  try {
    await api('/api/interop/mapping', {method:'POST', body:JSON.stringify({profile_id:profileId})});
    $('mapping-trace').textContent='Perfil actualizado. Vuelve a analizar el mensaje.';
    toast('Perfil aplicado. Afectará a las próximas transformaciones HL7 → FHIR.');
    await refresh();
  } catch (e) { toast(`No se pudo aplicar el perfil: ${e.message}`, 'error'); }
}

async function traceSelectedMapping() {
  const messageId = $('mapping-message-select').value;
  if (!messageId) { toast('Primero genera un mensaje HL7.'); return; }
  try {
    const trace = await api(`/api/interop/mapping/trace/${encodeURIComponent(messageId)}`);
    if($('mapping-message-select').value!==messageId)return;
    $('mapping-trace').innerHTML = `<div class="mapping-trace-meta">${escapeHtml(trace.message_type)} · ${escapeHtml(trace.control_id)} · Perfil ${escapeHtml(trace.profile_id)}</div>
      <table class="mapping-table"><thead><tr><th>Recurso</th><th>Destino</th><th>Origen usado</th><th>Valor original</th><th>Transformado</th><th>Estado</th></tr></thead><tbody>${trace.rules.map(rule=>`<tr><td>${escapeHtml(rule.resourceType)}</td><td><code>${escapeHtml(rule.target)}</code></td><td><code>${escapeHtml(rule.used_source || rule.source)}</code></td><td>${escapeHtml(rule.raw_value || '∅')}</td><td>${escapeHtml(rule.transformed_value ?? '∅')}</td><td><span class="status-pill ${rule.applied?'success':'neutral'}">${rule.applied?'APLICADO':'SIN DATO'}</span></td></tr>`).join('')}</tbody></table>`;
  } catch (e) { toast(`No se pudo generar la traza: ${e.message}`, 'error'); }
}

async function compareSelectedMessages() {
  const left = $('diff-left').value, right = $('diff-right').value;
  if (!left || !right || left===right) { toast('Selecciona dos mensajes HL7 diferentes.'); return; }
  try {
    const diff = await api(`/api/hl7/diff/${encodeURIComponent(left)}/${encodeURIComponent(right)}`);
    if($('diff-left').value!==left||$('diff-right').value!==right)return;
    const summary = diff.summary || {};
    $('diff-summary').innerHTML = `<span class="diff-count modified">${summary.modified || 0} modificados</span><span class="diff-count added">${summary.added || 0} añadidos</span><span class="diff-count removed">${summary.removed || 0} eliminados</span><strong>${diff.total_changes || 0} diferencias</strong>`;
    $('diff-results').innerHTML = diff.changes.length ? `<table class="mapping-table"><thead><tr><th>Estado</th><th>Segmento</th><th>Campo</th><th>Anterior</th><th>Nuevo</th></tr></thead><tbody>${diff.changes.map(change=>`<tr><td><span class="diff-tag ${change.status}">${escapeHtml(({modified:'Modificado',added:'Añadido',removed:'Eliminado'})[change.status]||change.status)}</span></td><td><code>${escapeHtml(change.segment)}</code></td><td>${escapeHtml(change.field_name || 'Segmento')}</td><td>${escapeHtml(change.before ?? '∅')}</td><td>${escapeHtml(change.after ?? '∅')}</td></tr>`).join('')}</tbody></table>` : '<div class="empty-state">No se han encontrado diferencias.</div>';
  } catch (e) { toast(`No se pudo comparar: ${e.message}`, 'error'); }
}

async function exportFhirBundle() {
  try {
    const bundle = await api('/api/fhir/bundle?bundle_type=collection');
    const blob = new Blob([JSON.stringify(bundle, null, 2)], {type:'application/fhir+json'});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a'); link.href = url; link.download = `hospital247-fhir-bundle-${new Date().toISOString().replace(/[:.]/g,'-')}.json`;
    document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(url);
    toast(`Bundle FHIR exportado · ${bundle.total} recursos.`);
  } catch (e) { toast(`No se pudo exportar el Bundle: ${e.message}`, 'error'); }
}

function renderApprovals(approvals) {
  const pending = approvals.filter(a=>a.status==='pending');
  $('pending-count').textContent = pending.length;
  $('approval-dot').classList.toggle('visible', pending.length>0);
  $('approval-list').classList.toggle('empty-state', !approvals.length);
  $('approval-list').innerHTML = approvals.map(a => `
    <div class="approval-card"><div class="approval-top"><span class="status-pill ${a.status==='pending'?'warning':a.status==='approved'?'success':'error'}">${escapeHtml(({approved:'Autorizado',pending:'Pendiente',rejected:'Rechazado'})[a.status]||a.status)}</span><small>${dateTime(a.timestamp)}</small></div>
    <h3>${escapeHtml(a.title)}</h3><p>${escapeHtml(a.description)}</p><div class="approval-by">SOLICITADO POR · ${escapeHtml(a.requested_by)}</div>
    ${a.status==='pending'?`<div class="approval-actions"><button class="btn btn-approve" data-approve="${escapeHtml(a.id)}">✓ Autorizar</button><button class="btn btn-reject" data-reject="${escapeHtml(a.id)}">✕ Rechazar</button></div>`:`<div class="approval-by">DECISIÓN · ${escapeHtml(({approve:'Autorizado',reject:'Rechazado'})[a.decision]||a.status)} ${a.comment ? '· '+escapeHtml(a.comment):''}</div>`}</div>`).join('') || 'No hay decisiones pendientes.';
  document.querySelectorAll('[data-approve]').forEach(btn=>btn.addEventListener('click',()=>submitApproval(btn.dataset.approve,'approve')));
  document.querySelectorAll('[data-reject]').forEach(btn=>btn.addEventListener('click',()=>submitApproval(btn.dataset.reject,'reject')));
}
async function submitApproval(id, decision) {
  const response = decision==='approve' ? 'Autorizado por dirección.' : prompt('Motivo de rechazo (opcional):');
  if(response===null)return;
  const comment=response||'Requiere revisión adicional.';
  try { await api(`/api/approvals/${id}`,{method:'POST',body:JSON.stringify({decision,comment})}); toast(decision==='approve'?'Autorización concedida.':'Solicitud rechazada.'); await refresh(); }
  catch(e){toast(`No se pudo registrar la decisión: ${e.message}`,'error');}
}
function renderMail(mail) {
  $('mail-list').classList.toggle('empty-state', !mail.length);
  $('mail-list').innerHTML = mail.map(m=>`<div class="mail-card ${m.read?'':'unread'}"><strong>${escapeHtml(m.subject)}</strong><small>${escapeHtml(m.sender)} → ${escapeHtml(m.recipient)} · ${dateTime(m.timestamp)}</small><p>${escapeHtml(m.body)}</p></div>`).join('') || 'No tienes mensajes.';
}

// 2.5D architectural hospital scene: movement and task states are driven by backend snapshots.
const SVG_NS = 'http://www.w3.org/2000/svg';
const hospitalScene = $('hospital-scene');
const sceneStaticLayer = $('hospital-static-layer');
const sceneRouteLayer = $('hospital-route-layer');
const sceneIsoStaticLayer = $('hospital-iso-static-layer');
const sceneIsoRouteLayer = $('hospital-iso-route-layer');
const sceneTrailLayer = $('hospital-trail-layer');
const sceneCommunicationLayer = $('hospital-communication-layer');
const sceneFocusLayer = $('hospital-focus-layer');
const sceneMinimap = $('scene-minimap');
const sceneMinimapWindow = $('scene-minimap-window');
const sceneEventStrip = $('scene-event-strip');
const scenePatientLayer = $('hospital-patient-layer');
const sceneArtifactLayer = $('hospital-artifact-layer');
const sceneAgentLayer = $('hospital-agent-layer');
const scenePanel = document.querySelector('.hospital-scene-panel');
const sceneHudLeft = $('scene-hud-left');
const sceneHudRight = $('scene-hud-right');
const sceneInspector = $('scene-inspector');
const sceneViewBox = {x:0,y:0,width:1600,height:940};
if (hospitalScene) {
  hospitalScene.addEventListener('click', event => {
    if (state.sceneSuppressClick) { state.sceneSuppressClick = false; return; }
    const target = event.target.closest('.scene-room, .scene-agent, .scene-patient, .scene-bed');
    if (target) activateSceneElement(target);
  });
  hospitalScene.addEventListener('keydown', event => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    const target = event.target.closest('.scene-room, .scene-agent, .scene-patient, .scene-bed');
    if (target) { event.preventDefault(); activateSceneElement(target); }
  });
  hospitalScene.addEventListener('pointerdown', startScenePan);
  window.addEventListener('pointermove', moveScenePan);
  window.addEventListener('pointerup', endScenePan);
  window.addEventListener('pointercancel', endScenePan);
  hospitalScene.addEventListener('wheel', zoomSceneAtPointer, {passive:false});
  hospitalScene.addEventListener('dblclick', event => {
    const point = sceneSvgPoint(event.clientX,event.clientY);
    if (point) zoomSceneAround(point, 1.28);
  });
}
$('scene-team-cards')?.addEventListener('click',event=>{
  const card=event.target.closest('[data-agent-card]');
  if (!card) return;
  const agentId=card.dataset.agentCard;
  const agent=(state.snapshot?.agents||[]).find(item=>item.id===agentId);
  if (!agent) return;
  if (agentId!=='auditor') {
    state.selectedAgent=agentId;
    renderAgents(state.snapshot?.agents||[]);
    renderHospitalSpotlight(state.snapshot||{});
    renderHospitalHandoffs(state.snapshot||{});
  }
  state.sceneInspector={type:'agent',id:agentId};
  renderHospitalScene(state.snapshot||{});
  centerSceneSelection();
});
$('scene-patient-cards')?.addEventListener('click',event=>{
  const card=event.target.closest('[data-patient-card]');
  if (!card) return;
  const journeyId=card.dataset.patientCard;
  const journey=currentPatientJourneys(state.snapshot||{}).find(item=>item.journey_id===journeyId);
  if (!journey) return;
  state.sceneInspector={type:'patient',id:journeyId};
  renderHospitalScene(state.snapshot||{});
  centerSceneSelection();
});
sceneMinimap?.addEventListener('click', event => {
  const svg = sceneMinimap.querySelector('svg');
  if (!event.target.closest('svg')) return;
  const rect = svg?.getBoundingClientRect();
  if (!rect) return;
  const x = (event.clientX - rect.left) / Math.max(1,rect.width) * sceneViewBox.width;
  const y = (event.clientY - rect.top) / Math.max(1,rect.height) * sceneViewBox.height;
  const current = state.sceneViewBox || sceneViewBox;
  setSceneViewBox(x-current.width/2,y-current.height/2,current.width,current.height);
  state.sceneAutoFollow = false; updateSceneFollowButton();
});
document.querySelectorAll('[data-scene-filter]').forEach(button => {
  button.addEventListener('click', () => setSceneFilter(button.dataset.sceneFilter, !state.sceneFilters[button.dataset.sceneFilter]));
});
$('scene-inspector-close')?.addEventListener('click', closeSceneInspector);
$('scene-presentation-toggle')?.addEventListener('click',()=>toggleScenePresentation());
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&state.scenePresentation)toggleScenePresentation(false);});
setSceneMotionPaused(state.sceneMotionPaused);

function sceneZoneGlyph(zone) {
  return ({admisiones:'↪',urgencias:'✚',consultas:'✚',laboratorio:'⚗',farmacia:'✚',hospitalizacion:'⌂',enfermeria:'✚',interoperabilidad:'⇄',calidad:'✓',reuniones:'◎',direccion:'▤'})[zone] || '•';
}
function sceneRoom(zone, x, y, w, h, title, subtitle, accent) {
  const topRoom = y < 400;
  const doorX = x + w * .52;
  const doorY = topRoom ? y + h : y;
  const windowY = topRoom ? y + 7 : y + h - 15;
  const wallTopPath = topRoom ? `M${x+8} ${y+9}H${x+w-8}` : `M${x+8} ${y+9}H${doorX-34} M${doorX+34} ${y+9}H${x+w-8}`;
  const wallBottomPath = topRoom ? `M${x+8} ${y+h-9}H${doorX-34} M${doorX+34} ${y+h-9}H${x+w-8}` : `M${x+8} ${y+h-9}H${x+w-8}`;
  return `<g class="scene-room" data-zone="${zone}" role="button" tabindex="0" aria-label="Inspeccionar área ${title}" style="--room-accent:${accent}">
    <rect class="scene-room-shadow" x="${x+7}" y="${y+9}" width="${w}" height="${h}" rx="12"/>
    <rect class="scene-room-shell" x="${x}" y="${y}" width="${w}" height="${h}" rx="10"/>
    <rect class="scene-room-floor" x="${x+8}" y="${y+8}" width="${w-16}" height="${h-16}" rx="5"/>
    <path class="scene-room-wall-top" d="${wallTopPath} M${x+8} ${y+9}v${h-18}M${x+w-8} ${y+9}v${h-18}"/>
    <path class="scene-room-wall-bottom" d="${wallBottomPath}"/>
    <rect class="scene-room-head" x="${x+8}" y="${y+8}" width="${w-16}" height="51" rx="6" fill="${accent}"/>
    <rect class="scene-room-head-cap" x="${x+8}" y="${y+51}" width="${w-16}" height="8"/>
    <g class="scene-room-sign-icon" transform="translate(${x+22} ${y+20})"><circle r="13"/><text x="0" y="5" text-anchor="middle">${sceneZoneGlyph(zone)}</text></g>
    <text class="scene-room-title" x="${x+43}" y="${y+30}">${title}</text>
    <text class="scene-room-subtitle" x="${x+43}" y="${y+47}">${subtitle}</text>
    <g class="scene-room-pill-group" transform="translate(${x+w-92} ${y+18})">
      <rect class="scene-room-pill" width="72" height="23" rx="11.5"/>
      <circle class="scene-room-status-light" cx="10" cy="11.5" r="3"/>
      <text class="scene-room-pill-text" x="45" y="15" text-anchor="middle">ESPERA</text>
    </g>
    <rect class="scene-room-load-track" x="${x+17}" y="${y+h-25}" width="92" height="5" rx="2.5"/>
    <rect class="scene-room-load-fill" x="${x+17}" y="${y+h-25}" width="0" height="5" rx="2.5"/>
    <text class="scene-room-metric" x="${x+w-17}" y="${y+h-17}" text-anchor="end">0 agentes · 0 pacientes</text>
    <g class="scene-window" transform="translate(${x+Math.min(w-76, 80)} ${windowY})"><rect width="66" height="7" rx="2"/><path d="M22 0v7m22-7v7"/></g>
    <g class="scene-door" data-zone="${zone}" transform="translate(${doorX} ${doorY})">
      <rect class="scene-door-frame" x="-34" y="-5" width="68" height="10" rx="3"/>
      <rect class="scene-door-panel scene-door-panel-left" x="-31" y="-3" width="29" height="6" rx="1"/>
      <rect class="scene-door-panel scene-door-panel-right" x="2" y="-3" width="29" height="6" rx="1"/>
      <path class="scene-door-threshold" d="M-36 8H36"/>
    </g>
  </g>`;
}
function zoneDisplayName(zone) {
  return {
    admisiones:'Admisiones', urgencias:'Urgencias', consultas:'Consultas', laboratorio:'Laboratorio', farmacia:'Farmacia',
    hospitalizacion:'Hospitalización', enfermeria:'Enfermería', interoperabilidad:'Interoperabilidad', calidad:'Calidad',
    reuniones:'Sala de reuniones', direccion:'Dirección', salida:'Salida', entrada:'Entrada'
  }[zone] || prettifyLocation(zone || 'hospital');
}
function sceneRoleGlyph(agentId) {
  return ({admissions:'◫', doctor:'✚', nurse:'✚', lab:'⚗', pharmacy:'⚕', interop:'⇄', it:'⌘', auditor:'✓', supervisor:'★'})[agentId] || '•';
}
function sceneStatusLabel(agent) {
  return ({working:'EN TAREA', communicating:'COORDINANDO', waiting:'EN ESPERA', idle:'DISPONIBLE'})[agent.status] || 'ACTIVO';
}
function sceneDesk(x,y,w=92,h=26) {
  return `<g class="scene-furniture scene-desk"><rect class="furniture-shadow" x="${x+3}" y="${y+4}" width="${w}" height="${h}" rx="6"/><rect class="desk-top" x="${x}" y="${y}" width="${w}" height="${h}" rx="6"/><rect class="desk-screen" x="${x+10}" y="${y+5}" width="27" height="14" rx="2"/><rect class="desk-screen-glow" x="${x+13}" y="${y+8}" width="21" height="8" rx="1"/><rect class="desk-keyboard" x="${x+43}" y="${y+8}" width="23" height="6" rx="2"/><rect class="desk-paper" x="${x+w-18}" y="${y+6}" width="10" height="13" rx="1"/><path class="desk-leg" d="M${x+12} ${y+h}v12m${w-24} 0v-${12}"/></g>`;
}
function sceneChair(x,y,angle=0) {
  return `<g class="scene-furniture scene-chair" transform="translate(${x} ${y}) rotate(${angle})"><rect x="-11" y="-10" width="22" height="20" rx="5"/><rect x="-10" y="-14" width="20" height="7" rx="3"/><path d="M-7 9v5m14-5v5"/></g>`;
}
function sceneExamBed(x,y,label='BOX') {
  return `<g class="scene-furniture scene-exam-bed" transform="translate(${x} ${y})"><rect class="bed-shadow" x="3" y="5" width="112" height="54" rx="7"/><rect class="bed-frame" width="112" height="51" rx="7"/><rect class="bed-mattress" x="6" y="6" width="100" height="39" rx="5"/><rect class="bed-pillow" x="10" y="11" width="23" height="28" rx="4"/><path class="bed-sheet" d="M38 10h61v30H38z"/><path class="bed-rail" d="M4 4v44m104-44v44"/><circle class="bed-wheel" cx="13" cy="54" r="3"/><circle class="bed-wheel" cx="99" cy="54" r="3"/><text class="scene-room-caption" x="56" y="72" text-anchor="middle">${label}</text></g>`;
}
function sceneBed(x,y,label,slot) {
  const scale = .78;
  const tx = (1-scale)*x, ty = (1-scale)*y;
  return `<g class="scene-bed scene-furniture is-available" data-bed-slot="${slot}" role="button" tabindex="0" aria-label="Inspeccionar cama ${slot}" transform="translate(${tx.toFixed(1)} ${ty.toFixed(1)}) scale(${scale})">
    <rect class="bed-shadow" x="${x+4}" y="${y+6}" width="116" height="55" rx="8"/>
    <rect class="bed-frame" x="${x}" y="${y}" width="116" height="53" rx="8"/>
    <rect class="bed-mattress" x="${x+6}" y="${y+6}" width="104" height="40" rx="5"/>
    <rect class="bed-pillow" x="${x+10}" y="${y+11}" width="25" height="30" rx="4"/>
    <rect class="bed-sheet" x="${x+40}" y="${y+10}" width="63" height="32" rx="4"/>
    <path class="bed-rail" d="M${x+3} ${y+5}v43m110-43v43"/><path class="bed-foot" d="M${x+15} ${y+53}v8m86-8v8"/>
    <g class="bed-monitor" transform="translate(${x+119} ${y+2})"><rect width="30" height="24" rx="4"/><rect class="bed-monitor-screen" x="4" y="4" width="22" height="15" rx="2"/><path class="bed-ecg" d="M6 12h4l3-4 3 8 3-4h5"/></g>
    <g class="bed-iv" transform="translate(${x+151} ${y+6})"><path d="M0 0v50m-6 0h12m-6-44h11"/><path class="iv-bag" d="M5 5h12v17H5z"/></g>
    <text class="scene-bed-label" x="${x+58}" y="${y+75}" text-anchor="middle">${label}</text>
    <g class="scene-bed-status"><rect x="${x+19}" y="${y+81}" width="78" height="18" rx="9"/><text x="${x+58}" y="${y+93}" text-anchor="middle">DISPONIBLE</text></g>
    <text class="scene-bed-patient" x="${x+58}" y="${y+108}" text-anchor="middle"></text>
  </g>`;
}
function scenePlant(x,y) {
  return `<g class="scene-furniture scene-plant" transform="translate(${x} ${y})"><path d="M0 0q-20-20-9-27q12 2 9 27q1-27 17-28q8 11-17 28q17-15 26-5q-1 13-26 5Z"/><path d="M-12 0h26l-4 18h-18z"/></g>`;
}
function sceneTrolley(x,y,label='CARRO') {
  return `<g class="scene-furniture scene-trolley" transform="translate(${x} ${y})"><rect x="0" y="0" width="45" height="36" rx="5"/><path d="M7 8h31M7 17h31M8 36v7m29-7v7"/><circle cx="9" cy="45" r="3"/><circle cx="36" cy="45" r="3"/><text x="22" y="29" text-anchor="middle">${label}</text></g>`;
}
function projectIsoPoint(point) {
  const x = Number(point?.x || 0), y = Number(point?.y || 0);
  return {x:800 + .49*(x-y-330), y:470 + .32*(x+y-1270)};
}
function isoPointList(points) {
  return points.map(point => {
    const p = projectIsoPoint(point);
    return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
  }).join(' ');
}
function isoRoomBase(room) {
  const {zone,x,y,w,h,title,accent} = room;
  const p0=projectIsoPoint({x,y}), p1=projectIsoPoint({x:x+w,y}), p2=projectIsoPoint({x:x+w,y:y+h}), p3=projectIsoPoint({x,y:y+h});
  const lift=32;
  const up=p=>({x:p.x,y:p.y-lift});
  const p0u=up(p0),p1u=up(p1),p2u=up(p2),p3u=up(p3);
  const doorMid={x:(p2.x+p3.x)/2,y:(p2.y+p3.y)/2};
  return `<g class="scene-room scene-room-base iso-room-base" data-zone="${zone}" role="button" tabindex="0" aria-label="Inspeccionar área ${title}">
    <polygon class="iso-room-wall iso-room-wall-back" points="${p0.x},${p0.y} ${p1.x},${p1.y} ${p1u.x},${p1u.y} ${p0u.x},${p0u.y}" style="--room-accent:${accent}"/>
    <polygon class="iso-room-wall iso-room-wall-left" points="${p0.x},${p0.y} ${p3.x},${p3.y} ${p3u.x},${p3u.y} ${p0u.x},${p0u.y}" style="--room-accent:${accent}"/>
    <polygon class="iso-room-wall iso-room-wall-right" points="${p1.x},${p1.y} ${p2.x},${p2.y} ${p2u.x},${p2u.y} ${p1u.x},${p1u.y}" style="--room-accent:${accent}"/>
    <polygon class="scene-room-shell iso-room-shell" points="${p0.x},${p0.y} ${p1.x},${p1.y} ${p2.x},${p2.y} ${p3.x},${p3.y}" style="--room-accent:${accent}"/>
    <polygon class="scene-room-floor iso-room-floor" points="${p0.x+5},${p0.y+2} ${p1.x-5},${p1.y+2} ${p2.x-5},${p2.y-2} ${p3.x+5},${p3.y-2}"/>
    <path class="iso-room-floor-glint" d="M${p0.x+8} ${p0.y+4}L${p1.x-8} ${p1.y+4}"/>
    <path class="iso-room-front-edge" d="M${p3.x} ${p3.y}L${p2.x} ${p2.y}"/>
    <g class="scene-door iso-room-door" data-zone="${zone}" transform="translate(${doorMid.x.toFixed(1)} ${doorMid.y.toFixed(1)})"><path class="iso-door-light" d="M-17 0H17"/><rect class="scene-door-frame" x="-14" y="-5" width="28" height="10" rx="3"/><rect class="scene-door-panel scene-door-panel-left" x="-12" y="-3" width="10" height="6" rx="1"/><rect class="scene-door-panel scene-door-panel-right" x="2" y="-3" width="10" height="6" rx="1"/></g>
    <path class="iso-room-window" d="M${(p0.x+p1.x)/2-18} ${(p0.y+p1.y)/2-8}l34 22"/>
  </g>`;
}
function isoRoomLabel(room) {
  const {zone,x,y,w,h,title,subtitle} = room;
  const labelPositions={
    admisiones:{x:650,y:160},urgencias:{x:790,y:260},consultas:{x:940,y:355},laboratorio:{x:1090,y:450},farmacia:{x:1240,y:550},
    hospitalizacion:{x:390,y:300},enfermeria:{x:710,y:485},interoperabilidad:{x:880,y:560},calidad:{x:1040,y:650},reuniones:{x:790,y:625},direccion:{x:950,y:720}
  };
  const center=labelPositions[zone] || projectIsoPoint({x:x+w/2,y:y+h*.2});
  const width=Math.max(102,Math.min(150,title.length*6.6+26));
  const titleSize=title.length>15?9.5:10.8;
  return `<g class="scene-room scene-room-label iso-room-label" data-zone="${zone}" role="button" tabindex="0" aria-label="Inspeccionar ${title}" transform="translate(${center.x.toFixed(1)} ${(center.y-7).toFixed(1)})">
    <rect class="iso-room-label-shadow" x="${-width/2+3}" y="-17" width="${width}" height="43" rx="10"/>
    <rect class="iso-room-label-card" x="${-width/2}" y="-20" width="${width}" height="43" rx="10"/>
    <rect class="iso-room-label-accent" x="${-width/2}" y="-20" width="5" height="43" rx="2.5" style="fill:${room.accent}"/>
    <text class="scene-room-title iso-room-title" x="0" y="-3" text-anchor="middle" style="font-size:${titleSize}px">${title}</text>
    <text class="scene-room-subtitle iso-room-subtitle" x="0" y="10" text-anchor="middle">${subtitle}</text>
    <g class="scene-room-pill-group iso-room-pill" transform="translate(${width/2-41} 27)"><rect class="scene-room-pill" x="-34" y="-8" width="68" height="17" rx="8.5"/><circle class="scene-room-status-light" cx="-24" cy=".5" r="3"/><text class="scene-room-pill-text" x="4" y="4" text-anchor="middle">ESPERA</text></g>
    <rect class="scene-room-load-track" x="-29" y="34" width="58" height="3" rx="1.5"/>
    <rect class="scene-room-load-fill" data-max-width="58" x="-29" y="34" width="0" height="3" rx="1.5"/>
    <text class="scene-room-metric iso-room-metric" x="0" y="49" text-anchor="middle">0 agentes · 0 pacientes</text>
  </g>`;
}
function isoBedMarkup(cx,cy,label,slot) {
  return `<g class="scene-bed scene-furniture is-available iso-bed" data-bed-slot="${slot}" role="button" tabindex="0" aria-label="Inspeccionar cama ${slot}" transform="translate(${cx} ${cy})">
    <ellipse class="bed-shadow" cx="0" cy="13" rx="31" ry="13"/>
    <polygon class="bed-frame" points="-28,0 0,-16 30,0 0,17"/>
    <polygon class="bed-mattress" points="-24,-1 0,-14 25,0 0,14"/>
    <polygon class="bed-sheet" points="-2,-12 20,0 0,11 -21,-1"/>
    <polygon class="bed-pillow" points="-22,-1 -10,-8 -1,-3 -13,4"/>
    <path class="bed-rail" d="M-28 0L-28 5L0 21L30 4L30 0M-24 -1L0 -16L25 -1"/>
    <g class="bed-monitor" transform="translate(24 -17)"><rect width="20" height="16" rx="3"/><rect class="bed-monitor-screen" x="3" y="3" width="14" height="10" rx="1"/><path class="bed-ecg" d="M4 8h3l2-3 2 6 2-3h2"/></g>
    <text class="scene-bed-label" x="0" y="31" text-anchor="middle">${label}</text>
    <g class="scene-bed-status"><rect x="-25" y="35" width="50" height="13" rx="6.5"/><text x="0" y="44" text-anchor="middle">DISPONIBLE</text></g>
    <text class="scene-bed-patient" x="0" y="58" text-anchor="middle"></text>
  </g>`;
}
function isoEquipmentMarkup(type,cx,cy,zone,label='') {
  const commonStart=`<g class="scene-furniture iso-equipment iso-equipment-${type}" data-zone="${zone}" transform="translate(${cx} ${cy})"><ellipse class="iso-equipment-shadow" cx="0" cy="14" rx="34" ry="10"/>`;
  const commonEnd=`<text class="iso-equipment-label" x="0" y="39" text-anchor="middle">${label}</text></g>`;
  const shapes={
    counter:`<polygon class="iso-equipment-side" points="-31,0 0,16 0,28 -31,12"/><polygon class="iso-equipment-side iso-equipment-side-dark" points="0,16 31,0 31,12 0,28"/><polygon class="iso-equipment-top" points="-31,0 0,-17 31,0 0,17"/><rect class="iso-equipment-screen" x="-10" y="-10" width="20" height="10" rx="2" transform="skewY(-28)"/>`,
    exam:`<polygon class="iso-equipment-side" points="-29,0 0,15 0,23 -29,8"/><polygon class="iso-equipment-side iso-equipment-side-dark" points="0,15 29,0 29,8 0,23"/><polygon class="iso-equipment-top" points="-29,0 0,-16 29,0 0,16"/><polygon class="iso-equipment-sheet" points="-19,0 0,-11 20,0 0,11"/><polygon class="iso-equipment-pillow" points="-23,-2 -12,-8 -3,-3 -14,4"/>`,
    bench:`<polygon class="iso-equipment-side" points="-39,0 0,20 0,30 -39,10"/><polygon class="iso-equipment-side iso-equipment-side-dark" points="0,20 39,0 39,10 0,30"/><polygon class="iso-equipment-top" points="-39,0 0,-21 39,0 0,21"/><rect class="iso-equipment-screen" x="-20" y="-8" width="18" height="12" rx="2" transform="skewY(-28)"/><circle class="iso-machine-core" cx="15" cy="-1" r="9"/><path class="iso-machine-spoke" d="M15 -10v18m-9-9h18"/>`,
    shelf:`<polygon class="iso-equipment-side" points="-35,0 0,18 0,34 -35,16"/><polygon class="iso-equipment-side iso-equipment-side-dark" points="0,18 35,0 35,16 0,34"/><polygon class="iso-equipment-top" points="-35,0 0,-18 35,0 0,18"/><path class="iso-shelf-lines" d="M-23 0L0 12L23 0M-23 8L0 20L23 8"/>`,
    station:`<polygon class="iso-equipment-side" points="-36,0 0,19 0,31 -36,12"/><polygon class="iso-equipment-side iso-equipment-side-dark" points="0,19 36,0 36,12 0,31"/><polygon class="iso-equipment-top" points="-36,0 0,-19 36,0 0,19"/><rect class="iso-equipment-screen" x="-17" y="-15" width="17" height="12" rx="2" transform="skewY(-28)"/><rect class="iso-equipment-screen" x="5" y="-4" width="17" height="12" rx="2" transform="skewY(-28)"/>`,
    rack:`<polygon class="iso-equipment-side" points="-22,0 0,12 0,44 -22,32"/><polygon class="iso-equipment-side iso-equipment-side-dark" points="0,12 22,0 22,32 0,44"/><polygon class="iso-equipment-top" points="-22,0 0,-12 22,0 0,12"/><g class="iso-rack-front"><path d="M-16 7L-3 14M-16 17L-3 24M-16 27L-3 34"/><circle cx="-7" cy="14" r="2"/><circle cx="-7" cy="24" r="2"/><circle cx="-7" cy="34" r="2"/></g>`,
    table:`<polygon class="iso-equipment-side" points="-34,0 0,18 0,26 -34,8"/><polygon class="iso-equipment-side iso-equipment-side-dark" points="0,18 34,0 34,8 0,26"/><polygon class="iso-equipment-top" points="-34,0 0,-18 34,0 0,18"/><rect class="iso-table-screen" x="-9" y="-7" width="18" height="12" rx="2" transform="skewY(-28)"/>`
  };
  return commonStart+(shapes[type]||shapes.station)+commonEnd;
}
function buildHospitalIsoScene() {
  if (!sceneIsoStaticLayer || state.sceneIsoReady) return;
  const rooms=[
    {zone:'admisiones',x:55,y:125,w:250,h:235,title:'ADMISIONES',subtitle:'Recepción · Registro',accent:'#28a99a'},
    {zone:'urgencias',x:325,y:125,w:285,h:235,title:'URGENCIAS',subtitle:'Triaje · Evaluación',accent:'#4d9bc1'},
    {zone:'consultas',x:630,y:125,w:290,h:235,title:'CONSULTAS',subtitle:'Valoración · Diagnóstico',accent:'#5b9cc0'},
    {zone:'laboratorio',x:940,y:125,w:270,h:235,title:'LABORATORIO',subtitle:'Muestras · Resultados',accent:'#3da99b'},
    {zone:'farmacia',x:1230,y:125,w:315,h:235,title:'FARMACIA',subtitle:'Validación · Dispensación',accent:'#c49a52'},
    {zone:'hospitalizacion',x:55,y:500,w:570,h:355,title:'HOSPITALIZACIÓN',subtitle:'Habitaciones · Camas',accent:'#399d82'},
    {zone:'enfermeria',x:645,y:500,w:285,h:355,title:'ENFERMERÍA',subtitle:'Cuidados · Seguimiento',accent:'#32a995'},
    {zone:'interoperabilidad',x:950,y:500,w:270,h:165,title:'INTEROPERABILIDAD',subtitle:'HL7 v2 · FHIR R4',accent:'#4198b5'},
    {zone:'calidad',x:1240,y:500,w:305,h:165,title:'CALIDAD',subtitle:'Auditoría · Control',accent:'#9a8ac3'},
    {zone:'reuniones',x:950,y:700,w:270,h:155,title:'SALA DE REUNIONES',subtitle:'Comités · Coordinación',accent:'#5598a0'},
    {zone:'direccion',x:1240,y:700,w:305,h:155,title:'DIRECCIÓN',subtitle:'Supervisión · HITL',accent:'#9383b9'}
  ];
  const ground=[{x:25,y:20},{x:1575,y:20},{x:1575,y:910},{x:25,y:910}];
  const groundPoints=isoPointList(ground);
  const corridor=isoPointList([{x:55,y:385},{x:1545,y:385},{x:1545,y:475},{x:55,y:475}]);
  const sorted=[...rooms].sort((a,b)=>(a.x+a.y)-(b.x+b.y));
  const equipment=[
    isoEquipmentMarkup('counter',projectIsoPoint({x:180,y:290}).x,projectIsoPoint({x:180,y:290}).y,'admisiones','RECEPCIÓN'),
    isoEquipmentMarkup('exam',projectIsoPoint({x:455,y:275}).x,projectIsoPoint({x:455,y:275}).y,'urgencias','BOXES'),
    isoEquipmentMarkup('exam',projectIsoPoint({x:780,y:275}).x,projectIsoPoint({x:780,y:275}).y,'consultas','CONSULTA'),
    isoEquipmentMarkup('bench',projectIsoPoint({x:1075,y:275}).x,projectIsoPoint({x:1075,y:275}).y,'laboratorio','ANALIZADORES'),
    isoEquipmentMarkup('shelf',projectIsoPoint({x:1380,y:270}).x,projectIsoPoint({x:1380,y:270}).y,'farmacia','DISPENSACIÓN'),
    isoEquipmentMarkup('station',projectIsoPoint({x:790,y:680}).x,projectIsoPoint({x:790,y:680}).y,'enfermeria','PUESTO DE CUIDADOS'),
    isoEquipmentMarkup('rack',projectIsoPoint({x:1085,y:590}).x,projectIsoPoint({x:1085,y:590}).y,'interoperabilidad','SERVIDORES'),
    isoEquipmentMarkup('station',projectIsoPoint({x:1390,y:590}).x,projectIsoPoint({x:1390,y:590}).y,'calidad','AUDITORÍA'),
    isoEquipmentMarkup('table',projectIsoPoint({x:1085,y:780}).x,projectIsoPoint({x:1085,y:780}).y,'reuniones','COMITÉ'),
    isoEquipmentMarkup('counter',projectIsoPoint({x:1390,y:790}).x,projectIsoPoint({x:1390,y:790}).y,'direccion','DIRECCIÓN')
  ].join('');
  const bedSlots=[
    ['MED. 201','MED-201',410,360],['MED. 202','MED-202',470,395],['MED. 203','MED-203',530,430],['MED. 204','MED-204',590,465],
    ['OBS. 101','OBS-101',320,400],['OBS. 102','OBS-102',380,435],['OBS. 103','OBS-103',440,470],['OBS. 104','OBS-104',500,505]
  ];
  sceneIsoStaticLayer.innerHTML=`
    <defs>
      <linearGradient id="isoGround" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#274e5b"/><stop offset=".55" stop-color="#1a3948"/><stop offset="1" stop-color="#112c3b"/></linearGradient>
      <linearGradient id="isoGroundSide" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#163644"/><stop offset="1" stop-color="#091c29"/></linearGradient>
      <linearGradient id="isoFloor" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f3faf8"/><stop offset=".5" stop-color="#dcebe8"/><stop offset="1" stop-color="#c6dcd9"/></linearGradient>
      <pattern id="isoGrid" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M28 0H0V28" fill="none" stroke="#9ab9b6" stroke-opacity=".22" stroke-width="1"/></pattern>
      <filter id="isoBuildingShadow" x="-20%" y="-20%" width="145%" height="160%"><feDropShadow dx="0" dy="28" stdDeviation="20" flood-color="#020c14" flood-opacity=".62"/></filter>
      <filter id="isoGlow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="8" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
      <clipPath id="isoGroundClip"><polygon points="${groundPoints}"/></clipPath>
    </defs>
    <g class="iso-ground-stage">
      <polygon class="iso-ground-shadow" points="${ground.map(p=>{const q=projectIsoPoint(p);return `${q.x},${q.y+42}`}).join(' ')}"/>
      <polygon class="iso-ground-side" points="${ground.map(p=>{const q=projectIsoPoint(p);return `${q.x},${q.y+22}`}).join(' ')}"/>
      <polygon class="iso-ground-top" points="${groundPoints}" filter="url(#isoBuildingShadow)"/>
      <polygon class="iso-ground-grid" points="${groundPoints}"/>
      <g clip-path="url(#isoGroundClip)">
        <path class="iso-ground-light" d="M80 160L1520 760M50 350L1320 890"/>
        <path class="iso-corridor-shadow" d="M${projectIsoPoint({x:55,y:430}).x} ${projectIsoPoint({x:55,y:430}).y+15}L${projectIsoPoint({x:1545,y:430}).x} ${projectIsoPoint({x:1545,y:430}).y+15}"/>
        <polygon class="iso-corridor" points="${corridor}"/>
        <path class="iso-corridor-centerline" d="M${projectIsoPoint({x:90,y:430}).x} ${projectIsoPoint({x:90,y:430}).y}L${projectIsoPoint({x:1510,y:430}).x} ${projectIsoPoint({x:1510,y:430}).y}"/>
        <g class="iso-corridor-arrows">${[250,520,790,1060,1330].map(x=>{const p=projectIsoPoint({x,y:430});return `<path d="M${p.x-10} ${p.y-6}l10 6-10 6"/>`}).join('')}</g>
      </g>
    </g>
    <g class="iso-exterior-approach">
      <polygon class="iso-ambulance-pad" points="${isoPointList([{x:-140,y:330},{x:30,y:330},{x:30,y:510},{x:-140,y:510}])}"/>
      <path class="iso-ambulance-lane" d="M${projectIsoPoint({x:-105,y:425}).x} ${projectIsoPoint({x:-105,y:425}).y}L${projectIsoPoint({x:90,y:432}).x} ${projectIsoPoint({x:90,y:432}).y}"/>
      <path class="iso-ambulance-lane-mark" d="M${projectIsoPoint({x:-70,y:425}).x} ${projectIsoPoint({x:-70,y:425}).y}l12 7m20 5 12 7"/>
      <g class="iso-ambulance" transform="translate(${projectIsoPoint({x:-60,y:420}).x.toFixed(1)} ${projectIsoPoint({x:-60,y:420}).y.toFixed(1)})">
        <ellipse class="iso-ambulance-shadow" cx="0" cy="19" rx="48" ry="13"/>
        <polygon class="iso-ambulance-side" points="-42,0 0,22 0,43 -42,21"/>
        <polygon class="iso-ambulance-side-dark" points="0,22 42,0 42,21 0,43"/>
        <polygon class="iso-ambulance-roof" points="-42,0 0,-23 42,0 0,23"/>
        <polygon class="iso-ambulance-windscreen" points="18,-10 32,-2 18,6 4,-2"/>
        <path class="iso-ambulance-window" d="M-30 6l18 10m-18-2 18 10"/>
        <path class="iso-ambulance-cross" d="M-5 2v17m-8-8h16"/>
        <circle class="iso-ambulance-wheel" cx="-27" cy="24" r="6"/><circle class="iso-ambulance-wheel" cx="25" cy="24" r="6"/>
        <g class="iso-ambulance-beacon"><rect x="-9" y="-29" width="18" height="5" rx="2.5"/><circle cx="-5" cy="-27" r="3"/><circle cx="5" cy="-27" r="3"/></g>
        <text class="iso-ambulance-label" x="0" y="58" text-anchor="middle">URGENCIAS · ACCESO</text>
      </g>
    </g>
    <g class="iso-room-architecture">${sorted.map(isoRoomBase).join('')}</g>
    <g class="iso-room-equipment">${equipment}</g>
    <g class="iso-room-beds">${bedSlots.map(item=>isoBedMarkup(item[2],item[3],item[0],item[1])).join('')}</g>
    <g class="iso-room-labels">${rooms.map(isoRoomLabel).join('')}</g>
    <g class="iso-entrance-marker" transform="translate(${projectIsoPoint({x:90,y:432}).x} ${projectIsoPoint({x:90,y:432}).y})"><ellipse rx="34" ry="13"/><path d="M-28 -7v-24q28-22 56 0v24"/><text y="-39" text-anchor="middle">ACCESO PRINCIPAL</text></g>
    <g class="iso-exit-marker" transform="translate(${projectIsoPoint({x:1510,y:480}).x} ${projectIsoPoint({x:1510,y:480}).y})"><circle r="15"/><path d="M-7 0H8m-6-7 7 7-7 7"/><text y="31" text-anchor="middle">SALIDA</text></g>
    <g class="iso-building-caption"><rect x="565" y="30" width="470" height="44" rx="14"/><text x="800" y="48" text-anchor="middle">HOSPITAL 24/7 · GEMELO DIGITAL</text><text x="800" y="63" text-anchor="middle">PLANTA PRINCIPAL · VISTA ARQUITECTÓNICA 2.5D</text></g>
  `;
  const routeA=[{x:90,y:432},{x:185,y:360},{x:473,y:360},{x:781,y:360},{x:1080,y:360},{x:1394,y:360},{x:1394,y:430},{x:351,y:500},{x:351,y:700},{x:790,y:700}];
  const routeB=[{x:90,y:432},{x:473,y:360},{x:473,y:430},{x:781,y:430},{x:781,y:360},{x:1080,y:360}];
  const routeC=[{x:90,y:432},{x:185,y:360},{x:185,y:430},{x:781,y:430},{x:781,y:360},{x:1394,y:360},{x:1510,y:480}];
  const path=dots=>dots.map((point,index)=>{const p=projectIsoPoint(point);return `${index?'L':'M'}${p.x.toFixed(1)} ${p.y.toFixed(1)}`}).join(' ');
  sceneIsoRouteLayer.innerHTML=`
    <path class="iso-route iso-route-inpatient" d="${path(routeA)}"/>
    <path class="iso-route iso-route-urgent" d="${path(routeB)}"/>
    <path class="iso-route iso-route-outpatient" d="${path(routeC)}"/>
    <g class="iso-route-nodes">${[routeA[0],routeA[1],routeA[3],routeA[4],routeA[5],routeA[8],routeA[9]].map((point,index)=>{const p=projectIsoPoint(point);return `<circle cx="${p.x}" cy="${p.y}" r="${index===0?8:5}"/>`}).join('')}</g>
  `;
  state.sceneIsoReady=true;
}

function buildHospitalStaticScene() {
  if (!sceneStaticLayer || state.sceneStaticReady) return;
  sceneStaticLayer.innerHTML = `
    <defs>
      <linearGradient id="hospitalFloor" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f9fcfc"/><stop offset=".55" stop-color="#edf4f4"/><stop offset="1" stop-color="#e1ebec"/></linearGradient>
      <linearGradient id="hospitalHeader" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#102d38"/><stop offset=".55" stop-color="#1b4652"/><stop offset="1" stop-color="#245b62"/></linearGradient>
      <linearGradient id="roomHeader" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff" stop-opacity=".12"/><stop offset="1" stop-color="#0c2630" stop-opacity=".10"/></linearGradient>
      <linearGradient id="roomFloor" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#f0f5f4"/></linearGradient>
      <pattern id="floorGrid" width="30" height="30" patternUnits="userSpaceOnUse"><path d="M30 0H0V30" fill="none" stroke="#d8e4e5" stroke-width="1"/></pattern>
      <pattern id="roomTiles" width="36" height="36" patternUnits="userSpaceOnUse"><rect width="36" height="36" fill="#f5f8f7"/><path d="M36 0H0V36" fill="none" stroke="#e7eeee" stroke-width="1"/></pattern>
      <filter id="buildingShadow" x="-12%" y="-12%" width="125%" height="140%"><feDropShadow dx="0" dy="18" stdDeviation="17" flood-color="#233f48" flood-opacity=".20"/></filter>
      <filter id="roomShadow" x="-10%" y="-10%" width="125%" height="135%"><feDropShadow dx="0" dy="5" stdDeviation="5" flood-color="#2e515a" flood-opacity=".10"/></filter>
      <marker id="routeArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10Z" fill="#3b9e91"/></marker>
      <marker id="routeArrowBlue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10Z" fill="#639bc4"/></marker>
    </defs>
    <rect width="1600" height="940" fill="#dce7e9"/>
    <rect x="18" y="18" width="1564" height="904" rx="30" fill="#c7d6d9" opacity=".6"/>
    <rect x="25" y="20" width="1550" height="890" rx="25" fill="url(#hospitalFloor)" stroke="#b9cacc" stroke-width="2" filter="url(#buildingShadow)"/>
    <rect x="25" y="20" width="1550" height="890" rx="25" fill="url(#floorGrid)" opacity=".36"/>
    <rect x="39" y="34" width="1522" height="74" rx="17" fill="url(#hospitalHeader)"/>
    <path d="M39 91H1561" stroke="#6da49f" stroke-opacity=".38" stroke-width="1"/>
    <g transform="translate(65 52)"><rect width="40" height="40" rx="12" fill="#d9f0eb"/><path d="M20 8v24M8 20h24" stroke="#187e73" stroke-width="5" stroke-linecap="round"/></g>
    <text x="120" y="73" class="scene-building-title" fill="#f5fbfb">HOSPITAL 24/7</text>
    <text x="355" y="72" class="scene-building-subtitle" fill="#a8c6c8">GEMELO OPERATIVO · PLANTA PRINCIPAL</text>
    <g class="scene-header-status" transform="translate(1305 55)"><circle r="5"/><text x="14" y="4">ENTORNO DE SIMULACIÓN</text></g>
    <text x="1528" y="75" text-anchor="end" class="scene-building-subtitle" fill="#c1d9d9">PLANTA 0 · ÁREAS ASISTENCIALES Y SOPORTE</text>

    ${sceneRoom('admisiones',55,125,250,235,'ADMISIONES','Recepción · Identificación','#287f7b')}
    ${sceneRoom('urgencias',325,125,285,235,'URGENCIAS','Triaje · Evaluación inicial','#477f9e')}
    ${sceneRoom('consultas',630,125,290,235,'CONSULTAS','Valoración médica · Diagnóstico','#557f9d')}
    ${sceneRoom('laboratorio',940,125,270,235,'LABORATORIO','Muestras · Analítica · Resultados','#4c8b87')}
    ${sceneRoom('farmacia',1230,125,315,235,'FARMACIA','Validación · Preparación · Dispensación','#a27e45')}

    <g class="scene-corridor-group">
      <rect x="55" y="385" width="1490" height="90" rx="13" class="scene-corridor"/>
      <rect x="55" y="385" width="1490" height="9" rx="4" class="scene-corridor-wall"/>
      <rect x="55" y="466" width="1490" height="9" rx="4" class="scene-corridor-wall"/>
      <path d="M90 432H1510" stroke="#c2d4d6" stroke-width="2" stroke-dasharray="3 18"/>
      <path d="M285 432h72m-10 -8 10 8-10 8M610 432h72m-10 -8 10 8-10 8M920 432h72m-10 -8 10 8-10 8M1210 432h72m-10 -8 10 8-10 8" fill="none" stroke="#8caeb0" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
      <g transform="translate(690 397)"><rect width="220" height="26" rx="13" fill="#e2eeee" stroke="#c4d9d9"/><text x="110" y="17" text-anchor="middle" class="scene-corridor-label">PASILLO PRINCIPAL · CIRCULACIÓN</text></g>
      ${sceneChair(235,450,0)}${sceneChair(260,450,0)}${sceneChair(285,450,0)}
      <g class="scene-lift" transform="translate(1470 400)"><rect width="52" height="62" rx="6"/><path d="M8 9h36v44H8zM18 18l8-7 8 7m-16 25 8 7 8-7"/><text x="26" y="75" text-anchor="middle">ASCENSORES</text></g>
      <g class="scene-entry-gate" transform="translate(72 403)"><rect width="72" height="57" rx="7"/><path class="entry-glass" d="M8 8h56v41H8z"/><path class="entry-door-left" d="M36 8v41"/><path class="entry-door-right" d="M36 8v41"/><text x="36" y="73" text-anchor="middle">ACCESO</text></g>
      <g class="scene-exit-sign" transform="translate(1430 475)"><rect width="88" height="27" rx="6"/><path d="M10 13h18m-6-6 6 6-6 6"/><text x="58" y="17" text-anchor="middle">SALIDA</text></g>
    </g>

    ${sceneRoom('hospitalizacion',55,500,570,355,'HOSPITALIZACIÓN','Habitaciones · Camas · Estancia','#397d6e')}
    ${sceneRoom('enfermeria',645,500,285,355,'ENFERMERÍA','Cuidados · Preparación · Control','#2f897c')}
    ${sceneRoom('interoperabilidad',950,500,270,165,'INTEROPERABILIDAD','HL7 v2 · FHIR R4 · Integración','#397f91')}
    ${sceneRoom('calidad',1240,500,305,165,'CALIDAD Y AUDITORÍA','Trazabilidad · Revisión · Control','#786a9a')}
    <g class="scene-service-corridor"><rect x="950" y="670" width="595" height="18" rx="8"/><path d="M960 679H1530" stroke="#c5d5d7" stroke-width="2" stroke-dasharray="6 10"/><text x="1245" y="682" text-anchor="middle">PASILLO DE SOPORTE</text></g>
    ${sceneRoom('reuniones',950,700,270,155,'SALA DE REUNIONES','Comités multidisciplinares','#4d8288')}
    ${sceneRoom('direccion',1240,700,305,155,'DIRECCIÓN','Supervisión · Aprobaciones HITL','#796c9a')}

    <!-- Admissions: reception, self check-in and waiting seats -->
    ${sceneDesk(91,245,146,34)}${sceneChair(164,301,180)}
    <g class="scene-furniture scene-kiosk" transform="translate(74 175)"><rect width="36" height="48" rx="6"/><rect x="6" y="7" width="24" height="24" rx="3"/><path d="M11 13h14m-14 6h14m-14 6h8"/><path d="M18 48v8m-8 0h16"/></g>
    ${sceneChair(135,184,0)}${sceneChair(185,184,0)}${sceneChair(235,184,0)}
    <text x="170" y="330" text-anchor="middle" class="scene-room-caption">RECEPCIÓN · AUTOCHECK-IN · ESPERA</text>
    <!-- Emergency: triage cubicles, exam couches and vital monitor -->
    ${sceneExamBed(350,218,'BOX 01')}${sceneExamBed(475,218,'BOX 02')}
    <g class="scene-furniture scene-vitals-monitor" data-zone="urgencias" transform="translate(365 177)"><rect width="55" height="31" rx="5"/><rect x="5" y="5" width="45" height="20" rx="2"/><path d="M8 15h8l5-6 5 12 5-6h11"/></g>
    <text x="468" y="330" text-anchor="middle" class="scene-room-caption">TRIAJE · BOXES · MONITORIZACIÓN</text>
    <!-- Consultations: examination couch, desk and diagnostic screen -->
    ${sceneDesk(672,215,105,30)}${sceneChair(725,275,180)}
    ${sceneExamBed(790,220,'CONSULTA 01')}
    <g class="scene-furniture scene-wall-display" data-zone="consultas" transform="translate(835 176)"><rect width="57" height="31" rx="4"/><rect x="5" y="5" width="47" height="21" rx="2"/><path d="M12 16h8l4-6 5 12 5-7h11"/></g>
    <text x="775" y="330" text-anchor="middle" class="scene-room-caption">CONSULTA MÉDICA · EXPLORACIÓN</text>
    <!-- Laboratory: benches, analyzer, sample racks and centrifuge -->
    <g class="scene-furniture scene-lab-bench" data-zone="laboratorio"><rect x="965" y="207" width="218" height="34" rx="6"/><path d="M975 241v10m196-10v10"/><rect x="980" y="258" width="72" height="42" rx="6"/><rect x="1061" y="258" width="54" height="42" rx="6"/><rect x="1124" y="258" width="47" height="42" rx="6"/><rect class="lab-screen" x="990" y="265" width="51" height="24" rx="3"/><circle class="centrifuge" cx="1088" cy="279" r="13"/><path d="M1088 266v26m-13-13h26"/><g class="sample-tubes"><rect x="1132" y="265" width="8" height="24" rx="3"/><rect x="1144" y="265" width="8" height="24" rx="3"/><rect x="1156" y="265" width="8" height="24" rx="3"/></g></g>
    <text x="1075" y="330" text-anchor="middle" class="scene-room-caption">ANALIZADORES · CENTRÍFUGA · MUESTRAS</text>
    <!-- Pharmacy: shelves, medicine bins and dispensing counter -->
    <g class="scene-furniture scene-pharmacy-shelf" data-zone="farmacia" transform="translate(1260 178)"><rect width="250" height="35" rx="5"/><path d="M10 17h230M62 4v27m62-27v27m62-27v27"/><g class="medicine-boxes"><rect x="15" y="6" width="22" height="9" rx="2"/><rect x="75" y="6" width="22" height="9" rx="2"/><rect x="137" y="6" width="22" height="9" rx="2"/><rect x="200" y="6" width="22" height="9" rx="2"/></g></g>
    <g class="scene-furniture scene-dispensary" data-zone="farmacia"><rect x="1270" y="240" width="225" height="38" rx="7"/><rect x="1280" y="248" width="205" height="22" rx="4"/><path d="M1295 240v-10m175 10v-10"/></g>
    <text x="1385" y="318" text-anchor="middle" class="scene-room-caption">ALMACÉN · VALIDACIÓN · DISPENSACIÓN</text>

    <!-- Inpatient ward: six equipped beds and bedside monitors -->
    ${sceneBed(78,565,'MED. 201','MED-201')}${sceneBed(258,565,'MED. 202','MED-202')}${sceneBed(438,565,'MED. 203','MED-203')}
    ${sceneBed(78,670,'MED. 204','MED-204')}${sceneBed(258,670,'OBS. 101','OBS-101')}${sceneBed(438,670,'OBS. 102','OBS-102')}
    ${sceneBed(168,765,'OBS. 103','OBS-103')}${sceneBed(348,765,'OBS. 104','OBS-104')}
    <text x="335" y="492" text-anchor="middle" class="scene-room-caption">8 CAMAS · ESTADO SINCRONIZADO CON EL BACKEND</text>
    <!-- Nursing station: central desk, patient chart and medication trolley -->
    ${sceneDesk(680,590,160,36)}${sceneChair(760,645,180)}
    <g class="scene-furniture scene-nurse-station" data-zone="enfermeria"><rect x="675" y="688" width="210" height="52" rx="8"/><rect x="690" y="699" width="45" height="30" rx="4"/><rect x="744" y="699" width="45" height="30" rx="4"/><rect x="798" y="699" width="70" height="30" rx="4"/><path d="M697 713h30m25 0h30m30 0h50"/></g>
    ${sceneTrolley(865,760,'CUIDADOS')}
    <text x="785" y="824" text-anchor="middle" class="scene-room-caption">PUESTO DE ENFERMERÍA · CARRO DE CUIDADOS</text>
    <!-- Interoperability and IT: server racks and monitoring consoles -->
    <g class="scene-furniture scene-server-rack" data-zone="interoperabilidad" transform="translate(972 565)"><rect width="48" height="70" rx="5"/><rect x="7" y="8" width="34" height="14" rx="2"/><rect x="7" y="28" width="34" height="14" rx="2"/><rect x="7" y="48" width="34" height="14" rx="2"/><g class="server-leds"><circle cx="13" cy="15" r="2"/><circle cx="13" cy="35" r="2"/><circle cx="13" cy="55" r="2"/></g></g>
    <g class="scene-furniture scene-monitor-wall" data-zone="interoperabilidad" transform="translate(1040 565)"><rect width="154" height="65" rx="6"/><rect x="8" y="8" width="64" height="45" rx="3"/><rect x="81" y="8" width="64" height="45" rx="3"/><path d="M14 30h10l6-9 7 20 7-11h19M87 31h9l5-8 7 18 7-10h23"/></g>
    <text x="1085" y="649" text-anchor="middle" class="scene-room-caption">SERVIDORES · HL7 · FHIR · MONITORIZACIÓN</text>
    <!-- Quality and audit: dashboard wall and review desk -->
    <g class="scene-furniture scene-quality-board" data-zone="calidad" transform="translate(1265 565)"><rect width="250" height="64" rx="6"/><rect x="10" y="9" width="70" height="45" rx="3"/><rect x="90" y="9" width="70" height="45" rx="3"/><rect x="170" y="9" width="70" height="45" rx="3"/><path d="M18 40l12-12 10 7 14-17m45 23h48m-48-10h38m-38-10h45m88 25h34m-34-12h34m-34-11h34"/></g>
    <text x="1390" y="649" text-anchor="middle" class="scene-room-caption">INDICADORES · TRAZABILIDAD · AUDITORÍA</text>
    <!-- Meeting room: central table, seats and presentation screen -->
    <g class="scene-furniture scene-meeting-table" data-zone="reuniones" transform="translate(1000 755)"><rect width="170" height="48" rx="18"/><path d="M14 24h142"/><rect x="69" y="8" width="32" height="30" rx="4"/><path d="M78 15h14m-14 7h14"/></g>
    ${sceneChair(1015,745)}${sceneChair(1060,745)}${sceneChair(1110,745)}${sceneChair(1155,745)}${sceneChair(1015,815)}${sceneChair(1060,815)}${sceneChair(1110,815)}${sceneChair(1155,815)}
    <g class="scene-furniture scene-presentation-screen" data-zone="reuniones" transform="translate(1020 715)"><rect width="128" height="24" rx="4"/><path d="M64 24v8m-20 0h40"/></g>
    <!-- Director office: desk, chair and decision display -->
    <g class="scene-furniture scene-office-display" data-zone="direccion" transform="translate(1300 725)"><rect width="205" height="40" rx="5"/><rect x="8" y="7" width="58" height="26" rx="3"/><rect x="73" y="7" width="58" height="26" rx="3"/><rect x="138" y="7" width="58" height="26" rx="3"/><path d="M15 20h42m22 0h42m22 0h42"/></g>
    ${sceneDesk(1310,790,165,32)}${sceneChair(1392,842,180)}
    ${scenePlant(290,340)}${scenePlant(600,340)}${scenePlant(915,340)}${scenePlant(1520,845)}
    <g class="scene-building-footer"><rect x="50" y="878" width="1500" height="20" rx="8"/><text x="70" y="892">HOSPITAL 24/7 · GEMELO DIGITAL EDUCATIVO</text><text x="1530" y="892" text-anchor="end">DATOS SINTÉTICOS · NO APTO PARA USO CLÍNICO</text></g>
  `;
  sceneRouteLayer.innerHTML = `
    <path class="scene-route scene-route-inpatient" d="M90 432 C90 400 150 390 180 360 L180 310 C180 285 220 280 250 280 L465 280 L775 280 L1075 280 L1387 280 C1450 280 1510 360 1510 432 L1510 480 C1510 510 900 480 790 520 L790 700 L1085 690 L1085 700 L1390 690 L1390 700" marker-end="url(#routeArrow)"/>
    <path class="scene-route urgent" d="M90 432 C120 400 270 390 465 350 L465 280 L775 280 L1075 280 L790 520 L340 570"/>
    <path class="scene-route outpatient" d="M90 432 C110 400 180 370 180 330 L465 280 L775 280 L1387 280 L1510 480" marker-end="url(#routeArrowBlue)"/>
    <path class="scene-route scene-route-support" d="M1510 432L1510 680L1390 680L1085 680"/>
  `;
  state.sceneStaticReady = true;
}

const sceneAgentAnchors = {
  supervisor:{x:1400,y:760}, admissions:{x:195,y:235}, doctor:{x:455,y:255}, nurse:{x:455,y:660},
  lab:{x:1080,y:255}, pharmacy:{x:1370,y:255}, interop:{x:1125,y:610}, auditor:{x:1390,y:610}, it:{x:1065,y:610}
};
const sceneLocationAnchors = {
  entrada:{x:90,y:430}, admisiones:{x:160,y:285}, urgencias:{x:420,y:300}, consultas:{x:760,y:300},
  laboratorio:{x:1055,y:300}, farmacia:{x:1350,y:300}, hospitalizacion:{x:285,y:700}, enfermeria:{x:785,y:720},
  interoperabilidad:{x:1090,y:610}, calidad:{x:1375,y:600}, reuniones:{x:1080,y:780}, direccion:{x:1400,y:780},
  office:{x:1400,y:780}, sala_reuniones:{x:1080,y:780}, salida:{x:1490,y:500}
};
const sceneMeetingSlots = {
  supervisor:{x:1090,y:770}, admissions:{x:1015,y:735}, doctor:{x:1070,y:735}, nurse:{x:1130,y:735},
  lab:{x:1170,y:770}, pharmacy:{x:1130,y:820}, interop:{x:1070,y:820}, it:{x:1015,y:820}, auditor:{x:1190,y:820}
};
function sceneAnchorForLocation(location, agentId=null) {
  if (location === 'sala_reuniones' && agentId) return sceneMeetingSlots[agentId] || sceneLocationAnchors.reuniones;
  return sceneLocationAnchors[location] || sceneAgentAnchors[agentId] || sceneLocationAnchors.admisiones;
}
function sceneAnchorForPatient(location, index=0) {
  const slots = {
    entrada:[{x:100,y:432},{x:260,y:432},{x:420,y:432},{x:580,y:432},{x:740,y:432},{x:900,y:432}],
    admisiones:[{x:90,y:300},{x:270,y:300},{x:180,y:345}],
    urgencias:[{x:405,y:310},{x:520,y:335},{x:460,y:350}],
    consultas:[{x:720,y:310},{x:835,y:335},{x:780,y:350}],
    laboratorio:[{x:1035,y:300},{x:1145,y:330}],
    farmacia:[{x:1320,y:300},{x:1435,y:330}],
    hospitalizacion:[{x:200,y:700},{x:430,y:700},{x:200,y:790},{x:430,y:790}],
    salida:[{x:1490,y:500},{x:1440,y:500}]
  };
  const options = slots[location] || [sceneAnchorForLocation(location)];
  return options[index % options.length];
}
function sceneAnchorForAgent(agent) {
  if (agent.location === 'sala_reuniones') return sceneMeetingSlots[agent.id] || sceneLocationAnchors.reuniones;
  const zone = locationToZone(agent.location);
  const roleSlots = {
    admissions:{admisiones:{x:235,y:235}},
    doctor:{urgencias:{x:500,y:245},consultas:{x:850,y:245}},
    nurse:{hospitalizacion:{x:470,y:650},enfermeria:{x:835,y:650}},
    lab:{laboratorio:{x:1135,y:245}},
    pharmacy:{farmacia:{x:1450,y:245}},
    interop:{interoperabilidad:{x:1020,y:575},reuniones:sceneMeetingSlots.interop},
    auditor:{interoperabilidad:{x:1090,y:630},calidad:{x:1450,y:610},direccion:{x:1460,y:780},reuniones:sceneMeetingSlots.auditor},
    it:{interoperabilidad:{x:1160,y:575},direccion:{x:1320,y:790},reuniones:sceneMeetingSlots.it},
    supervisor:{direccion:{x:1450,y:790},reuniones:sceneMeetingSlots.supervisor}
  };
  const slot = roleSlots[agent.id]?.[zone];
  if (slot) return slot;
  const base = sceneLocationAnchors[agent.location] || sceneAgentAnchors[agent.id] || sceneLocationAnchors.admisiones;
  return {x:base.x,y:base.y};
}
function scenePatientMarkup(journey) {
  const id = escapeHtml(journey.journey_id);
  const label = escapeHtml(journey.display_name || journey.patient_id);
  const patientCode = escapeHtml(journey.patient_id || 'SIM');
  const source = journey.source === 'FHIR + HL7' ? 'FHIR + HL7' : 'SIMULADO';
  const visitGlyph = journey.visit_type === 'Urgencias' ? '✚' : journey.visit_type === 'Consulta externa' ? '◷' : '⌂';
  return `<g class="scene-patient is-queued" data-scene-key="patient:${id}" data-journey-id="${id}" role="button" tabindex="0" aria-label="Inspeccionar paciente ${label}" transform="translate(90 430)">
    <ellipse class="patient-shadow" cx="0" cy="8" rx="31" ry="9"/>
    <circle class="patient-halo" cx="0" cy="-13" r="39"/>
    <g class="patient-body">
      <circle cx="0" cy="-47" r="11" fill="#edc39e" stroke="#bd8c6c" stroke-width="1.5"/>
      <path d="M-10 -53q10-13 20 0v5h-20z" fill="#57463f"/>
      <path d="M-15 -32q15-10 30 0l6 29h-42z" fill="#d38b57" stroke="#b87543" stroke-width="1.8"/>
      <path d="M-9 -24l-15 19m33-19 15 19" stroke="#edc39e" stroke-width="6" stroke-linecap="round"/>
      <path class="patient-leg patient-leg-left" d="M-7 -3l-7 22" stroke="#526a73" stroke-width="6" stroke-linecap="round"/><path class="patient-leg patient-leg-right" d="M14 -3l7 22" stroke="#526a73" stroke-width="6" stroke-linecap="round"/>
      <path d="M-4 -28l4 7 4-7" fill="none" stroke="#fff" stroke-width="2"/>
    </g>
    <g class="patient-visit-badge" transform="translate(21 -58)"><circle r="10"/><text y="4" text-anchor="middle">${visitGlyph}</text></g>
    <circle class="patient-status-dot" cx="31" cy="-54" r="6.5" fill="#d39a43" stroke="#fff" stroke-width="2.2"/>
    <rect class="patient-nameplate" x="-74" y="29" width="148" height="49" rx="11"/>
    <text class="patient-name" x="0" y="47">${label}</text>
    <text class="patient-stage" x="0" y="62">${patientCode} · ${source}</text>
    <rect class="patient-progress-track" x="-55" y="69" width="110" height="3" rx="1.5"/>
    <rect class="patient-progress-fill" x="-55" y="69" width="0" height="3" rx="1.5"/>
  </g>`;
}
function sceneAgentPropMarkup(agentId) {
  const props = {
    admissions:`<g class="prop-id-card"><rect x="0" y="0" width="20" height="26" rx="3"/><rect x="4" y="4" width="12" height="7" rx="2"/><path d="M4 16h12m-12 4h8"/></g>`,
    doctor:`<g class="prop-chart"><rect x="0" y="0" width="22" height="28" rx="3"/><path d="M5 8h12m-12 6h12m-12 6h7"/><path d="M8 0v-3h6v3"/></g>`,
    nurse:`<g class="prop-stethoscope"><path d="M4 2v10q0 8 8 8t8-8V2M4 5H1m19 0h-3"/><circle cx="12" cy="23" r="4"/><path d="M12 19v-4"/></g>`,
    lab:`<g class="prop-sample"><path d="M5 0h12m-10 0v8l-4 14q0 4 4 4h8q4 0 4-4L15 8V0"/><path class="actor-prop-liquid" d="M3 17q7-4 14 0l2 6H1z"/><path d="M7 12h6"/></g>`,
    pharmacy:`<g class="prop-medication"><rect x="2" y="4" width="19" height="22" rx="4"/><rect x="6" y="0" width="11" height="5" rx="2"/><path d="M11.5 9v12m-6-6h12"/></g>`,
    interop:`<g class="prop-tablet"><rect x="0" y="0" width="25" height="19" rx="3"/><rect x="3" y="3" width="19" height="12" rx="1"/><path d="M9 22h7"/></g>`,
    it:`<g class="prop-laptop"><path d="M2 2h22v15H2zM0 20h26l-3 3H3z"/><path d="M6 6h14m-14 4h10m-10 4h14"/></g>`,
    auditor:`<g class="prop-checklist"><rect x="1" y="0" width="21" height="27" rx="3"/><path d="m5 7 2 2 3-4m2 3h6m-13 7 2 2 3-4m2 3h6"/></g>`,
    supervisor:`<g class="prop-decision"><path d="M12 0 24 6v8q0 8-12 13Q0 22 0 14V6z"/><path d="m6 13 4 4 8-9"/></g>`
  };
  return props[agentId] || props.doctor;
}
function sceneAgentAction(agent) {
  const status=String(agent.status||'idle');
  const task=String(agent.task||'').toLocaleLowerCase('es');
  if (status==='communicating') return {type:'communicating',label:'COORDINA'};
  if (status==='waiting') return {type:'waiting',label:'ESPERA'};
  if (status!=='working') return {type:'idle',label:'DISPONIBLE'};
  const profiles={
    admissions:{type:'registering',label:'REGISTRO'},doctor:{type:'examining',label:'VALORACIÓN'},
    nurse:{type:'caring',label:'CUIDADOS'},lab:{type:'analyzing',label:'ANÁLISIS'},
    pharmacy:{type:'dispensing',label:'DISPENSA'},interop:{type:'integrating',label:'HL7 / FHIR'},
    it:{type:'monitoring',label:'SISTEMAS'},auditor:{type:'auditing',label:'AUDITORÍA'},
    supervisor:{type:'coordinating',label:'DIRECCIÓN'}
  };
  if (agent.id==='lab' || /centr[ií]fug|validar resultados|procesar muestra/.test(task)) return {type:'analyzing',label:'ANÁLISIS'};
  if (agent.id==='pharmacy' || /dispens|medic|farmac/.test(task)) return {type:'dispensing',label:'DISPENSA'};
  if (agent.id==='interop' || /hl7|fhir|interoper|integr/.test(task)) return {type:'integrating',label:'HL7 / FHIR'};
  if (agent.id==='auditor' || /auditor|trazab|revisi[oó]n|control/.test(task)) return {type:'auditing',label:'AUDITORÍA'};
  return profiles[agent.id] || {type:'working',label:'EN TAREA'};
}
function sceneAgentActionMarkup() {
  return `<g class="actor-action-mark" transform="translate(-29 -111)"><rect x="0" y="0" width="58" height="20" rx="9"/><circle class="actor-action-light" cx="9" cy="10" r="3"/><text class="actor-action-text" x="35" y="13" text-anchor="middle">TAREA</text></g>`;
}

function sceneAgentMarkup(agent) {
  const id = escapeHtml(agent.id);
  const color = agentColors[agent.id] || '#71858d';
  return `<g class="scene-agent is-idle" data-scene-key="agent:${id}" data-agent-id="${id}" role="button" tabindex="0" aria-label="Seleccionar agente ${escapeHtml(agent.name || agent.id)}" style="--actor-color:${color}" transform="translate(0 0)">
    <circle class="actor-halo" cx="0" cy="-18" r="42"/>
    <ellipse class="actor-shadow" cx="0" cy="8" rx="24" ry="7"/>
    <g class="actor-body">
      <circle cx="0" cy="-47" r="11" fill="#edc5a5" stroke="#c89979" stroke-width="1.4"/>
      <path d="M-10 -53q10-13 20 0v5h-20z" fill="#47545b"/>
      <path d="M-16 -33q16-10 32 0l6 31h-44z" fill="var(--actor-color)" stroke="rgba(30,60,70,.28)" stroke-width="1.7"/>
      <path d="M-8 -30v24m16-24v24" stroke="rgba(255,255,255,.55)" stroke-width="1.4"/>
      <path class="actor-arm actor-arm-left" d="M-13 -25l-13 19" stroke="#edc5a5" stroke-width="6" stroke-linecap="round"/>
      <path class="actor-arm actor-arm-right" d="M13 -25l13 -19" stroke="#edc5a5" stroke-width="6" stroke-linecap="round"/>
      <path class="actor-leg actor-leg-left" d="M-7 -2l-6 22" stroke="#405c65" stroke-width="6" stroke-linecap="round"/><path class="actor-leg actor-leg-right" d="M13 -2l6 22" stroke="#405c65" stroke-width="6" stroke-linecap="round"/>
      <path d="M-5 -30q5 9 10 0" fill="none" stroke="rgba(255,255,255,.8)" stroke-width="2"/>
      <g class="actor-prop" transform="translate(18 -28)">${sceneAgentPropMarkup(agent.id)}</g>
    </g>
    <circle class="actor-status" cx="32" cy="-61" r="7"/>
    <g class="actor-role-badge" transform="translate(-42 -62)"><rect x="0" y="0" width="30" height="25" rx="8"/><text x="15" y="17" text-anchor="middle">${sceneRoleGlyph(agent.id)}</text></g>
    ${sceneAgentActionMarkup()}
    <g class="actor-chat-bubble" transform="translate(27 -93)"><rect width="47" height="25" rx="10"/><circle cx="13" cy="12" r="2.2"/><circle cx="23" cy="12" r="2.2"/><circle cx="33" cy="12" r="2.2"/></g>
    <g class="actor-wait-indicator" transform="translate(29 -93)"><rect width="48" height="24" rx="10"/><text x="24" y="16" text-anchor="middle">PAUSA</text></g>
    <rect class="actor-nameplate" x="-64" y="28" width="128" height="46" rx="9"/>
    <text class="actor-name" x="0" y="44">${escapeHtml(agent.name || agent.id)}</text>
    <text class="actor-task" x="0" y="57">${escapeHtml(shortTaskLabel(agent.task || agent.department || 'Disponible', 20))}</text>
    <text class="actor-status-label" x="0" y="68">${sceneStatusLabel(agent)}</text>
  </g>`;
}
function sceneArtifactMarkup(key, kind, label) {
  if (kind === 'sample') return `<g class="scene-artifact is-moving" data-scene-key="artifact:${key}" transform="translate(300 680)"><g class="artifact-icon"><rect x="-11" y="-18" width="22" height="34" rx="5" fill="#e5f3f5" stroke="#6e9aa4" stroke-width="2"/><path d="M-5 -24h10v7H-5z" fill="#6e9aa4"/><path d="M-8 2h16" stroke="#d17e62" stroke-width="5"/></g><text class="artifact-label" x="0" y="31">${label}</text></g>`;
  return `<g class="scene-artifact is-moving" data-scene-key="artifact:${key}" transform="translate(1390 260)"><g class="artifact-icon"><rect x="-15" y="-14" width="30" height="28" rx="5" fill="#f7e8c9" stroke="#b58a46" stroke-width="2"/><path d="M-8 -7h16m-16 7h16" stroke="#b58a46" stroke-width="2"/><path d="M0 -14v28" stroke="#b58a46" stroke-width="1.5"/></g><text class="artifact-label" x="0" y="31">${label}</text></g>`;
}
function currentPatientJourneys(snapshot) {
  const all = [...(snapshot.patient_journeys || [])].sort((a,b) => String(b.started_at || '').localeCompare(String(a.started_at || '')));
  if (!all.length) return [];
  if(snapshot.shift?.cases?.length)return all.filter(j=>snapshot.shift.cases.some(c=>c.eid===j.journey_id));
  const currentWorkflow = all[0].workflow_id;
  return all.filter(item => item.workflow_id === currentWorkflow).sort((a,b) => {
    const order = {in_progress:0,waiting_approval:1,queued:2,paused:3,error:4,completed:5};
    return (order[a.status] ?? 6) - (order[b.status] ?? 6) || Number(a.progress||0) - Number(b.progress||0);
  });
}
function ensureSceneActor(layer, key, markup) {
  let element = layer.querySelector(`[data-scene-key="${CSS.escape(key)}"]`);
  if (!element) {
    const wrapper = document.createElementNS(SVG_NS, 'g');
    wrapper.innerHTML = markup;
    element = wrapper.firstElementChild;
    layer.appendChild(element);
  }
  return element;
}
const sceneDoorAnchors = {
  admisiones:{x:185,y:360,level:'top'}, urgencias:{x:473,y:360,level:'top'}, consultas:{x:781,y:360,level:'top'},
  laboratorio:{x:1080,y:360,level:'top'}, farmacia:{x:1394,y:360,level:'top'},
  hospitalizacion:{x:351,y:500,level:'lower'}, enfermeria:{x:793,y:500,level:'lower'},
  interoperabilidad:{x:1090,y:500,level:'lower'}, calidad:{x:1399,y:500,level:'lower'},
  reuniones:{x:1090,y:700,level:'deep'}, direccion:{x:1399,y:700,level:'deep'},
};
function appendScenePoint(points, point) {
  const last = points[points.length-1];
  if (!last || Math.hypot(last.x-point.x,last.y-point.y) > 2) points.push({x:point.x,y:point.y});
}
function sceneBuildRoute(start, target, fromZone, toZone) {
  const points = [];
  appendScenePoint(points, start);
  if (fromZone === toZone) {
    appendScenePoint(points,target);
    return points.slice(1);
  }
  const from = sceneDoorAnchors[fromZone];
  const to = sceneDoorAnchors[toZone];
  const corridorY = 432;
  if (from?.level === 'deep' && to?.level === 'deep') {
    appendScenePoint(points,{x:from.x,y:from.y});
    appendScenePoint(points,{x:from.x,y:680});
    appendScenePoint(points,{x:to.x,y:680});
    appendScenePoint(points,{x:to.x,y:to.y});
    appendScenePoint(points,target);
    return points.slice(1);
  }
  if (!fromZone || fromZone === 'entrada') {
    appendScenePoint(points,{x:start.x,y:corridorY});
  } else if (from?.level === 'deep') {
    appendScenePoint(points,{x:from.x,y:from.y});
    appendScenePoint(points,{x:from.x,y:680});
    appendScenePoint(points,{x:1530,y:680});
    appendScenePoint(points,{x:1530,y:corridorY});
  } else if (from) {
    appendScenePoint(points,{x:from.x,y:from.y});
    appendScenePoint(points,{x:from.x,y:corridorY});
  } else {
    appendScenePoint(points,{x:start.x,y:corridorY});
  }
  if (to?.level === 'deep') {
    appendScenePoint(points,{x:1530,y:corridorY});
    appendScenePoint(points,{x:1530,y:680});
    appendScenePoint(points,{x:to.x,y:680});
    appendScenePoint(points,{x:to.x,y:to.y});
  } else if (to) {
    appendScenePoint(points,{x:to.x,y:corridorY});
    appendScenePoint(points,{x:to.x,y:to.y});
  } else {
    appendScenePoint(points,{x:target.x,y:corridorY});
  }
  appendScenePoint(points,target);
  return points.slice(1);
}
function syncSceneActorPosition(key, element, target, options={}) {
  let actor = state.sceneActors[key];
  const zone = options.zone || null;
  const kind = options.kind || (element.classList.contains('scene-agent') ? 'agent' : element.classList.contains('scene-patient') ? 'patient' : 'artifact');
  if (!actor) {
    const start = options.initialPosition || target;
    actor = {x:start.x,y:start.y,targetX:target.x,targetY:target.y,element,zone:options.initialZone || zone, targetZone:zone, kind, path:[],pathIndex:0,trailElement:null};
    state.sceneActors[key] = actor;
    if (Math.hypot(target.x-start.x,target.y-start.y) > 5) {
      actor.path = sceneBuildRoute(start,target,actor.zone,zone);
      actor.pathIndex = 0;
      element.classList.add('is-walking');
    }
    element.setAttribute('transform', `translate(${start.x} ${start.y}) scale(${kind === 'agent' ? 1.22 : kind === 'patient' ? 1.12 : 1})`);
  } else {
    actor.element = element;
    actor.kind = kind;
    const targetChanged = Math.hypot(actor.targetX-target.x,actor.targetY-target.y) > 5 || actor.targetZone !== zone;
    if (targetChanged) {
      actor.targetX = target.x;
      actor.targetY = target.y;
      actor.path = sceneBuildRoute({x:actor.x,y:actor.y},target,actor.zone,zone);
      actor.pathIndex = 0;
      actor.targetZone = zone;
      const moving = actor.path.length > 0;
      element.classList.toggle('is-walking',moving);
      if (element.classList.contains('scene-patient') && moving) element.classList.remove('is-resting');
      if (element.classList.contains('scene-artifact')) element.classList.toggle('is-moving',moving);
    }
  }
}
function focusZoneFromStep(step='') {
  const value = String(step || '').toLowerCase();
  if (value.includes('admis')) return 'admisiones';
  if (value.includes('triaje') || value.includes('urgenc')) return 'urgencias';
  if (value.includes('consulta') || value.includes('diagn')) return 'consultas';
  if (value.includes('laboratorio') || value.includes('anal') || value.includes('muestra')) return 'laboratorio';
  if (value.includes('farmac') || value.includes('dispens')) return 'farmacia';
  if (value.includes('cama') || value.includes('hospital') || value.includes('alta')) return 'hospitalizacion';
  if (value.includes('enfermer')) return 'enfermeria';
  if (value.includes('hl7') || value.includes('fhir') || value.includes('interoper')) return 'interoperabilidad';
  if (value.includes('auditor')) return 'calidad';
  if (value.includes('direcci') || value.includes('aprob')) return 'direccion';
  if (value.includes('reuni')) return 'reuniones';
  return 'hospitalizacion';
}
function renderSceneEventStrip(snapshot) {
  if (!sceneEventStrip) return;
  const events = [...(snapshot.events || [])].slice(-4).reverse();
  if (!events.length) {
    sceneEventStrip.innerHTML = '<span class="scene-event-empty">El registro de actividad aparecerá aquí cuando empiece la simulación.</span>';
    return;
  }
  sceneEventStrip.innerHTML = `<span class="scene-event-label">ÚLTIMOS EVENTOS</span>${events.map(event => {
    const severity = ['critical','error','warning'].includes(event.severity) ? event.severity : 'info';
    return `<span class="scene-event-item ${severity}"><i></i><b>${escapeHtml(timeOnly(event.timestamp))}</b><span>${escapeHtml(shortTaskLabel(event.title || event.category || 'Evento',42))}</span></span>`;
  }).join('')}`;
}

function renderSceneTeamRail(agents=[]) {
  const target=$('scene-team-cards');
  const summary=$('scene-team-summary');
  if (!target) return;
  const working=agents.filter(agent=>agent.status==='working').length;
  const communicating=agents.filter(agent=>agent.status==='communicating').length;
  const waiting=agents.filter(agent=>agent.status==='waiting').length;
  if (summary) summary.textContent=agents.length ? `${agents.length} especialistas · ${working} trabajando · ${communicating} coordinando · ${waiting} esperando` : 'Sin agentes conectados';
  if (!agents.length) {
    target.innerHTML='<div class="scene-team-empty">Los especialistas aparecerán aquí cuando el backend publique el estado del equipo.</div>';
    return;
  }
  const statusLabels={working:'TRABAJANDO',communicating:'COORDINANDO',waiting:'EN ESPERA',idle:'DISPONIBLE'};
  target.innerHTML=agents.map(agent=>{
    const zone=agent.location==='sala_reuniones'?'reuniones':locationToZone(agent.location);
    const selected=state.sceneInspector?.type==='agent' && state.sceneInspector.id===agent.id;
    const color=agentColors[agent.id]||'#5a9a96';
    const task=agent.status==='idle' ? (agent.department||'Disponible') : (agent.task||agent.department||'Tarea asignada');
    return `<button class="scene-team-card ${escapeHtml(agent.status||'idle')} ${selected?'is-selected':''}" type="button" data-agent-card="${escapeHtml(agent.id)}" aria-pressed="${selected?'true':'false'}" style="--team-color:${color}">
      <span class="scene-team-avatar">${sceneRoleGlyph(agent.id)}</span>
      <span class="scene-team-copy"><strong>${escapeHtml(agent.name||agent.id)}</strong><small>${escapeHtml(zoneDisplayName(zone))}</small><em>${escapeHtml(shortTaskLabel(task,46))}</em></span>
      <span class="scene-team-state"><i></i>${statusLabels[agent.status]||'ACTIVO'}</span>
    </button>`;
  }).join('');
}

function renderScenePatientRail(journeys=[]) {
  const target=$('scene-patient-cards');
  const summary=$('scene-patient-summary');
  if (!target) return;
  const active=journeys.filter(item=>!['completed','error','paused'].includes(item.status)).length;
  const completed=journeys.filter(item=>item.status==='completed').length;
  if (summary) summary.textContent=`${active} activos · ${completed} completados · ${journeys.length} episodios`;
  if (!journeys.length) {
    target.innerHTML='<div class="scene-patient-empty">No hay episodios en curso. Inicia un escenario para visualizar los circuitos.</div>';
    return;
  }
  const statusLabels={in_progress:'EN CURSO',queued:'EN COLA',waiting_approval:'PENDIENTE HITL',completed:'COMPLETADO',paused:'PAUSADO',error:'INCIDENCIA'};
  target.innerHTML=journeys.map(journey=>{
    const selected=state.sceneInspector?.type==='patient' && state.sceneInspector.id===journey.journey_id;
    const progress=Math.max(0,Math.min(100,Number(journey.progress||0)));
    const source=journey.source==='FHIR + HL7'?'FHIR + HL7':'DEMO';
    const zone=zoneDisplayName(journey.location);
    return `<button class="scene-patient-card ${escapeHtml(journey.status||'in_progress')} ${selected?'is-selected':''}" type="button" data-patient-card="${escapeHtml(journey.journey_id)}" aria-pressed="${selected?'true':'false'}">
      <span class="scene-patient-card-top"><strong>${escapeHtml(journey.display_name||journey.patient_id)}</strong><em>${escapeHtml(statusLabels[journey.status]||'ACTIVO')}</em></span>
      <span class="scene-patient-card-meta"><b>${escapeHtml(journey.patient_id)}</b><span>${escapeHtml(source)}</span></span>
      <span class="scene-patient-card-stage">${escapeHtml(shortTaskLabel(journey.current_stage||'Etapa no informada',48))} · ${escapeHtml(zone)}</span>
      <span class="scene-patient-progress"><i style="width:${progress}%"></i></span>
      <span class="scene-patient-card-bottom"><small>${escapeHtml(journey.visit_type||'Episodio')}</small><b>${progress}%</b></span>
    </button>`;
  }).join('');
}
function sceneAgentPositionForLink(agent) {
  const actor=state.sceneActors[`agent:${agent.id}`];
  const point=actor?{x:actor.x,y:actor.y}:sceneAnchorForAgent(agent);
  return state.sceneProjection==='isometric'?projectIsoPoint(point):point;
}
function renderSceneCommunications(snapshot,agents=[]) {
  if (!sceneCommunicationLayer) return;
  const workflow=snapshot.simulation?.workflow_id;
  const nameKey=value=>String(value||'').toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]/g,'');
  const byName=new Map(agents.map(agent=>[nameKey(agent.name),agent]));
  const messages=(snapshot.agent_messages||[]).filter(message=>!workflow||!message.workflow_id||message.workflow_id===workflow).slice(-12);
  const links=messages.map(message=>({message,from:byName.get(nameKey(message.sender)),to:byName.get(nameKey(message.recipient))})).filter(item=>item.from&&item.to&&item.from.id!==item.to.id).slice(-3);
  const signature=`${state.sceneProjection}|${links.map(item=>`${item.message.id||item.message.seq}:${item.from.location}:${item.to.location}`).join('|')}`;
  if (signature===state.sceneCommunicationSignature) return;
  state.sceneCommunicationSignature=signature;
  sceneCommunicationLayer.innerHTML=links.map((item,index)=>{
    const a=sceneAgentPositionForLink(item.from),b=sceneAgentPositionForLink(item.to);
    const bend=(index%2===0?-1:1)*Math.min(90,Math.max(28,Math.abs(b.x-a.x)*.12));
    const mx=(a.x+b.x)/2,my=(a.y+b.y)/2+bend;
    const d=`M${a.x.toFixed(1)} ${a.y.toFixed(1)} Q${mx.toFixed(1)} ${my.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}`;
    const label=escapeHtml(shortTaskLabel(item.message.subject||'Mensaje entre agentes',22));
    const title=escapeHtml(`${item.from.name} → ${item.to.name}: ${item.message.subject||item.message.body||'Comunicación entre agentes'}`);
    return `<g class="scene-communication-link"><title>${title}</title><path class="scene-communication-path" d="${d}"/><circle class="scene-communication-packet" r="5"><animateMotion dur="${(2.2+(index%3)*.45).toFixed(2)}s" repeatCount="indefinite" path="${d}"/></circle><g class="scene-communication-label" transform="translate(${(mx-43).toFixed(1)} ${(my-12).toFixed(1)})"><rect width="86" height="22" rx="8"/><text x="43" y="14" text-anchor="middle">${label}</text></g></g>`;
  }).join('');
}

function renderSceneHud(snapshot, journeys, agents) {
  if (!sceneHudLeft || !sceneHudRight) return;
  const activeJourneys = journeys.filter(item => !['completed','paused','error'].includes(item.status));
  const focusZone = state.sceneTourActive && state.sceneSelectedZone
    ? state.sceneSelectedZone
    : (state.sceneSelectedZone || focusZoneFromStep(snapshot.simulation?.current_step || ''));
  const focusName = zoneDisplayName(focusZone);
  const status = snapshot.simulation?.status || 'idle';
  const focusCaption = state.sceneTourActive
    ? `Recorrido guiado · área ${state.sceneTourIndex} de ${sceneTourStops.length}`
    : (state.sceneSelectedZone ? 'Área seleccionada en el plano' : 'Foco según la etapa activa del workflow');
  const workflow = snapshot.simulation?.workflow_id || (journeys[0]?.workflow_id || '—');
  const step = snapshot.simulation?.current_step || 'Preparado para iniciar la simulación';
  const workingAgents = agents.filter(agent => agent.status === 'working').length;
  const communicatingAgents = agents.filter(agent => agent.status === 'communicating').length;
  const waitingAgents = agents.filter(agent => agent.status === 'waiting').length;
  const completed = journeys.filter(item => item.status === 'completed').length;
  sceneHudLeft.innerHTML = `
    <div class="scene-hud-card scene-hud-primary ${status}">
      <small>WORKFLOW ACTIVO</small>
      <strong>${escapeHtml(workflow)}</strong>
      <span>${escapeHtml(step)}</span>
    </div>
    <div class="scene-chip-row">
      <span class="scene-chip"><b>${activeJourneys.length}</b> pacientes en circuito</span>
      <span class="scene-chip"><b>${workingAgents}</b> agentes trabajando</span>
      <span class="scene-chip"><b>${completed}</b> recorridos completados</span>
    </div>`;
  sceneHudRight.innerHTML = `
    <div class="scene-hud-card">
      <small>FOCO OPERATIVO</small>
      <strong>${escapeHtml(focusName)}</strong>
      <span>${escapeHtml(focusCaption)} · ${status === 'running' ? 'La simulación está animando recursos, agentes y pacientes en tiempo real.' : status === 'waiting_approval' ? 'El flujo está detenido a la espera de supervisión humana.' : 'Pulsa Iniciar simulación para ver el circuito clínico completo.'}</span>
    </div>
    <div class="scene-chip-row scene-chip-stack">
      <span class="scene-chip">Trabajando <b>${workingAgents}</b></span>
      <span class="scene-chip">Coordinando <b>${communicatingAgents}</b></span>
      <span class="scene-chip">Esperando <b>${waitingAgents}</b></span>
    </div>`;
}

const sceneZoneCatalog = {
  admisiones:{title:'Admisiones',subtitle:'Recepción, identificación y registro administrativo',icon:'◫'},
  urgencias:{title:'Urgencias',subtitle:'Triaje, evaluación inicial y priorización',icon:'✚'},
  consultas:{title:'Consultas',subtitle:'Valoración médica y diagnóstico',icon:'⌕'},
  laboratorio:{title:'Laboratorio',subtitle:'Muestras, analítica y validación de resultados',icon:'⚗'},
  farmacia:{title:'Farmacia',subtitle:'Validación, preparación y dispensación sintética',icon:'⚕'},
  hospitalizacion:{title:'Hospitalización',subtitle:'Camas, estancia y continuidad asistencial',icon:'▤'},
  enfermeria:{title:'Enfermería',subtitle:'Coordinación de cuidados y seguimiento',icon:'✚'},
  interoperabilidad:{title:'Interoperabilidad',subtitle:'Mensajería HL7, recursos FHIR y trazabilidad',icon:'⇄'},
  calidad:{title:'Calidad',subtitle:'Auditoría, revisión y controles de proceso',icon:'✓'},
  reuniones:{title:'Sala de reuniones',subtitle:'Coordinación multidisciplinar de agentes',icon:'◉'},
  direccion:{title:'Dirección',subtitle:'Supervisión humana y aprobaciones HITL',icon:'★'},
  salida:{title:'Salida',subtitle:'Cierre del recorrido y fin del circuito',icon:'↗'},
  entrada:{title:'Entrada',subtitle:'Acceso al circuito hospitalario',icon:'↘'}
};
function sceneAgentZone(agent) {
  if (agent.id === 'auditor') return 'calidad';
  return locationToZone(agent.location) || 'direccion';
}
function sceneZoneIncidents(snapshot, zone) {
  const agentZones = {lab:'laboratorio',pharmacy:'farmacia',admissions:'admisiones',doctor:'consultas',nurse:'enfermeria',interop:'interoperabilidad',auditor:'calidad',supervisor:'direccion'};
  return (snapshot.incidents || []).filter(incident => ['open','investigating','waiting_approval'].includes(incident.status) && agentZones[incident.assigned_agent] === zone);
}
function sceneStatusText(status) {
  return ({working:'Trabajando',communicating:'Coordinando',waiting:'En espera',idle:'Disponible',queued:'En espera',in_progress:'En circuito',waiting_approval:'Pendiente de aprobación',completed:'Completado',paused:'Pausado',error:'Interrumpido'})[status] || status || 'Sin estado';
}
function renderSceneInspector(snapshot=state.snapshot || {}) {
  if (!sceneInspector) return;
  const selection = state.sceneInspector;
  if (!selection) { sceneInspector.hidden = true; return; }
  const agents = snapshot.agents || [];
  const journeys = currentPatientJourneys(snapshot);
  let icon = '⌖';
  let eyebrow = 'INSPECTOR DEL HOSPITAL';
  let title = 'Elemento del hospital';
  let summary = '';
  let facts = [];
  if (selection.type === 'zone') {
    const zone = selection.id;
    const meta = sceneZoneCatalog[zone] || {title:zoneDisplayName(zone),subtitle:'Área operativa del hospital',icon:'⌖'};
    const zoneAgents = agents.filter(agent => sceneAgentZone(agent) === zone || (zone === 'reuniones' && agent.location === 'sala_reuniones'));
    const zonePatients = journeys.filter(journey => journey.location === zone);
    const zoneIncidents = sceneZoneIncidents(snapshot, zone);
    const active = zoneAgents.filter(agent => agent.status !== 'idle').length;
    const beds = zone === 'hospitalizacion' ? (snapshot.beds || []) : [];
    const occupiedBeds = beds.filter(bed => bed.status === 'occupied').length;
    const availableBeds = beds.filter(bed => bed.status === 'available').length;
    const serviceBeds = beds.filter(bed => ['cleaning','blocked'].includes(bed.status)).length;
    icon = meta.icon; eyebrow = 'ÁREA ASISTENCIAL'; title = meta.title;
    const status = zoneIncidents.length ? 'Requiere revisión' : zonePatients.length ? 'Pacientes en circuito' : active ? 'Actividad en curso' : 'Sin actividad registrada';
    summary = `${meta.subtitle}. ${status}.`;
    facts = zone === 'hospitalizacion' ? [
      {value:`${occupiedBeds}/${beds.length}`,label:'Camas ocupadas'},
      {value:String(availableBeds),label:'Camas disponibles'},
      {value:String(serviceBeds),label:'Limpieza / bloqueadas'}
    ] : [
      {value:String(zoneAgents.length),label:'Agentes asignados'},
      {value:String(zonePatients.length),label:'Pacientes aquí'},
      {value:String(zoneIncidents.length),label:'Incidencias abiertas'}
    ];
    if (zone === 'hospitalizacion') summary += ` Estado real de camas: ${occupiedBeds} ocupadas, ${availableBeds} disponibles y ${serviceBeds} en limpieza o bloqueadas.`;
    const staff = zoneAgents.length ? zoneAgents.map(agent => `${agent.name || agent.id} · ${sceneStatusText(agent.status)}`).join(' · ') : 'No hay agentes ubicados en esta área.';
    const patientNames = zonePatients.length ? zonePatients.map(item => `${item.display_name || item.patient_id} · ${item.current_stage}`).join(' · ') : 'No hay pacientes en esta área.';
    summary += ` Equipo: ${staff} Pacientes: ${patientNames}`;
  } else if (selection.type === 'agent') {
    const agent = agents.find(item => item.id === selection.id);
    if (!agent) { state.sceneInspector = null; sceneInspector.hidden = true; return; }
    icon = sceneRoleGlyph(agent.id); eyebrow = 'PROFESIONAL / AGENTE'; title = agent.name || agent.id;
    summary = `${agent.role || 'Agente hospitalario'} · ${agent.department || 'Departamento no indicado'}. ${agent.task || 'Sin tarea activa asignada.'} Ubicación: ${prettifyLocation(agent.location)}.`;
    facts = [
      {value:sceneStatusText(agent.status),label:'Estado actual'},
      {value:prettifyLocation(agent.location),label:'Ubicación'},
      {value:agent.department || '—',label:'Departamento'}
    ];
  } else if (selection.type === 'patient') {
    const journey = journeys.find(item => item.journey_id === selection.id);
    if (!journey) { state.sceneInspector = null; sceneInspector.hidden = true; return; }
    icon = '✚'; eyebrow = 'RECORRIDO DE PACIENTE'; title = journey.display_name || journey.patient_id;
    summary = `${journey.visit_type || 'Circuito sintético'} · ${journey.current_stage || 'Etapa no indicada'}. Ubicación: ${prettifyLocation(journey.location)}. Fuente: ${journey.source || 'No indicada'}.`;
    facts = [
      {value:`${Math.max(0,Math.min(100,Number(journey.progress || 0)))}%`,label:'Progreso'},
      {value:sceneStatusText(journey.status),label:'Estado'},
      {value:journey.patient_id || '—',label:'Identificador'}
    ];
  } else if (selection.type === 'bed') {
    const bed = (snapshot.beds || []).find(item => item.bed_id === selection.id);
    if (!bed) { state.sceneInspector = null; sceneInspector.hidden = true; return; }
    const bedLabels = {available:'Disponible',occupied:'Ocupada',cleaning:'En limpieza',blocked:'Bloqueada'};
    icon = '▣'; eyebrow = 'CAMA HOSPITALARIA'; title = bed.bed_id;
    summary = `${bed.ward_name || 'Unidad hospitalaria'} · habitación ${bed.room || '—'} · cama ${bed.bed_number || '—'}. Estado: ${bedLabels[bed.status] || bed.status}. ${bed.patient_id ? `Paciente asignado: ${bed.patient_id}.` : 'Sin paciente asignado.'}`;
    facts = [
      {value:bedLabels[bed.status] || bed.status,label:'Estado actual'},
      {value:bed.patient_id || '—',label:'Paciente asignado'},
      {value:bed.ward_code || '—',label:'Unidad'}
    ];
  }
  $('scene-inspector-icon').textContent = icon;
  $('scene-inspector-copy').innerHTML = `<small>${escapeHtml(eyebrow)}</small><strong>${escapeHtml(title)}</strong><span>${escapeHtml(summary)}</span>`;
  $('scene-inspector-facts').innerHTML = facts.map(item => `<div class="scene-inspector-fact"><b>${escapeHtml(item.value)}</b><small>${escapeHtml(item.label)}</small></div>`).join('');
  sceneInspector.hidden = false;
}
function setSceneFilter(name, enabled) {
  if (!(name in state.sceneFilters)) return;
  state.sceneFilters[name] = enabled;
  applySceneFilters();
}
function applySceneFilters() {
  if (!hospitalScene) return;
  Object.entries(state.sceneFilters).forEach(([name, enabled]) => {
    hospitalScene.classList.toggle(`hide-${name}`, !enabled);
    const button = document.querySelector(`[data-scene-filter="${name}"]`);
    if (button) {
      button.classList.toggle('active', enabled);
      button.setAttribute('aria-pressed', String(enabled));
    }
  });
}
function closeSceneInspector() {
  state.sceneInspector = null;
  state.sceneSelectedZone = null;
  renderSceneInspector(state.snapshot || {});
  sceneStaticLayer?.querySelectorAll('.scene-room.is-selected, .scene-bed.is-selected').forEach(item => item.classList.remove('is-selected'));
  sceneIsoStaticLayer?.querySelectorAll('.scene-room.is-selected, .scene-bed.is-selected').forEach(item => item.classList.remove('is-selected'));
}
function activateSceneElement(element) {
  if (!element) return;
  if (element.classList.contains('scene-room')) {
    state.sceneSelectedZone = element.dataset.zone;
    state.sceneInspector = {type:'zone', id:element.dataset.zone};
    renderSceneInspector(state.snapshot || {});
    renderHospitalScene(state.snapshot || {});
    return;
  }
  if (element.classList.contains('scene-agent')) {
    const agentId = element.dataset.agentId;
    if (agentId !== 'auditor') {
      state.selectedAgent = agentId;
      if (state.snapshot?.agents) renderAgents(state.snapshot.agents);
      renderHospitalSpotlight(state.snapshot || {});
      renderHospitalHandoffs(state.snapshot || {});
    }
    state.sceneInspector = {type:'agent', id:agentId};
    renderSceneInspector(state.snapshot || {});
    renderHospitalScene(state.snapshot || {});
    return;
  }
  if (element.classList.contains('scene-patient')) {
    state.sceneInspector = {type:'patient', id:element.dataset.journeyId};
    renderSceneInspector(state.snapshot || {});
    renderHospitalScene(state.snapshot || {});
    return;
  }
  if (element.classList.contains('scene-bed')) {
    state.sceneInspector = {type:'bed', id:element.dataset.bedSlot};
    renderSceneInspector(state.snapshot || {});
    renderHospitalScene(state.snapshot || {});
  }
}

function renderPatientFlows(snapshot) {
  const journeys = currentPatientJourneys(snapshot);
  const target = $('patient-flow-list');
  if (!target) return;
  const active = journeys.filter(item => !['completed','error','paused'].includes(item.status)).length;
  $('patient-flow-count').textContent = active;
  $('patient-flow-status').textContent = journeys.length ? `${active} EN CIRCUITO · ${journeys.filter(item=>item.status==='completed').length} COMPLETADOS` : 'SIN ACTIVIDAD';
  if (!journeys.length) {
    target.innerHTML = '<div class="empty-state">Inicia la simulación para ver llegadas y circuitos de pacientes.</div>';
    return;
  }
  const statusLabels = {queued:'En espera',in_progress:'En circuito',waiting_approval:'Pendiente HITL',completed:'Completado',paused:'Pausado',error:'Interrumpido'};
  target.innerHTML = journeys.map(item => `<article class="patient-flow-card"><div class="patient-flow-card-head"><div class="patient-flow-ident"><span class="patient-flow-avatar">${item.visit_type==='Urgencias'?'✚':item.visit_type==='Consulta externa'?'◷':'⌂'}</span><div><strong>${escapeHtml(item.display_name)}</strong><small>${escapeHtml(item.patient_id)} · ${escapeHtml(item.visit_type)}</small></div></div><span class="patient-flow-state ${escapeHtml(item.status)}">${statusLabels[item.status] || escapeHtml(item.status)}</span></div><div class="patient-flow-stage">${escapeHtml(item.current_stage)} · ${escapeHtml(prettifyLocation(item.location))}</div><div class="patient-flow-progress"><span style="width:${Math.max(0,Math.min(100,Number(item.progress||0)))}%"></span></div><div class="patient-flow-foot"><span>${escapeHtml(item.source)}</span><b>${Number(item.progress||0)}%</b></div></article>`).join('');
}
function renderHospitalScene(snapshot) {
  if (!hospitalScene) return;
  buildHospitalStaticScene();
  buildHospitalIsoScene();
  const agents = snapshot.agents || [];
  const journeys = currentPatientJourneys(snapshot);
  const agentKeys = new Set();
  const patientKeys = new Set();
  const simStatus = snapshot.simulation?.status || 'idle';
  sceneRouteLayer.classList.toggle('is-running', simStatus === 'running');
  sceneIsoRouteLayer.classList.toggle('is-running', simStatus === 'running');
  const liveState = $('scene-live-state');
  if (liveState) {
    liveState.classList.toggle('running', simStatus === 'running');
    liveState.classList.toggle('waiting', simStatus === 'waiting_approval');
    liveState.querySelector('b').textContent = simStatus === 'running' ? 'SIMULACIÓN EN CURSO' : simStatus === 'waiting_approval' ? 'ESPERANDO DIRECCIÓN' : simStatus === 'completed' ? 'CIRCUITO COMPLETADO' : simStatus === 'error' ? 'ERROR DE SIMULACIÓN' : 'SIMULACIÓN EN ESPERA';
  }
  [...(sceneStaticLayer?.querySelectorAll('.scene-room') || []), ...(sceneIsoStaticLayer?.querySelectorAll('.scene-room') || [])].forEach(room => {
    const zone = room.dataset.zone;
    const agentCount = agents.filter(agent => (agent.location === 'sala_reuniones' ? 'reuniones' : locationToZone(agent.location)) === zone).length;
    const patientCount = journeys.filter(journey => journey.location === zone).length;
    const hasAgent = agentCount > 0;
    const workingAgentCount = agents.filter(agent => (agent.location === 'sala_reuniones' ? 'reuniones' : locationToZone(agent.location)) === zone && ['working','communicating'].includes(agent.status)).length;
    const hasJourney = patientCount > 0;
    const hasAlert = (snapshot.incidents || []).some(incident => ['open','investigating','waiting_approval'].includes(incident.status) && (incident.assigned_agent === 'lab' && zone === 'laboratorio' || incident.assigned_agent === 'pharmacy' && zone === 'farmacia' || incident.assigned_agent === 'admissions' && zone === 'admisiones'));
    room.classList.toggle('is-active', hasAgent || hasJourney);
    room.classList.toggle('is-alert', hasAlert);
    room.classList.toggle('is-selected', state.sceneSelectedZone === zone);
    const pillText = room.querySelector('.scene-room-pill-text');
    if (pillText) pillText.textContent = hasAlert ? 'ALERTA' : hasJourney ? 'PACIENTE' : workingAgentCount ? 'TRABAJO' : hasAgent ? 'LISTO' : 'ESPERA';
    const metricText = room.querySelector('.scene-room-metric');
    if (metricText) metricText.textContent = `${agentCount} agentes · ${patientCount} pacientes`;
    const loadFill = room.querySelector('.scene-room-load-fill');
    const zoneData = state.hospitalVisualization?.zones?.[zone];
    if (loadFill) { const maxWidth=Number(loadFill.dataset.maxWidth || 92); loadFill.setAttribute('width',String(zoneData?.tone === 'idle' ? 0 : maxWidth*Math.max(0,Math.min(1,Number(zoneData?.load || 0))))); }
    const door = room.querySelector('.scene-door');
    if (door) door.classList.toggle('is-open', workingAgentCount > 0 || hasJourney);
  });
  const bedRecords = Object.fromEntries((snapshot.beds || []).map(bed => [bed.bed_id,bed]));
  [...(sceneStaticLayer?.querySelectorAll('.scene-bed') || []), ...(sceneIsoStaticLayer?.querySelectorAll('.scene-bed') || [])].forEach(bed => {
    const record = bedRecords[bed.dataset.bedSlot] || null;
    const statusValue = record?.status || 'unknown';
    ['available','occupied','cleaning','blocked'].forEach(status => bed.classList.toggle(`is-${status}`,statusValue === status));
    bed.classList.toggle('is-unknown',!record);
    bed.classList.toggle('is-selected',state.sceneInspector?.type === 'bed' && state.sceneInspector.id === bed.dataset.bedSlot);
    const statusText = bed.querySelector('.scene-bed-status text');
    const patientText = bed.querySelector('.scene-bed-patient');
    const statusLabels = {available:'DISPONIBLE',occupied:'OCUPADA',cleaning:'LIMPIEZA',blocked:'BLOQUEADA'};
    if (statusText) statusText.textContent = statusLabels[statusValue] || 'SIN DATO';
    if (patientText) patientText.textContent = record?.patient_id ? String(record.patient_id).slice(-12) : '';
    bed.setAttribute('aria-label',`${bed.dataset.bedSlot}: ${statusLabels[statusValue] || 'sin dato'}${record?.patient_id ? ` · paciente ${record.patient_id}` : ''}`);
  });
  [...(sceneStaticLayer?.querySelectorAll('.scene-furniture[data-zone]') || []), ...(sceneIsoStaticLayer?.querySelectorAll('.scene-furniture[data-zone]') || [])].forEach(item => {
    const zone = item.dataset.zone;
    const active = agents.some(agent => (agent.location === 'sala_reuniones' ? 'reuniones' : locationToZone(agent.location)) === zone && ['working','communicating'].includes(agent.status)) || journeys.some(journey => journey.location === zone);
    item.classList.toggle('is-active',active);
  });
  const entryOpen = journeys.some(journey => journey.location === 'entrada' || journey.status === 'queued');
  const entryGate = sceneStaticLayer.querySelector('.scene-entry-gate');
  if (entryGate) entryGate.classList.toggle('is-open',entryOpen);
  sceneIsoStaticLayer.querySelector('.iso-entrance-marker')?.classList.toggle('is-open',entryOpen);
  for (const agent of agents) {
    const key = `agent:${agent.id}`;
    agentKeys.add(key);
    const element = ensureSceneActor(sceneAgentLayer, key, sceneAgentMarkup(agent));
    const anchor = sceneAnchorForAgent(agent);
    syncSceneActorPosition(key, element, anchor, {zone:agent.location === 'sala_reuniones' ? 'reuniones' : locationToZone(agent.location),kind:'agent'});
    element.classList.toggle('is-working', agent.status === 'working');
    element.classList.toggle('is-communicating', agent.status === 'communicating');
    element.classList.toggle('is-waiting', agent.status === 'waiting');
    element.classList.toggle('is-idle', agent.status === 'idle');
    element.classList.toggle('is-selected', state.selectedAgent === agent.id);
    element.classList.toggle('is-in-meeting', agent.location === 'sala_reuniones');
    const action=sceneAgentAction(agent);
    ['registering','examining','caring','analyzing','dispensing','integrating','monitoring','auditing','coordinating','communicating','waiting','idle','working'].forEach(type=>element.classList.toggle(`action-${type}`,action.type===type));
    element.dataset.actionType=action.type;
    element.style.setProperty('--actor-color', agentColors[agent.id] || '#71858d');
    const actionText=element.querySelector('.actor-action-text'); if (actionText) actionText.textContent=action.label;
    const name = element.querySelector('.actor-name'); if (name) name.textContent = agent.name || agent.id;
    const task = element.querySelector('.actor-task'); if (task) task.textContent = shortTaskLabel(agent.status === 'idle' ? agent.department : agent.task || agent.department, 23);
    const statusLabel = element.querySelector('.actor-status-label'); if (statusLabel) statusLabel.textContent = sceneStatusLabel(agent);
  }
  for (const journey of journeys) {
    const key = `patient:${journey.journey_id}`;
    patientKeys.add(key);
    const element = ensureSceneActor(scenePatientLayer, key, scenePatientMarkup(journey));
    const zoneJourneys = journeys.filter(item => item.location === journey.location);
    const slotIndex = zoneJourneys.findIndex(item => item.journey_id === journey.journey_id);
    const anchor = sceneAnchorForPatient(journey.location, slotIndex);
    const journeyIndex = journeys.findIndex(item => item.journey_id === journey.journey_id);
    const arrivalSlot = sceneAnchorForPatient('entrada',Math.max(0,journeyIndex));
    syncSceneActorPosition(key, element, anchor, {zone:journey.location,kind:'patient',initialZone:'entrada',initialPosition:arrivalSlot});
    element.classList.toggle('is-queued', journey.status === 'queued');
    element.classList.toggle('is-completed', journey.status === 'completed');
    element.classList.toggle('is-waiting-approval', journey.status === 'waiting_approval');
    element.classList.toggle('is-error', journey.status === 'error');
    element.classList.toggle('is-inpatient', String(journey.visit_type||'').toLowerCase().includes('ingreso'));
    element.classList.toggle('is-urgent', String(journey.visit_type||'').toLowerCase().includes('urgencia'));
    element.classList.toggle('is-outpatient', String(journey.visit_type||'').toLowerCase().includes('consulta'));
    element.classList.toggle('is-selected', state.sceneInspector?.type === 'patient' && state.sceneInspector.id === journey.journey_id);
    element.dataset.location = journey.location;
    element.dataset.status = journey.status;
    const name = element.querySelector('.patient-name'); if (name) name.textContent = state.sceneInspector?.type === 'patient' && state.sceneInspector.id === journey.journey_id ? (journey.display_name || journey.patient_id) : (journey.patient_id || journey.display_name);
    const stage = element.querySelector('.patient-stage'); if (stage) stage.textContent = `${journey.patient_id} · ${shortTaskLabel(journey.current_stage, 14)}`;
    const dot = element.querySelector('.patient-status-dot'); if (dot) dot.setAttribute('fill', journey.status === 'completed' ? '#3d9876' : journey.status === 'waiting_approval' ? '#d39a43' : journey.status === 'error' ? '#c65e5a' : '#d18b53');
    const progressFill = element.querySelector('.patient-progress-fill'); if (progressFill) progressFill.setAttribute('width', String(110 * Math.max(0,Math.min(100,Number(journey.progress||0))) / 100));
  }
  Object.keys(state.sceneActors).forEach(key => {
    if ((key.startsWith('agent:') && !agentKeys.has(key)) || (key.startsWith('patient:') && !patientKeys.has(key))) {
      state.sceneActors[key].trailElement?.remove();
      state.sceneActors[key].element.remove();
      delete state.sceneActors[key];
    }
  });
  renderSceneHud(snapshot, journeys, agents);
  renderSceneTeamRail(agents);
  renderScenePatientRail(journeys);
  renderSceneCommunications(snapshot,agents);
  const urgentPatientActive=journeys.some(item=>item.visit_type==='Urgencias' && !['completed','error','paused'].includes(item.status));
  sceneIsoStaticLayer?.querySelector('.iso-ambulance')?.classList.toggle('is-arrival',urgentPatientActive);
  tickHospitalScene(0);
  renderSceneFocusLayer();
  renderSceneEventStrip(snapshot);
  const focusZone = focusZoneFromStep(snapshot.simulation?.current_step || '');
  if (state.sceneAutoFollow && focusZone && focusZone !== state.sceneFollowZone) setSceneFocus(focusZone);
  renderSceneInspector(snapshot);
  applySceneFilters();
  const step = String(snapshot.simulation?.current_step || '').toLowerCase();
  const artifacts = [];
  if (step.includes('muestra') || step.includes('laboratorio') || step.includes('analítica')) artifacts.push({key:'sample',kind:'sample',label:'MUESTRA',target:step.includes('procesamiento') ? {x:1080,y:260} : {x:455,y:680}});
  if (step.includes('farmacia') || step.includes('dispensación') || step.includes('auditoría') || step.includes('autorización')) artifacts.push({key:'medication',kind:'medication',label:'MEDICACIÓN',target:step.includes('farmacia') ? {x:1390,y:260} : {x:455,y:680}});
  const artifactKeys = new Set();
  artifacts.forEach(item => {
    const key = `artifact:${item.key}`; artifactKeys.add(key);
    const element = ensureSceneActor(sceneArtifactLayer, key, sceneArtifactMarkup(item.key,item.kind,item.label));
    syncSceneActorPosition(key, element, item.target, {zone:step.includes('farmacia')?'farmacia':'laboratorio',kind:'artifact',initialZone:'hospitalizacion',initialPosition:{x:350,y:680}});
    element.classList.toggle('is-active', item.key === 'sample' ? step.includes('procesamiento') : step.includes('farmacia'));
  });
  Object.keys(state.sceneActors).forEach(key => {
    if (key.startsWith('artifact:') && !artifactKeys.has(key)) {
      state.sceneActors[key].trailElement?.remove();
      state.sceneActors[key].element.remove();
      delete state.sceneActors[key];
    }
  });
}
function renderSceneFocusLayer() {
  if (!sceneFocusLayer) return;
  const selection = state.sceneInspector;
  if (!selection || !['agent','patient'].includes(selection.type)) { sceneFocusLayer.innerHTML = ''; return; }
  const actor = state.sceneActors[`${selection.type}:${selection.id}`];
  if (!actor) { sceneFocusLayer.innerHTML = ''; return; }
  const color = selection.type === 'agent' ? (agentColors[selection.id] || '#3f9a8d') : '#d18b56';
  let ring = sceneFocusLayer.querySelector('.scene-selected-ring');
  if (!ring) {
    sceneFocusLayer.innerHTML = '<path class="scene-selected-route"/><circle class="scene-selected-ring" r="58"/>';
    ring = sceneFocusLayer.querySelector('.scene-selected-ring');
  }
  const actorPoint = state.sceneProjection === 'isometric' ? projectIsoPoint(actor) : actor;
  ring.setAttribute('cx',actorPoint.x.toFixed(1));
  ring.setAttribute('cy',(actorPoint.y-(state.sceneProjection === 'isometric' ? 12 : 18)).toFixed(1));
  ring.style.setProperty('--selection-color',color);
  const routeElement = sceneFocusLayer.querySelector('.scene-selected-route');
  const routePoints = [{x:actor.x,y:actor.y},...(actor.path || []).slice(actor.pathIndex || 0)].map(point => state.sceneProjection === 'isometric' ? projectIsoPoint(point) : point);
  if (routePoints.length > 1) {
    routeElement.setAttribute('d',routePoints.map((point,index)=>`${index?'L':'M'}${point.x.toFixed(1)} ${point.y.toFixed(1)}`).join(' '));
    routeElement.style.display = '';
    routeElement.style.setProperty('--selection-color',color);
  } else {
    routeElement.removeAttribute('d');
    routeElement.style.display = 'none';
  }
}

function updateSceneTrail(key, actor) {
  if (!sceneTrailLayer) return;
  const moving = actor.path && actor.pathIndex < actor.path.length;
  if (!moving) {
    if (actor.trailElement) { actor.trailElement.remove(); actor.trailElement = null; }
    return;
  }
  if (!actor.trailElement) {
    actor.trailElement = document.createElementNS(SVG_NS,'path');
    actor.trailElement.classList.add('scene-trail',`scene-trail-${actor.kind}`);
    actor.trailElement.dataset.trailKey = key;
    sceneTrailLayer.appendChild(actor.trailElement);
  }
  const remaining = [{x:actor.x,y:actor.y},...actor.path.slice(actor.pathIndex)].map(point => state.sceneProjection === 'isometric' ? projectIsoPoint(point) : point);
  const d = remaining.map((point,index) => `${index?'L':'M'}${point.x.toFixed(1)} ${point.y.toFixed(1)}`).join(' ');
  actor.trailElement.setAttribute('d',d);
  if (actor.kind === 'agent') actor.trailElement.style.setProperty('--trail-color',agentColors[key.slice(6)] || '#478f99');
  else actor.trailElement.style.setProperty('--trail-color',actor.kind === 'patient' ? '#d18b56' : '#70a8b8');
}
function tickHospitalScene(deltaMs=16.667) {
  const frameScale = Math.max(0,Math.min(3,Number(deltaMs || 16.667)/16.667));
  Object.entries(state.sceneActors).forEach(([key,actor]) => {
    if (!state.sceneMotionPaused && actor.path && actor.pathIndex < actor.path.length) {
      const waypoint = actor.path[actor.pathIndex];
      const dx = waypoint.x - actor.x;
      const dy = waypoint.y - actor.y;
      const distance = Math.hypot(dx,dy);
      const baseSpeed = actor.kind === 'patient' ? 2.45 : actor.kind === 'agent' ? 3.0 : 3.8;
      const speed = baseSpeed * frameScale;
      if (distance <= speed + .6) {
        actor.x = waypoint.x;
        actor.y = waypoint.y;
        actor.pathIndex += 1;
      } else if (distance > 0) {
        actor.x += (dx / distance) * speed;
        actor.y += (dy / distance) * speed;
      }
      actor.element.classList.add('is-walking');
      if (actor.kind === 'artifact') actor.element.classList.add('is-moving');
    }
    const moving = actor.path && actor.pathIndex < actor.path.length;
    if (!moving) {
      actor.x = actor.targetX;
      actor.y = actor.targetY;
      actor.zone = actor.targetZone || actor.zone;
      actor.element.classList.remove('is-walking');
      if (actor.kind === 'artifact') actor.element.classList.remove('is-moving');
      if (actor.kind === 'patient') {
        const resting = actor.zone === 'hospitalizacion' || actor.zone === 'consultas' || actor.zone === 'farmacia';
        actor.element.classList.toggle('is-resting',resting);
      }
    }
    const projected = state.sceneProjection === 'isometric' ? projectIsoPoint(actor) : actor;
    const scale = state.sceneProjection === 'isometric'
      ? (actor.kind === 'agent' ? .92 : actor.kind === 'patient' ? .86 : .82)
      : (actor.kind === 'agent' ? 1.26 : actor.kind === 'patient' ? 1.16 : 1);
    actor.element.setAttribute('transform',`translate(${projected.x.toFixed(2)} ${projected.y.toFixed(2)}) scale(${scale})`);
    updateSceneTrail(key,actor);
  });
  renderSceneFocusLayer();
}
function animateSceneCameraTo(target,duration=700) {
  const from={...(state.sceneViewBox || sceneViewBox)};
  const ratio=sceneViewBox.width/sceneViewBox.height;
  const width=Math.max(sceneViewBox.width/2.4,Math.min(sceneViewBox.width,Number(target.width)||sceneViewBox.width));
  const height=width/ratio;
  const x=Math.max(0,Math.min(sceneViewBox.width-width,Number(target.x)||0));
  const y=Math.max(0,Math.min(sceneViewBox.height-height,Number(target.y)||0));
  state.sceneCameraTween={from,to:{x,y,width,height},started:performance.now(),duration:Math.max(180,duration)};
}
function tickSceneCameraTween(timestamp=performance.now()) {
  const tween=state.sceneCameraTween;
  if (!tween) return;
  const raw=Math.max(0,Math.min(1,(timestamp-tween.started)/tween.duration));
  const eased=raw<.5?4*raw*raw*raw:1-Math.pow(-2*raw+2,3)/2;
  const lerp=(a,b)=>a+(b-a)*eased;
  setSceneViewBox(lerp(tween.from.x,tween.to.x),lerp(tween.from.y,tween.to.y),lerp(tween.from.width,tween.to.width),lerp(tween.from.height,tween.to.height));
  if (raw>=1) state.sceneCameraTween=null;
}
function setSceneProjection(projection,render=true) {
  const next=projection==='isometric'?'isometric':'plan';
  state.sceneProjection=next;
  hospitalScene?.classList.toggle('isometric-mode',next==='isometric');
  if (sceneStaticLayer) sceneStaticLayer.style.display=next==='isometric'?'none':'';
  if (sceneRouteLayer) sceneRouteLayer.style.display=next==='isometric'?'none':'';
  if (sceneIsoStaticLayer) sceneIsoStaticLayer.style.display=next==='isometric'?'':'none';
  if (sceneIsoRouteLayer) sceneIsoRouteLayer.style.display=next==='isometric'?'':'none';
  const button=$('scene-projection-toggle');
  if (button) {
    button.classList.toggle('active',next==='isometric');
    button.setAttribute('aria-pressed',String(next==='isometric'));
    button.textContent=next==='isometric'?'Vista 2.5D':'Plano 2D';
  }
  $('scene-minimap')?.classList.toggle('is-isometric',next==='isometric');
  const minimapLabel=$('scene-minimap')?.querySelector('span');
  if (minimapLabel) minimapLabel.textContent=next==='isometric'?'VISTA 2.5D':'VISTA GENERAL';
  state.sceneCameraTween=null;
  if (next==='isometric') setSceneViewBox(135,79,1330,781);
  else setSceneViewBox(0,0,sceneViewBox.width,sceneViewBox.height);
  tickHospitalScene(0);
  if (render && state.snapshot) renderHospitalScene(state.snapshot);
}

function setSceneViewBox(x,y,width,height) {
  if (!hospitalScene) return;
  const ratio = sceneViewBox.width / sceneViewBox.height;
  const minWidth = sceneViewBox.width / 2.4;
  width = Math.max(minWidth,Math.min(sceneViewBox.width,Number(width) || sceneViewBox.width));
  height = width / ratio;
  x = Math.max(0,Math.min(sceneViewBox.width-width,Number(x) || 0));
  y = Math.max(0,Math.min(sceneViewBox.height-height,Number(y) || 0));
  state.sceneViewBox = {x,y,width,height};
  state.sceneZoom = sceneViewBox.width / width;
  hospitalScene.setAttribute('viewBox',`${x.toFixed(2)} ${y.toFixed(2)} ${width.toFixed(2)} ${height.toFixed(2)}`);
  updateSceneCameraUI();
}
function setSceneZoom(zoom) {
  state.sceneCameraTween=null;
  const targetZoom = Math.max(1,Math.min(2.4,Number(zoom) || 1));
  if (targetZoom <= 1.001) {
    state.sceneFollowZone = null;
    setSceneViewBox(0,0,sceneViewBox.width,sceneViewBox.height);
    return;
  }
  const current = state.sceneViewBox || sceneViewBox;
  const width = sceneViewBox.width / targetZoom;
  const height = width * sceneViewBox.height / sceneViewBox.width;
  const centerX = current.x + current.width/2;
  const centerY = current.y + current.height/2;
  setSceneViewBox(centerX-width/2,centerY-height/2,width,height);
}
function updateSceneCameraUI() {
  const view = state.sceneViewBox || sceneViewBox;
  const level = $('scene-zoom-level');
  if (level) level.textContent = `${Math.round(state.sceneZoom*100)}%`;
  if (sceneMinimapWindow) {
    sceneMinimapWindow.setAttribute('x',String(view.x));
    sceneMinimapWindow.setAttribute('y',String(view.y));
    sceneMinimapWindow.setAttribute('width',String(view.width));
    sceneMinimapWindow.setAttribute('height',String(view.height));
  }
  const zoomIn = $('scene-zoom-in'), zoomOut = $('scene-zoom-out');
  if (zoomIn) zoomIn.disabled = state.sceneZoom >= 2.39;
  if (zoomOut) zoomOut.disabled = state.sceneZoom <= 1.001;
}
function sceneSvgPoint(clientX,clientY) {
  if (!hospitalScene || !hospitalScene.getScreenCTM) return null;
  const matrix = hospitalScene.getScreenCTM();
  if (!matrix) return null;
  const point = hospitalScene.createSVGPoint();
  point.x = clientX; point.y = clientY;
  return point.matrixTransform(matrix.inverse());
}
function zoomSceneAround(point,factor) {
  const current = state.sceneViewBox || sceneViewBox;
  const nextWidth = Math.max(sceneViewBox.width/2.4,Math.min(sceneViewBox.width,current.width/factor));
  const scale = nextWidth/current.width;
  const nextX = point.x - (point.x-current.x)*scale;
  const nextY = point.y - (point.y-current.y)*scale;
  state.sceneAutoFollow = false;
  state.sceneFollowZone = null;
  updateSceneFollowButton();
  setSceneViewBox(nextX,nextY,nextWidth,nextWidth*sceneViewBox.height/sceneViewBox.width);
}
function zoomSceneAtPointer(event) {
  event.preventDefault();
  const point = sceneSvgPoint(event.clientX,event.clientY);
  if (!point) return;
  zoomSceneAround(point,event.deltaY < 0 ? 1.12 : 1/1.12);
}
function startScenePan(event) {
  if (event.button !== 0 || !hospitalScene) return;
  state.sceneCameraTween=null;
  state.scenePointer = {id:event.pointerId,startX:event.clientX,startY:event.clientY,view:{...(state.sceneViewBox || sceneViewBox)},moved:false};
}
function moveScenePan(event) {
  const drag = state.scenePointer;
  if (!drag || drag.id !== event.pointerId) return;
  const dx = event.clientX-drag.startX, dy = event.clientY-drag.startY;
  if (!drag.moved && Math.hypot(dx,dy) < 4) return;
  drag.moved = true;
  const rect = hospitalScene.getBoundingClientRect();
  const scaleX = drag.view.width/Math.max(1,rect.width);
  const scaleY = drag.view.height/Math.max(1,rect.height);
  setSceneViewBox(drag.view.x-dx*scaleX,drag.view.y-dy*scaleY,drag.view.width,drag.view.height);
  hospitalScene.classList.add('is-panning');
  state.sceneAutoFollow = false; state.sceneFollowZone = null; updateSceneFollowButton();
}
function endScenePan(event) {
  const drag = state.scenePointer;
  if (!drag || (event && drag.id !== event.pointerId)) return;
  state.scenePointer = null;
  hospitalScene?.classList.remove('is-panning');
  if (drag.moved) {
    state.sceneSuppressClick = true;
    setTimeout(() => { state.sceneSuppressClick = false; },0);
  }
}
function centerSceneSelection() {
  const selection = state.sceneInspector;
  if (!selection) { toast('Selecciona primero un área, agente o paciente del plano.'); return; }
  if (selection.type === 'zone') { setSceneFocus(selection.id); return; }
  const key = `${selection.type}:${selection.id}`;
  const actor = state.sceneActors[key];
  let point = actor ? {x:actor.x,y:actor.y} : null;
  if (!point && selection.type === 'agent') {
    const agent = (state.snapshot?.agents || []).find(item => item.id === selection.id);
    if (agent) point = sceneAnchorForAgent(agent);
  }
  if (!point && selection.type === 'patient') {
    const journey = currentPatientJourneys(state.snapshot || {}).find(item => item.journey_id === selection.id);
    if (journey) point = sceneAnchorForPatient(journey.location,0);
  }
  if (!point && selection.type === 'bed') {
    const bedElement = [...(sceneStaticLayer?.querySelectorAll('.scene-bed') || []), ...(sceneIsoStaticLayer?.querySelectorAll('.scene-bed') || [])].find(item => item.dataset.bedSlot === selection.id);
    if (bedElement) {
      const box = bedElement.getBBox();
      point = {x:box.x+box.width/2,y:box.y+box.height/2};
    }
  }
  if (!point) return;
  if (state.sceneProjection === 'isometric') point=projectIsoPoint(point);
  const width = sceneViewBox.width/1.62;
  const height = width*sceneViewBox.height/sceneViewBox.width;
  animateSceneCameraTo({x:point.x-width/2,y:point.y-height/2,width,height},650);
}
function setSceneMotionPaused(paused) {
  state.sceneMotionPaused = !!paused;
  hospitalScene?.classList.toggle('motion-paused',state.sceneMotionPaused);
  const button = $('scene-motion-toggle');
  if (button) {
    button.textContent = state.sceneMotionPaused ? 'Reanudar animación' : 'Pausar animación';
    button.setAttribute('aria-pressed',String(state.sceneMotionPaused));
    button.title = state.sceneMotionPaused ? 'Reanudar el movimiento visual. El backend nunca se detiene.' : 'Pausar solo el movimiento visual; el backend continúa funcionando.';
  }
}
function setSceneFocus(zone) {
  const bounds={
    admisiones:{x:55,y:125,w:250,h:235},urgencias:{x:325,y:125,w:285,h:235},consultas:{x:630,y:125,w:290,h:235},
    laboratorio:{x:940,y:125,w:270,h:235},farmacia:{x:1230,y:125,w:315,h:235},hospitalizacion:{x:55,y:500,w:570,h:355},
    enfermeria:{x:645,y:500,w:285,h:355},interoperabilidad:{x:950,y:500,w:270,h:165},calidad:{x:1240,y:500,w:305,h:165},
    reuniones:{x:950,y:700,w:270,h:155},direccion:{x:1240,y:700,w:305,h:155}
  }[zone];
  if (!bounds || !hospitalScene) return;
  let centerX,centerY,width;
  if (state.sceneProjection === 'isometric') {
    const points=[
      projectIsoPoint({x:bounds.x,y:bounds.y}),projectIsoPoint({x:bounds.x+bounds.w,y:bounds.y}),
      projectIsoPoint({x:bounds.x+bounds.w,y:bounds.y+bounds.h}),projectIsoPoint({x:bounds.x,y:bounds.y+bounds.h})
    ];
    const minX=Math.min(...points.map(p=>p.x)),maxX=Math.max(...points.map(p=>p.x));
    const minY=Math.min(...points.map(p=>p.y)),maxY=Math.max(...points.map(p=>p.y));
    centerX=(minX+maxX)/2; centerY=(minY+maxY)/2;
    width=Math.min(sceneViewBox.width,Math.max(620,(maxX-minX)+210));
  } else {
    const padding=66;
    width=Math.min(sceneViewBox.width,Math.max(700,bounds.w+padding*2));
    centerX=bounds.x+bounds.w/2; centerY=bounds.y+bounds.h/2;
  }
  const height=width*sceneViewBox.height/sceneViewBox.width;
  animateSceneCameraTo({x:centerX-width/2,y:centerY-height/2,width,height},760);
  state.sceneFollowZone=zone;
}

const sceneTourStops=['admisiones','urgencias','consultas','laboratorio','farmacia','hospitalizacion','enfermeria','interoperabilidad','calidad','reuniones','direccion'];
function updateSceneTourButton() {
  const button=$('scene-tour-toggle');
  if (!button) return;
  button.classList.toggle('active',state.sceneTourActive);
  button.setAttribute('aria-pressed',String(state.sceneTourActive));
  button.textContent=state.sceneTourActive?'Detener recorrido':'Recorrido guiado';
}
function stopSceneTour(showToast=false) {
  if (state.sceneTourTimer) { clearTimeout(state.sceneTourTimer); state.sceneTourTimer=null; }
  const wasActive=state.sceneTourActive;
  state.sceneTourActive=false;
  state.sceneTourIndex=0;
  updateSceneTourButton();
  if (wasActive && showToast) toast('Recorrido guiado detenido.');
}
function runSceneTourStep() {
  if (!state.sceneTourActive) return;
  if (state.sceneTourIndex>=sceneTourStops.length) {
    stopSceneTour(false);
    toast('Recorrido guiado completado.');
    return;
  }
  const zone=sceneTourStops[state.sceneTourIndex++];
  state.sceneSelectedZone=zone;
  setSceneFocus(zone);
  renderHospitalScene(state.snapshot || {});
  state.sceneTourTimer=setTimeout(runSceneTourStep,3400);
}
function toggleSceneTour() {
  if (state.sceneTourActive) { stopSceneTour(true); return; }
  if (!hospitalScene) return;
  setSceneProjection('isometric',true);
  toggleSceneImmersive(true);
  state.sceneAutoFollow=false;
  state.sceneFollowZone=null;
  updateSceneFollowButton();
  state.sceneTourActive=true;
  state.sceneTourIndex=0;
  updateSceneTourButton();
  runSceneTourStep();
  if (state.snapshot?.simulation?.status!=='running') toast('Recorrido visual iniciado. Para ver agentes y pacientes desplazándose, inicia también la simulación.');
}
$('scene-projection-toggle')?.addEventListener('click',()=>{ if(state.sceneTourActive) stopSceneTour(false); state.sceneAutoFollow=false; state.sceneFollowZone=null; updateSceneFollowButton(); setSceneProjection(state.sceneProjection==='isometric'?'plan':'isometric'); });
$('scene-tour-toggle')?.addEventListener('click',toggleSceneTour);

function toggleScenePresentation(force=null) {
  if (!scenePanel) return;
  const next=force===null?!state.scenePresentation:!!force;
  state.scenePresentation=next;
  scenePanel.classList.toggle('is-presentation',next);
  document.body.classList.toggle('hospital-presentation-mode',next);
  const button=$('scene-presentation-toggle');
  if (button) {
    button.textContent=next?'Salir de presentación':'Presentar hospital';
    button.setAttribute('aria-pressed',String(next));
  }
  if (next) {
    if (state.sceneTourActive) stopSceneTour(false);
    setSceneProjection('isometric',true);
    state.sceneAutoFollow=false;
    state.sceneFollowZone=null;
    updateSceneFollowButton();
    setSceneViewBox(135,79,1330,781);
  }
}

function animateHospitalScene(timestamp=performance.now()) {
  const delta = state.sceneLastFrame ? Math.min(50,timestamp-state.sceneLastFrame) : 16.667;
  state.sceneLastFrame = timestamp;
  if (state.activeView==='hospital' && $('view-hospital').classList.contains('technical') && !state.pageSuspended && document.visibilityState !== 'hidden') { tickSceneCameraTween(timestamp); tickHospitalScene(delta); }
  requestAnimationFrame(animateHospitalScene);
}

async function init(){
  setView('hospital');
  setDefaultAppointmentDates();
  updateConnectionStatus();
  await refresh();
  await loadAgentCatalog();
  await loadAgentKnowledge();
  await Promise.all([loadAgentSignals(), loadAgentEvaluation()]);
  await loadScenarios();
  connectWebSocket();
  startRealtimeLoops();
  buildHospitalStaticScene();
  buildHospitalIsoScene();
  setSceneProjection(state.sceneProjection,false);
  updateSceneCameraUI();
  setSceneMotionPaused(state.sceneMotionPaused);
  requestAnimationFrame(animateHospitalScene);
}
init();

for(const id of ['mapping-message-select','mapping-profile-select','diff-left','diff-right']){
  $(id).addEventListener('change',()=>{
    if(id.startsWith('diff')){
      $('diff-summary').textContent='Pulsa Comparar mensajes para actualizar las diferencias.';
      $('diff-results').replaceChildren();
    }else $('mapping-trace').textContent='Pulsa Analizar mensaje para actualizar el resultado.';
  });
}
