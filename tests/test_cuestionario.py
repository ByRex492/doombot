"""El cuestionario de bienvenida (D-057): preguntas, destinos y la charla.

Ni el perfil ni los datos reales: cada prueba con su vault y su ``cuestionario.json``
en ``tmp_path`` (y ``conftest.py`` aparta los de verdad igualmente).
"""

from __future__ import annotations

import pytest

from doombot.agent import personalidad
from doombot.agent.cuestionario import Cuestionario, leer_preguntas
from doombot.agent.memoria import Memoria
from doombot.agent.montaje import montar
from doombot.backends.base import LlamadaHerramienta, PasoModelo
from doombot.config import Settings
from doombot.obsidian import leer_perfil, leer_personalidad


@pytest.fixture
def vault(tmp_path):
    return tmp_path / "vault"


@pytest.fixture
def c(tmp_path, vault) -> Cuestionario:
    return Cuestionario(vault_dir=vault, estado=tmp_path / "c.json")


def numero(c: Cuestionario, clave: str) -> int:
    """El numero de la pregunta con ese destino, como lo ve el modelo."""
    return next(n for n, p in enumerate(c.preguntas(), 1) if p.clave == clave or p.tipo == clave)


# -- las preguntas ----------------------------------------------------------------------
def test_lee_el_destino_de_cada_pregunta():
    preguntas = leer_preguntas(
        "# Cuestionario\n"
        "<!-- [nombre] esto es un comentario\n- [nombre] tampoco cuenta -->\n"
        "- [nombre] ¿Cómo te llamas?\n"
        "- [Ubicación] ¿Dónde vives?\n"
        "- [personalidad] ¿Cómo quieres que sea?\n"
        "- [modo: Programación] ¿Programas?\n"
        "- [dato: Tiene mascotas] ¿Tienes mascotas?\n"
        "- [Su equipo] ¿Qué ordenador usas?\n"
        "* ¿Algo más?\n"
        "Esto no es una pregunta.\n"
    )
    assert [(p.tipo, p.clave) for p in preguntas] == [
        ("perfil", "nombre"),
        ("perfil", "ubicacion"),
        ("personalidad", ""),
        ("modo", "programacion"),
        ("dato", "Tiene mascotas"),
        ("dato", "Su equipo"),
        ("dato", ""),
    ]
    assert preguntas[0].texto == "¿Cómo te llamas?"


def test_sin_nota_usa_las_de_serie_y_al_empezar_la_crea(c):
    assert not c.ruta.exists()
    de_serie = c.preguntas()
    assert len(de_serie) >= 10 and de_serie[0].clave == "nombre"

    c.empezar()

    assert c.ruta.is_file() and c.preguntas() == de_serie


def test_las_preguntas_de_la_nota_mandan(c):
    c.ruta.parent.mkdir(parents=True)
    c.ruta.write_text("- [Mascotas] ¿Tienes mascotas?\n", encoding="utf-8")

    assert "1. ¿Tienes mascotas? [se apunta «Mascotas: …»" in c.empezar()


def test_una_nota_sin_preguntas_lo_dice(c):
    c.ruta.parent.mkdir(parents=True)
    c.ruta.write_text("Nada por aqui.\n", encoding="utf-8")

    assert c.empezar().startswith("Error: no hay preguntas")
    assert not c.activo


# -- donde va cada respuesta ---------------------------------------------------------------
def test_un_dato_del_perfil_va_a_su_propiedad(c, vault):
    c.responder(numero(c, "ubicacion"), "Madrid")
    assert leer_perfil(vault).campos["ubicacion"] == "Madrid"


def test_una_linea_del_perfil_se_cambia_y_no_se_duplica(c, vault):
    n = numero(c, "Quiere usar D.O.O.M para")
    c.responder(n, "investigar")
    c.responder(n, "programar juegos")

    assert leer_perfil(vault).hechos == ["Quiere usar D.O.O.M para: programar juegos"]
    assert c.actual(c.preguntas()[n - 1]) == "programar juegos"


@pytest.mark.parametrize(
    "respuesta",
    ["Le gusta crear: juegos en Godot", "le gusta crear juegos en Godot", "juegos en Godot"],
)
def test_no_repite_el_principio_de_la_linea(c, vault, respuesta):
    c.responder(numero(c, "Le gusta crear"), respuesta)
    assert leer_perfil(vault).hechos == ["Le gusta crear: juegos en Godot"]


