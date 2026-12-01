import ast
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'agent'))
import enhance_state as state
import enhance_policy as policy


def load_callbacks(file):
    # Exercise the actual callbacks without registering native Maa libraries in
    # this process. Full IPC coverage is provided by the integration suite.
    class Registry:
        custom_action=staticmethod(lambda name: lambda cls: cls)
        custom_recognition=staticmethod(lambda name: lambda cls: cls)
    ns={'AgentServer':Registry, 'CustomAction':object,
        'CustomRecognition':NS(AnalyzeResult=lambda **kw:NS(**kw)), 'st':state,
        'logger':NS(debug=lambda *a:None,info=lambda *a:None,error=lambda *a:None)}
    # A proper class is required for the recognition callback base.
    ns['CustomRecognition']=type('Recognition',(),{'AnalyzeResult':staticmethod(lambda **kw:NS(**kw))})
    for name in ['stat_kind','material_value','result_kind','read_retry','detail_from','material_decision','result_decision']:
        ns[name]=getattr(policy,name)
    tree=ast.parse((ROOT/'agent'/file).read_text('utf-8'))
    tree.body=[n for n in tree.body if not isinstance(n,(ast.Import,ast.ImportFrom))]
    exec(compile(tree,file,'exec'),ns)
    return ns


class EnhancementTests(unittest.TestCase):
    def setUp(self):
        state.states.clear()

    def test_unknown_is_not_zero_or_max(self):
        for text in [None,'','??','O','MAX?']:
            self.assertEqual(policy.stat_kind(text),'unknown')
            self.assertIsNone(policy.material_value(text))
            self.assertIsNone(policy.result_kind(text))
        self.assertEqual(policy.material_value('０'),0)
        self.assertEqual(policy.stat_kind('ＭＡＸ'),'max')
        self.assertEqual(policy.stat_kind('＋１２'),'available')

    def test_unknown_material_does_not_poison_state(self):
        st=state.get(1);st.attributes=['火力','鱼雷']
        for values in [{},{'火力':0,'鱼雷':None},{'火力':0,'鱼雷':'bad'}]:
            self.assertEqual(policy.material_decision(st,values),'unknown')
            self.assertEqual(st.depleted,set())
        self.assertEqual(policy.material_decision(st,{'火力':0,'鱼雷':5}),'enhance')
        self.assertEqual(st.depleted,{'火力'})

    def test_unknown_result_does_not_mark_exhausted(self):
        st=state.get(1);st.attributes=['火力','鱼雷']
        self.assertEqual(policy.result_decision(st,{'火力':'可强化','鱼雷':None}),'unknown')
        self.assertEqual(st.depleted,set())
        self.assertEqual(policy.result_decision(st,{'火力':'MAX','鱼雷':'MAX'}),'complete')

    def test_task_reset_is_isolated(self):
        state.get(1).depleted.add('火力');state.get(2).ship_name='second'
        state.reset(1)
        self.assertEqual(state.get(1).depleted,set())
        self.assertEqual(state.get(2).ship_name,'second')

    def test_retry_uses_fresh_frames_and_stops_after_three_attempts(self):
        images=[]
        class Controller:
            cached_image=0
            def post_screencap(self):
                self.cached_image+=1
                return NS(wait=lambda:NS(succeeded=True))
        controller=Controller();context=NS(tasker=NS(controller=controller))
        with patch('enhance_policy.time.sleep'):
            result=policy.read_retry(context,0,lambda image:images.append(image),lambda value:False)
        self.assertIsNone(result);self.assertEqual(images,[0,1,2])

    def test_all_stat_misses_never_select_an_upgrade_ship(self):
        reco=load_callbacks('my_reco.py')
        context=NS(run_recognition=lambda *a,**kw:None)
        for upgrade in [False,True]:
            result=reco['selection'](context,None,state.get(1),upgrade)
            self.assertEqual(result['status'],'unknown')
            self.assertNotIn('box',result)

    def test_action_reuses_recognition_and_never_clicks_unknown(self):
        callbacks=load_callbacks('my_action.py');routes=[]
        context=NS(override_next=lambda node,route:routes.append(route) or True)
        detail=NS(hit=True,best_result=NS(detail={'status':'unknown'}))
        arg=NS(task_detail=NS(task_id=1),reco_detail=detail,node_name='选船并挑一艘')
        self.assertTrue(callbacks['ApplyShipSelection']().run(context,arg))
        self.assertEqual(routes,[['强化识别失败']])
        state.get(1).attributes=['火力']
        arg.reco_detail.best_result.detail={'火力':5}
        self.assertTrue(callbacks['JudgeMaterial']().run(context,arg))
        self.assertEqual(routes[-1][-1],'点确定进强化确认')
        # context deliberately lacks run_recognition and a controller.

    def test_malformed_custom_detail_is_unknown(self):
        reco=NS(hit=True,best_result=NS(detail='{broken'))
        self.assertEqual(policy.detail_from(reco),{})
        reco.best_result.detail=json.dumps(json.dumps({'火力':5}))
        self.assertEqual(policy.detail_from(reco),{'火力':5})

    def test_read_attributes_retries_only_missing_entries(self):
        reco=load_callbacks('my_reco.py')
        st=state.get(7);st.attributes=['火力','鱼雷','装甲']
        calls=[]
        class Controller:
            cached_image=1
            def post_screencap(self):
                self.cached_image+=1
                return NS(wait=lambda:NS(succeeded=True))
        def run_recognition(name,image,pipeline_override=None):
            roi=pipeline_override[name]['roi']
            calls.append((image,tuple(roi)))
            if roi==reco['MATERIAL_ROIS']['鱼雷'] and image==1:
                return None
            return NS(hit=True,best_result=NS(text='5'))
        context=NS(run_recognition=run_recognition,tasker=NS(controller=Controller()))
        argv=NS(task_detail=NS(task_id=7),image=1)
        with patch('enhance_policy.time.sleep'):
            res=reco['read_attributes'](context,argv,reco['MATERIAL_ROIS'],'读素材数值',policy.material_value)
        self.assertEqual(res.detail,{'火力':5,'鱼雷':5,'装甲':5})
        # Attempt 1 reads all 3; attempt 2 only re-reads the missing '鱼雷' slot.
        self.assertEqual(len(calls),4)
        self.assertEqual(calls[-1],(2,tuple(reco['MATERIAL_ROIS']['鱼雷'])))

    def test_selection_short_circuits_on_unknown_stat(self):
        reco=load_callbacks('my_reco.py')
        calls=[]
        def run_recognition(name,image,pipeline_override=None):
            calls.append(pipeline_override[name]['roi'])
            return None
        context=NS(run_recognition=run_recognition)
        result=reco['selection'](context,None,state.get(8),False)
        self.assertEqual(result['status'],'unknown')
        # 5 ship slots x 1 stat call each (short-circuited on first unknown) instead of 20 calls.
        self.assertEqual(len(calls),len(reco['船位表']))


    def test_failure_node_stops_the_task(self):
        nodes=json.loads((ROOT/'assets/resource/pipeline/拆船与强化.json').read_text('utf-8'))
        self.assertEqual(nodes['强化识别失败']['action'],'StopTask')
        self.assertEqual(nodes['强化识别失败'].get('next',[]),[])


if __name__=='__main__':unittest.main()
