"""El bucle del agente: pensar, actuar, observar, hasta terminar (D-033).

No sabe que modelo hay detras ni que herramientas existen: recibe un
``ToolCaller`` y una lista de ``Herramienta``, y es lo unico que usa. Tampoco
sabe si la salida es una consola, la voz o el HUD: cuenta lo que hace por
``narrar`` y pide permiso por ``confirmar``, que inyecta quien lo monta.

Las salvaguardas viven aqui, no en cada herramienta, para que una
herramienta nueva no pueda saltarselas por olvido:

- **lista blanca**: el modelo solo puede invocar lo que esta en el catalogo;
- **confirmacion**: lo irreversible se pregunta antes, y una negativa se le
  devuelve al modelo como resultado para que no insista;
- **limite de pasos**: un modelo que se enreda no gira para siempre. Con un
  plan que avanza (D-054), el limite cuenta desde el ultimo paso hecho, hasta
  un techo por orden;
- **contexto acotado**: cada salida se trunca, y las antiguas se enmascaran
  (capa4-investigacion.md, punto 4);
- **herramientas a demanda**: si hay ``seleccion``, el modelo ve solo las que
  encajan con la orden (D-049). La lista blanca sigue siendo el catalogo
  entero, y una llamada a una que no veia pasa por las mismas preguntas;
- **escudo**: si hay ``escudo``, lo leido de fuera no da ordenes (D-050). Con
  algo de fuera a la vista se pregunta mas, y lo que trae ordenes escondidas
  se le senala al usuario y al modelo;
- **lo anunciado se hace**: si el modelo acaba con "voy a..." sin llamar a
  nada, se le devuelve una vez para que lo haga o diga por que no (D-052);
- **carpeta de trabajo**: si hay ``rutas``, lo relativo va al proyecto en el
  que se trabaja, antes de preguntar nada (D-053): permisos, escudo y
  herramienta ven la misma ruta.

Y al final, el repaso (D-039): si hay quien lo haga, otro modelo revisa la
respuesta antes de darla.
"""

from __future__ import annotations

import dataclasses
import difflib
import re
import unicodedata
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from doombot.agent.herramientas import Herramienta, recortar, truncar
from doombot.backends.base import (
    Aviso,
    BackendError,
    EspecHerramienta,
    LlamadaHerramienta,
    MensajeAgente,
    Omitido,
    PasoModelo,
    ResultadoHerramienta,
    ToolCaller,
)

# Lo que se cuenta, para que quien muestre la narracion elija el formato:
#   comentario  lo que dice el modelo entre accion y accion
#   accion      lo que va a hacer una herramienta, antes de hacerlo
#   resultado   como salio, en una linea
#   error       la herramienta fallo o no se autorizo
#   aviso       algo que conviene saber y no es un fallo (un modelo sin cuota,
#               y la cadena sigue con otro)
Narrador = Callable[[str, str], None]

# El modelo que anuncia lo que va a hacer y acaba ahi, sin llamar a nada: "Voy a
# borrar el fichero." El usuario oye que se va a hacer y no se hace. Fue el fallo
# mas repetido de Gemini Flash-Lite en el banco (D-052). Se mira el principio de
# la primera frase y de la ultima, sin tildes: un "voy a" en medio de una
# explicacion no es un anuncio.
_ANUNCIO = re.compile(
    r"^(?:(?:vale|ok|okay|de acuerdo|perfecto|claro|entendido|genial|bien|sure|alright)"
    r"[,.!]*\s+)?(?:ahora\s+|primero\s+|enseguida\s+|now\s+|first\s+)?"
    r"(?:(?:te\s+|lo\s+|la\s+|los\s+|las\s+)?voy\s+a\b|procedo\s+a\b|paso\s+a\b|"
    r"me\s+pongo\s+a\b|dejame\b|a\s+continuacion\b|"
    r"i'?ll\b|i\s+will\b|let\s+me\b|i'?m\s+going\s+to\b|i\s+am\s+going\s+to\b)"
)
# "Guardo ahora mismo la rutina", sin guardarla (D-055, con Gemini): un verbo de hacer en
# presente y un "ahora". Los dos: "ahora mismo hace 15 grados" es una respuesta, no esto.
_HAGO = (
    r"(?:te\s+|lo\s+|la\s+|los\s+|las\s+|me\s+|se\s+)?(?:guardo|apunto|anoto|abro|cierro|"
    r"lanzo|pongo|hago|escribo|borro|elimino|programo|preparo|compruebo|reviso|ejecuto|"
    r"instalo|descargo|cambio|configuro|activo|desactivo|envio|mando|busco|miro|leo|creo\s+(?!que))"
)
_YA = r"(?:ahora\s+mismo|ahora|enseguida|en\s+seguida|ya\s+mismo|en\s+un\s+momento|de\s+inmediato)"
_HAGO_YA = re.compile(
    r"^(?:(?:vale|ok|okay|de acuerdo|perfecto|claro|entendido|genial|bien)[,.!]*\s+)?"
    rf"(?:{_HAGO}\s*(?:\S+\s+){{0,3}}?{_YA}\b|{_YA}\s+{_HAGO})"
)
_FRASES = re.compile(r"(?<=[.!…])\s+")
A_MEDIAS = "(Esta orden se quedo sin terminar.)"
EMPUJON = (
    "[D.O.O.M] Has dicho lo que vas a hacer, pero no has llamado a ninguna herramienta, "
    "y el usuario sigue esperando. Si hay que hacerlo, hazlo ahora con la herramienta que "
    "toque{pedir}. Si no puedes o no debes, explicale por que en vez de anunciarlo."
)


