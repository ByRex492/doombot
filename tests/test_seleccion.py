"""Herramientas segun la orden (D-049): el modelo ve las que encajan, y pide las que le faltan."""

from __future__ import annotations

import dataclasses
import json

import pytest

from doombot.agent import montaje as m
from doombot.agent.bucle import Agente
from doombot.agent.herramientas import Herramienta, texto
from doombot.agent.seleccion import USAR, Seleccion, adivinar
from doombot.backends.base import LlamadaHerramienta, PasoModelo
from doombot.config import Settings


class Guion:
    """Devuelve los pasos dados y apunta que herramientas se le ofrecieron en cada uno."""

    model_name = "guion"

    def __init__(self, *pasos: PasoModelo) -> None:
        self.pasos = list(pasos)
        self.ofrecidas: list[list[str]] = []
        self.especs: list[list] = []

    def paso(self, conversacion, herramientas, *, system=None):
        self.ofrecidas.append([h.nombre for h in herramientas])
        self.especs.append(list(herramientas))
        return self.pasos.pop(0) if self.pasos else PasoModelo(texto="Hecho.")


def llamada(nombre: str, i: int = 0, **args) -> LlamadaHerramienta:
    return LlamadaHerramienta(id=f"c{i}", nombre=nombre, argumentos=args)


def herramienta(nombre: str, familia: str = "", grupo: str = "", confirmar=None) -> Herramienta:
    return Herramienta(
        nombre,
        f"hace {nombre}",
        lambda **a: f"{nombre} hecho",
        {"x": texto("lo que sea")},
        familia=familia,
        grupo=grupo,
        confirmar=confirmar,
    )


def catalogo(confirmar_comando=None) -> list[Herramienta]:
    return [
        herramienta("abrir_aplicacion", "apps"),
        herramienta("buscar_web", "web"),
        herramienta("navegar", "web", "navegador"),
        herramienta("leer_fichero", "ficheros"),
        herramienta("ejecutar_comando", "terminal", confirmar=confirmar_comando),
        herramienta("proceso", "terminal", "taller"),
        herramienta("calcular", "", "calculo"),
        herramienta("aprender"),
    ]


def agente(cerebro, herramientas=None, preguntas=None) -> Agente:
    a = Agente(
        cerebro,
        herramientas or catalogo(),
        narrar=lambda t, x: None,
        confirmar=lambda p: (preguntas.append(p) if preguntas is not None else None) or True,
    )
    a.seleccion = Seleccion()
    return a


# -- las pistas -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("orden", "grupos"),
    [
        ("abre steam", set()),
        ("steam", set()),
        ("ponme algo de musica en spotify", set()),
        ("¿quien gano ayer el partido del Madrid?", set()),
        ("Créame un juego de la serpiente en Python y pruébalo", {"taller"}),
        ("hazme una app para apuntar gastos", {"taller"}),
        ("lánzalo otra vez", {"taller"}),
        ("¿cuánto es el 15% de 230?", {"calculo"}),
        ("calcula la raiz de dos", {"calculo"}),
        ("léeme el fichero notas.txt de Descargas", {"ficheros"}),
        ("¿qué hay en la carpeta de documentos?", {"ficheros"}),
        ("rellena el formulario de contacto de la web", {"navegador"}),
        ("inicia sesión en mi cuenta", {"navegador"}),
        ("mira mi pantalla, ¿ves el error?", {"vision"}),
        ("¿qué sale en esta imagen? [imagen: /tmp/a.png]", {"vision"}),
        ("hazme una gráfica con las ventas", {"visual"}),
        ("instala el paquete requests con pip", {"terminal"}),
        ("borra el fichero importante.txt de mis Documentos", {"ficheros", "terminal"}),
    ],
)
def test_la_orden_delata_lo_que_necesita(orden, grupos):
    assert adivinar(orden) == grupos


def test_abrir_un_programa_no_carga_lo_de_programar():
    """Abrir "el programa X" es abrir una app, no ponerse a programar."""
    assert "taller" not in adivinar("abre el programa de dibujo")
    assert "taller" not in adivinar("abre la app de Spotify")


