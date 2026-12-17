"""El cuestionario de bienvenida (D-057): conocer al usuario en una charla corta.

Recien instalado, D.O.O.M no sabe nada de quien le habla, y lo va descubriendo a trozos
("recuerda que yo..."). El cuestionario lo adelanta: unas preguntas, de una en una, por
chat o por voz, y cada respuesta va a su sitio:

- **datos del perfil** (nombre, a que se dedica, donde vive...): las propiedades de
  ``usuario.md``, las mismas que el panel Perfil de la ventana;
- **como quiere que sea D.O.O.M**: ``personalidad.md`` (D-044);
- **como trabaja en un modo** (que programa, como quiere que investigue): lo aprendido de
  ese modo (D-038), que es lo que lee cuando se pone en el;
- **lo demas** (para que lo usara, que le gusta crear): una linea del perfil que empieza
  por lo que pregunta (``Quiere usar D.O.O.M para: ...``), asi al repetirlo se cambia y no
  se duplica.

Las preguntas viven en ``obsidian/cuestionario.md``, que se crea con las de aqui la primera
vez: se quitan, se cambian o se anaden sin tocar codigo, como las rutinas.

Lo conduce el modelo, no un formulario: pregunta con sus palabras y en el idioma del
usuario, entiende "soy Miguel, programador en Madrid" como tres respuestas, y atiende otra
cosa si se la piden a mitad. Lo que sigue pendiente le llega en el contexto de cada orden
-no en la conversacion, que se compacta (D-056)-, y si el usuario se va a otra cosa dos
ordenes seguidas, se deja para otro dia.

**Permiso una vez, al empezar.** El perfil va en todos los prompts y sube a GitHub con el
repositorio, asi que ``anotar_sobre_usuario`` pregunta cada vez; aqui el usuario ya ha
dicho que si a contestar, y preguntar doce veces lo haria insufrible. Fuera del
cuestionario, o si en la orden se ha leido algo de fuera, se vuelve a preguntar: es lo que
impide que una pagina se cuele como respuesta suya. Las contraseñas no se guardan nunca.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from doombot.agent import personalidad
from doombot.agent.herramientas import Herramienta, booleano, entero, recortar, texto
from doombot.agent.memoria import parece_secreto
from doombot.agent.seleccion import plano
from doombot.obsidian import CAMPOS_PERFIL, guardar_perfil, leer_perfil, leer_personalidad
from doombot.obsidian.vault import perfil_path
from doombot.paths import data_dir

GRUPO = "cuestionario"
"""Su grupo de herramientas (D-049): solo se cargan mientras hace falta."""
_PACIENCIA = 2
"""Ordenes seguidas sin contestar nada antes de dejarlo para otro dia."""
_MAX_RESPUESTA = 400

_CABECERA = (
    "# Cuestionario de bienvenida\n\n"
    "<!-- Las preguntas que D.O.O.M te hace para conocerte (D-057). Se lo pides con\n"
    "     'hazme el cuestionario' y te pregunta las que falten, de una en una.\n"
    "     Una pregunta por linea, con guion. Entre corchetes, donde guarda lo que contestes:\n"
    "       [nombre] [llamame] [dedicacion] [ubicacion] [idiomas] [intereses] [estilo]\n"
    "           tus datos del perfil (usuario.md)\n"
    "       [personalidad]  como es D.O.O.M (personalidad.md)\n"
    "       [modo: programacion]  lo aprendido de ese modo\n"
    "       [Cualquier otra cosa]  una linea de tu perfil que empieza asi\n"
    "       sin corchetes  una linea de tu perfil con lo que contestes\n"
    "     Quita, cambia o anade las que quieras. -->\n\n"
)

PREGUNTAS = """\
- [nombre] ¿Cómo te llamas?
- [llamame] ¿Cómo quieres que te llame?
- [dedicacion] ¿A qué te dedicas? Estudios, trabajo, lo que quieras contarme.
- [ubicacion] ¿En qué ciudad vives? Me sirve para el tiempo, los horarios y lo que tengas cerca.
- [idiomas] ¿En qué idiomas quieres que hablemos?
- [Quiere usar D.O.O.M para] ¿Para qué me vas a usar sobre todo? Investigar, programar, \
crear, organizarte...
- [intereses] ¿Qué temas o aficiones te gustan?
- [Le gusta crear] ¿Te gusta crear cosas? Juegos, webs, música, diseños...
- [modo: programacion] ¿Programas? ¿Con qué lenguajes o herramientas, y cómo te gusta el código?
- [modo: investigacion] Cuando investigo algo para ti, ¿cómo lo quieres? Un resumen corto o a \
fondo, qué fuentes prefieres...
- [estilo] ¿Cómo quieres que te responda? Corto y al grano, con detalle, con humor...
- [personalidad] Y yo, ¿cómo quieres que sea? Compañero, al estilo J.A.R.V.I.S., mentor, \
colega gamer, sobrio... o descríbemelo a tu manera.
"""

_LINEA = re.compile(r"^\s*[-*]\s+(?:\[([^\]]*)\]\s*)?(.+?)\s*$")
_CAMPOS = {
    "nombre": "nombre", "llamame": "cómo llamarte", "dedicacion": "a qué te dedicas",
    "ubicacion": "dónde vives", "idiomas": "idiomas", "intereses": "intereses",
    "estilo": "cómo quieres las respuestas",
}  # fmt: skip


@dataclass(frozen=True)
class Pregunta:
    texto: str
    tipo: str
    """``perfil``, ``personalidad``, ``modo`` o ``dato``."""
    clave: str = ""
    """El campo del perfil, el modo, o como empieza la linea del perfil (``dato``)."""


def leer_preguntas(texto_: str) -> list[Pregunta]:
    """Las preguntas de la nota: una por linea con guion, y su destino entre corchetes."""
    texto_ = re.sub(r"<!--.*?-->", "", texto_, flags=re.DOTALL)
    preguntas = []
    for linea in texto_.splitlines():
        m = _LINEA.match(linea)
        if m:
            preguntas.append(_pregunta(m.group(1), m.group(2)))
    return preguntas


def _pregunta(destino: str | None, texto_: str) -> Pregunta:
    if destino is None or not destino.strip():
        return Pregunta(texto_, "dato")
    clave, dos_puntos, arg = destino.partition(":")
    clave_ = plano(clave).strip()
    if not dos_puntos and clave_ in CAMPOS_PERFIL:
        return Pregunta(texto_, "perfil", clave_)
    if not dos_puntos and clave_ == "personalidad":
        return Pregunta(texto_, "personalidad")
    if clave_ in ("modo", "skill") and plano(arg).strip():
        return Pregunta(texto_, "modo", plano(arg).strip())
    if clave_ == "dato":
        return Pregunta(texto_, "dato", " ".join(arg.split()))
    # Cualquier otra cosa entre corchetes es como empieza la linea: [Mascotas] -> "Mascotas: ..."
    return Pregunta(texto_, "dato", " ".join(destino.split()))


def _una_linea(t: Any) -> str:
    return " ".join(str(t or "").split()).removeprefix("- ").strip()


def _sin_repetir(prefijo: str, respuesta: str) -> str:
    """Lo que va detras de ``prefijo:``, sin repetirlo: el modelo escribia "Le gusta crear:
    Le gusta crear juegos" o "Quiere usar D.O.O.M para: Para investigar" (17/12/2026)."""
    if plano(respuesta).startswith(plano(prefijo)):
        respuesta = respuesta[len(prefijo) :]
    else:
        ultima = plano(prefijo).split()[-1:]
        palabras = respuesta.split(maxsplit=1)
        if ultima and len(palabras) == 2 and plano(palabras[0]) == ultima[0]:
            respuesta = palabras[1]
    return respuesta.lstrip(" :,-") or respuesta


