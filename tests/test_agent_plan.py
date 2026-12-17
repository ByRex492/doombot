"""La lista de pasos de una tarea larga (D-054): se apunta, se ve, y alarga el limite."""

from __future__ import annotations

import pytest

from doombot.agent.bucle import Agente
from doombot.agent.herramientas import Herramienta, texto
from doombot.agent.montaje import montar
from doombot.agent.plan import Plan
from doombot.backends.base import Aviso, LlamadaHerramienta, PasoModelo
from doombot.config import Settings


class Guion:
    """Devuelve los pasos que se le dan y guarda el prompt de cada uno; luego, "Listo."."""

    model_name = "guion"

    def __init__(self, *pasos: PasoModelo) -> None:
        self.pasos = list(pasos)
        self.prompts: list[str | None] = []
        self.especs: list[list[str]] = []
        self.avisos: list[str] = []
        """Los avisos del final de cada consulta (D-056), juntos."""

    def paso(self, conversacion, herramientas, *, system=None):
        self.prompts.append(system)
        self.avisos.append("\n".join(m for m in conversacion if isinstance(m, Aviso)))
        self.especs.append([e.nombre for e in herramientas])
        return self.pasos.pop(0) if self.pasos else PasoModelo("Listo.")


def usa(nombre: str, **argumentos) -> PasoModelo:
    return PasoModelo("", [LlamadaHerramienta(f"id-{nombre}", nombre, argumentos)])


def apuntar(*pasos: str) -> PasoModelo:
    return usa("plan", pasos="\n".join(f"{i}. {p}" for i, p in enumerate(pasos, 1)))


def hecho(n: int) -> PasoModelo:
    return usa("plan", hecho=n)


ECO = usa("eco", msg="x")


def agente(*pasos: PasoModelo, **kwargs) -> tuple[Agente, Guion, list, list]:
    eco = Herramienta("eco", "repite", lambda msg: f"eco: {msg}", {"msg": texto("que")})
    plan = Plan()
    cerebro = Guion(*pasos)
    narrado: list[tuple[str, str]] = []
    eventos: list[tuple[str, dict]] = []
    a = Agente(
        cerebro,
        [eco, plan.herramienta()],
        narrar=lambda t, x: narrado.append((t, x)),
        confirmar=lambda p: True,
        **kwargs,
    )
    a.plan = plan
    a.observar = lambda e, d: eventos.append((e, d))
    return a, cerebro, narrado, eventos


# -- el plan por si solo ----------------------------------------------------------


def test_apunta_los_pasos_sin_las_vinetas_que_pone_el_modelo():
    plan = Plan()
    salida = plan.apuntar("1. Crear el proyecto\n2) Escribir main.py\n- Probarlo\n\n[ ] Contarlo")
    assert plan.pasos == ["Crear el proyecto", "Escribir main.py", "Probarlo", "Contarlo"]
    assert salida == "Plan apuntado: 4 pasos. Siguiente: 1. Crear el proyecto"
    assert plan.activo and plan.marcas == 0


def test_en_una_sola_linea_parte_por_punto_y_coma():
    plan = Plan()
    plan.apuntar("abrir; escribir ;probar")
    assert plan.pasos == ["abrir", "escribir", "probar"]


def test_no_apunta_mas_de_quince():
    plan = Plan()
    plan.apuntar("\n".join(f"paso {i}" for i in range(30)))
    assert len(plan.pasos) == 15


def test_marca_cuenta_y_dice_el_siguiente_hasta_acabar():
    plan = Plan()
    plan.apuntar("a\nb\nc")
    assert plan.apuntar(hecho=1) == "Paso 1 hecho (1 de 3). Siguiente: 2. b"
    # Fuera de orden tambien vale: el siguiente es el primero que falta.
    assert plan.apuntar(hecho=3) == "Paso 3 hecho (2 de 3). Siguiente: 2. b"
    assert plan.apuntar(hecho="2").startswith("Paso 2 hecho (3 de 3). Plan completo")
    assert not plan.activo and plan.siguiente() is None and plan.marcas == 3


