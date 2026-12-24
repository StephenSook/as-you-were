#!/usr/bin/env python3
# touched.py <commit of main>: says which crates of virtax a branch can have changed the tests of, compared
# with that commit. Run at the root of the repository. It prints either one line "every<tab>why", or the
# names of the crates, one a line (none is possible). It says "every" whenever it cannot tell.
#
# A crate is touched when a file of it changed, or a file that it reads from outside its own folder, or a
# crate that it depends on, however far. Cargo names the dependencies. What it does not name:
#   files that a source or a build script of one crate reads elsewhere: found as "../..." in the sources,
#   programs of another crate that a test runs: RUNS below.
import json, os, posixpath, re, subprocess, sys
from pathlib import Path

# suite.sh builds the worker's program for the installer's tests that need root.
RUNS = {'virtax-install': ['virtax-worker']}
# Outside virtax/, no test of virtax reads these unless a source says so (that is looked for). Anything
# else outside virtax/, the workflows and the scripts of the tests among it, makes every part run.
NOT_READ = ('docs/', 'site/', 'results/', 'models/', 'raise/', 'tests/rounds/', 'tests/qemu/', 'tools/hooks/',
            'LICENSES/')
NOT_READ_FILES = ('LICENSE', 'NOTICE', 'REUSE.toml', 'CLAIMS.md', '.gitignore', '.gitleaksignore')


def git(*words):
    out = subprocess.run(['git', '-c', 'core.quotePath=false', *words], check=True, capture_output=True)
    return out.stdout.decode('utf-8', 'replace').splitlines()


def every(why):
    print(f'every\t{why}')
    sys.exit(0)


def crate_folder(folder):
    while folder and not os.path.isfile(folder + '/Cargo.toml'):
        folder = posixpath.dirname(folder)
    return folder


def reads(sources):
    """(path, folder of the crate that names it) for every "../..." in a source that leads out of its crate."""
    found = set()
    for path in sources:
        text = Path(path).read_text(encoding='utf-8', errors='replace')
        crate = crate_folder(posixpath.dirname(path))
        for name in re.findall(r'"/?((?:\.\./)+[^"\s{}]*)"', text):
            # Against the file's folder (include_str!) and against the crate's (build scripts, joins).
            for base in (posixpath.dirname(path), crate):
                target = posixpath.normpath(posixpath.join(base, name))
                if not target.startswith('..') and target not in ('.', 'virtax') and os.path.exists(target) \
                        and not (target + '/').startswith(crate + '/'):
                    found.add((target, crate))
    return found


def main(base):
    changed = git('diff', '--name-only', '--no-renames', base, '--')
    changed += git('ls-files', '--others', '--exclude-standard')
    data = subprocess.run(['cargo', 'metadata', '--locked', '--format-version', '1'], capture_output=True,
                          cwd='virtax')
    if data.returncode:
        sys.exit(f'touched: cargo cannot read virtax: {data.stderr.decode()}')
    data = json.loads(data.stdout)
    root = Path.cwd().resolve()
    local = {p['id']: p for p in data['packages'] if p['source'] is None}
    folders = {Path(p['manifest_path']).parent.resolve().relative_to(root).as_posix(): i for i, p in local.items()}
    sources = [p for p in git('ls-files', '--cached', '--others', '--exclude-standard', '--', 'virtax/*.rs')
               if os.path.isfile(p)]
    elsewhere = reads(sources)

    touched = set()
    for path in changed:
        readers = {crate for target, crate in elsewhere if path == target or path.startswith(target + '/')}
        for crate in readers:
            if crate not in folders:
                every(f'{path} is read by {crate}, which is no crate of the workspace')
            touched.add(folders[crate])
        if not path.startswith('virtax/'):
            if not (path.startswith(NOT_READ) or path in NOT_READ_FILES or path.endswith('.md')):
                every(f'{path} changed')
            continue
        name = posixpath.basename(path)
        if path in ('virtax/Cargo.toml', 'virtax/Cargo.lock') or '/.cargo/' in path or name.startswith('rust-toolchain'):
            every(f'{path} changed')
        crate = crate_folder(posixpath.dirname(path))
        if crate in folders:
            touched.add(folders[crate])
        elif not readers:
            every(f'{path} belongs to no crate of the workspace and no source names it')

    users = {}
    for node in data['resolve']['nodes']:
        for need in node['deps']:
            users.setdefault(need['pkg'], set()).add(node['id'])
    ids = {p['name']: i for i, p in local.items()}
    for user, run in RUNS.items():
        for name in run:
            if user in ids and name in ids:
                users.setdefault(ids[name], set()).add(ids[user])
    todo = list(touched)
    while todo:
        for user in users.get(todo.pop(), ()):
            if user not in touched:
                touched.add(user)
                todo.append(user)
    for name in sorted(local[i]['name'] for i in touched if i in local):
        print(name)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('touched.py <commit of main>')
    main(sys.argv[1])
