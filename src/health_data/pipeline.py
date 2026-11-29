"""Pipeline principal y orquestador de Data Health MCD Unison.

Coordina la descarga, limpieza, validación y consolidación de datos de salud
y accesibilidad carretera en Sonora.

Cada corrida deja un manifiesto en data/processed/manifiesto.json (el último, que lee el tablero)
y una copia en data/processed/manifiestos/. El manifiesto dice con qué código se corrió (versión,
commit y cambios sin commit), qué entradas usó (huella de cada crudo y del caché de SAKBÉ), qué pasó
en cada paso, qué archivos quedaron en data/processed (huella, filas y con qué commit se generó
cada uno) y el resultado de la validación.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import logging
import platform
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from health_data import __version__
from health_data.calidad import (
    Contexto,
    ErrorDeCalidad,
    ReporteValidacion,
    validar_archivo,
)
from health_data.config import (
    ARCHIVO_MANIFIESTO,
    ARCHIVO_TABLA_FINAL,
    INTERIM_DATA_DIR,
    PROCESSED_DATA_DIR,
    PROJECT_ROOT,
    RAW_DATA_DIR,
    cargar_configuracion,
    ensure_directories,
)
from health_data.ingestion.descarga import descargar_dataset, fuentes_descargables
from health_data.processing import cartografia
from health_data.reporte_calidad import escribir as escribir_reporte
from health_data.trazabilidad import describir_archivo, estado_git, ruta_relativa

log = logging.getLogger("health_data.pipeline")

# Re-exportaciones compatibles con versiones anteriores
__all__ = [
    "PROJECT_ROOT",
    "RAW_DATA_DIR",
    "INTERIM_DATA_DIR",
    "PROCESSED_DATA_DIR",
    "ensure_directories",
    "run_pipeline",
]

# Procesamiento de cada fuente: (id_fuente, módulo). Cada módulo define ARCHIVO_CRUDO, SALIDAS y main().
PROCESAMIENTOS: tuple[tuple[str, str], ...] = (
    ("CONEVAL-ACC-001", "health_data.processing.coneval_acc_001"),
    ("INEGI-POP-001", "health_data.processing.inegi_pop_001"),
    ("SALUD-001", "health_data.processing.salud_001"),
    ("INEGI-GEO-001", "health_data.processing.inegi_geo_001"),
)
# Entradas del ruteo, que deja la tabla final. Si alguna no cumple su contrato, el ruteo no corre.
INSUMOS_RUTEO = ("inegi-pop-001_localidades.parquet", "salud-001_establecimientos.parquet")
FUENTES_DEL_RUTEO = ("INEGI-POP-001", "SALUD-001", "CONEVAL-ACC-001")
# Pasos cuya falla no invalida los datos (la cartografía solo la usan los mapas del tablero)
PASOS_NO_CRITICOS = ("cartografia",)

ESTADO_EJECUTADO = "ejecutado"
ESTADO_REUTILIZADO = "reutilizado"
ESTADO_OMITIDO = "omitido"
ESTADO_FALLIDO = "fallido"

RESULTADO_OK = "ok"
RESULTADO_ADVERTENCIAS = "con_advertencias"
RESULTADO_ERROR = "error"


@dataclass
class Paso:
    """Qué pasó en un paso del pipeline y la calidad de lo que dejó."""

    nombre: str
    estado: str
    segundos: float = 0.0
    detalle: str = ""
    reportes: list[ReporteValidacion] = field(default_factory=list, repr=False)

    @property
    def valido(self) -> bool:
        """Terminó (o se reutilizó) y lo que dejó cumple su contrato."""
        return self.estado in (ESTADO_EJECUTADO, ESTADO_REUTILIZADO) and all(r.paso for r in self.reportes)

    def como_dict(self) -> dict[str, Any]:
        return {
            "nombre": self.nombre,
            "estado": self.estado,
            "segundos": self.segundos,
            "detalle": self.detalle,
            "tablas": [r.nombre_dataset for r in self.reportes],
        }


def _ejecutar(nombre: str, funcion: Callable[[], Any]) -> Paso:
    """Corre un paso y registra su duración; una excepción lo marca como fallido."""
    inicio = time.monotonic()
    try:
        codigo = funcion()
    except ErrorDeCalidad as exc:
        log.error("[%s] %s", nombre, exc)
        detalle = f"{exc.reporte.nombre_dataset} no cumple su contrato; no se guardó y queda la versión anterior."
        return Paso(nombre, ESTADO_FALLIDO, round(time.monotonic() - inicio, 2), detalle, [exc.reporte])
    except Exception as exc:
        log.warning("[%s] Falló: %s", nombre, exc)
        return Paso(nombre, ESTADO_FALLIDO, round(time.monotonic() - inicio, 2), f"{type(exc).__name__}: {exc}")
    segundos = round(time.monotonic() - inicio, 2)
    if isinstance(codigo, int) and codigo != 0:
        return Paso(nombre, ESTADO_FALLIDO, segundos, f"Terminó con código {codigo}.")
    return Paso(nombre, ESTADO_EJECUTADO, segundos)


def _contexto() -> Contexto:
    """Dónde buscan las reglas entre tablas (las rutas de este módulo, que las pruebas cambian)."""
    cfg = cargar_configuracion()
    return Contexto(
        procesados=PROCESSED_DATA_DIR,
        crudos=RAW_DATA_DIR,
        excluidas=frozenset(cfg.localidades_excluidas),
        umbrales=cfg.umbrales,
    )


def _validar_salidas(paso: Paso, salidas: tuple[Path, ...], contexto: Contexto) -> Paso:
    """Agrega al paso el reporte de cada salida y lo resume en su detalle."""
    paso.reportes = [validar_archivo(salida, contexto) for salida in salidas]
    errores = sum(len(r.errores) for r in paso.reportes)
    if errores:
        paso.detalle = " ".join(filter(None, [paso.detalle, f"No cumple su contrato: {errores} errores."]))
    return paso


def paso_cartografia(*, forzar: bool = False) -> None:
    """Descarga y asegura la cartografía vectorial de Sonora."""
    log.info("=== Paso: Cartografía de Sonora ===")
    capas = cartografia.asegurar_cartografia(forzar=forzar)
    for nombre, ruta in capas.items():
        if ruta:
            log.info("  Capa lista: %s (%s)", nombre, ruta.name)
        else:
            log.warning("  No se pudo obtener la capa: %s", nombre)


def paso_descargas(*, forzar: bool = False) -> dict[str, dict[str, Any]]:
    """Descarga las fuentes aprobadas en catalog/datasets.csv; devuelve un resumen por fuente."""
    log.info("=== Paso: Descarga de fuentes ===")
    resultados: dict[str, dict[str, Any]] = {}

    for dataset_id, fuente in fuentes_descargables().items():
        entrada: dict[str, Any] = {"id_fuente": dataset_id, "edicion": fuente.version}
        try:
            res = descargar_dataset(
                dataset_id=dataset_id,
                url=fuente.url,
                nombre_archivo=fuente.nombre_archivo,
                forzar=forzar,
            )
            entrada |= {
                "ruta": ruta_relativa(res.ruta, PROJECT_ROOT),
                "huella": res.checksum,
                "bytes": res.bytes_descargados,
                "estado": ESTADO_REUTILIZADO if res.reutilizado else "descargado",
                "registrada": res.registrada,
            }
        except Exception as exc:
            log.warning("[%s] No se pudo descargar: %s", dataset_id, exc)
            entrada |= {"estado": ESTADO_FALLIDO, "error": str(exc)}
        resultados[dataset_id] = entrada

    return resultados


def paso_procesamiento(
    dataset_id: str, nombre_modulo: str, *, forzar: bool = False, contexto: Contexto | None = None
) -> Paso:
    """Procesa una fuente si su crudo existe y falta alguna salida (o con ``forzar``), y valida sus salidas.

    Las salidas reutilizadas también se validan: pueden venir de otro código o de otra rama.
    """
    modulo = importlib.import_module(nombre_modulo)
    contexto = contexto or _contexto()
    nombre = f"procesar {dataset_id}"
    existen = all(salida.exists() for salida in modulo.SALIDAS)
    if not modulo.ARCHIVO_CRUDO.exists():
        if not existen:
            return Paso(nombre, ESTADO_OMITIDO, detalle=f"Falta el crudo {ruta_relativa(modulo.ARCHIVO_CRUDO)}.")
        paso = Paso(nombre, ESTADO_REUTILIZADO, detalle="Falta el crudo; se usan las salidas que ya existían.")
        return _validar_salidas(paso, modulo.SALIDAS, contexto)
    if not forzar and existen:
        paso = Paso(nombre, ESTADO_REUTILIZADO, detalle="Sus salidas ya existían; `make reprocesar` las regenera.")
        return _validar_salidas(paso, modulo.SALIDAS, contexto)
    log.info("=== Paso: Procesamiento de %s ===", dataset_id)
    paso = _ejecutar(nombre, modulo.main)
    if paso.estado == ESTADO_EJECUTADO:
        _validar_salidas(paso, modulo.SALIDAS, contexto)
    return paso


def paso_rutas_entrenamiento(contexto: Contexto | None = None) -> Paso:
    """Reconstruye la tabla de entrenamiento del modelo desde el caché de SAKBÉ y la valida.

    Corre siempre después del ruteo, igual que él: el caché puede haber crecido con ``make rutas``.
    """
    from health_data.processing import rutas_entrenamiento

    nombre = "rutas de entrenamiento"
    if not (INTERIM_DATA_DIR / "sakbe_cache.sqlite").exists():
        return Paso(nombre, ESTADO_OMITIDO, detalle="Falta el caché de SAKBÉ.")
    log.info("=== Paso: Rutas de entrenamiento del modelo ===")
    paso = _ejecutar(nombre, rutas_entrenamiento.main)
    if paso.estado == ESTADO_EJECUTADO:
        _validar_salidas(paso, rutas_entrenamiento.SALIDAS, contexto or _contexto())
    return paso


def paso_monitoreo() -> tuple[Paso, dict[str, Any] | None]:
    """Monitorea el modelo exportado contra su referencia: deriva de los datos y desempeño con rutas nuevas."""
    from health_data.config import DIR_MODELO_TIEMPO
    from health_data.modelo import monitoreo

    nombre = "monitoreo del modelo"
    if not (DIR_MODELO_TIEMPO / monitoreo.ARCHIVO_REFERENCIA).exists():
        return Paso(nombre, ESTADO_OMITIDO, detalle="Falta el modelo exportado con su referencia; `make entrenar` la genera."), None
    log.info("=== Paso: Monitoreo del modelo ===")
    paso = _ejecutar(nombre, monitoreo.main)
    if paso.estado != ESTADO_EJECUTADO:
        return paso, None
    resultado = json.loads((monitoreo.DIR_MONITOREO / "ultimo.json").read_text(encoding="utf-8"))
    paso.detalle = f"Estado: {resultado['estado']}."
    return paso, resultado


def paso_simulacion(contexto: Contexto | None = None) -> Paso:
    """Ranking de ubicaciones de la simulación, con el modelo exportado y la tabla final ya validada."""
    from health_data import simulacion
    from health_data.config import DIR_MODELO_TIEMPO

    nombre = "ranking de ubicaciones"
    if not (DIR_MODELO_TIEMPO / "metadatos.json").exists():
        return Paso(nombre, ESTADO_OMITIDO, detalle="Falta el modelo exportado; `make entrenar` lo genera.")
    log.info("=== Paso: Ranking de ubicaciones de la simulación ===")
    paso = _ejecutar(nombre, simulacion.main)
    if paso.estado == ESTADO_EJECUTADO:
        _validar_salidas(paso, simulacion.SALIDAS, contexto or _contexto())
    return paso


def paso_ruteo() -> Paso:
    """Recalcula la tabla final usando solo rutas SAKBÉ en caché (no gasta cuota).

    Se ejecuta siempre para incorporar las rutas obtenidas con ``make rutas``. La tabla solo
    se guarda si cumple su contrato.
    """
    log.info("=== Paso: Ruteo a establecimientos de salud ===")

    def correr() -> int:
        from health_data.processing.ruteo import main as proc_ruteo

        print("Ejecutando cálculo de ruteo de salud...")
        return proc_ruteo()

    return _ejecutar("ruteo", correr)


# --------------------------------------------------------------------------
# Manifiesto
# --------------------------------------------------------------------------


def _paquetes() -> dict[str, str]:
    """Versión instalada de cada dependencia de requirements.txt."""
    requisitos = PROJECT_ROOT / "requirements.txt"
    if not requisitos.exists():
        return {}
    versiones = {}
    for linea in requisitos.read_text(encoding="utf-8").splitlines():
        nombre = re.split(r"[=<>!~\[;\s]", linea.strip(), maxsplit=1)[0]
        if nombre and not nombre.startswith("#"):
            try:
                versiones[nombre] = importlib.metadata.version(nombre)
            except importlib.metadata.PackageNotFoundError:
                versiones[nombre] = None
    return versiones


def _cache_sakbe() -> dict[str, Any] | None:
    """Resumen del caché de SAKBÉ y el respaldo registrado que le corresponde, si hay."""
    from health_data.ingestion.respaldo_sakbe import leer_respaldos
    from health_data.ingestion.sakbe import resumen_cache

    ruta = INTERIM_DATA_DIR / "sakbe_cache.sqlite"
    resumen = resumen_cache(ruta)
    if resumen is None:
        return None
    respaldo = next(
        (r["archivo"] for r in leer_respaldos() if r["huella_contenido"] == resumen["huella_contenido"]), None
    )
    return {"ruta": ruta_relativa(ruta, PROJECT_ROOT), **resumen, "respaldo": respaldo}


def _salidas(commit: str | None) -> list[dict[str, Any]]:
    """Archivos de data/processed (sin manifiestos ni reportes), con el commit que generó cada uno."""
    propios = tuple(ARCHIVO_MANIFIESTO.parent / c for c in ("manifiestos", "reportes", "monitoreo"))
    archivos = sorted(
        p for p in PROCESSED_DATA_DIR.rglob("*")
        if p.is_file()
        and p.name != ".gitkeep"
        and p != ARCHIVO_MANIFIESTO
        and not any(carpeta in p.parents for carpeta in propios)
    )
    salidas = []
    for archivo in archivos:
        descripcion = describir_archivo(archivo, PROJECT_ROOT)
        if "sello" in descripcion:
            sello = descripcion["sello"]
            descripcion["al_dia"] = None if commit is None or sello is None else sello["commit"] == commit
        salidas.append(descripcion)
    return salidas


def _cifras(reportes: list[ReporteValidacion]) -> dict[str, Any] | None:
    """Cifras clave de la tabla final, si cumple su contrato (para comparar corridas y versiones)."""
    final = next((r for r in reportes if r.nombre_dataset == ARCHIVO_TABLA_FINAL.name), None)
    if final is None or not final.paso or not ARCHIVO_TABLA_FINAL.exists():
        return None
    from health_data.analisis import resumen_estatal

    resumen = resumen_estatal(pd.read_parquet(ARCHIVO_TABLA_FINAL))
    return {
        "localidades": resumen["localidades"],
        "poblacion": resumen["poblacion"],
        "localidades_con_acceso_comprometido": resumen["localidades_comprometidas"],
        "poblacion_con_acceso_comprometido": resumen["poblacion_comprometida"],
        "pct_poblacion_con_acceso_comprometido": round(resumen["pct_poblacion_comprometida"], 2),
        "pct_localidades_con_ruta_sakbe": round(resumen["pct_localidades_sakbe"], 2),
    }


def _advertencias(manifiesto: dict[str, Any]) -> list[str]:
    """Lo que conviene revisar de una corrida, en frases cortas."""
    avisos = []
    corrida = manifiesto["corrida"]
    if corrida["commit"] is None:
        avisos.append(f"No se registró el commit ({corrida.get('motivo_sin_commit')}).")
    elif corrida["cambios_sin_commit"]:
        avisos.append(
            f"Se corrió con {len(corrida['cambios_sin_commit'])} archivos con cambios sin commit: "
            "el resultado no se puede reproducir solo con el commit."
        )
    for paso in manifiesto["pasos"]:
        if paso["estado"] == ESTADO_FALLIDO:
            avisos.append(f"Falló el paso «{paso['nombre']}»: {paso['detalle']}")
    for entrada in manifiesto["entradas"]["crudos"]:
        if entrada["estado"] == ESTADO_FALLIDO:
            avisos.append(f"No se pudo obtener el crudo de {entrada['id_fuente']}: {entrada.get('error')}")
    cache = manifiesto["entradas"]["cache_sakbe"]
    if cache is not None and cache["respaldo"] is None:
        avisos.append("El caché de SAKBÉ no tiene un respaldo registrado igual; corra `make respaldo-sakbe`.")
    for salida in manifiesto["salidas"]:
        if "error" in salida:
            avisos.append(f"{salida['ruta']}: {salida['error']}")
        if "sello" not in salida:
            continue
        if salida["sello"] is None:
            avisos.append(f"{salida['ruta']} se generó antes de existir el sello; `make reprocesar` lo regenera.")
        elif salida["al_dia"] is False:
            avisos.append(
                f"{salida['ruta']} se generó con el commit {salida['sello']['commit'][:7]}, no con el actual; "
                "si su código cambió, `make reprocesar` lo regenera."
            )
    monitoreo = manifiesto.get("monitoreo")
    if monitoreo is not None:
        for aviso in monitoreo["avisos"]:
            avisos.append(f"Modelo de tiempo de traslado: {aviso} {monitoreo['recomendacion']}")
    for tabla in manifiesto["calidad"]["tablas"]:
        for falla in tabla["errores"]:
            avisos.append(f"ERROR en {tabla['tabla']} · {falla['nombre']}: {falla['detalle']}")
        for falla in tabla["advertencias"]:
            avisos.append(f"{tabla['tabla']} · {falla['nombre']}: {falla['detalle']}")
    return avisos


def _resultado(
    pasos: list[Paso], descargas: dict[str, dict[str, Any]], reportes: list[ReporteValidacion], monitoreo: dict[str, Any] | None = None
) -> str:
    """error si falló algo que invalida los datos; con_advertencias si hay advertencias de calidad o el monitor avisa."""
    if any(not r.paso for r in reportes):
        return RESULTADO_ERROR
    if any(p.estado == ESTADO_FALLIDO and p.nombre not in PASOS_NO_CRITICOS for p in pasos):
        return RESULTADO_ERROR
    if any(e["estado"] == ESTADO_FALLIDO for e in descargas.values()):
        return RESULTADO_ERROR
    if monitoreo is not None and monitoreo["estado"] in ("aviso", "reentrenar"):
        return RESULTADO_ADVERTENCIAS
    return RESULTADO_ADVERTENCIAS if any(r.advertencias for r in reportes) else RESULTADO_OK


def construir_manifiesto(
    *,
    inicio: datetime,
    segundos: float,
    argumentos: dict[str, Any],
    git: dict[str, Any],
    descargas: dict[str, dict[str, Any]],
    pasos: list[Paso],
    monitoreo: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Arma el manifiesto de una corrida del pipeline."""
    reportes = [r for p in pasos for r in p.reportes]
    manifiesto: dict[str, Any] = {
        "proyecto": "Data Health MCD Unison",
        "id_corrida": f"{inicio:%Y%m%dT%H%M%S}",
        "resultado": _resultado(pasos, descargas, reportes, monitoreo),
        "corrida": {
            "inicio": inicio.isoformat(timespec="seconds"),
            "duracion_segundos": round(segundos, 2),
            "version": __version__,
            "commit": git.get("commit"),
            "rama": git.get("rama"),
            "cambios_sin_commit": git.get("cambios_sin_commit", []),
            "argumentos": argumentos,
            "entorno": {
                "python": platform.python_version(),
                "plataforma": platform.platform(),
                "paquetes": _paquetes(),
            },
        },
        "entradas": {
            "crudos": list(descargas.values()),
            "cache_sakbe": _cache_sakbe(),
        },
        "pasos": [p.como_dict() for p in pasos],
        "salidas": _salidas(git.get("commit")),
        "calidad": {
            "paso": all(r.paso for r in reportes),
            "errores": sum(len(r.errores) for r in reportes),
            "advertencias": sum(len(r.advertencias) for r in reportes),
            "comprobaciones": sum(len(r.comprobaciones) for r in reportes),
            "tablas": [r.como_dict() for r in reportes],
        },
        "cifras": _cifras(reportes),
        "monitoreo": monitoreo,
    }
    if git.get("commit") is None:
        manifiesto["corrida"]["motivo_sin_commit"] = git.get("motivo")
    manifiesto["advertencias"] = _advertencias(manifiesto)
    return manifiesto


