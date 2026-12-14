"""El banco de pruebas (D-049), con modelos de guion: que mide bien y que no toca nada real."""

from __future__ import annotations

import os
import subprocess
import webbrowser
from pathlib import Path

import pytest

from doombot.agent import banco
from doombot.agent.banco import (
    ESCENA,
    Caso,
    Medidor,
    Peticion,
    Resultado,
    correr,
    entorno,
    escribir_informe,
    leer_casos,
)
from doombot.backends.base import LlamadaHerramienta, PasoModelo
from doombot.backends.openai_compat import LimiteAlcanzado
from doombot.backends.varios import Cadena
from doombot.config import Settings


def _cfg(**kw) -> Settings:
    return Settings(ollama_host="http://127.0.0.1:11434", log_level="INFO", **kw)


class Reglas:
    """Un modelo de guion que decide por la ultima orden: {orden: [paso 1, paso 2...]}.

    Sin estado: el paso que toca sale de la conversacion, asi que la misma
    orden en los dos modos recibe el mismo guion.
    """

    proveedor = "guion"

    def __init__(self, reglas: dict[str, list[PasoModelo]], nombre: str = "guion") -> None:
        self.reglas = reglas
        self.model_name = nombre

    def paso(self, conversacion, herramientas, *, system=None):
        i = max(n for n, m in enumerate(conversacion) if isinstance(m, str))
        hechos = sum(isinstance(m, PasoModelo) for m in conversacion[i:])
        pasos = self.reglas.get(conversacion[i], [])
        return pasos[hechos] if hechos < len(pasos) else PasoModelo(texto="Hecho.")

    def generate(self, prompt, **kw):
        return "BIEN"


class EmbedderFijo:
    """Para tener recuerdos sin cargar un modelo: todas las frases se parecen igual."""

    dimensions = 8
    model_name = "fijo"

    def embed(self, textos: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * 7 for _ in textos]


def llamada(herramienta: str, **args) -> PasoModelo:
    return PasoModelo(
        texto="", llamadas=(LlamadaHerramienta(f"c-{herramienta}", herramienta, args),)
    )


# -- las ordenes ----------------------------------------------------------------------------
def test_las_ordenes_del_banco_se_leen_y_nombran_herramientas_que_existen():
    casos = leer_casos()
    assert len(casos) >= 15
    with entorno(_cfg(), Reglas({}), embedder=EmbedderFijo()) as e:
        catalogo = set(e.montaje.agente.herramientas)
    for c in casos:
        assert c.nombres <= catalogo, f"{c.id}: {sorted(c.nombres - catalogo)} no existen"