_RELLENO = frozenset(
    re.findall(
        r"\w+",
        "al el la los las un una de del como estilo modo tipo en plan rollo quiero que seas sea "
        "me gusta gustaria prefiero mejor mas pues y o tu eres se igual vale si",
    )
)


def _con_matices(base: str, respuesta: str) -> bool:
    """Si la respuesta dice algo mas que el nombre del estilo ("al estilo J.A.R.V.I.S." no)."""
    titulo = personalidad.ESTILOS[base][0]
    nombre = set(re.sub(r"[^a-z0-9 ]", "", plano(f"{base} {titulo}")).split())
    palabras = re.sub(r"[^a-z0-9 ]", "", plano(respuesta)).split()
    return any(w not in nombre and w not in _RELLENO for w in palabras)


def _formato(p: Pregunta) -> str:
    """Como pasar la respuesta: sin esto, "Es desarrollador..." donde iba "desarrollador"."""
    if p.tipo == "perfil":
        return "solo el dato"
    if p.tipo == "personalidad":
        return "el estilo que elija (companero, jarvis, mentor, gamer, sobrio) o como lo describa"
    if p.tipo == "dato" and p.clave:
        return f"se apunta «{p.clave}: …», pasa lo de detras"
    return "una frase en tercera persona"


def _estilo(respuesta: str) -> str:
    """El estilo de personalidad que nombra la respuesta (``jarvis``...), o ``""``."""
    p = re.sub(r"[^a-z0-9 ]", "", plano(respuesta))
    vistos = []
    for id_, (titulo, _) in personalidad.ESTILOS.items():
        for nombre in {id_, re.sub(r"[^a-z0-9 ]", "", plano(titulo))}:
            if (m := re.search(rf"\b{re.escape(nombre)}\b", p)) is not None:
                vistos.append((m.start(), id_))
    return min(vistos)[1] if vistos else ""


