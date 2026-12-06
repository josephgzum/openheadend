#!/usr/bin/env bash
# ==============================================================================
# OpenHeadend Automated Installer for Ubuntu 22.04 LTS
# - Installs Python 3.10+, dvb-tools, psmisc (fuser), Node.js 20 LTS
# - Configures /opt/openheadend, /var/lib/openheadend, /etc/mumudvb/configs
# - Installs mumudvb@.service, openheadend.service (port 8000) & sudoers
# - Compiles React + Vite + Tailwind frontend
# ==============================================================================
set -euo pipefail

INSTALL_DIR="/opt/openheadend"
DATA_DIR="/var/lib/openheadend"
MUMU_CONF_DIR="/etc/mumudvb/configs"
OSCAM_CONF_DIR="/etc/openheadend/oscam"
SERVICE_USER="openheadend"
WITH_OSCAM="${1:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${EUID}" -ne 0 ]]; then
    echo "[ERROR] Ejecute este script como root (sudo bash install.sh)." >&2
    exit 1
fi

echo "============================================================"
echo "  OpenHeadend - Instalador Profesional para Ubuntu 22.04 LTS"
echo "============================================================"

# 1. Dependencias del sistema
echo "[1/9] Instalando dependencias del sistema..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq \
    python3 \
    python3-venv \
    python3-pip \
    dvb-tools \
    ffmpeg \
    psmisc \
    curl \
    ca-certificates \
    gnupg \
    rsync

# 2. Instalar Node.js 20 LTS si no está instalado o es < v18
if ! command -v node >/dev/null 2>&1 || [[ "$(node -v | sed 's/v//' | cut -d. -f1)" -lt 18 ]]; then
    echo "[2/9] Instalando Node.js 20.x LTS..."
    mkdir -p /etc/apt/keyrings
    curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key \
        | gpg --dearmor --yes -o /etc/apt/keyrings/nodesource.gpg
    echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_20.x nodistro main" \
        > /etc/apt/sources.list.d/nodesource.list
    apt-get update -qq
    apt-get install -y -qq nodejs
else
    echo "[2/9] Node.js ya disponible: $(node -v)"
fi

# 3. Verificar o compilar MuMuDVB 2.1.0 (sin tocar drivers DVB del kernel)
if [[ ! -x "/usr/local/bin/mumudvb" ]]; then
    echo "[3/9] MuMuDVB no encontrado: compilando e instalando MuMuDVB 2.1.0 en /usr/local/bin/mumudvb..."
    apt-get install -y -qq --no-install-recommends \
        build-essential \
        autoconf \
        automake \
        libtool \
        gettext \
        git \
        pkg-config \
        libdvbcsa-dev

    MUMU_BUILD_DIR="$(mktemp -d /tmp/mumudvb-build.XXXXXX)"
    trap 'rm -rf "${MUMU_BUILD_DIR}"' EXIT

    git clone --depth 1 https://github.com/braice/MuMuDVB.git "${MUMU_BUILD_DIR}"
    pushd "${MUMU_BUILD_DIR}" >/dev/null
    autoreconf -i -f
    CFLAGS="-O2 -fcommon" ./configure --prefix=/usr/local --enable-scam-support --disable-cam-support
    make -j"$(nproc)"
    make install
    popd >/dev/null

    rm -rf "${MUMU_BUILD_DIR}"
    trap - EXIT
    hash -r
    echo "[OK] MuMuDVB instalado en /usr/local/bin/mumudvb ($(/usr/local/bin/mumudvb --version 2>&1 | head -n 1 || echo '2.1.0'))"
else
    echo "[3/9] MuMuDVB ya detectado en /usr/local/bin/mumudvb (conservado)."
fi

# 4. Crear usuario de servicio y directorios
echo "[4/9] Configurando usuario '${SERVICE_USER}' y directorios..."
if ! id -u "${SERVICE_USER}" >/dev/null 2>&1; then
    useradd --system --no-create-home --shell /usr/sbin/nologin "${SERVICE_USER}"
fi
usermod -aG video,systemd-journal "${SERVICE_USER}" || true

mkdir -p "${INSTALL_DIR}" "${DATA_DIR}" "${MUMU_CONF_DIR}" "${OSCAM_CONF_DIR}" /run/mumudvb
chmod 0755 /run/mumudvb
echo "d /run/mumudvb 0755 root root -" > /etc/tmpfiles.d/mumudvb.conf

# Compilar OSCam si se solicita (--with-oscam) y no está instalado
if [[ "${WITH_OSCAM}" == "--with-oscam" ]] && ! command -v oscam >/dev/null 2>&1; then
    echo "       Compilando OSCam en /usr/local/bin/oscam (--with-oscam)..."
    apt-get install -y -qq --no-install-recommends build-essential git libssl-dev libpcsclite-dev libusb-1.0-0-dev || true
    OSCAM_BUILD_DIR="$(mktemp -d /tmp/oscam-build.XXXXXX)"
    if git clone --depth 1 https://git.streamboard.tv/common/oscam.git "${OSCAM_BUILD_DIR}"; then
        pushd "${OSCAM_BUILD_DIR}" >/dev/null
        make -j"$(nproc)" CONF_DIR="${OSCAM_CONF_DIR}" && cp Distribution/oscam-* /usr/local/bin/oscam && chmod 0755 /usr/local/bin/oscam || true
        popd >/dev/null
    fi
    rm -rf "${OSCAM_BUILD_DIR}"