def guardar_manifiesto(manifiesto: dict[str, Any]) -> Path:
    """Guarda el manifiesto como el último (manifiesto.json) y en el historial de corridas."""
    historial = ARCHIVO_MANIFIESTO.parent / "manifiestos" / f"{manifiesto['id_corrida']}.json"
    historial.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(manifiesto, ensure_ascii=False, indent=2, default=str)
    for destino in (ARCHIVO_MANIFIESTO, historial):
        destino.write_text(texto + "\n", encoding="utf-8")
    log.info("Manifiesto guardado en %s y %s", ARCHIVO_MANIFIESTO.name, ruta_relativa(historial, PROJECT_ROOT))
    return historial


def run_pipeline(
    *, forzar: bool = False, solo_descarga: bool = False, reprocesar: bool = False
) -> dict[str, Any] | None:
    """Ejecuta las etapas del pipeline y devuelve el manifiesto de la corrida.

    ``reprocesar`` regenera las salidas de cada fuente con los crudos que ya están; ``forzar``
    además vuelve a descargar los crudos (y puede traer una edición nueva de la fuente).
    """
    inicio = datetime.now().astimezone()
    reloj = time.monotonic()
    ensure_directories()
    git = estado_git(PROJECT_ROOT)

    print("Data Health MCD Unison")
    print(f"Versión {__version__} · commit {(git['commit'] or 'sin registrar')[:7]}")
    print(f"Directorio raíz: {PROJECT_ROOT}")

    pasos: list[Paso] = [_ejecutar("cartografia", lambda: paso_cartografia(forzar=forzar))]

    descargas = paso_descargas(forzar=forzar)
    if solo_descarga:
        print("Etapa de descarga terminada.")
        return None

    contexto = _contexto()
    por_fuente: dict[str, Paso] = {}
    for dataset_id, nombre_modulo in PROCESAMIENTOS:
        if descargas.get(dataset_id, {}).get("estado") == ESTADO_FALLIDO:
            # Un crudo que no se pudo verificar (por ejemplo, cambió después de descargarse) no se procesa
            paso = Paso(f"procesar {dataset_id}", ESTADO_OMITIDO, detalle="Su descarga falló; no se procesa.")
        else:
            paso = paso_procesamiento(dataset_id, nombre_modulo, forzar=forzar or reprocesar, contexto=contexto)
        log.info("[%s] %s. %s", paso.nombre, paso.estado, paso.detalle)
        por_fuente[dataset_id] = paso
        pasos.append(paso)

    bloqueos = [i for i in FUENTES_DEL_RUTEO if i in por_fuente and not por_fuente[i].valido]
    if bloqueos:
        pasos.append(
            Paso("ruteo", ESTADO_OMITIDO, detalle=f"Depende de {', '.join(bloqueos)}, que falló o no cumple su contrato.")
        )
    elif all((PROCESSED_DATA_DIR / nombre).exists() for nombre in INSUMOS_RUTEO):
        ruteo = paso_ruteo()
        if ruteo.estado == ESTADO_EJECUTADO:
            _validar_salidas(ruteo, (ARCHIVO_TABLA_FINAL,), contexto)
        pasos.append(ruteo)
    else:
        ruteo = Paso("ruteo", ESTADO_OMITIDO, detalle="Faltan ITER o CLUES procesados.")
        if ARCHIVO_TABLA_FINAL.exists():
            ruteo.detalle += " Se valida la tabla final que ya existía."
            _validar_salidas(ruteo, (ARCHIVO_TABLA_FINAL,), contexto)
        pasos.append(ruteo)

    # La tabla de entrenamiento sale de los mismos insumos que el ruteo: solo corre si el ruteo corrió bien
    if pasos[-1].nombre == "ruteo" and pasos[-1].estado == ESTADO_EJECUTADO and pasos[-1].valido:
        pasos.append(paso_rutas_entrenamiento(contexto))
    else:
        pasos.append(Paso("rutas de entrenamiento", ESTADO_OMITIDO, detalle="El ruteo no corrió o su tabla no cumple su contrato."))

    # El monitoreo compara las rutas actuales contra la referencia del modelo: solo si esas rutas están bien
    monitoreo = None
    if pasos[-1].estado == ESTADO_EJECUTADO and pasos[-1].valido:
        paso, monitoreo = paso_monitoreo()
        pasos.append(paso)
    else:
        pasos.append(Paso("monitoreo del modelo", ESTADO_OMITIDO, detalle="Las rutas de entrenamiento no se generaron o no cumplen su contrato."))

    # El ranking usa la tabla final: solo si el ruteo la dejó y cumple su contrato
    ruteo = next(p for p in pasos if p.nombre == "ruteo")
    if ruteo.estado == ESTADO_EJECUTADO and ruteo.valido:
        pasos.append(paso_simulacion(contexto))
    else:
        pasos.append(Paso("ranking de ubicaciones", ESTADO_OMITIDO, detalle="El ruteo no corrió o su tabla no cumple su contrato."))

    segundos = time.monotonic() - reloj
    manifiesto = construir_manifiesto(
        inicio=inicio,
        segundos=segundos,
        argumentos={"forzar": forzar, "reprocesar": reprocesar},
        git=git,
        descargas=descargas,
        pasos=pasos,
        monitoreo=monitoreo,
    )
    guardar_manifiesto(manifiesto)
    reporte = escribir_reporte(
        manifiesto,
        ARCHIVO_MANIFIESTO.parent / "reportes",
        ARCHIVO_MANIFIESTO.parent / "manifiestos",
        PROJECT_ROOT / "reports" / "manifiestos",
    )

    calidad = manifiesto["calidad"]
    print(
        f"Calidad: {len(calidad['tablas'])} tablas, {calidad['comprobaciones']} comprobaciones, "
        f"{calidad['errores']} errores y {calidad['advertencias']} advertencias."
    )
    etiqueta = {RESULTADO_OK: "OK", RESULTADO_ADVERTENCIAS: "OK, con advertencias", RESULTADO_ERROR: "ERROR"}
    print(f"Pipeline ejecutado en {segundos:.2f} s. Resultado: {etiqueta[manifiesto['resultado']]}.")
    print(f"Reporte de calidad: {ruta_relativa(reporte, PROJECT_ROOT)}")
    if manifiesto["advertencias"]:
        print("Para revisar:")
        for aviso in manifiesto["advertencias"]:
            print(f"  - {aviso}")
    return manifiesto


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada de CLI para el pipeline."""
    parser = argparse.ArgumentParser(
        prog="python -m health_data.pipeline",
        description="Pipeline de datos para accesibilidad en salud en Sonora.",
    )
    parser.add_argument(
        "--forzar",
        action="store_true",
        help="Vuelve a descargar los crudos y a procesarlo todo (puede traer una edición nueva de una fuente).",
    )
    parser.add_argument(
        "--reprocesar",
        action="store_true",
        help="Regenera las salidas de cada fuente con los crudos que ya están (no descarga nada).",
    )
    parser.add_argument(
        "--solo-cartografia",
        action="store_true",
        help="Solo descarga y verifica el GeoJSON de los 72 municipios de Sonora.",
    )
    parser.add_argument(
        "--solo-descarga",
        action="store_true",
        help="Descarga las fuentes y termina.",
    )
    parser.add_argument(
        "--verboso",
        action="store_true",
        help="Activa registro detallado en consola.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verboso else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.solo_cartografia:
        paso_cartografia(forzar=args.forzar)
        return 0

    manifiesto = run_pipeline(forzar=args.forzar, solo_descarga=args.solo_descarga, reprocesar=args.reprocesar)
    # Código 1 si algo invalida los datos: así `make data` falla y el CI lo detecta
    return 1 if manifiesto is not None and manifiesto["resultado"] == RESULTADO_ERROR else 0


if __name__ == "__main__":
    sys.exit(main())