def anuncia(texto: str) -> bool:
    """Si una respuesta final es en realidad un "voy a hacer X" que no se hizo."""
    descompuesto = unicodedata.normalize("NFD", texto.strip().lower())
    plano = "".join(c for c in descompuesto if not unicodedata.combining(c)).replace("’", "'")
    if not plano or plano.endswith("?"):
        return False  # una pregunta al usuario no es un anuncio
    frases = [f.lstrip("¡¿*_\"'- ") for f in _FRASES.split(plano) if f.strip()]
    return any(_ANUNCIO.match(f) or _HAGO_YA.match(f) for f in {frases[0], frases[-1]})


class Repasador(Protocol):
    """Quien repasa la respuesta final (``agent/refinado.py``).

    ``consultado`` son los resultados de herramientas de esta tarea, como
    ``(nombre, contenido)``: lo que el corrector usa para comprobar datos.
    """

    def merece(self, respuesta: str, consultado: Sequence[tuple[str, str]]) -> bool: ...

    def __call__(
        self, tarea: str, respuesta: str, consultado: Sequence[tuple[str, str]]
    ) -> tuple[str, str]: ...


class Selector(Protocol):
    """Que herramientas ve el modelo en cada paso (``agent/seleccion.py``, D-049)."""

    def nueva_orden(self, orden: str, usadas_antes: Sequence[Herramienta]) -> Collection[str]: ...

    def especs(self, herramientas: Mapping[str, Herramienta]) -> list[EspecHerramienta]: ...

    def propia(self, herramientas: Mapping[str, Herramienta]) -> Herramienta:
        """La herramienta con la que el modelo pide las que no ve."""
        ...

    def usada(self, herramienta: Herramienta) -> None: ...


class Pasos(Protocol):
    """La lista de pasos de una tarea larga (``agent/plan.py``, D-054)."""

    nombre: str
    marcas: int

    @property
    def activo(self) -> bool: ...

    def nueva_orden(self, tarea: str) -> None: ...

    def olvidar(self) -> None: ...

    def lista(self) -> str: ...

    def para_el_modelo(self) -> str: ...

    def estado(self) -> dict[str, Any]: ...


class Rutas(Protocol):
    """Quien resuelve las rutas del modelo (``agent/taller.py``, D-053)."""

    def normalizar(self, herramienta: Herramienta, argumentos: dict[str, Any]) -> dict[str, Any]:
        """Los argumentos con sus rutas resueltas, antes de preguntar o ejecutar nada."""
        ...

    def olvidar(self) -> None: ...


class Guardia(Protocol):
    """Lo que se lee de fuera no da ordenes (``agent/escudo.py``, D-050)."""

    def situacion(self, leidos: Sequence[tuple[Herramienta, dict[str, Any], str]]) -> Any:
        """Lo de fuera entre lo que el modelo tiene a la vista. Falso: nada."""
        ...

    def preguntar(
        self,
        h: Herramienta,
        args: dict[str, Any],
        pregunta: str | None,
        situacion: Any,
        orden: str = "",
    ) -> str | None: ...

    def leido(self, h: Herramienta, args: dict[str, Any], salida: str) -> Any:
        """Si lo leido trae ordenes escondidas: algo con ``aviso`` y ``nota``. Si no, None."""
        ...


