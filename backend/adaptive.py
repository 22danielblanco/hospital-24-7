"""Synthetic teaching scenarios. Decisions consume only evidence available now.
The probabilities below provide variety, not clinical or epidemiological estimates.
"""
import random
from . import services as svc, treatment
from .interop import fhir as f, hl7 as h

# Presenting complaint, test, consulting department and three possible reports.
PROFILES={
    'knee':('Dolor de rodilla','knee','surgery',('Contusión sin lesión estructural','Limitación funcional de rodilla','Lesión meniscal con bloqueo')),
    'heart':('Palpitaciones','ecg','cardio',('Ritmo regular','Extrasístoles','Arritmia persistente')),
    'lung':('Tos persistente','chest','pulmonary',('Sin alteraciones radiológicas','Cambios bronquiales','Infiltrado pulmonar')),
    'nerve':('Episodio de desconexión','eeg','neuro',('Registro sin anomalías','Actividad inespecífica','Actividad paroxística')),
    'skin':('Lesión cutánea','skin','skin',('Nevus de aspecto benigno','Lesión pigmentada en estudio','Lesión sospechosa')),
    'blood':('Cansancio persistente','hematology','hematology',('Frotis sin anomalías','Anisocitosis','Alteración hematológica en estudio')),
    'eye':('Visión borrosa','eyes','eyes',('Fondo de ojo sin cambios','Cambios retinianos leves','Alteración retiniana')),
    'mass':('Estudio de un nódulo','pathology','oncology',('Lesión benigna','Lesión de comportamiento incierto','Neoplasia confirmada')),
    'ear':('Pérdida de audición','ent','ent',('Audición conservada','Hipoacusia leve','Hipoacusia marcada')),
}
EXTRA={
    **treatment.OPTIONS,
    'pathology':('Lesión benigna','Lesión de comportamiento incierto','Neoplasia cutánea'),
    'pulmonary':('Función conservada','Patrón obstructivo leve','Patrón obstructivo persistente'),
    'reassess':('Mejoría respecto a la visita anterior','Persisten los síntomas','Empeoramiento documentado'),
    'function':('Movilidad recuperada','Limitación funcional residual','Movilidad muy limitada'),
    'consult':('Control desde atención primaria','Revisión en la especialidad','Seguimiento en hospital de día'),
    'course':('Evolución favorable','Necesita seguimiento','Persistencia de hallazgos'),
    'clearance':('Preparación confirmada','Intervención aplazada'),
}
STEPS={
 **treatment.STEPS,
 'consult':('doctor','Interconsulta de especialidad','consultas'),
 'assess':('doctor','Valoración inicial','consultas'),
 'diagnose':('doctor','Diagnóstico de simulación registrado','consultas'),
 'reassess':('doctor','Reevaluación de la derivación','consultas'),
 'course':('nurse','Evolución documentada','hospitalizacion'),
 'function':('rehab','Evaluación funcional','rehab'),
 'clearance':('anesthesia','Evaluación preoperatoria','anesthesia'),
}
PORTALS=('auto','urgencias','family','specialist')

def rng(c,key):
    return random.Random(f"{c['entropy']}:{c['visit']}:{key}")

def start(base,a,i):
    source=random.Random(f"{a['seed']}:intake:{i}")
    complaint=(a['complaint'] if i==0 else 'auto')
    if complaint=='auto':
        if a.get('treatments'):
            complaint=source.choices(list(PROFILES),[16,17,16,10,11,10,4,12,4])[0]
        else:
            complaint=source.choices([k for k in PROFILES if k!='mass'],[23,17,16,10,12,10,6,6])[0]
    symptom,_,specialty,_=PROFILES[complaint]
    entry=a['portal'] if not i else 'auto'
    if entry=='auto':
        entry=source.choices(PORTALS[1:],[50,32,18])[0]
    unit=entry if entry!='specialist' else specialty
    if entry=='specialist' and specialty=='surgery':
        unit='rehab'
    base.update(adaptive=True,entropy=f"{a['seed']}:{i}",person_slot=i,series='SER-'+base['pid'],
        visit=1,complaint=complaint,story=symptom,unit=unit,kind='E' if unit=='urgencias' else 'O',
        pv1=unit.upper()+'^01^^HOSP',route=svc.ROOMS[unit]+' · '+symptom,plan=['welcome'],
        handsOn=(not i and a['interactive']),initialLevel=a['level'] if not i and unit=='urgencias' else 0)
    if a.get('treatments'):
        base.update(treatments=True,complexity=a.get('complexity','varied'))
        if base['kind']=='O':
            base.update(appointment='APT-'+base['eid'][2:],plan=['booking'],location='salida')
    return base

