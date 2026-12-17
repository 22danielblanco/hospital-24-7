"""Synthetic service catalogue and local HL7 v2 to R4 event adapters."""
from .interop import hl7 as h
from .interop.fhir import iso_now

SPECIALISTS = {
    'family': ('Clara','Atención primaria','Atiende consultas y solicita estudios de seguimiento.'),
    'cardio': ('Samuel','Cardiología','Informa electrocardiogramas y revisa derivaciones.'),
    'neuro': ('Elena','Neurología','Realiza el estudio neurológico y documenta el EEG.'),
    'surgery': ('Inés','Quirófano','Coordina la petición y registra la intervención.'),
    'anesthesia': ('Diego','Anestesia','Registra la preparación anestésica del caso.'),
    'recovery': ('Rosa','Recuperación','Documenta la salida de recuperación posquirúrgica.'),
    'xray': ('Óscar','Radiología','Registra el estudio de imagen y emite el informe.'),
    'day': ('Mar','Hospital de día','Coordina el sillón y documenta la sesión ambulatoria.'),
    'rehab': ('Iván','Rehabilitación','Registra la sesión de recuperación funcional.')
}
SPECIALISTS.update({
    'icu': ('Alicia', 'UCI', 'Supervisa la monitorización y coordina el paso a planta.'),
    'pulmonary': ('Héctor', 'Neumología', 'Coordina la radiografía y registra la espirometría.'),
    'renal': ('Dalia', 'Nefrología', 'Revisa la analítica y registra la sesión de diálisis.'),
    'oncology': ('Sara', 'Oncología', 'Revisa el informe de anatomía patológica y documenta la consulta.'),
    'pathology': ('Kenji', 'Anatomía patológica', 'Estudia la muestra y emite un informe histológico.'),
    'hematology': ('Helena', 'Hematología', 'Estudia la morfología de las células sanguíneas.'),
    'eyes': ('Tomás', 'Oftalmología', 'Realiza e informa el estudio de fondo de ojo.'),
    'ent': ('Leire', 'Otorrinolaringología', 'Documenta el estudio de audición y emite el informe.'),
    'skin': ('Andrés', 'Dermatología', 'Registra la dermatoscopia y solicita el estudio histológico.'),
})
EXTRA_PEOPLE = ['Iris Vidal 19980302','Daniel Ruiz 19701018','Olga Paz 19570829','Lucas Vera 19830321',
                'Ada Rico 19990427','Pablo Nieto 19800418','Claudia Roca 19740609','Mario Villa 19900910',
                'Julia Alba 19671103','Andres Sol 20010916','Silvia Cano 19770515','David Marin 19640229',
                'Alba Torres 19930215','Jaime Pozo 19701204','Rita Mora 19880816','Alex Cruz 20020117']

