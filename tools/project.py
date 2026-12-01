"""Shared project identity, versions, model selection and metadata."""
import json
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def config(root=ROOT):
    return json.loads((Path(root) / 'project_config.json').read_text('utf-8'))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=4) + '\n', encoding='utf-8')
    temporary.replace(path)


def stamp_interface(interface, version, root=ROOT):
    result = dict(interface)
    result.update(version=version, title=f'MRA {version} | 舰R小助手',
                  github='https://github.com/' + config(root)['repository'])
    # This fork has no independently registered MirrorChyan distribution.
    result.pop('mirrorchyan_rid', None)
    result.pop('mirrorchyan_multiplatform', None)
    return result


def configure_ocr_model(root=ROOT):
    root = Path(root).resolve()
    model = config(root)['ocr_model']
    source = root / 'assets' / 'MaaCommonAssets' / 'OCR' / model / 'zh_cn'
    destination = root / 'assets' / 'resource' / 'model' / 'ocr'
    if not source.is_dir() or not any(source.iterdir()):
        raise FileNotFoundError(f'OCR model unavailable: {source}. Initialize MaaCommonAssets submodule first.')
    # Always rebuild from the selected source; an old directory is not a version check.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ocr-stage-', dir=destination.parent) as temporary:
        staged = Path(temporary) / 'ocr'
        shutil.copytree(source, staged)
        write_json(staged / 'mra-model.json', {'model': model, 'language': 'zh_cn'})
        previous = Path(temporary) / 'previous'
        if destination.exists():
            destination.rename(previous)
        try:
            staged.rename(destination)
        except Exception:
            if previous.exists():
                previous.rename(destination)
            raise
    return destination


if __name__ == '__main__':
    # KEY=value output is shared by desktop Actions jobs.
    for key, value in config().items():
        print(f'{key}={value}')
    print('check_versions=' + json.dumps([config()['maafw'], config()['legacy_maafw']]))
