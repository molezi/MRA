"""Render repeated battle definitions. Edit tools/battle_templates, not generated nodes."""
import argparse
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render(value, bindings):
    if isinstance(value, str):
        for key, replacement in bindings.items():
            value = value.replace('{' + key + '}', str(replacement))
        return value
    if isinstance(value, list):
        return [render(item, bindings) for item in value]
    if isinstance(value, dict):
        return {render(k, bindings):render(v, bindings) for k,v in value.items()}
    return value


def generate(spec):
    nodes = copy.deepcopy(spec['static'])
    for family in spec['families']:
        for variant in family['variants']:
            node = render(family['template'], variant['bindings'])
            for key in variant.get('remove', []):
                node.pop(key, None)
            node.update(render(variant.get('patch', {}), variant['bindings']))
            name = variant['name']
            if name in nodes:
                raise ValueError(f'Duplicate generated node: {name}')
            nodes[name] = node
    if set(nodes) != set(spec['order']):
        raise ValueError('Generation order is missing or contains unexpected nodes')
    ordered={name:nodes[name] for name in spec['order']}
    if 'document' in spec:
        document=copy.deepcopy(spec['document'])
        parent=document
        for key in spec['pointer'][:-1]:parent=parent[key]
        parent[spec['pointer'][-1]]=ordered
        return document
    return ordered


def run(check=False, root=ROOT):
    differences=[]
    for path in sorted((root/'tools/battle_templates').glob('*.json')):
        spec=json.loads(path.read_text('utf-8'))
        target=root/spec['target']
        if root.resolve() not in target.resolve().parents:
            raise ValueError('Generated target escapes project root')
        value=generate(spec)
        if check:
            actual=json.loads(target.read_text('utf-8'))
            if actual != value:differences.append(spec['target'])
        else:
            target.write_text(json.dumps(value,ensure_ascii=False,indent=4)+'\n',encoding='utf-8')
    return differences


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    differences=run(args.check)
    if differences:raise SystemExit('Generated battle files differ: '+', '.join(differences))