def test_ni_la_ultima_palabra_del_principio(c, vault):
    c.responder(numero(c, "Quiere usar D.O.O.M para"), "Para investigar y programar")
    assert leer_perfil(vault).hechos == ["Quiere usar D.O.O.M para: investigar y programar"]


def test_lo_de_un_modo_va_a_lo_aprendido_de_ese_modo(c, vault):
    apuntado = []
    c.aprender = lambda ambito, nota: apuntado.append((ambito, nota)) or nota

    salida = c.responder(numero(c, "programacion"), "Programa en Python y Godot")

    assert apuntado == [("programacion", "Programa en Python y Godot")]
    assert "modo programacion" in salida
    assert leer_perfil(vault).hechos == []


def test_sin_modos_lo_de_un_modo_va_al_perfil(c, vault):
    c.responder(numero(c, "programacion"), "Programa en Python")
    assert leer_perfil(vault).hechos == ["Programa en Python"]


@pytest.mark.parametrize(
    ("respuesta", "base", "extra"),
    [
        ("jarvis", "jarvis", False),
        ("Al estilo J.A.R.V.I.S.", "jarvis", False),
        ("colega gamer", "gamer", False),
        ("Como J.A.R.V.I.S. pero tuteándome y sin llamarme señor", "jarvis", True),
        ("como JARVIS pero tuteándome", "jarvis", True),  # tal cual lo dijo en el banco
        ("Borde pero cariñoso, como un hermano mayor", "propia", True),
    ],
)
def test_la_personalidad_parte_del_estilo_que_nombra(c, vault, respuesta, base, extra):
    c.responder(numero(c, "personalidad"), respuesta)

    guardada, texto_ = leer_personalidad(vault)
    assert guardada == base
    if base != "propia":
        assert texto_.startswith(personalidad.ESTILOS[base][1])
    assert (respuesta in texto_) is extra


def test_ni_secretos_ni_respuestas_vacias(c, vault):
    with pytest.raises(ValueError, match="contrasena"):
        c.responder(numero(c, "nombre"), "Miguel, y mi contraseña es hunter22")
    with pytest.raises(ValueError, match="vacia"):
        c.responder(numero(c, "nombre"), "   ")
    assert leer_perfil(vault).campos == {}


def test_un_numero_que_no_existe(c):
    assert c.responder(0, "x").startswith("Error: no hay pregunta 0")
    assert c.responder(99, "x").startswith("Error: no hay pregunta 99")
    assert c.responder("tres", "x").startswith("Error")


# -- la charla ---------------------------------------------------------------------------
def test_pregunta_solo_lo_que_falta(c, vault):
    c.responder(numero(c, "nombre"), "Miguel")
    c.responder(numero(c, "programacion"), "Programa en Python")

    salida = c.empezar()

    assert c.activo
    assert "¿Cómo te llamas?" not in salida and "¿Programas?" not in salida
    assert "¿Cómo quieres que te llame?" in salida


def test_con_todas_repasa_y_ensena_lo_guardado(c):
    c.responder(numero(c, "nombre"), "Miguel")

    salida = c.empezar(todas=True)

    assert "¿Cómo te llamas? [solo el dato] (ahora: Miguel)" in salida


def test_si_ya_esta_todo_contestado_lo_dice(c):
    c.ruta.parent.mkdir(parents=True)
    c.ruta.write_text("- [nombre] ¿Cómo te llamas?\n", encoding="utf-8")
    c.responder(1, "Miguel")

    assert c.empezar().startswith("Ya ha contestado todas")
    assert not c.activo


def test_de_una_en_una_hasta_el_final(c, vault):
    c.ruta.parent.mkdir(parents=True)
    c.ruta.write_text(
        "- [nombre] ¿Cómo te llamas?\n- [idiomas] ¿Idiomas?\n- [Mascotas] ¿Mascotas?\n",
        encoding="utf-8",
    )
    c.empezar()

    # Si contesta antes a otra, la siguiente sigue siendo la primera que quede.
    assert "Quedan 2. Siguiente: ¿Cómo te llamas?" in c.responder(2, "español e inglés")
    assert "Saltada. Quedan 1. Siguiente: ¿Mascotas?" in c.responder(1, saltar=True)
    final = c.responder(3, "Dos gatos")

    assert "cuestionario terminado" in final and "rutina" in final
    assert not c.activo
    assert leer_perfil(vault).campos == {"idiomas": "español e inglés"}
    assert leer_perfil(vault).hechos == ["Mascotas: Dos gatos"]


