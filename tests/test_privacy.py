import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.check_privacy import check_path


class PrivacyTests(unittest.TestCase):
    def test_local_images_and_recordings_are_rejected(self):
        for path in ['tests/fixtures/account.npz','.private/backup.json','debug/decision.png','clip.mp4']:
            self.assertTrue(check_path(path),path)

    def test_personal_paths_are_rejected_without_printing_the_value(self):
        text='C:'+'\\'+'Users'+'\\'+'private-name'+'\\'+'config.json'
        self.assertIn('personal machine path',check_path('example.txt',text))

    def test_normal_code_and_generic_feature_assets_are_allowed(self):
        self.assertEqual(check_path('tests/synthetic_screens.py','def screens(): pass'),[])
        self.assertEqual(check_path('agent/decisive_templates.npz'),[])


if __name__=='__main__':unittest.main()
