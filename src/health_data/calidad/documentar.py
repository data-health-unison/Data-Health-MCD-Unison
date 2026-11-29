"""Genera references/reglas_de_calidad.md a partir de los contratos.

El contrato es la verdad y el documento se deriva de él: ``make docs-calidad`` lo regenera, y una
prueba falla si alguien cambia un contrato sin regenerarlo.
"""

from __future__ import annotations

import sys
from dataclasses import fields

from health_data.calidad import _describir_columna
from health_data.calidad.base import SEVERIDAD_ADVERTENCIA, SEVERIDAD_ERROR
from health_data.calidad.contratos import CONTRATOS
from health_data.config import PROJECT_ROOT, Umbrales, cargar_configuracion

ARCHIVO_DOCUMENTO = PROJECT_ROOT / "references" / "reglas_de_calidad.md"
UMBRALES_DE_CALIDAD = ("cobertura_sakbe_minima", "cobertura_sakbe_aviso", "tiempo_maximo_plausible_min")


def _celda(texto: str) -> str:
    return str(texto).replace("|", "\\|")


def generar_documento(umbrales: Umbrales | None = None) -> str:
    """Texto Markdown con las reglas de cada tabla."""
    umbrales = umbrales or cargar_configuracion().umbrales
    lineas = [
        "# Reglas de calidad de datos",
        "",
        "Archivo generado por `make docs-calidad` a partir de `src/health_data/calidad/contratos.py`. No editar a "
        "mano: si una regla cambia, se cambia el contrato y se regenera este archivo.",
        "",
        "Cada tabla de `data/processed` tiene un contrato que el pipeline revisa antes de guardarla y en cada corrida:",
        "",
        f"- **{SEVERIDAD_ERROR.capitalize()}:** el dato está mal. La tabla no se guarda (queda la versión anterior), "
        "los pasos que dependen de ella no corren y `make data` termina con código 1.",
        f"- **{SEVERIDAD_ADVERTENCIA.capitalize()}:** conviene revisarlo, pero no invalida los datos. La tabla se "
        "guarda y la corrida termina con advertencias.",
        "",
        "Todas las reglas de las columnas y de la tabla completa son errores. Las reglas propias dicen su severidad.",
        "",
        "## Umbrales",
        "",
        "Están en `config/fuentes_health.yaml` (`umbrales`).",
        "",
        "| Umbral | Valor |",
        "|---|---|",
    ]
    nombres = {f.name for f in fields(Umbrales)}
    lineas += [f"| `{u}` | {getattr(umbrales, u)} |" for u in UMBRALES_DE_CALIDAD if u in nombres]

    for contrato in CONTRATOS.values():
        esquema = contrato.esquema
        lineas += [
            "",
            f"## `{contrato.archivo}`",
            "",
            contrato.descripcion + ".",
            "",
            f"### Columnas ({len(esquema.columns)})",
            "",
            "Solo estas columnas: una de más o una que falte es error."
            + (f" Qué significa cada una: [{contrato.diccionario}]({contrato.diccionario})." if contrato.diccionario else ""),
            "",
            "| Columna | Qué debe cumplir |",
            "|---|---|",
        ]
        lineas += [f"| `{nombre}` | {_celda(_describir_columna(col))} |" for nombre, col in esquema.columns.items()]
        if esquema.checks:
            lineas += ["", "### Reglas entre columnas", ""]
            lineas += [f"- {check.error or check.name}" for check in esquema.checks]
        if contrato.reglas:
            lineas += ["", "### Reglas propias", "", "| Regla | Severidad | Qué revisa |", "|---|---|---|"]
            lineas += [
                f"| `{r.nombre_regla}` | {r.severidad_regla} | {_celda(r.explicacion)} |" for r in contrato.reglas
            ]
    return "\n".join(lineas) + "\n"


def main() -> int:
    ARCHIVO_DOCUMENTO.write_text(generar_documento(), encoding="utf-8")
    print(f"Escrito {ARCHIVO_DOCUMENTO.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
