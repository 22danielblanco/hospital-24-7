import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.simulator import SimulationManager
from backend.store import Store
from backend.v1_features import PharmacyInventory
from backend.interop.hl7 import field_value, parse_segments


class ShiftTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Store(Path(tmp.name)/'shift.db')
        self.db.initialize()
        self.pharmacy = PharmacyInventory(self.db)
        self.pharmacy.initialize()
        await self.boot()

    async def boot(self):
        with patch('backend.simulator.MLLP_PORT', 0):
            self.manager = SimulationManager(self.db, pharmacy=self.pharmacy)
        self.manager.runtime.mode = 'deterministic'
        await self.manager.start()
        self.s = self.manager.shift
        self.addAsyncCleanup(self.manager.stop)

    async def steps(self, count):
        for _ in range(count):
            if self.s.active:
                await self.s.control('step', 1, '')

    async def test_eight_isolated_episodes(self):
        await self.s.start(8, True)
        await self.steps(25)
        self.assertEqual(len(self.db.get_approvals()), 8)
        self.assertEqual(len({c['bed_id'] for c in self.s.cases}), 8)
        self.assertEqual(len(self.db.get_messages()), 30)
        for c in self.s.cases:
            await self.manager.resolve_approval(c['approval'], 'approve')
        await self.steps(8)
        messages = self.db.get_messages(100)
        self.assertEqual(len({m['control_id'] for m in messages}), 38)
        self.assertTrue(all(b['status']=='cleaning' for b in self.db.get_beds() if b['ward_code']!='UCI'))
        for c in self.s.cases:
            self.assertEqual(c['progress'],100)
            for m in messages:
                if m['workflow_id'] != c['workflow_id']:
                    continue
                self.assertEqual(m['status'],'accepted')
                seg = parse_segments(m['raw'])
                self.assertEqual(field_value(seg,'PID',3).split('^')[0],c['pid'])
                self.assertEqual(field_value(seg,'PID',7),c['birth'])
                self.assertEqual(field_value(seg,'PV1',19),c['eid'])
                self.assertEqual(field_value(seg,'PV1',3),c['pv1'])
            if 'order' in c['plan']:
                report=self.db.get_resource('DiagnosticReport','DR-'+c['order'])['resource']
                self.assertEqual(len(report['result']),3)
                for ref in report['result']:
                    obs=self.db.get_resource(*ref['reference'].split('/'))['resource']
                    self.assertEqual(obs['subject']['reference'],'Patient/'+c['pid'])
        self.assertFalse(self.s.active)

    async def test_restart_return_and_resubmit(self):
        await self.s.start(2, True)
        await self.steps(15)
        await self.manager.stop()
        await self.boot()
        self.assertTrue(self.s.data['paused'])
        a,b=self.s.cases
        answer=await self.s.question(a['eid'],'interop','¿Qué evidencias hay?')
        self.assertIn('ORU^R01',answer['answer'])
        self.assertNotIn(b['name'],answer['answer'])
        self.assertEqual(a['status'],'waiting_approval')
        old=a['approval']
        await self.manager.resolve_approval(old,'reject')
        self.assertFalse((await self.manager.resolve_approval(old,'approve'))['ok'])
        await self.manager.resolve_approval(b['approval'],'approve')
        await self.steps(1)
        self.assertEqual(a['status'],'paused')
        self.assertEqual(b['status'],'completed')
        await self.s.control('reopen',1,a['eid'])
        await self.steps(2)
        self.assertNotEqual(a['approval'],old)
        await self.manager.resolve_approval(a['approval'],'approve')
        await self.steps(1)
        self.assertEqual(self.db.get_simulation()['status'],'completed')

    async def test_clock_and_reset(self):
        await self.s.start(3, True)
        self.assertFalse((await self.manager.start_demo())['started'])
        await self.s.control('speed',4,'')
        await self.s.control('play',1,'')
        await asyncio.sleep(.96)
        await self.s.control('pause',1,'')
        tick=self.s.data['tick']
        self.assertGreater(tick,0)
        await asyncio.sleep(.9)
        self.assertEqual(self.s.data['tick'],tick)
        await self.manager.reset()
        self.assertFalse(self.s.restore())
        self.assertFalse(self.s.cases)

    async def test_blocked_beds_request_help_once(self):
        for bed in self.db.get_beds():
            self.db.set_bed_status(bed['bed_id'],'blocked')
        await self.s.start(2,True)
        await self.steps(6)
        a=self.s.cases[0]
        self.assertEqual(sum(r['actor']=='capacity' for r in self.s.data['history']),1)
        bed=next(b for b in self.db.get_beds() if b['ward_code']=='MED')
        self.db.set_bed_status(bed['bed_id'],'available')
        await self.steps(2)
        self.assertEqual(a['bed_id'],bed['bed_id'])
        self.assertIsNotNone(self.db.get_resource('Encounter',a['eid']))

    async def test_stock_shortage_is_local(self):
        item=next(i for i in self.pharmacy.get_inventory() if i['item_id']=='H24-001')
        self.pharmacy.adjust_stock('H24-001',-item['on_hand'],'Prueba de agotamiento')
        await self.s.start(2, True)
        await self.steps(16)
        a,b=self.s.cases
        self.assertIn('Sin stock',a['stage'])
        self.assertEqual(b['status'],'waiting_approval')
        self.pharmacy.adjust_stock('H24-001',1,'Reposición simulada')
        await self.steps(5)
        self.assertEqual(a['status'],'waiting_approval')
        self.assertEqual(len(self.pharmacy.get_reservations()),1)

    async def test_full_hospital_links_and_capacity(self):
        from collections import Counter
        await self.s.start(24,True,0)
        await self.steps(55)
        self.assertEqual(len({c['route'] for c in self.s.cases}),12)
        self.assertEqual(len(self.db.get_agents()),31)
        self.assertEqual(len(self.db.get_approvals()),24)
        self.assertEqual(sum(b['status']=='occupied' for b in self.db.get_beds()),4)
        self.assertEqual(len(self.db.get_appointments()),16)
        for c in self.s.cases:
            enc=self.db.get_resource('Encounter',c['eid'])['resource']
            self.assertEqual(enc['class']['code'],{'O':'AMB','I':'IMP','E':'EMER'}[c['kind']])
            self.assertEqual('bed_id' in c,c['kind']=='I')
            if 'appointment' in c:
                a=self.db.get_resource('Appointment',c['appointment'])['resource']
                self.assertEqual(a['status'],'arrived')
                self.assertEqual(a['participant'][0]['actor']['reference'],'Patient/'+c['pid'])
                self.assertEqual(enc['appointment'][0]['reference'],'Appointment/'+a['id'])
            await self.manager.resolve_approval(c['approval'],'approve')
        await self.steps(24)
        self.assertFalse(self.s.active)
        messages=self.manager.snapshot()['messages']
        self.assertEqual(len(messages),140)
        self.assertEqual(len({m['control_id'] for m in messages}),140)
        self.assertTrue(all(m['status']=='accepted' for m in messages))
        self.assertTrue(all(a['status']=='fulfilled' for a in self.db.get_appointments()))
        resources=self.db.get_resources(2000)
        counts=Counter(r['resourceType'] for r in resources)
        self.assertEqual(counts['Procedure'],30)
        self.assertEqual(counts['ImagingStudy'],4)
        self.assertEqual(counts['DiagnosticReport'],16)
        for r in resources:
            obj=r['resource']
            if r['resourceType']=='DiagnosticReport':
                for ref in obj['result']+obj.get('imagingStudy',[]):
                    child=self.db.get_resource(*ref['reference'].split('/'))['resource']
                    self.assertEqual(child['subject'],obj['subject'])
                    self.assertEqual(child['encounter'],obj['encounter'])
            if r['resourceType']=='ServiceRequest':
                self.assertEqual(obj['status'],'completed')

    async def test_choose_first_route_and_limits(self):
        with self.assertRaises(ValueError):
            await self.s.start(25,True)
        await self.s.start(2,True,4)
        self.assertIn('EEG',self.s.cases[0]['route'])
        await self.steps(18)
        self.assertTrue(all(c['status']=='waiting_approval' for c in self.s.cases))
        self.assertFalse(any(b['status']=='occupied' for b in self.db.get_beds()))

    async def test_specialists_and_legacy_referrals(self):
        from backend.agents.routing import select_specialist_referral
        from backend.agents.knowledge import ProtocolKnowledgeBase
        from backend.agents.workbench import agent_catalog
        from backend.services import SPECIALISTS
        for key in SPECIALISTS:
            self.assertIn(key,ProtocolKnowledgeBase.VALID_AGENTS)
            self.assertIn(key,agent_catalog())
        result=select_specialist_referral(domain='operations',objective='Radiología y rayos, verificar imagen',
            context={},turns=[],participants=['nurse','doctor'])
        self.assertEqual(result['agent_id'],'xray')

    async def test_old_siu_rejection_retries_only_the_failed_step(self):
        from backend.interop import hl7
        build=hl7.build_siu_s12
        def malformed(*args):
            return build(*args).replace('|||30|MIN','||30|MIN')
        await self.s.start(2,True,4)
        with patch.object(hl7,'build_siu_s12',malformed):
            await self.steps(3)
        for c in self.s.cases:
            self.assertTrue(c.pop('failure')['retry'])
            self.assertEqual(c['index'],0)
        # 1.24 saved the error text but did not attach the rejected message.
        for r in self.s.data['history']:
            r.update(mid=None,hl7=None)
        await self.manager.stop()
        await self.boot()
        self.assertTrue(all(c['failure']['retry'] for c in self.s.cases))
        await self.s.control('retry',1,'')
        await self.steps(20)
        self.assertEqual(len(self.db.get_appointments()),2)
        self.assertTrue(all(c['status']=='waiting_approval' for c in self.s.cases))
        with self.assertRaises(ValueError):
            await self.s.control('retry',1,'')
        siu=[m for m in self.db.get_messages() if m['message_type']=='SIU^S12']
        self.assertEqual([m['status'] for m in siu],['rejected']*2+['accepted']*2)
        self.assertEqual(len({m['control_id'] for m in siu}),4)

    async def test_linked_visits_and_patient_export(self):
        import json, zipfile, io
        from backend.continuity import export_patient
        await self.s.start(4,True,longitudinal=True)
        for _ in range(90):
            if not self.s.active:
                break
            await self.steps(1)
            for c in self.s.cases:
                if c['status']=='waiting_approval':
                    await self.manager.resolve_approval(c['approval'],'approve')
        self.assertFalse(self.s.active)
        self.assertEqual(len(self.s.cases),12)
        self.assertEqual(len(self.db.get_messages()),75)
        patient=self.s.cases[0]['pid']
        with zipfile.ZipFile(io.BytesIO(export_patient(self.db,self.s.snapshot(),patient))) as archive:
            entries=json.loads(archive.read('Bundle.json'))['entry']
            resources=[e['resource'] for e in entries]
            visits=[r for r in resources if r['resourceType']=='Encounter']
            self.assertEqual(len(visits),3)
            self.assertEqual(len([r for r in resources if r['resourceType']=='Patient']),1)
            self.assertEqual(len({r['episodeOfCare'][0]['reference'] for r in visits}),1)
            self.assertTrue(all(r['subject']['reference']=='Patient/'+patient for r in visits))
            self.assertEqual(len(visits[0]['location']),3)
            self.assertEqual(visits[0]['classHistory'][0]['class']['code'],'EMER')
            self.assertEqual(visits[0]['class']['code'],'IMP')
            self.assertTrue(all(r['status']=='finished' for r in visits))
            self.assertTrue(all('basedOn' in r for r in visits[1:]))
            self.assertEqual(len(json.loads(archive.read('traza.json'))['visits']),3)

    async def drive(self, limit=150):
        for _ in range(limit):
            if not self.s.active:
                break
            await self.steps(1)
            for c in self.s.cases:
                self.assertNotEqual(c['status'],'error',c.get('failure'))
                if c['status']=='waiting_approval':
                    await self.manager.resolve_approval(c['approval'],'approve')
        self.assertFalse(self.s.active)
        messages=self.db.get_messages(300)
        self.assertTrue(all(m['status']=='accepted' and m['validation']['engine']=='hl7apy' for m in messages))
        self.assertEqual(len(messages),len(set(m['control_id'] for m in messages)))
        first=self.s.cases[0]
        self.enc=self.db.get_resource('Encounter',first['eid'])['resource']
        self.events=[r['hl7'] for r in self.s.data['history'] if r['eid']==first['eid'] and r['hl7']]

    async def test_intensive_care(self):
        await self.s.start(2,True,randomized=True,scenario='transfer',seed=41)
        await self.drive()
        self.assertLess(self.events.index('ADT^A06'),self.events.index('ADT^A02'))
        self.assertIn('ADT^A08',self.events)
        self.assertEqual(self.enc['location'][1]['location']['reference'],'Location/UCI-301')
        self.assertEqual(self.enc['location'][2]['location']['reference'],'Location/MED-201')
        self.assertEqual(self.enc['status'],'finished')
        c=self.s.cases[0]
        self.assertEqual(self.db.get_resource('Patient',c['pid'])['resource']['address'][0]['line'],[c['street']])

    async def test_cancel_admission(self):
        await self.s.start(2,True,randomized=True,scenario='cancel',seed=41)
        await self.drive()
        self.assertEqual(self.events,['ADT^A01','ADT^A11'])
        self.assertEqual(self.enc['status'],'cancelled')
        self.assertNotIn('bed_id',self.s.cases[0])

    async def test_reopen_after_approval(self):
        await self.s.start(2,True,randomized=True,scenario='reopen',seed=41)
        await self.drive()
        self.assertEqual(self.events[-3:],['ADT^A03','ADT^A13','ADT^A03'])
        versions=self.db.get_resource_history('Encounter',self.enc['id'])
        reopened=sorted(versions,key=lambda r:r['version'])[-2]['resource']
        self.assertEqual(reopened['status'],'in-progress')
        self.assertNotIn('end',reopened['period'])
        self.assertEqual(self.enc['status'],'finished')
        self.assertEqual(len(self.db.get_approvals()),3)

    async def test_pending_discharge(self):
        await self.s.start(2,True,randomized=True,scenario='delay',seed=41)
        await self.drive()
        self.assertEqual(self.events[-4:],['ADT^A16','ADT^A25','ADT^A16','ADT^A03'])
        self.assertNotIn('extension',self.enc)
        versions=sorted(self.db.get_resource_history('Encounter',self.enc['id']),key=lambda r:r['version'])
        self.assertNotIn('extension',versions[-3]['resource'])
        self.assertGreater(versions[-2]['resource']['extension'][0]['valueDateTime'],
                           versions[-4]['resource']['extension'][0]['valueDateTime'])

    async def test_floor_two(self):
        await self.s.start(9,True,12)
        await self.drive()
        from backend.services import SPECIALISTS
        self.assertTrue(set(list(SPECIALISTS)[9:]).issubset({r['actor'] for r in self.s.data['history']}))

    async def test_random_shift_controls_and_restore(self):
        await self.s.start(24,True,randomized=True,seed=41,scenario='mixed')
        n=len(self.s.cases)
        self.assertLess(n,24)
        await self.s.control('group',1,'')
        self.assertIn(len(self.s.cases)-n,(2,3,4))
        await self.s.control('slow',1,'')
        a=self.s.data['arrivals']
        self.assertGreaterEqual(a['next'],4)
        expected=self.s.cases[0].pop('avatar')
        self.s.save()
        self.s.restore()
        self.assertEqual(self.s.cases[0]['avatar'],expected)
        self.assertEqual(self.s.data['arrivals'],a)
        n=len(self.s.cases)
        await self.s.control('finish',1,'')
        await self.drive()
        self.assertEqual(len(self.s.cases),n)

    async def test_random_shift(self):
        await self.s.start(24,True,randomized=True,seed=41,scenario='mixed')
        await self.drive()
        self.assertEqual(len({c['name'] for c in self.s.cases}),24)
        self.assertTrue(any(len(g['ids'])>1 for g in self.s.data['arrivals']['groups']))
        self.assertEqual(self.s.data['arrivals']['next'],None)
        for c in self.s.cases:
            self.assertEqual(c['born'],min(r['tick'] for r in self.s.data['history'] if r['eid']==c['eid']))

    async def adaptive_case(self, results, portal='urgencias', complaint='knee', level=4):
        await self.s.start(1,True,randomized=True,seed=41,portal=portal,complaint=complaint,
                           level=level,interactive=True)
        self.assertEqual(self.s.cases[0]['plan'],['welcome' if portal=='urgencias' else 'booking'])
        self.assertNotIn('diagnosis',self.s.cases[0])
        for _ in range(250):
            if not self.s.active:
                break
            c=self.s.cases[-1]
            self.assertLessEqual(len(c['plan'])-c['index'],1)
            if c['status']=='awaiting_result':
                key=c['plan'][-1]
                self.assertIn(key,results)
                if key=='knee':
                    self.assertNotIn('destination',c)
                    self.assertNotIn('diagnosis',c)
                choice=results[key].pop(0) if isinstance(results[key],list) else results[key]
                await self.s.control('result-'+str(choice),1,c['eid'])
                with self.assertRaises(ValueError):
                    await self.s.control('result-0',1,c['eid'])
            if c['status']=='waiting_approval':
                await self.manager.resolve_approval(c['approval'],'approve')
            if c['status']=='scheduled':
                self.assertLess(self.s.data['tick'],c['due'])
                self.assertFalse(self.db.get_resource('Encounter',c['eid']))
                self.s.restore()
            await self.steps(1)
            self.assertNotEqual(c['status'],'error',c.get('failure'))
        self.assertFalse(self.s.active)
        self.assertEqual(len({c['pid'] for c in self.s.cases}),1)
        self.assertEqual(len({c['eid'] for c in self.s.cases}),len(self.s.cases))
        self.assertEqual(self.db.get_resource('EpisodeOfCare',c['series'])['resource']['status'],'finished')
        self.assertTrue(all(m['status']=='accepted' and m['validation']['engine']=='hl7apy'
                            for m in self.db.get_messages()))
        return [v['unit'] for v in self.s.cases]

    async def test_adaptive_no_referral(self):
        self.assertEqual(await self.adaptive_case({'knee':0}),['urgencias'])
        self.assertFalse(self.db.get_appointments())

    async def test_adaptive_non_surgical(self):
        self.assertEqual(await self.adaptive_case({'knee':1,'reassess':1}),['urgencias','rehab'])
        self.assertIn('physio',self.s.cases[1]['plan'])

    async def test_adaptive_improves_before_surgery(self):
        self.assertEqual(await self.adaptive_case({'knee':2,'reassess':0}),['urgencias','surgery'])
        self.assertNotIn('arth',self.s.cases[1]['plan'])

    async def test_adaptive_recovers_without_rehab(self):
        self.assertEqual(await self.adaptive_case({'knee':2,'reassess':1,'clearance':0,'function':0}),
                         ['urgencias','surgery'])
        self.assertIn('arth',self.s.cases[1]['plan'])

    async def test_adaptive_complete_continuity(self):
        import io,zipfile,json
        from backend.continuity import export_patient
        units=await self.adaptive_case({'knee':2,'reassess':1,'clearance':0,'function':1})
        self.assertEqual(units,['urgencias','surgery','rehab'])
        cases=self.s.cases
        for prev,c in zip(cases,cases[1:]):
            enc=self.db.get_resource('Encounter',c['eid'])['resource']
            apt=self.db.get_resource('Appointment',c['appointment'])['resource']
            self.assertEqual(apt['status'],'fulfilled')
            self.assertEqual(enc['basedOn'],apt['basedOn'])
            self.assertGreaterEqual(enc['period']['start'],apt['start'])
            self.assertGreater(apt['start'],self.db.get_resource('Encounter',prev['eid'])['resource']['period']['end'])
            self.assertEqual(c['incoming'],prev['outgoing'])
            self.assertEqual(self.db.get_resource('ServiceRequest',c['incoming'])['resource']['status'],'completed')
        with zipfile.ZipFile(io.BytesIO(export_patient(self.db,self.s.snapshot(),cases[0]['pid']))) as archive:
            entries=json.loads(archive.read('Bundle.json'))['entry']
            kinds=[x['resource']['resourceType'] for x in entries]
            self.assertEqual(kinds.count('Condition'),1)
            self.assertEqual(kinds.count('Encounter'),3)
            self.assertEqual(kinds.count('Patient'),1)

    async def test_adaptive_triage_changes_priority_and_ward(self):
        self.assertEqual(await self.adaptive_case({'knee':0,'course':0},level=1),['urgencias'])
        plan=self.s.cases[0]['plan']
        self.assertLess(plan.index('icu'),plan.index('knee'))
        self.assertIn('move',plan)

    async def test_adaptive_peer_review(self):
        self.assertEqual(await self.adaptive_case({'ecg':2,'consult':1,'reassess':0},
                         portal='family',complaint='heart'),['family','cardio'])
        self.assertNotIn('triage',self.s.cases[0]['plan'])
        self.assertTrue(any(r['actor']=='cardio' and r.get('decision') and 'propone' in r['decision']
                            for r in self.s.data['history']))

    async def test_adaptive_further_evidence(self):
        self.assertEqual(await self.adaptive_case({'skin':1,'pathology':2,'reassess':1,'rt_choice':0,'rt_control':0},
                         portal='family',complaint='skin'),['family','oncology','oncology'])
        self.assertIn('pathology',self.s.cases[0]['plan'])

    async def test_adaptive_24_people(self):
        await self.s.start(24,True,randomized=True,seed=41)
        await self.drive(300)
        self.assertEqual(len({c['pid'] for c in self.s.cases}),24)
        self.assertGreater(len(self.s.cases),24)
        self.assertEqual(sum(len(g['ids']) for g in self.s.data['arrivals']['groups']),24)
        self.assertTrue(all(m['status']=='accepted' for m in self.db.get_messages(1200)))

    async def test_adaptive_explains_pending_decision(self):
        await self.s.start(1,True,randomized=True,seed=41,portal='urgencias',complaint='knee',level=4,interactive=True)
        await self.steps(5)
        c=self.s.cases[0]
        self.assertEqual(c['status'],'awaiting_result')
        before=list(c['plan'])
        reply=await self.s.question(c['eid'],'xray','¿Qué alternativas hay?')
        self.assertIn('quirúrgica',reply['answer'])
        self.assertEqual(before,c['plan'])
        self.assertNotIn('diagnosis',c)

    async def test_scheduled_primary_care(self):
        await self.adaptive_case({'ecg':0},portal='family',complaint='heart')
        c=self.s.cases[0]
        self.assertEqual(self.db.get_resource('Encounter',c['eid'])['resource']['class']['code'],'AMB')
        messages=self.db.get_messages()
        self.assertEqual([m['message_type'] for m in messages[:2]],['SIU^S12','ADT^A04'])
        self.assertNotIn('triage',c['plan'])
        for m in messages:
            seg=parse_segments(m['raw'])
            self.assertEqual(field_value(seg,'PV1',2),'O')
            self.assertEqual(field_value(seg,'PV1',3),'FAMILY^01^^HOSP')
            self.assertEqual(field_value(seg,'PV1',10),'FAMILY')
            self.assertNotIn('URGENCIAS',m['raw'])

    async def test_ambulatory_drugs(self):
        await self.adaptive_case({'ecg':1,'rx_choice':2,'rx_control':0},portal='family',complaint='heart')
        first,second=self.s.cases
        self.assertEqual(first['product'],'H24-002')
        self.assertEqual(self.pharmacy.get_inventory()[1]['on_hand'],4)
        self.assertEqual(second['rxState'],'Buena respuesta')
        request=self.db.get_resource('MedicationRequest',first['med'])['resource']
        supply=self.db.get_resource('MedicationDispense','DISP-'+first['med'])['resource']
        self.assertEqual(request['medicationCodeableConcept'],supply['medicationCodeableConcept'])
        self.assertEqual(request['medicationCodeableConcept']['coding'][0]['code'],'H24-002')
        self.assertEqual(supply['authorizingPrescription'][0]['reference'],'MedicationRequest/'+first['med'])

    async def test_adverse_followup(self):
        await self.adaptive_case({'ecg':1,'rx_choice':1,'rx_control':2,'course':0},portal='family',complaint='heart')
        last=self.s.cases[-1]
        self.assertIn('inpatient',last['plan'])
        self.assertEqual(last['kind'],'I')
        self.assertFalse(any('Urgencias' in r['detail'] for r in self.s.data['history']))
        msg=next(m for m in self.db.get_messages() if m['message_type']=='ADT^A06')
        self.assertTrue(field_value(parse_segments(msg['raw']),'PV1',6).startswith('FAMILY^'))

    async def test_cycle_and_identity(self):
        await self.adaptive_case({'pathology':2,'reassess':1,'rt_choice':2,'rt_ready':0,'rt_control':0},portal='family',complaint='mass')
        last=self.s.cases[-1]
        plan=self.db.get_resource('CarePlan',last['courseId'])['resource']
        self.assertEqual(plan['status'],'completed')
        self.assertEqual(len(plan['activity'][0]['outcomeReference']),5)
        self.assertEqual(len({c['eid'] for c in self.s.cases if 'rt_session' in c['plan']}),5)
        self.assertEqual(len({c['avatar'] for c in self.s.cases}),1)
        self.assertEqual(last['sex'],'F')
        self.assertIn(last['avatar'],(10,11))
        self.assertTrue(all(field_value(parse_segments(m['raw']),'PID',8)=='F' for m in self.db.get_messages()))
        self.assertEqual(self.db.get_resource('Patient',last['pid'])['resource']['gender'],'female')

    async def test_interrupted_cycle(self):
        await self.adaptive_case({'pathology':2,'rt_choice':1,'rt_ready':[0,1],'rt_control':0},portal='specialist',complaint='mass')
        c=self.s.cases[-1]
        self.assertEqual(c['delivered'],1)
        plan=self.db.get_resource('CarePlan',c['courseId'])['resource']
        self.assertEqual(plan['status'],'revoked')
        self.assertEqual(len(plan['activity'][0]['outcomeReference']),1)
        self.assertEqual(self.db.get_resource('ServiceRequest','ORD-'+c['courseId'])['resource']['status'],'revoked')

    async def test_gender_catalogue(self):
        from backend.arrivals import GIVEN,identity
        from backend.shift import PEOPLE
        for n in GIVEN+[p.split()[0] for p in PEOPLE]:
            c=identity(dict(name=n,birth='19760101'))
            self.assertIn(c['sex'],('M','F'))
            self.assertEqual(c['avatar'],9 if c['sex']=='M' else 10)