def return_visit(c,tick):
    v=c['visit']+1
    suffix=c['pid'][2:]+'-V'+str(v)
    unit=c['destination']
    keep={k:c[k] for k in ('pid','name','birth','series','entropy','complaint','story','person_slot',
          'handsOn','diagnosis','grade','condition','address','avatar','sex','treatments','complexity',
          'product','rxState','prescription','radiation','delivered','courseState','courseId') if k in c}
    return dict(**keep,purpose=c.get('nextPurpose'),eid='E-'+suffix,workflow_id='WF-'+suffix,order='ORD-'+suffix,specimen='SP-'+suffix,
        med='MED-'+suffix,previous=c['eid'],incoming=c['outgoing'],visit=v,appointment='APT-'+suffix,
        days=c.get('days',0),born=tick,plan=['booking'],index=0,progress=0,status='queued',stage='Pendiente de cita',
        location='salida',kind='O',unit=unit,route=c['referral'],pv1=unit.upper()+'^01^^HOSP',
        adaptive=True,dynamic=True,seen=c.get('seen',[])+[unit])

def clinician(c):
    return 'doctor' if c['unit']=='urgencias' else c['unit']

def actor_for(c,step,default):
    if step in ('rx_choice','rx_control','med'):
        return clinician(c)
    if step=='welcome' and c['kind']=='O':
        return 'admissions'
    if step=='consult':
        return PROFILES[c['complaint']][2]
    if step in ('assess','diagnose','reassess') or step.startswith('ask_'):
        if step=='ask_arth':
            return 'surgery'
        return clinician(c)
    return default

def choices(c,key):
    if key=='triage':
        return ['Nivel '+str(i) for i in range(1,6)]
    _,test,_,reports=PROFILES[c['complaint']]
    if key==test:
        return list(reports)
    return list(EXTRA.get(key,()))

def result(c,key):
    options=choices(c,key)
    if key=='triage' and c.get('initialLevel'):
        return options[c['initialLevel']-1]
    if 'selectedResult' in c:
        return options[c['selectedResult']]
    if key in treatment.OPTIONS:
        weights={'rt_choice':[15,55,30],'rt_control':[70,30],'rt_ready':[96,4],
                 'rx_choice':[12,50,38],'rx_control':[60,28,12]}[key]
    elif key=='triage':
        weights=[3,12,35,34,16]
    elif key=='consult':
        weights=[35,55,10] if c['grade']==1 else [10,65,25]
    elif key=='clearance':
        weights=[88,12]
    elif key in ('function','course','reassess'):
        weights=[30,50,20] if c.get('grade',0)>0 else [65,30,5]
    elif c.get('treatments'):
        weights=([6,29,65] if c['complexity']=='complex' else
                 [9,31,60] if c.get('level',4)<=2 else [22,38,40])
    else:
        weights=[12,38,50] if c.get('level',4)<=2 else [52,35,13] if c.get('level',4)==5 else [33,39,28]
    return rng(c,key).choices(options,weights)[0]

def observation(c,key,read):
    obs=read('Observation','OBS-'+svc.request_id(c,key))
    if (obs['status']!='final' or obs['subject']['reference']!='Patient/'+c['pid']
            or obs['encounter']['reference']!='Encounter/'+c['eid']):
        raise ValueError('Resultado sin confirmar o de otro episodio.')
    return obs['valueString']

