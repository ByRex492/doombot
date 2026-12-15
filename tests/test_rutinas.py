"""Las rutinas (D-055): ordenes guardadas que se lanzan por su nombre o a una hora."""

from __future__ import annotations

import json
from datetime import datetime, time

import pytest

from doombot.agent.memoria import Memoria
from doombot.agent.montaje import montar
from doombot.agent.rutinas import (
    GRACIA,
    Cuando,
    Rutinas,
    leer_cuando,
    leer_rutina,
    nombre_de,
    orden_de,
)
from doombot.backends.base import LlamadaHerramienta, PasoModelo
from doombot.config import Settings
from doombot.ventana.puente import Puente

# Un lunes.
LUNES_8 = datetime(2026, 12, 14, 8, 0)


def en(hora: str, dia: int = 14) -> datetime:
    h, m = map(int, hora.split(":"))
    return datetime(2026, 12, dia, h, m)


@pytest.fixture
def rutinas(tmp_path) -> Rutinas:
    return Rutinas(tmp_path / "vault" / "rutinas", tmp_path / "datos" / "rutinas.json")


def nota(rutinas: Rutinas, nombre: str, texto_: str) -> None:
    rutinas.carpeta.mkdir(parents=True, exist_ok=True)
    (rutinas.carpeta / nombre).write_text(texto_, encoding="utf-8")


BUENOS_DIAS = (
    "---\ndescription: El tiempo y lo pendiente\ncuando: lunes a viernes 08:00\nvoz: si\n---\n"
    "Dime el tiempo de hoy en Madrid.\n"
)


# -- cuando ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto_", "dias", "hora", "dicho"),
    [
        ("", set(), None, "a mano"),
        ("a mano", set(), None, "a mano"),
        ("todos los días 08:00", set(range(7)), time(8), "todos los días a las 08:00"),
        ("lunes a viernes 8:30", set(range(5)), time(8, 30), "de lunes a viernes a las 08:30"),
        ("laborables 7.45", set(range(5)), time(7, 45), "de lunes a viernes a las 07:45"),
        ("sábados y domingos 10:00", {5, 6}, time(10), "sábados y domingos a las 10:00"),
        ("fines de semana 11h", {5, 6}, time(11), "sábados y domingos a las 11:00"),
        ("lunes, miércoles y viernes 19:00", {0, 2, 4}, time(19), None),
        ("cada mañana a las 8", set(range(7)), time(8), None),
        ("a las 8 de la tarde", set(range(7)), time(20), None),
        ("every day at 7pm", set(range(7)), time(19), None),
        ("weekdays 9:15", set(range(5)), time(9, 15), None),
        ("viernes a lunes 22:00", {4, 5, 6, 0}, time(22), None),
    ],
)
def test_entiende_cuando(texto_, dias, hora, dicho):
    c = leer_cuando(texto_)
    assert (set(c.dias), c.hora) == (dias, hora)
    if dicho:
        assert str(c) == dicho
    assert leer_cuando(str(c)) == c  # lo que escribe en la nota lo vuelve a leer igual


@pytest.mark.parametrize(
    ("texto_", "motivo"),
    [
        ("mañana a las 8", "no sé programar"),  # una vez no es una rutina
        ("hoy a las 5", "no sé programar"),
        ("cada mes el día 1 a las 9", "no sé programar"),
        ("cada hora", "no sé programar"),
        ("cada 2 días a las 8", "no sé programar"),
        ("lunes", "falta la hora"),
        ("8:00 y 20:00", "solo una hora"),
        ("25:00", "no es una hora"),
    ],
)
def test_lo_que_no_sabe_programar_lo_dice(texto_, motivo):
    with pytest.raises(ValueError, match=motivo) as e:
        leer_cuando(texto_)
    assert "lunes a viernes 8:30" in str(e.value)  # y dice lo que vale