def test_parar_lo_deja_para_otro_dia(c):
    c.empezar()
    c.responder(numero(c, "nombre"), "Miguel")

    assert "parado" in c.responder(parar=True)
    assert not c.activo and c.contexto() == ""
    # Al volver, sigue por donde iba.
    assert "¿Cómo te llamas?" not in c.empezar()


def test_mientras_esta_en_curso_el_contexto_dice_lo_que_queda(c):
    c.empezar()
    c.responder(numero(c, "nombre"), "Miguel")

    contexto = c.contexto()

    assert "Cuestionario de bienvenida en curso" in contexto
    assert "2. ¿Cómo quieres que te llame?" in contexto
    assert "¿Cómo te llamas?" not in contexto
    assert "responder_cuestionario" in contexto


def test_si_se_va_a_otra_cosa_se_deja(c):
    c.empezar()
    assert c.contexto() and c.contexto()  # dos ordenes sin contestar: aun sigue
    assert c.contexto() == "" and not c.activo


def test_contestar_le_devuelve_la_paciencia(c):
    c.empezar()
    for _ in range(5):
        assert c.contexto()
        c.responder(numero(c, "nombre"), "Miguel")
    assert c.activo


# -- la oferta ---------------------------------------------------------------------------
def test_con_el_perfil_vacio_lo_ofrece_una_sola_vez(c, tmp_path):
    assert "ofrecele" in c.contexto()
    assert c.contexto() == ""
    # Ni otro dia: queda apuntado en este equipo.
    otro = Cuestionario(vault_dir=c._vault, estado=tmp_path / "c.json")
    assert otro.contexto() == ""


def test_con_algo_en_el_perfil_no_lo_ofrece(c):
    c.responder(numero(c, "nombre"), "Miguel")
    assert c.contexto() == ""


def test_hace_falta_en_curso_y_justo_despues_de_ofrecerlo(c):
    assert not c.hace_falta
    c.contexto()  # lo ofrece
    assert c.hace_falta
    c.contexto()  # el "vale" que contesta
    assert c.hace_falta
    c.contexto()
    assert not c.hace_falta
    c.empezar()
    assert c.hace_falta


# -- el permiso ---------------------------------------------------------------------------
def herramienta(c: Cuestionario, nombre: str):
    return next(h for h in c.herramientas() if h.nombre == nombre)


def test_empezar_se_pregunta_siempre(c):
    assert "perfil" in herramienta(c, "empezar_cuestionario").pregunta({})


def test_en_curso_cada_respuesta_va_sin_preguntar(c):
    responder = herramienta(c, "responder_cuestionario")
    c.empezar()
    assert responder.pregunta({"numero": 1, "respuesta": "Miguel"}) is None


def test_se_pregunta_fuera_del_cuestionario_o_tras_leer_algo_de_fuera(c):
    responder = herramienta(c, "responder_cuestionario")
    assert "«Miguel»" in responder.pregunta({"numero": 1, "respuesta": "Miguel"})

    c.empezar()
    c.leido_fuera = lambda: True
    assert "comprueba" in responder.pregunta({"numero": 1, "respuesta": "Miguel"})
    # Saltar o parar no guardan nada.
    assert responder.pregunta({"numero": 1, "saltar": True}) is None
    assert responder.pregunta({"parar": True}) is None


# -- para la ventana -----------------------------------------------------------------------
def test_el_formulario_ve_lo_guardado_y_guarda_lo_rellenado(c, vault):
    c.responder(numero(c, "nombre"), "Miguel")
    estado = c.estado()
    primera = estado["preguntas"][0]
    assert primera == {
        "numero": 1,
        "texto": "¿Cómo te llamas?",
        "destino": "perfil",
        "actual": "Miguel",
        "contestada": True,
    }

    errores = c.responder_varias({"4": "Madrid", 5: "", 99: "x", "1": "la clave del wifi es 1234"})

    assert leer_perfil(vault).campos == {"nombre": "Miguel", "ubicacion": "Madrid"}
    assert errores[0] == "No hay pregunta 99."
    assert "contrasena" in errores[1]


