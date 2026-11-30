import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'agent'))
from pursuit_diagnostics import DiagnosticWriter, save_decision, directory_lock
from decisive_vision import analyze_flagship
from synthetic_screens import screens


class DiagnosticsTests(unittest.TestCase):
    def test_matching_runs_once_and_result_includes_evidence(self):
        frame=screens()['alive']
        flag={'box':[495,320,14,16], 'score':.9, 'shape':.9}
        with patch('decisive_vision.enemy_flag_detail', return_value=flag) as match:
            result=analyze_flagship(frame)
        match.assert_called_once()
        self.assertEqual(result['status'],'alive')
        self.assertEqual(result['flag'],flag)

    def test_slow_disk_does_not_block_and_queue_is_bounded(self):
        started, release = threading.Event(), threading.Event()
        written=[]
        def slow(*args):
            started.set();release.wait(3);written.append(args)
        writer=DiagnosticWriter(slow, capacity=1)
        try:
            self.assertTrue(writer.submit([],{'id':1}))
            self.assertTrue(started.wait(1))
            self.assertTrue(writer.submit([],{'id':2}))
            self.assertFalse(writer.submit([],{'id':3}))
            self.assertEqual(writer.dropped,1)
        finally:
            release.set()
            self.assertTrue(writer.close())
        self.assertEqual([x[1]['id'] for x in written],[1,2])
        self.assertFalse(writer.submit([],{}))

    def test_failed_write_does_not_kill_worker(self):
        records=[]
        def write(frames, detail, map_frame):
            if detail['id']==1:raise OSError('disk unavailable')
            records.append(detail)
        writer=DiagnosticWriter(write)
        with self.assertLogs('pursuit_diagnostics', level='ERROR'):
            writer.submit([],{'id':1});writer.submit([],{'id':2})
            self.assertTrue(writer.close())
        self.assertEqual(records,[{'id':2}])

    def test_map_evidence_and_ring_limit(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary)
            frame=np.zeros((10,20,3),dtype=np.uint8)
            for n in range(15):
                save_decision([frame,frame],{'id':n,'map':{'ship':[np.int64(2)]}},frame,folder)
            self.assertEqual(len(list(folder.glob('decision-*.json'))),12)
            self.assertEqual(len(list(folder.glob('*.png'))),36)
            detail=json.loads((folder/'decision-02.json').read_text('utf-8'))
            self.assertEqual(detail['id'],14)
            self.assertEqual(detail['map']['ship'],[2])
            self.assertTrue((folder/detail['map_image']).exists())

    def test_another_instance_does_not_overwrite_locked_slot(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary)
            with directory_lock(folder) as acquired:
                self.assertTrue(acquired)
                self.assertFalse(save_decision([],{'id':1},folder=folder))
            self.assertTrue(save_decision([],{'id':2},folder=folder))
            self.assertEqual(json.loads((folder/'decision-00.json').read_text())['id'],2)


if __name__=='__main__':unittest.main()
