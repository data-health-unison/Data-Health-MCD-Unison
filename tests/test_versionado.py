"""Pruebas del versionado de los crudos con DVC.

Las de los punteros del repositorio corren también en el CI (los .dvc están en git); las demás usan
carpetas temporales y sustituyen a DVC, así que no hace falta tenerlo instalado ni tener los crudos.
"""

import hashlib
import subprocess
from pathlib import Path

import pytest

from health_data.config import PROJECT_ROOT
from health_data.ingestion import versionado
from health_data.ingestion.versionado import (
    ErrorDeVersionado,
    crudos_vigentes,
    leer_puntero,
    punteros,
    revisar_huellas,
)
from health_data.trazabilidad import huella


def fila(fuente: str, ruta: str, estado: str = "ok", huella_crudo: str = "sha256:x") -> dict[str, str]:
    return {"id_fuente": fuente, "ruta_crudo": ruta, "huella": huella_crudo, "estado": estado}


class DvcFalso:
    """Sustituye a DVC: anota cada comando y responde con el código que se le indique."""

    def __init__(self, codigos: dict[str, int] | None = None) -> None:
        self.llamadas: list[tuple[str, ...]] = []
        self.codigos = codigos or {}

    def __call__(self, *argumentos: str, capturar: bool = False) -> subprocess.CompletedProcess[str]:
        self.llamadas.append(argumentos)
        return subprocess.CompletedProcess(argumentos, self.codigos.get(" ".join(argumentos[:2]), 0))


@pytest.fixture
def dvc(monkeypatch) -> DvcFalso:
    falso = DvcFalso()
    monkeypatch.setattr(versionado, "_dvc", falso)
    return falso


def crudo(raiz: Path, nombre: str, contenido: bytes = b"datos") -> str:
    ruta = raiz / "data" / "raw" / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(contenido)
    return f"data/raw/{nombre}"


# --- Los punteros del repositorio ---------------------------------------------------------------


def test_cada_crudo_vigente_tiene_su_puntero_y_no_sobra_ninguno() -> None:
    """Tras cada descarga nueva hay que correr make versionar-crudos; si no, esta prueba lo recuerda."""
    vigentes = set(crudos_vigentes())
    assert vigentes, "catalog/ingestions.csv no tiene crudos"
    assert punteros() == vigentes


def test_los_punteros_estan_completos() -> None:
    for ruta in sorted(punteros()):
        puntero = leer_puntero(PROJECT_ROOT / f"{ruta}.dvc")
        assert puntero["path"] == Path(ruta).name, ruta
        assert len(puntero["md5"]) == 32 and int(puntero["size"]) > 0, ruta


def test_los_crudos_locales_son_los_de_los_punteros() -> None:
    """En las computadoras del equipo: los crudos de data/raw son exactamente los versionados."""
    locales = [r for r in sorted(punteros()) if (PROJECT_ROOT / r).exists()]
    if not locales:
        pytest.skip("No hay crudos descargados en data/raw.")
    for ruta in locales:
        puntero = leer_puntero(PROJECT_ROOT / f"{ruta}.dvc")
        with (PROJECT_ROOT / ruta).open("rb") as archivo:
            md5 = hashlib.file_digest(archivo, "md5").hexdigest()
        assert (md5, (PROJECT_ROOT / ruta).stat().st_size) == (puntero["md5"], int(puntero["size"])), (
            f"{ruta} no es la versión de su puntero: make bajar-crudos (o make versionar-crudos si es nueva)"
        )


# --- Lógica, con carpetas temporales -------------------------------------------------------------


def test_vigente_es_la_ultima_descarga_correcta_de_cada_fuente() -> None:
    filas = [
        fila("SALUD-001", "data/raw/salud_viejo.xlsx"),
        fila("INEGI-POP-001", "data/raw/iter.zip"),
        fila("SALUD-001", "data/raw/salud_nuevo.xlsx"),
        fila("INEGI-POP-001", "data/raw/iter_roto.zip", estado="error"),
    ]
    assert crudos_vigentes(filas) == {"data/raw/salud_nuevo.xlsx": "sha256:x", "data/raw/iter.zip": "sha256:x"}


