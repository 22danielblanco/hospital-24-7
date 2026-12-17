"""Linked synthetic visits. A movement changes an encounter, a return creates one."""
from . import services
from .interop import hl7 as h, fhir as f

TRACKS = (
    ('Seguimiento cardíaco', (6, 11, 5)),
    ('Traumatología y recuperación', (1, 7, 10)),
    ('Estudio neurológico', (5, 4, 5)),
    ('Sesiones de día', (5, 9, 3)),
)
STEPS = {
    'inpatient': ('capacity','Ingreso desde urgencias','urgencias'),
    'monitor1': ('nurse','Primer control en observación','urgencias'),
    'monitor2': ('nurse','Segundo control en observación','urgencias'),
    'move': ('capacity','Traslado a hospitalización médica','hospitalizacion'),
    'handoff': ('records','Derivación emitida','hospitalizacion'),
}
OVERRIDES = {
    (0,1): ('Urgencias → observación → planta','triage urgent ask_ecg ecg inpatient monitor1 monitor2 move'),
    (0,3): ('Primaria · revisión tras cardiología','visit'),
    (1,2): ('Cirugía · artroscopia de rodilla','ask_arth prep arth recover'),
    (1,3): ('Rehabilitación · revisión funcional','ask_physio physio'),
    (2,1): ('Primaria · derivación a neurología','visit'),
    (2,3): ('Primaria · revisión del estudio EEG','visit'),
    (3,1): ('Primaria · analítica previa','visit order sample deliver result'),
}

def visit_plan(track, visit):
    info=services.plan_for(TRACKS[track][1][visit-1])
    if (track,visit) in OVERRIDES:
        title,steps=OVERRIDES[track,visit]
        opening='admit' if info['kind']=='I' else 'register'
        info['plan']=info['plan'][:info['plan'].index(opening)+1]+steps.split()+['check','audit','review','close']
        info['route']=title
    if (track,visit)==(1,3):
        info.update(unit='rehab',pv1='REHAB^01^^HOSP')
    return info

def make_visit(person,slot,visit,born):
    track=slot%len(TRACKS)
    info=visit_plan(track,visit)
    suffix=person['pid'][2:]+'-V'+str(visit)
    case=dict(pid=person['pid'],name=person['name'],birth=person['birth'],eid='E-'+suffix,
              workflow_id='WF-'+suffix,med='MED-'+suffix,order='ORD-'+suffix,specimen='SP-'+suffix,
              index=0,progress=0,stage='En espera',location='entrada',status='queued',visit=visit,
              track=track,series='SER-'+person['pid'],story=TRACKS[track][0],born=born,person_slot=slot,
              itinerary=[visit_plan(track,n)['route'] for n in range(1,4)],**info)
    if visit>1:
        case.update(previous=person['eid'],incoming=person['outgoing'])
    if visit<3:
        case['outgoing']='REF-'+suffix
        case['plan'].insert(case['plan'].index('check'),'handoff')
    if 'booking' in case['plan']:
        case.update(appointment='APT-'+suffix,slot=slot+(visit-1)*8)
    for key in ('sex','avatar'):
        if key in person:
            case[key]=person[key]
    return case

def referral(c,control):
    label=c['referral'] if c.get('adaptive') else c['itinerary'][c['visit']]
    oid=c['outgoing']
    return '\r'.join([h._msh('ORM^O01',control,'REFERRAL'),h._pid(c['pid']),services.pv1(c),
                      f'ORC|NW|{oid}|||SC',f'OBR|1|{oid}||FOLLOWUP^{label}^99H24|||{h.ts()}',''])

async def link(c,enc,read,save):
    series=c['series']
    if c['visit']==1:
        await save(dict(resourceType='EpisodeOfCare',id=series,status='active',type=[{'text':c['story']}],
                        patient={'reference':'Patient/'+c['pid']},period={'start':enc['period']['start']}))
    else:
        prev=read('Encounter',c['previous'])
        req=read('ServiceRequest',c['incoming'])
        if (prev['status']!='finished' or prev['subject']!=enc['subject'] or req['subject']!=enc['subject']
                or req['status']!='active' or req['encounter']['reference']!='Encounter/'+c['previous']):
            raise ValueError('Derivación incompatible con la historia.')
        enc['basedOn']=[{'reference':'ServiceRequest/'+c['incoming']}]
    enc['episodeOfCare']=[{'reference':'EpisodeOfCare/'+series}]