# -- en el bucle ----------------------------------------------------------------------------
def test_para_abrir_una_app_no_se_mandan_las_de_programar():
    cerebro = Guion(PasoModelo(texto="", llamadas=(llamada("abrir_aplicacion", x="steam"),)))
    agente(cerebro).ejecutar("abre steam")

    vistas = set(cerebro.ofrecidas[0])
    assert {"abrir_aplicacion", "buscar_web", "aprender", USAR} <= vistas
    assert not vistas & {"leer_fichero", "ejecutar_comando", "proceso", "navegar", "calcular"}


def test_programar_carga_ficheros_y_terminal_con_el_taller():
    cerebro = Guion()
    agente(cerebro).ejecutar("créame un juego de naves")

    assert {"leer_fichero", "ejecutar_comando", "proceso"} <= set(cerebro.ofrecidas[0])


def test_lo_que_falta_se_pide_y_llega_en_el_paso_siguiente():
    cerebro = Guion(
        PasoModelo(texto="", llamadas=(llamada(USAR, grupos="ficheros"),)),
        PasoModelo(texto="", llamadas=(llamada("leer_fichero", 1, x="a.txt"),)),
    )
    informe = agente(cerebro).ejecutar("¿qué pone en mis notas?")

    assert "leer_fichero" not in cerebro.ofrecidas[0]
    assert "leer_fichero" in cerebro.ofrecidas[1]
    assert informe.respuesta == "Hecho."
    # La descripcion de usar_herramientas dice que grupos faltan.
    propia = next(e for e in cerebro.especs[0] if e.nombre == USAR)
    assert "ficheros" in propia.descripcion and "terminal" in propia.descripcion


def test_pedir_un_grupo_que_no_existe_dice_cuales_hay():
    a = agente(Guion())
    a.seleccion.nueva_orden("abre steam")
    respuesta = a.seleccion.cargar(a.herramientas, "impresora")

    assert respuesta.startswith("Error")
    assert "ficheros" in respuesta and "terminal" in respuesta


def test_varios_grupos_a_la_vez_y_en_lista():
    a = agente(Guion())
    a.seleccion.nueva_orden("hola")
    assert "Cargadas" in a.seleccion.cargar(a.herramientas, ["ficheros", "Cálculo"])
    assert {"ficheros", "calculo"} <= a.seleccion.cargados


def test_lo_usado_en_la_orden_anterior_sigue_cargado():
    """Para "ahora borra la primera linea" hace falta lo que se uso para leerla."""
    cerebro = Guion(
        PasoModelo(texto="", llamadas=(llamada("leer_fichero", x="notas.txt"),)),
        PasoModelo(texto="Pone hola."),
    )
    a = agente(cerebro)
    a.ejecutar("lee notas.txt")
    a.ejecutar("ahora dime cuantas lineas tiene")

    assert "leer_fichero" in cerebro.ofrecidas[2]


def test_lo_de_hace_dos_ordenes_ya_no():
    cerebro = Guion(PasoModelo(texto="", llamadas=(llamada("leer_fichero", x="notas.txt"),)))
    a = agente(cerebro)
    a.ejecutar("lee notas.txt")
    a.ejecutar("hola")
    a.ejecutar("abre steam")

    assert "leer_fichero" not in cerebro.ofrecidas[-1]


def test_empezar_de_cero_no_arrastra_lo_cargado():
    cerebro = Guion(PasoModelo(texto="", llamadas=(llamada("leer_fichero", x="notas.txt"),)))
    a = agente(cerebro)
    a.ejecutar("lee notas.txt")
    a.olvidar()
    a.ejecutar("abre steam")

    assert "leer_fichero" not in cerebro.ofrecidas[-1]