# Local activity codes. Each order has a distinct placer ID within the visit.
ACTIVITY = {
    'knee':('xray','Estudio de imagen de rodilla','Estudio de rodilla informado'),
    'visit':('family','Consulta de medicina familiar','Consulta registrada'),
    'triage':('welcome','Triaje de urgencias','Acogida registrada en urgencias'),
    'urgent':('doctor','Valoración de urgencias','Valoración registrada'),
    'rx':('xray','Radiografía de muñeca','Estudio de muñeca informado'),
    'chest':('xray','Radiografía de tórax','Estudio de tórax informado'),
    'ecg':('cardio','Electrocardiograma','Trazado de ECG informado'),
    'eeg':('neuro','Electroencefalograma','Registro EEG informado'),
    'surg':('surgery','Cirugía de hernia','Parte quirúrgico de hernia registrado'),
    'arth':('surgery','Artroscopia de rodilla','Parte de artroscopia registrado'),
    'prep':('anesthesia','Preparación anestésica','Preparación registrada'),
    'recover':('recovery','Recuperación posquirúrgica','Paso por recuperación completado'),
    'session':('day','Sesión de hospital de día','Sesión en sillón completada'),
    'physio':('rehab','Rehabilitación funcional','Sesión de rehabilitación completada'),
}
ACTIVITY.update({
    'icu': ('icu', 'Vigilancia intensiva', 'Monitorización registrada'),
    'pulmonary': ('pulmonary', 'Espirometría', 'Espirometría informada'),
    'renal': ('renal', 'Hemodiálisis', 'Sesión de diálisis completada'),
    'oncology': ('oncology', 'Consulta oncológica', 'Consulta oncológica completada'),
    'pathology': ('pathology', 'Histología', 'Informe histológico emitido'),
    'hematology': ('hematology', 'Frotis sanguíneo', 'Frotis informado'),
    'eyes': ('eyes', 'Fondo de ojo', 'Fondo de ojo informado'),
    'ent': ('ent', 'Audiometría', 'Audiometría informada'),
    'skin': ('skin', 'Dermatoscopia', 'Dermatoscopia informada'),
})
ROUTES = [
    ('Cirugía · hernia','I','surgery','ask_surg prep surg recover'),
    ('Urgencias · traumatismo','E','urgencias','triage urgent ask_rx rx'),
    ('Primaria · seguimiento cardíaco','O','family','visit ask_ecg ecg'),
    ('Hospital de día · sesión programada','O','day','med dispense session'),
    ('Neurología · estudio EEG','O','neuro','ask_eeg eeg'),
    ('Primaria · revisión con analítica','O','family','visit order sample deliver result'),
    ('Urgencias · valoración cardiológica','E','urgencias','triage urgent ask_ecg ecg'),
    ('Cirugía · artroscopia','I','surgery','ask_arth prep arth recover physio'),
    ('Radiología · tórax','O','xray','ask_chest chest'),
    ('Hospital de día · control analítico','O','day','order sample deliver result session'),
    ('Primaria · derivación a rehabilitación','O','family','visit ask_physio physio'),
    ('Cardiología · control ECG','O','cardio','ask_ecg ecg')
]
ROUTES.extend([
    ('UCI · Vigilancia intensiva', 'E', 'urgencias', 'triage urgent inpatient ask_icu icu move'),
    ('Neumología · Espirometría', 'O', 'pulmonary', 'ask_chest chest ask_pulmonary pulmonary'),
    ('Nefrología · Hemodiálisis', 'O', 'renal', 'order sample deliver result ask_renal renal'),
    ('Oncología · Consulta oncológica', 'O', 'oncology', 'ask_pathology pathology oncology'),
    ('Anatomía patológica · Histología', 'O', 'pathology', 'ask_pathology pathology'),
    ('Hematología · Frotis sanguíneo', 'O', 'hematology', 'order sample deliver result ask_hematology hematology'),
    ('Oftalmología · Fondo de ojo', 'O', 'eyes', 'ask_eyes eyes'),
    ('Otorrinolaringología · Audiometría', 'O', 'ent', 'ask_ent ent'),
    ('Dermatología · Dermatoscopia', 'O', 'skin', 'ask_skin skin ask_pathology pathology'),
])
REQUESTER={k:k for k in ('surgery','family','cardio','neuro','day')}
REQUESTER.update({k:k for k in ("pulmonary","renal","oncology","hematology","skin")})
ROOMS = {**{k:v[1] for k,v in SPECIALISTS.items()},'urgencias':'Urgencias'}
LOC = {'welcome':'urgencias','doctor':'urgencias'}
STEPS = {'booking':('admissions','Cita programada','admisiones'),'register':('admissions','Atención registrada','admisiones')}
for key,(actor,label,result) in ACTIVITY.items():
    STEPS[key]=(actor,result,LOC.get(actor,actor))
    STEPS['ask_'+key]=('doctor','Solicitud · '+label,'consultas')

def plan_for(i):
    route,kind,room,steps=ROUTES[i%len(ROUTES)]
    start=['welcome','bed','admit'] if kind=='I' else ['welcome','register']
    if kind=='O':
        start=['booking','welcome','register']
    return dict(route=route,kind=kind,unit=room,pv1=room.upper()+'^01^^HOSP',
                plan=start+steps.split()+['check','audit','review','close'])

