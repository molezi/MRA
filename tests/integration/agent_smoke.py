"""Real MaaFramework + Agent IPC tests using screenshots, never a game/device.

Run with the same Python/maafw version used by the package or compatibility CI.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import platform

ROOT=Path(__file__).resolve().parents[2]
PACKAGE=Path(os.environ['MRA_SMOKE_PACKAGE']).resolve() if os.environ.get('MRA_SMOKE_PACKAGE') else None
AGENT_ROOT=PACKAGE/'agent' if PACKAGE else ROOT/'agent'
RESOURCE_ROOT=PACKAGE/'resource' if PACKAGE else ROOT/'assets/resource'
sys.path.insert(0,str(AGENT_ROOT))
sys.path.insert(0,str(ROOT/'tests'))
if PACKAGE:
    system={'Windows':'win','Darwin':'osx','Linux':'linux'}[platform.system()]
    arch='arm64' if platform.machine().lower() in ('arm64','aarch64') else 'x64'
    candidates=[PACKAGE/'runtimes'/f'{system}-{arch}'/'native',PACKAGE/'maafw',PACKAGE]
    library='MaaFramework.dll' if system=='win' else 'libMaaFramework.dylib' if system=='osx' else 'libMaaFramework.so'
    native=next((p for p in candidates if (p/library).is_file()),None)
    # Source-only fixtures may deliberately use the installed Python core.
    if native is not None:os.environ['MAAFW_BINARY_PATH']=str(native)


def server(identifier):
    sys.path.insert(0,str(Path(__file__).parent))
    from runtime import run_agent
    run_agent(['my_action','my_reco','decisive_pursuit','smoke_callbacks'],[identifier])


def main():
    import numpy as np
    from maa.resource import Resource
    from maa.agent_client import AgentClient
    from maa.controller import CustomController
    from maa.tasker import Tasker, LoggingLevelEnum
    from decisive_vision import resize, templates

    Tasker.set_stdout_level(LoggingLevelEnum.Error)
    if os.environ.get('MRA_SMOKE_LOG'):
        Tasker.set_log_dir(Path(os.environ['MRA_SMOKE_LOG']))
    from synthetic_screens import screens
    images=screens()
    images['resource']=images['map'].copy()
    images['resource'][62:78,273:289]=resize(templates()['resource_box'],16,16)
    images['unknown']=np.zeros_like(images['map'])

    class Screens(CustomController):
        def __init__(self):
            self.clicks=[];self.phase='map';self.decision='sunk';self.connected_once=False
            super().__init__()
        def connect(self):self.connected_once=True;return True
        def request_uuid(self):return 'mra-offline-smoke'
        def get_features(self):return 0
        def start_app(self,*args):return True
        def stop_app(self,*args):return True
        def screencap(self):return resize(images[self.phase],1280,720)
        def click(self,x,y):
            self.clicks.append((x,y))
            if len(self.clicks)==2:self.phase=self.decision
            return True
        def swipe(self,*args):return True
        def touch_down(self,*args):return True
        def touch_move(self,*args):return True
        def touch_up(self,*args):return True
        def click_key(self,*args):return True
        def input_text(self,*args):return True
        def key_down(self,*args):return True
        def key_up(self,*args):return True

    def action(name, params=None):
        return {'type':'Custom','param':{'custom_action':name,'custom_action_param':params or {}}}
    def values(detail):
        return {'type':'Custom','param':{'custom_recognition':'smoke_values','custom_recognition_param':detail}}
    def wait(job, timeout=25):
        deadline=time.monotonic()+timeout
        while not job.done and time.monotonic()<deadline:time.sleep(.03)
        if not job.done:raise AssertionError('Native task timed out')
        assert job.succeeded,job.status

    with tempfile.TemporaryDirectory(prefix='mra-agent-smoke-') as temporary:
        folder=Path(temporary)
        print('Native smoke: loading resources',flush=True)
        resource=Resource();assert resource.use_cpu()
        wait(resource.post_bundle(RESOURCE_ROOT))
        print('Native smoke: connecting Agent',flush=True)
        resource.override_pipeline({'重新连接':{'enabled':False}})
        client=AgentClient();assert client.bind(resource);assert client.set_timeout(5000)
        env=dict(os.environ,MRA_DEBUG_DIR=str(folder/'debug'),PYTHONIOENCODING='utf-8')
        process_output=(folder/'agent-output.log').open('w',encoding='utf-8')
        code="import runpy,sys;sys.path.insert(0,"+repr(str(AGENT_ROOT))+");runpy.run_path("+repr(str(Path(__file__).resolve()))+",run_name='__main__')"
        def start_child(current_client=None, extra_env=None):
            current_client=current_client or client
            return subprocess.Popen([sys.executable,'-u','-c',code,'--server',current_client.identifier],cwd=folder,
                env=dict(env,**(extra_env or {})),stdout=process_output,stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        child=start_child()
        try:
            assert client.connect(),'Agent connection failed'
            required={'decisive_capture_map','decisive_begin_battle','decisive_choose_pursuit','apply_ship_selection','judge_material'}
            assert required <= set(client.custom_action_list)
            screen=Screens();wait(screen.post_connection())
            tasker=Tasker();assert tasker.bind(resource,screen)

            def run(entry,nodes):
                # Each call is a new native task; callbacks must not reuse prior state.
                for node in nodes.values():node.update(pre_delay=0,post_delay=0,post_wait_freezes=0,rate_limit=0)
                job=tasker.post_task(entry,nodes);wait(job)
                return tasker.get_task_detail(job.job_id)

            def pursuit_nodes(boss=False):
                visual={'recognition':'ColorMatch','lower':[0,0,0],'upper':[255,255,255]}
                return {
                    'SmokeMap':{**visual,'action':action('decisive_capture_map'),'next':['SmokeStart']},
                    'SmokeStart':{**visual,'action':action('decisive_begin_battle',{'boss':boss}),'next':['SmokeChoose']},
                    'SmokeChoose':{**visual,'action':action('decisive_choose_pursuit')},
                    '决战追击点击':{'recognition':'DirectHit','action':'Click','target':[100,100],'next':[]},
                    '决战追击放弃':{'recognition':'DirectHit','action':'Click','target':[200,200],'next':[]}}

            for scenario,map_name,decision,boss,expected in [
                ('sunk','map','sunk',False,(200,200)),
                ('alive','map','alive',False,(100,100)),
                ('boss','map','sunk',True,(100,100)),
                ('resource','resource','sunk',False,(100,100)),
                ('unknown-map','unknown','sunk',False,(100,100)),
                ('reset-after-boss','map','sunk',False,(200,200))]:
                screen.clicks=[];screen.phase=map_name;screen.decision=decision
                run('SmokeMap',pursuit_nodes(boss))
                assert screen.clicks[-1]==expected,(scenario,screen.clicks)
                print('PASS pursuit:',scenario,flush=True)

            # MFAAvalonia starts its Agent per MaaProcessor/instance. Match that
            # ownership: two resources/transports/processes, not two taskers on
            # one SDK context (which the SDK does not safely snapshot concurrently).
            other_resource=Resource();assert other_resource.use_cpu()
            wait(other_resource.post_bundle(RESOURCE_ROOT))
            other_resource.override_pipeline({'重新连接':{'enabled':False}})
            other_client=AgentClient();assert other_client.bind(other_resource);assert other_client.set_timeout(5000)
            other_child=start_child(other_client,{'MRA_DEBUG_DIR':str(folder/'debug-other')})
            try:
                assert other_client.connect()
                other=Screens();wait(other.post_connection())
                other_tasker=Tasker();assert other_tasker.bind(other_resource,other)
                screen.clicks=[];screen.phase='map';screen.decision='sunk'
                other.phase='resource';other.decision='sunk'
                nodes=pursuit_nodes()
                for node in nodes.values():node.update(pre_delay=0,post_delay=0,post_wait_freezes=0,rate_limit=0)
                first=tasker.post_task('SmokeMap',nodes)
                second=other_tasker.post_task('SmokeMap',nodes)
                wait(first);wait(second)
                assert screen.clicks[-1]==(200,200),screen.clicks
                assert other.clicks[-1]==(100,100),other.clicks
                print('PASS concurrent instance state isolation',flush=True)
            finally:
                other_client.disconnect()
                other_child.wait(timeout=8)

            screen.clicks=[]
            # MaaFramework 5.16 no longer lists a StopTask node in the task detail, so the
            # fixture ends with DoNothing; test_enhancement checks the real node stops the task.
            detail=run('SmokeUnknown',{'SmokeUnknown':{'recognition':values({'status':'unknown'}),'action':action('apply_ship_selection')},
                    '强化识别失败':{'action':'DoNothing','next':[]}})
            assert not screen.clicks
            assert '强化识别失败' in [n.name for n in detail.nodes]
            print('PASS enhancement unknown: no click and explicit failure path',flush=True)

            for material,target in [({'火力':5},[300,300]),({'火力':None},None)]:
                screen.clicks=[]
                detail=run('SmokeSelect',{
                    'SmokeSelect':{'recognition':values({'status':'selected','box':[20,20,10,10],'name':'fixture','attributes':['火力'],'upgrade':False}), 'action':action('apply_ship_selection')},
                    '点击添加素材':{'recognition':'DirectHit','action':'DoNothing','next':['SmokeMaterial']},
                    'SmokeMaterial':{'recognition':values(material),'action':action('judge_material')},
                    '点确定进强化确认':{'recognition':'DirectHit','action':'Click','target':[300,300],'next':[]},
                    '强化识别失败':{'action':'StopTask'}})
                assert len(screen.clicks)==(2 if target else 1),screen.clicks
                if target:assert screen.clicks[-1]==tuple(target)
            print('PASS enhancement recognition reuse and unknown material protection',flush=True)

            # The real recovery routing and anchors run here; only visual hits are simulated.
            for counted,exhausted,expected in [(True,True,[]),(True,False,[(222,222)]),(False,True,[(111,111)])]:
                screen.clicks=[]
                run('活动恢复计次' if counted else '活动恢复不计次',{
                    '活动恢复出击准备':{'recognition':'DirectHit'},
                    '500船检测':{'enabled':False},'重新连接':{'enabled':False},'活动恢复导航':{'enabled':False},
                    '战斗次数':{'max_hit':0 if exhausted else 1,'action':'Click','target':[222,222],'next':[]},
                    '进入关卡':{'recognition':'DirectHit','action':'Click','target':[111,111],'next':[]}})
                assert screen.clicks==expected,(counted,exhausted,screen.clicks)
            print('PASS recovery count gates and uncounted retries',flush=True)

            waiting={'SmokeWait':{'timeout':60000,'rate_limit':100,'next':['SmokeNever']},
                     'SmokeNever':{'recognition':'DirectHit','enabled':False}}
            job=tasker.post_task('SmokeWait',waiting)
            time.sleep(.15);wait(tasker.post_stop());assert job.done
            wait(tasker.post_task('SmokeAfterStop',{'SmokeAfterStop':{'post_wait_freezes':0}}))
            print('PASS stop and subsequent task',flush=True)

            client.disconnect();child.wait(timeout=8)
            assert child.returncode==0,(folder/'agent-output.log').read_text('utf-8')
            reports=list((folder/'debug/pursuit-decisions').glob('decision-*.json'))
            assert reports,'Diagnostic queue was not flushed'
            assert any(json.loads(p.read_text('utf-8')).get('map_image') for p in reports)
            # A restart is a new transport/session, not reuse of a disconnected socket.
            client=AgentClient();assert client.bind(resource);assert client.set_timeout(5000)
            child=start_child();assert client.connect(),'Restart connection failed'
            assert required <= set(client.custom_action_list)
            print('PASS Agent restart and diagnostic flush',flush=True)
        except Exception:
            print((folder/'agent-output.log').read_text('utf-8',errors='replace')[-8000:],file=sys.stderr)
            raise
        finally:
            client.disconnect()
            try:child.wait(timeout=8)
            except subprocess.TimeoutExpired:child.terminate();child.wait(timeout=5)
            process_output.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server')
    args=parser.parse_args()
    if args.server:server(args.server)
    else:main()