async def document(c,key,actor,control,send,read,save):
    label=STEPS[key][1]
    if key=='assess':
        value=c['story']+' · '+svc.ROOMS[c['unit']]
    elif key=='diagnose':
        value=observation(c,c['evidence'],read)
    else:
        value=result(c,key)
    oid=svc.request_id(c,key)
    code=key.upper()+'^'+label+'^99H24'
    raw=await send('\r'.join([h._msh('ORU^R01',control,actor.upper()),h._pid(c['pid']),svc.pv1(c),
        f'OBR|1||RES-{oid}|{code}|||{h.ts()}',f'OBX|1|TX|{code}||{value}||||||F','']))
    value=h.field_value(h.parse_segments(raw),'OBX',5)
    common=dict(subject={'reference':'Patient/'+c['pid']},encounter={'reference':'Encounter/'+c['eid']})
    who={'display':svc.SPECIALISTS.get(actor,('Equipo asistencial',))[0]}
    if actor in svc.SPECIALISTS:
        who['reference']='Practitioner/PRO-'+actor
    if key=='rx_control':
        common['focus']=[{'reference':'MedicationRequest/'+c['prescription']}]
    if key in ('rt_ready','rt_control') and c.get('courseId'):
        common['focus']=[{'reference':'CarePlan/'+c['courseId']}]
    await save(dict(resourceType='Observation',id='OBS-'+oid,status='final',code={'text':label},
                    effectiveDateTime=f.iso_now(),performer=[who],valueString=value,**common))
    if key=='diagnose':
        rid='DX-'+c['eid']
        enc=read('Encounter',c['eid'])
        evidence='Observation/OBS-'+svc.request_id(c,c['evidence'])
        await save(dict(resourceType='Condition',id=rid,code={'text':value},recordedDate=f.iso_now(),
                        evidence=[{'detail':[{'reference':evidence}]}],**common))
        enc['diagnosis']=[{'condition':{'reference':'Condition/'+rid}}]
        await save(enc)
        c['condition']=rid
    return value

