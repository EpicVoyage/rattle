#!/bin/bash
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

# shard.sh K N RUNGS [CATALOG]: prints a Perl regex for run.sh -m that matches the ids of shard K of
# N (0 <= K < N) of the programs in RUNGS (as run.sh -r takes them: rung ids, milestones, or all):
# every Nth program in catalog order, from the Kth; EMPTY if there is none. With K = count, prints
# the number of programs.
# For GitHub Actions (arm64-ladder.yml).

set -euo pipefail
[ $# -ge 3 ] || { echo "usage: shard.sh K N RUNGS [CATALOG]" >&2; exit 2; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
perl -MJSON::PP -e '
  my ($k, $n, $rungs, $path) = @ARGV;
  open my $f, "<", $path or die "shard.sh: $path: $!\n";
  my $catalog = decode_json(do { local $/; <$f> });
  my @tokens = split /,/, $rungs;
  my @ids;
  for my $p (@{ $catalog->{programs} }) {
    (my $milestone = $p->{rung}) =~ s/\..*//;
    next unless grep { $_ eq "all" || lc($_) eq $p->{rung} || lc($_) eq $milestone } @tokens;
    push @ids, $p->{id};
  }
  if ($k eq "count") { print scalar(@ids), "\n"; exit 0 }
  my @mine = map { $ids[$_] } grep { $_ % $n == $k } 0 .. $#ids;
  if (!@mine) { print "EMPTY\n"; exit 0 }
  print "^(?:", join("|", map { quotemeta } @mine), ")\$\n";
' "$1" "$2" "$3" "${4:-$here/../catalog.json}"
