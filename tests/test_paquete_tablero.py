"""Pruebas del paquete de datos del tablero: se crea, se publica, se baja verificado y se extrae seguro."""

import csv
import io
import tarfile
from pathlib import Path

import pytest

from health_data import paquete_tablero as pt


def _procesados(raiz: Path) -> Path:
    procesados = raiz / "proyecto" / "data" / "processed"
    for contenido in pt.CONTENIDO:
        (procesados / contenido).parent.mkdir(parents=True, exist_ok=True)
        (procesados / contenido).write_text(f"contenido de {contenido}", encoding="utf-8")
    return procesados


class _Respuesta:
    def __init__(self, datos: bytes) -> None:
        self.datos = datos

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def raise_for_status(self) -> None:
        pass

    def iter_content(self, chunk_size: int):
        yield self.datos


def _publicar(tmp_path: Path, monkeypatch, datos: bytes | None = None) -> tuple[Path, list[str]]:
    """Crea el paquete, anota su URL y hace que requests.get lo entregue; devuelve el registro y las URLs pedidas."""
    registro = tmp_path / "paquetes.csv"
    archivo = pt.empaquetar(_procesados(tmp_path), tmp_path / "creados", registro)
    filas = pt.leer_registro(registro)
    filas[-1]["url"] = "https://example.org/releases/download/v9.9.9/" + archivo.name
    with registro.open("w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, pt.COLUMNAS_REGISTRO, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(filas)
    pedidas: list[str] = []
    contenido = archivo.read_bytes() if datos is None else datos
    monkeypatch.setattr(pt.requests, "get", lambda url, **_: pedidas.append(url) or _Respuesta(contenido))
    return registro, pedidas


def test_crea_el_paquete_y_lo_registra(tmp_path) -> None:
    registro = tmp_path / "paquetes.csv"
    archivo = pt.empaquetar(_procesados(tmp_path), tmp_path / "creados", registro)
    with tarfile.open(archivo) as paquete:
        assert sorted(m.name for m in paquete.getmembers()) == sorted(f"data/processed/{c}" for c in pt.CONTENIDO)
    (fila,) = pt.leer_registro(registro)
    assert fila["archivos"] == str(len(pt.CONTENIDO)) and fila["huella_archivo"].startswith("sha256:") and fila["url"] == ""
    # Volver a crearlo en la misma versión reemplaza su fila, no la duplica
    pt.empaquetar(_procesados(tmp_path), tmp_path / "creados", registro)
    assert len(pt.leer_registro(registro)) == 1


def test_no_crea_paquete_incompleto(tmp_path) -> None:
    procesados = _procesados(tmp_path)
    (procesados / "simulacion_ubicaciones.parquet").unlink()
    with pytest.raises(pt.ErrorDePaquete, match="simulacion_ubicaciones"):
        pt.empaquetar(procesados, tmp_path / "creados", tmp_path / "paquetes.csv")


def test_baja_verifica_y_extrae(tmp_path, monkeypatch) -> None:
    registro, pedidas = _publicar(tmp_path, monkeypatch)
    nube = tmp_path / "nube"
    assert pt.asegurar_datos(raiz=nube, registro=registro, forzar=True)
    assert (nube / "data/processed/accesibilidad_localidades.parquet").read_text(encoding="utf-8").startswith("contenido")
    assert len(pedidas) == 1
    # Con los datos ya listos, no vuelve a bajar nada
    assert pt.asegurar_datos(raiz=nube, registro=registro, forzar=True) and len(pedidas) == 1


def test_sin_activar_no_toca_la_red(tmp_path, monkeypatch) -> None:
    registro, pedidas = _publicar(tmp_path, monkeypatch)
    monkeypatch.delenv(pt.VARIABLE_ACTIVACION, raising=False)
    assert pt.asegurar_datos(raiz=tmp_path / "local", registro=registro) is False
    assert pedidas == []
    monkeypatch.setenv(pt.VARIABLE_ACTIVACION, "1")
    assert pt.asegurar_datos(raiz=tmp_path / "local", registro=registro)


def test_rechaza_descarga_alterada(tmp_path, monkeypatch) -> None:
    registro, _ = _publicar(tmp_path, monkeypatch, datos=b"no es el paquete")
    with pytest.raises(pt.ErrorDePaquete, match="huella registrada"):
        pt.asegurar_datos(raiz=tmp_path / "nube", registro=registro, forzar=True)
    assert not (tmp_path / "nube/data/processed").exists()


def test_rechaza_rutas_fuera_de_data_processed(tmp_path) -> None:
    malicioso = tmp_path / "malicioso.tar.gz"
    with tarfile.open(malicioso, "w:gz") as paquete:
        datos = b"x"
        info = tarfile.TarInfo("../fuera.txt")
        info.size = len(datos)
        paquete.addfile(info, io.BytesIO(datos))
    with pytest.raises(pt.ErrorDePaquete, match="ruta inesperada"):
        pt._extraer(malicioso, tmp_path / "nube")
    assert not (tmp_path / "fuera.txt").exists()


def test_sin_paquete_publicado(tmp_path) -> None:
    registro = tmp_path / "paquetes.csv"
    pt.empaquetar(_procesados(tmp_path), tmp_path / "creados", registro)  # Registrado, sin url
    with pytest.raises(pt.ErrorDePaquete, match="No hay ningún paquete"):
        pt.asegurar_datos(raiz=tmp_path / "nube", registro=registro, forzar=True)


def test_registro_real_tiene_el_encabezado() -> None:
    encabezado = pt.REGISTRO_PAQUETES.read_text(encoding="utf-8").splitlines()[0]
    assert encabezado.split(",") == pt.COLUMNAS_REGISTRO