def decide(c,step,read):
    """Select exactly one next action. No future visits or outcomes are sampled here."""
    unit=c['unit']
    complaint=c['complaint']
    symptom,test,specialty,_=PROFILES[complaint]
    priority=c.get('level',5)
    def finish(reason):
        return ('pending' if c['kind']=='I' else 'check',reason)
    def refer(to,reason):
        if to in c.get('seen',[]):
            return finish(reason+' · Seguimiento ya realizado.')
        service='Cirugía' if to=='surgery' else svc.ROOMS[to]
        c.update(destination=to,referral=service+' · '+symptom,outgoing='REF-'+c['eid'][2:])
        return 'handoff',reason+' Se solicita otra visita en '+service+'.'
    def follow(reason):
        if complaint=='knee':
            if c['grade']==2 and 'surgery' not in c.get('seen',[]):
                return refer('surgery',reason+' Se valorará la intervención al regreso.')
            return refer('rehab',reason+' Hay que reevaluar la movilidad.')
        if complaint in ('mass','skin') and c.get('evidence')=='pathology' and c['grade']==2:
            return refer('oncology',reason)
        return refer(specialty if specialty!=unit else 'family',reason)
    if step in treatment.STEPS or step in ('med','dispense'):
        report=observation(c,step,read) if step in treatment.OPTIONS else ''
        return treatment.decide(c,step,report,finish)
    if step=='booking':
        return 'welcome','Cita reservada. La nueva atención comenzará al regresar.'
    if step=='welcome':
        return 'register','Se verifica la identidad antes de abrir la atención.'
    if step=='register':
        if unit=='urgencias':
            return 'triage','La entrada por Urgencias requiere clasificar la prioridad.'
        if c.get('purpose') in ('rt','rt_review','rx'):
            return {'rt':'rt_ready','rt_review':'rt_control','rx':'rx_control'}[c['purpose']], 'Se revisa el tratamiento de la visita anterior.'
        if c.get('incoming'):
            return 'reassess','Se revisa la derivación y el diagnóstico previo antes de actuar.'
        return 'assess','Consulta sin triaje de urgencias. Se valora el motivo de entrada.'
    if step=='triage':
        c['level']=choices(c,step).index(observation(c,step,read))+1
        return 'assess',f"Triaje {c['level']}/5. Se actualiza la prioridad en la cola de valoración."
    if step=='assess':
        if priority==1:
            c['ward']='UCI'
            return 'inpatient','Prioridad 1 en este escenario. Se coordina el ingreso antes del estudio.'
        return 'ask_'+test,symptom+' · Se necesita un informe de '+svc.ROOMS[svc.ACTIVITY[test][0]]+'.'
    if step.startswith('ask_'):
        return step[4:],'Petición registrada. El profesional destinatario debe documentar el resultado.'
    if step in (test,'pathology','pulmonary'):
        report=observation(c,step,read)
        grade=choices(c,step).index(report)
        if step=='skin' and grade:
            return 'ask_pathology',report+' · Dermatología solicita confirmación histológica.'
        if step=='chest' and grade==1 and priority>2:
            return 'ask_pulmonary',report+' · Se amplía el estudio funcional.'
        c.update(evidence=step,grade=grade)
        return 'diagnose',report+' · Informe disponible para la valoración del responsable.'
    if step=='diagnose':
        condition=read('Condition',c['condition'])
        dx=condition['code']['text']
        c['diagnosis']=dx
        grade=choices(c,c['evidence']).index(dx)
        c['grade']=grade
        if c['kind']=='I':
            return 'course','La planta recibe el resultado y evalúa cómo ha evolucionado el caso.'
        if c.get('treatments') and c.get('evidence')=='pathology' and grade==2 and priority>2:
            if unit=='oncology':
                return 'oncology','Oncología revisará el hallazgo de Anatomía patológica.'
            return refer('oncology',dx+' · Se requiere valoración oncológica.')
        if priority<=2 or (priority==3 and grade==2 and complaint in ('lung','heart','nerve')):
            c['ward']='UCI' if priority==1 or (priority==2 and grade==2) else 'OBS'
            return 'inpatient',f"Prioridad {priority} y hallazgo «{dx}». Se solicita cama en "+c['ward']+'.'
        if not grade:
            return finish(dx+' · No se ha generado otra indicación de seguimiento.')
        if c.get('treatments') and grade==2 and complaint in ('lung','nerve','blood','heart') and unit!='family':
            c['ward']='MED' if unit!='urgencias' else 'OBS'
            return 'inpatient',dx+' · El equipo solicita una cama para estudiar la evolución.'
        if c.get('treatments') and grade and complaint in ('heart','lung','nerve','blood') and (unit==specialty or grade==1):
            return 'rx_choice',dx+' · Se valora una prescripción simulada con control posterior.'
        if unit!=specialty and complaint not in ('knee','skin') and (unit=='family' or grade==1):
            return 'consult',dx+' · Se solicita una segunda valoración a '+svc.ROOMS[specialty]+'.'
        return follow(dx+'.')
    if step=='consult':
        report=observation(c,step,read)
        target=('family',specialty,'day')[choices(c,step).index(report)]
        reason=svc.ROOMS[specialty]+' propone «'+report+'».'
        if target==unit:
            return finish(reason+' El equipo de origen conserva el seguimiento.')
        return refer(target,reason)
    if step=='inpatient':
        if c['ward']=='UCI':
            return 'icu','Cama de UCI asignada. Se solicita registro de monitorización.'
        if unit=='surgery':
            return 'ask_arth','Preparación confirmada y cama asignada.'
        return 'course','Ingreso registrado. Falta documentar la evolución.'
    if step=='icu':
        return 'move','Monitorización registrada. Se coordina el paso simulado a planta.'
    if step=='move':
        if not c.get('diagnosis'):
            return 'ask_'+test,'Traslado confirmado. Falta estudiar el motivo de ingreso.'
        return 'course','El equipo de planta debe registrar la evolución.'
    if step in ('course','function','reassess'):
        report=observation(c,step,read)
        change=choices(c,step).index(report)
        dx=read('Condition',c['condition'])['code']['text']
        reason=dx+' · '+report+'.'
        if step=='function':
            return refer('rehab',reason) if change else finish(reason)
        if step=='course':
            if c.get('treatments') and c.get('evidence')=='pathology' and c['grade']==2:
                return refer('oncology',reason)
            if c.get('treatments') and c['grade'] and complaint in ('heart','lung','blood','nerve') and not c.get('product'):
                return 'rx_choice',reason+' Se revisa la medicación al alta.'
            return follow(reason) if change else finish(reason)
        if unit=='rehab':
            return ('ask_physio',reason+' Se indica una sesión simulada.') if change else finish(reason)
        if unit=='surgery':
            if not change:
                return finish(reason+' Se descarta la intervención simulada.')
            if c['grade']!=2:
                return refer('rehab',reason)
            return 'clearance',reason+' Anestesia debe revisar la preparación.'
        if unit=='oncology':
            return 'oncology',reason+' Se revisa el informe histológico.'
        if change==2 and unit not in ('family','day') and 'day' not in c.get('seen',[]):
            return refer('day',reason)
        if unit=='day' and change:
            return 'session',reason
        if change and unit not in ('day','family'):
            return refer('family',reason)
        return finish(reason)
    if step=='clearance':
        report=observation(c,step,read)
        if report!=EXTRA[step][0]:
            return refer('family',report+' · Se solicita revisión antes de reconsiderar el ingreso.')
        c['ward']='MED'
        return 'inpatient',report+' · Se solicita plaza para la intervención.'
    if step=='arth':
        return 'recover','Parte quirúrgico confirmado. Recuperación recibe al paciente.'
    if step=='recover':
        return 'function','La necesidad de rehabilitación depende de la valoración funcional.'
    if step=='oncology' and c.get('treatments') and c['grade']==2 and complaint in ('mass','skin'):
        return 'rt_choice','El comité simulado valora vigilancia o un ciclo de radioterapia.'
    if step in ('session','physio','oncology'):
        return finish('Actividad de la derivación completada.')
    if step in ('handoff','pending','check','audit','review'):
        return {'handoff':'pending' if c['kind']=='I' else 'check','pending':'check',
                'check':'audit','audit':'review','review':'close'}[step],''
    raise ValueError('Paso sin regla de continuación · '+step)

