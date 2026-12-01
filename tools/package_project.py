"""One packaging implementation for MFAA, CLI and MXU distributions."""
import argparse
import json
from pathlib import Path
import platform
import shutil
import tempfile
import uuid

try:
    from .project import ROOT, configure_ocr_model, stamp_interface, write_json
except ImportError:
    from project import ROOT, configure_ocr_model, stamp_interface, write_json

OUTPUTS = {'mfaa': 'install', 'cli': 'install-cli', 'mxu': 'install-mxu'}
SYSTEMS = {'win': 'win', 'linux': 'linux', 'macos': 'osx'}
ARCHES = {'x86_64': 'x64', 'aarch64': 'arm64'}
COMMON_IGNORE = ('*MaaDbgControlUnit*', '*MaaThriftControlUnit*', '*MaaRpc*', '*MaaHttp*')


def copy_frontend(source, destination, top=True):
    protected={'runtimes','plugins','resource','agent','python','interface.json','docs',
               'logo.ico','README.md','LICENSE','config','debug','logs','backup'}
    for item in source.iterdir():
        if top and item.name in protected:
            continue
        target=destination/item.name
        if target.exists():
            if item.is_dir() and target.is_dir():
                copy_frontend(item,target,top=False)
            continue  # Core, metadata and previously copied files always win.
        if item.is_dir():
            shutil.copytree(item,target,symlinks=True)
        else:
            shutil.copy2(item,target)


def _assemble_into(root, version, os_name, arch, variant, output):
    root = Path(root).resolve()
    if variant not in OUTPUTS or os_name not in SYSTEMS or arch not in ARCHES:
        raise ValueError('Unsupported distribution, OS or architecture')
    native = root / 'deps' / 'bin'
    agent_binary = root / 'deps' / 'share' / 'MaaAgentBinary'
    runtime = root / 'python-embed'
    executable = Path('python.exe') if os_name == 'win' else Path('bin/python3')
    required_paths = [native, agent_binary, runtime / executable]
    frontend=None
    if variant=='mfaa':
        source=root/'MFA'
        names=['MFAAvalonia.exe'] if os_name=='win' else ['MFAAvalonia','MFAAvalonia.app'] if os_name=='macos' else ['MFAAvalonia']
        frontend=next((source/name for name in names if (source/name).exists()),source/names[0])
        required_paths.append(frontend)
    elif variant=='mxu':
        # MXU ships mxu.exe on Windows, a bare binary on Linux and mxu.app on macOS.
        names=['mxu.exe'] if os_name=='win' else ['mxu.app','mxu'] if os_name=='macos' else ['mxu']
        frontend=next((root/'MXU'/name for name in names if (root/'MXU'/name).exists()),root/'MXU'/names[0])
        required_paths.append(frontend)
    if variant == 'mfaa':
        required_paths.append(native/'plugins')
    for required in required_paths:
        if not required.exists():
            raise FileNotFoundError(f'Required package component missing: {required}')
    configure_ocr_model(root)
    tag = f'{SYSTEMS[os_name]}-{ARCHES[arch]}'
    if variant == 'mfaa':
        native_out, agent_out = output/'runtimes'/tag/'native', output/'libs'/'MaaAgentBinary'
        ignore = COMMON_IGNORE + ('plugins', '*.node', '*MaaPiCli*')
    elif variant == 'mxu':
        native_out, agent_out = output/'maafw', output/'maafw'/'MaaAgentBinary'
        ignore = COMMON_IGNORE + ('*MaaWin32ControlUnit*', '*.node', '*MaaPiCli*')
    else:
        native_out, agent_out = output, output/'MaaAgentBinary'
        ignore = COMMON_IGNORE + ('*MaaWin32ControlUnit*',)
    shutil.copytree(native, native_out, ignore=shutil.ignore_patterns(*ignore), dirs_exist_ok=True)
    shutil.copytree(agent_binary, agent_out, dirs_exist_ok=True)
    if variant == 'mfaa':
        shutil.copytree(native/'plugins', output/'plugins'/tag, dirs_exist_ok=True)
    shutil.copytree(root/'assets'/'resource', output/'resource', dirs_exist_ok=True)
    ignore_python = shutil.ignore_patterns('__pycache__', '*.pyc')
    shutil.copytree(root/'agent', output/'agent', ignore=ignore_python, dirs_exist_ok=True)
    shutil.copytree(runtime, output/'python', ignore=ignore_python, dirs_exist_ok=True)
    for file in ('README.md', 'LICENSE', 'logo.ico'):
        shutil.copy2(root/file, output/file)
    shutil.copytree(root/'docs'/'zh_cn', output/'docs', dirs_exist_ok=True)
    interface = json.loads((root/'assets'/'interface.json').read_text('utf-8'))
    interface = stamp_interface(interface, version, root)
    interface['agent'] = {'child_exec': './python/' + executable.as_posix(),
                          'child_args': ['-u', './agent/main.py']}
    write_json(output/'interface.json', interface)
    if variant=='mfaa':
        copy_frontend(root/'MFA',output)
        installed=output/frontend.name
        installed.rename(output/('MRA.exe' if os_name=='win' else 'MRA.app' if frontend.suffix=='.app' else 'MRA'))
    elif variant=='mxu':
        if frontend.is_dir():
            # The bundle sits next to interface.json; MXU then uses the bundle's parent as project dir.
            shutil.copytree(frontend,output/'MRA.app',symlinks=True)
        else:
            shutil.copy2(frontend,output/('MRA.exe' if os_name=='win' else 'MRA'))
    return output


def assemble(root, version, os_name, arch, variant, output_name=None):
    root = Path(root).resolve()
    if variant not in OUTPUTS:
        raise ValueError('Unsupported distribution')
    name = output_name or OUTPUTS[variant]
    if name not in OUTPUTS.values():
        raise ValueError('Output must be a project packaging directory')
    output = root / name
    if root not in output.resolve().parents or output.is_symlink():
        raise ValueError('Packaging output escapes the project root')
    with tempfile.TemporaryDirectory(prefix='.mra-package-', dir=root) as temporary:
        staged = Path(temporary) / name
        _assemble_into(root, version, os_name, arch, variant, staged)
        previous = None
        if output.exists():
            backup = root / 'backup-packages'
            if root not in backup.resolve().parents:
                raise ValueError('Packaging backup escapes the project root')
            backup.mkdir(exist_ok=True)
            previous = backup / (name + '-' + uuid.uuid4().hex)
            output.rename(previous)
        try:
            staged.rename(output)
        except Exception:
            if previous is not None:
                previous.rename(output)
            raise
    return output


def main(variant='mfaa', legacy=False):
    parser = argparse.ArgumentParser(description='Package MRA with a bundled Agent runtime')
    host_os = {'Windows':'win', 'Darwin':'macos', 'Linux':'linux'}.get(platform.system())
    host_arch = 'aarch64' if platform.machine().lower() in ('arm64','aarch64') else 'x86_64'
    parser.add_argument('version', nargs='?' if legacy else None, default='v0.0.1')
    parser.add_argument('os', choices=SYSTEMS, nargs='?' if legacy else None, default=host_os)
    parser.add_argument('arch', choices=ARCHES, nargs='?' if legacy else None, default=host_arch)
    args = parser.parse_args()
    output = assemble(ROOT, args.version, args.os, args.arch, variant,
                      output_name='install' if legacy else None)
    print(f'Installed {variant}: {output}')


if __name__ == '__main__':
    main()
