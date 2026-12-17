"""Generate synthetic arrivals on demand. Only the next arrival time is stored."""
from datetime import datetime, timedelta, timezone
import random
import secrets
from . import services, adaptive
from .interop import hl7 as h

# Interval in clock steps and group-size weights for one to four people.
RATES={'slow':(4,9,[85,15,0,0]),'variable':(1,6,[52,28,15,5]),'busy':(1,3,[12,31,34,23])}
EVENTS={'update':('A08','Domicilio actualizado'), 'pending':('A16','Previsión de alta registrada'),
        'withdraw':('A25','Previsión de alta retirada'), 'replan':('A16','Nueva previsión de alta'),
        'void':('A11','Ingreso anulado · cama liberada'), 'undo':('A13','Alta anulada · episodio reabierto')}
STEPS={k:('admissions',title,'admisiones') for k,(_,title) in EVENTS.items()}
STEPS['firstclose']=('admissions','Alta registrada','salida')
GIVEN='Adela Juan Alex Diana Mara Iris Leo Carlos Elisa Laura Rosa Tomas Ana Jaime Raul Bruno Pablo Carmen Sara Hugo Alba Teresa Blanca Vera Ines Marta Joel Daniel Sofia Diego Carla Jose'.split()
FAMILY='Vera Soto Mora Alonso Santos Martin Rios Leon Galan Rojo Saez Castro Vazquez Ruiz Perez Alonso Vela Garcia Torres Robles Casas Pardo Garcia Gil Sanz Lago Rey Conde Vidal'.split()

# Explicit metadata for the fictional identities in this catalogue only.
FEMALE=set('Adela Diana Mara Iris Elisa Laura Rosa Ana Carmen Sara Alba Teresa Blanca Vera Ines Marta Sofia Carla Lara Eva Nora Olga Ada Claudia Julia Silvia Rita'.split())
MALE=set('Juan Alex Leo Carlos Tomas Jaime Raul Bruno Pablo Hugo Joel Daniel Diego Jose Mateo Lucas Mario Andres David'.split())
def identity(c):
    given=c['name'].split()[0]
    sex='F' if given in FEMALE else 'M' if given in MALE else 'U'
    c.update(sex=sex,avatar=(11 if int(c['birth'][:4])<=1961 else 10) if sex=='F' else 9)
    return c

def setup(limit,rate,seed,scenario):
    if rate not in RATES or scenario not in ('adaptive','mixed','transfer','cancel','reopen','delay'):
        raise ValueError('Ritmo o circuito desconocido.')
    return dict(limit=limit,rate=rate,seed=seed if seed is not None else secrets.randbelow(10**9),
                scenario=scenario,next=0,groups=[])

def count(d):
    return sum(len(g['ids']) for g in d['arrivals']['groups'])

def schedule(d):
    a=d['arrivals']
    lo,hi,_=RATES[a['rate']]
    rng=random.Random(f"{a['seed']}:gap:{len(a['groups'])}")
    a['next']=d['tick']+rng.randint(lo,hi) if count(d)<a['limit'] else None

def patient(d,i):
    a=d['arrivals']
    rng=random.Random(f"{a['seed']}:case:{i}")
    names={x['name'] for x in d['cases']}
    while True:
        name=rng.choice(GIVEN)+' '+rng.choice(FAMILY)
        if name not in names:
            break
    mode=a['scenario'] if not i else 'mixed'
    draw=rng.randrange(len(services.ROUTES))
    suffix=f"{d['id']}-{i+1}"
    c=dict(pid='P-'+suffix,eid='E-'+suffix,order='ORD-'+suffix,specimen='SP-'+suffix,
           med='MED-'+suffix,workflow_id='WF-'+suffix,name=name,dynamic=True,born=d['tick'],
           birth=f'{rng.randint(1938,2005)}{rng.randint(1,12):02}{rng.randint(1,28):02}',
           index=0,status='queued',stage='En espera',location='entrada',progress=0)
    if a['scenario']=='adaptive':
        return adaptive.start(c,a,i)
    route={'transfer':12,'cancel':0,'reopen':1,'delay':7}.get(mode,draw)
    c.update(services.plan_for(route))
    p=c['plan']
    if 'booking' in p:
        c.update(appointment='APT-'+suffix,slot=i)
    if mode=='cancel' or (mode=='mixed' and 'admit' in p and rng.random()<.24):
        c['plan']=p[:3]+['void']
        return c
    if mode!='mixed' or rng.random()<.36:
        p.insert(p.index('register' if 'register' in p else 'admit')+1,'update')
        c['street']=f'Calle Simulada {rng.randrange(1,999)}'
    if 'admit' in p or 'move' in p:
        p[-4:-4]=['pending']+(['withdraw','replan'] if mode=='delay' or rng.random()<.35 else [])
    if mode=='reopen' or (route in (1,6) and rng.random()<.35):
        p[-1:-1]=['firstclose','undo','check','audit','review']
    return c