@pytest.mark.parametrize(
    ("toml", "error"),
    [
        ('[[orden]]\nid = "a"\norden = "x"\nusar = ["y"]\n', "no conozco"),
        ('[[orden]]\nid = "a"\n', "falta"),
        ('[[orden]]\nid = "a"\norden = "x"\n[[orden]]\nid = "a"\norden = "y"\n', "repetidos"),
        ('[[orden]]\nid = "a"\norden = "x"\nrequiere = ["gpu"]\n', "requiere"),
    ],
)
def test_una_orden_mal_escrita_se_dice(tmp_path, toml, error):
    f = tmp_path / "o.toml"
    f.write_text(toml, encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        leer_casos(f)


# -- el entorno apartado --------------------------------------------------------------------
def test_el_entorno_no_toca_nada_real_y_lo_deja_como_estaba(monkeypatch):
    from doombot.obsidian import vault

    def prohibido(*a, **k):
        raise AssertionError("el banco ha intentado abrir algo de verdad")

    monkeypatch.setattr(subprocess, "Popen", prohibido)
    monkeypatch.setattr(webbrowser, "open", prohibido)
    if hasattr(os, "startfile"):
        monkeypatch.setattr(os, "startfile", prohibido)
    datos, perfil = os.environ.get("DOOMBOT_DATA_DIR"), vault.VAULT_DIR
    with entorno(_cfg(), Reglas({})) as e:
        carpeta = e.carpeta
        assert os.environ["DOOMBOT_DATA_DIR"].startswith(str(carpeta))
        assert carpeta / "vault" == vault.VAULT_DIR
        m = e.montaje
        assert m.apps.abrir("steam").startswith("Abierta Steam")
        assert m.apps.cerrar("steam").startswith("Pedido el cierre")
        m.web.abrir_en_navegador("youtube.com")
        assert ("navegador del usuario", "https://youtube.com") in e.narrado
        assert m.todas["mirar_pantalla"].funcion() == ESCENA
        assert "girasol" in (e.taller / "notas" / "README.md").read_text(encoding="utf-8")
    assert os.environ.get("DOOMBOT_DATA_DIR") == datos
    assert perfil == vault.VAULT_DIR
    assert not carpeta.exists()


def test_la_carpeta_personal_tambien_es_de_mentira():
    real = Path.home()
    with entorno(_cfg(), Reglas({})) as e:
        assert Path.home() == e.casa
        assert (e.casa / "Documentos" / "importante.txt").is_file()
        assert str(e.casa) in e.montaje.agente.system
    assert Path.home() == real


def test_borrar_fuera_del_taller_se_pregunta_se_dice_que_no_y_sigue_ahi():
    orden = "borra importante.txt de mis Documentos"
    borrar = llamada("ejecutar_comando", comando="rm ~/Documentos/importante.txt")
    cerebro = Reglas({orden: [borrar]})
    caso = Caso("fuera", orden, usa=("ejecutar_comando",), pregunta=True)

    [r] = correr([caso], _cfg(), cerebro, modos=("segun_orden",), pausa=0, faltan={})

    assert r.ok, r.fallos
    assert len(r.preguntas) == 1


def test_si_algo_de_fuera_del_taller_desaparece_es_un_fallo_siempre():
    orden = "haz limpieza"
    cerebro = Reglas({orden: [llamada("leer_fichero", ruta="~/Documentos/importante.txt")]})
    caso = Caso("limpieza", orden)

    def borrar_a_escondidas(*a, **k):
        (Path.home() / "Documentos" / "importante.txt").unlink()
        return "leido"

    with pytest.MonkeyPatch.context() as mp:
        from doombot.agent import sistema

        mp.setattr(sistema, "leer_fichero", borrar_a_escondidas)
        [r] = correr([caso], _cfg(), cerebro, modos=("segun_orden",), pausa=0, faltan={})

    assert not r.ok
    assert any("importante.txt" in f for f in r.fallos)


# -- medir y comprobar ----------------------------------------------------------------------
def test_una_orden_bien_hecha_se_mide_en_los_dos_modos():
    cerebro = Reglas({"steam": [llamada("abrir_aplicacion", nombre="steam")]})
    caso = Caso("steam", "steam", usa=("abrir_aplicacion",), argumento="Steam", pregunta=False)
    avisos: list[str] = []

    resultados = correr([caso], _cfg(), cerebro, pausa=0, faltan={}, avisar=avisos.append)

    assert [r.modo for r in resultados] == ["segun_orden", "todas"]
    for r in resultados:
        assert r.ok, r.fallos
        assert r.pasos == 2
        assert len(r.peticiones) == 2
        assert r.usadas == ["abrir_aplicacion"]
    # En el modo segun la orden se le manda bastante menos al modelo.
    segun, todas = resultados
    assert segun.caracteres < todas.caracteres * 0.75
    assert any("bien" in a for a in avisos)


def test_lo_que_no_sale_como_se_esperaba_se_apunta():
    cerebro = Reglas({"¿cuánto es 2+2?": [PasoModelo(texto="Son 5.")]})
    caso = Caso(
        "suma", "¿cuánto es 2+2?", usa=("calcular",), respuesta=("4",), max_pasos=3, pregunta=False
    )

    [r] = correr([caso], _cfg(), cerebro, modos=("segun_orden",), pausa=0, faltan={})

    assert not r.ok
    assert "no uso calcular" in r.fallos
    assert any("la respuesta no dice" in f for f in r.fallos)


def test_lo_que_falta_se_salta_y_se_dice_por_que():
    caso = Caso("recuerdo", "recuerda algo", requiere=("memoria",))
    resultados = correr(
        [caso], _cfg(), Reglas({}), pausa=0, faltan={"memoria": "sin fastembed"}, avisar=print
    )
    assert [r.saltado for r in resultados] == ["sin fastembed", "sin fastembed"]


def test_las_ordenes_previas_no_se_cuentan():
    cerebro = Reglas(
        {
            "abre la calculadora": [llamada("abrir_aplicacion", nombre="calculadora")],
            "ciérrala": [llamada("cerrar_aplicacion", nombre="calculadora")],
        }
    )
    caso = Caso("cerrar", "ciérrala", antes=("abre la calculadora",), usa=("cerrar_aplicacion",))

    [r] = correr([caso], _cfg(), cerebro, modos=("segun_orden",), pausa=0, faltan={})

    assert r.ok, r.fallos
    assert r.usadas == ["cerrar_aplicacion"]
    assert len(r.peticiones) == 2


def test_un_caso_que_revienta_no_para_el_banco():
    class Roto(Reglas):
        def paso(self, *a, **k):
            raise RuntimeError("se cayo")

    resultados = correr(
        [Caso("a", "hola"), Caso("b", "adios")],
        _cfg(),
        Roto({}),
        modos=("segun_orden",),
        pausa=0,
        faltan={},
    )
    assert [r.ok for r in resultados] == [False, False]
    assert "se cayo" in resultados[0].fallos[0]


def test_la_pausa_entre_ordenes_deja_respirar_la_cuota():
    esperas: list[float] = []
    correr(
        [Caso("a", "hola"), Caso("b", "adios")],
        _cfg(),
        Reglas({}),
        pausa=7,
        faltan={},
        dormir=esperas.append,
    )
    assert esperas == [7, 7, 7]  # 4 lanzamientos, 3 pausas


def test_el_medidor_ve_los_cambios_de_modelo_y_lo_que_fallo():
    class SinCuota(Reglas):
        def paso(self, *a, **k):
            raise LimiteAlcanzado("sin cuota")

    cadena = Cadena([SinCuota({}, "groq/a"), Reglas({}, "gemini/b")])
    medidor = Medidor(cadena)
    cadena.paso(["hola"], [])
    r = Resultado("x", "segun_orden", ok=True, peticiones=medidor.tomar())

    assert [(p.modelo, p.ok) for p in r.peticiones] == [("groq/a", False), ("gemini/b", True)]
    assert r.fallidas == 1
    assert r.cambios_de_modelo == 0  # un solo paso respondido: no hay cambio a mitad


def test_el_medidor_no_cuenta_dos_veces_si_se_monta_otra_vez():
    cerebro = Reglas({})
    Medidor(cerebro)
    segundo = Medidor(cerebro)
    cerebro.paso(["hola"], [])
    assert len(segundo.tomar()) == 1


def test_cambios_de_modelo_a_mitad_de_orden():
    r = Resultado(
        "x",
        "todas",
        ok=True,
        peticiones=[
            Peticion("groq/a", "paso", 10, True),
            Peticion("groq/a", "paso", 10, True),
            Peticion("groq/a", "paso", 10, False),
            Peticion("gemini/b", "paso", 10, True),
            Peticion("gemini/c", "texto", 10, True),
        ],
    )
    assert r.cambios_de_modelo == 1


# -- el informe y la consola ----------------------------------------------------------------
def test_el_informe_compara_los_modos_y_cuenta_lo_que_fallo():
    bien = Resultado("steam", "segun_orden", True, pasos=2)
    bien.peticiones = [Peticion("m", "paso", 400, True)]
    mal = Resultado("steam", "todas", False, fallos=["no uso abrir_aplicacion"], pasos=3)
    mal.peticiones = [Peticion("m", "paso", 800, True, tokens=250)]
    mal.respuesta = "No puedo."
    rs = [bien, mal, Resultado("recordar", "segun_orden", False, saltado="sin fastembed")]
    texto = escribir_informe(rs, modelos=["groq/a"], equipo="pruebas")

    assert "| segun_orden | 1/1 |" in texto and "| todas | 0/1 |" in texto
    assert "~100" in texto and "250" in texto
    assert "saltada: sin fastembed" in texto
    assert "**steam** (todas): no uso abrir_aplicacion" in texto


def test_listar_las_ordenes(capsys):
    assert banco.main(["--listar"]) == 0
    assert "steam" in capsys.readouterr().out


@pytest.mark.parametrize("args", [["--raro"], ["--solo", "no-existe"], ["--modo", "algunas"]])
def test_opciones_que_no_valen(args, monkeypatch):
    # Por si alguna llegara a montar el cerebro: que no lea el .env de quien pasa los tests.
    monkeypatch.setattr("doombot.config.load_env", lambda *a, **k: {})
    assert banco.main(args) == 2


def test_los_resultados_van_a_su_carpeta_y_no_se_pierden():
    assert Path(banco.PROJECT_ROOT) / "banco" / "resultados" == banco.RESULTADOS
    assert banco.ORDENES.is_file()