def test_la_cita_de_hoy_solo_si_hoy_toca():
    c = leer_cuando("lunes a viernes 08:00")
    assert c.cita(en("15:00")) == LUNES_8
    assert c.cita(en("15:00", dia=19)) is None  # sabado
    assert Cuando().cita(en("15:00")) is None


# -- las notas ----------------------------------------------------------------------


def test_lee_la_nota_con_cabecera_y_sin_ella(rutinas):
    nota(rutinas, "Buenos días.md", BUENOS_DIAS)
    nota(rutinas, "repaso.md", "# Repaso del día\nCuéntame qué he hecho hoy.\n")
    nota(rutinas, "README.md", "Esto no es una rutina.")
    nota(rutinas, "rota.md", "---\ncuando: cada mes\n---\nAlgo.\n")
    todas = rutinas.todas()
    assert list(todas) == ["buenos-dias", "repaso"]
    bd = todas["buenos-dias"]
    assert bd.descripcion == "El tiempo y lo pendiente" and bd.voz
    assert str(bd.cuando) == "de lunes a viernes a las 08:00"
    assert bd.instrucciones == "Dime el tiempo de hoy en Madrid."
    repaso = todas["repaso"]
    assert repaso.cuando.a_mano and repaso.descripcion == "Repaso del día" and not repaso.voz
    assert "no sé programar" in rutinas.errores["rota.md"]


def test_guardar_escribe_una_nota_que_se_lee_igual(rutinas):
    salida = rutinas.guardar(
        "Buenos días", "Dime el tiempo de hoy.", "El tiempo", "laborables 8:00", voz=True
    )
    assert salida.startswith("Rutina «buenos-dias» guardada") and "mientras D.O.O.M" in salida
    r = leer_rutina(rutinas.carpeta / "buenos-dias.md")
    assert (r.descripcion, str(r.cuando), r.voz) == (
        "El tiempo",
        "de lunes a viernes a las 08:00",
        True,
    )
    assert rutinas.guardar("buenos-dias", "Otra cosa.").startswith("Rutina «buenos-dias» cambiada")
    assert rutinas.todas()["buenos-dias"].cuando.a_mano


def test_guardar_sustituye_la_nota_aunque_tenga_otro_nombre_de_fichero(rutinas):
    nota(rutinas, "Buenos días.md", BUENOS_DIAS)
    rutinas.guardar("buenos dias", "Otra cosa.")
    assert [f.name for f in rutinas.carpeta.iterdir()] == ["buenos-dias.md"]


@pytest.mark.parametrize(
    ("args", "error"),
    [
        ({"nombre": "¿?", "instrucciones": "x"}, "nombre corto"),
        ({"nombre": "x", "instrucciones": "  "}, "faltan las instrucciones"),
        ({"nombre": "x", "instrucciones": "y", "cuando": "cada hora"}, "no sé programar"),
    ],
)
def test_lo_que_no_vale_no_se_guarda_ni_se_pregunta(rutinas, args, error):
    guardar = {h.nombre: h for h in rutinas.herramientas()}["guardar_rutina"]
    assert guardar.pregunta(args) is None  # el error vuelve al modelo sin molestar al usuario
    salida = rutinas.guardar(**args)
    assert salida.startswith("Error") and error in salida
    assert not rutinas.carpeta.exists()


def test_guardar_y_borrar_se_preguntan_siempre(rutinas):
    h = {h.nombre: h for h in rutinas.herramientas()}
    pregunta = h["guardar_rutina"].pregunta(
        {"nombre": "buenos-dias", "instrucciones": "Dime el tiempo.", "cuando": "8:00", "voz": True}
    )
    assert pregunta == (
        "Voy a guardar la rutina «buenos-dias», todos los días a las 08:00, en voz alta: "
        "«Dime el tiempo.»."
    )
    assert h["borrar_rutina"].pregunta({"nombre": "buenos-dias"}) is None  # aun no existe
    rutinas.guardar("buenos-dias", "Dime el tiempo.")
    assert "sustituye" in h["guardar_rutina"].pregunta(
        {"nombre": "Buenos días", "instrucciones": "x"}
    )
    assert h["borrar_rutina"].pregunta({"nombre": "buenos-dias"}) == (
        "Voy a borrar la rutina «buenos-dias»."
    )
    assert h["lanzar_rutina"].pregunta({"nombre": "buenos-dias"}) is None


