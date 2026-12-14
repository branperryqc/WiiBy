#!/bin/sh
# Applique le patch Emby aux sources WiiFin (idempotent)
set -e
cd "$(dirname "$0")/.."

if grep -q "s_serverInfo" source/jellyfin/JellyfinClient.cpp; then
    echo "Patch Emby déjà appliqué — rien à faire."
    exit 0
fi

if git apply --check patches/emby.patch 2>/dev/null; then
    git apply patches/emby.patch
    echo "Patch Emby appliqué avec succès."
else
    echo "Contexte différent (mise à jour du dépôt parent ?) — tentative en mode 3-way..."
    git apply --3way patches/emby.patch
fi