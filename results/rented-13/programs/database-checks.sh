#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# database-checks.sh: Postgres's own checks of a database that runs, inside the machine that has it.
#   vx machine exec <machine> --no-terminal --input -- sh -c 'cat > /tmp/checks.sh && bash /tmp/checks.sh' < database-checks.sh
# Without --input the machine gets an empty file, and that ends with 0. So only the last line is a word, and beside.py judge wants it.
#   pg_amcheck looks through every table and every index of every database, and whether each row of a table is in its indexes (amcheck).
#   pg_basebackup reads every page of every file from the disk and compares its checksum. pg_checksums does the same, but only of a Postgres
#   that was stopped, and that would end the machine. The copy stays in the machine and goes away with it.
set -u; export PGUSER=postgres; bad=0; copy=$(mktemp -d)
echo "== pg_amcheck --all --heapallindexed --parent-check"; pg_amcheck --all --install-missing --heapallindexed --parent-check 2>&1; code=$?; echo "ended with $code"; [ $code = 0 ] || bad=1
echo "== pg_basebackup, every page's checksum"; pg_basebackup -D "$copy/all" -c fast -X none 2>&1; code=$?; echo "ended with $code"; [ $code = 0 ] || bad=1
echo "== pages with a wrong checksum that Postgres has counted, and whether it has checksums at all"
said=$(psql -XAtq -d postgres -c "SELECT coalesce(sum(checksum_failures), 0) || ' ' || current_setting('data_checksums') FROM pg_stat_database"); echo "$said"; [ "$said" = "0 on" ] || bad=1
if [ $bad = 0 ]; then echo "THE DATABASE'S OWN CHECKS FIND NOTHING"; else echo "THE DATABASE'S OWN CHECKS FIND SOMETHING"; fi; exit $bad
