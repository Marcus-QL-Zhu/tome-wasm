"""Assemble the production runtime module from project code and local rule inputs."""

import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1] / 'tome_mvp/wasm/production'
EXTERNAL = {
    'files': dict,
    'vaultFiles': dict,
    'vaultDirectories': str,
    'bestiaryIndex': str,
}


def render(root, external):
    if set(external) != set(EXTERNAL):
        raise ValueError('Expected all four external runtime inputs')
    for name, expected_type in EXTERNAL.items():
        if not isinstance(external[name], str) or not isinstance(json.loads(external[name]), expected_type):
            raise ValueError(f'Invalid external runtime input: {name}')

    template = (root / 'kernel_runtime.mjs.in').read_text(encoding='utf-8')

    def render_modules(match):
        manifest = json.loads((root / (match[1] + '.json')).read_bytes())
        modules = {}
        for name, path in manifest['modules'].items():
            modules[name] = (root / path).read_text(encoding='utf-8') if name != 'bestiary_index.lua' else path
        separators = (',', ':') if manifest['compact'] else (', ', ': ')
        source = json.dumps(modules, ensure_ascii=manifest['ensure_ascii'], separators=separators)
        return source.replace('"__EXTERNAL_bestiaryIndex__"', '__EXTERNAL_bestiaryIndex__')

    template = re.sub(r'__LUA_([A-Za-z-]+)__', render_modules, template)
    return re.sub(r'__EXTERNAL_([A-Za-z]+)__', lambda match: external[match[1]], template)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--external-inputs', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.write_bytes(render(ROOT, json.loads(args.external_inputs.read_bytes())).encode('utf-8'))


if __name__ == '__main__':
    main()
