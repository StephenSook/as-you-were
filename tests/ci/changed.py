#!/usr/bin/env python3
# Says what of the repository has to be checked, one line each, tab separated:
#   ours    <workspace>  -          <has tests>  -
#   virtax  <workspace>  <package>  <has tests>  <crate folder>
#   every   -            <a path>   -            -    a changed file that no crate holds may be read by
#                                                     any test, so suite.sh then runs every crate
# Run at the root of the repository.
import json, re, subprocess, sys, tomllib
from pathlib import Path

root = Path.cwd().resolve()

def git(*words):
    out = subprocess.run(['git', '-c', 'core.quotePath=false', *words], check=True, capture_output=True)
    return out.stdout.decode('utf-8', 'replace').splitlines()

def metadata(manifest):
    manifest = Path(manifest).resolve()
    out = subprocess.run(['cargo', 'metadata', '--no-deps', '--format-version', '1', '--manifest-path', str(manifest)],
                         capture_output=True, cwd=manifest.parent)
    if out.returncode:
        sys.exit(f'cargo cannot read {manifest}: {out.stderr.decode()}')
    return json.loads(out.stdout)

def under(path):
    return Path(path).resolve().relative_to(root).as_posix()

start = re.search(r'^Import commit: `([0-9a-f]{40})`', Path('docs/VIRTAX-IMPORT.md').read_text(), re.M)
if not start:
    sys.exit('docs/VIRTAX-IMPORT.md names no import commit')
start = start.group(1)

known = git('ls-files', '--cached', '--others', '--exclude-standard')
manifests = [p for p in known if p.endswith('Cargo.toml') and not p.startswith('virtax/') and Path(p).is_file()]
def testable(package):  # whether any part of it can hold a test
    return int(any(t['test'] for t in package['targets']))

workspaces = {}
for m in manifests:
    data = metadata(m)
    workspaces[under(data['workspace_root'])] = max((testable(p) for p in data['packages']), default=0)
for w, can in sorted(workspaces.items()):
    print(f'ours\t{w}\t-\t{can}\t-')
for p in known:
    if p.endswith('.rs') and not p.startswith('virtax/') and Path(p).is_file():
        if not any(Path(m).parent in Path(p).parents for m in manifests):
            sys.exit(f'{p} belongs to no Cargo.toml, so nothing would check it')

changed = git('diff', '--name-only', '--no-renames', start, '--', 'virtax')
changed += git('ls-files', '--others', '--exclude-standard', '--', 'virtax')
crates = {}
unowned = []
for p in changed:
    for folder in Path(p).parents:
        manifest = folder / 'Cargo.toml'
        if folder == Path('.'):
            continue
        if manifest.is_file() and re.search(r'^\[package\]', manifest.read_text(), re.M):
            crates[manifest.as_posix()] = None
            break
    else:
        # The settings below are followed to the crates that they reach.
        if not (p in ('virtax/Cargo.toml', 'virtax/Cargo.lock') or Path(p).parent.name == '.cargo'
                or Path(p).name in ('rust-toolchain', 'rust-toolchain.toml')):
            unowned.append(p)

def at_import(path):
    out = subprocess.run(['git', 'show', f'{start}:{path}'], capture_output=True)
    return out.stdout.decode('utf-8') if out.returncode == 0 else ''

def read(path):
    return Path(path).read_text(encoding='utf-8') if Path(path).is_file() else ''

def all_members():
    return {p['name']: under(p['manifest_path']) for p in metadata('virtax/Cargo.toml')['packages']}

def inherits(table, names):  # whether a manifest takes one of these libraries from the workspace
    if isinstance(table, dict):
        return any((k in names and isinstance(v, dict) and v.get('workspace') is True) or inherits(v, names)
                   for k, v in table.items())
    return False

def by_manifest():  # the members that a change of virtax/Cargo.toml reaches
    before, after = tomllib.loads(at_import('virtax/Cargo.toml')), tomllib.loads(read('virtax/Cargo.toml'))
    old, new = before.get('workspace', {}), after.get('workspace', {})
    libraries = [old.pop('dependencies', {}), new.pop('dependencies', {})]
    listed = [set(old.pop('members', [])), set(new.pop('members', []))]
    members = all_members()
    if before != after:  # a profile, a patch or another setting of the whole workspace
        return members.values()
    names = {k for k in libraries[0].keys() | libraries[1].keys() if libraries[0].get(k) != libraries[1].get(k)}
    added = {f'virtax/{m}/Cargo.toml' for m in listed[1] - listed[0]}
    return [m for m in members.values() if m in added or inherits(tomllib.loads(read(m)), names)]

def locked(text):
    return {(p['name'], p['version'], p.get('source', '')): (p.get('checksum', ''), tuple(p.get('dependencies', [])))
            for p in tomllib.loads(text).get('package', [])}

def by_lock():  # the members that a change of virtax/Cargo.lock reaches
    before, after = locked(at_import('virtax/Cargo.lock')), locked(read('virtax/Cargo.lock'))
    differ = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    used_by = {}
    for key, (_, needs) in after.items():
        for need in needs:
            words = need.split(' ')
            for other in after:
                if other[0] == words[0] and (len(words) < 2 or other[1] == words[1]):
                    used_by.setdefault(other, set()).add(key)
    # A member whose own entry differs is taken alone; a library from outside is followed to all that use it.
    reached, todo = set(), [k for k in differ if k[2] and k in after]
    while todo:
        key = todo.pop()
        if key not in reached:
            reached.add(key)
            todo.extend(used_by.get(key, ()))
    names = {k[0] for k in differ | reached if not k[2]}
    return [m for name, m in all_members().items() if name in names]

for p in changed:
    path = Path(p)
    if p == 'virtax/Cargo.toml':
        crates.update(dict.fromkeys(by_manifest()))
    elif p == 'virtax/Cargo.lock':
        crates.update(dict.fromkeys(by_lock()))
    elif path.parent.name == '.cargo' or path.name in ('rust-toolchain', 'rust-toolchain.toml'):
        # A setting of the compiler reaches every crate under its folder, the eBPF workspaces too.
        under_it = (path.parent.parent if path.parent.name == '.cargo' else path.parent)
        own = [m for m in known if m.startswith('virtax/') and m.endswith('Cargo.toml')
               and re.search(r'^\[workspace\]', read(m), re.M) and re.search(r'^\[package\]', read(m), re.M)]
        crates.update(dict.fromkeys(m for m in [*all_members().values(), *own] if under_it in Path(m).parents))

for p in unowned[:1]:
    print(f'every\t-\t{p}\t-\t-')
for manifest in sorted(crates):
    data = metadata(manifest)
    package = next(p for p in data['packages'] if Path(p['manifest_path']).resolve() == Path(manifest).resolve())
    print(f'virtax\t{under(data["workspace_root"])}\t{package["name"]}\t{testable(package)}\t{under(Path(manifest).parent)}')
if not crates and any(p.endswith('.rs') for p in changed):
    sys.exit('Rust files of virtax are changed, but no crate was found for them')