def test_revisar_huellas_detecta_faltantes_y_alterados(tmp_path: Path) -> None:
    bueno = crudo(tmp_path, "bueno.zip")
    alterado = crudo(tmp_path, "alterado.zip")
    vigentes = {
        bueno: huella(tmp_path / bueno),
        alterado: "sha256:otra",
        "data/raw/falta.zip": "sha256:x",
    }
    problemas = revisar_huellas(vigentes, tmp_path)
    assert len(problemas) == 2
    assert any(p.startswith(alterado) and "huella" in p for p in problemas)
    assert any(p.startswith("data/raw/falta.zip") and "no existe" in p for p in problemas)


def test_versionar_agrega_los_vigentes_y_quita_los_punteros_viejos(tmp_path, monkeypatch, dvc) -> None:
    nuevo = crudo(tmp_path, "nuevo.zip")
    (tmp_path / "data" / "raw" / "viejo.zip.dvc").write_text("outs:\n")
    monkeypatch.setattr(versionado, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(versionado, "leer_registro", lambda: [fila("F", nuevo, huella_crudo=huella(tmp_path / nuevo))])

    assert versionado.versionar() == [nuevo]
    assert dvc.llamadas == [("add", "--quiet", nuevo), ("remove", "--quiet", "data/raw/viejo.zip.dvc")]


def test_no_versiona_nada_si_un_crudo_no_coincide_con_el_catalogo(tmp_path, monkeypatch, dvc) -> None:
    alterado = crudo(tmp_path, "alterado.zip")
    monkeypatch.setattr(versionado, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(versionado, "leer_registro", lambda: [fila("F", alterado, huella_crudo="sha256:otra")])

    with pytest.raises(ErrorDeVersionado, match="no se versiona nada"):
        versionado.versionar()
    assert dvc.llamadas == []


@pytest.mark.parametrize("accion", ["subir", "bajar"])
def test_sin_almacen_dice_como_configurarlo(monkeypatch, capsys, accion) -> None:
    falso = DvcFalso({"remote default": 1})
    monkeypatch.setattr(versionado, "_dvc", falso)

    assert versionado.main([accion]) == 1
    assert "make configurar-almacen" in capsys.readouterr().err
    assert falso.llamadas == [("remote", "default")]  # No intenta push ni pull


def test_bajar_verifica_las_huellas_contra_el_catalogo(tmp_path, monkeypatch, dvc) -> None:
    alterado = crudo(tmp_path, "alterado.zip")
    monkeypatch.setattr(versionado, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(versionado, "leer_registro", lambda: [fila("F", alterado, huella_crudo="sha256:otra")])

    with pytest.raises(ErrorDeVersionado, match="no coinciden con el catálogo"):
        versionado.bajar()
    assert ("pull",) in dvc.llamadas


def test_configurar_almacen_guarda_la_carpeta_como_ruta_absoluta(tmp_path, monkeypatch, dvc) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "equipo").mkdir()
    ruta = versionado.configurar_almacen("equipo/dvc")
    assert ruta == str((tmp_path / "equipo" / "dvc").resolve())
    assert dvc.llamadas[-1] == ("remote", "add", "--local", "--default", "--force", "equipo", ruta)


def test_configurar_almacen_rechaza_una_carpeta_que_no_existe(tmp_path, dvc) -> None:
    with pytest.raises(ErrorDeVersionado, match="no existe la carpeta"):
        versionado.configurar_almacen(str(tmp_path / "no_existe" / "dvc"))
    assert dvc.llamadas == []


def test_configurar_almacen_acepta_almacenes_en_la_nube(dvc) -> None:
    assert versionado.configurar_almacen("s3://mi-bucket/datos") == "s3://mi-bucket/datos"


def test_sin_dvc_instalado_dice_como_instalarlo(monkeypatch) -> None:
    monkeypatch.setattr(versionado.importlib.util, "find_spec", lambda nombre: None)
    with pytest.raises(ErrorDeVersionado, match="make install-datos"):
        versionado._dvc("status")