def alternatives(c):
    """Describe only the open decision, without predicting the next finding."""
    if c['status']=='scheduled':
        return 'La cita está reservada. En la nueva visita se volverá a valorar la situación.'
    if c['status']=='waiting_approval':
        return 'Puedes autorizar el cierre o devolverlo a auditoría. La cita requiere el cierre de esta visita.'
    if c['status']=='completed':
        return 'Esta visita se cerró.'+(' Consulta la derivación registrada.' if c.get('outgoing') else '')
    if c['status']=='error':
        return 'El episodio está detenido. Revisa la incidencia antes de decidir.'
    key=c['plan'][c['index']].removeprefix('ask_')
    if key=='reassess':
        if c['unit']=='surgery':
            return 'La cita es para valorar. Si el caso simulado mejora se descarta la intervención. Si persiste, Anestesia evaluará la preparación.'
        if c['unit']=='rehab':
            return 'La reevaluación decidirá entre cerrar el seguimiento o registrar una sesión.'
        return 'Se compara el estado actual con el informe anterior para decidir si hace falta seguimiento.'
    if key=='knee' and c.get('level',5)>2:
        return 'El informe puede dejar el episodio sin derivación, abrir seguimiento funcional o motivar una valoración quirúrgica.'
    return {
        'rt_choice':'Oncología puede optar por vigilancia o por un ciclo simulado de tres o cinco sesiones.',
        'rt_ready':'Se puede autorizar una sesión o interrumpir el ciclo sin contabilizarla.',
        'rx_choice':'El equipo puede solicitar seguimiento sin receta o prescribir uno de los dos productos ficticios.',
        'rx_control':'La respuesta permite cerrar el control, pedir una revisión o solicitar observación.',
        'triage':'El nivel cambia la prioridad en la cola y puede adelantar el ingreso.',
        'clearance':'Anestesia puede confirmar la preparación o aplazar la intervención y solicitar revisión.',
        'function':'La movilidad recuperada permite cerrar esta visita sin otra cita. Una limitación residual abre una derivación a Rehabilitación.',
        'consult':'La segunda opinión puede devolver el caso a Primaria, pedir revisión especializada o proponer Hospital de día.',
        'skin':'Según el informe, puede hacer falta otro estudio en Anatomía patológica.',
        'course':'La evolución registrada decidirá si se solicita otra visita.',
    }.get(key,'El equipo se basará en el siguiente informe disponible.' if choices(c,key)
          else 'En este paso no hay una decisión abierta. '+c.get('latestReason','Primero se registrará el motivo de atención.'))