def test_borrar(rutinas):
    rutinas.guardar("buenos-dias", "x", cuando="8:00")
    assert rutinas.borrar("Buenos días") == "Rutina «buenos-dias» borrada."
    assert rutinas.todas() == {}
    assert "buenos-dias" not in json.loads(rutinas._estado.read_text(encoding="utf-8"))
    assert rutinas.borrar("buenos-dias").startswith("Error")


def test_lanzar_devuelve_las_instrucciones(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    assert rutinas.lanzar("Buenos días").endswith("Dime el tiempo de hoy en Madrid.")
    assert rutinas.lanzar("otra") == "Error: no hay ninguna rutina «otra». Hay: buenos-dias."


def test_el_contexto_es_el_catalogo(rutinas):
    assert rutinas.contexto() == ""
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    assert rutinas.contexto().endswith(
        "- buenos-dias: El tiempo y lo pendiente (de lunes a viernes a las 08:00)"
    )


def test_nombre_de():
    assert nombre_de("Buenos días!") == "buenos-dias"
    assert nombre_de("  ") == ""


def test_la_orden_programada_avisa_de_que_no_hay_nadie(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    r = rutinas.todas()["buenos-dias"]
    programada = orden_de(r, programada=True)
    assert "puede que el usuario no este delante" in programada
    assert programada.endswith("Dime el tiempo de hoy en Madrid.")
    assert orden_de(r, programada=False).startswith("Lanza mi rutina «buenos-dias»")


# -- el reloj ---------------------------------------------------------------------------


def ids(pares) -> list[str]:
    return [r.id for r, _ in pares]


def test_se_lanza_a_su_hora_una_vez(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    assert rutinas.debidas(en("07:59")) == ([], [])  # la ve por primera vez: desde ahora
    assert ids(rutinas.debidas(en("08:00"))[0]) == ["buenos-dias"]
    # Si no se lanza (agente ocupado), sigue tocando.
    lanzar, _ = rutinas.debidas(en("08:05"))
    assert lanzar[0][1] == LUNES_8
    rutinas.hecha("buenos-dias", LUNES_8)
    assert rutinas.debidas(en("08:06")) == ([], [])
    assert ids(rutinas.debidas(en("08:00", dia=15))[0]) == ["buenos-dias"]  # el martes otra vez
    assert rutinas.debidas(en("09:00", dia=19)) == ([], [])  # el sabado no


def test_la_que_aparece_despues_de_su_hora_no_se_lanza_hoy(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    assert rutinas.debidas(en("08:30")) == ([], [])
    assert ids(rutinas.debidas(en("08:01", dia=15))[0]) == ["buenos-dias"]


def test_cambiarla_a_una_hora_que_ya_paso_no_la_lanza(rutinas):
    rutinas.debidas(en("06:00"))
    rutinas.guardar("buenos-dias", "x", cuando="08:00")  # guardada ahora, despues de las 8 de hoy
    assert rutinas.debidas(datetime.now().replace(hour=23, minute=59)) == ([], [])


def test_con_mas_de_dos_horas_de_retraso_se_salta_y_se_dice_una_vez(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    rutinas.debidas(en("07:00"))
    tarde = LUNES_8 + GRACIA + (en("00:01") - en("00:00"))
    assert ids(rutinas.debidas(tarde)[1]) == ["buenos-dias"]
    assert rutinas.debidas(tarde) == ([], [])


def test_las_de_a_mano_no_se_lanzan_solas(rutinas):
    nota(rutinas, "repaso.md", "Cuéntame qué he hecho hoy.")
    rutinas.debidas(en("00:00"))
    assert rutinas.debidas(en("23:59")) == ([], [])


def test_lo_que_se_apunta_va_a_los_datos_del_equipo_no_al_vault(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    rutinas.debidas(en("07:00"))
    rutinas.hecha("buenos-dias", LUNES_8)
    estado = json.loads(rutinas._estado.read_text(encoding="utf-8"))
    assert estado["buenos-dias"] == {
        "vista": "2026-12-14T07:00:00",
        "ultima": "2026-12-14T08:00:00",
    }
    assert [f.name for f in rutinas.carpeta.iterdir()] == ["buenos-dias.md"]


# -- con el agente ----------------------------------------------------------------------


class Guion:
    model_name = "guion"

    def __init__(self, *pasos: PasoModelo) -> None:
        self.pasos = list(pasos)
        self.vistas: list[tuple[list, list[str], str | None]] = []

    def paso(self, conversacion, herramientas, *, system=None):
        self.vistas.append((list(conversacion), [e.nombre for e in herramientas], system))
        return self.pasos.pop(0) if self.pasos else PasoModelo("Hecho.")


def usa(herramienta_: str, **argumentos) -> PasoModelo:
    return PasoModelo("", (LlamadaHerramienta(f"id-{herramienta_}", herramienta_, argumentos),))


def montado(rutinas, *pasos, si=True, todas=False):
    cerebro = Guion(*pasos)
    preguntas: list[str] = []
    m = montar(
        narrar=lambda *a: None,
        confirmar=lambda p: preguntas.append(p) or si,
        cfg=Settings(
            ollama_host="http://127.0.0.1:11434", log_level="INFO", agent_todas_herramientas=todas
        ),
        cerebro_=cerebro,
        rutinas=rutinas,
    )
    return m, cerebro, preguntas


def test_el_modelo_ve_el_catalogo_y_lanza_una_por_su_nombre(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    m, cerebro, preguntas = montado(rutinas, usa("lanzar_rutina", nombre="buenos-dias"))
    m.agente.ejecutar("buenos días")
    _, especs, system = cerebro.vistas[0]
    assert "- buenos-dias: El tiempo y lo pendiente" in system
    assert "lanzar_rutina" in especs and "guardar_rutina" not in especs  # guardar va a demanda
    resultado = cerebro.vistas[1][0][-1]
    assert resultado.contenido.endswith("Dime el tiempo de hoy en Madrid.")
    assert preguntas == []


def test_lanzarla_carga_lo_que_piden_sus_instrucciones(rutinas):
    nota(rutinas, "notas.md", "Lee el fichero README.md del proyecto notas y dime su clave.")
    m, cerebro, _ = montado(rutinas, usa("lanzar_rutina", nombre="notas"))
    m.agente.ejecutar("lanza notas")
    assert "leer_fichero" not in cerebro.vistas[0][1]
    assert "leer_fichero" in cerebro.vistas[1][1]  # sin un paso para pedirlas


def test_guardar_una_se_pregunta_y_si_dice_que_no_no_queda(rutinas):
    paso = usa(
        "guardar_rutina", nombre="buenos-dias", instrucciones="Dime el tiempo.", cuando="8:00"
    )
    m, cerebro, preguntas = montado(rutinas, paso, si=False)
    m.agente.ejecutar("cada mañana a las 8 dime el tiempo")
    assert "guardar_rutina" in cerebro.vistas[0][1]  # "cada mañana" carga el grupo
    assert preguntas and "Voy a guardar la rutina «buenos-dias»" in preguntas[0]
    assert rutinas.todas() == {}
    m, _, _ = montado(rutinas, paso, si=True, todas=True)
    m.agente.ejecutar("cada mañana a las 8 dime el tiempo")
    assert "buenos-dias" in rutinas.todas()


# -- en la ventana ----------------------------------------------------------------------


class VentanaFalsa:
    def __init__(self) -> None:
        self.eventos: list[dict] = []

    def evaluate_js(self, js: str) -> None:
        self.eventos.append(json.loads(js[js.index("DOOM.evento(") + len("DOOM.evento(") : -1]))


def puente_con(rutinas, *pasos):
    cerebro = Guion(*pasos)
    puente = Puente(lambda **kw: montar(cerebro_=cerebro, **kw), memoria=Memoria(), rutinas=rutinas)
    ventana = VentanaFalsa()
    puente._conectar(ventana)
    assert puente.iniciar()["ok"]
    return puente, cerebro, ventana


def esperar_reposo(puente) -> None:
    puente._hilo.submit(lambda: None).result(timeout=5)


def test_el_reloj_la_lanza_en_la_conversacion_y_no_la_repite(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    puente, cerebro, ventana = puente_con(rutinas, PasoModelo("Hoy hace sol."))
    try:
        puente._tic(en("07:00"))
        assert cerebro.vistas == []
        puente._tic(en("08:00"))
        esperar_reposo(puente)
        orden = cerebro.vistas[0][0][-1]
        assert "Rutina programada «buenos-dias»" in orden
        assert orden.endswith("Dime el tiempo de hoy en Madrid.")
        assert {"tipo": "tu", "texto": "⏰ Rutina «buenos-dias» (08:00)"} in puente._conv[
            "registro"
        ]
        assert {"tipo": "respuesta", "texto": "Hoy hace sol."}.items() <= next(
            e for e in puente._conv["registro"] if e["tipo"] == "respuesta"
        ).items()
        puente._tic(en("08:00"))
        esperar_reposo(puente)
        assert len(cerebro.vistas) == 1
    finally:
        puente._cerrar()
    assert puente._parar_reloj.is_set()


def test_si_el_agente_esta_ocupado_espera_al_siguiente_latido(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    puente, cerebro, _ = puente_con(rutinas)
    try:
        puente._tic(en("07:00"))
        puente._ocupado.set()
        puente._tic(en("08:00"))
        assert cerebro.vistas == []
        puente._ocupado.clear()
        puente._tic(en("08:01"))
        esperar_reposo(puente)
        assert len(cerebro.vistas) == 1
    finally:
        puente._cerrar()


def test_la_que_se_paso_se_dice_en_la_ventana(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    puente, cerebro, _ = puente_con(rutinas)
    try:
        avisos: list[str] = []
        puente._emitir = lambda tipo, **d: (
            avisos.append(d.get("texto", "")) if tipo == "aviso" else None
        )
        puente._tic(en("07:00"))
        puente._tic(en("11:00"))
        assert avisos and "«buenos-dias» de las 08:00" in avisos[0]
        assert cerebro.vistas == []
    finally:
        puente._cerrar()


def test_el_boton_de_una_rutina_y_la_lista(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    puente, cerebro, _ = puente_con(rutinas)
    try:
        assert puente.rutinas()["rutinas"] == [
            {
                "id": "buenos-dias",
                "descripcion": "El tiempo y lo pendiente",
                "cuando": "de lunes a viernes a las 08:00",
                "voz": True,
            }
        ]
        assert puente.lanzar_rutina("otra") == {
            "ok": False,
            "error": "No hay ninguna rutina «otra».",
        }
        assert puente.lanzar_rutina("Buenos días")["ok"]
        esperar_reposo(puente)
        assert cerebro.vistas[0][0][-1].startswith("Lanza mi rutina «buenos-dias»")
        assert not puente._por_voz  # con el boton no habla: el usuario esta mirando
    finally:
        puente._cerrar()


def test_el_boton_con_el_agente_ocupado_no_toca_la_voz_de_la_orden_en_curso(rutinas):
    nota(rutinas, "buenos-dias.md", BUENOS_DIAS)
    puente, _, _ = puente_con(rutinas)
    try:
        puente._ocupado.set()
        puente._por_voz = True  # una orden hablada en curso
        assert puente.lanzar_rutina("buenos-dias")["error"] == "Sigo con la orden anterior."
        assert puente._por_voz
    finally:
        puente._ocupado.clear()
        puente._cerrar()
