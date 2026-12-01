"""Piezas comunes de la calidad de datos: comprobaciones, reportes, contratos y contexto."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pandera.pandas as pa

from health_data.config import Umbrales

log = logging.getLogger("health_data.calidad")

# Un error invalida los datos: el archivo no se guarda y el pipeline se detiene.
# Una advertencia es algo que conviene revisar, pero no invalida los datos.
SEVERIDAD_ERROR = "error"
SEVERIDAD_ADVERTENCIA = "advertencia"

# Una misma tabla se valida varias veces en una corrida: al guardarse, cuando el pipeline revisa las salidas del
# paso y cuando otro paso la lee (el monitoreo lee las rutas de entrenamiento). Cada advertencia se muestra la
# primera vez; las repeticiones idénticas van a DEBUG. El pipeline las resume todas al final en "Para revisar".
_advertencias_mostradas: set[tuple[str, str, str]] = set()


@dataclass
class Comprobacion:
    """Resultado de una regla de calidad."""

    nombre: str
    paso: bool
    detalle: str
    valor: float | str | None = None
    esperado: float | str | None = None
    severidad: str = SEVERIDAD_ERROR

    @property
    def simbolo(self) -> str:
        if self.paso:
            return "OK   "
        return "FALLA" if self.severidad == SEVERIDAD_ERROR else "AVISO"

    def como_dict(self) -> dict[str, object]:
        datos: dict[str, object] = {
            "nombre": self.nombre,
            "paso": self.paso,
            "severidad": self.severidad,
            "detalle": self.detalle,
        }
        if self.valor is not None:
            datos["valor"] = self.valor
        if self.esperado is not None:
            datos["esperado"] = self.esperado
        return datos


@dataclass
class ReporteValidacion:
    """Comprobaciones de una tabla."""

    nombre_dataset: str
    comprobaciones: list[Comprobacion] = field(default_factory=list)

    @property
    def errores(self) -> list[Comprobacion]:
        return [c for c in self.comprobaciones if not c.paso and c.severidad == SEVERIDAD_ERROR]

    @property
    def advertencias(self) -> list[Comprobacion]:
        return [c for c in self.comprobaciones if not c.paso and c.severidad == SEVERIDAD_ADVERTENCIA]

    @property
    def fallidas(self) -> list[Comprobacion]:
        """Las que no se cumplieron, errores y advertencias."""
        return [c for c in self.comprobaciones if not c.paso]

    @property
    def paso(self) -> bool:
        """La tabla cumple su contrato: no tiene errores (puede tener advertencias)."""
        return not self.errores

    def agregar(self, comprobacion: Comprobacion) -> None:
        self.comprobaciones.append(comprobacion)
        nivel = logging.DEBUG if comprobacion.paso else (
            logging.ERROR if comprobacion.severidad == SEVERIDAD_ERROR else logging.WARNING
        )
        if nivel == logging.WARNING:
            clave = (self.nombre_dataset, comprobacion.nombre, comprobacion.detalle)
            if clave in _advertencias_mostradas:
                nivel = logging.DEBUG
            _advertencias_mostradas.add(clave)
        log.log(nivel, "  [%s] %s · %s: %s", comprobacion.simbolo, self.nombre_dataset, comprobacion.nombre, comprobacion.detalle)

    def como_dict(self) -> dict[str, object]:
        return {
            "tabla": self.nombre_dataset,
            "paso": self.paso,
            "errores": [c.como_dict() for c in self.errores],
            "advertencias": [c.como_dict() for c in self.advertencias],
            "comprobaciones": [c.como_dict() for c in self.comprobaciones],
        }

    def resumen(self) -> str:
        total = len(self.comprobaciones)
        return (
            f"{self.nombre_dataset}: {total - len(self.fallidas)} de {total} comprobaciones cumplidas, "
            f"{len(self.errores)} errores y {len(self.advertencias)} advertencias"
        )


class ErrorDeCalidad(ValueError):
    """La tabla no cumple su contrato; se lanza antes de guardarla."""

    def __init__(self, reporte: ReporteValidacion) -> None:
        self.reporte = reporte
        lista = "; ".join(f"{c.nombre}: {c.detalle}" for c in reporte.errores[:5])
        mas = f" (y {len(reporte.errores) - 5} más)" if len(reporte.errores) > 5 else ""
        super().__init__(
            f"{reporte.nombre_dataset} no cumple su contrato ({len(reporte.errores)} errores): {lista}{mas}"
        )


@dataclass(frozen=True)
class Contexto:
    """Dónde buscar las otras tablas que necesitan las reglas entre tablas."""

    procesados: Path
    crudos: Path
    # cvegeo de las localidades que se excluyen del ruteo y del análisis
    excluidas: frozenset[str] = frozenset()
    umbrales: Umbrales = field(default_factory=Umbrales)

    @classmethod
    def del_proyecto(cls) -> Contexto:
        from health_data.config import PROCESSED_DATA_DIR, RAW_DATA_DIR, cargar_configuracion

        cfg = cargar_configuracion()
        return cls(
            procesados=PROCESSED_DATA_DIR,
            crudos=RAW_DATA_DIR,
            excluidas=frozenset(cfg.localidades_excluidas),
            umbrales=cfg.umbrales,
        )


# Una regla recibe la tabla y el contexto, y devuelve su comprobación (con su severidad)
Regla = Callable[["pa.typing.DataFrame", Contexto], Comprobacion]

# Severidad que se declara para documentar una regla cuya severidad depende del resultado
SEVERIDAD_SEGUN_RESULTADO = "error o advertencia"


def regla(nombre: str, severidad: str) -> Callable[[Callable], Callable]:
    """Declara el nombre, la severidad y la explicación de una regla, para el reporte y la documentación.

    La explicación es la primera línea del docstring de la función. El ``nombre`` es el mismo que el de la
    Comprobacion que devuelve la regla; una prueba lo verifica.
    """

    def decorar(funcion: Callable) -> Callable:
        funcion.nombre_regla = nombre
        funcion.severidad_regla = severidad
        funcion.explicacion = (funcion.__doc__ or nombre).strip().splitlines()[0]
        return funcion

    return decorar


@dataclass(frozen=True)
class Contrato:
    """Lo que una tabla debe cumplir.

    ``esquema`` (pandera) declara columnas, tipos, nulos, claves únicas, rangos y categorías: todo
    lo que falle ahí es un error. ``reglas`` son comprobaciones propias, de cualquier severidad,
    también entre tablas.
    """

    archivo: str
    descripcion: str
    esquema: pa.DataFrameSchema
    reglas: tuple[Regla, ...] = ()
    geografica: bool = False
    # Diccionario de references/ que explica qué significa cada columna; una prueba verifica que
    # liste exactamente las columnas del esquema
    diccionario: str = ""
