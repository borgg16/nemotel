# Módulo Mapa (T23, T35)

Plano del laboratorio con el gNB en un punto fijo y el UE moviéndose por una ruta simulada. Es
**solo visual**: no cambia la potencia ni nada de la radio real (el UE y el gNB siguen unidos por
ZMQ). Funciona igual con datos de ejemplo y con el laboratorio, y sin internet (el plano es un SVG
dibujado en la propia página, sin mapas externos).

| Fichero | Para qué |
|---|---|
| `escenario.yaml` | El plano (salas, muebles, puertas), la posición del gNB y la ruta del UE, en metros |
| `escenario.py` | Lee y valida el escenario y calcula dónde está el UE en cada instante |
| `schemas.py` | El contrato de la API |
| `router.py` | `GET /api/mapa/escenario` y `GET /api/mapa/posicion?t=` |

## Cambiar la posición del gNB y la ruta de la demo (T35)

Se edita `escenario.yaml` (coordenadas en metros, origen arriba a la izquierda). Para no tocar el
repositorio, se copia a otro sitio y se indica en `nemotel.env`:

```bash
cp backend/app/modules/mapa/escenario.yaml ~/ARM/mapa.yaml
echo 'NEMOTEL_MAPA=~/ARM/mapa.yaml' >> nemotel.env
```

Si el fichero tiene un error (un punto fuera del plano, una velocidad de 0, un YAML mal escrito), la
pestaña dice cuál.

## Cómo se mueve el UE

La posición depende solo del reloj: el UE recorre la ruta en bucle a velocidad constante desde el
instante cero de Unix. Así todas las pantallas lo ven en el mismo sitio sin que el backend guarde
nada, y la pantalla lo anima a 60 fotogramas por segundo con la misma cuenta que
`GET /api/mapa/posicion` (que sirve para comprobarlo o para otros módulos). «Pausar» y la velocidad
(×1, ×2, ×4) solo cambian la vista de quien los pulsa.

La pantalla enseña la distancia en línea recta al gNB, el tramo de la ruta y el avance de la
vuelta, con anillos de 5, 10 y 15 m alrededor del gNB como referencia (no son la cobertura real).

## Pruebas

```bash
./.venv/bin/pytest tests/test_mapa.py
```