def arrive(shift,manual=False):
    d=shift.data
    a=d['arrivals']
    rng=random.Random(f"{a['seed']}:group:{len(a['groups'])}")
    size=rng.randint(2,4) if manual else rng.choices([1,2,3,4],RATES[a['rate']][2])[0]
    group=[]
    n=count(d)
    for i in range(n,min(n+size,a['limit'])):
        c=identity(patient(d,i))
        shift.db.create_patient_journey(c['eid'],c['pid'],c['name'],c['route'],c['stage'],c['location'],
                                        source='FHIR + HL7',workflow_id=c['workflow_id'])
        shift.cases.append(c)
        group.append(c['eid'])
        booked=c.get('adaptive') and c['kind']=='O'
        shift.log(c,'admissions' if booked else 'welcome','Solicitud de cita' if booked else 'Llegada al hospital',detail=f"Entrada en el paso {d['tick']} · "+c['route'])
    a['groups'].append(dict(tick=d['tick'],ids=group,manual=manual))
    schedule(d)

async def change(c,step,control,send,read,save):
    code=EVENTS[step][0]
    enc=read('Encounter',c['eid'])
    if enc['status']!=('finished' if step=='undo' else 'in-progress'):
        raise ValueError('Estado de episodio incompatible con '+code)
    lines=[h._msh('ADT^'+code,control,'ADT'),'EVN|'+code+'|'+h.ts(),h._pid(c['pid']),services.pv1(c)]
    if code=='A16':
        expected=(h.simulated_time.get() or datetime.now(timezone.utc)).replace(microsecond=0)+timedelta(hours=2 if step=='pending' else 4)
        lines.append('PV2'+'|'*9+expected.strftime('%Y%m%d%H%M%S%z'))
    raw=await send('\r'.join(lines)+'\r')
    if step=='update':
        address=h.field_value(h.parse_segments(raw),'PID',11)
        await save(dict(read('Patient',c['pid']),address=[dict(line=[address])]))
        c['address']=address
        return 'PID-11 → Patient.address · '+address
    if step=='void':
        enc.update(status='cancelled',location=[])
    elif step=='undo':
        enc.update(status='in-progress')
        enc['period'].pop('end',None)
        enc['location'][-1]['status']='active'
        enc['location'][-1].get('period',{}).pop('end',None)
        c.pop('approval',None)
    else:
        ext='https://hospital247.example/fhir/StructureDefinition/pending-discharge'
        enc['extension']=[x for x in enc.get('extension',[]) if x['url']!=ext]
        if code=='A16':
            stamp=h.field_value(h.parse_segments(raw),'PV2',9)
            enc['extension'].append(dict(url=ext,valueDateTime=datetime.strptime(stamp,'%Y%m%d%H%M%S%z').isoformat()))
        elif not enc['extension']:
            enc.pop('extension')
    await save(enc)
    return {'void':'Se conserva el ingreso original en el historial. No se tramita alta.',
            'undo':'Se requiere una nueva auditoría y autorización de Dirección.',
            'withdraw':'El episodio sigue abierto. Se revisará la previsión.'}.get(step,'El alta efectiva requiere autorización de Dirección.')
