/* Illustrated ward. All activity comes from the same snapshot as the technical plan. */
(() => {
  const get=id=>document.getElementById(id), root=get('planta'), esc=x=>escapeHtml(x);
  const rooms=['Admisión','Consultas','Planta','Urgencias','Laboratorio','Farmacia','Sistemas e integración','Auditoría','Mi despacho'];
  const zones={entrada:0,admisiones:0,consultas:1,hospitalizacion:2,urgencias:3,laboratorio:4,farmacia:5,interoperabilidad:6,direccion:8};
  let floor='auto';
  const roles={
    ...Object.fromEntries(units.map((k,i)=>[k,[16+i,specialists[k][2]]])),
    welcome:[12,'Revisa la llegada y solicita una plaza.'],
    capacity:[13,'Busca una cama libre y avisa de saturación.'],
    porter:[14,'Entrega las muestras al laboratorio.'],
    records:[15,'Prepara la solicitud de cierre para Dirección.'],
    admissions:[0,'Registra ingresos y citas. Solicita permiso para cerrar el episodio y emitir el alta administrativa.'],
    doctor:[1,'Revisa el episodio, solicita pruebas y coordina la valoración con enfermería y laboratorio.'],
    nurse:[2,'Coordina los cuidados de planta y registra la recogida de la muestra para el laboratorio.'],
    supervisor:[3,'Reparte tareas, reúne las respuestas del equipo y presenta propuestas a Dirección.'],
    lab:[4,'Procesa la muestra simulada y comunica los resultados estructurados del hemograma.'],
    pharmacy:[5,'Comprueba existencias y registra la dispensación del pedido simulado.'],
    interop:[6,'Comprueba los mensajes HL7 y su relación con los recursos FHIR del episodio.'],
    it:[7,'Revisa incidencias técnicas y problemas de conectividad de los sistemas del hospital.'],
    auditor:[8,'Contrasta las evidencias del equipo y revisa la trazabilidad antes del cierre.']
  };
  const names={'SIM-URG-01':'U1','SIM-AMB-02':'C2','SIM-ING-03':'I3'};
  const sprites={'SIM-URG-01':10,'SIM-AMB-02':11,'SIM-ING-03':10};
  const portrait=n=>n>=16?areas.portrait(units[n-16]):n>=12?areas.portrait(["welcome","capacity","porter","records"][n-12]):`<i class="pportrait" style="background-position:${n%4*100/3}% ${Math.floor(n/4)*50}%"></i>`;
  const btn=(act,text,cls='')=>`<button class="${cls}" data-p="${esc(act)}">${text}</button>`;
  const clock=t=>t?new Date(t).toLocaleTimeString('es-ES'):'';
  const empty=t=>`<p class="pempty">${t}</p>`;
  const main=p=>p.journey_id.endsWith('-MAIN');
  const label=p=>main(p)?p.display_name:names[p.patient_id]+' · '+p.visit_type;
  const activity=a=>a.status==='idle'?'Disponible':a.status==='communicating'?
    (a.last_message||'Coordinando con el equipo'):a.task||statusLabels[a.status];
  const set=(id,html)=>{const el=get(id);if(el._html!==html){el.innerHTML=html;el._html=html}};
  let mode='live', latest, lastMail, lastFlow, filter='', positions={}, mailQueue=[], sending=false;
  function show(key) {
    mode=key;filter='';get('pinfo').scrollTop=0;
    if(latest) draw(latest);
    if(matchMedia('(max-width: 1100px)').matches) get('pinfo').parentElement.scrollIntoView({block:'nearest'});
  }
  let game, snapshot, loading;
  const toggle3=async on=>{
    get('plegacy').textContent=on?'Vista ilustrada':'Hospital 3D';
    get('plegacy').setAttribute('aria-pressed',String(on));
    get('doll').hidden=!on;
    root.classList.toggle('playing3',on);
    if(!on){root.classList.remove('wide3');game?.hide();return}
    try{
      loading??=import('/static/mini/game.js');
      const mod=await loading;
      game??=mod.start(()=>{toggle3(false);toast('El navegador ha detenido WebGL. Puedes continuar en la vista ilustrada.')});
      if(!get('doll').hidden && snapshot)game.update(snapshot);
    }catch(error){
      console.error(error);toggle3(false);toast('No se pudo iniciar el hospital 3D. Comprueba WebGL 2 y la aceleración gráfica.','error')
    }
  };
  get('plegacy').onclick=()=>toggle3(get('doll').hidden);
  toggle3(true);
  root.addEventListener('click',ev=>{
    const b=ev.target.closest('[data-p]'); if(!b||!latest)return;
    const k=b.dataset.p, id=k.slice(2);
    if(k.startsWith('h:')){areas.clear('message-list');state.selectedMessage=id;setView('hl7');renderMessages(latest.messages);return}
    if(k.startsWith('r:')){areas.clear('resource-list');state.selectedResource=id;setView('fhir');renderResources(latest.resources);return}
    if(k.startsWith('f:')){filter=id;get('pinfo').scrollTop=0;draw(latest);return}
    if(k.startsWith('y:')||k.startsWith('n:')){
      if(!latest.approvals.some(a=>a.id===id&&a.status==='pending'))return;
      if(k[0]==='y'&&!confirm('¿Autorizar el cierre administrativo simulado y emitir el alta?'))return;
      submitApproval(id,k[0]==='y'?'approve':'reject');return
    }
    show(k);
  });
  function animateMail(){
    if(sending)return;
    while(mailQueue.length){
      const m=mailQueue.shift(), a=positions[m.sender], b=positions[m.recipient];
      if(!a||!b||a===b||!root.offsetWidth||matchMedia('(prefers-reduced-motion: reduce)').matches)continue;
      const path=`M${a.x} ${a.y} Q${(a.x+b.x)/2} ${Math.max(12,Math.min(a.y,b.y)-72)} ${b.x} ${b.y}`;
      get('pmail').innerHTML=`<path d="${path}" fill="none" stroke="#fff9df" stroke-dasharray="6 6" stroke-width="4"/><g><rect x="-15" y="-10" width="30" height="20" rx="4" fill="white" stroke="#286354" stroke-width="2"/><path d="M-14 -8L0 2 14 -8" fill="none" stroke="#286354" stroke-width="2"/><animateMotion dur=".95s" fill="freeze" path="${path}"/></g>`;
      sending=true;
      setTimeout(()=>{get('pmail').replaceChildren();sending=false;animateMail()},980);
      break;
    }
  }
  root.querySelectorAll('[data-floor]').forEach(b=>b.onclick=()=>{
    floor=b.dataset.floor;
    if(latest)draw(latest)
  });
  window.followCase=()=>{floor='auto'};
  function map(agents,patients,visits,pending,messages,frame){
    const levelOf=id=>1+Math.floor(units.indexOf(id)/9);
    const level=floor==='auto'?levelOf(patients[0]?.location):Number(floor),upper=level>0;
    get('pmap').classList.toggle('third',level===2);
    const labels=upper?units.slice((level-1)*9,level*9).map(k=>specialists[k][1]):rooms;
    const index=place=>upper?units.indexOf(place)%9:zones[place]??6;
    get('pmap').classList.toggle('upstairs',upper);
    root.querySelectorAll('[data-floor]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.floor==='auto'?floor==='auto':b.dataset.floor===String(level))));
    snapshot={level,labels,follow:floor==='auto',frame,messages,
      staff:agents.map(a=>({...a,task:activity(a),art:roles[a.id]?.[0]??8,
        asked:visits.some(v=>v.agent_id===a.id)||pending.some(v=>v.requested_by?.split(' ·')[0]===a.name)})),
      patients:patients.filter(p=>(p.dynamic||p.status!=='queued')&&!['completed','scheduled'].includes(p.status)&&p.location!=='salida')
        .map(p=>({...p,name:p.name||p.label||(main(p)?'Alex':names[p.patient_id]),art:p.art??sprites[p.patient_id]??9})),
      units,zones};
    if(game&&!get('doll').hidden)game.update(snapshot);
    agents=agents.filter(a=>levelOf(a.id)===level);
    patients=patients.filter(p=>levelOf(p.location)===level);
    const people=agents.map(a=>{
      let room=upper?index(a.id):index(a.location);
      if(['auditor','records'].includes(a.id)&&room===6)room=7;
      if(a.id==='doctor'&&a.status==='idle')room=1;
      const asked=visits.some(v=>v.agent_id===a.id)||pending.some(v=>v.requested_by?.split(' ·')[0]===a.name);
      if(asked&&!upper)room=8;
      return {id:'a:'+a.id,room,name:a.name,art:roles[a.id]?.[0]??8,task:activity(a),busy:a.status!=='idle',asked};
    });
    const grouped=new Map();
    for(const p of patients.filter(p=>(p.dynamic||p.status!=='queued')&&p.status!=='completed'&&p.status!=='scheduled'&&p.location!=='salida')){
      const room=p.dynamic?index(p.location):p.journey_id;
      if(!grouped.has(room))grouped.set(room,[]);
      grouped.get(room).push(p)
    }
    for(const group of grouped.values()){
      const p=group[0],others=group.slice(1);
      people.push({
      id:'p:'+p.journey_id,room:index(p.location),name:p.label||(main(p)?'Alex':names[p.patient_id]),art:p.art??sprites[p.patient_id]??9,task:p.current_stage,patient:true,
        focus:p.focus,extra:others.length,others:others.map(x=>x.name).join(', ')
      })
    }
    positions={};
    const layer=get('pactors');
    for(const node of [...layer.children])if(!people.some(p=>p.id===node.dataset.p))node.remove();
    rooms.forEach((room,i)=>{
      const group=people.filter(p=>p.room===i);
      group.forEach((p,j)=>{
        let node=[...layer.children].find(n=>n.dataset.p===p.id);
        if(!node){node=document.createElement('button');node.dataset.p=p.id;layer.append(node)}
        const x=i%3*300+150+(j-(group.length-1)/2)*Math.min(110,287/group.length), y=Math.floor(i/3)*200+127;
        if(!p.patient)positions[p.name]={x,y};
        node.className='pactor'+(p.busy?' busy':'')+(p.asked?' asked':'')+(p.patient?' patient':'')+(p.focus?' focused':'')+(mode===p.id?' chosen':'');
        node.style.left=x/9+'%';node.style.top=y/6+'%';node.style.width=Math.min(11,30/group.length)+'%';
        node.title=p.name+' · '+p.task+(p.extra?' · También aquí · '+p.others:'');
        const html=portrait(p.art)+`<b>${p.asked?'! ':p.busy?'● ':''}${esc(p.name)}${p.extra?' +'+p.extra:''}</b>`;
        if(node._html!==html){node.innerHTML=html;node._html=html}
      });
    });
    set('prooms',labels.map((r,i)=>`<div>${!upper&&i===8?btn('desk',r+(pending.length+visits.length?' • '+(pending.length+visits.length):'')):`<span>${r}</span>`}</div>`).join(''));
    if(lastMail!==undefined){
      const index=messages.findIndex(m=>m.id===lastMail);
      mailQueue=mailQueue.concat(messages.slice(index+1)).slice(-5);
    }
    lastMail=messages.at(-1)?.id??null; animateMail();
  }
  function journal(s,agent){
    const events=(s.ward_history?.entries||[...s.events].reverse()).filter(e=>!['agent_message','communication'].includes(e.category)&&(!agent||e.agent_id===agent.id));
    const mail=[...s.agent_messages].reverse().filter(m=>!agent||[m.sender,m.recipient].includes(agent.name)).map(m=>({
      timestamp:m.timestamp,workflow_id:m.workflow_id,title:m.sender+' → '+m.recipient,detail:m.body,category:'mail'
    }));
    return [...events,...mail].sort((a,b)=>b.timestamp.localeCompare(a.timestamp)).filter(e=>!filter||(filter==='mail')===(e.category==='mail')).map(e=>
      `<article><small>${clock(e.timestamp)} · ${esc(e.workflow_id||'Hospital')}</small><strong>${esc(e.title)}</strong><p>${esc(e.detail)}</p></article>`).join('')||empty('Sin actividad registrada en esta selección.');
  }
  const stages=[[12,'Registro'],[30,'Ingreso'],[40,'Petición de analítica'],[52,'Recogida de muestra'],[64,'Procesamiento'],[76,'Dispensación'],[88,'Auditoría'],[94,'Decisión de Dirección'],[100,'Salida si se autoriza']];
  function explain(p){
    if(p.status==='paused')return 'Dirección ha rechazado el cierre. El episodio sigue abierto.';
    if(p.status==='error')return 'El circuito se ha interrumpido. Consulta el diario para revisar el motivo.';
    return ({
      3:'Alex llega al hospital. Admisión prepara el registro.',
      12:'Lucía comprueba los datos de Alex y prepara el ingreso.',
      30:'Alex ya tiene cama. El equipo continúa las gestiones mientras permanece en planta.',
      40:'La médica pide un hemograma. La petición se comunica al laboratorio.',
      52:'Marcos recoge la muestra en planta. Alex permanece en su cama.',
      64:'Irene procesa la muestra en el laboratorio. Alex espera en planta.',
      76:'Farmacia comprueba las existencias antes de registrar la dispensación.',
      88:'Nora y Álex, el auditor, revisan los mensajes y los recursos del episodio.',
      94:'El alta necesita tu autorización. Revisa la solicitud de Lucía en Mi despacho.',
      100:'El episodio está cerrado. Puedes consultar el alta y el historial de Alex.'
    })[p.progress]||'';
  }
  function draw(s){
    latest=s;
    if(window.turno?.draw(s,map,set,roles,btn))return;
    const agents=s.agents||[], patients=currentPatientJourneys(s).sort((a,b)=>Number(main(b))-Number(main(a))||a.patient_id.localeCompare(b.patient_id));
    const alex=patients.find(main), flow=alex?.workflow_id;
    if(flow!==lastFlow){if(mode.startsWith('p:'))mode='live';lastFlow=flow;mailQueue=[];lastMail=undefined}
    const pending=s.approvals.filter(a=>a.status==='pending'), visits=s.office_visits.filter(v=>['pending','replied'].includes(v.status));
    const count=pending.length+visits.length;
    const busy=agents.filter(a=>a.status!=='idle'), mail=s.agent_messages||[], last=mail.at(-1);
    const messages=flow?s.messages.filter(m=>m.workflow_id===flow):[];
    const working=busy.find(a=>a.status==='working')||busy[0];
    set('pstatus',esc(get('simulation-status').textContent));
    set('pdesk','Mi despacho'+(count?' · '+count:''));get('pdesk').classList.toggle('urgent',!!count);
    map(agents,patients,visits,pending,mail);
    set('pcaption',count?btn('desk',`<strong>Te esperan en el despacho</strong> · ${esc(pending[0]?.requested_by||visits[0]?.agent_name)} → Revisar`):working?btn('a:'+working.id,`<strong>${esc(working.name)}</strong> · ${esc(activity(working))}`):'Selecciona un personaje para ver su función y su historial. <b>Verde · equipo　 Naranja · pacientes</b>');
    const selected=agents.find(a=>'a:'+a.id===mode), patient=patients.find(p=>'p:'+p.journey_id===mode);
    root.querySelectorAll('.ptabs button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.p===(selected?'team':patient?'live':mode)));
    const person=a=>btn('a:'+a.id,portrait(roles[a.id]?.[0]??8)+`<span><strong>${esc(a.name)} · ${esc(a.role)}</strong><small>${esc(activity(a))}</small></span>`,'prow');
    const summary=p=>`<strong>${esc(label(p))} · ${p.progress}%</strong><progress max="100" value="${p.progress}"></progress><p>${esc(p.current_stage)}</p>`;
    let info='';
    if(mode==='desk'){
      info='<h2>Mi despacho</h2>'+pending.map(a=>`<article><small>${esc(a.requested_by)} · ${clock(a.timestamp)}</small><strong>${esc(a.title)}</strong><p>${esc(a.description)}</p>${btn('y:'+a.id,'Autorizar','pgo')} ${btn('n:'+a.id,'Rechazar','pno')}</article>`).join('')+
        visits.map(v=>`<article><strong>${esc(v.agent_name)} · ${esc(v.subject)}</strong><p>${esc(v.body)}</p></article>`).join('')+
        (!count?empty('No hay consultas pendientes. Aquí recibirás las dudas del equipo y la solicitud de cierre de Alex.'):'')+
        '<button class="pgo" data-goto="office">Conversaciones y decisiones ↗</button>'+
        s.approvals.filter(a=>a.status!=='pending').map(a=>`<article>${esc(a.title)} · ${a.status==='approved'?'Autorizado':'Rechazado'}<p>${esc(a.comment)}</p></article>`).join('');
    }else if(mode==='team')info=agents.map(person).join('');
    else if(selected||mode==='log'){
      info=(selected?btn('team','← Equipo')+person(selected)+`<p>${esc(roles[selected.id]?.[1])}</p>`:'')+
        '<h2>Registro reciente</h2><div class="pfilters">'+[['','Todo'],['tasks','Acciones'],['mail','Mensajes']].map(([k,t])=>btn('f:'+k,t,filter===k?'pgo':'')).join('')+'</div><div id="plog">'+journal(s,selected)+'</div>';
    }else if(patient){
      const steps=(s.ward_history?.steps||[]).filter(t=>t.journey_id===patient.journey_id);
      const area=({entrada:'Entrada',salida:'Salida',hospitalizacion:'Planta',admisiones:'Admisión'})[patient.location]||rooms[zones[patient.location]]||patient.location;
      info=btn('live','← Turno')+'<h2>Recorrido · '+esc(area)+'</h2>'+summary(patient)+`<small>${esc(patient.patient_id)} · ${esc(patient.source)}</small>`+
        (main(patient)?'':empty('Recorrido visual sin mensajes HL7 ni recursos FHIR.'))+
        steps.map(t=>`<article><small>${clock(t.timestamp)} · ${t.progress}%</small><strong>${esc(t.stage)}</strong></article>`).join('')+
        (count&&main(patient)?btn('desk','Ir a mi despacho','pgo'):'');
    }else{
      const next=alex&&stages.find(([n])=>n>alex.progress);
      info=(count?btn('desk','Tienes consultas pendientes →','pno'):'')+
        (alex?'<h2>Episodio principal</h2>'+btn('p:'+alex.journey_id,summary(alex),'pcase')+'<p>'+explain(alex)+'</p>'+
        (next&&!['paused','error'].includes(alex.status)?`<p>Después · ${next[1]}</p>`:''):
        '<h2>Empieza el turno</h2><p>Elige una modalidad y pulsa Iniciar simulación.</p><ol><li>Sigue a un paciente por las plantas.</li><li>Abre sus mensajes HL7 y comprueba qué cambió en FHIR.</li><li>Decide el cierre en tu despacho.</li></ol>')+
        (busy.length?'<h2>En curso</h2>'+busy.map(person).join(''):'')+
        (last?`<h2>Último intercambio</h2><article><small>${clock(last.timestamp)} · ${esc(last.workflow_id)}</small><strong>${esc(last.sender)} → ${esc(last.recipient)}</strong><p>${esc(last.body)}</p></article>${btn('log','Ver diario →')}`:'')+
        (!busy.length&&!last?'<h2>Conoce al equipo</h2>'+agents.slice(0,2).map(person).join('')+btn('team','Ver los '+agents.length+' agentes →'):'')+
        `<p class="pempty">${s.runtime?.ollama_available?'Modelo local habilitado · '+esc(s.runtime.model):'Simulación por reglas · sin modelo local activo'}</p>`;
    }
    const scroll=get('pinfo').scrollTop;
    set('pinfo',info);get('pinfo').scrollTop=scroll;
    set('ppatients','<h2>Pacientes del turno</h2>'+(patients.length?'<div class="pcards">'+patients.map(p=>btn('p:'+p.journey_id,`<small>${main(p)?'HL7 + FHIR':'Solo recorrido'}</small>`+summary(p),'pcase'+(p===patient?' picked':''))).join('')+'</div>':empty('Al iniciar aparecerán el episodio de Alex y tres recorridos demostrativos.')));
    const links=s.ward_history?.links||[];
    set('ptrace','<h2>De HL7 a FHIR · Alex García</h2>'+(messages.length?messages.map(m=>{
      const linked=links.filter(r=>r.source_message_id===m.id);
      const rows=linked.filter(r=>!['Provenance','AuditEvent'].includes(r.resource_type));
      const extra=linked.length-rows.length;
      const what={'ADT^A01':'Ingreso','ADT^A03':'Alta','ORM^O01':'Petición','ORU^R01':'Resultados','RDE^O11':'Orden farmacéutica','RDS^O13':'Dispensación'}[m.message_type]||m.source;
      return `<div class="pline">${btn('h:'+m.id,`<strong>${esc(m.message_type)} · ${esc(what)}</strong><small>${clock(m.timestamp)} · ${esc(m.status)}</small>`)}<b>→</b><div>${rows.map(r=>btn('r:'+r.resource_type+'/'+r.resource_id,esc(r.resource_type)+(r.resource_type==='Observation'?' / '+esc(r.resource_id):'')+' · v'+r.version)).join('')||'Sin recursos asistenciales vinculados'}${extra?'<small>+ '+extra+' registros de procedencia y auditoría</small>':''}</div></div>`;
    }).join('')+empty('Cada versión corresponde al mensaje indicado. Al abrir un recurso verás su estado actual y el historial de versiones.'):empty('Aquí se enlazarán los mensajes del episodio con los recursos que generen.')));
  }
  window.renderWard=draw;
})();
