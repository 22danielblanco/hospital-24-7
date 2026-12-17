window.turno=(()=>{
  const el=id=>document.getElementById(id), esc=x=>escapeHtml(x);
  let live,flow,selected,pendingFollow,agent='',cursor=null,timer,redraw,focusKey;
  const day=t=>t?new Date(t).toLocaleDateString('es-ES',{day:'numeric',month:'short',timeZone:'UTC'}):'';
  const name=k=>esc(agentNames[k]||k);
  const post=async(path,data)=>{
    try{
      await api('/api/shift/'+path,{method:'POST',body:JSON.stringify(data)});
      await refresh();return true
    }catch(e){toast(e.message,'error');return false}
  };
  const control=(action,speed=1)=>post('control',{action,speed,eid:selected});
  const stop=()=>{clearInterval(timer);timer=null};
  const action=(a,text)=>`<button data-t="${a}">${text}</button>`;
  for(const key of ['task-assignee','agent-participant-one','agent-participant-two','agent-knowledge-agent','agent-knowledge-import-agent']){
    const select=el(key);
    if(select)for(const id of units)select.add(new Option(specialists[id].slice(0,2).join(' · '),id));
    if(select)for(const label of ['welcome','capacity','porter','records'])
      select.add(new Option(({welcome:'Alma · Acogida',capacity:'Bruno · Camas',porter:'Leo · Transporte',records:'Vera · Documentación'})[label],label));
  }
  const storyMode=()=>el('longMode').value==='story';
  const adaptiveMode=()=>el('longMode').value==='adaptive';
  const randomMode=()=>adaptiveMode()||el('longMode').value==='random';
  el('portal').onchange=()=>el('prio').hidden=el('portal').value!=='urgencias';
  el('liveRate').innerHTML=el('rate').innerHTML;
  el('liveRate').onchange=e=>control(e.target.value);
  const hint=()=>adaptiveMode()?'El equipo decide tras cada informe. Las citas de seguimiento no consumen plazas de nuevas llegadas. Simulación educativa con datos ficticios.':randomMode()?'El turno fija el máximo. Llegan de 1 a 4 personas por grupo. Deja la semilla vacía para variar cada turno.':storyMode()?'Tres visitas por persona. Autoriza cada cierre para abrir la siguiente.':'Pulsa Iniciar para ver cómo se coordina el equipo.';
  el('longMode').onchange=()=>{
    for(const option of el('tsize').options)option.disabled=(!adaptiveMode()&&+option.value===1)||randomMode()&&!+option.value||storyMode()&&(+option.value>8||!+option.value);
    el('tsize').value=storyMode()?'4':adaptiveMode()?'6':'12';
    el('tsize').onchange();
    el('tintro').textContent=hint()
  };
  el('tsize').onchange=()=>{
    const n=+el('tsize').value;
    el('firstLabel').hidden=!n||storyMode()||randomMode();
    for(const id of ['rateLabel','patternLabel','seedLabel'])el(id).hidden=!randomMode();
    el('patternLabel').hidden=adaptiveMode()||!randomMode();
    el('complexLabel').hidden=!adaptiveMode();
    el('intake').hidden=!adaptiveMode();
    el('tfirst').lastElementChild.disabled=n>8;
    if(n>8&&!el('tfirst').value)el('tfirst').value='0'
  };
  el('longMode').onchange();
  el('tjump').onchange=e=>{selected=e.target.value;agent='';window.followCase();redraw();el('tside').scrollTop=0};
  el('ttrace').onclick=()=>el('ptrace').scrollIntoView({block:'start'});
  el('tspeed').onchange=e=>control('speed',+e.target.value);
  el('tpause').onclick=()=>control(live.paused?'play':'pause');
  el('tslider').oninput=e=>{stop();cursor=+e.target.value;redraw()};
  el('tlive').onclick=()=>{stop();cursor=null;redraw()};
  el('treplay').onclick=()=>{
    if(timer){stop();redraw();return}
    if(cursor===null||cursor>=live.tick)cursor=0;
    timer=setInterval(()=>{
      cursor++;
      if(cursor>=live.tick)stop();
      redraw()
    },1400/live.speed);
    redraw()
  };
  function office(){
    const c=live.cases.find(x=>x.eid===selected);
    el('tpatient').value=selected;
    const chat=live.chat.filter(q=>q.eid===selected).reverse();
    el('treplies').innerHTML=chat.map(q=>`<p><small>Paso ${q.tick} · Tú</small> ${esc(q.question)}<br><b>${name(q.agent)}</b> · ${esc(q.answer)}</p>`).join('');
    el('tdecision').innerHTML=`<b>${esc(c.name)} · ${esc(c.stage)}</b> ${decision(c)}`
  }
  function decision(c){
    if(cursor!==null)return '';
    if(c.status==='awaiting_result')return '<div class="simchoice"><strong>Elige el resultado ficticio</strong><small>Solo este caso está en espera.</small>'+c.options.map((x,i)=>action('result-'+i,esc(x))).join('')+'</div>';
    if(c.stage.startsWith('Sin camas'))return action('beds','Revisar camas');
    if(c.stage.startsWith('Sin stock'))return action('pharmacy','Revisar inventario');
    if(c.status==='paused')return action('reopen','Pedir nueva auditoría');
    if(c.status!=='waiting_approval')return '';
    return action('approve','Autorizar alta')+action('reject','Devolver a revisión')
  }
  el('tpatient').onchange=e=>{selected=e.target.value;agent='';redraw()};
  el('tform').onsubmit=async e=>{
    e.preventDefault();
    const input=el('tquestion'),button=e.target.querySelector('button');
    if(!input.value.trim()||button.disabled)return;
    button.disabled=true;
    const query=input.value;
    if(await post('question',{eid:selected,agent:el('tagent').value,question:query})&&input.value===query)input.value='';
    button.disabled=false
  };
  el('tchips').onclick=e=>{if(e.target.matches('button')){el('tquestion').value=e.target.textContent;el('tform').requestSubmit()}};
  document.addEventListener('click',e=>{
    if(!live?.cases)return;
    const b=e.target.closest('#planta [data-p], [data-t]');
    if(!b)return;
    const k=b.dataset.t||b.dataset.p;
    if(k.startsWith('h:')||k.startsWith('r:'))return;
    e.stopImmediatePropagation();
    if(k.startsWith('result-')){
      if(cursor===null){b.disabled=true;control(k).finally(()=>b.disabled=false)}
      return
    }
    if(k==='retry'||k==='retryAll'){
      if(cursor!==null)return;
      b.disabled=true;
      post('control',{action:'retry',eid:k==='retryAll'?'':selected}).finally(()=>b.disabled=false);
      return
    }
    if(k==='beds'||k==='pharmacy'){setView(k==='beds'?'operations':'pharmacy');return}
    if(['step','reopen','finish','group'].includes(k)){control(k);return}
    if(['approve','reject'].includes(k)){
      const c=live.cases.find(x=>x.eid===selected);
      if(k==='reject'||confirm('¿Autorizar el alta simulada de '+c.name+'?'))submitApproval(c.approval,k);
      return
    }
    if(k==='desk'){
      stop();cursor=null;redraw();el('tagent').value=agent||'records';setView('office','inbox');el('tchat').scrollIntoView({block:'nearest'});return
    }
    if(k.startsWith('p:')){selected=k.slice(2);agent='';window.followCase()}
    else if(k.startsWith('a:'))agent=k.slice(2);
    else if(k==='all')agent='';
    else return;
    redraw();el('tside').scrollTop=0;
    if(!b.closest('#tside,#story'))el('tside').scrollIntoView({block:'nearest'})
  },true);
  function draw(s,map,set,roles,btn){
    live=s.shift;
    const multi=!!live?.cases,active=multi&&(live.arrivals?.next!=null||live.cases.some(c=>c.status!=='completed'));
    el('inflow').hidden=!live?.arrivals;
    el('healthbar').hidden=!multi;
    const adaptive=live?.arrivals?.scenario==='adaptive';
    el('optionsQuestion').hidden=!adaptive;
    el('story').hidden=!live?.longitudinal&&!adaptive;
    el('tjump').hidden=el('ttrace').hidden=!multi;
    el('tside').hidden=el('tcontrols').hidden=el('tchat').hidden=!multi;
    el('tintro').hidden=multi;
    el('tconfig').hidden=active;
    el('planta').classList.toggle('multi',multi);
    if(!multi){el('tconfig').hidden=el('tintro').hidden=['running','waiting_approval'].includes(s.simulation.status);set('tintro',hint());stop();flow=null;return false}
    redraw=()=>draw(s,map,set,roles,btn);
    if(flow!==live.id){
      window.followCase();stop();cursor=null;agent='';flow=live.id;pendingFollow=null;selected=(adaptive?live.cases.filter(x=>x.pid===live.cases[0].pid).at(-1):live.cases[0]).eid;
      el('tpatient').innerHTML=live.cases.map(c=>`<option value="${c.eid}">${esc(c.name)}</option>`).join('');
      el('tjump').innerHTML=live.cases.map(c=>`<option value="${c.eid}">${esc(c.name+' · '+c.route)}</option>`).join('');
      el('tagent').innerHTML=s.agents.map(a=>`<option value="${a.id}">${esc(a.name+' · '+a.role)}</option>`).join('');
      el('tagent').value='records'
    }
    if(state.activeView==='office'&&cursor!==null){stop();cursor=null}
    const replay=cursor!==null,tick=cursor??live.tick,history=live.history.filter(r=>r.tick<=tick);
    const cases=live.cases.filter(c=>(c.born||0)<=tick).map(c=>({...c,index:0,kind:c.plan.includes('inpatient')?'E':c.kind,stage:'En espera',location:'entrada',status:'queued',progress:0,bed_id:null,...history.filter(r=>r.eid===c.eid).at(-1)}));
    const people=[...new Map(cases.map(x=>[x.pid,x])).values()];
    if(!cases.some(x=>x.eid===selected)){
      const old=live.cases.find(x=>x.eid===selected);
      selected=(people.find(x=>x.pid===old?.pid)||people[0]).eid
    }
    if(adaptive&&!replay&&flow===live.id&&pendingFollow===selected){
      const later=cases.find(x=>x.previous===selected);
      if(later){selected=later.eid;pendingFollow=null;agent='';window.followCase()}
    }
    const c=cases.find(x=>x.eid===selected),rows=history.filter(r=>r.eid===selected);
    pendingFollow=adaptive&&!replay&&c.status!=='completed'?selected:null;
    if(live.arrivals){
      const a=live.arrivals,groups=a.groups.filter(g=>g.tick<=tick);
      const opts=cases.map(x=>`<option value="${x.eid}">${esc(x.name)} · ${adaptive?'V'+x.visit+' · ':''}${esc(x.route)}</option>`).join('');
      set('tjump',opts);set('tpatient',opts);
      set('groupStats',`<strong>${people.length} de ${a.limit} ${a.limit===1?'paciente':'pacientes'} · ${groups.length} ${groups.length===1?"grupo":"grupos"}</strong><small>${replay?'Historial':a.next==null?'Entradas cerradas':'Próxima llegada en el paso '+a.next} · Semilla ${a.seed}</small>`);
      set('waves',groups.slice(-10).map(g=>`<button data-p="p:${g.ids[0]}" title="Paso ${g.tick} · ${g.ids.map(id=>esc(cases.find(x=>x.eid===id).name)).join(', ')}" style="height:${16+g.ids.length*6}px">${g.ids.length}</button>`).join(''));
      el('liveRate').value=a.rate;
      for(const node of el('inflow').querySelectorAll('select,[data-t]'))node.hidden=replay||a.next==null;
    }
    if(adaptive){
      const visits=cases.filter(x=>x.pid===c.pid);
      const dx=c.diagnosis?esc(c.diagnosis):'En estudio';
      const original=visits[0];
      const therapy=c.therapy?`<div class="txstrip"><strong>${esc(c.therapy)}</strong>${c.radiation?`<progress max="${c.radiation}" value="${c.delivered||0}" aria-label="Sesiones realizadas"></progress>`:''}${c.courseId?btn('r:CarePlan/'+c.courseId,'Plan FHIR ↗'):''}${c.prescription?btn('r:MedicationRequest/'+c.prescription,'Receta FHIR ↗'):''}</div>`:'';
      const trail=visits.map(v=>btn('p:'+v.eid,`${v.visit} · ${esc(v.route.startsWith('Radioterapia')?v.route.replace('Radioterapia · sesión ','RT '):v.route.split(' · ')[0])}${v.appointmentDate?' · '+day(v.appointmentDate):''} ${v.status==='completed'?'✓':v.status==='scheduled'?'· paso '+v.due:''}`,v===c?'current':'')).join('<span>→</span>');
      set('story',`<div class="casehead"><div><strong>${esc(c.name)} · ${esc(c.story)}</strong><small>${original.level?'Triaje inicial '+original.level+'/5 · ':''}${dx}</small></div><div class="pathway">${trail}</div></div>${therapy}`);
    }
    if(live.longitudinal){
      const visits=cases.filter(x=>x.pid===c.pid);
      const opts=cases.map(x=>`<option value="${x.eid}">${esc(x.name)} · ${x.visit}/3 · ${esc(x.route)}</option>`).join('');
      set('tjump',opts);set('tpatient',opts);
      const strip=c.itinerary.map((title,n)=>{
        const x=visits.find(v=>v.visit===n+1);
        const info=x?.status==='completed'?'Cerrada':x?.stage||'Tras el cierre anterior';
        return `<button ${x?'data-p="p:'+x.eid+'"':'disabled'} class="visit ${x===c?'current':''} ${x?.status==='completed'?'finished':''}"><i>${x?.status==='completed'?'✓':n+1}</i><span>${esc(title)}<small>${esc(info)}</small></span></button>`
      }).join('');
      const started=visits.some(x=>history.some(r=>r.eid===x.eid&&['ADT^A01','ADT^A04'].includes(r.hl7)));
      set('story',`<div class="storyhead"><strong>${esc(c.name)} · ${esc(c.story)}</strong><small>${esc(c.pid)}</small>${started&&!replay?`<a href="/api/shift/patient/${encodeURIComponent(c.pid)}/export" download>Descargar historia ↓</a>`:''}${started?btn('r:EpisodeOfCare/'+c.series,'Abrir EpisodeOfCare ↗'):''}</div><div class="visitstrip">${strip}</div>`)
    }
    const pending=cases.filter(x=>x.status==='waiting_approval');
    const agents=s.agents.map(a=>{
      const last=history.filter(r=>r.tick===tick&&r.actor===a.id).at(-1);
      return {...a,status:last?'working':'idle',task:last?cases.find(x=>x.eid===last.eid).name+' · '+last.stage:'Disponible'}
    });
    const failed=cases.filter(x=>x.status==='error');
    const retryable=failed.filter(x=>x.failure?.retry);
    const flows=new Set(cases.map(x=>x.workflow_id));
    const envelopes=s.messages.filter(m=>flows.has(m.workflow_id));
    const accepted=envelopes.filter(m=>m.status==='accepted');
    const rejected=envelopes.length-accepted.length;
    const remaining=cases.filter(x=>['queued','in_progress'].includes(x.status)).length;
    const waiting=cases.find(x=>x.status==='awaiting_result');
    const scheduled=cases.filter(x=>x.status==='scheduled');
    el('healthbar').hidden=replay;
    el('healthbar').classList.toggle('blocked',!!failed.length);
    const aggregates=[...new Set(retryable.map(x=>x.failure.message))].map(type=>retryable.filter(x=>x.failure.message===type).length+' '+esc(type)).join(' · ');
    const localOnly=accepted.some(m=>m.validation?.engine==='local');
    set('healthbar',`<strong>${failed.length?failed.length+' episodios detenidos':active?(remaining?'En proceso · '+remaining:waiting?'Falta un resultado':scheduled.length?'Esperando citas':live.arrivals?.next!=null?'Esperando llegadas':'Esperando revisión'):'Turno completado'}</strong>
      <span>HL7 · ${accepted.length} aceptados${rejected?' · '+rejected+' rechazos en el historial':''}${localOnly?' · Validación básica sin hl7apy':''}</span>
      ${waiting?btn('p:'+waiting.eid,'Elegir resultado · '+esc(waiting.name),'pickresult'):''}
      ${!replay&&Object.keys(live.cleaning||{}).length?`<span>Camas en limpieza · ${Object.keys(live.cleaning).length}</span>`:''}
      ${scheduled.length?`<span>${scheduled.length} en agenda · siguiente paso ${Math.min(...scheduled.map(v=>v.due))}</span>`:''}
      ${failed.length?`<span>${aggregates} · Selecciona una tarjeta para consultar el motivo.</span>`:''}
      ${retryable.length?action('retryAll','Reintentar rechazos ('+retryable.length+')'):''}`);
    const label=failed.length&&!remaining?'Con incidencias':!active?'Finalizado':live.paused?'En pausa':live.arrivals?.next!=null?'En curso':cases.every(x=>['waiting_approval','completed','paused','error'].includes(x.status))?'En revisión':'En curso';
    set('pstatus',replay?'REPETICIÓN':label.toUpperCase());
    set('pdesk','Mi despacho · '+pending.length);el('pdesk').classList.toggle('urgent',!!pending.length);
    el('tpause').textContent=live.paused?'Continuar':'Pausar';
    for(const node of [el('tpause'),el('tcontrols').querySelector('[data-t]'),el('tspeed')])node.disabled=replay||!active;
    el('tspeed').value=String(live.speed);el('tslider').max=live.tick;el('tslider').value=tick;
    el('tlive').hidden=!replay;el('treplay').disabled=!live.tick;
    el('treplay').textContent=timer?'Detener repetición':replay&&tick<live.tick?'Reproducir':'Repetir recorrido';
    set('tclock','Paso '+tick+(replay?' / '+live.tick:''));
    if(active)el('start-btn').textContent=label;
    if(!active)set('tintro','Turno finalizado. Prepara las camas en limpieza antes de iniciar otro turno.');
    if(replay)el('pdesk').textContent='Mi despacho · volver al directo';
    el('tintro').hidden=active;
    const visible=[c,...cases.filter(x=>x!==c&&x.dynamic&&x.status!=='completed'&&x.status!=='scheduled')];
    const pins=visible.map(x=>({...x,journey_id:x.eid,label:x.name.split(' ')[0],current_stage:x.stage,
      focus:x===c,art:x.avatar??(x.sex==="F"?10:9)}));
    map(agents,pins,[],
      pending.map(()=>({requested_by:'Vera'})),replay?[]:s.agent_messages,{tick,flow,replay,selected,speed:live.speed,rows:history.filter(r=>r.tick===tick)});
    el('tjump').value=selected;
    const focus=selected+c.location+el('pmap').className;
    if(focusKey!==focus&&state.activeView==='hospital'){
      const viewport=el('pmap').parentElement,person=el('pactors').querySelector('.patient.focused');
      if(person)viewport.scrollLeft=el('pmap').clientWidth*parseFloat(person.style.left)/100-viewport.clientWidth/2;
      focusKey=focus
    }
    set('pcaption',replay?'Repetición local · el turno real '+(live.paused?'está detenido.':'sigue en marcha.'):
      `<span><b>${esc(c.name)}</b> · ${esc(c.stage)}</span><span>${c.status==='completed'?(c.stage.startsWith('Ingreso anulado')?'Ingreso anulado':'Episodio cerrado'):c.status==='scheduled'?'Fuera del hospital · cita en paso '+c.due:c.status==='queued'?'En espera de atención':(specialists[c.location]?.[1]||({admisiones:'Admisión',hospitalizacion:'Planta',urgencias:'Urgencias',consultas:'Consultas'})[c.location]||'Hospital')+' · '+(units.indexOf(c.location)>=9?'P2':units.includes(c.location)?'P1':'PB')}</span>`);
    const summary=x=>x.adaptive?`<strong>${esc(x.name)} · Visita ${x.visit}</strong><small>${esc(x.route)}${x.level?' · Triaje '+x.level:''}${x.bed_id?' · '+esc(x.bed_id):''}</small>${esc(x.stage)}${x.therapy?`<small>${esc(x.therapy)}</small>`:''}${x.status==='awaiting_result'?'<strong>Falta un resultado</strong>':''}`:`<strong>${esc(x.name)} · ${x.progress}%</strong><small>${x.dynamic?"Llegada en paso "+x.born+" · ":""}${esc(x.route)} · ${esc(x.bed_id||({O:'Ambulatorio',E:'Urgencias'}[x.kind]||'Ingreso'))}</small><progress max="100" value="${x.progress}"></progress>${esc(x.stage)}${x.status==='error'&&x.failure?.message?'<small>'+esc(x.failure.message)+' · Ver motivo</small>':''}`;
    const failure=c.status==='error'&&!replay?`<div class="fault"><strong>${esc(c.failure?.message||'Incidencia')} · ${esc(c.failure?.control||c.eid)}</strong><p>${esc(c.failure?.reason||rows.at(-1)?.detail)}</p>${c.failure?.mid?btn('h:'+c.failure.mid,'Ver mensaje y ACK'):''}${c.failure?.retry?action('retry','Reintentar este paso'):'<small>Sin reenvío automático. Comprueba el último evento antes de continuar.</small>'}</div>`:'';
    const entry=r=>`<article><small>Paso ${r.tick} · ${name(r.actor)}${r.to?' → '+name(r.to):''}</small><b>${esc(cases.find(x=>x.eid===r.eid).name)}</b> · ${esc(r.stage)}${r.detail?'<p>'+esc(r.detail)+'</p>':''}</article>`;
    const a=agents.find(x=>x.id===agent);
    const next=cases.find(x=>x.previous===c.eid);
    const follow=next?btn('p:'+next.eid,'Seguir en la visita '+next.visit+' →','pgo'):'';
    const context=adaptive?`<div class="reason">${c.appointmentDate?`<small>Cita simulada · ${day(c.appointmentDate)}</small>`:''}${c.latestReason?`<small>Motivo de la decisión</small><p>${esc(c.latestReason)}</p>`:''}${c.status==='scheduled'?`<strong>Regresa en ${Math.max(0,c.due-tick)} pasos</strong>`:c.status==='waiting_approval'?'<strong>Dirección debe revisar el cierre</strong>':c.nextActor?`<small>Siguiente intervención</small><strong>${name(c.nextActor)} · ${esc(c.nextTitle)}</strong>`:''}</div>`:'';
    const selectedWork=adaptive&&a?rows.filter(r=>r.actor===a.id||r.to===a.id):[];
    const handoff=selectedWork.length?`<h2>Con ${esc(c.name)}</h2>${selectedWork.slice(-3).reverse().map(entry).join('')}`:adaptive?'<small>Aún no ha intervenido en esta visita.</small>':'';
    const side=a?action('all','← Volver al turno')+areas.portrait(a.id)+`<h2>${esc(a.name)}</h2><b>${esc(a.role)}</b><p>${esc(roles[a.id]?.[1])}</p><small>Actividad en este paso</small><strong>${esc(a.task)}</strong>`+
      (replay?'':action('desk','Preguntar por '+esc(c.name)))+handoff+`<h2>Diario del agente</h2>`+
      (history.filter(r=>r.actor===agent||r.to===agent).reverse().map(entry).join('')||'Sin actividad hasta este paso.'):
      `<h2>${people.length} ${people.length===1?'paciente':'pacientes'} · ${pending.length} ${pending.length===1?'alta':'altas'} por revisar</h2><div class="tcurrent">${summary(c)}${context}</div>${failure}${follow}`+
      (replay?'':action('desk','Consultar en mi despacho')+decision(c))+
      (adaptive?'<h2>Decisiones de esta visita</h2>'+([ ...rows ].reverse().filter(r=>r.decision&&r.stage!=='Resultado simulado elegido').map(r=>`<article><small>Paso ${r.tick} · ${name(r.actor)}</small>${esc(r.decision)}</article>`).join('')||'<small>Esperando la primera valoración.</small>'):'')+
      `<h2>Actividad del equipo</h2>`+(history.slice(-25).reverse().map(entry).join('')||'Esperando el primer paso.');
    set('tside',side);
    const countBy=k=>cases.filter(x=>x.kind===k).length;
    set('ppatients','<h2>Seguir a un paciente</h2>'+(adaptive?`<p>${people.length} ${people.length===1?'persona':'personas'} · ${cases.length} visitas y citas · ${pending.length} altas pendientes</p>`:c.visit?`<p>Última visita de cada persona · ${cases.filter(x=>x.status==='completed').length} de ${people.length*3} visitas cerradas</p>`:c.kind?`<p>${countBy('O')} ambulatorios · ${countBy('E')} de urgencias · ${countBy('I')} con ingreso</p>`:'')+'<div class="pcards">'+people.map(x=>btn('p:'+x.eid,summary(x),'pcase'+(x.status==='error'?' failed':'')+(x===c?' picked':'')+(x.status==='waiting_approval'?' waiting':''))).join('')+'</div>');
    const extra=c.visit?`<div class="linkrow">Visita ${c.visit}${adaptive?'':' de 3'} · ${esc(c.route)} ${c.previous?btn('p:'+c.previous,'← Visita anterior')+btn('r:ServiceRequest/'+c.incoming,'Derivación recibida'):''}${cases.filter(v=>v.previous===c.eid).map(v=>btn('p:'+v.eid,'Visita siguiente →')).join('')}</div>`:'';
    set('ptrace',`<h2>${esc(c.name)} · del agente al expediente</h2>${extra}${c.dynamic&&!replay&&rows.some(r=>r.refs.some(ref=>ref.resourceType==='Encounter'))?`<a href="/api/shift/patient/${encodeURIComponent(c.pid)}/export" download>Descargar historia · HL7, ACK y FHIR ↓</a>`:''}<small>${c.eid} · Pulsa un mensaje para ver su ACK o un recurso para consultar su estado actual e historial.</small>`+
      rows.map(r=>`<div class="pline"><div><small>${r.tick} · ${name(r.actor)}${r.at?' · '+day(r.at):''}</small>${esc(r.stage)}</div><b>→</b><div>${r.mid?btn('h:'+r.mid,esc(r.hl7+(r.hl7==='ADT^A04'?(r.kind==='E'?' · Urgencias':' · Ambulatorio'):''))):''}${r.refs.map(x=>btn('r:'+x.resourceType+'/'+x.id,esc(x.resourceType+' · '+x.id+' · v'+x.version))).join('')}${esc(r.detail||(!r.mid&&!r.refs.length&&r.to?'Entrega a '+agentNames[r.to]:''))}</div></div>`).join(''));
    office();return true
  }
  return {draw}
})();
