import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import FRONTEND_DIR, app

client = TestClient(app)

JS_DIR = FRONTEND_DIR / "js"


def codigo(fichero: Path) -> str:
    """Contenido del fichero sin las líneas de comentario (//): pueden citar rutas de ejemplo."""
    lineas = fichero.read_text(encoding="utf-8").splitlines()
    return "\n".join(l for l in lineas if not l.lstrip().startswith("//"))


def test_la_raiz_sirve_la_interfaz():
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "NEMOTEL" in r.text


def test_los_ficheros_estaticos_se_sirven_con_su_tipo():
    for ruta, tipo in [
        ("/js/main.js", "javascript"),
        ("/css/tokens.css", "css"),
        ("/assets/nemotel-lockup-dark.svg", "svg"),
    ]:
        r = client.get(ruta)
        assert r.status_code == 200, ruta
        assert tipo in r.headers["content-type"], ruta


def test_la_api_y_la_documentacion_siguen_funcionando_con_la_interfaz_montada():
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/salud/meta").status_code == 200


def test_una_ruta_de_api_inexistente_responde_404_en_json():
    r = client.get("/api/logs/prueba")
    assert r.status_code == 404
    assert r.json() == {"detail": "Ruta de API no encontrada"}


def test_un_fichero_que_no_existe_responde_404():
    assert client.get("/no-existe.js").status_code == 404


# --- Comprobaciones estáticas del código de la interfaz (no hay compilador que las haga) ---

IMPORT = re.compile(r"""(?:from\s+|import\()\s*["'](\.{1,2}/[^"']+)["']""")


def test_todos_los_import_de_la_interfaz_apuntan_a_un_fichero_que_existe():
    ficheros = list(JS_DIR.rglob("*.js"))
    assert len(ficheros) > 20
    rotos = []
    for fichero in ficheros:
        for destino in IMPORT.findall(codigo(fichero)):
            if not (fichero.parent / destino).resolve().is_file():
                rotos.append(f"{fichero.relative_to(JS_DIR)} → {destino}")
    assert rotos == []


def test_cada_modulo_del_registro_tiene_su_index():
    registro = (JS_DIR / "modules" / "registry.js").read_text(encoding="utf-8")
    ids = re.findall(r'id:\s*"([^"]+)"', registro)
    assert ids == ["resumen", "salud", "mapa", "seguridad-ue", "logs", "asistente"]
    for id_ in ids:
        assert (JS_DIR / "modules" / id_ / "index.js").is_file(), id_


def test_las_hojas_de_estilo_que_cargan_los_modulos_existen():
    declaradas = set()
    for fichero in (JS_DIR / "modules").rglob("*.js"):
        declaradas |= set(re.findall(r'["\'](css/[^"\']+\.css)["\']', codigo(fichero)))
    assert "css/salud.css" in declaradas
    for ruta in declaradas:
        assert (FRONTEND_DIR / ruta).is_file(), ruta


def test_index_no_enlaza_los_estilos_de_ningun_modulo():
    # Los estilos de cada módulo los carga main.js: así nadie edita index.html para añadir los suyos
    index = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    assert 'href="css/salud.css"' not in index


def test_la_plantilla_del_frontend_no_esta_en_el_registro():
    registro = (JS_DIR / "modules" / "registry.js").read_text(encoding="utf-8")
    assert "_plantilla" not in registro.split("export const MODULES")[1]
    assert (JS_DIR / "modules" / "_plantilla" / "index.js").is_file()


HTML_PELIGROSO = re.compile(r"\.(?:inner|outer)HTML\b|insertAdjacentHTML|document\.write")


def test_la_interfaz_no_inserta_html_con_datos():
    # Todo texto entra con textContent o nodos de texto. Solo icons.js asigna
    # innerHTML, y con las constantes SVG que lleva dentro.
    permitidos = {Path("core/icons.js")}
    usan = {
        f.relative_to(JS_DIR)
        for f in JS_DIR.rglob("*.js")
        if HTML_PELIGROSO.search(f.read_text(encoding="utf-8"))
    }
    assert usan <= permitidos, usan - permitidos


# --- Fase 5: snapshot, ventanas y sincronización ---

def test_salud_pide_un_unico_snapshot_con_la_ventana_elegida():
    index = codigo(JS_DIR / "modules" / "salud" / "index.js")
    assert "saludApi.snapshot(" in index and "store.get().window" in index
    assert "saludApi.overview()" not in index  # ya no se piden los bloques por separado


def test_la_api_del_frontend_tiene_snapshot_y_sync_por_post():
    api = codigo(JS_DIR / "core" / "api.js")
    assert "/api/salud/snapshot?ventana=" in api
    assert 'postJSON("/api/salud/sync")' in api and 'method: "POST"' in api


def test_las_ventanas_de_la_cabecera_estan_activas_y_coinciden_con_el_backend():
    header = codigo(JS_DIR / "shell" / "header.js")
    ids = set(re.findall(r'\{ id: "([^"]+)", label', header))
    assert ids == {"live", "15m", "1h", "24h"}
    assert "disabled" not in header.split("windowButtons")[1].split("root.append")[0]


