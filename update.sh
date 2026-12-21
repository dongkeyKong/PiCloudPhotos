#!/usr/bin/env bash
set -euo pipefail

GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${BLUE}======================================================================${NC}"
echo -e "${GREEN}          🔄 PiCloud Photos: Safe 1-Command Stack Upgrade             ${NC}"
echo -e "${BLUE}======================================================================${NC}"

if [ "$EUID" -ne 0 ]; then
  echo -e "${RED}[!] Please run as root: sudo ./update.sh${NC}"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ -f .env ]; then
    set -a
    # shellcheck disable=SC1091
    source .env
    set +a
fi

DB_USER="${DB_USERNAME:-postgres}"
BACKUP_DIR="/mnt/nvme/immich/database_backups"

# 1. Pre-upgrade safety database snapshot
echo -e "${GREEN}[1/4] Creating pre-upgrade PostgreSQL snapshot...${NC}"
if docker ps --format '{{.Names}}' | grep -q 'immich_postgres'; then
    mkdir -p "$BACKUP_DIR"
    chmod 700 "$BACKUP_DIR"
    SNAP_FILE="$BACKUP_DIR/pre_update_$(date +%Y%m%d_%H%M%S).sql.gz"
    docker exec -i immich_postgres pg_dumpall --clean --if-exists -U "$DB_USER" | gzip > "$SNAP_FILE"
    chmod 600 "$SNAP_FILE"
    echo -e "${GREEN}[✓] Snapshot saved: $SNAP_FILE${NC}"
else
    echo -e "${YELLOW}[!] immich_postgres not running; skipping snapshot.${NC}"
fi

# 2. Pull latest repo scripts (if git repo)
echo -e "${GREEN}[2/4] Pulling latest PiCloudPhotos scripts...${NC}"
if [ -d .git ]; then
    git pull --ff-only || echo -e "${YELLOW}[!] Git pull skipped (local modifications detected).${NC}"
    chmod +x ./*.sh backup/*.sh
fi

# 3. Pull latest container images & recreate stack
echo -e "${GREEN}[3/4] Pulling updated container images...${NC}"
docker compose pull
docker compose up -d

# 4. Prune old dangling images to protect NVMe/SD storage
echo -e "${GREEN}[4/4] Pruning old unused Docker images...${NC}"
docker image prune -f

echo -e "\n${GREEN}[✓] PiCloud Photos Upgrade Complete!${NC}\n"
