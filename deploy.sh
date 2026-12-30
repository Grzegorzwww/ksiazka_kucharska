#!/usr/bin/env bash
# =============================================================================
# Książka Kucharska - wdrożenie na serwerze Ubuntu (uruchamiaj NA SERWERZE).
#
# Wszystko leży w jednym katalogu (tym, w którym jest ten skrypt) i działa
# jako użytkownik, który uruchomił skrypt. Skrypt jest idempotentny: to samo
# polecenie robi pierwszą instalację i późniejsze aktualizacje.
#
#   git clone https://github.com/Grzegorzwww/ksiazka_kucharska.git ~/ksiazka_kucharska
#   cd ~/ksiazka_kucharska && git checkout develop
#   ./deploy.sh
#
# Co robi:
#   1. instaluje brakujące pakiety systemowe (python3-venv, git, curl),
#   2. pobiera najnowszy kod z gita,
#   3. tworzy .venv i instaluje zależności z requirements.txt,
#   4. przy pierwszym uruchomieniu tworzy .env dla produkcji,
#   5. robi kopię bazy (./data/backups) i wykonuje migracje (alembic),
#   6. instaluje i restartuje usługę systemd (działa jako Ty),
#   7. sprawdza, czy aplikacja odpowiada.
#
# Dane (baza, zdjęcia) są w ./data - poza gitem. Aplikacja nasłuchuje tylko
# na 127.0.0.1:PORT; publicznie wystawia ją Cloudflare Tunnel / reverse proxy.
# sudo jest potrzebne tylko do apt i do instalacji usługi systemd.
#
# Opcje:   --no-pull   nie wykonuj git pull (wdróż kod, który jest na dysku)
#          -h|--help   pomoc
# Zmienne środowiskowe (opcjonalne):
#   SERVICE_NAME  (paulina-kitchen)
#   PORT          (8010)
#   PUBLIC_ORIGIN (https://paulina.warcgr.pl) - tylko przy tworzeniu .env
# =============================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_USER="$(id -un)"
RUN_GROUP="$(id -gn)"
SERVICE_NAME="${SERVICE_NAME:-paulina-kitchen}"
PORT="${PORT:-8010}"
PUBLIC_ORIGIN="${PUBLIC_ORIGIN:-https://paulina.warcgr.pl}"
DATA_DIR="$APP_DIR/data"
UNIT_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
DO_PULL=1

log()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m  %s\n' "$*" >&2; }
die()  { printf '\033[1;31mBŁĄD:\033[0m %s\n' "$*" >&2; exit 1; }

for arg in "$@"; do
  case "$arg" in
    --no-pull) DO_PULL=0 ;;
    -h|--help) sed -n '2,34p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "Nieznana opcja: $arg (użyj --help)" ;;
  esac
done

[[ -f "$APP_DIR/backend/app/main.py" && -f "$APP_DIR/requirements.txt" ]] \
  || die "Skrypt musi leżeć w głównym katalogu projektu (obok requirements.txt)."
[[ "$PORT" =~ ^[0-9]+$ ]] || die "PORT musi być liczbą."

if [[ $EUID -eq 0 ]]; then
  SUDO=""
  warn "Uruchomiono jako root - usługa też będzie działać jako root. Lepiej uruchomić jako zwykły użytkownik."
else
  command -v sudo >/dev/null || die "Brak sudo (potrzebne do apt i systemd)."
  SUDO="sudo"
  sudo -v
fi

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

# --- 2. kod -------------------------------------------------------------------
if [[ $DO_PULL -eq 1 ]]; then
  if [[ -d "$APP_DIR/.git" ]]; then
    log "Pobieram zmiany z gita (gałąź: $(git -C "$APP_DIR" rev-parse --abbrev-ref HEAD))"
    git -C "$APP_DIR" pull --ff-only
  else
    warn "To nie jest repozytorium git - pomijam pobieranie kodu."
  fi
else
  log "Pomijam git pull (--no-pull)"
fi

# --- 3. środowisko Pythona ----------------------------------------------------
if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
  log "Tworzę środowisko wirtualne .venv"
  python3 -m venv "$APP_DIR/.venv"
fi
log "Instaluję zależności"
"$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

# --- 4. plik .env i katalog danych -------------------------------------------
ENV_FILE="$APP_DIR/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  log "Tworzę $ENV_FILE (produkcja, origin: $PUBLIC_ORIGIN)"
  cat >"$ENV_FILE" <<EOF
APP_ENV=production
DATA_DIR=./data
PUBLIC_ORIGIN=$PUBLIC_ORIGIN
SESSION_LIFETIME_DAYS=30
COOKIE_SECURE=true
MAX_UPLOAD_MB=10
# true tylko gdy przed aplikacją stoi cloudflared na tym samym serwerze
TRUST_PROXY_HEADERS=true
EOF
else
  log "Używam istniejącego $ENV_FILE"
  grep -qE '^APP_ENV=production' "$ENV_FILE" || warn ".env: APP_ENV nie jest ustawione na production!"
  grep -qE '^COOKIE_SECURE=true' "$ENV_FILE" || warn ".env: COOKIE_SECURE nie jest ustawione na true!"
  grep -qE '^PUBLIC_ORIGIN=https://' "$ENV_FILE" || warn ".env: PUBLIC_ORIGIN nie zaczyna się od https:// (sprawdź, czy to zamierzone)."
fi
chmod 600 "$ENV_FILE"
mkdir -p "$DATA_DIR"
chmod 700 "$DATA_DIR"

# --- 5. kopia bazy i migracje -------------------------------------------------
DB_FILE="$DATA_DIR/paulina_kitchen.db"
if [[ -f "$DB_FILE" ]]; then
  log "Kopia zapasowa bazy przed migracją"
  mkdir -p "$DATA_DIR/backups"
  "$APP_DIR/.venv/bin/python" - "$DB_FILE" "$DATA_DIR/backups/paulina_kitchen-$(date +%Y%m%d-%H%M%S).db" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1])
dst = sqlite3.connect(sys.argv[2])
with dst:
    src.backup(dst)
dst.close(); src.close()
PY
  # zostaw 10 najnowszych kopii
  ls -1t "$DATA_DIR"/backups/paulina_kitchen-*.db 2>/dev/null | tail -n +11 | xargs -r rm -f --
fi
log "Migracje bazy (alembic upgrade head)"
(cd "$APP_DIR/backend" && "$APP_DIR/.venv/bin/alembic" upgrade head)

# --- 6. usługa systemd --------------------------------------------------------
log "Instaluję usługę systemd: $SERVICE_NAME (użytkownik: $RUN_USER)"
unit="$(cat <<EOF
[Unit]
Description=Książka Kucharska (FastAPI)
After=network.target

[Service]
Type=simple
User=$RUN_USER
Group=$RUN_GROUP
WorkingDirectory=$APP_DIR/backend
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=$APP_DIR/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port $PORT --workers 1
Restart=on-failure
RestartSec=3

# Ograniczenia: usługa może pisać tylko do katalogu danych.
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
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

# --- 7. sprawdzenie -----------------------------------------------------------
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
  cd $APP_DIR/backend && ../.venv/bin/python -m app.cli create-user paulina

Pamiętaj: $PUBLIC_ORIGIN musi być kierowany (np. przez cloudflared) na http://127.0.0.1:$PORT.
Dane: $DATA_DIR (baza + zdjęcia), kopie bazy: $DATA_DIR/backups (10 ostatnich).
EOF
