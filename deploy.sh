#!/usr/bin/env bash
# =============================================================================
# Paulina Kitchen - wdrożenie na serwerze Ubuntu (uruchamiaj NA SERWERZE).
#
# Skrypt jest idempotentny: to samo polecenie robi pierwszą instalację
# i późniejsze aktualizacje.
#
#   git clone https://github.com/Grzegorzwww/ksiazka_kucharska.git /opt/paulina-kitchen
#   cd /opt/paulina-kitchen
#   ./deploy.sh
#
# Co robi:
#   1. instaluje brakujące pakiety systemowe (python3-venv, git, curl),
#   2. tworzy użytkownika systemowego i katalog na dane (baza + zdjęcia),
#   3. (opcjonalnie) pobiera najnowszy kod z gita,
#   4. tworzy .venv i instaluje zależności z requirements.txt,
#   5. przy pierwszym uruchomieniu tworzy .env dla produkcji,
#   6. robi kopię bazy i wykonuje migracje (alembic upgrade head),
#   7. instaluje i restartuje usługę systemd,
#   8. sprawdza, czy aplikacja odpowiada.
#
# Aplikacja nasłuchuje tylko na 127.0.0.1:8000 - publicznie wystawia ją
# Cloudflare Tunnel (cloudflared) albo inny reverse proxy z HTTPS.
#
# Opcje:   --no-pull   nie wykonuj git pull (wdróż kod, który jest na dysku)
#          -h|--help   pomoc
# Zmienne środowiskowe (wszystkie opcjonalne):
#   SERVICE_NAME  (paulina-kitchen)       SERVICE_USER (paulina-kitchen)
#   DATA_DIR      (/var/lib/paulina-kitchen)
#   PORT          (8000)
#   PUBLIC_ORIGIN (https://paulina.warcgr.pl) - tylko przy tworzeniu .env
# =============================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_NAME="${SERVICE_NAME:-paulina-kitchen}"
SERVICE_USER="${SERVICE_USER:-paulina-kitchen}"
DATA_DIR="${DATA_DIR:-/var/lib/paulina-kitchen}"
PORT="${PORT:-8000}"
PUBLIC_ORIGIN="${PUBLIC_ORIGIN:-https://paulina.warcgr.pl}"
UNIT_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
DO_PULL=1

log()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m  %s\n' "$*" >&2; }
die()  { printf '\033[1;31mBŁĄD:\033[0m %s\n' "$*" >&2; exit 1; }

for arg in "$@"; do
  case "$arg" in
    --no-pull) DO_PULL=0 ;;
    -h|--help) sed -n '2,32p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "Nieznana opcja: $arg (użyj --help)" ;;
  esac
done

# --- uprawnienia --------------------------------------------------------------
if [[ $EUID -eq 0 ]]; then
  SUDO=""
else
  command -v sudo >/dev/null || die "Brak sudo - uruchom skrypt jako root albo zainstaluj sudo."
  SUDO="sudo"
  log "Skrypt użyje sudo (może zapytać o hasło)."
  sudo -v
fi
# Uruchamianie poleceń jako użytkownik usługi (root: runuser, inaczej: sudo -u).
as_service() {
  if [[ $EUID -eq 0 ]]; then runuser -u "$SERVICE_USER" -- "$@"; else sudo -u "$SERVICE_USER" "$@"; fi
}

[[ -f "$APP_DIR/backend/app/main.py" && -f "$APP_DIR/requirements.txt" ]] \
  || die "Skrypt musi leżeć w głównym katalogu projektu (obok requirements.txt)."
[[ "$PORT" =~ ^[0-9]+$ ]] || die "PORT musi być liczbą."