fi

if [[ "${SCRIPT_DIR}" != "${INSTALL_DIR}" ]]; then
    echo "[5/9] Sincronizando proyecto hacia ${INSTALL_DIR}..."
    rsync -a --delete \
        --exclude 'backend/venv' \
        --exclude 'frontend/node_modules' \
        --exclude 'frontend/dist' \
        --exclude '__pycache__' \
        "${SCRIPT_DIR}/" "${INSTALL_DIR}/"
else
    echo "[5/9] Proyecto ya ubicado en ${INSTALL_DIR}."
fi

# 5. Entorno virtual Python y dependencias Backend
echo "[6/9] Configurando entorno virtual Python e instalando dependencias FastAPI..."
python3 -m venv "${INSTALL_DIR}/backend/venv"
"${INSTALL_DIR}/backend/venv/bin/pip" install --upgrade pip -q
"${INSTALL_DIR}/backend/venv/bin/pip" install -r "${INSTALL_DIR}/backend/requirements.txt" -q

# 6. Compilar Frontend (React + Vite + Tailwind)
echo "[7/9] Compilando interfaz web (React + Vite + Tailwind CSS)..."
pushd "${INSTALL_DIR}/frontend" >/dev/null
export NODE_OPTIONS="--dns-result-order=ipv4first"
npm install \
    --no-audit \
    --no-fund \
    --legacy-peer-deps \
    --fetch-retries=3 \
    --fetch-timeout=30000 \
    --loglevel=http
npm run build
popd >/dev/null

# 7. Permisos, sudoers y unidades systemd
echo "[8/9] Instalando reglas sudoers y servicios systemd..."
chown -R "${SERVICE_USER}:${SERVICE_USER}" "${INSTALL_DIR}" "${DATA_DIR}" "${MUMU_CONF_DIR}" "${OSCAM_CONF_DIR}"
chmod 750 "${DATA_DIR}"
chmod 775 "${MUMU_CONF_DIR}" "${OSCAM_CONF_DIR}"

# Instalar sudoers validado con visudo
cp "${INSTALL_DIR}/deploy/openheadend-sudoers" /etc/sudoers.d/openheadend
chmod 0440 /etc/sudoers.d/openheadend
visudo -cf /etc/sudoers.d/openheadend

# Instalar o actualizar mumudvb@.service garantizando RuntimeDirectory=mumudvb y RuntimeDirectoryPreserve=yes
if [[ ! -f /etc/systemd/system/mumudvb@.service ]]; then
    cp "${INSTALL_DIR}/deploy/mumudvb@.service" /etc/systemd/system/mumudvb@.service
    echo "       Instalado /etc/systemd/system/mumudvb@.service"
else
    "${INSTALL_DIR}/backend/venv/bin/python" -c "
from pathlib import Path
import sys
sys.path.insert(0, '${INSTALL_DIR}/backend')
from app.services.systemd_manager import ensure_mumudvb_runtime_directory_in_unit
p = Path('/etc/systemd/system/mumudvb@.service')
orig = p.read_text(encoding='utf-8')
updated = ensure_mumudvb_runtime_directory_in_unit(orig)
if updated != orig:
    p.write_text(updated, encoding='utf-8')
    print('       Actualizado /etc/systemd/system/mumudvb@.service con RuntimeDirectory=mumudvb y RuntimeDirectoryPreserve=yes')
else:
    print('       /etc/systemd/system/mumudvb@.service ya contiene RuntimeDirectory=mumudvb (conservado).')
"
fi

cp "${INSTALL_DIR}/deploy/openheadend.service" /etc/systemd/system/openheadend.service

# Instalar servicio sidecar OSCam gestionado por OpenHeadend
OSCAM_BIN_PATH="$(command -v oscam || echo '/usr/local/bin/oscam')"
sed "s|/usr/local/bin/oscam|${OSCAM_BIN_PATH}|g" \
    "${INSTALL_DIR}/deploy/openheadend-oscam.service" \
    > /etc/systemd/system/openheadend-oscam.service

# Instalar hook systemd-sleep para recuperar TBS6508 / MuMuDVB automáticamente tras suspensión
mkdir -p /lib/systemd/system-sleep
cp "${INSTALL_DIR}/deploy/openheadend-dvb-sleep" /lib/systemd/system-sleep/openheadend-dvb
chmod 0755 /lib/systemd/system-sleep/openheadend-dvb

systemctl daemon-reload
systemctl enable openheadend.service

# 8. Iniciar servicio
echo "[9/9] Iniciando OpenHeadend en el puerto 8000..."
systemctl restart openheadend.service
sleep 2
systemctl --no-pager --lines=10 status openheadend.service || true

SERVER_IP="$(hostname -I | awk '{print $1}')"
echo ""
echo "============================================================"
echo "  OpenHeadend instalado y en ejecución"
echo "------------------------------------------------------------"
echo "  Panel Web      : http://${SERVER_IP:-127.0.0.1}:8000"
echo "  Usuario inicial: admin"
echo "  Clave inicial  : admin  (cámbiela desde Ajustes)"
echo "  Playlist M3U   : http://${SERVER_IP:-127.0.0.1}:8000/api/playlist/master.m3u"
echo "  Configs MuMuDVB: ${MUMU_CONF_DIR}/tunerX.conf"
echo "============================================================"
