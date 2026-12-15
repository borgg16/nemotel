# Instalar NEMOTEL: en nativo o en una máquina virtual

El portal y `lab.sh` funcionan igual en los dos casos: lo que cambia (usuario, carpetas,
ejecutables, nombres de contenedores) se pone en `nemotel.env`, no en el código. Lo que no se pone
se busca solo en los sitios habituales (`~/ARM`, la carpeta personal, `~/Downloads`, `~/Descargas` y
las carpetas de compilación).

Antes de empezar, el laboratorio de la guía debe funcionar a mano: OCUDU (gNB) compilado, srsUE
(srsRAN 4G con el parche de la lista de TAI), Open5GS en Docker desde la carpeta docker de OCUDU, y
`gnb_zmq.yaml` y `ue_zmq.conf`.

## 1. En nativo (Debian 12/13, Ubuntu 22.04/24.04)

```bash
sudo apt install -y git python3-venv iperf3
```

```bash
git clone https://github.com/borgg16/nemotel.git ~/nemotel
```

```bash
cd ~/nemotel/backend && python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
```

```bash
cd ~/nemotel && cp nemotel.env.example nemotel.env
```

Abre `nemotel.env` y descomenta solo lo que en tu equipo sea distinto (si usas las carpetas de la
guía, no hace falta tocar nada):

```bash
nano ~/nemotel/nemotel.env
```

Comprueba qué ha encontrado (en verde lo que está, en rojo lo que falta y dónde lo ha buscado):

```bash
~/nemotel/backend/app/modules/seguridad_ue/lab.sh config
```

Para lanzar `lab.sh` desde la carpeta del laboratorio, enlázalo (no lo copies: así sigue leyendo
el `nemotel.env` del repositorio y se actualiza con `git pull`):

```bash
ln -sf ~/nemotel/backend/app/modules/seguridad_ue/lab.sh ~/ARM/lab.sh
```

### Arrancar el portal

Con datos reales. Arrancar y parar el laboratorio (Salud) y el simulador de ataques (Seguridad UE) abren
una terminal que pide la contraseña de sudo, así que el portal no la necesita:

```bash
~/nemotel/scripts/arrancar.sh
```

Para permitir además las acciones sobre un UE (limitar, bloquear, liberar), pon antes
`NEMOTEL_SEGURIDAD_CONTROL=1` en `nemotel.env`:

```bash
sudo ~/nemotel/scripts/arrancar.sh
```

Con datos de ejemplo, sin laboratorio:

```bash
~/nemotel/scripts/arrancar.sh --mock
```

Después, en el navegador: `http://127.0.0.1:8000`.

`arrancar.sh` sin `sudo` necesita que tu usuario pueda usar Docker (para la pila de Prometheus):

```bash
sudo usermod -aG docker "$USER" && newgrp docker
```

## 2. En una máquina virtual

El plan usa una VM con 8 vCPU y 8 GB de RAM (con 4 vCPU el UE no sincroniza). Todo (laboratorio y
portal) corre **dentro** de la VM, con los mismos comandos del apartado 1. Lo único distinto suele ser
el usuario y las carpetas: compruébalo con `lab.sh config` y, si algo sale en rojo, ponlo en
`nemotel.env`, por ejemplo:

```bash
cat >> ~/nemotel/nemotel.env <<'EOF'
NEMOTEL_LAB_DIR=~/lab5g
NEMOTEL_OCUDU_DOCKER=~/ocudu/docker
NEMOTEL_GNB_BIN=~/ocudu/build/apps/gnb/gnb
NEMOTEL_SRSUE_BIN=~/srsRAN_4G/build/srsue/src/srsue
EOF
```

```bash
~/nemotel/backend/app/modules/seguridad_ue/lab.sh config
```

`NEMOTEL_USER` solo hace falta si el portal lo lanza un usuario distinto del dueño de las carpetas
del laboratorio (con `sudo` se usa el que lanzó `sudo`, nunca root).

### Ver el portal desde el equipo anfitrión

Por seguridad (riesgo R7), el portal solo escucha en `127.0.0.1` de la VM. Para abrirlo desde el
navegador del anfitrión se usa un túnel SSH. Dentro de la VM:

```bash
sudo apt install -y openssh-server
```

```bash
ip -4 -o addr show scope global | awk '{print $2, $4}'
```

En el anfitrión, con la IP de la VM (red «solo anfitrión» o «puente»):

```bash
ssh -N -L 8000:127.0.0.1:8000 -L 3300:127.0.0.1:3300 usuario@IP_DE_LA_VM
```

Si la VM de VirtualBox está en NAT, primero (con la VM apagada) redirige un puerto al SSH de la VM:

```bash
VBoxManage modifyvm "NOMBRE_DE_LA_VM" --natpf1 "ssh,tcp,127.0.0.1,2222,,22"
```

```bash
ssh -N -p 2222 -L 8000:127.0.0.1:8000 -L 3300:127.0.0.1:3300 usuario@127.0.0.1
```

Con el túnel abierto: `http://127.0.0.1:8000` (portal) y `http://127.0.0.1:3300` (Grafana) en el
anfitrión. Las acciones funcionan igual, porque para el portal la petición llega desde `127.0.0.1`.

### VM sin internet

El portal no necesita internet (el mapa es un plano local; sin conexión, las tipografías son las
del sistema). Solo `pip install` lo necesita. Descarga los paquetes en un equipo con conexión:

```bash
cd ~/nemotel/backend && ./.venv/bin/pip download -r requirements.txt -d wheels
```

Copia `backend/wheels/` a la VM (por ejemplo, `scp -r wheels usuario@IP_DE_LA_VM:~/nemotel/backend/`)
e instala desde ahí, con la misma versión de Python en los dos equipos:

```bash
cd ~/nemotel/backend && python3 -m venv .venv && ./.venv/bin/pip install --no-index --find-links wheels -r requirements.txt
```

## 3. Problemas frecuentes

| Mensaje | Qué hacer |
|---|---|
| `No encuentro «gnb»` o `«srsue»` | `sudo` usa su propio PATH. Pon la ruta completa en `NEMOTEL_GNB_BIN` o `NEMOTEL_SRSUE_BIN` (`which gnb srsue` te la dice). |
| `No encuentro gnb_zmq.yaml` / `ue_zmq.conf` | Pon la ruta en `NEMOTEL_GNB_CONFIG` / `NEMOTEL_UE_CONFIG`, o la carpeta en `NEMOTEL_LAB_DIR`. |
| `No encuentro docker-compose.yml de OCUDU` | Pon la carpeta `docker` de OCUDU en `NEMOTEL_OCUDU_DOCKER`. |
| `falta la red de métricas 172.19.1.1` | Levanta la monitorización: `lab.sh core`. |
| `El control del laboratorio necesita el backend con sudo` | Arranca con `sudo ~/nemotel/scripts/arrancar.sh`. |
| `NEMOTEL_SEGURIDAD_CONTROL=1` | Ponlo en `nemotel.env`; sin él no se puede limitar, bloquear ni liberar un UE. |

La pestaña Seguridad UE tiene el panel «Configuración del laboratorio» con lo mismo que
`lab.sh config`: cada ajuste, de dónde sale y, si falta, dónde se ha buscado.
