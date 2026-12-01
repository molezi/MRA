import json
from pathlib import Path
import tempfile
import unittest
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.package_project import assemble
from tools.project import configure_ocr_model, stamp_interface


class PackagingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        project = json.loads((Path(__file__).resolve().parents[1]/'project_config.json').read_text('utf-8'))
        (self.root/'project_config.json').write_text(json.dumps(project), encoding='utf-8')

    def file(self, relative, value='fixture'):
        path = self.root/relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding='utf-8')
        return path

    def seed(self):
        self.file('assets/MaaCommonAssets/OCR/ppocr_v5/zh_cn/rec.onnx')
        self.file('assets/resource/pipeline/test.json', '{}')
        self.file('assets/interface.json', json.dumps({'agent':{}, 'github':'https://github.com/upstream/example', 'mirrorchyan_rid':'upstream'}))
        for name in ['deps/bin/core.dll','deps/bin/plugins/plugin.dll','deps/share/MaaAgentBinary/adb-agent',
                     'python-embed/python.exe','python-embed/bin/python3','agent/main.py',
                     'agent/decisive_templates.npz','docs/zh_cn/help.md','README.md','LICENSE','logo.ico']:
            self.file(name)
        for name in ['MFA/MFAAvalonia.exe','MFA/MFAAvalonia','MXU/mxu.exe','MXU/mxu']:
            self.file(name)
        self.file('MFA/interface.json','{"github":"https://github.com/wrong/source"}')
        self.file('MFA/resource/obsolete.json','{}')
        self.file('MFA/libs/MaaAgentBinary/adb-agent','wrong version')

    def test_model_is_replaced_and_versioned(self):
        self.seed()
        self.file('assets/resource/model/ocr/obsolete.onnx')
        model = configure_ocr_model(self.root)
        self.assertFalse((model/'obsolete.onnx').exists())
        self.assertTrue((model/'rec.onnx').exists())
        self.assertEqual(json.loads((model/'mra-model.json').read_text())['model'], 'ppocr_v5')

    def test_all_distributions_use_fork_and_bundle_agent(self):
        self.seed()
        for variant in ['mfaa','cli','mxu']:
            for os_name in ['win','linux','macos']:
                for arch in ['x86_64','aarch64']:
                    with self.subTest(variant=variant, os=os_name, arch=arch):
                        out = assemble(self.root,'v9.0.0',os_name,arch,variant)
                        data=json.loads((out/'interface.json').read_text('utf-8'))
                        self.assertEqual(data['github'],'https://github.com/molezi/MRA')
                        self.assertNotIn('mirrorchyan_rid',data)
                        executable='python.exe' if os_name=='win' else 'bin/python3'
                        self.assertEqual(data['agent']['child_exec'],'./python/'+executable)
                        self.assertTrue((out/'python'/executable).exists())
                        self.assertTrue((out/'agent/decisive_templates.npz').exists())
                        self.assertTrue((out/'docs/help.md').exists())
                        self.assertFalse((out/'resource/obsolete.json').exists())
                        if variant=='mfaa':
                            self.assertEqual((out/'libs/MaaAgentBinary/adb-agent').read_text(),'fixture')
                        if variant!='cli':self.assertTrue((out/('MRA.exe' if os_name=='win' else 'MRA')).exists())

    def test_macos_mxu_app_bundle_is_packaged(self):
        self.seed()
        (self.root/'MXU/mxu').unlink()
        self.file('MXU/mxu.app/Contents/MacOS/mxu')
        self.file('MXU/mxu.app/Contents/Info.plist')
        for arch in ['x86_64','aarch64']:
            with self.subTest(arch=arch):
                out=assemble(self.root,'v1','macos',arch,'mxu')
                self.assertTrue((out/'MRA.app/Contents/MacOS/mxu').exists())
                self.assertTrue((out/'MRA.app/Contents/Info.plist').exists())
                self.assertTrue((out/'interface.json').exists())
        with self.assertRaises(FileNotFoundError):assemble(self.root,'v1','linux','x86_64','mxu')

    def test_missing_runtime_fails_before_output_is_created(self):
        self.seed()
        (self.root/'python-embed/python.exe').unlink()
        with self.assertRaises(FileNotFoundError):assemble(self.root,'v1','win','x86_64','cli')
        self.assertFalse((self.root/'install-cli').exists())

    def test_stamp_interface_uses_fork_identity(self):
        data=stamp_interface({'mirrorchyan_rid':'MaaJR','mirrorchyan_multiplatform':True},'v1.2.3',self.root)
        self.assertEqual(data['github'],'https://github.com/molezi/MRA')
        self.assertNotIn('mirrorchyan_multiplatform',data)

    def test_rebuild_does_not_ship_stale_files_or_delete_old_install(self):
        self.seed()
        output=assemble(self.root,'v1','win','x86_64','cli')
        (output/'resource/removed-node.json').write_text('{}')
        (output/'user-settings.json').write_text('{"keep":true}')
        assemble(self.root,'v2','win','x86_64','cli')
        self.assertFalse((output/'resource/removed-node.json').exists())
        previous=list((self.root/'backup-packages').glob('install-cli-*'))
        self.assertEqual(len(previous),1)
        self.assertEqual((previous[0]/'user-settings.json').read_text(),'{"keep":true}')

    def test_failed_build_preserves_previous_package(self):
        self.seed()
        output=assemble(self.root,'v1','win','x86_64','mfaa')
        (self.root/'python-embed/python.exe').unlink()
        with self.assertRaises(FileNotFoundError):assemble(self.root,'v2','win','x86_64','mfaa')
        self.assertEqual(json.loads((output/'interface.json').read_text('utf-8'))['version'],'v1')


if __name__ == '__main__':unittest.main()