def test_marcar_dos_veces_el_mismo_no_cuenta_como_avanzar():
    plan = Plan()
    plan.apuntar("a\nb")
    plan.apuntar(hecho=1)
    plan.apuntar(hecho=1)
    assert plan.marcas == 1


def test_apuntar_y_marcar_a_la_vez_y_varios_de_golpe():
    plan = Plan()
    assert plan.apuntar("a\nb\nc", hecho=[1, 2]).startswith("Plan apuntado: 3 pasos. Paso 1")
    assert plan.hechos == {0, 1} and plan.marcas == 2


@pytest.mark.parametrize(
    ("pasos", "hecho_", "error"),
    [
        ("", 1, "no hay plan"),
        ("a\nb", 3, "no hay paso 3; el plan tiene 2"),
        ("", None, "pasa pasos="),
    ],
)
def test_lo_que_no_se_puede_se_le_dice(pasos, hecho_, error):
    plan = Plan()
    if pasos:
        plan.apuntar(pasos)
    salida = plan.apuntar(hecho=hecho_)
    assert salida.startswith("Error") and error in salida


def test_como_se_ve():
    plan = Plan()
    plan.nueva_orden("hazme una agenda")
    plan.apuntar("Crear el proyecto\nEscribir agenda.py\nProbarlo")
    plan.apuntar(hecho=1)
    assert plan.lista() == "Plan 1/3 · ✓ Crear el proyecto · ▸ Escribir agenda.py · Probarlo"
    modelo = plan.para_el_modelo()
    assert "«hazme una agenda»" in modelo
    assert "[x] 1. Crear el proyecto" in modelo
    assert "[ ] 2. Escribir agenda.py  <- siguiente" in modelo
    assert "plan(hecho=N)" in modelo
    assert plan.estado() == {
        "pasos": [
            {"texto": "Crear el proyecto", "hecho": True},
            {"texto": "Escribir agenda.py", "hecho": False},
            {"texto": "Probarlo", "hecho": False},
        ],
        "siguiente": 1,
    }


def test_un_plan_a_medias_sigue_en_la_orden_siguiente_y_uno_acabado_no():
    plan = Plan()
    plan.apuntar("a\nb")
    plan.apuntar(hecho=1)
    plan.nueva_orden("sigue")
    assert plan.pasos == ["a", "b"]
    plan.apuntar(hecho=2)
    plan.nueva_orden("otra cosa")
    assert plan.pasos == [] and plan.lista() == "Sin plan."


# -- el plan en el bucle ----------------------------------------------------------


def test_el_plan_va_al_final_de_la_consulta_y_no_cambia_el_prompt():
    # D-056: el prompt de la orden no cambia al marcar pasos, para que la cache del
    # proveedor siga valiendo; el plan va en un aviso al final, que no se guarda.
    a, cerebro, _, _ = agente(apuntar("a", "b"), hecho(1), hecho(2))
    a.ejecutar("haz algo largo")
    assert len(set(cerebro.prompts)) == 1 and "Plan en curso" not in (cerebro.prompts[0] or "")
    assert cerebro.avisos[0] == ""
    assert cerebro.avisos[1].startswith("[D.O.O.M] Plan en curso")
    assert "[ ] 1. a  <- siguiente" in cerebro.avisos[1]
    assert "[x] 1. a" in cerebro.avisos[2] and "[ ] 2. b  <- siguiente" in cerebro.avisos[2]
    assert cerebro.avisos[3] == ""  # plan acabado: ya no va
    assert not any(isinstance(m, Aviso) for m in a.conversacion)


def test_mientras_avanza_el_limite_no_corta():
    pasos = [apuntar("a", "b", "c"), ECO, hecho(1), ECO, ECO, hecho(2), ECO, ECO, hecho(3)]
    a, _, _, _ = agente(*pasos, max_pasos=3, techo=50)
    informe = a.ejecutar("haz algo largo")
    # Sin plan se habria cortado en el paso 3; con el, acaba en el 10.
    assert informe.completo and informe.respuesta == "Listo." and informe.pasos == 10