def test_la_tabla_de_ues_no_pinta_cero_cuando_no_hay_medida():
    ues = codigo(JS_DIR / "modules" / "salud" / "ues.js")
    assert 'typeof value === "number"' in ues
    assert "num1(ue.snr_db)" in ues and "conUnidad(ue.bler_pct" in ues


def test_las_tasas_pequenas_se_muestran_en_kbps():
    formato = codigo(JS_DIR / "core" / "format.js")
    ues = codigo(JS_DIR / "modules" / "salud" / "ues.js")
    assert "export function fmtRate" in formato and '"kb/s"' in formato
    assert 'indicator.unit === "Mb/s"' in formato  # la tarjeta UEs usa el mismo formato
    assert '"Mb/s")' not in ues  # la tabla y las gráficas usan fmtRate, no «0,0 Mb/s»


def test_la_interfaz_se_revalida_siempre_para_no_mostrar_codigo_antiguo():
    for ruta in ("/", "/js/main.js", "/css/tokens.css"):
        r = client.get(ruta)
        assert r.headers.get("cache-control") == "no-cache", ruta
        assert r.headers.get("etag")
    etag = client.get("/js/main.js").headers["etag"]
    assert client.get("/js/main.js", headers={"If-None-Match": etag}).status_code == 304


def test_la_grafica_de_trafico_se_dibuja_desde_cero():
    spark = codigo(JS_DIR / "modules" / "salud" / "sparkline.js")
    cards = codigo(JS_DIR / "modules" / "salud" / "cards.js")
    assert "zeroBased" in spark and "min = 0" in spark
    assert 'series.unit === "Mb/s"' in cards and "zeroBased: traffic" in cards



def test_el_atributo_hidden_oculta_aunque_la_clase_tenga_display():
    # El chip «Datos de ejemplo» (.chip, inline-flex) se veía con datos reales pese a llevar hidden
    base = (FRONTEND_DIR / "css" / "base.css").read_text(encoding="utf-8")
    assert re.search(r"\[hidden\]\s*\{\s*display:\s*none\s*!important;", base)


# --- Control del laboratorio desde Salud ---

def test_el_panel_de_control_usa_la_api_de_laboratorio_y_la_cabecera_de_seguridad():
    control = codigo(JS_DIR / "modules" / "salud" / "control.js")
    api = codigo(JS_DIR / "core" / "api.js")
    token = codigo(JS_DIR / "shared" / "token.js")
    assert 'const API = "/api/laboratorio"' in control and "postAccion(" in control
    # sin la cabecera X-Nemotel y el token de acciones el backend rechaza las acciones
    assert "headers: cabecerasAccion()" in api
    assert '"X-Nemotel": "1"' in token and '"X-Nemotel-Token": t' in token


def test_las_acciones_de_la_interfaz_son_exactamente_las_de_la_api():
    from app.modules.laboratorio.schemas import Accion

    control = codigo(JS_DIR / "modules" / "salud" / "control.js")
    de_la_interfaz = set(re.findall(r'id: "((?:iniciar|parar|reiniciar)_[a-z]+)"', control))
    assert de_la_interfaz == {a.value for a in Accion}


def test_el_dialogo_de_confirmacion_es_accesible_y_el_foco_empieza_en_cancelar():
    control = codigo(JS_DIR / "modules" / "salud" / "control.js")
    assert '"aria-labelledby": "ctl-dialogo-titulo"' in control and '"aria-describedby": "ctl-dialogo-texto"' in control
    assert "showModal()" in control and "dCancelar.focus()" in control
    assert 'role: "status", "aria-live": "polite"' in control  # el progreso se anuncia a los lectores de pantalla


def test_cada_boton_deshabilitado_dice_por_que():
    control = codigo(JS_DIR / "modules" / "salud" / "control.js")
    assert "aria-disabled" in control and "motivos" in control and "boton.title" in control


def test_con_varios_ues_el_panel_pide_cada_accion_con_su_ue_y_no_toca_a_los_demas():
    control = codigo(JS_DIR / "modules" / "salud" / "control.js")
    assert "export function piezaUe(" in control and "PIEZA_TODOS_LOS_UES" in control
    assert "?ue=${encodeURIComponent(accion.ue)}" in control  # la acción de un UE lleva su identificador
    assert "const varios = ues.length > 1" in control  # con uno solo no hace falta indicar cuál
    assert "firmaUes" in control  # las filas de los UEs se rehacen solo si cambia la lista (no cada segundo)


def test_las_filas_de_los_ues_no_se_pisan_con_las_fijas():
    control = codigo(JS_DIR / "modules" / "salud" / "control.js")
    assert '`${pieza.id}/${accion.id}`' in control  # clave única por pieza y acción: ue1 y ue2 tienen un «iniciar_ue» cada uno