def pv1(c):
    fields=h._pv1(c['eid'],c['pv1']).split('|')
    fields[2]=c.get('kind','I')
    if 'unit' in c:
        fields[10]=c['pv1'].split('^')[0] if (c.get('series') or c.get('dynamic')) and c['kind']=='I' else c['unit'].upper()
        if c.get('prior_location'):
            fields[6]=c['prior_location']
        fields[7]=''
    return '|'.join(fields)

def registration(c,control):
    return '\r'.join([h._msh('ADT^A04',control,'ADT'),f'EVN|A04|{h.ts()}',h._pid(c['pid']),pv1(c),''])

def request_id(c,key):
    return 'REQ-'+c['eid']+'-'+key

async def activity(c,step,control,send,save,read,outcome_override=None):
    key=step.removeprefix('ask_')
    actor,label,outcome=ACTIVITY[key]
    outcome=outcome_override or outcome
    ordering=step.startswith('ask_')
    requested='ask_'+key in c['plan']
    oid=request_id(c,key)
    message='ORM^O01' if ordering else 'ORU^R01'
    code=key.upper()+'^'+label+'^99H24'
    rows=[h._msh(message,control,'CPOE' if ordering else actor.upper()),h._pid(c['pid']),pv1(c)]
    if requested:
        rows.append(f"ORC|{'NW' if ordering else 'RE'}|{oid}|||{'SC' if ordering else 'CM'}")
    rows.append(f"OBR|1|{oid if requested else ''}|RES-{oid}|{code}|||{h.ts()}")
    if not ordering:
        rows.append(f'OBX|1|TX|{code}||{outcome}||||||F')
    raw=await send('\r'.join(rows)+'\r')
    segments=h.parse_segments(raw)
    def field(seg,n):
        return h.field_value(segments,seg,n)
    local,text,_=field('OBR',4).split('^')
    concept=dict(text=text,coding=[dict(code=local,display=text,system='urn:hospital247:activity')])
    common=dict(subject={'reference':'Patient/'+field('PID',3).split('^')[0]},
                encounter={'reference':'Encounter/'+field('PV1',19)})
    performer={'display':SPECIALISTS.get(actor,('Equipo de urgencias',))[0]}
    if actor in SPECIALISTS:
        performer['reference']='Practitioner/PRO-'+actor
    if ordering:
        await save(dict(resourceType='ServiceRequest',id=field('ORC',2),status='active',intent='order',
                        code=concept,authoredOn=iso_now(),performer=[performer],**common))
        return 'Petición '+oid+' · '+label
    if requested:
        req=read('ServiceRequest',field('OBR',2))
        if req['status']!='active' or req['subject']!=common['subject']:
            raise ValueError('Solicitud incompatible con el episodio')
        common['basedOn']=[{'reference':'ServiceRequest/'+oid}]
    result=field('OBX',5)
    stamp=iso_now()
    if key in ('surg','arth','prep','recover','session','physio','visit','urgent','renal','oncology'):
        await save(dict(resourceType='Procedure',id='PR-'+oid,status='completed',code=concept,
                        performedDateTime=stamp,performer=[{'actor':performer}],outcome={'text':result},**common))
    else:
        await save(dict(resourceType='Observation',id='OBS-'+oid,status='final',code=concept,
                        effectiveDateTime=stamp,performer=[performer],valueString=result,**common))
        if key!='triage':
            report=dict(resourceType='DiagnosticReport',id='DR-'+oid,status='final',code=concept,
                        effectiveDateTime=stamp,issued=stamp,performer=[performer],conclusion=result,
                        result=[{'reference':'Observation/OBS-'+oid}],**common)
            if actor=='xray' and key!='knee':
                await save(dict(resourceType='ImagingStudy',id='IMG-'+oid,status='available',started=stamp,
                                description=text,modality=[{'system':'http://dicom.nema.org/resources/ontology/DCM','code':'DX'}],
                                **common))
                report['imagingStudy']=[{'reference':'ImagingStudy/IMG-'+oid}]
            await save(report)
    if requested:
        await save(dict(req,status='completed'))
    return label+' · '+result