# --- 1. pakiety systemowe -----------------------------------------------------
log "Sprawdzam pakiety systemowe"
need=()
command -v git     >/dev/null || need+=(git)
command -v curl    >/dev/null || need+=(curl)
command -v python3 >/dev/null || need+=(python3)
python3 -c 'import venv, ensurepip' 2>/dev/null || need+=(python3-venv)
if ((${#need[@]})); then
  log "Instaluję: ${need[*]}"
  $SUDO apt-get update -qq
  $SUDO apt-get install -y -qq "${need[@]}"
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || die "Wymagany Python 3.10 lub nowszy (masz $(python3 -V 2>&1))."

# --- 2. użytkownik usługi i katalog danych -----------------------------------
if ! id -u "$SERVICE_USER" >/dev/null 2>&1; then
  log "Tworzę użytkownika systemowego $SERVICE_USER"
  $SUDO useradd --system --no-create-home --home-dir "$DATA_DIR" \
    --shell /usr/sbin/nologin "$SERVICE_USER"
fi
if [[ ! -d "$DATA_DIR" ]]; then
  log "Tworzę katalog danych $DATA_DIR"
  $SUDO install -d -m 750 -o "$SERVICE_USER" -g "$SERVICE_USER" "$DATA_DIR"
fi
$SUDO chown "$SERVICE_USER:$SERVICE_USER" "$DATA_DIR"
$SUDO chmod 750 "$DATA_DIR"

# --- 3. kod -------------------------------------------------------------------
if [[ $DO_PULL -eq 1 ]]; then
  if [[ -d "$APP_DIR/.git" ]]; then
    branch="$(git -C "$APP_DIR" rev-parse --abbrev-ref HEAD)"
    log "Pobieram zmiany z gita (gałąź: $branch)"
    git -C "$APP_DIR" pull --ff-only
  else
    warn "To nie jest repozytorium git - pomijam pobieranie kodu."
  fi
else
  log "Pomijam git pull (--no-pull)"
fi

# --- 4. środowisko Pythona ----------------------------------------------------
if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
  log "Tworzę środowisko wirtualne .venv"
  python3 -m venv "$APP_DIR/.venv"
fi
log "Instaluję zależności"
"$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

# --- 5. plik .env -------------------------------------------------------------
ENV_FILE="$APP_DIR/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  log "Tworzę $ENV_FILE (produkcja, origin: $PUBLIC_ORIGIN)"
  cat >"$ENV_FILE" <<EOF
APP_ENV=production
DATA_DIR=$DATA_DIR
PUBLIC_ORIGIN=$PUBLIC_ORIGIN
SESSION_LIFETIME_DAYS=30
COOKIE_SECURE=true
MAX_UPLOAD_MB=10
# true tylko gdy przed aplikacją stoi cloudflared na tym samym serwerze
TRUST_PROXY_HEADERS=true
EOF
else
  log "Używam istniejącego $ENV_FILE"
  grep -qE '^APP_ENV=production' "$ENV_FILE"  || warn ".env: APP_ENV nie jest ustawione na production!"
  grep -qE '^COOKIE_SECURE=true' "$ENV_FILE"  || warn ".env: COOKIE_SECURE nie jest ustawione na true!"
  grep -qE "^DATA_DIR=$DATA_DIR/?$" "$ENV_FILE" || warn ".env: DATA_DIR różni się od $DATA_DIR (sprawdź, czy to zamierzone)."
fi
# Usługa działa jako inny użytkownik - musi móc czytać .env, a inni nie.
$SUDO chgrp "$SERVICE_USER" "$ENV_FILE"
$SUDO chmod 640 "$ENV_FILE"

# Usługa musi móc czytać kod (np. gdy projekt leży w prywatnym katalogu domowym - nie da rady).
if ! as_service test -r "$APP_DIR/backend/app/main.py" 2>/dev/null; then
  die "Użytkownik $SERVICE_USER nie ma dostępu do $APP_DIR. Umieść projekt np. w /opt/paulina-kitchen
       (sudo git clone ... /opt/paulina-kitchen && sudo chown -R \$USER: /opt/paulina-kitchen)."
fi

run_as_service() {  # run_as_service <katalog> <polecenie...>
  local dir="$1"; shift
  (cd "$dir" && as_service env PYTHONDONTWRITEBYTECODE=1 "$@")
}

# --- 6. kopia bazy i migracje -------------------------------------------------
DB_FILE="$DATA_DIR/paulina_kitchen.db"
if $SUDO test -f "$DB_FILE"; then
  log "Kopia zapasowa bazy przed migracją"
  as_service install -d -m 750 "$DATA_DIR/backups"
  stamp="$(date +%Y%m%d-%H%M%S)"
  as_service "$APP_DIR/.venv/bin/python" - "$DB_FILE" "$DATA_DIR/backups/paulina_kitchen-$stamp.db" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1])
dst = sqlite3.connect(sys.argv[2])
with dst:
    src.backup(dst)
dst.close(); src.close()
PY
  # zostaw 10 najnowszych kopii
  $SUDO bash -c "ls -1t '$DATA_DIR'/backups/paulina_kitchen-*.db 2>/dev/null | tail -n +11 | xargs -r rm -f --"
fi
log "Migracje bazy (alembic upgrade head)"
run_as_service "$APP_DIR/backend" "$APP_DIR/.venv/bin/alembic" upgrade head

# --- 7. usługa systemd --------------------------------------------------------
log "Instaluję usługę systemd: $SERVICE_NAME"
unit="$(cat <<EOF
[Unit]
Description=Paulina Kitchen (FastAPI)
After=network.target

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$APP_DIR/backend
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=$APP_DIR/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port $PORT --workers 1
Restart=on-failure
RestartSec=3

# Ograniczenia: usługa pisze tylko do katalogu danych.
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=$DATA_DIR
ProtectKernelTunables=true
ProtectControlGroups=true
RestrictSUIDSGID=true
LockPersonality=true

[Install]
WantedBy=multi-user.target
EOF
)"
if ! $SUDO test -f "$UNIT_FILE" || [[ "$($SUDO cat "$UNIT_FILE")" != "$unit" ]]; then
  printf '%s\n' "$unit" | $SUDO tee "$UNIT_FILE" >/dev/null
  $SUDO systemctl daemon-reload
fi
$SUDO systemctl enable "$SERVICE_NAME" >/dev/null 2>&1
$SUDO systemctl restart "$SERVICE_NAME"

# --- 8. sprawdzenie -----------------------------------------------------------
log "Czekam na start aplikacji"
ok=0
for _ in $(seq 1 20); do
  if curl -fsS -o /dev/null "http://127.0.0.1:$PORT/"; then ok=1; break; fi
  sleep 1
done
if [[ $ok -ne 1 ]]; then
  $SUDO journalctl -u "$SERVICE_NAME" -n 40 --no-pager || true
  die "Aplikacja nie odpowiada na http://127.0.0.1:$PORT/ - logi powyżej."
fi
status="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/auth/me")"
[[ "$status" == "401" ]] || warn "GET /api/auth/me zwrócił $status (oczekiwano 401 dla niezalogowanego)."

log "Gotowe. Aplikacja działa na http://127.0.0.1:$PORT (publicznie: $PUBLIC_ORIGIN)"
cat <<EOF

Przydatne polecenia:
  sudo systemctl status $SERVICE_NAME
  sudo journalctl -u $SERVICE_NAME -f

Pierwsze uruchomienie - załóż konto (zapyta o hasło):
  cd $APP_DIR/backend && sudo -u $SERVICE_USER $APP_DIR/.venv/bin/python -m app.cli create-user paulina

Pamiętaj: $PUBLIC_ORIGIN musi być kierowany (np. przez cloudflared) na http://127.0.0.1:$PORT.
Kopie bazy: $DATA_DIR/backups (10 ostatnich).
EOF
