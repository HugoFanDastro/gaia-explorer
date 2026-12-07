#!/usr/bin/env bash
#
# GAIA Explorer - privileged code update.
#
#   gaia-update.sh --archive FILE --sha256 HASH
#                  [--app DIR] [--service UNIT] [--base DIR]
#                  [--validator PATH] [--rehearse]
#
# Replaces the application code only. The runtime environment (.venv), the
# Three.js build (web/node_modules) and any data directory are never touched
# (the catalogue lives outside the code tree by configuration; the exclusion
# means a mistaken layout cannot cost the data), and a change to
# requirements-lock.txt is refused rather than half-applied:
# dependencies are updated deliberately, never as a side effect of a code swap.
#
# The archive is checked before it is unpacked: absolute paths, ".." components,
# links, device nodes, special permission bits, oversized members and reserved
# paths (.env, .venv, .git, web/node_modules, __pycache__) are rejected, and it
# is unpacked without honouring archived ownership or permission bits.
#
# The current code is saved first. If validation fails, the saved tree is
# restored and the service restarted; archive and backup stay on disk either
# way, and the failure is reported with a non-zero status.
#
# --rehearse performs the same file operations without touching systemd and
# without requiring root; the target must live under /tmp or /var/tmp, so a
# rehearsal can never reach the installed application.

set -euo pipefail

umask 077

APP=/opt/gaia-explorer/app
UNIT=gaia-explorer.service
BASE=/var/tmp/gaia-update
VALIDATOR=""
ARCHIVE=""
ARCHIVE_SHA=""
REHEARSE=0
MAX_FILE_MB=64
READY_URL="http://127.0.0.1:8010/"

fail() { echo "ECHEC $1"; exit 1; }

usage() { sed -n '3,20p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
    case "$1" in
        --archive)   [ $# -ge 2 ] || fail "ARGUMENT_SANS_VALEUR=$1"; ARCHIVE=$2; shift 2 ;;
        --sha256)    [ $# -ge 2 ] || fail "ARGUMENT_SANS_VALEUR=$1"; ARCHIVE_SHA=$2; shift 2 ;;
        --app)       [ $# -ge 2 ] || fail "ARGUMENT_SANS_VALEUR=$1"; APP=$2; shift 2 ;;
        --service)   [ $# -ge 2 ] || fail "ARGUMENT_SANS_VALEUR=$1"; UNIT=$2; shift 2 ;;
        --base)      [ $# -ge 2 ] || fail "ARGUMENT_SANS_VALEUR=$1"; BASE=$2; shift 2 ;;
        --validator) [ $# -ge 2 ] || fail "ARGUMENT_SANS_VALEUR=$1"; VALIDATOR=$2; shift 2 ;;
        --rehearse)  REHEARSE=1; shift ;;
        -h|--help)   usage; exit 0 ;;
        *)           fail "ARGUMENT_INCONNU=$1" ;;
    esac
done

# ---------------------------------------------------------------- 1. inputs

[ -n "$ARCHIVE" ] || fail "ARCHIVE_MANQUANTE"
[ -f "$ARCHIVE" ] || fail "ARCHIVE_INTROUVABLE=$ARCHIVE"
[ -n "$ARCHIVE_SHA" ] || fail "EMPREINTE_MANQUANTE"
[ "$(sha256sum "$ARCHIVE" | cut -d' ' -f1)" = "$ARCHIVE_SHA" ] || fail "EMPREINTE_ARCHIVE"
[ -d "$APP" ] || fail "APPLICATION_ABSENTE=$APP"

RSYNC_OWNER=()

