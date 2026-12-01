"""Validate project references, preset ownership, dependency pins and generation."""
import ast
import json
from pathlib import Path
import re
try:
    from .project import ROOT, config
    from .generate_battle import run as check_generation
except ImportError:
    from project import ROOT, config
    from generate_battle import run as check_generation


def option_tree(options, roots):
    seen=set();todo=list(roots)
    while todo:
        name=todo.pop()
        if name in seen:continue
        seen.add(name)
        if name not in options:continue
        definition=options[name]
        todo.extend(definition.get('option',[]))
        for case in definition.get('cases',[]):todo.extend(case.get('option',[]))
    return seen


def validate_presets(interface, tasks, options):
    errors=[]
    for preset in interface.get('preset',[]):
        for task in preset.get('task',[]):
            name=task.get('name');label=f"preset {preset['name']}/{task.get('label',name)}"
            if name not in tasks:
                errors.append(f'{label}: missing task {name}');continue
            allowed=option_tree(options,tasks[name].get('option',[]))
            for key,value in task.get('option',{}).items():
                if key not in allowed or key not in options:
                    errors.append(f'{label}: option {key} does not belong to task');continue
                definition=options[key]
                if definition.get('type')=='input':
                    if not isinstance(value,dict):
                        errors.append(f'{label}/{key}: input must be an object');continue
                    inputs={item['name']:item for item in definition.get('inputs',[])}
                    for field,entered in value.items():
                        if field not in inputs:
                            errors.append(f'{label}/{key}: unknown input {field}');continue
                        expression=inputs[field].get('verify')
                        if expression and not re.fullmatch(expression,str(entered)):
                            errors.append(f'{label}/{key}/{field}: value fails validation')
                else:
                    names={case['name'] for case in definition.get('cases',[])}
                    values=value if isinstance(value,list) else [value]
                    if any(not isinstance(v,str) or v not in names for v in values):
                        errors.append(f'{label}/{key}: unknown case {value}')
    return errors


def validate(root=ROOT):
    root=Path(root);resource=root/'assets/resource';errors=[];nodes={};options={};tasks={};documents=[]
    def load(path):
        def pairs(items):
            result={}
            for key,value in items:
                if key in result:errors.append(f'{path}: duplicate key {key}')
                result[key]=value
            return result
        value=json.loads(path.read_text('utf-8'),object_pairs_hook=pairs)
        documents.append((str(path),value));return value
    for path in (resource/'pipeline').glob('*.json'):
        for key,value in load(path).items():
            if key in nodes:errors.append(f'duplicate pipeline node {key}')
            nodes[key]=value
    for path in (resource/'tasks').glob('*.json'):
        data=load(path)
        for key,value in data.get('option',{}).items():
            if key in options:errors.append(f'duplicate option {key}')
            options[key]=value
        for value in data.get('task',[]):
            if value['name'] in tasks:errors.append(f'duplicate task {value["name"]}')
            tasks[value['name']]=value
    custom=set()
    for path in (root/'agent').glob('*.py'):
        for node in ast.walk(ast.parse(path.read_text('utf-8'))):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr in ('custom_action','custom_recognition'):
                if node.args and isinstance(node.args[0],ast.Constant):custom.add(node.args[0].value)
    def walk(value,path):
        if isinstance(value,list):
            for item in value:walk(item,path)
        elif isinstance(value,dict):
            for key,item in value.items():
                if key in ('next','on_error'):
                    for reference in item if isinstance(item,list) else [item]:
                        if isinstance(reference,str) and '[Anchor]' not in reference:
                            name=re.sub(r'^\[[^]]+\]','',reference)
                            if name not in nodes:errors.append(f'{path}: missing node {reference}')
                if key=='pipeline_override':
                    for name in item:
                        if name not in nodes:errors.append(f'{path}: missing override node {name}')
                if key=='option' and isinstance(item,list):
                    for name in item:
                        if name not in options:errors.append(f'{path}: missing option {name}')
                if key in ('custom_action','custom_recognition') and item not in custom:
                    errors.append(f'{path}: unregistered callback {item}')
                if key=='template':
                    for image in item if isinstance(item,list) else [item]:
                        if isinstance(image,str) and '{' not in image and not (resource/'image'/image).is_file():
                            errors.append(f'{path}: missing image {image}')
                walk(item,path+'/'+key)
    for path,value in documents:walk(value,path)
    interface=load(root/'assets/interface.json')
    errors.extend(validate_presets(interface,tasks,options))
    settings=config(root)
    requirements=(root/'agent/requirements.txt').read_text('utf-8')
    if f'MaaFw=={settings["maafw"]}' not in requirements:
        errors.append('Agent MaaFw requirement differs from project_config.json')
    if interface.get('github')!='https://github.com/'+settings['repository']:
        errors.append('Interface update repository differs from project_config.json')
    if interface.get('mirrorchyan_rid'):
        errors.append('Fork must not distribute upstream MirrorChyan update ID')
    errors.extend('outdated generated file: '+path for path in check_generation(True,root))
    return errors


if __name__=='__main__':
    errors=validate()
    if errors:raise SystemExit('\n'.join(errors))
    print('Project references, presets, versions and generated pipelines are valid.')
