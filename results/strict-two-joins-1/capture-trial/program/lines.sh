#!/bin/bash
# lines.sh <machine>: the file of confirmed lines as the machine reads it: how many, and the runs of following numbers.
timeout 60 vx machine exec "$1" -- python -I -c 'n=[int(l) for l in open("/confirmed.txt") if l.strip().isdigit()]
bad=sum(1 for l in open("/confirmed.txt") if not l.strip().isdigit())
runs=[]; start=0
for i in range(1,len(n)+1):
    if i==len(n) or n[i]!=n[i-1]+1:
        runs.append("%d-%d" % (n[start],n[i-1])); start=i
print("lines",len(n),"not-a-number",bad,"runs"," ".join(runs[:8]))' 2>&1 | tail -1
