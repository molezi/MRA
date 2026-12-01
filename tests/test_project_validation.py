import copy
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.validate_project import validate, validate_presets
from tools.generate_battle import generate

ROOT=Path(__file__).resolve().parents[1]


class ProjectValidationTests(unittest.TestCase):
    def test_entire_project(self):
        self.assertEqual(validate(),[])

    def test_preset_cannot_use_another_tasks_options(self):
        tasks={'lite':{'option':['lite_count']},'normal':{'option':['count']}}
        options={'lite_count':{'cases':[{'name':'Yes'},{'name':'No'}]},'count':{'cases':[{'name':'Yes'}]}}
        interface={'preset':[{'name':'bad','task':[{'name':'lite','option':{'count':'Yes'}}]}]}
        self.assertTrue(validate_presets(interface,tasks,options))
        interface['preset'][0]['task'][0]['option']={'lite_count':'Yes'}
        self.assertEqual(validate_presets(interface,tasks,options),[])

    def test_generator_applies_variant_patches_without_mutating_template(self):
        spec={'static':{},'order':['one','two'],'families':[{'template':{'next':['node{next}'],'timeout':1000},'variants':[
            {'name':'one','bindings':{'next':2}},
            {'name':'two','bindings':{'next':3},'remove':['timeout'],'patch':{'next':['done']}}]}]}
        before=copy.deepcopy(spec);result=generate(spec)
        self.assertEqual(result,{'one':{'next':['node2'],'timeout':1000},'two':{'next':['done']}})
        self.assertEqual(spec,before)

    def test_duplicate_generated_nodes_rejected(self):
        spec={'static':{'same':{}},'order':['same'],'families':[{'template':{},'variants':[{'name':'same','bindings':{}}]}]}
        with self.assertRaises(ValueError):generate(spec)


if __name__=='__main__':unittest.main()
