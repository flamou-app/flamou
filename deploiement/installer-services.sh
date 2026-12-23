#!/usr/bin/env bash
# Installe Guilde comme service utilisateur (systemctl --user, sans sudo) et le démarre.
# Le serveur du modèle local se lance à part : on n'y touche pas.
set -euo pipefail
if [[ $# -gt 0 ]]; then
  echo "Aucune option : le serveur du modèle local se lance à part." >&2
  exit 1
fi
ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RACINE="$(dirname "$ICI")"
UNITES="$HOME/.config/systemd/user"
CONF="$HOME/.config/guilde"
mkdir -p "$UNITES" "$CONF"
chmod 700 "$CONF"

if [[ ! -f "$CONF/env" ]]; then
  cat > "$CONF/env" <<FIN
# Réglages de Guilde (lus par le service). Après modification : systemctl --user restart guilde
# Données : le dossier standard (~/.local/share/guilde/donnees), sauf si tu en choisis un autre ici.
#GUILDE_DONNEES=/un/autre/dossier
GUILDE_PORT=8600
# Serveur du modèle local (compatible OpenAI, ex. llama-server) :
#GUILDE_URL_LLM=http://127.0.0.1:8091
# Après l'installation de Tailscale (docs/TAILSCALE.md) :
#GUILDE_TAILSCALE=100.x.y.z
#GUILDE_NOM_TAILSCALE=nom-du-pc.nom-du-reseau.ts.net
#GUILDE_CERT=$CONF/tls.crt
#GUILDE_CLE=$CONF/tls.key
FIN
  echo "Réglages créés : $CONF/env"
fi

# Des données avec au moins Majordome, sinon le service s'arrêterait aussitôt.
if ! "$RACINE/.venv/bin/guilde" agents >/dev/null 2>&1; then
  "$RACINE/.venv/bin/guilde" init
fi

SERVICE="$(<"$ICI/systemd/guilde.service")"
printf '%s\n' "${SERVICE//@PROGRAMME@/$RACINE}" > "$UNITES/guilde.service"
systemctl --user daemon-reload
systemctl --user enable --now guilde.service
echo
systemctl --user --no-pager status guilde.service | head -5
echo
echo "Guilde tourne : http://127.0.0.1:$(sed -n 's/^GUILDE_PORT=//p' "$CONF/env" | tail -1 | grep . || echo 8600) — pour appairer ce PC : guilde appairer --nom PC"
echo "Journal du service : journalctl --user -u guilde -f"
echo "Pour qu'il démarre aussi sans ouvrir de session (après une coupure) : loginctl enable-linger $USER"
