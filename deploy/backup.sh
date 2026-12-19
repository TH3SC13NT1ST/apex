#!/usr/bin/env bash
# Nightly snapshot of data/ (including today's recorder files, which git skips), kept 14 days.
# Off-site copies are the private data repository (hourly) and its GitHub history.
set -euo pipefail
DEST=/var/backups/apex
tar -czf "$DEST/data-$(date +%F).tar.gz" --exclude=data/.git --exclude=data/apex.db -C /opt/apex data
ls -1t "$DEST"/data-*.tar.gz | tail -n +15 | xargs -r rm --
