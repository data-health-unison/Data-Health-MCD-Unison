"""Reporte de calidad legible de cada corrida del pipeline, en Markdown.

Se arma a partir del manifiesto y lo compara contra la corrida anterior y contra la última versión
publicada. Está escrito para el equipo y para quien lo lea sin conocer el proyecto: dice qué se revisó,
qué falló, qué cambió y qué revisa cada regla.

- Cada corrida deja ``data/processed/reportes/<id_corrida>.md`` y ``data/processed/reportes/ultimo.md``.
- Al publicar una versión, su reporte se copia a ``reports/calidad/vX.Y.Z.md`` (ver CONTRIBUTING.md).
- ``make reporte`` lo regenera a partir del último manifiesto.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from health_data.calidad import contrato_de, explicar
from health_data.config import ARCHIVO_MANIFIESTO, PROJECT_ROOT

DIR_VERSIONES = PROJECT_ROOT / "reports" / "manifiestos"
SIMBOLO_RESULTADO = {"ok": "✅ OK", "con_advertencias": "⚠️ Con advertencias", "error": "❌ Error"}
CIFRAS = {
    "localidades": "Localidades analizadas",
    "poblacion": "Población analizada",
    "localidades_con_acceso_comprometido": "Localidades con acceso comprometido",
    "poblacion_con_acceso_comprometido": "Población con acceso comprometido",
    "pct_poblacion_con_acceso_comprometido": "% de la población con acceso comprometido",
    "pct_localidades_con_ruta_sakbe": "% de localidades con ruta SAKBÉ en ambos niveles",
}


# --------------------------------------------------------------------------
# Manifiestos para comparar
# --------------------------------------------------------------------------


def _leer(ruta: Path) -> dict[str, Any]:
    return json.loads(ruta.read_text(encoding="utf-8"))


def manifiesto_anterior(historial: Path, id_actual: str) -> dict[str, Any] | None:
    """La corrida inmediata anterior a ``id_actual`` en el historial, si hay."""
    anteriores = sorted(p for p in historial.glob("*.json") if p.stem < id_actual)
    return _leer(anteriores[-1]) if anteriores else None


def _clave_version(ruta: Path) -> tuple[int, ...]:
    return tuple(int(n) for n in ruta.stem.lstrip("v").split("."))


def manifiesto_de_version(directorio: Path | None = None) -> tuple[str, dict[str, Any]] | None:
    """La última versión publicada con manifiesto (reports/manifiestos/vX.Y.Z.json), si hay."""
    directorio = directorio or DIR_VERSIONES
    versiones = [p for p in directorio.glob("v*.json") if re.fullmatch(r"v\d+\.\d+\.\d+", p.stem)]
    if not versiones:
        return None
    ultima = max(versiones, key=_clave_version)
    return ultima.stem, _leer(ultima)


# --------------------------------------------------------------------------
# Comparación
# --------------------------------------------------------------------------


def _fallas(manifiesto: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    """(tabla, regla) → falla, de errores y advertencias."""
    fallas = {}
    for tabla in (manifiesto.get("calidad") or {}).get("tablas", []):
        for falla in tabla["errores"] + tabla["advertencias"]:
            fallas[(tabla["tabla"], falla["nombre"])] = falla
    return fallas


def _huella(salida: dict[str, Any]) -> str:
    """Huella de los datos si la hay (no cambia por los metadatos del sello); si no, la del archivo."""
    return salida.get("huella_datos") or salida["huella"]


def _datos(manifiesto: dict[str, Any]) -> list[dict[str, Any]]:
    """Salidas de datos del manifiesto, sin reportes ni manifiestos (los manifiestos viejos los incluían)."""
    return [s for s in manifiesto.get("salidas", []) if not re.search(r"/(reportes|manifiestos|monitoreo)/", s["ruta"])]


def comparar(actual: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """Qué cambió de ``base`` a ``actual``: fallas nuevas y resueltas, tablas distintas y cifras."""
    fallas_ahora, fallas_antes = _fallas(actual), _fallas(base)
    salidas_antes = {s["ruta"]: s for s in _datos(base)}
    tablas = []
    for salida in _datos(actual):
        antes = salidas_antes.get(salida["ruta"])
        if antes is None:
            tablas.append({"ruta": salida["ruta"], "cambio": "nueva", "filas_antes": None, "filas": salida.get("filas")})
        elif _huella(antes) != _huella(salida):
            tablas.append(
                {"ruta": salida["ruta"], "cambio": "contenido distinto", "filas_antes": antes.get("filas"), "filas": salida.get("filas")}
            )
    rutas_ahora = {s["ruta"] for s in _datos(actual)}
    tablas += [
        {"ruta": ruta, "cambio": "ya no está", "filas_antes": s.get("filas"), "filas": None}
        for ruta, s in salidas_antes.items()
        if ruta not in rutas_ahora
    ]
    cifras_ahora, cifras_antes = actual.get("cifras") or {}, base.get("cifras") or {}
    return {
        "nuevas": [(t, n, f) for (t, n), f in fallas_ahora.items() if (t, n) not in fallas_antes],
        "resueltas": [(t, n, f) for (t, n), f in fallas_antes.items() if (t, n) not in fallas_ahora],
        "tablas": tablas,
        "cifras": {c: (cifras_antes.get(c), cifras_ahora.get(c)) for c in CIFRAS if c in cifras_antes},
    }


# --------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------


def _numero(valor: Any) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, float):
        return f"{valor:,.2f}"
    if isinstance(valor, int):
        return f"{valor:,}"
    return str(valor)


def _diferencia(antes: Any, ahora: Any) -> str:
    if antes is None or ahora is None:
        return "—"
    if antes == ahora:
        return "sin cambio"
    delta = ahora - antes
    return f"{'+' if delta > 0 else ''}{_numero(delta)}"


def _cuantos(n: int, singular: str, plural: str) -> str:
    return f"{n:,} {singular if n == 1 else plural}"


def _celda(texto: Any) -> str:
    return str(texto).replace("|", "\\|").replace("\n", " ")


def _seccion_fallas(titulo: str, fallas: list[tuple[str, dict[str, Any]]], vacio: str) -> list[str]:
    lineas = [f"## {titulo}", ""]
    if not fallas:
        return lineas + [vacio, ""]
    for tabla, falla in fallas:
        lineas += [f"- **{tabla} · `{falla['nombre']}`**: {falla['detalle']}"]
        explicacion = explicar(tabla, falla["nombre"])
        if explicacion and explicacion != falla["nombre"]:
            lineas += [f"  - Qué revisa: {explicacion}"]
    return lineas + [""]


def _seccion_comparacion(titulo: str, comparacion: dict[str, Any] | None, sin_base: str) -> list[str]:
    lineas = [f"### {titulo}", ""]
    if comparacion is None:
        return lineas + [sin_base, ""]
    if not comparacion["cifras"]:
        lineas += ["No se pueden comparar las cifras: esa corrida no las registró.", ""]
    else:
        lineas += ["| Cifra | Antes | Ahora | Cambio |", "|---|---:|---:|---:|"]
        lineas += [
            f"| {CIFRAS[c]} | {_numero(a)} | {_numero(b)} | {_diferencia(a, b)} |" for c, (a, b) in comparacion["cifras"].items()
        ]
        lineas += [""]
    if comparacion["tablas"]:
        lineas += ["Tablas que cambiaron:", "", "| Tabla | Cambio | Filas antes | Filas ahora |", "|---|---|---:|---:|"]
        lineas += [
            f"| `{t['ruta']}` | {t['cambio']} | {_numero(t['filas_antes'])} | {_numero(t['filas'])} |" for t in comparacion["tablas"]
        ]
        lineas += [""]
    else:
        lineas += ["Ninguna tabla cambió de contenido (mismas huellas).", ""]
    for etiqueta, clave in (("Fallas nuevas", "nuevas"), ("Fallas resueltas", "resueltas")):
        if comparacion[clave]:
            lineas += [f"{etiqueta}:", ""]
            lineas += [f"- {tabla} · `{nombre}` ({falla['severidad']}): {falla['detalle']}" for tabla, nombre, falla in comparacion[clave]]
            lineas += [""]
    if not (comparacion["nuevas"] or comparacion["resueltas"]):
        lineas += ["Las mismas fallas que antes (ninguna nueva ni resuelta).", ""]
    return lineas


SIMBOLO_MONITOREO = {"estable": "✅ Estable", "sin_datos": "⏸️ Sin rutas nuevas", "aviso": "⚠️ Aviso", "reentrenar": "❌ Conviene reentrenar"}


def _seccion_monitoreo(monitoreo: dict[str, Any] | None) -> list[str]:
    """Estado del modelo de tiempo de traslado: deriva de sus datos y desempeño con rutas nuevas."""
    lineas = ["## Monitoreo del modelo", ""]
    if monitoreo is None:
        return lineas + ["No se monitoreó en esta corrida (falta el modelo exportado o sus rutas).", ""]
    deriva, desempeno = monitoreo["deriva"], monitoreo["desempeno"]
    movidas = [v for v, d in deriva["por_variable"].items() if d["estado"] != "estable"]
    lineas += [
        f"**{SIMBOLO_MONITOREO.get(monitoreo['estado'], monitoreo['estado'])}.** {monitoreo['recomendacion']}",
        "",
        "Se compara contra la referencia que se guardó al entrenar "
        f"({monitoreo['referencia']['filas']:,} rutas consultadas hasta el {monitoreo['referencia']['consultado_hasta'][:10]}).",
        "",
        f"- **Deriva de los datos** (PSI por variable; 0.1 avisa y 0.2 pide reentrenar): {SIMBOLO_MONITOREO.get(deriva['estado'], deriva['estado'])}. "
        f"PSI máximo {deriva['psi_maximo']:.3f}, en `{deriva['variable_con_mas_cambio']}`"
        + (f"; cambiaron {len(movidas)} variables: {', '.join(f'`{v}`' for v in movidas)}." if movidas else "."),
        f"- **Desempeño con rutas nuevas:** {SIMBOLO_MONITOREO.get(desempeno['estado'], desempeno['estado'])}. {desempeno['detalle']}",
        "",
    ]
    return lineas


def generar(
    manifiesto: dict[str, Any],
    anterior: dict[str, Any] | None = None,
    version: tuple[str, dict[str, Any]] | None = None,
) -> str:
    """Texto Markdown del reporte de calidad de una corrida."""
    corrida = manifiesto["corrida"]
    calidad = manifiesto.get("calidad") or {"tablas": [], "errores": 0, "advertencias": 0, "comprobaciones": 0}
    commit = (corrida.get("commit") or "sin registrar")[:7]
    cambios = corrida.get("cambios_sin_commit") or []
    lineas = [
        "# Reporte de calidad de datos",
        "",
        f"**Resultado: {SIMBOLO_RESULTADO.get(manifiesto.get('resultado'), manifiesto.get('resultado'))}** · "
        f"corrida `{manifiesto['id_corrida']}` · versión {corrida['version']} · commit `{commit}`"
        + (f" ({corrida['rama']})" if corrida.get("rama") else "")
        + (f" · ⚠️ {_cuantos(len(cambios), 'archivo', 'archivos')} con cambios sin commit" if cambios else ""),
        "",
        "Este reporte resume la calidad de los datos que dejó una corrida del pipeline de *Accesibilidad a "
        "Servicios de Salud en Sonora*. Cada tabla de `data/processed` tiene un contrato: columnas, tipos, nulos, "
        "claves, rangos, categorías y reglas entre tablas. Un **error** invalida los datos: la tabla no se guarda y "
        "el pipeline se detiene. Una **advertencia** conviene revisarla, pero no invalida los datos. Todas las reglas "
        "están en `references/reglas_de_calidad.md`.",
        "",
        "## Resumen",
        "",
        f"{_cuantos(len(calidad['tablas']), 'tabla', 'tablas')} y "
        f"{_cuantos(calidad['comprobaciones'], 'comprobación', 'comprobaciones')}: "
        f"**{_cuantos(calidad['errores'], 'error', 'errores')}** y "
        f"**{_cuantos(calidad['advertencias'], 'advertencia', 'advertencias')}**.",
        "",
        "| Tabla | Qué es | Resultado | Errores | Advertencias | Comprobaciones |",
        "|---|---|---|---:|---:|---:|",
    ]
    for tabla in calidad["tablas"]:
        contrato = contrato_de(tabla["tabla"])
        estado = "❌" if tabla["errores"] else ("⚠️" if tabla["advertencias"] else "✅")
        lineas.append(
            f"| `{tabla['tabla']}` | {_celda(contrato.descripcion if contrato else '')} | {estado} | "
            f"{len(tabla['errores'])} | {len(tabla['advertencias'])} | {len(tabla['comprobaciones'])} |"
        )
    lineas.append("")

    if manifiesto.get("cifras"):
        lineas += ["## Cifras clave", "", "| Cifra | Valor |", "|---|---:|"]
        lineas += [f"| {CIFRAS[c]} | {_numero(v)} |" for c, v in manifiesto["cifras"].items() if c in CIFRAS]
        lineas.append("")

    por_tipo = {"errores": [], "advertencias": []}
    for tabla in calidad["tablas"]:
        for tipo in por_tipo:
            por_tipo[tipo] += [(tabla["tabla"], falla) for falla in tabla[tipo]]
    lineas += _seccion_fallas("Errores", por_tipo["errores"], "Ninguno.")
    lineas += _seccion_fallas("Advertencias", por_tipo["advertencias"], "Ninguna.")

    lineas += ["## Qué cambió", ""]
    lineas += _seccion_comparacion(
        "Contra la corrida anterior",
        comparar(manifiesto, anterior) if anterior else None,
        "Es la primera corrida con historial.",
    )
    lineas += _seccion_comparacion(
        f"Contra la última versión publicada ({version[0]})" if version else "Contra la última versión publicada",
        comparar(manifiesto, version[1]) if version else None,
        "Aún no hay una versión publicada con su manifiesto en `reports/manifiestos/`; la primera será la próxima versión.",
    )

    lineas += _seccion_monitoreo(manifiesto.get("monitoreo"))
    lineas += ["## Pasos de la corrida", "", "| Paso | Estado | Detalle |", "|---|---|---|"]
    lineas += [f"| {p['nombre']} | {p['estado']} | {_celda(p['detalle'])} |" for p in manifiesto.get("pasos", [])]
    lineas += ["", "## Entradas", "", "| Fuente | Edición | Archivo | Huella |", "|---|---|---|---|"]
    for crudo in manifiesto.get("entradas", {}).get("crudos", []):
        huella = (crudo.get("huella") or "—").removeprefix("sha256:")[:12]
        lineas.append(f"| {crudo['id_fuente']} | {crudo.get('edicion') or '—'} | `{crudo.get('ruta', '—')}` | `{huella}` |")
    cache = manifiesto.get("entradas", {}).get("cache_sakbe")
    if cache:
        respaldo = f"respaldado en `{cache['respaldo']}`" if cache.get("respaldo") else "⚠️ sin respaldo registrado"
        lineas += [
            "",
            f"Caché de SAKBÉ: {cache['respuestas']:,} respuestas, consultadas del {str(cache['primera_consulta'])[:10]} "
            f"al {str(cache['ultima_consulta'])[:10]}; {respaldo}.",
        ]
    lineas += [
        "",
        "---",
        "",
        f"Generado por `health_data.reporte_calidad` a partir del manifiesto `{manifiesto['id_corrida']}.json`, "
        f"el {str(corrida.get('inicio', ''))[:16].replace('T', ' ')}.",
    ]
    return "\n".join(lineas) + "\n"


def escribir(manifiesto: dict[str, Any], carpeta: Path, historial: Path, versiones: Path | None = None) -> Path:
    """Escribe el reporte de la corrida y ``ultimo.md`` en ``carpeta``; devuelve la ruta del de la corrida."""
    texto = generar(manifiesto, manifiesto_anterior(historial, manifiesto["id_corrida"]), manifiesto_de_version(versiones))
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{manifiesto['id_corrida']}.md"
    for destino in (ruta, carpeta / "ultimo.md"):
        destino.write_text(texto, encoding="utf-8")
    return ruta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m health_data.reporte_calidad",
        description="Regenera el reporte de calidad a partir de un manifiesto (por omisión, el último).",
    )
    parser.add_argument("--manifiesto", type=Path, default=ARCHIVO_MANIFIESTO)
    args = parser.parse_args(argv)
    if not args.manifiesto.exists():
        print(f"No existe {args.manifiesto}; corra `make data` primero.", file=sys.stderr)
        return 1
    manifiesto = _leer(args.manifiesto)
    carpeta = ARCHIVO_MANIFIESTO.parent
    ruta = escribir(manifiesto, carpeta / "reportes", carpeta / "manifiestos")
    print(f"Reporte: {ruta.relative_to(PROJECT_ROOT)} (y reportes/ultimo.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