NEGADA = (
    "El usuario NO ha autorizado esta accion y no se ha ejecutado. No la repitas: "
    "busca otra forma o pregunta que prefiere."
)


@dataclass
class Informe:
    """Como acabo una tarea."""

    respuesta: str
    acciones: list[str] = field(default_factory=list)
    pasos: int = 0
    completo: bool = True


class Agente:
    def __init__(
        self,
        cerebro: ToolCaller,
        herramientas: Sequence[Herramienta],
        *,
        narrar: Narrador,
        confirmar: Callable[[str], bool],
        system: str | None = None,
        revisar: Callable[[str, str], str] | None = None,
        repasar: Repasador | None = None,
        max_pasos: int = 20,
        techo: int | None = None,
        # Con las capas gratuitas el limite es de tokens por minuto (Groq: unos
        # 8.000): cada paso reenvia todo, asi que lo leido se recorta mas.
        max_resultado: int = 3500,
        ventana: int = 3,
        ordenes_enteras: int = 2,
    ) -> None:
        self.cerebro = cerebro
        self.herramientas = {h.nombre: h for h in herramientas}
        self.narrar = narrar
        self.confirmar = confirmar
        # Segunda opinion antes de lo irreversible (D-034): otro modelo lee la
        # orden y la accion propuesta y dice si encajan. No decide: su
        # opinion acompana a la pregunta, y quien decide sigue siendo el usuario.
        self.revisar = revisar
        self.repasar = repasar
        # Sin selector, el modelo ve todas las herramientas en cada paso.
        self.seleccion: Selector | None = None
        # Sin escudo, lo leido de fuera no cambia que se pregunta (D-050).
        self.escudo: Guardia | None = None
        # Sin rutas, cada herramienta resuelve las suyas contra la carpeta personal (D-053).
        self.rutas: Rutas | None = None
        # Sin plan, el limite son max_pasos por orden, avance o no (D-054).
        self.plan: Pasos | None = None
        # Los argumentos ya resueltos de cada llamada, por identidad: la conversacion guarda
        # los del modelo (son los que el proveedor espera ver), y el escudo necesita estos.
        self._resueltos: dict[int, dict[str, Any]] = {}
        self._tarea = ""
        # Para interfaces que quieren mas que texto -la esfera de la ventana
        # cambia de modo segun la herramienta-: ("pensando", {"paso": n}) antes
        # de cada consulta al modelo, ("herramienta", {"nombre", "familia"})
        # antes de ejecutar una. La consola no lo necesita y lo deja a None.
        self.observar: Callable[[str, dict[str, Any]], None] | None = None
        self._parar = False
        self.system = system
        # Lo que se anade al prompt en cada orden, segun la orden (D-043): el
        # perfil del usuario y los recuerdos que vengan a cuento. Va aparte de
        # ``system`` porque los modos lo reescriben entero (D-038), y porque
        # depende de lo que se pide: no se guarda en la conversacion.
        self.contexto: Callable[[str], str] | None = None
        # Al acabar cada orden, con lo pedido y como acabo: el diario del taller
        # (D-045) apunta ahi que se hizo. Si falla, la orden ya esta hecha.
        self.al_terminar: Callable[[str, Informe], None] | None = None
        self._inicio = 0
        self._max_pasos = max_pasos
        # Con un plan que avanza se sigue, pero no sin fin: cada paso reenvia la
        # conversacion entera, y la cuota gratuita es de tokens por dia.
        self._techo = techo or max_pasos * 3
        self._max_resultado = max_resultado
        self._ventana = ventana
        # Las ordenes anteriores a estas van al modelo con lo que se pidio y lo que se
        # contesto, sin los pasos de en medio (D-056).
        self._ordenes_enteras = ordenes_enteras
        # La conversacion sobrevive entre tareas, como una sesion de Claude
        # Code: "ahora cierralo" necesita saber que se abrio antes.
        self.conversacion: list[MensajeAgente] = []

    def olvidar(self) -> None:
        """Empieza de cero: otra tarea sin nada de lo anterior."""
        self.conversacion.clear()
        self._resueltos.clear()
        if self.rutas is not None:
            self.rutas.olvidar()
        if self.plan is not None:
            self.plan.olvidar()

    def parar(self) -> None:
        """Pide que la tarea en curso termine en cuanto acabe el paso actual.

        Para interfaces sin Ctrl+C. No corta una herramienta a medias -un
        fichero a medio escribir es peor que esperar un segundo-: se para entre
        paso y paso.
        """
        self._parar = True

    # -- el bucle ---------------------------------------------------------------
    def ejecutar(self, tarea: str) -> Informe:
        informe = self._ejecutar(tarea)
        if self.al_terminar is not None:
            try:
                self.al_terminar(tarea, informe)
            except Exception as e:  # noqa: BLE001 - ver al_terminar
                self.narrar("aviso", f"no he podido apuntarlo: {recortar(str(e), 140)}")
        return informe

    def _ejecutar(self, tarea: str) -> Informe:
        self._tarea = tarea
        self._parar = False
        self.conversacion.append(tarea)
        inicio = self._inicio = len(self.conversacion)
        informe = Informe(respuesta="")
        if self.seleccion is not None:
            self.seleccion.nueva_orden(tarea, self._usadas_antes(inicio))
        # Despues de la seleccion: el contexto puede cargar un grupo (el cuestionario, D-057).
        system = self._prompt(tarea)
        if self.plan is not None:
            self.plan.nueva_orden(tarea)
        # El anuncio y el empujon van solo en la siguiente consulta: no se guardan, para
        # que nada que lea la conversacion tome el empujon por una orden del usuario.
        empujon: list[MensajeAgente] = []
        empujado = False
        # El limite cuenta desde el ultimo paso del plan que se marco hecho (D-054).
        desde = 0
        marcas = self.plan.marcas if self.plan is not None else 0

        n = 0
        while n - desde < self._max_pasos and n < self._techo:
            if self._parar:
                return self._parado(informe)
            self._avisar("pensando", {"paso": n + 1})
            # El prompt es el mismo en toda la orden: lo que cambia de un paso a otro va
            # al final, para que el principio de la consulta se pueda cachear (D-056).
            paso = self.cerebro.paso(
                self._vista() + empujon + self._avisos(), self._especs(), system=system
            )
            empujon = []
            n += 1
            informe.pasos += 1

            if not paso.llamadas and not empujado and anuncia(paso.texto):
                empujado = True
                self.narrar("comentario", paso.texto)
                pedir = " (si no la ves, pidela con usar_herramientas)" if self.seleccion else ""
                empujon = [paso, Aviso(EMPUJON.format(pedir=pedir))]
                continue
            self.conversacion.append(paso)

            if not paso.llamadas:
                informe.respuesta = self._repasar(paso, inicio)
                return informe
            if paso.texto:
                self.narrar("comentario", paso.texto)

            pendientes = list(paso.llamadas)
            try:
                while pendientes:
                    if self._parar:
                        raise KeyboardInterrupt
                    llamada = pendientes[0]
                    contenido = self._atender(llamada, informe)
                    self.conversacion.append(
                        ResultadoHerramienta(llamada.id, llamada.nombre, contenido)
                    )
                    pendientes.pop(0)
            except KeyboardInterrupt:
                # Una llamada sin resultado deja la conversacion invalida para
                # la API de Anthropic: se cierran todas antes de salir.
                for llamada in pendientes:
                    self.conversacion.append(
                        ResultadoHerramienta(
                            llamada.id, llamada.nombre, "Interrumpido por el usuario."
                        )
                    )
                if self._parar:
                    return self._parado(informe)
                raise
            if self.plan is not None and self.plan.marcas > marcas:
                marcas, desde = self.plan.marcas, n

        informe.completo = False
        informe.respuesta = self._al_limite(n, desde)
        return informe

    def _al_limite(self, n: int, desde: int) -> str:
        sigo = "Dime si sigo o como quieres que lo haga."
        if self.plan is None or not self.plan.activo:
            return f"He llegado al limite de {n} pasos sin terminar. {sigo}"
        if n >= self._techo:
            motivo = f"He llegado al maximo de {self._techo} pasos por orden"
        else:
            motivo = f"Llevo {n - desde} pasos sin acabar ningun paso del plan"
        return f"{motivo}. Va asi: {self.plan.lista()}. {sigo}"

    def _avisos(self) -> list[MensajeAgente]:
        """Lo que va al final de esta consulta y no se guarda: el plan, si queda algo por hacer.

        Iba en el prompt del sistema, y cambiaba cada vez que se marcaba un paso: todo lo
        que venia detras -la conversacion entera- dejaba de servir de la cache del
        proveedor (D-056). Al final de la consulta, solo cambia lo ultimo.
        """
        if self.plan is None or not self.plan.activo:
            return []
        return [Aviso(f"[D.O.O.M] {self.plan.para_el_modelo()}")]

    def usadas(self) -> list[str]:
        """Las herramientas que ya han dado resultado en la orden en curso, en orden."""
        return [
            m.nombre
            for m in self.conversacion[self._inicio :]
            if isinstance(m, ResultadoHerramienta)
        ]

    def ha_usado(self, familias: Collection[str], *, salvo: Collection[str] = ()) -> bool:
        """Si en la orden en curso ya ha dado resultado alguna herramienta de esas familias.

        ``salvo``: nombres que no cuentan aunque sean de la familia (abrir una
        pagina en el navegador del usuario no trae nada de vuelta).
        """
        return any(
            (h := self.herramientas.get(n)) is not None and h.familia in familias and n not in salvo
            for n in self.usadas()
        )

    def de_fuera(self) -> Any:
        """Lo de fuera que el modelo tiene a la vista, segun el escudo. Falso: nada (o sin escudo).

        Cuenta lo de esta orden y lo de las anteriores que aun no se enmascara: el
        modelo lo sigue leyendo, y "vale, hazlo" puede referirse a ello.
        """
        if self.escudo is None:
            return False
        return self.escudo.situacion(self._a_la_vista())

    # -- interno ----------------------------------------------------------------
    def _a_la_vista(self) -> list[tuple[Herramienta, dict[str, Any], str]]:
        """Los resultados que el modelo ve enteros, con su herramienta y sus argumentos."""
        indices = [
            i for i, m in enumerate(self.conversacion) if isinstance(m, ResultadoHerramienta)
        ]
        visibles = {*indices[max(0, len(indices) - self._ventana) :]}
        visibles |= {i for i in indices if i >= self._inicio}
        visibles -= self._compactado()[0]
        catalogo = self._catalogo()
        llamadas: dict[str, LlamadaHerramienta] = {}
        leidos = []
        for i, m in enumerate(self.conversacion):
            if isinstance(m, PasoModelo):
                llamadas = {ll.id: ll for ll in m.llamadas}
            elif isinstance(m, ResultadoHerramienta) and i in visibles:
                h = self._resolver(m.nombre, catalogo)
                ll = llamadas.get(m.id)
                if h is not None:
                    args = self._resueltos.get(id(ll)) if ll else None
                    if args is None:
                        args = dict(ll.argumentos) if ll else {}
                    leidos.append((h, args, m.contenido))
        return leidos

    @staticmethod
    def _resolver(nombre: str, catalogo: Mapping[str, Herramienta]) -> Herramienta | None:
        """La herramienta que queria el modelo: la del nombre, o una casi igual."""
        if nombre in catalogo:
            return catalogo[nombre]
        # Un nombre casi igual al de una herramienta real ("clickar" por "clicar") es un
        # despiste del modelo, no otra peticion.
        parecidas = difflib.get_close_matches(nombre, catalogo, n=1, cutoff=0.8)
        return catalogo[parecidas[0]] if parecidas else None

    def _especs(self) -> list[EspecHerramienta]:
        if self.seleccion is None:
            return [h.espec() for h in self.herramientas.values()]
        return self.seleccion.especs(self.herramientas)

    def _catalogo(self) -> dict[str, Herramienta]:
        """Lo que el modelo puede invocar: sus herramientas, y la de pedir mas si hay selector."""
        if self.seleccion is None:
            return self.herramientas
        propia = self.seleccion.propia(self.herramientas)
        return {**self.herramientas, propia.nombre: propia}

    def _usadas_antes(self, inicio: int) -> list[Herramienta]:
        """Las herramientas que dieron resultado en la orden anterior a la de ``inicio``."""
        previos = self.conversacion[: inicio - 1]
        desde = max((i for i, m in enumerate(previos) if isinstance(m, str)), default=-1)
        return [
            h
            for m in previos[desde + 1 :]
            if isinstance(m, ResultadoHerramienta) and (h := self.herramientas.get(m.nombre))
        ]

    def _prompt(self, tarea: str) -> str | None:
        """El prompt de esta orden: el de siempre, mas lo que aporte ``contexto``.

        Si el contexto falla -la memoria no abre, el modelo de embeddings no
        carga-, la orden sigue sin el: no saber de que se acuerda no es motivo
        para no hacer lo que se pide.
        """
        if self.contexto is None:
            return self.system
        try:
            extra = self.contexto(tarea)
        except Exception as e:  # noqa: BLE001 - ver arriba
            self.narrar("aviso", f"sin memoria en esta orden: {recortar(str(e), 140)}")
            extra = ""
        return "\n\n".join(p for p in (self.system, extra) if p) or None

    def _avisar(self, evento: str, datos: dict[str, Any]) -> None:
        if self.observar is not None:
            self.observar(evento, datos)

    def _parado(self, informe: Informe) -> Informe:
        self._parar = False
        informe.completo = False
        informe.respuesta = "Parado. Dime como sigo."
        return informe

    def _repasar(self, paso: PasoModelo, inicio: int) -> str:
        """La respuesta final, repasada por otro modelo si lo merece (D-039).

        Si el repaso falla, se da el borrador: un corrector caido no puede
        dejar al usuario sin la respuesta que ya estaba hecha.
        """
        if self.repasar is None:
            return paso.texto
        consultado = [
            (m.nombre, m.contenido)
            for m in self.conversacion[inicio:]
            if isinstance(m, ResultadoHerramienta)
        ]
        if not self.repasar.merece(paso.texto, consultado):
            return paso.texto
        self.narrar("comentario", "Repaso la respuesta con otro modelo")
        self._avisar("pensando", {"paso": 0, "texto": "repasando la respuesta…"})
        try:
            texto, nota = self.repasar(self._tarea, paso.texto, consultado)
        except BackendError as e:
            self.narrar("error", f"sin repaso: {recortar(str(e), 140)}")
            return paso.texto
        self.narrar("resultado", f"Respuesta repasada: {nota}")
        if texto != paso.texto:
            # Lo que queda en la conversacion es lo que leyo el usuario: "y eso
            # de antes..." se refiere a la respuesta corregida, no al borrador.
            self.conversacion[-1] = dataclasses.replace(paso, texto=texto)
        return texto

    def _atender(self, llamada: LlamadaHerramienta, informe: Informe) -> str:
        catalogo = self._catalogo()
        herramienta = self._resolver(llamada.nombre, catalogo)
        if herramienta is not None and herramienta.nombre != llamada.nombre:
            self.narrar("comentario", f"«{llamada.nombre}» no existe: uso «{herramienta.nombre}»")
        if herramienta is None:
            self.narrar("error", f"el modelo pidio una herramienta que no existe: {llamada.nombre}")
            return (
                f"Error: no existe la herramienta {llamada.nombre!r}. "
                f"Disponibles: {', '.join(sorted(catalogo))}."
            )

        argumentos: dict[str, Any] = dict(llamada.argumentos)
        faltan = [r for r in herramienta.requeridos if argumentos.get(r) in (None, "")]
        if faltan:
            return f"Error: faltan argumentos obligatorios: {', '.join(faltan)}."
        if self.rutas is not None:
            argumentos = self.rutas.normalizar(herramienta, argumentos)
            self._resueltos[id(llamada)] = argumentos

        try:
            pregunta = herramienta.pregunta(argumentos)
        except Exception as e:  # noqa: BLE001 - si no se sabe evaluar el riesgo, se pregunta
            pregunta = f"{herramienta.contar(argumentos)} (no he podido evaluar el riesgo: {e})"
        if self.escudo is not None:
            pregunta = self.escudo.preguntar(
                herramienta, argumentos, pregunta, self.de_fuera(), self._tarea
            )
        if pregunta is not None and self.revisar is not None:
            propuesta = f"{herramienta.nombre}({argumentos}) -> {herramienta.contar(argumentos)}"
            try:
                pregunta += f"\n      Segunda opinion: {self.revisar(self._tarea, propuesta)}"
            except BackendError as e:
                pregunta += f"\n      (sin segunda opinion: {e})"
        if pregunta is not None and not self.confirmar(pregunta):
            self.narrar("error", f"no autorizado: {herramienta.contar(argumentos)}")
            return NEGADA

        accion = herramienta.contar(argumentos)
        if self.seleccion is not None:
            # Llamada a una que no se le habia ensenado (el proveedor no lo
            # comprueba): esta en la lista blanca, y desde ahora la ve.
            self.seleccion.usada(herramienta)
        self._avisar("herramienta", {"nombre": herramienta.nombre, "familia": herramienta.familia})
        self.narrar("accion", accion)
        informe.acciones.append(accion)
        try:
            salida = str(herramienta.funcion(**argumentos))
        except TypeError as e:
            # Argumentos que la funcion no acepta: el modelo se los invento.
            salida = f"Error: argumentos no validos para {herramienta.nombre}: {e}"
        except Exception as e:  # noqa: BLE001 - el fallo se le devuelve al modelo, no tumba la sesion
            salida = f"Error: {e}"

        fallo = salida.startswith("Error")
        self.narrar("error" if fallo else "resultado", recortar(salida, 160) or "hecho")
        if self.plan is not None and herramienta.nombre == self.plan.nombre and not fallo:
            self.narrar("comentario", self.plan.lista())
            self._avisar("plan", self.plan.estado())
        resultado = truncar(salida, self._max_resultado)
        if self.escudo is not None:
            # Sobre la salida entera, antes de truncar: la orden escondida puede estar en
            # el trozo que el modelo no va a ver, y la nota va al final, donde si la ve.
            hallazgo = self.escudo.leido(herramienta, argumentos, salida)
            if hallazgo is not None:
                self.narrar("aviso", hallazgo.aviso)
                resultado += hallazgo.nota
        return resultado

    def _compactado(self) -> tuple[set[int], set[int]]:
        """Lo que la vista quita de las ordenes viejas, y cuales se quedaron a medias.

        De una orden de hace mas de ``ordenes_enteras`` (sin contar la de ahora) queda lo
        que se pidio y la respuesta final: los pasos de en medio -lo que escribio en cada
        fichero, lo que dijo mientras, las llamadas y sus resultados- se reenviaban en
        cada paso de cada orden siguiente sin que nadie volviera a mirarlos (D-056). La
        respuesta suele contar lo que se hizo, y el detalle sigue en la conversacion
        guardada. Una orden que no llego a contestar (el limite, "para") deja una linea
        que lo dice, para que su peticion no se lea junto a la siguiente como una sola.
        """
        inicios = [i for i, m in enumerate(self.conversacion) if isinstance(m, str)]
        viejas = inicios[: max(0, len(inicios) - 1 - self._ordenes_enteras)]
        quitar: set[int] = set()
        a_medias: set[int] = set()
        for n, inicio in enumerate(viejas):
            fin = inicios[n + 1]
            final = self.conversacion[fin - 1]
            contesto = isinstance(final, PasoModelo) and not final.llamadas and fin - 1 > inicio
            quitar.update(range(inicio + 1, fin - 1 if contesto else fin))
            if not contesto:
                a_medias.add(inicio)
        return quitar, a_medias

    def _vista(self) -> list[MensajeAgente]:
        """La conversacion que se le manda al modelo, con lo viejo enmascarado.

        Solo los ``ventana`` resultados mas recientes van enteros; los demas se
        sustituyen por una linea. El modelo ya los uso para decidir lo que vino
        despues, y volver a mandarlos llena el contexto sin aportar nada
        (observation masking, capa4-investigacion.md). La conversacion guardada
        no se toca: si hiciera falta, el dato sigue ahi.
        """
        indices = [
            i for i, m in enumerate(self.conversacion) if isinstance(m, ResultadoHerramienta)
        ]
        viejos = set(indices[: max(0, len(indices) - self._ventana)])
        quitar, a_medias = self._compactado()
        vista: list[MensajeAgente] = []
        for i, m in enumerate(self.conversacion):
            if i in quitar:
                continue
            if i in a_medias:
                vista += [m, PasoModelo(A_MEDIAS)]
            elif i in viejos and isinstance(m, ResultadoHerramienta):
                vista.append(
                    Omitido(
                        m.id, m.nombre, f"[resultado anterior de {m.nombre}, ya usado: omitido]"
                    )
                )
            else:
                vista.append(m)
        return vista