# -- con el agente ------------------------------------------------------------------------
class Guion:
    """Un cerebro que sigue un guion y apunta, en cada paso, el prompt y lo que ve."""

    model_name = "guion"

    def __init__(self, *pasos: PasoModelo) -> None:
        self.pasos = list(pasos)
        self.prompts: list[str] = []
        self.vistas: list[set[str]] = []

    def paso(self, conversacion, herramientas, *, system=None):
        self.prompts.append(system or "")
        self.vistas.append({h.nombre for h in herramientas})
        return self.pasos.pop(0)


def llamada(nombre: str, **argumentos) -> PasoModelo:
    return PasoModelo("", [LlamadaHerramienta(f"id-{nombre}", nombre, argumentos)])


def test_de_la_oferta_al_perfil_con_el_agente(tmp_path, vault):
    memoria = Memoria(vault_dir=vault, motivo="sin recuerdos")
    memoria.cuestionario._estado = tmp_path / "c.json"
    preguntas: list[str] = []
    cerebro = Guion(
        PasoModelo("Hola. ¿Te hago unas preguntas para conocerte?"),
        llamada("empezar_cuestionario"),
        PasoModelo("¿Cómo te llamas?"),
        llamada("responder_cuestionario", numero=1, respuesta="Miguel"),
        llamada("responder_cuestionario", numero=4, respuesta="Madrid"),
        PasoModelo("¿Cómo quieres que te llame?"),
        PasoModelo("Las 5 en punto."),
        PasoModelo("Lo que quieras."),
        PasoModelo("Vale."),
    )
    m = montar(
        narrar=lambda *a: None,
        confirmar=lambda p: preguntas.append(p) or True,
        cerebro_=cerebro,
        memoria=memoria,
        cfg=Settings(ollama_host="http://127.0.0.1:11434", log_level="INFO"),
    )

    m.agente.ejecutar("hola")  # perfil vacio: lo ofrece, con sus herramientas a mano
    assert "ofrecele" in cerebro.prompts[0]
    assert "empezar_cuestionario" in cerebro.vistas[0]

    m.agente.ejecutar("vale")  # no dice "cuestionario", pero acaba de ofrecerlo
    assert "empezar_cuestionario" in cerebro.vistas[1]
    assert len(preguntas) == 1 and "perfil" in preguntas[0]

    m.agente.ejecutar("Soy Miguel, de Madrid")
    assert "Cuestionario de bienvenida en curso" in cerebro.prompts[3]
    assert len(preguntas) == 1  # en curso, cada respuesta va sin preguntar
    campos = leer_perfil(vault).campos
    assert campos == {"nombre": "Miguel", "ubicacion": "Madrid"}

    # Se va a otra cosa: dos ordenes despues, ni contexto ni herramientas del cuestionario.
    m.agente.ejecutar("que hora es")
    assert "Se llama Miguel" in cerebro.prompts[-1]  # el perfil, desde la orden siguiente
    m.agente.ejecutar("y que dia")
    assert "en curso" in cerebro.prompts[-1]
    m.agente.ejecutar("gracias")
    assert "en curso" not in cerebro.prompts[-1]
    assert "responder_cuestionario" not in cerebro.vistas[-1]


def test_lo_de_un_modo_va_a_lo_aprendido_del_agente_montado(tmp_path, vault):
    memoria = Memoria(vault_dir=vault, motivo="sin recuerdos")
    memoria.cuestionario._estado = tmp_path / "c.json"
    m = montar(narrar=lambda *a: None, confirmar=lambda p: True, cerebro_=Guion(), memoria=memoria)
    c = memoria.cuestionario

    c.responder(numero(c, "programacion"), "Programa en Python con type hints")
    c.ruta.parent.mkdir(parents=True, exist_ok=True)
    c.ruta.write_text("- [modo: no-existe] ¿Algo?\n", encoding="utf-8")
    c.responder(1, "Le gusta el cafe")

    if "programacion" in m.modos.skills:
        assert m.modos.notas.leer("programacion")[-1].endswith("Programa en Python con type hints")
    # Un modo que no existe va a lo aprendido en general, que el modo global si lee.
    assert m.modos.notas.leer("global")[-1].endswith("Le gusta el cafe")
