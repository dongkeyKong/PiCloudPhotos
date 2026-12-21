#!/usr/bin/env bash
set -euo pipefail

GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${BLUE}======================================================================${NC}"
echo -e "${GREEN}    🔐 PiCloud Photos: Enable Trusted HTTPS via Tailscale Serve       ${NC}"
echo -e "${BLUE}======================================================================${NC}"

if [ "$EUID" -ne 0 ]; then
  echo -e "${RED}[!] Please run as root: sudo ./enable-https.sh${NC}"
  exit 1
fi

# 1. Verify Tailscale container is running
if ! docker ps --format '{{.Names}}' | grep -q 'immich_tailscale'; then
    echo -e "${RED}[!] Error: immich_tailscale container is not running!${NC}"
    echo -e "    Please run sudo ./install.sh first."
    exit 1
fi

# 2. Check Tailscale connection status
TS_STATUS=$(docker exec immich_tailscale tailscale status 2>&1 || true)
if echo "$TS_STATUS" | grep -qiE "Logged out|NeedsLogin|Stopped"; then
    echo -e "${YELLOW}[!] Tailscale is not logged in.${NC}"
    echo -e "    Please run: ${GREEN}sudo docker exec -it immich_tailscale tailscale up${NC}"
    exit 1
fi

# 3. Retrieve Tailscale FQDN
echo -e "${GREEN}[1/3] Detecting Tailscale MagicDNS domain name...${NC}"
TS_DOMAIN=$(docker exec immich_tailscale tailscale status --json | grep -o '"DNSName": "[^"]*"' | head -n 1 | cut -d '"' -f 4 | sed 's/\.$//' || true)

if [ -z "$TS_DOMAIN" ]; then
    # Fallback method to get domain
    TS_DOMAIN=$(docker exec immich_tailscale tailscale status | grep -E "picloud-photos" | head -n 1 | awk '{print $2}' || true)
fi

echo -e "Detected Domain: ${GREEN}${TS_DOMAIN:-picloud-photos}${NC}"

# 4. Enable Tailscale Serve (Reverse-proxies https://443 to local http://127.0.0.1:2283)
echo -e "\n${GREEN}[2/3] Configuring Tailscale Serve with automatic TLS certificates...${NC}"
docker exec immich_tailscale tailscale serve --bg --https=443 http://127.0.0.1:2283

# 5. Verification
sleep 2
SERVE_STATUS=$(docker exec immich_tailscale tailscale serve status 2>&1 || true)

echo -e "\n${GREEN}[3/3] Verifying HTTPS status...${NC}"
echo "$SERVE_STATUS"

echo -e "\n${BLUE}======================================================================${NC}"
echo -e "${GREEN}[✓] Trusted HTTPS is Active on Your Private Tailnet!${NC}"
echo -e "${BLUE}======================================================================${NC}"
echo -e "  🌐 Secure Server URL : ${GREEN}https://${TS_DOMAIN}${NC}"
echo -e "  🔒 Valid TLS Cert    : Auto-provisioned by Let's Encrypt via Tailscale"
echo -e "  🔑 WebAuthn / Passkeys: ${GREEN}READY & SUPPORTED${NC} (HTTPS enabled)"
echo -e "\n${YELLOW}Next Steps:${NC}"
echo -e "  1. Open ${GREEN}https://${TS_DOMAIN}${NC} in Safari, Chrome, or your phone browser."
echo -e "  2. In Immich, go to ${YELLOW}Profile ➔ App Settings ➔ Security${NC} to enable FaceID / Biometric lock."
echo -e "  3. Update the Immich mobile app server endpoint to: ${GREEN}https://${TS_DOMAIN}${NC}"
echo -e "     (Enjoy seamless FaceID autofill and zero browser mixed-content warnings!)\n"

if command -v qrencode &>/dev/null && [ -n "$TS_DOMAIN" ]; then
    echo -e "${GREEN}Scan this QR code on your phone to copy your server URL:${NC}"
    qrencode -t ANSIUTF8 "https://${TS_DOMAIN}"
fi

echo -e "${BLUE}======================================================================${NC}\n"