async def movement(ctx,c,step,control,send,read,save):
    transfer=step=='move'
    ward='MED' if transfer else 'UCI' if 'icu' in c['plan'] else 'OBS'
    if not transfer and c.get('ward'):
        ward=c['ward']
    target=next((b for b in ctx.store.get_beds() if b['ward_code']==ward and b['status']=='available'),None)
    if not target:
        return None
    eid=c['eid']
    enc=read('Encounter',eid)
    old_kind=c['kind']
    before=c['pv1']
    if transfer:
        change=ctx.store.transfer_bed(eid,target['bed_id'])
        bed=change['current']
    else:
        bed=ctx.store.allocate_bed(c['pid'],eid,target['bed_id'])
        if not bed:
            return None
    c.update(prior_location=before,kind='I',pv1='{ward_code}^{room}^{bed_number}^HOSP'.format(**bed))
    event='A02' if transfer else 'A06'
    try:
        raw=h.build_adt_a02(c['pid'],eid,c['pv1'],control).replace('ADT^A02^ADT_A02',f'ADT^{event}^ADT_{event}').replace('EVN|A02','EVN|'+event)
        raw=await send(raw)
    except Exception:
        if transfer:
            ctx.store.rollback_bed_transfer(eid,change['previous']['bed_id'],bed['bed_id'])
        else:
            ctx.store.release_beds_for_encounter(eid,'available')
        c.update(kind=old_kind,pv1=before)
        raise
    finally:
        c.pop('prior_location',None)
    c['bed_id']=bed['bed_id']
    updated=f.map_adt_a02(raw,enc)
    moment=updated['location'][-1]['period']['start']
    if not transfer:
        updated['classHistory']=[{'class':enc['class'],'period':{'start':enc['period']['start'],'end':moment}}]
        updated['class']={**enc['class'],'code':'IMP','display':'inpatient encounter'}
    updated['serviceType']={'text':bed['ward_name']}
    await save(updated)
    for b in ([change['previous'],bed] if transfer else [bed]):
        location=read('Location',b['bed_id'])
        occupied=b['status']=='occupied'
        location['operationalStatus']=dict(system='http://terminology.hl7.org/CodeSystem/v2-0116',
              code='O' if occupied else 'H',display='Occupied' if occupied else 'Housekeeping')
        await save(location)
    return (change['previous']['bed_id'] if transfer else services.ROOMS.get(c['unit'],c['unit']))+' → '+bed['bed_id']

def monitor(c,control,step):
    value=(84 if step=='monitor1' else 78)+c['person_slot']
    return '\r'.join([h._msh('ORU^R01',control,'MONITOR'),h._pid(c['pid']),services.pv1(c),
        f"OBR|1||{control}|VITAL^Control de observacion^99H24|||{h.ts()}",
        f"OBX|1|NM|8867-4^Heart rate^LN||{value}|/min^por minuto^UCUM|||||F",''])

def observation(c,raw,step):
    segments=h.parse_segments(raw)
    value=int(h.field_value(segments,'OBX',5))
    return dict(resourceType='Observation',id='HR-'+c['eid']+'-'+step[-1],status='final',
        category=[dict(coding=[dict(system='http://terminology.hl7.org/CodeSystem/observation-category',code='vital-signs')])],
        code=dict(coding=[dict(system='http://loinc.org',code='8867-4',display='Heart rate')]),
        subject={'reference':'Patient/'+c['pid']},encounter={'reference':'Encounter/'+c['eid']},
        effectiveDateTime=f.iso_now(),valueQuantity=dict(value=value,unit='lat/min',system='http://unitsofmeasure.org',code='/min'))


def export_patient(store, snapshot, pid):
    """Use only the versions and envelopes recorded for this patient's visits."""
    from io import BytesIO
    import json
    from zipfile import ZipFile, ZIP_DEFLATED

    visits={c['eid']:c for c in snapshot.get('cases',[]) if c['pid']==pid}
    if not visits:
        raise ValueError('Paciente fuera del turno actual.')
    events=[dict(row) for row in snapshot['history'] if row['eid'] in visits]
    latest={}
    versions={}
    out=BytesIO()

    def dump(data):
        return json.dumps(data,ensure_ascii=False,indent=2)

    with ZipFile(out,'w',ZIP_DEFLATED) as z:
        for i,event in enumerate(events,1):
            case=visits[event['eid']]
            if event['mid']:
                msg=store.get_message(event['mid'])
                if not msg or msg['workflow_id']!=case['workflow_id']:
                    raise ValueError('Mensaje sin vínculo con la visita.')
                base=f"HL7/{i:03d}-{msg['control_id']}"
                event.update(message_file=base+'.hl7',ack_file=base+'-ACK.hl7')
                z.writestr(event['message_file'],msg['raw'])
                z.writestr(event['ack_file'],msg['ack'])
            for ref in event['refs']:
                key=(ref['resourceType'],ref['id'])
                if key not in versions:
                    versions[key]={v['version']:v['resource'] for v in store.get_resource_history(*key)}
                resource=versions[key][ref['version']]
                latest[key]=resource
                z.writestr(f"FHIR/{key[0]}/{key[1]}-v{ref['version']}.json",dump(resource))
        def resolve(value):
            if isinstance(value,list):
                for v in value:
                    resolve(v)
            elif isinstance(value,dict):
                parts=value.get('reference','').split('/')
                if len(parts)==2 and parts[0] in ('Practitioner','Organization','Location') and tuple(parts) not in latest:
                    r=store.get_resource(*parts)
                    if r:
                        latest[tuple(parts)]=r['resource']
                        resolve(r['resource'])
                for v in value.values():
                    resolve(v)
        resolve(list(latest.values()))
        bundle=f.build_bundle(list(latest.values()))
        bundle.pop('total',None)
        z.writestr('Bundle.json',dump(bundle))
        z.writestr('traza.json',dump(dict(patient=pid,tick=snapshot['tick'],visits=list(visits),events=events)))
    return out.getvalue()
