# Hospital 24/7 · v1.0

**Simulador hospitalario multiagente con HL7 v2 y FHIR R4.** Sigue a una persona desde su llegada, observa cómo se coordinan los servicios y revisa las decisiones que llegan a tu despacho. Cada episodio deja un historial de acciones, mensajes y recursos.

![Hospital virtual con una paciente en seguimiento oncológico](docs/hospital.webp)

## Explora el hospital en 3D

La vista inicial utiliza Three.js y WebGL 2. Pulsa una sala para acercarte, arrastra para desplazarte y mantén Mayús al arrastrar para girar la cámara. Usa **Seguir paciente** para cambiar de planta con la persona seleccionada. Los personajes reflejan la actividad del turno y los sobres representan comunicaciones entre agentes.

Puedes cambiar a **Vista ilustrada** en cualquier momento. Si WebGL 2 no está disponible, la aplicación selecciona esa vista automáticamente. Three.js está incluido en el proyecto con [su licencia MIT](frontend/mini/THREE-LICENSE.txt).

## Arranque local

Utiliza Python 3.11 o 3.12. La primera instalación descarga las dependencias y crea un entorno virtual y una configuración local.

- En Windows, ejecuta `run_windows.bat` con el lanzador `py` instalado.
- En macOS o Linux, ejecuta `bash run_local.sh`.

Abre [Hospital 24/7](http://127.0.0.1:8000). La API escucha en el puerto 8000 y el receptor MLLP en el 2575. Ambos utilizan la interfaz local de forma predeterminada. Puedes cambiar los puertos en `.env`.

## Prueba un caso en cinco minutos

1. En **Hospital virtual**, selecciona **Atención adaptativa**, una persona, semilla 41 y entrada por Atención primaria.
2. Elige **Estudio de un nódulo** y activa **Elegir los resultados simulados**. Inicia el turno.
3. En **HL7 y FHIR**, compara la cita SIU^S12 y el registro ambulatorio ADT^A04. Vuelve al hospital.
4. Escoge **Neoplasia confirmada**, **Persisten los síntomas** y un ciclo de cinco sesiones cuando aparezcan esas decisiones. Autoriza las primeras sesiones y prueba a interrumpir la siguiente. Compara el contador con el plan FHIR.
5. Revisa las solicitudes de **Mi despacho**. Para comparar, inicia otro turno con llegadas automáticas y resultados aleatorios.

## Cómo funciona

| Componente | Responsabilidad |
| --- | --- |
| Hospital virtual | Interfaz HTML, CSS y JavaScript con tres plantas, actividad por agente e historia de cada paciente. |
| Motor adaptativo | Python y FastAPI. El acceso, triaje, hallazgos, recursos y decisiones determinan el siguiente paso de la simulación. |
| Agentes | 31 perfiles. LangGraph coordina tareas con supervisión, revisión entre agentes y puntos de aprobación humana. Los agentes pueden consultar protocolos locales. |
| Interoperabilidad | Mensajes HL7 v2.5.1, transporte MLLP local, ACK/NACK, validación con hl7apy y recursos FHIR R4 relacionados. |
| Persistencia | SQLite conserva el turno, el historial y los puntos de reanudación. Los datos se generan localmente en backend/data. |

## IA opcional

El motor de recorridos usa reglas de simulación. Las tareas de agentes admiten un modelo local mediante Ollama. Puedes probar la aplicación sin instalarlo ni proporcionar claves de API.

- `AGENT_MODE=deterministic` ejecuta las tareas sin llamadas a un modelo.
- `AGENT_MODE=auto` intenta usar Ollama y admite ejecución determinista si no está disponible.
- Para ensayar el modelo configurado, instala Ollama, descarga el modelo con `ollama pull qwen3:1.7b` y comprueba que el servicio escucha en el puerto 11434. Reinicia la aplicación tras cambiar la configuración.

## Pruebas

Con el entorno virtual activado, ejecuta `python -m unittest discover -s tests`. Los casos cubren coordinación de agentes, recorridos, turnos, gestión de recursos, mensajería, persistencia y controles de interfaz.

## Alcance y licencia

Proyecto educativo con pacientes y tratamientos ficticios. Usa solo datos sintéticos. Las reglas no están validadas para decisiones clínicas. Mantén el servidor y el receptor MLLP en local. La interfaz requiere el backend de Python.

[Licencia MIT](LICENSE)
