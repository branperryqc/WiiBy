#!/bin/sh
# Applique le patch Emby (support serveurs Emby) aux sources WiiFin.
# Idempotent : si déjà appliqué, ne fait rien.
#
# Stratégie :
#  1. `patch` (GNU) avec tolérance au décalage de lignes (-F3) et sans
#     tenir compte des fins de ligne (-l) — marche même hors dépôt git.
#  2. sinon `git apply` en secours ;
#  3. sinon échec explicite (le patch doit être mis à jour).
set -u
cd "$(dirname "$0")/.." || exit 1

PATCH=patches/emby.patch
SRC=source/jellyfin/JellyfinClient.cpp

if grep -q "Who is EmbyServer?" "$SRC"; then
    echo "Patch Emby déjà appliqué — rien à faire."
    exit 0
fi

if [ ! -f "$PATCH" ]; then
    echo "::error::$PATCH introuvable"
    exit 1
fi

# --- Tentative 1 : patch GNU, tolérant (dry-run d'abord) ---
if command -v patch >/dev/null 2>&1; then
    if patch --dry-run -p1 -N --forward -l -F3 -i "$PATCH" >/dev/null 2>&1; then
        patch -p1 -N --forward -l -F3 -i "$PATCH" || {
            echo "::error::patch a échoué lors de l'application réelle"
            exit 1
        }
        echo "Patch Emby appliqué avec succès (patch)."
        exit 0
    fi
else
    echo "patch absent — essai git apply"
fi

# --- Tentative 2 : git apply (sans --3way) ---
if [ -d .git ] && git apply --check "$PATCH" 2>/dev/null; then
    git apply "$PATCH"
    echo "Patch Emby appliqué avec succès (git apply)."
    exit 0
fi

echo "::error::Impossible d'appliquer patches/emby.patch : le contexte ne correspond pas au code actuel."
echo "Re-génère le patch depuis la version actuelle de source/jellyfin/JellyfinClient.cpp."
exit 1