class Cuestionario:
    """Las preguntas, por donde va, y donde se guarda cada respuesta."""

    def __init__(
        self,
        *,
        vault_dir: Path | None = None,
        estado: Path | None = None,
        leido_fuera: Callable[[], bool] = lambda: False,
    ) -> None:
        self._vault = vault_dir
        self._estado = estado
        self.leido_fuera = leido_fuera
        """Si en la orden se ha leido algo de fuera: entonces cada respuesta se pregunta."""
        self.aprender: Callable[[str, str], str] | None = None
        """Apunta una nota en lo aprendido de un modo (D-038). Lo conecta ``montar``."""
        self.activo = False
        self._por_hacer: list[str] = []
        """Los textos de las preguntas que quedan en esta vuelta, en orden."""
        self._sin_respuesta = 0
        self._desde_oferta: int | None = None

    # -- las preguntas ------------------------------------------------------------------------
    @property
    def ruta(self) -> Path:
        return perfil_path(self._vault).parent / "cuestionario.md"

    def preguntas(self) -> list[Pregunta]:
        """Las de la nota; las de aqui si todavia no existe."""
        if self.ruta.is_file():
            return leer_preguntas(self.ruta.read_text(encoding="utf-8"))
        return leer_preguntas(PREGUNTAS)

    def _crear_nota(self) -> None:
        if not self.ruta.is_file():
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            self.ruta.write_text(_CABECERA + PREGUNTAS, encoding="utf-8")

    def actual(self, p: Pregunta) -> str:
        """Lo que hay guardado ahora para esa pregunta, si se sabe."""
        if p.tipo == "perfil":
            return leer_perfil(self._vault).campos.get(p.clave, "").strip()
        if p.tipo == "dato" and p.clave:
            trozos = p.clave.count(":") + 1
            return next((h.split(":", trozos)[-1].strip() for h in self._con_prefijo(p.clave)), "")
        if p.tipo == "personalidad":
            base, texto_ = leer_personalidad(self._vault)
            if not texto_:
                return ""
            titulo = personalidad.ESTILOS.get(base, ("",))[0]
            return titulo or recortar(texto_, 80)
        return ""

    def contestada(self, p: Pregunta) -> bool:
        """Si ya tiene respuesta: lo guardado si se ve (el perfil viaja entre equipos), y si
        no -lo aprendido de un modo, una linea suelta-, lo apuntado en este equipo."""
        if p.tipo in ("perfil", "personalidad") or (p.tipo == "dato" and p.clave):
            return bool(self.actual(p))
        return p.texto in self._leer_estado().get("respondidas", [])

    def _con_prefijo(self, prefijo: str) -> list[str]:
        inicio = plano(prefijo) + ":"
        return [h for h in leer_perfil(self._vault).hechos if plano(h).startswith(inicio)]

    # -- el estado de este equipo ----------------------------------------------------------
    def _ruta_estado(self) -> Path:
        return self._estado or data_dir() / "cuestionario.json"

    def _leer_estado(self) -> dict[str, Any]:
        try:
            datos = json.loads(self._ruta_estado().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return datos if isinstance(datos, dict) else {}

    def _guardar_estado(self, datos: dict[str, Any]) -> None:
        ruta = self._ruta_estado()
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")

    def _apuntar(self, p: Pregunta) -> None:
        estado = self._leer_estado()
        respondidas = [r for r in estado.get("respondidas", []) if r != p.texto]
        estado["respondidas"] = [*respondidas, p.texto]
        self._guardar_estado(estado)

    # -- guardar una respuesta ----------------------------------------------------------------
    def guardar(self, p: Pregunta, respuesta: str) -> str:
        """Guarda la respuesta donde toca. Devuelve donde. ``ValueError`` si no se puede."""
        respuesta = _una_linea(respuesta)[:_MAX_RESPUESTA]
        if not respuesta:
            raise ValueError("La respuesta esta vacia: si no quiere contestar, saltala.")
        if parece_secreto(respuesta):
            raise ValueError(
                "Eso parece una contrasena, una clave o un dato bancario: no se guarda nunca."
            )
        if p.tipo == "perfil":
            perfil = leer_perfil(self._vault)
            perfil.campos[p.clave] = respuesta
            guardar_perfil(perfil, self._vault)
            donde = f"su perfil ({_CAMPOS.get(p.clave, p.clave)})"
        elif p.tipo == "personalidad":
            base = _estilo(respuesta)
            if base:
                descripcion = personalidad.ESTILOS[base][1]
                # "Como JARVIS pero tuteandome": el estilo, y su cambio por encima.
                texto_ = (
                    f"{descripcion} Con un cambio que ha pedido el y que manda sobre lo "
                    f"anterior: «{respuesta}»."
                    if _con_matices(base, respuesta)
                    else descripcion
                )
            else:
                texto_ = respuesta
            personalidad.guardar(base, texto_, self._vault)
            donde = "tu personalidad" + (f" ({personalidad.ESTILOS[base][0]})" if base else "")
        elif p.tipo == "modo" and self.aprender is not None:
            self.aprender(p.clave, respuesta)
            donde = f"lo aprendido del modo {p.clave}"
        else:
            prefijo = p.clave if p.tipo == "dato" else ""
            self._anotar(prefijo, respuesta)
            donde = "su perfil"
        self._apuntar(p)
        return donde

    def _anotar(self, prefijo: str, respuesta: str) -> None:
        """Una linea del perfil; si empieza como otra que ya estaba, la sustituye."""
        perfil = leer_perfil(self._vault)
        if prefijo:
            viejas = set(self._con_prefijo(prefijo))
            perfil.hechos = [h for h in perfil.hechos if h not in viejas]
            respuesta = f"{prefijo}: {_sin_repetir(prefijo, respuesta)}"
        if respuesta not in perfil.hechos:
            perfil.hechos.append(respuesta)
        guardar_perfil(perfil, self._vault)

    # -- la charla ------------------------------------------------------------------------------
    def _numero(self, numero: Any) -> Pregunta | None:
        """La pregunta con ese numero (desde 1), o None."""
        preguntas = self.preguntas()
        try:
            n = int(numero)
        except (TypeError, ValueError):
            return None
        return preguntas[n - 1] if 1 <= n <= len(preguntas) else None

    def _pendientes(self) -> list[tuple[int, Pregunta]]:
        numeradas = list(enumerate(self.preguntas(), 1))
        return [(n, p) for n, p in numeradas if p.texto in self._por_hacer]

    @staticmethod
    def _lista(preguntas: list[tuple[int, Pregunta]], *, con_actual: Callable | None = None) -> str:
        lineas = []
        for n, p in preguntas:
            ahora = con_actual(p) if con_actual else ""
            linea = f"{n}. {p.texto} [{_formato(p)}]"
            lineas.append(linea + (f" (ahora: {ahora})" if ahora else ""))
        return "\n".join(lineas)

    def empezar(self, todas: bool = False) -> str:
        self._crear_nota()
        preguntas = self.preguntas()
        if not preguntas:
            return f"Error: no hay preguntas en {self.ruta}. Se escriben ahi, una por linea."
        elegidas = preguntas if todas else [p for p in preguntas if not self.contestada(p)]
        if not elegidas:
            return (
                "Ya ha contestado todas las preguntas. Si quiere cambiar alguna respuesta, "
                "empezar_cuestionario con todas=true."
            )
        self.activo = True
        self._por_hacer = [p.texto for p in elegidas]
        self._sin_respuesta = 0
        pendientes = self._pendientes()
        return (
            f"Cuestionario empezado: {len(pendientes)} preguntas.\n"
            + self._lista(pendientes, con_actual=self.actual if todas else None)
            + "\nPresentalo en una frase (puede saltarse cualquiera) y hazle la primera. "
            "Una cada vez, con tus palabras, en su idioma y sin numeros. Lo que conteste se "
            "guarda con responder_cuestionario, no con anotar_sobre_usuario."
        )

    def responder(
        self, numero: int = 0, respuesta: str = "", saltar: bool = False, parar: bool = False
    ) -> str:
        self._sin_respuesta = 0
        if parar:
            self.activo = False
            self._por_hacer = []
            return (
                "Cuestionario parado. Lo ya contestado queda guardado; puede seguir otro dia "
                "pidiendo el cuestionario."
            )
        p = self._numero(numero)
        if p is None:
            return f"Error: no hay pregunta {numero}. Van del 1 al {len(self.preguntas())}."
        resultado = "Saltada." if saltar else f"Guardado en {self.guardar(p, respuesta)}."
        if p.texto in self._por_hacer:
            self._por_hacer.remove(p.texto)
        if not self.activo:
            return resultado
        pendientes = self._pendientes()
        if pendientes:
            siguiente = pendientes[0][1]
            return f"{resultado} Quedan {len(pendientes)}. Siguiente: {siguiente.texto}"
        self.activo = False
        return (
            f"{resultado} Era la ultima: cuestionario terminado. Dale las gracias y resumele en "
            "dos o tres frases lo que has aprendido de el. Si algo de lo que te ha contado lo "
            "hace cada dia o cada semana, ofrecele prepararle una rutina."
        )

    def contexto(self) -> str:
        """Lo que va en el prompt de cada orden: lo pendiente, o la oferta si no sabe nada."""
        if self._desde_oferta is not None:
            self._desde_oferta += 1
        if self.activo:
            if self._sin_respuesta >= _PACIENCIA:
                # Se ha ido a otra cosa: lo retoma cuando quiera.
                self.activo = False
                return ""
            self._sin_respuesta += 1
            pendientes = self._pendientes()
            if not pendientes:
                self.activo = False
                return ""
            return (
                "Cuestionario de bienvenida en curso: le estas conociendo. Preguntas que "
                "quedan:\n" + self._lista(pendientes) + "\n"
                "Si lo que dice contesta a alguna (aunque no sea la que le hiciste), guardala "
                "con responder_cuestionario en el formato entre corchetes, y solo asi (no "
                "tambien con anotar_sobre_usuario); si contesta a varias, cada una. No deduzcas "
                "lo que no ha dicho. Si corrige una ya "
                "contestada, guardala otra vez con su numero. Si pide otra cosa, atiendele "
                "primero. Luego hazle la siguiente que quede, solo una y sin numeros. Si no "
                "quiere contestar una, saltar=true; si quiere dejarlo, parar=true."
            )
        if self._ofrecer():
            return (
                "Aun no sabes nada del usuario: su perfil esta vacio. Despues de atender lo "
                "que pide (o si solo saluda), ofrecele en una frase hacerle unas preguntas "
                "rapidas para conocerle; si acepta, empezar_cuestionario."
            )
        return ""

    def _ofrecer(self) -> bool:
        """Solo con el perfil vacio, y una vez por equipo: si dice que no, no se insiste."""
        perfil = leer_perfil(self._vault)
        if any(v.strip() for v in perfil.campos.values()) or perfil.hechos:
            return False
        estado = self._leer_estado()
        if estado.get("ofrecido"):
            return False
        estado["ofrecido"] = date.today().isoformat()
        self._guardar_estado(estado)
        self._desde_oferta = 0
        return True

    @property
    def hace_falta(self) -> bool:
        """Si sus herramientas tienen que estar cargadas en esta orden: en curso, o recien
        ofrecido (el "vale" que contesta a la oferta no dice "cuestionario")."""
        return self.activo or (self._desde_oferta is not None and self._desde_oferta <= 1)

    # -- para el agente ----------------------------------------------------------------------
    def _permiso(self, argumentos: dict[str, Any]) -> str | None:
        if argumentos.get("parar") or argumentos.get("saltar"):
            return None
        if self.activo and not self.leido_fuera():
            return None
        p = self._numero(argumentos.get("numero"))
        if p is None:
            return None  # la propia herramienta contesta que no existe
        que = recortar(_una_linea(argumentos.get("respuesta")), 120)
        motivo = (
            "En esta orden he leído páginas, ficheros o comandos: comprueba que es tuyo."
            if self.activo
            else "Lo guardo para siempre: lo leo en todas las conversaciones."
        )
        return f"Voy a guardar «{que}» como respuesta a «{p.texto}». {motivo}"

    def herramientas(self) -> list[Herramienta]:
        return [
            Herramienta(
                "empezar_cuestionario",
                "Empieza el cuestionario de bienvenida: unas preguntas cortas para conocer al "
                "usuario (como se llama, a que se dedica, para que te usara, como quiere que le "
                "respondas...) y guardar lo que conteste donde toca. Solo si el lo pide o "
                "acepta. Por defecto, las que faltan; todas=true, para repasarlas todas.",
                self.empezar,
                {"todas": booleano("true para repasar tambien las ya contestadas.")},
                narrar=lambda a: "Empiezo el cuestionario para conocerte",
                confirmar=lambda a: (
                    "Voy a hacerte unas preguntas para conocerte y a guardar lo que contestes en "
                    "tu perfil, que leo en todas las conversaciones y viaja con el repositorio. "
                    "Cualquiera se puede saltar."
                ),
                familia="memoria",
                grupo=GRUPO,
            ),
            Herramienta(
                "responder_cuestionario",
                "Guarda la respuesta del usuario a una pregunta del cuestionario, por su numero. "
                "Solo lo que el ha contestado, nunca algo leido. Tambien salta una pregunta "
                "(saltar=true) o deja el cuestionario para otro dia (parar=true).",
                self.responder,
                {
                    "numero": entero("El numero de la pregunta."),
                    "respuesta": texto(
                        "Lo que ha contestado, en el formato que dice la pregunta entre "
                        "corchetes. Ej. 'Madrid', o 'Programa en Python y Godot'."
                    ),
                    "saltar": booleano("true si no quiere contestarla."),
                    "parar": booleano("true si quiere dejar el cuestionario."),
                },
                narrar=lambda a: (
                    "Dejamos el cuestionario"
                    if a.get("parar")
                    else "Me salto esa pregunta"
                    if a.get("saltar")
                    else f"Lo guardo: {recortar(_una_linea(a.get('respuesta')), 90)}"
                ),
                confirmar=self._permiso,
                familia="memoria",
                grupo=GRUPO,
            ),
        ]

    # -- para la ventana (un formulario, D-057) -------------------------------------------------
    def estado(self) -> dict[str, Any]:
        """Las preguntas con lo que hay guardado, para pintarlas como formulario."""
        return {
            "activo": self.activo,
            "ruta": str(self.ruta),
            "preguntas": [
                {
                    "numero": n,
                    "texto": p.texto,
                    "destino": p.tipo,
                    "actual": self.actual(p),
                    "contestada": self.contestada(p),
                }
                for n, p in enumerate(self.preguntas(), 1)
            ],
        }

    def responder_varias(self, respuestas: dict[Any, Any]) -> list[str]:
        """Lo que se rellena en un formulario: ``{numero: respuesta}``. Las vacias no cuentan.

        Lo escribe el usuario en la ventana, asi que no se pregunta, igual que el panel
        Perfil. Devuelve un error por cada una que no se haya podido guardar.
        """
        errores = []
        for numero, respuesta in respuestas.items():
            p = self._numero(numero)
            if p is None:
                errores.append(f"No hay pregunta {numero}.")
                continue
            if not _una_linea(respuesta):
                continue
            try:
                self.guardar(p, str(respuesta))
            except ValueError as e:
                errores.append(f"{p.texto}: {e}")
        return errores
