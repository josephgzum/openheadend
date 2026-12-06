# OpenHeadend

![Ubuntu 22.04](https://img.shields.io/badge/Ubuntu-22.04%20LTS-E95420?logo=ubuntu&logoColor=white)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async%20%2B%20WS-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React%2018-Vite%20%2B%20Tailwind-61DAFB?logo=react&logoColor=black)
![MuMuDVB](https://img.shields.io/badge/MuMuDVB-2.1.0-1e293b)

**OpenHeadend** es una aplicación web profesional de código abierto (inspirada en el flujo de trabajo y estética NOC de **Astra Cesbo**) para gestionar tarjetas sintonizadoras DVB/ISDB-T en Linux (**Ubuntu 22.04 LTS**) sobre **MuMuDVB 2.1.0**, **dvb-tools** (`dvbv5-scan`, `dvb-fe-tool`) y servicios nativos de **systemd** (`mumudvb@.service`).

Diseñada y probada para cabeceras IPTV de producción con tarjetas multi-tuner como **TBS6508 Octa Tuner** (Terrestre ISDB-T / DVB-T / DVB-T2, Cable DVB-C y Satélite DVB-S / DVB-S2).

---

## Características Principales

### Monitor en Vivo (Dashboard NOC)
- **Telemetría en tiempo real vía WebSockets:** CPU, RAM, tráfico de red saliente (`Mbps`), total de adaptadores físicos, múltiplex activos y canales en transmisión.
- **Tabla maestra de streams estilo Astra:** LEDs de estado en vivo (`LOCK / ON AIR`, `TUNING`, `ERROR`, `OFFLINE`), SID, LCN, estándar y frecuencia.
- **Métricas RF dinámicas:** Barras de potencia (`dBm`) y calidad `C/N` (`dB` y `%`) leídas en vivo desde `/monitor/signal_power.json` y `/channels_list.json` de cada instancia MuMuDVB 2.1.0, junto con bitrate real (`kbps`/`Mbps`) y contador de errores CC (*Continuity Counter*).
- **Acciones rápidas por canal:** Copiar URL HTTP Unicast, copiar URL UDP/Multicast, **reproductor web integrado (`mpegts.js` / `hls.js`)** mediante proxy CORS-safe y reinicio rápido de tuner.

### Gestión de Hardware DVB (Adaptadores) y Fijado Persistente (`udev`)
- Detección automática mediante `mumudvb -l`, `/dev/dvb/adapter*`, `dvb-fe-tool` y atributos `sysfs` (bus PCI, serial USB y dirección MAC).
- **Fijado persistente anti-reordenamiento (`udev` + `modprobe.d`):** Genera `/etc/udev/rules.d/99-openheadend-dvb.rules` y `/etc/modprobe.d/openheadend-dvb.conf` para evitar que los adaptadores cambien de orden al reiniciar el servidor.
- Alias descriptivos por sintonizador, selección de estándar activo (`ISDBT`, `DVBT`, `DVBT2`, `DVBS`, `DVBS2`, `DVBC_ANNEX_A`) y control completo de unidades `systemd` (`start`, `stop`, `restart`, `enable`/`disable`).
- **Herramienta 1-Click para tarjetas TBS dual-frontend:** Crea y persiste automáticamente los enlaces simbólicos `demux1`, `dvr1` y `net1` requeridos para operar `frontend1` en modo satélite DVB-S/S2.

### Escáner de Frecuencias (`dvbv5-scan` Wizard)
- Detección automática de adaptador ocupado con `fuser` y opción en un clic para detener temporalmente `mumudvb@tunerX` antes de escanear.
- **Planes predefinidos incluidos:**
  - **ISDB-T Perú / Latinoamérica (6 MHz):** UHF canales 14 al 51 (`473143` kHz a `695143` kHz).
  - **DVB-T / DVB-T2 Europa / Latam (6 / 7 / 8 MHz).**
  - **Satélite DVB-S / DVB-S2:** Frecuencia (MHz), polaridad (`H`/`V`/`L`/`R`), Symbol Rate, LNB Universal / Banda C y DiSEqC.
  - **Frecuencia única manual.**
- Consola WebSocket en tiempo real con estado de enganche (`Lock 0x1f`), `dBm`, `C/N` y creación directa de múltiplex desde los resultados.

### Generador MuMuDVB 2.1.0 & Compatibilidad con Configs Existentes
- **Constructor visual de `/etc/mumudvb/configs/tunerX.conf`:** Salida HTTP Unicast, salida **UDP Push / Multicast** para **XUI / Xtream UI / Flussonic** (`autoconf_ip4`, `autoconf_multicast_port=10000+%number`, `multicast_auto_join=0`, `multicast_ttl`), `dvr_thread=1`, buffers y reescritura de tablas (`rewrite_pat`, `rewrite_pmt`, `rewrite_sdt`).
- **Editor `.conf` crudo avanzado** e **importación automática** de archivos `.conf` ya existentes en producción sin sobrescribirlos.

### Exportación IPTV, IP Restream, Failover, Sesiones, EPG y HTTPS/TLS
- **IP Restream & Salida HLS / SRT sin transcodificar (`-c copy`):** Captura flujos de red **HTTP MPEG-TS, UDP/RTP Multicast, HLS, RTSP y SRT (caller/listener)** y entrega en **HLS (`.m3u8`)** tanto para canales IP como DVB (`/api/hls/dvb/{id}/index.m3u8`), además de reenvío UDP/SRT.
- **Playlist M3U Maestra dinámica + HTTP Play (`/api/streams/play/{id}`):** personalización de nombres, grupos, logos (`tvg-logo`), orden y modos `?mode=play|http|udp|hls`.
- **Failover Multi-Fuente con Histéresis + Arranque Bajo Demanda (`on_demand`):** Lista ordenada de N fuentes de respaldo (HTTP, UDP, SRT, RTSP, HLS), retorno automático estabilizado sin *flapping* y sintonización bajo demanda que enciende/apaga el tuner automáticamente según haya clientes conectados.
- **Sesiones en Vivo, Clientes IPTV y Usuarios del Panel:** Monitor en tiempo real de clientes conectados con botón **Kick** instantáneo, webhooks de inicio/cierre de sesión, cuentas IPTV (`user`/`pass`) con límite de conexiones simultáneas (`max_connections`) y gestión visual de usuarios del panel (`admin`, `operator`, `viewer`).
- **HTTPS / TLS Nativo en el Puerto 8000:** Soporte para certificados propios o **Let's Encrypt** (por ruta en disco o pegado PEM), generador **autofirmado RSA 2048 con SANs en 1 clic**, WebSockets `wss://` automáticos y *fallback* seguro a HTTP anti-bloqueo.
- **Analizador de Stream & PIDs en vivo (estilo `astra --analyze`):** tabla de PIDs MPEG-TS (Dec/Hex), diagnóstico RF crudo e inspección profunda opcional con `ffprobe` (resolución, códec, FPS y pistas de audio).
- **Watchdog Automático + Hook `systemd-sleep`:** reinicio automático de tuners congelados en `0 kbps` y recuperación limpia de tarjetas PCIe TBS (`tbsecp3`) tras suspensión.
- **Alertas NOC en tiempo real:** notificaciones por **Telegram Bot** y **Webhooks** (Discord/Slack/JSON) ante pérdida RF, `C/N` bajo, picos CC o reinicios Watchdog.
- **Historial 24h, Sparklines y Prometheus (`/metrics`):** gráficos de 1h/6h/24h de `C/N`, Bitrate y CC + exportación estándar para Grafana / Prometheus / Zabbix.
- **Softcam / OSCam (`scam_support=1` + `libdvbcsa`)** con servicio sidecar opcional (`--with-oscam`), soporte Newcamd/CCcam/BISS y **Guía EPG DVB EIT → XMLTV (`/api/epg/guide.xml`)** sincronizada con `tvg-id`.
- **Backup / Migración JSON en 1 clic**, visor `journalctl -f` en vivo y autenticación **JWT + `bcrypt`**.

---

## Requisitos Previos

- **Sistema operativo:** Ubuntu 22.04 LTS (64-bit).
- **Drivers DVB:** Instalados y funcionando (`/dev/dvb/adapter*`). *El instalador no modifica los drivers del kernel.*

> Si `/usr/local/bin/mumudvb` no está instalado todavía, `install.sh` descarga y compila **MuMuDVB 2.1.0** automáticamente desde GitHub. Si ya tienes MuMuDVB corriendo, lo conserva intacto.

---

## Instalación Rápida (Un Solo Comando)

```bash
git clone https://github.com/josephgzum/openheadend.git
cd openheadend
sudo chmod +x install.sh
sudo ./install.sh
```

El instalador configura automáticamente:
1. Dependencias del sistema (`dvb-tools`, `psmisc`, Python 3, `venv`, Node.js 20 LTS).
2. Compilación de **MuMuDVB 2.1.0** en `/usr/local/bin/mumudvb` (solo si no existe).
3. Usuario de servicio dedicado `openheadend` (grupos `video` y `systemd-journal`) y permisos `sudoers` de mínimo privilegio.
4. Directorios `/opt/openheadend`, `/var/lib/openheadend`, `/etc/mumudvb/configs` y `/run/mumudvb` (persistente vía `/etc/tmpfiles.d/mumudvb.conf`).
5. Compilación del frontend React + Tailwind y servicio `openheadend.service` activo en el puerto **`8000`**.

---

## Acceso Inicial e Integración IPTV

| Recurso | URL / Valor |
| :--- | :--- |
| **Panel Web** | `http://<IP_DEL_SERVIDOR>:8000` |
| **Usuario inicial** | `admin` |
| **Contraseña inicial** | `admin` *(cámbiela desde el icono de llave en el menú lateral)* |
| **Playlist M3U (HTTP)** | `http://<IP_DEL_SERVIDOR>:8000/api/playlist/master.m3u` |
| **Playlist M3U (HLS `.m3u8`)** | `http://<IP_DEL_SERVIDOR>:8000/api/playlist/master.m3u?mode=hls` |
| **Playlist M3U (UDP)** | `http://<IP_DEL_SERVIDOR>:8000/api/playlist/master.m3u?mode=udp` |
| **Solo canales ON AIR** | `http://<IP_DEL_SERVIDOR>:8000/api/playlist/master.m3u?online=true` |
| **Guía EPG (XMLTV)** | `http://<IP_DEL_SERVIDOR>:8000/api/epg/guide.xml` |
| **Métricas Prometheus** | `http://<IP_DEL_SERVIDOR>:8000/metrics` |

---

## Estructura del Proyecto

```text
openheadend/
├── install.sh                    # Instalador automatizado Ubuntu 22.04 LTS
├── deploy/
│   ├── mumudvb@.service          # Plantilla systemd para instancias MuMuDVB
│   ├── openheadend.service       # Servicio systemd del panel web (puerto 8000)
│   └── openheadend-sudoers       # Reglas sudoers de mínimo privilegio
├── backend/
│   ├── requirements.txt
│   ├── run.py
│   ├── app/
│   │   ├── main.py               # FastAPI + WebSockets + SPA static server
│   │   ├── models.py / schemas.py / auth.py / database.py
│   │   ├── routers/              # REST API + WebSockets (/ws/telemetry, /ws/scanner, /ws/logs)
│   │   └── services/             # Parsers DVB/MuMuDVB/dvbv5, systemd, telemetry, M3U
│   └── tests/
│       └── test_parsers.py       # Pruebas unitarias de parsers y generador .conf
└── frontend/
    ├── package.json
    └── src/
        ├── App.jsx
        ├── api/client.js
        └── components/           # Dashboard, Adapters, Scanner, Multiplexes, Playlist, Logs, Player
```

---

## Comandos Útiles de Operación

```bash
# Ver estado del servicio OpenHeadend
sudo systemctl status openheadend

# Ver logs del panel
sudo journalctl -u openheadend -f

# Ejecutar pruebas unitarias del backend
python3 backend/tests/test_parsers.py -v
```

---

## Licencia

Distribuido bajo licencia **MIT**. Libre para usar, modificar y desplegar en cabeceras IPTV personales o profesionales.
