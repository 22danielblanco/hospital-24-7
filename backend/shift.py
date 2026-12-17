"""Cooperative simulation clock. Each case owns its identifiers and approval."""
import asyncio
from datetime import datetime, timedelta
import copy
import json
import uuid
from .agents.graph import AGENT_PROFILES as TEAM
from .interop import hl7 as h, fhir as f
from .store import utc_now
from . import services, continuity, arrivals, adaptive, treatment

PEOPLE = ['Lara Soto 19840521','Mateo Gil 19761208','Eva Rios 19920717',
          'Hugo Mora 19650902','Ines Lago 19870203','Joel Diaz 19940714',
          'Nora Rey 19550509','Raul Vega 19780922']
STEPS = {
    'welcome': ('welcome','Acogida y solicitud de plaza','urgencias'),
    'bed': ('capacity','Cama asignada','admisiones'),
    'admit': ('admissions','Ingreso registrado','hospitalizacion'),
    'order': ('doctor','Analítica solicitada','hospitalizacion'),
    'sample': ('nurse','Muestra recogida','hospitalizacion'),
    'deliver': ('porter','Muestra entregada al laboratorio','hospitalizacion'),
    'result': ('lab','Resultados publicados','hospitalizacion'),
    'med': ('doctor','Orden de farmacia emitida','hospitalizacion'),
    'dispense': ('pharmacy','Dispensación registrada','hospitalizacion'),
    'check': ('interop','Mensajes y referencias cotejados','hospitalizacion'),
    'audit': ('auditor','Expediente verificado','hospitalizacion'),
    'review': ('records','Alta pendiente de Dirección','hospitalizacion'),
    'close': ('admissions','Alta registrada','salida')
}


STEPS.update(adaptive.STEPS)
STEPS.update(arrivals.STEPS)
STEPS.update(services.STEPS)
STEPS.update(continuity.STEPS)
PEOPLE.extend(services.EXTRA_PEOPLE)

