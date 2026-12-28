#!/usr/bin/env python3
# blobs.py <empty folder> [revisions..., else --all]: run at the root of a repository. The files of every commit behind any of the
# revisions are looked at: all of these words go to one "git rev-list". The scan of the commits reads lines of text,
# so it does not see a key in a file that holds NUL bytes: a binary file, or text in UTF-16 or UTF-32.
# This writes every such file into the folder, without the NUL bytes, under the id that git gives the file, and prints
# "<id> <path>" for each. Before it stands a line of ours: gitleaks looks at the first bytes, and passes over what begins like a
# program, a PDF or an archive. A file that is compressed is not opened.
import subprocess, sys
from pathlib import Path

into = Path(sys.argv[1])


def git(*words, data=None):
    return subprocess.run(['git', *words], input=data, capture_output=True, check=True).stdout


objects = {}
for line in git('rev-list', *(sys.argv[2:] or ['--all']), '--objects').decode('utf-8', 'replace').splitlines():
    name, _, path = line.partition(' ')
    objects[name] = path
kinds = git('cat-file', '--batch-check=%(objectname) %(objecttype)',
            data=''.join(f'{n}\n' for n in objects).encode()).decode().split('\n')
blobs = [line.split()[0] for line in kinds if line.endswith(' blob')]
if not blobs:
    sys.exit('blobs: no file in any commit, so nothing was looked at')

reader = subprocess.Popen(['git', 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
read = 0
for name in blobs:
    reader.stdin.write(f'{name}\n'.encode())
    reader.stdin.flush()
    size = int(reader.stdout.readline().split()[2])
    data = reader.stdout.read(size)
    if len(data) != size or reader.stdout.read(1) != b'\n':
        sys.exit(f'blobs: {name} could not be read whole')
    read += 1
    if b'\0' in data:
        (into / name).write_bytes(b'a file without its NUL bytes:\n' + data.replace(b'\0', b''))
        print(name, objects[name])
reader.stdin.close()
if reader.wait() or read != len(blobs):
    sys.exit('blobs: not every file was read')