if [ "$REHEARSE" -eq 1 ]; then

    case "$APP" in
        /tmp/*|/var/tmp/*) ;;
        *) fail "REPETITION_HORS_TMP=$APP" ;;
    esac

    UNIT=""

else

    [ "$(id -u)" -eq 0 ] || fail "REFUS_NON_ROOT"

    case "$APP" in
        /opt/*) ;;
        *) fail "APPLICATION_HORS_PERIMETRE=$APP" ;;
    esac

    [ "$(stat -c %u "$APP")" -eq 0 ] || fail "APPLICATION_NON_ROOT=$APP"

    RSYNC_OWNER=(--chown=root:root)

fi

install -d -m 0700 "$BASE"
[ "$(stat -c %u "$BASE")" -eq "$(id -u)" ] || fail "BASE_NON_PROPRIETAIRE=$BASE"

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
WORK="$BASE/work-$STAMP"
RESTORE="$BASE/restore-$STAMP"
BACKUP="$BASE/code-$STAMP.tar.gz"
PATHS="$BASE/paths-$STAMP.txt"
MODES="$BASE/modes-$STAMP.txt"

install -d -m 0700 "$WORK"

cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

echo "== ARCHIVE=$ARCHIVE"
echo "== EMPREINTE=OK APP=$APP SERVICE=${UNIT:-aucun}"

# ------------------------------------------------- 2. archive, before unpack

tar -tzf "$ARCHIVE" > "$PATHS" 2>/dev/null || fail "ARCHIVE_ILLISIBLE"
tar -tvzf "$ARCHIVE" > "$MODES" 2>/dev/null || fail "ARCHIVE_ILLISIBLE"

[ -s "$PATHS" ] || fail "ARCHIVE_VIDE"

if grep -qE '^/' "$PATHS"; then fail "CHEMIN_ABSOLU"; fi
if grep -qE '(^|/)\.\.(/|$)' "$PATHS"; then fail "CHEMIN_RELATIF_REMONTE"; fi
if grep -q '\\' "$PATHS"; then fail "CHEMIN_ECHAPPE"; fi

# Seuls les fichiers et les repertoires sont acceptes : pas de lien, pas de
# peripherique, pas de tube nomme.
if grep -qvE '^[-d]' "$MODES"; then fail "MEMBRE_NON_FICHIER"; fi

# setuid, setgid, sticky.
if grep -qE '^[-d][rwx-]{2}[sS]|^[-d][rwx-]{5}[sS]|^[-d][rwx-]{8}[tT]' "$MODES"; then
    fail "BITS_SPECIAUX"
fi

tar -xzf "$ARCHIVE" -C "$WORK" --no-same-owner --no-same-permissions \
    || fail "EXTRACTION"

if [ -n "$(find "$WORK" -type l -print -quit)" ]; then fail "LIEN_SYMBOLIQUE"; fi
if [ -n "$(find "$WORK" ! -type d ! -type f -print -quit)" ]; then fail "TYPE_INATTENDU"; fi
if [ -n "$(find "$WORK" -type f -size +"${MAX_FILE_MB}"M -print -quit)" ]; then
    fail "FICHIER_TROP_VOLUMINEUX"
fi

for attendu in main.py config/settings.py src/api/server.py web/index.html; do
    if [ ! -f "$WORK/$attendu" ]; then fail "CONTENU_INCOMPLET=$attendu"; fi
done

for interdit in .env .venv .git web/node_modules __pycache__; do
    if [ -e "$WORK/$interdit" ]; then fail "CONTENU_INTERDIT=$interdit"; fi
done

find "$WORK" -type d -exec chmod 0755 {} +
find "$WORK" -type f -exec chmod go-w {} +

echo "== CONTENU=OK"

# ------------------------------------------------------- 3. dependencies

if [ -f "$APP/requirements-lock.txt" ]; then
    if ! cmp -s "$APP/requirements-lock.txt" "$WORK/requirements-lock.txt"; then
        fail "DEPENDANCES_DIFFERENTES"
    fi
    echo "== DEPENDANCES=INCHANGEES"
fi

# ------------------------------------------------------------ 4. backup

tar -czf "$BACKUP" -C "$APP" \
    --exclude='./.venv' --exclude='./web/node_modules' \
    --exclude='./data' --exclude='__pycache__' --exclude='./.git' . \
    || fail "SAUVEGARDE"

[ -s "$BACKUP" ] || fail "SAUVEGARDE_VIDE"
chmod 0600 "$BACKUP"
echo "== SAUVEGARDE=$BACKUP OCTETS=$(stat -c %s "$BACKUP")"

service_stop() {
    [ -n "$UNIT" ] || return 0
    systemctl stop "$UNIT" || fail "ARRET_REFUSE"
    for _ in $(seq 1 60); do
        systemctl is-active --quiet "$UNIT" || return 0
        sleep 0.5
    done
    fail "SERVICE_ENCORE_ACTIF"
}

service_start() {
    [ -n "$UNIT" ] || return 0
    systemctl start "$UNIT" || fail "DEMARRAGE_REFUSE"
}

# ------------------------------------------------------ 5. swap the code

service_stop

rsync -a --delete \
    --exclude='.venv' --exclude='web/node_modules' \
    --exclude='data' --exclude='__pycache__' --exclude='.git' \
    "${RSYNC_OWNER[@]}" "$WORK/" "$APP/" || fail "SYNCHRONISATION"

echo "== SYNCHRONISATION=OK"

# --------------------------------------------------------- 6. validation

service_start

validated=0

if [ -n "$VALIDATOR" ]; then
    if "$VALIDATOR"; then validated=1; fi
elif [ -n "$UNIT" ]; then
    for _ in $(seq 1 120); do
        if curl -fsS -o /dev/null --max-time 2 "$READY_URL"; then
            validated=1
            break
        fi
        sleep 1
    done
else
    validated=1
fi

if [ "$validated" -eq 1 ]; then
    echo "MISE_A_JOUR_TERMINEE"
    echo "ARCHIVE_UTILISEE=$ARCHIVE"
    echo "SAUVEGARDE_CONSERVEE=$BACKUP"
    exit 0
fi

# ---------------------------------------------------------- 7. rollback

echo "== VALIDATION_EN_ECHEC ROLLBACK"
service_stop

install -d -m 0700 "$RESTORE"
tar -xzf "$BACKUP" -C "$RESTORE" || fail "RESTAURATION"

rsync -a --delete \
    --exclude='.venv' --exclude='web/node_modules' \
    --exclude='data' --exclude='__pycache__' --exclude='.git' \
    "${RSYNC_OWNER[@]}" "$RESTORE/" "$APP/" || fail "RESTAURATION_SYNC"

service_start

state="SERVICE_INCONNU"

if [ -n "$UNIT" ]; then
    for _ in $(seq 1 120); do
        if curl -fsS -o /dev/null --max-time 2 "$READY_URL"; then
            state="SERVICE_PRET"
            break
        fi
        sleep 1
    done
fi

echo "ROLLBACK_EFFECTUE=OUI"
echo "ETAT_APRES_ROLLBACK=$state"
echo "SAUVEGARDE_CONSERVEE=$BACKUP"
echo "DOSSIER_RESTAURE=$RESTORE"
echo "MISE_A_JOUR_ANNULEE"

exit 1