def test_sin_avanzar_el_plan_corta_y_dice_por_donde_va():
    a, _, _, _ = agente(apuntar("a", "b"), *[ECO] * 10, max_pasos=3, techo=50)
    informe = a.ejecutar("haz algo largo")
    assert not informe.completo and informe.pasos == 3
    assert informe.respuesta == (
        "Llevo 3 pasos sin acabar ningun paso del plan. Va asi: Plan 0/2 · ▸ a · b. "
        "Dime si sigo o como quieres que lo haga."
    )


def test_avanzando_tampoco_pasa_del_techo():
    pasos = [apuntar("a", "b", "c", "d", "e"), hecho(1), ECO, hecho(2), ECO, hecho(3)]
    a, _, _, _ = agente(*pasos, max_pasos=2, techo=5)
    informe = a.ejecutar("haz algo largo")
    assert not informe.completo and informe.pasos == 5
    assert informe.respuesta.startswith("He llegado al maximo de 5 pasos por orden. Va asi:")


def test_el_techo_por_defecto_es_el_triple_del_limite():
    pasos = [apuntar(*"abcdefghij")] + [hecho(n) for n in range(1, 11)]
    a, _, _, _ = agente(*pasos, max_pasos=2)
    assert a.ejecutar("haz algo largo").pasos == 6


def test_cada_cambio_del_plan_se_narra_y_va_a_la_ventana():
    a, _, narrado, eventos = agente(apuntar("a", "b"), hecho(1))
    a.ejecutar("haz algo largo")
    comentarios = [x for t, x in narrado if t == "comentario"]
    assert comentarios == ["Plan 0/2 · ▸ a · b", "Plan 1/2 · ✓ a · ▸ b"]
    planes = [d for e, d in eventos if e == "plan"]
    assert [p["siguiente"] for p in planes] == [0, 1]


def test_un_error_del_plan_no_se_narra_como_lista():
    a, _, narrado, eventos = agente(hecho(1))
    a.ejecutar("haz algo")
    assert ("comentario", "Sin plan.") not in narrado
    assert not [e for e, _ in eventos if e == "plan"]


def test_sigue_continua_el_plan_y_olvidar_lo_borra():
    a, cerebro, _, _ = agente(apuntar("a", "b"), hecho(1), PasoModelo("Paro aqui."), hecho(2))
    a.ejecutar("haz algo largo")
    a.ejecutar("sigue")
    assert "[x] 1. a" in cerebro.avisos[3]
    a.olvidar()
    assert a.plan.pasos == []


def test_sin_plan_el_limite_es_el_de_siempre():
    eco = Herramienta("eco", "repite", lambda msg: msg, {"msg": texto("que")})
    a = Agente(Guion(*[ECO] * 10), [eco], narrar=lambda *x: None, confirmar=bool, max_pasos=3)
    informe = a.ejecutar("dale")
    assert informe.pasos == 3 and "limite de 3 pasos" in informe.respuesta


# -- montado ----------------------------------------------------------------------


@pytest.mark.parametrize("todas", [True, False])
def test_montado_el_plan_esta_y_se_manda_siempre(todas):
    cerebro = Guion(apuntar("a", "b"))
    m = montar(
        narrar=lambda *a: None,
        confirmar=lambda p: True,
        cfg=Settings(
            ollama_host="http://127.0.0.1:11434", log_level="INFO", agent_todas_herramientas=todas
        ),
        cerebro_=cerebro,
    )
    assert isinstance(m.agente.plan, Plan) and "plan" in m.agente.herramientas
    m.agente.ejecutar("hazme una agenda en python y pruebala")
    assert all("plan" in especs for especs in cerebro.especs)
    assert m.agente.plan.pasos == ["a", "b"]
    assert "apunta antes los pasos con plan" in (cerebro.prompts[0] or "")