class Shift:
    def __init__(self, manager):
        self.manager = manager
        self.db = manager.store
        self.lock = asyncio.Lock()
        self.data = {}
        self.task = None
        self.published = {}

    @property
    def cases(self):
        return self.data.get('cases', [])

    @property
    def expecting(self):
        return self.data.get("arrivals",{}).get("next") is not None

    @property
    def active(self):
        return self.expecting or any(c['status'] != 'completed' for c in self.cases)

    def snapshot(self):
        return self.published

    def restore(self):
        self.data = json.loads(self.db.get_setting('shift') or '{}')
        if self.data:
            for c in self.cases:
                if 'avatar' not in c and c.get('name') and c.get('birth'):
                    c['avatar']=arrivals.identity(dict(c))['avatar']
                if c['status']=='error':
                    self.describe_failure(c)
            self.data['paused'] = True
            self.save()
        return bool(self.data)

    def save(self):
        d = self.data
        waiting = sum(c['status']=='waiting_approval' for c in self.cases)
        if not self.active:
            d['paused'] = True
        status = 'completed' if not self.active else 'waiting_approval' if waiting and not self.expecting and all(
            c['status'] in ('completed','waiting_approval','paused') for c in self.cases) else 'running'
        if not self.expecting and any(c['status']=='error' for c in self.cases) and not any(
                c['status'] in ('queued','in_progress') for c in self.cases):
            d['paused']=True
        if not self.active and not self.db.get_simulation().get('finished_at'):
            self.db.set_simulation(finished_at=utc_now())
        self.db.set_simulation(status=status, current_step=f"Turno · paso {d['tick']} · {waiting} altas pendientes")
        self.db.set_setting('shift', json.dumps(d,ensure_ascii=False))
        self.published = copy.deepcopy(d)

    async def stop(self, clear=False):
        async with self.lock:
            if self.task:
                self.task.cancel()
                self.task = None
            if clear:
                self.data = self.published = {}
                self.db.set_setting('shift','')
            elif self.data:
                self.data['paused'] = True
                self.save()

    async def start(self, count, paused=False, first=None, longitudinal=False,
                    randomized=False,cadence='variable',seed=None,scenario='adaptive',
                    portal='auto',complaint='auto',level=0,interactive=False,complexity="varied"):
        if randomized:
            if longitudinal:
                raise ValueError('Selecciona una sola modalidad.')
            config=arrivals.setup(count,cadence,seed,scenario)
            if scenario=='adaptive':
                if portal not in adaptive.PORTALS or complaint not in ('auto',*adaptive.PROFILES) or level not in range(6):
                    raise ValueError('Revisa la entrada, el motivo o el triaje.')
                if complexity not in ('varied','complex'):
                    raise ValueError('Complejidad desconocida.')
                config.update(treatments=True,complexity=complexity,portal=portal,complaint=complaint,level=level,interactive=interactive)
            first=0
        if longitudinal:
            if count>8:
                raise ValueError('El seguimiento admite de 2 a 8 personas.')
            first=0
        if not (1 if randomized and scenario=='adaptive' else 2) <= count <= len(PEOPLE):
            raise ValueError('Selecciona de 2 a 24 pacientes.')
        if first is None and count>8:
            first=0
        if first is not None and not 0<=first<len(services.ROUTES):
            raise ValueError('Circuito no disponible.')
        async with self.lock:
            if self.active or (self.manager.task and not self.manager.task.done()) or self.db.get_simulation()['status'] in ('running','waiting_approval'):
                raise ValueError('Ya hay una simulación abierta.')
            key = 'T'+uuid.uuid4().hex[:8].upper()
            self.data = dict(epoch=utc_now(),id=key,longitudinal=longitudinal,cases=[],history=[],chat=[],tick=0,speed=1,paused=paused)
            if first is not None:
                for unit,(name,role,_) in services.SPECIALISTS.items():
                    for resource in [
                        dict(resourceType='Practitioner',id='PRO-'+unit,active=True,name=[{'text':name}]),
                        dict(resourceType='Location',id=unit.upper()+'-01',status='active',name=role)]:
                        if not self.db.get_resource(resource['resourceType'],resource['id']):
                            self.db.save_resource(resource,'valid')
            if randomized:
                self.data['arrivals']=config
                arrivals.arrive(self)
            for i,person in enumerate([] if randomized else PEOPLE[:count]):
                given,family,birth = person.split()
                suffix = f'{key}-{i+1}'
                route = ['Analítica y farmacia','Analítica','Farmacia'][i%3]
                plan = ['welcome','bed','admit']
                if i%3 != 2:
                    plan += ['order','sample','deliver','result']
                if i%3 != 1:
                    plan += ['med','dispense']
                plan += ['check','audit','review','close']
                c = dict(pid='P-'+suffix,eid='E-'+suffix,order='ORD-'+suffix,specimen='SP-'+suffix,
                         med='MED-'+suffix,workflow_id='WF-'+suffix,name=given+' '+family,birth=birth,
                         route=route,plan=plan,index=0,status='queued',stage='En espera',location='entrada',progress=0)
                if first is not None:
                    c.update(services.plan_for((i+first)%12 if first<12 else 12+(i+first-12)%9))
                    route=c['route']
                    if 'booking' in c['plan']:
                        c['appointment']='APT-'+suffix
                        c['slot']=i
                if longitudinal:
                    c=continuity.make_visit(c,i,1,0)
                    route=c['route']
                arrivals.identity(c)
                self.cases.append(c)
                self.db.create_patient_journey(c['eid'],c['pid'],c['name'],route,c['stage'],c['location'],
                                               source='FHIR + HL7',workflow_id=c['workflow_id'])
            self.db.set_simulation(status='running',scenario=f'Turno de {count} pacientes',started_at=utc_now(),finished_at=None)
            self.save()
            self.schedule()
        await self.manager.emit({'type':'shift'})
        return {'started':True,'workflow_id':key}

    def schedule(self):
        if not self.data['paused'] and (not self.task or self.task.done()):
            self.task = asyncio.create_task(self.run())

    async def run(self):
        while self.active and not self.data['paused']:
            await asyncio.sleep(3/self.data['speed'])
            async with self.lock:
                if self.data['paused']:
                    return
                await self.tick()

    def find(self,eid):
        for c in self.cases:
            if c['eid']==eid:
                return c
        raise ValueError('Episodio fuera del turno.')

    def describe_failure(self,c):
        # Also reconstruct the failed envelope of an interrupted 1.24 turn.
        row=next((x for x in reversed(self.data['history'])
                  if x['eid']==c['eid'] and x['status']=='error'),None)
        if not row:
            return
        c['failure']=dict(reason=row['detail'],retry=False)
        with self.db.connect() as conn:
            last=conn.execute("SELECT id FROM messages WHERE workflow_id=? ORDER BY seq DESC LIMIT 1",
                              (c['workflow_id'],)).fetchone()
        if not last:
            return
        msg=self.db.get_message(last['id'])
        if msg['status']!='rejected' or msg['control_id'] not in row['detail']:
            return
        step=c['plan'][c['index']]
        attempts=c.get('attempts',{}).get(step,0)
        expected=f"MSG-{c['workflow_id']}-{step.upper()}"+(f"-R{attempts}" if attempts else "")
        if msg['control_id']!=expected or h.parse_ack(msg['ack'])['code']!='AE':
            return
        row.update(mid=msg['id'],hl7=msg['message_type'])
        reason=' · '.join(msg['validation'].get('errors',[])) or row['detail']
        c['failure']=dict(reason=reason,mid=msg['id'],message=msg['message_type'],
                          retry=True,step=step,control=msg['control_id'])

    def retry_failed(self,eid):
        targets=[c for c in self.cases if c['status']=='error' and (not eid or c['eid']==eid)]
        count=0
        for c in targets:
            self.describe_failure(c)
            failure=c.get('failure',{})
            if not failure.get('retry'):
                continue
            step=failure['step']
            attempts=c.setdefault('attempts',{})
            attempts[step]=attempts.get(step,0)+1
            c.pop('failure',None)
            c['status']='in_progress'
            self.log(c,'interop','Reintento programado',STEPS[step][0],
                     detail='Se conserva el rechazo de '+failure['control']+'. Se reenviará solo este paso.')
            count+=1
        if not count:
            raise ValueError('No hay rechazos AE pendientes que puedan reenviarse con seguridad.')
        self.data['paused']=False

    async def control(self, action, speed, eid):
        async with self.lock:
            if not self.active:
                raise ValueError('No hay un turno abierto.')
            if action.startswith('result-'):
                c=self.find(eid)
                choice=action[7:]
                if c['status']!='awaiting_result' or choice not in [str(i) for i in range(len(c['options']))]:
                    raise ValueError('El resultado ya se registró o no es válido.')
                c.update(selectedResult=int(choice),status='in_progress')
                self.log(c,'supervisor','Resultado simulado elegido',detail=c['options'][int(choice)])
            elif self.expecting and action in ('group','finish'):
                if action=='group':
                    arrivals.arrive(self,True)
                else:
                    self.data['arrivals']['next']=None
            elif self.expecting and action in arrivals.RATES:
                self.data['arrivals']['rate']=action
                arrivals.schedule(self.data)
            elif action=='retry':
                self.retry_failed(eid)
            elif action=='speed' and speed in (0.5,1,2,4):
                self.data['speed']=speed
            elif action in ('play','pause','step'):
                self.data['paused']=action!='play'
                if action=='step':
                    await self.tick()
            elif action=='reopen' and self.find(eid)['status']=='paused':
                c=self.find(eid)
                if c.get('adaptive'):
                    c.update(nextActor='auditor',nextTitle='Nueva auditoría',decision='')
                c.update(status='in_progress',index=max(i for i,k in enumerate(c['plan']) if k=='audit' and i<c['index']))
                self.log(c,'supervisor','Revisión solicitada','auditor')
            else:
                raise ValueError('Acción no disponible.')
            self.save()
            self.schedule()
        await self.manager.emit({'type':'shift'})

    def log(self,c,actor,title,to=None,msg=None,refs=None,detail=''):
        progress=round(100*c['index']/len(c['plan']))
        if c.get('adaptive') and c['status']!='completed':
            progress=min(95,round(100*c['index']/(c['index']+5)))
        c.update(stage=title,progress=progress)
        if not to and c['status']=='in_progress':
            upcoming=c['plan'][c['index']]
            to=STEPS[upcoming][0]
            if upcoming.startswith('ask_') or upcoming in ('order','med'):
                to=services.REQUESTER.get(c.get('unit'),to)
            if c.get('adaptive'):
                to=adaptive.actor_for(c,upcoming,to)
        if to==actor:
            to=None
        if to and not detail:
            detail={
                'capacity':'Bruno, ¿puedes localizar una cama para el ingreso?',
                'doctor':'Revisa el episodio y prepara la siguiente petición simulada.',
                'nurse':'Marcos, recoge la muestra de la petición '+c['order']+'.',
                'porter':'Leo, lleva la muestra '+c['specimen']+' al laboratorio.',
                'lab':'Irene, confirma la recepción y publica el informe de '+c['order']+'.',
                'pharmacy':'Pablo, comprueba el stock y dispensa la orden '+c['med']+'.',
                'interop':'Nora, ¿coinciden los mensajes y el expediente de este episodio?',
                'auditor':'Revisa las evidencias antes de solicitar el cierre.',
            }.get(to,'')
        if to and to!=actor:
            self.db.add_agent_message(TEAM[actor]['name'],TEAM[to]['name'],c['name']+' · '+title,
                detail or 'Continúa con el siguiente paso del episodio '+c['eid'],c['workflow_id'])
        self.db.update_patient_journey(c['eid'],current_stage=title,status=c['status'],progress=c['progress'],location=c['location'])
        self.db.add_event('workflow',c['name']+' · '+title,detail or c['eid'],actor,'info',c['workflow_id'])
        self.data['history'].append(dict(tick=self.data['tick'],actor=actor,to=to,detail=detail,
            mid=(msg or {}).get('id'),hl7=(msg or {}).get('message_type'),refs=refs or [],
            **{k:c.get(k) for k in ('eid','stage','location','status','progress','index','bed_id','kind')}))
        if c.get('adaptive'):
            c['therapy']=treatment.label(c)
            self.data['history'][-1].update(courseId=c.get('courseId'),radiation=c.get('radiation'),delivered=c.get('delivered'),prescription=c.get('prescription'),therapy=c['therapy'],at=f.iso_now() if h.simulated_time.get() else None,**{k:c.get(k) for k in
                ('diagnosis','level','due','referral','decision','options','nextTitle','nextActor','condition','latestReason','appointmentDate')})

    async def resolve(self,approval_id,decision,comment):
        async with self.lock:
            c=next((x for x in self.cases if x.get('approval')==approval_id),None)
            if not c or c['status']!='waiting_approval':
                return {'ok':False,'error':'Decisión ya registrada.'}
            approval=self.db.resolve_approval(approval_id,decision,comment)
            if not approval:
                return {'ok':False,'error':'Solicitud no disponible.'}
            ok=decision=='approve'
            c['status']='in_progress' if ok else 'paused'
            self.log(c,'supervisor','Alta autorizada' if ok else 'Devuelto a revisión',
                     'admissions' if ok else 'records',detail=comment)
            self.save()
        await self.manager.emit({'type':'shift'})
        return {'ok':True,'approval':approval}

    async def tick(self):
        ready=[c for c in self.cases if c['status'] in ('queued','in_progress')]
        scheduled=[c for c in self.cases if c['status']=='scheduled']
        if not ready and not scheduled and not self.expecting:
            return
        self.data['tick']+=1
        if self.expecting and self.data['tick']>=self.data['arrivals']['next']:
            arrivals.arrive(self)
            ready=[c for c in self.cases if c['status'] in ('queued','in_progress')]
        for c in scheduled:
            if self.data['tick']>=c['due']:
                c.update(status='queued',location='entrada')
                self.log(c,'admissions','Regreso para la cita' if c.get('previous') else 'Llegada con cita',detail=c['route'])
                ready.append(c)
        # Priority within each professional's queue, with aging to avoid starvation.
        if self.data.get('arrivals',{}).get('scenario')=='adaptive':
            now=self.data['tick']
            ready.sort(key=lambda c:(max(1,(c.get('level') or 4)-(now-c.get('last',c['born']))//6),c.get('last',c['born'])))
        used=set()
        blocked=set()
        ctx=copy.copy(self.manager)
        ctx.broadcaster=None
        cleaning=self.data.get('cleaning',{})
        if cleaning:
            beds={b['bed_id']:b for b in self.db.get_beds()}
            for bid,due in list(cleaning.items()):
                if due>self.data['tick']:
                    continue
                if beds.get(bid,{}).get('status')=='cleaning':
                    await ctx.mark_bed_ready(bid)
                del cleaning[bid]
        for c in ready:
            step=c['plan'][c['index']]
            actor,title,location=STEPS[step]
            if step.startswith('ask_') or step in ('order','med'):
                actor=services.REQUESTER.get(c.get('unit'),actor)
            if c.get('adaptive'):
                actor=adaptive.actor_for(c,step,actor)
                if step=='consult':
                    location=actor
                elif step in ('assess','diagnose','reassess'):
                    location='hospitalizacion' if c['kind']=='I' else c['unit']
            if actor in used or step in blocked:
                continue
            used.add(actor)
            ctx.workflow_id=c['workflow_id']
            try:
                c['last']=self.data['tick']
                before=c['index']
                if c.get('adaptive'):
                    origin=datetime.fromisoformat(self.data['epoch'])
                    now=origin+timedelta(days=c.get('days',0),minutes=self.data['tick']*30)
                    token=h.simulated_time.set(now)
                    try:
                        await self.advance(ctx,c,step,actor,title,location)
                    finally:
                        h.simulated_time.reset(token)
                else:
                    await self.advance(ctx,c,step,actor,title,location)
                # A bed shortage in one ward must not prevent a move out of another.
                if actor=='capacity' and before==c['index']:
                    blocked.add(step)
                    used.discard(actor)
            except Exception as exc:
                c['status']='error'
                self.log(c,actor,'Incidencia · episodio detenido','interop',detail=str(exc)[:240])
                self.describe_failure(c)
            if step in blocked:
                continue
            await ctx._update_agent(actor,'working',TEAM[actor]['location'],c['name']+' · '+c['stage'])
        if not any(c['status'] in ('queued','in_progress') for c in self.cases):
            for actor in used:
                await ctx._update_agent(actor,'idle',TEAM[actor]['location'],'Disponible')
            used.clear()
        for actor in set(self.data.get('busy',[]))-used:
            await ctx._update_agent(actor,'idle',TEAM[actor]['location'],'Disponible')
        self.data['busy']=sorted(used)
        self.save()
        await self.manager.emit({'type':'shift'})

    async def advance(self,ctx,c,step,actor,title,location):
        pid,eid,order,sp,med=(c[k] for k in ('pid','eid','order','specimen','med'))
        given,family=c['name'].upper().split()
        birth=c['birth']
        msg=None
        refs=[]
        detail=''
        attempt=c.get('attempts',{}).get(step,0)
        control=ctx._message_id(step.upper()+(f'-R{attempt}' if attempt else ''))
        def read(kind,rid):
            return self.db.get_resource(kind,rid)['resource']
        async def send(raw):
            nonlocal msg
            address=c['street'] if step=='update' else c.get('address')
            patient_segment=h._pid(pid,family,given,birth)[:-1]+c.get('sex','U')
            raw='\r'.join(patient_segment+('|||'+address if address else '') if x.startswith('PID|') else
                services.pv1(c) if x.startswith('PV1|') else x for x in raw.split('\r'))
            msg=await ctx._send_hl7(raw,actor)
            return raw
        async def save(resource):
            if resource.get('subject',{}).get('reference','Patient/'+pid)!='Patient/'+pid:
                raise ValueError('Identidad del paciente incorrecta.')
            saved=await ctx._save_fhir(resource,msg and msg['id'])
            refs.append({k:saved[k] for k in ('resourceType','id','version')})
        def wait(reason):
            if c['stage']!=reason:
                self.log(c,actor,reason,'supervisor',detail='Necesito ayuda para continuar. Se comprobará la disponibilidad en cada paso.')
                self.db.add_agent_message(TEAM['supervisor']['name'],TEAM[actor]['name'],
                    c['name']+' · Espera de recursos', 'Mantén este episodio en espera. El resto del turno puede continuar.',c['workflow_id'])
        if c.get('unit'):
            if step in ('rx_choice','rx_control','handoff','check','audit','review','sample','deliver','result','order','med','dispense') or step.startswith('ask_'):
                location=c['location']
            if step=='welcome' and c['kind']=='E':
                title='Llegada a urgencias'
            if step=='welcome' and c['kind']!='E':
                location=c['unit'] if c.get('appointment') else 'admisiones'
                title='Llegada · '+c['route']
        if step in arrivals.EVENTS:
            location='salida' if step=='void' else 'urgencias' if step=='undo' else c['location']
            detail=await arrivals.change(c,step,control,send,read,save)
            if step=='void':
                for bed in self.db.release_beds_for_encounter(eid,'available'):
                    await ctx._save_bed_location(bed,'available',msg['id'])
                    loc=self.db.get_resource('Location',bed['bed_id'])
                    if loc:
                        refs.append({k:loc[k] for k in ('resourceType','id','version')})
                c.pop('bed_id',None)
        elif step=='booking':
            if c.get('adaptive'):
                due=self.data['tick']+(adaptive.rng(c,'delay').randint(4,12) if c.get('incoming') else 1)
                slots={x['slot'] for x in self.cases if x.get('unit')==c['unit'] and 'slot' in x and x!=c}
                gap=1 if c.get('purpose')=='rt' else adaptive.rng(c,'calendar').randint(2,14)
                days=c.get('days',0)+(gap if c.get('incoming') else 0)
                while due+48*days in slots:
                    due+=1
                c.update(slot=due+48*days,due=due)
            start=datetime.fromisoformat(self.db.get_simulation()['started_at'].replace('Z','+00:00'))+timedelta(minutes=30*c['slot'])
            if c.get('adaptive'):
                start=datetime.fromisoformat(self.data['epoch'])+timedelta(minutes=30*c['slot'])
            raw=await send(h.build_siu_s12(pid,c['appointment'],'PRO-'+c['unit'],c['unit'].upper()+'-01',
                                          start.isoformat(),(start+timedelta(minutes=30)).isoformat(),
                                          c['route'],control))
            appointment=f.map_siu_to_appointment(raw,ctx.mapper)
            self.db.create_appointment(dict(appointment_id=c['appointment'],patient_id=pid,
                practitioner_id='PRO-'+c['unit'],location_id=c['unit'].upper()+'-01',
                start=appointment['start'],end=appointment['end'],status='booked',
                reason=c['name']+' · '+c['route'],source_message_id=msg['id']))
            if c.get('adaptive'):
                c.update(days=days,appointmentDate=appointment['start'])
                if c.get('incoming'):
                    appointment['basedOn']=[{'reference':'ServiceRequest/'+c['incoming']}]
                else:
                    await save(f.map_adt_a01(raw,eid,ctx.mapper)[0])
            await save(appointment)
            detail='Agenda simulada · '+appointment['description']
        elif step=='bed':
            bed=self.db.allocate_bed(pid,eid)
            if not bed:
                return wait('Sin camas · revisa la limpieza en Camas')
            c.update(bed_id=bed['bed_id'],pv1='{ward_code}^{room}^{bed_number}^HOSP'.format(**bed))
            await ctx._save_bed_location(bed,'occupied')
            detail='Lucía, registra el ingreso en '+c['bed_id']+'.'
            loc=self.db.get_resource('Location',c['bed_id'])
            if loc:
                refs.append({k:loc[k] for k in ('resourceType','id','version')})
        elif step in ('admit','register'):
            if step=='register':
                raw=await send(services.registration(c,control))
                location=c['unit']
            else:
                raw=await send(h.build_adt_a01(pid,family,given,birth,eid,c['pv1'],control))
            patient,enc=f.map_adt_a01(raw,eid,ctx.mapper)
            if step=='register':
                title=('Urgencias · registro' if c['kind']=='E' else 'Consulta ambulatoria · '+services.ROOMS[c['unit']])
                detail='PV1-2 '+c['kind']+' · PV1-3 '+c['pv1']+' · '+('EMER' if c['kind']=='E' else 'AMB')
            if patient['id']!=pid:
                raise ValueError('El perfil de mapeo cambió la identidad.')
            if step=='register':
                enc['class']['code'],enc['class']['display']=('EMER','emergency') if c['kind']=='E' else ('AMB','ambulatory')
                enc['location'][0]['location']={'display':services.ROOMS[c['unit']]}
                if 'appointment' in c:
                    enc['location'][0]['location']['reference']='Location/'+c['unit'].upper()+'-01'
                    enc['appointment']=[{'reference':'Appointment/'+c['appointment']}]
            else:
                enc['location'][0]['location']['reference']='Location/'+c['bed_id']
            enc['type']=[{'text':c['route']}]
            if 'unit' in c:
                enc['serviceType']={'text':services.ROOMS[c['unit']]}
            if c.get('dynamic') or c.get('series'):
                enc['location'][0]['period']={'start':enc['period']['start']}
            if c.get('series'):
                await continuity.link(c,enc,read,save)
            if c.get('adaptive') and c.get('condition'):
                enc['diagnosis']=[{'condition':{'reference':'Condition/'+c['condition']}}]
            if not c.get('previous') and not (c.get('treatments') and 'appointment' in c):
                await save(patient)
            elif read('Patient',pid)['birthDate']!=patient['birthDate']:
                raise ValueError('No coincide la identidad de la historia.')
            await save(enc)
            if 'appointment' in c:
                await save(dict(read('Appointment',c['appointment']),status='arrived'))
                self.db.update_appointment(c['appointment'],status='arrived',source_message_id=msg['id'])
        elif step=='handoff':
            raw=await send(continuity.referral(c,control))
            request=f.map_orm_o01(raw,eid,ctx.mapper)
            request['priority']='routine'
            if c.get('adaptive'):
                request['reasonReference']=[{'reference':'Condition/'+c['condition']}]
                if c.get('courseId'):
                    request['basedOn']=[{'reference':'CarePlan/'+c['courseId']}]
                if c.get('prescription'):
                    request['supportingInfo']=[{'reference':'MedicationRequest/'+c['prescription']}]
                request['performer']=[{'reference':'Practitioner/PRO-'+c['destination']}]
            await save(request)
            detail='Próxima visita · '+(c['referral'] if c.get('adaptive') else c['itinerary'][c['visit']])
        elif step in ('inpatient','move'):
            if step=='inpatient' and c.get('adaptive'):
                location='icu' if c['ward']=='UCI' else 'hospitalizacion'
                title='Ingreso · '+c['ward']
            elif step=='inpatient' and 'icu' in c['plan']:
                location='icu'
                title='Ingreso en UCI desde urgencias'
            prior_bed=c.get('bed_id')
            detail=await continuity.movement(ctx,c,step,control,send,read,save)
            if detail and step=='move' and prior_bed and c.get('treatments'):
                self.data.setdefault('cleaning',{})[prior_bed]=self.data['tick']+3
            if not detail:
                return wait('Sin camas · '+('hospitalización médica' if step=='move' or c.get('ward')=='MED' else 'UCI' if location=='icu' else 'observación'))
        elif step in ('monitor1','monitor2'):
            raw=await send(continuity.monitor(c,control,step))
            obs=continuity.observation(c,raw,step)
            await save(obs)
            detail=str(obs['valueQuantity']['value'])+' lat/min · dato simulado'
        elif step in ('rt_order','rt_session','rt_hold'):
            detail=await treatment.radiation(c,step,control,send,read,save)
            if step=='rt_session':
                title=detail
        elif step in adaptive.STEPS:
            detail=await adaptive.document(c,step,actor,control,send,read,save)
        elif step in services.STEPS:
            outcome=adaptive.result(c,step) if c.get('adaptive') and adaptive.choices(c,step) else None
            detail=await services.activity(c,step,control,send,save,read,outcome)
        elif step=='order':
            raw=await send(h.build_orm_o01(pid,eid,order,control))
            await save(f.map_orm_o01(raw,eid,ctx.mapper))
        elif step=='sample':
            specimen=f.create_specimen(pid,sp)
            specimen['request']=[{'reference':'ServiceRequest/'+order}]
            await save(specimen)
        elif step=='deliver':
            await save(dict(read('Specimen',sp),receivedTime=utc_now()))
        elif step=='result':
            req=read('ServiceRequest',order)
            if req['status']!='active':
                raise ValueError('Petición no activa.')
            raw=await send(h.build_oru_r01(pid,order,sp,control,encounter_id=eid))
            for r in f.map_oru_r01(raw,eid,sp,ctx.mapper):
                r['basedOn']=[{'reference':'ServiceRequest/'+order}]
                await save(r)
            await save(dict(req,status='completed'))
        elif step=='med':
            product=c.get('product')
            params=(product,treatment.PRODUCTS[product]) if product else ()
            raw=await send(h.build_rde_o11(pid,eid,med,control,*params))
            request=f.map_rde_o11(raw,eid,ctx.mapper)
            if product:
                request['reasonReference']=[{'reference':'Condition/'+c['condition']}]
                if actor in services.SPECIALISTS:
                    request['requester']={'reference':'Practitioner/PRO-'+actor}
                c.update(prescription=med,rxState='recetado')
                title='Prescripción simulada · '+product
            await save(request)
        elif step=='dispense':
            product=c.get('product')
            params=(product,treatment.PRODUCTS[product]) if product else ()
            if product:
                request=read('MedicationRequest',med)
                if request['subject']['reference']!='Patient/'+pid or request['status']!='active' or request['medicationCodeableConcept']['coding'][0]['code']!=product:
                    raise ValueError('La receta activa no coincide con la dispensación.')
            if ctx.pharmacy:
                try:
                    reservation=ctx.pharmacy.reserve(product or 'H24-001',1,med+(f'-R{attempt}' if attempt else ''),pid,eid)
                except ValueError as ex:
                    if 'Stock insuficiente' in str(ex):
                        return wait('Sin stock · repón '+(product or 'H24-001')+' en Farmacia')
                    raise
            try:
                raw=await send(h.build_rds_o13(pid,eid,med,control,*params))
                if ctx.pharmacy:
                    ctx.pharmacy.dispense(reservation['reservation_id'])
            except Exception:
                if ctx.pharmacy:
                    ctx.pharmacy.cancel(reservation['reservation_id'])
                raise
            await save(f.map_rds_o13(raw,eid,med,ctx.mapper))
            if product:
                c['rxState']='dispensado'
                title='Dispensación confirmada · '+product
            await save(dict(read('MedicationRequest',med),status='completed'))
        elif step=='check':
            links=[r for r in self.data['history'] if r['eid']==eid and r['mid']]
            for row in links:
                for ref in row['refs']:
                    versions=self.db.get_resource_history(ref['resourceType'],ref['id'])
                    if not any(v['version']==ref['version'] and v['source_message_id']==row['mid']
                               and v['status']=='valid' for v in versions):
                        raise ValueError('Revisar el vínculo de '+ref['id'])
            detail=f"Álex, he cotejado {len(links)} mensajes con sus versiones FHIR. Revisa el expediente."
        elif step=='audit':
            checks=[('Encounter',eid,'in-progress')]
            if c.get('adaptive'):
                dx=read('Condition',c['condition'])
                if dx['subject']['reference']!='Patient/'+pid or dx['code']['text']!=c['diagnosis']:
                    raise ValueError('El diagnóstico no corresponde a esta historia.')
                if c.get('courseId'):
                    plan=read('CarePlan',c['courseId'])
                    if plan['subject']['reference']!='Patient/'+pid or len(plan['activity'][0].get('outcomeReference',[]))!=c['delivered']:
                        raise ValueError('Revisar el número de sesiones registradas.')
                if c.get('outgoing'):
                    checks.append(('ServiceRequest',c['outgoing'],'active'))
            if 'order' in c['plan']:
                checks.extend([('DiagnosticReport','DR-'+order,'final'),('ServiceRequest',order,'completed')])
            if 'med' in c['plan']:
                checks.append(('MedicationDispense','DISP-'+med,'completed'))
            for action in c['plan']:
                if action.startswith('ask_'):
                    checks.append(('ServiceRequest',services.request_id(c,action[4:]),'completed'))
            for kind,rid,status in checks:
                r=read(kind,rid)
                if r['subject']['reference']!='Patient/'+pid or r['status']!=status:
                    raise ValueError('Revisar '+kind+'/'+rid)
            detail='Verificados · '+', '.join(k for k,_,_ in checks)
        elif step=='review':
            detail=f"{eid} · {c['route']} · {c.get('bed_id','Sin ingreso')}. ¿Autorizas el cierre administrativo?"
            if c.get('adaptive'):
                detail+=' · '+c['diagnosis']+(' · '+treatment.label(c) if treatment.label(c) else '')+' · '+('Derivación a '+c['referral'] if c.get('referral') else 'Sin nueva derivación')
            c['approval']=self.db.add_approval('Alta · '+c['name'],detail,'Vera · Documentación',
                                               c['workflow_id'],thread_id=c['workflow_id'])['id']
        elif step in ('close','firstclose'):
            await send(h.build_adt_a03(pid,eid,control))
            closed=f.close_encounter(read('Encounter',eid))
            if c.get('dynamic'):
                closed['extension']=[x for x in closed.get('extension',[]) if not x['url'].endswith('/pending-discharge')]
                if not closed['extension']:
                    closed.pop('extension')
            for loc in closed.get('location',[]):
                if loc.get('status')=='active' and (c.get('series') or c.get('dynamic')):
                    loc.setdefault('period',{})['end']=closed['period']['end']
                loc['status']='completed'
            if c.get('incoming'):
                await save(dict(read('ServiceRequest',c['incoming']),status='completed'))
            if (not c.get('adaptive') and c.get('visit')==3) or (c.get('adaptive') and not c.get('outgoing')):
                series=read('EpisodeOfCare',c['series'])
                series['period']['end']=closed['period']['end']
                await save(dict(series,status='finished'))
            await save(closed)
            if 'appointment' in c:
                await save(dict(read('Appointment',c['appointment']),status='fulfilled'))
                self.db.update_appointment(c['appointment'],status='fulfilled',source_message_id=msg['id'])
            for bed in self.db.release_beds_for_encounter(eid,'cleaning'):
                if c.get('treatments'):
                    self.data.setdefault('cleaning',{})[bed['bed_id']]=self.data['tick']+3
                await ctx._save_bed_location(bed,'cleaning',msg['id'])
                loc=self.db.get_resource('Location',bed['bed_id'])
                if loc:
                    refs.append({k:loc[k] for k in ('resourceType','id','version')})
        c.update(index=c['index']+1,location=location,status={'void':'completed','close':'completed','review':'waiting_approval'}.get(step,'in_progress'))
        if c.get('adaptive'):
            c.pop('selectedResult',None)
            c.update(options=[],decision='',nextTitle='',nextActor='')
            if step!='close':
                if len(c['plan'])==c['index']:
                    upcoming,reason=adaptive.decide(c,step,read)
                    c['plan'].append(upcoming)
                else:
                    upcoming,reason=c['plan'][c['index']],'Nueva revisión del mismo episodio.'
                responsible,next_title,_=STEPS[upcoming]
                c.update(decision=reason,nextTitle=next_title,nextActor=adaptive.actor_for(c,upcoming,responsible))
                if reason:
                    c['latestReason']=reason
                    detail=' · '.join(filter(None,[detail,reason]))
                if upcoming=='welcome' and c['kind']=='O':
                    c['nextTitle']='Recepción de la cita ambulatoria'
                if upcoming=='register':
                    c['nextTitle']='Registro de '+services.ROOMS[c['unit']]
                if upcoming=='inpatient':
                    c['nextTitle']='Ingreso · '+c['ward']
                if step=='booking':
                    c.update(status='scheduled',location='salida')
                    title='Cita reservada · regreso en paso '+str(c['due'])
                elif c['handsOn'] and not (upcoming=='triage' and c.get('initialLevel')):
                    choices=adaptive.choices(c,upcoming)
                    if choices:
                        c.update(status='awaiting_result',options=choices)
        self.log(c,actor,title,'supervisor' if c['status'] in ('waiting_approval','awaiting_result') else None,msg,refs,detail)
        if step=='close' and c.get('outgoing'):
            nxt=(adaptive.return_visit(c,self.data['tick']) if c.get('adaptive') else
                 continuity.make_visit(c,c['person_slot'],c['visit']+1,self.data['tick']))
            self.db.create_patient_journey(nxt['eid'],nxt['pid'],nxt['name'],nxt['route'],nxt['stage'],
                                           nxt['location'],source='FHIR + HL7',workflow_id=nxt['workflow_id'])
            self.cases.append(nxt)

    async def question(self,eid,agent,question):
        if agent not in TEAM or not question.strip():
            raise ValueError('Selecciona un agente y escribe una pregunta.')
        self.find(eid)
        intents={'therapy':['tratamiento','sesiones','medicación','medicacion','receta'],'alternatives':['alternativas','posibilidades','opciones'],'diagnosis':['diagnóstico','diagnostico','hallazgo','triaje'],'story':['historia','visitas','anteriores','trayectoria'],'why':['por qué','por que','motivo','justifica'],
                 'decision':['rechaz','devol','devuel','autor','aprueb','aprobar'],
                 'bed':['cama','ubicaci','dónde','donde'],
                 'evidence':['eviden','hl7','fhir','mensaj','prueba','result','informe'],
                 'actions':['hecho','hiciste','tarea','función','haces','actividad'],
                 'next':['pendiente','falt','quién','siguiente','paso','espera','bloque']}
        intent=next((k for k,words in intents.items() if any(w in question.lower() for w in words)),None)
        model=False
        if intent is None and self.manager.runtime.llm_enabled:
            async with self.manager.llm_lock:
                value=await asyncio.to_thread(self.manager.runtime._invoke_local,
                    'Clasifica la consulta sobre un hospital simulado. Responde una sola palabra: decision, bed, evidence, actions, next, why, unknown.',question)
            if value and value.strip().lower() in intents:
                intent=value.strip().lower()
                model=True
        async with self.lock:
            c=self.find(eid)
            rows=[r for r in self.data['history'] if r['eid']==eid]
            actions=[r['stage'] for r in rows if r['actor']==agent]
            evidence=[r['hl7']+' → '+', '.join(dict.fromkeys(x['resourceType'] for x in r['refs'])) for r in rows if r['hl7']]
            nxt={'completed':'Episodio cerrado.','paused':'Dirección puede solicitar otra auditoría.',
                 'waiting_approval':'Espero tu decisión de cierre administrativo.',
                 'error':'Revisa la incidencia con Integración.'}.get(c['status'])
            if c['stage'].startswith('Sin '):
                nxt='Revisa la disponibilidad en '+('Camas y agenda.' if 'camas' in c['stage'] else 'Farmacia.')
            if not nxt:
                actor,action,_=STEPS[c['plan'][c['index']]]
                if c['plan'][c['index']].startswith('ask_') or c['plan'][c['index']] in ('order','med'):
                    actor=services.REQUESTER.get(c.get('unit'),actor)
                nxt=TEAM[actor]['name']+' · próximo hito previsto «'+action+'».'
            answers={'decision':'Si autorizas, Admisiones emitirá ADT^A03 y liberará la cama al avanzar el reloj. Si devuelves el caso, seguirá abierto hasta una nueva auditoría.',
                     'actions':TEAM[agent]['role']+' · '+(' → '.join(actions) or 'Todavía no he intervenido en este episodio.'),
                     'bed':('Última cama · ' if c['status']=='completed' else 'Cama · ')+c.get('bed_id','sin asignar'),
                     'evidence':' | '.join(evidence) or 'Todavía no hay mensajes HL7.',
                     'next':nxt}
            checks=[r['detail'] for r in rows if r['actor'] in ('interop','auditor') and r['detail']]
            answers['why']=(' '.join(checks) or 'Todavía no se ha completado la auditoría.')+' '+nxt
            if c.get('kind') in ('E','O'):
                answers['bed']='Este episodio no requiere cama de hospitalización. Servicio · '+services.ROOMS[c['unit']]
                answers['decision']='La autorización permite cerrar la atención con ADT^A03. Si se devuelve, queda abierta para revisión.'
            if c['status']=='completed':
                answers['decision']='El cierre ya fue registrado.'
            if c['status']=='completed' and 'void' in c['plan']:
                answers['next']=answers['decision']='Ingreso anulado con A11. La cama está liberada y no se requiere alta.'
            if c.get('adaptive'):
                decisions=[r for r in rows if r.get('decision') and r.get('stage')!='Resultado simulado elegido']
                if decisions:
                    last=next((x for x in reversed(decisions) if x['actor']==agent),decisions[-1])
                    answers['why']=TEAM[last['actor']]['name']+' · '+last['decision']
                answers['alternatives']=adaptive.alternatives(c)
                answers['diagnosis']=c.get('diagnosis','Pendiente de valoración')+' · '+('Triaje '+str(c['level']) if c.get('level') else 'Sin triaje en esta visita')
                if c['status']=='scheduled':
                    answers['next']='Cita de '+c['route']+' en el paso '+str(c['due'])+'.'
                elif c['status']=='awaiting_result':
                    answers['next']='Falta simular el resultado de '+c['nextTitle']+'. Selecciónalo en el hospital.'
                elif c['status']=='in_progress':
                    answers['next']=TEAM[c['nextActor']]['name']+' · '+c['nextTitle']
                personal=[r['decision'] for r in decisions if r['actor']==agent]
                if personal:
                    answers['actions']+=' · '+personal[-1]
                if c.get('referral') and c['status']!='completed':
                    answers['decision']='El alta cierra esta visita. Se ha solicitado '+c['referral']+'.'
            answers['therapy']=treatment.label(c) or 'Todavía no consta ningún tratamiento en esta visita.'
            answers['story']=' · '.join(x['route']+' ('+x['stage']+')' for x in self.cases if x['pid']==c['pid'])
            answer=c['name']+' · '+c['stage']+'. '+answers.get(intent,nxt+' Puedo explicar mis tareas, la cama, las evidencias o la decisión de alta.')
            item=dict(eid=eid,agent=agent,question=question,answer=answer,tick=self.data['tick'],model=model)
            self.data['chat']=(self.data['chat']+[item])[-100:]
            self.save()
        await self.manager.emit({'type':'shift'})
        return item