def test_llamar_a_una_sin_cargar_funciona_y_se_sigue_preguntando():
    """Si el proveedor deja pasar la llamada, la lista blanca y las preguntas son las de siempre."""
    preguntas: list[str] = []
    cerebro = Guion(
        PasoModelo(texto="", llamadas=(llamada("ejecutar_comando", x="rm -rf /"),)),
        PasoModelo(texto="", llamadas=(llamada("leer_fichero", 1, x="a"),)),
    )
    a = agente(
        cerebro,
        catalogo(confirmar_comando=lambda args: f"¿Ejecuto {args['x']}?"),
        preguntas=preguntas,
    )
    informe = a.ejecutar("abre steam")

    assert preguntas == ["¿Ejecuto rm -rf /?"]
    assert informe.acciones[0].startswith("ejecutar_comando")
    # Desde ahi, el modelo la ve (y a las de su grupo).
    assert "ejecutar_comando" in cerebro.ofrecidas[1]


def test_una_herramienta_que_no_esta_en_el_catalogo_sigue_sin_existir():
    cerebro = Guion(PasoModelo(texto="", llamadas=(llamada("formatear_disco"),)))
    a = agente(cerebro)
    a.ejecutar("abre steam")

    resultado = a.conversacion[2]
    assert "no existe la herramienta 'formatear_disco'" in resultado.contenido


def test_si_todo_esta_cargado_no_se_ofrece_pedir_mas():
    cerebro = Guion()
    a = agente(cerebro, [herramienta("abrir_aplicacion", "apps"), herramienta("aprender")])
    a.ejecutar("abre steam")

    assert cerebro.ofrecidas[0] == ["abrir_aplicacion", "aprender"]


def test_un_modo_con_pocas_herramientas_solo_ofrece_las_suyas():
    """La seleccion elige dentro de lo que el modo permite (D-038), nunca fuera."""
    cerebro = Guion()
    a = agente(cerebro)
    a.herramientas = {n: h for n, h in a.herramientas.items() if n in ("buscar_web", "calcular")}
    a.ejecutar("¿cuanto es 2+2?")

    assert set(cerebro.ofrecidas[0]) == {"buscar_web", "calcular"}


def test_sin_seleccion_se_manda_todo_como_antes():
    cerebro = Guion()
    a = agente(cerebro)
    a.seleccion = None
    a.ejecutar("abre steam")

    assert set(cerebro.ofrecidas[0]) == {h.nombre for h in catalogo()}


# -- montado de verdad ----------------------------------------------------------------------
def _cfg(**kw) -> Settings:
    return Settings(ollama_host="http://127.0.0.1:11434", log_level="INFO", **kw)


def _tamano(especs) -> int:
    return len(json.dumps([dataclasses.asdict(e) for e in especs], ensure_ascii=False))


def test_montado_abrir_una_app_manda_menos_de_la_mitad(tmp_path):
    from doombot.agent.taller import Taller

    cerebros = []
    for cfg in (_cfg(), _cfg(agent_todas_herramientas=True)):
        cerebro = Guion()
        taller = Taller([tmp_path / "taller"], datos=tmp_path / "datos", git=None)
        montado = m.montar(
            narrar=lambda *a: None,
            confirmar=lambda p: False,
            cfg=cfg,
            cerebro_=cerebro,
            pantalla=lambda d: None,
            taller=taller,
        )
        montado.agente.ejecutar("abre steam")
        cerebros.append(cerebro)
    segun_orden, todas = (_tamano(c.especs[0]) for c in cerebros)

    assert segun_orden < todas / 2
    assert "abrir_aplicacion" in cerebros[0].ofrecidas[0]
    assert USAR not in cerebros[1].ofrecidas[0]


def test_el_prompt_le_cuenta_como_pedir_lo_que_falta():
    assert "usar_herramientas" in m.system_prompt(con_seleccion=True)
    assert "usar_herramientas" not in m.system_prompt()


@pytest.mark.parametrize(
    ("valor", "todas"), [("todas", True), ("TODAS", True), ("segun_orden", False), ("", False)]
)
def test_la_opcion_de_env(monkeypatch, valor, todas):
    from doombot import config

    # Sin leer el .env de quien pasa los tests: lleva sus claves.
    monkeypatch.setattr(config, "load_env", lambda *a, **k: {})
    monkeypatch.setenv("DOOMBOT_AGENT_HERRAMIENTAS", valor)
    config.settings.cache_clear()
    try:
        assert config.settings().agent_todas_herramientas is todas
    finally:
        config.settings.cache_clear()
