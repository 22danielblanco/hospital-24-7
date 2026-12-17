"""Fictional therapies for the teaching simulator. No clinical dosing or indications."""
from .interop import hl7 as h, fhir as f
from . import services

PRODUCTS={
 'H24-001':'Preparado de simulación H24-001',
 'H24-002':'Solución de simulación H24-002',
}
STEPS={
 'rt_order':('oncology','Plan de radioterapia registrado','oncology'),
 'rt_session':('oncology','Sesión de radioterapia registrada','oncology'),
 'rt_hold':('oncology','Ciclo interrumpido para revisión','oncology'),
 'rt_control':('oncology','Evaluación del ciclo','oncology'),
 'rt_ready':('oncology','Revisión previa a la sesión','oncology'),
 'rt_choice':('oncology','Decisión del equipo de Oncología','oncology'),
 'rx_choice':('doctor','Revisión del tratamiento','consultas'),
 'rx_control':('doctor','Control de la medicación','consultas'),
}
OPTIONS={
 'rt_choice':('Vigilancia sin radioterapia','Ciclo simulado de 3 sesiones','Ciclo simulado de 5 sesiones'),
 'rt_ready':('Sesión autorizada','Interrumpir el ciclo y revisar'),
 'rt_control':('Evolución favorable','Continuar seguimiento en Hospital de día'),
 'rx_choice':('Seguimiento sin prescripción','Prescribir preparado H24-001','Prescribir solución H24-002'),
 'rx_control':('Buena respuesta','Respuesta insuficiente','Intolerancia simulada')
}
def label(c):
    if 'radiation' in c:
        return 'Radioterapia · '+str(c.get('delivered',0))+' de '+str(c['radiation'])+' sesiones · '+c['courseState']
    if c.get('product'):
        return 'Farmacia · '+c['product']+' · '+c['rxState']
    return ''

def refer(c,unit,reason,title,intent):
    c.update(destination=unit,referral=title,outgoing='REF-'+c['eid'][2:],nextPurpose=intent)
    return 'handoff',reason+' Se solicita '+title+'.'

def next_session(c):
    return refer(c,'oncology','El plan sigue abierto.',
        f"Radioterapia · sesión {c['delivered']+1} de {c['radiation']}",'rt')

def decide(c,step,report,finish):
    if step=='rt_choice':
        n=(0,3,5)[OPTIONS[step].index(report)]
        if not n:
            return refer(c,'oncology',report+'.','Oncología · control','rt_review')
        c.update(radiation=n,delivered=0,courseState='pendiente',courseId='RT-'+c['eid'])
        return 'rt_order',report+'. Se requiere una orden antes de reservar.'
    if step=='rt_order':
        return next_session(c)
    if step=='rt_ready':
        return ('rt_session' if report==OPTIONS[step][0] else 'rt_hold'),report+'.'
    if step in ('rt_session','rt_hold'):
        if c['courseState']=='en curso':
            return next_session(c)
        return refer(c,'oncology',label(c)+'.','Oncología · control del ciclo','rt_review')
    if step=='rt_control':
        if report==OPTIONS[step][1]:
            return refer(c,'day',report+'.','Hospital de día · revisión','day_review')
        return finish(report+'.')
    if step=='rx_choice':
        idx=OPTIONS[step].index(report)
        if not idx:
            return refer(c,'family',report+'.','Primaria · control de evolución','checkup')
        c.update(product=list(PRODUCTS)[idx-1],rxState='pendiente de receta')
        return 'med',report+' · Orden de uso exclusivamente ficticio.'
    if step=='med':
        return 'dispense','Farmacia debe comprobar la receta y las existencias.'
    if step=='dispense':
        return refer(c,'family','Dispensación confirmada.','Primaria · control de '+c['product'],'rx')
    if step=='rx_control':
        c['rxState']=report
        if report==OPTIONS[step][0]:
            return finish(report+'. Se cierra el control.')
        if report==OPTIONS[step][2]:
            c['ward']='OBS'
            return 'inpatient',report+' · El escenario requiere observación hospitalaria.'
        return refer(c,'day',report+'.','Hospital de día · revisión del tratamiento','day_review')
    raise ValueError('Actuación de tratamiento no reconocida.')

async def radiation(c,step,control,send,read,save):
    rid=c['courseId']
    oid='ORD-'+rid
    pid,eid=c['pid'],c['eid']
    patient={'reference':'Patient/'+pid}
    reason=[{'reference':'Condition/'+c['condition']}]
    doctor={'reference':'Practitioner/PRO-oncology'}
    visit={'reference':'Encounter/'+eid}
    order={'reference':'ServiceRequest/'+oid}
    code='RT^Radioterapia simulada^99H24'
    if step=='rt_order':
        lines=[h._msh('ORM^O01',control,'ONCOLOGY'),h._pid(pid),services.pv1(c),
               'ORC|NW|'+oid+'|||SC',f"OBR|1|{oid}||{code}|||{h.ts()}||||||{c['radiation']} sesiones simuladas"]
        await send('\r'.join(lines)+'\r')
        await save(dict(resourceType='ServiceRequest',id=oid,status='active',intent='order',
             subject=patient,encounter=visit,performer=[doctor],code={'text':'Radioterapia simulada'},
             reasonReference=reason,quantityQuantity={'value':c['radiation'],'unit':'sesiones'},authoredOn=f.iso_now()))
        await save(dict(resourceType='CarePlan',id=rid,status='active',intent='plan',subject=patient,encounter=visit,
             author=doctor,addresses=reason,title=f"Radioterapia simulada · {c['radiation']} sesiones",
             activity=[{'reference':order}],period={'start':f.iso_now()}))
        c['courseState']='en curso'
        return label(c)
    plan=read('CarePlan',rid)
    req=read('ServiceRequest',oid)
    done=c['delivered']
    if (any(r['status']!='active' or r['subject']!=patient for r in (plan,req))
        or done>=c['radiation'] or len(plan['activity'][0].get('outcomeReference',[]))!=done):
        raise ValueError('El plan de radioterapia no coincide con la sesión.')
    hold=step=='rt_hold'
    note='Ciclo interrumpido sin administrar sesión' if hold else f"Sesión {done+1} de {c['radiation']} registrada"
    lines=[h._msh('ORU^R01',control,'ONCOLOGY'),h._pid(pid),services.pv1(c),
           f"OBR|1|{oid}|RES-{eid}|{code}|||{h.ts()}",f'OBX|1|TX|{code}||{note}||||||F']
    await send('\r'.join(lines)+'\r')
    if not hold:
        proc='PROC-'+eid
        await save(dict(resourceType='Procedure',id=proc,status='completed',subject=patient,encounter=visit,
            basedOn=[order,{'reference':'ServiceRequest/'+c['incoming']}],reasonReference=reason,
            code={'text':'Radioterapia simulada · '+note},performedDateTime=f.iso_now(),performer=[{'actor':doctor}]))
        plan['activity'][0].setdefault('outcomeReference',[]).append({'reference':'Procedure/'+proc})
        done+=1
    if hold or done==c['radiation']:
        plan.update(status='revoked' if hold else 'completed')
        plan['period']['end']=f.iso_now()
        await save(dict(req,status=plan['status']))
    await save(plan)
    c.update(delivered=done,courseState='interrumpido' if hold else 'completado' if done==c['radiation'] else 'en curso')
    return note
