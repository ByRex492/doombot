"""Que herramientas ve el modelo en cada paso: las que encajan con la orden (D-049).

Cada paso del agente le reenvia al modelo la descripcion de sus herramientas,
las vaya a usar o no: con las 27 de la ventana, unos 3.400 tokens por paso, mas
que el propio prompt. Las capas gratuitas limitan los tokens por minuto (Groq:
unos 8.000), asi que dos pasos seguidos ya pasaban del limite y la cadena
saltaba de modelo a mitad de una tarea.

Ahora van por grupos. Lo de cada dia -abrir apps, buscar y leer en internet,
la memoria- va siempre. Lo demas se carga cuando:

- la orden lo delata con palabras que se reconocen ("fichero", "juego", "15%");
- se uso en la orden anterior ("ahora cierralo", "lanzalo otra vez");
- el modelo lo pide con ``usar_herramientas``, que dice que grupos faltan;
- o el modelo llama a una herramienta sin cargar y el proveedor se lo deja
  pasar: esta en la lista blanca, asi que se ejecuta, y su grupo se carga.

Adivinar mal cuesta un paso (pedir el grupo), no la tarea. Por eso las pistas
pecan de generosas: cargar de mas solo cuesta tokens.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from doombot.agent.herramientas import Herramienta, texto
from doombot.backends.base import EspecHerramienta

USAR = "usar_herramientas"

# Los grupos que se cargan bajo demanda, y como se le describen al modelo. Lo
# que no esta aqui va siempre: una herramienta nueva no se queda fuera por no
# haberle puesto grupo.
BAJO_DEMANDA: dict[str, str] = {
    "ficheros": "leer, buscar, escribir y editar ficheros y carpetas",
    "terminal": "ejecutar comandos",
    "taller": "programar en el taller: crear proyectos, ver y deshacer cambios, lanzar un "
    "juego o un servidor",
    "navegador": "tu navegador propio: pulsar, rellenar campos y leer la pagina abierta",
    "calculo": "calcular con exactitud",
    "visual": "mostrar graficas en la pantalla",
    "vision": "mirar la pantalla o una imagen",
    # lanzar_rutina no: va siempre (su grupo es el suyo), el catalogo esta en el contexto.
    "rutinas": "guardar y borrar rutinas: ordenes que se repiten, a mano o solas a una hora",
    # D-057: tambien se carga solo mientras esta en curso o recien ofrecido (ver montaje).
    "cuestionario": "el cuestionario para conocer al usuario y guardar lo que conteste",
}

# Programar es leer, escribir y ejecutar: el taller no va sin los otros dos.
_JUNTOS: dict[str, frozenset[str]] = {"taller": frozenset({"ficheros", "terminal"})}


def _patron(*trozos: str) -> re.Pattern[str]:
    return re.compile("|".join(trozos))


# Lo que delata cada grupo. Se compara sin tildes y en minusculas.
PISTAS: dict[str, re.Pattern[str]] = {
    "ficheros": _patron(
        r"\b(fichero|archivo|carpeta|directorio|documento|descargas|readme|file|folder)e?s?\b",
        r"\.(txt|md|pdf|csv|json|ya?ml|toml|py|js|ts|html|docx?|xlsx?)\b",
        r"(^|\s)(~|[a-z]:\\)",
    ),
    "terminal": _patron(
        r"\b(comando|terminal|consola|ejecut\w*|instal\w*|pip|npm|git|bash|powershell|cmd|shell)\b",
        # Borrar, mover o copiar ficheros se hace con comandos.
        r"\b(borr\w*|elimin\w*|mueve|mover|copia|copiar|renombr\w*)\b",
    ),
    "taller": _patron(
        r"\b(taller|proyecto\w*|project\w*|juego\w*|game\w*|codigo|code|coding|script\w*)\b",
        r"\b(programa(r|ndo|cion)\w*|python|javascript|typescript|html|css|godot|pygame)\b",
        r"\b(bug\w*|depur\w*|compil\w*|deshaz\w*|deshacer|lanzalo|pruebalo|servidor)\b",
        r"\b(crea|haz|construye|desarrolla|programa)(me|nos)?\s+(un|una)\s+"
        r"(app|aplicacion|web|pagina|programa|bot|herramienta)\b",
    ),
    "navegador": _patron(
        r"\b(rellen\w*|formulario|puls\w*|clic\w*|click|login|reserv\w*|compr(a|ar|ame))\b",
        r"\b(naveg\w*|inicia(r)? sesion|entra en|en la pagina|en la web)\b",
    ),
    "calculo": _patron(
        r"\d",
        r"\b(calcul\w*|cuanto (es|son|da)|porcentaje|por ciento|raiz|elevado|divid\w*)\b",
        r"\b(multiplic\w*|convierte|promedio|media de)\b",
    ),
    "visual": _patron(
        r"\b(grafic\w*|graph|chart|plot|represent\w*|dibuj\w*|diagrama|esquema)\b",
        r"\b(estadistic\w*|funcion|vector\w*|histograma)\b",
    ),
    "vision": _patron(
        r"\b(pantalla|screen\w*|mira|mirame|miralo|mirala|ves|imagen\w*|foto\w*|captura\w*)\b",
        r"\[imagen:",
    ),
    "rutinas": _patron(
        r"\b(rutina\w*|routines?|recordatorio\w*|programa(la|lo|r)? (para|a las))\b",
        r"\b(cada|todos los|todas las|every) (dias?|mananas?|tardes?|noches?|lunes|martes|"
        r"miercoles|jueves|viernes|sabados?|domingos?|day|morning|evening|night)\b",
    ),
    "cuestionario": _patron(
        r"\b(cuestionario\w*|questionnaire|encuesta|conoce(me|rme|rte)|conozcas|get to know)\b",
    ),
}


def plano(texto_: str) -> str:
    """Sin tildes y en minusculas: "Créame" y "creame" son lo mismo para las pistas."""
    sin = unicodedata.normalize("NFKD", texto_.lower())
    return "".join(c for c in sin if not unicodedata.combining(c))


def adivinar(orden: str) -> set[str]:
    """Los grupos que la orden parece necesitar, por sus palabras."""
    p = plano(orden)
    return {g for g, patron in PISTAS.items() if patron.search(p)}


def grupo_de(h: Herramienta) -> str:
    return h.grupo or h.familia


def _con_juntos(grupos: Iterable[str]) -> set[str]:
    todos = set(grupos)
    for g in list(todos):
        todos |= _JUNTOS.get(g, frozenset())
    return todos


class Seleccion:
    """Los grupos cargados en la orden en curso.

    No guarda nada entre ordenes: lo que se uso en la anterior lo saca el bucle
    de la conversacion. Asi, retomar una conversacion guardada o cambiar a otra
    no arrastra lo cargado en la que habia.
    """

    def __init__(self) -> None:
        self.cargados: set[str] = set()

    def anadir(self, texto_: str) -> None:
        """Carga lo que delata un texto que llega a mitad de orden: una rutina (D-055)."""
        self.cargados |= _con_juntos(adivinar(texto_))

    def nueva_orden(self, orden: str, usadas_antes: Iterable[Herramienta] = ()) -> set[str]:
        self.cargados = _con_juntos(adivinar(orden) | {grupo_de(h) for h in usadas_antes})
        return self.cargados

    def cargada(self, h: Herramienta) -> bool:
        g = grupo_de(h)
        return g not in BAJO_DEMANDA or g in self.cargados

    def usada(self, h: Herramienta) -> None:
        """El modelo la ha usado: si su grupo no estaba, desde ahora si."""
        if grupo_de(h) in BAJO_DEMANDA:
            self.cargados |= _con_juntos({grupo_de(h)})

    def pendientes(self, herramientas: Mapping[str, Herramienta]) -> dict[str, list[str]]:
        """Los grupos sin cargar que hay en ``herramientas``, con sus nombres."""
        faltan: dict[str, list[str]] = {}
        for h in herramientas.values():
            if not self.cargada(h):
                faltan.setdefault(grupo_de(h), []).append(h.nombre)
        return {g: faltan[g] for g in BAJO_DEMANDA if g in faltan}

    def especs(self, herramientas: Mapping[str, Herramienta]) -> list[EspecHerramienta]:
        """Lo que se manda al modelo en este paso: lo cargado, y como pedir lo demas."""
        especs = [h.espec() for h in herramientas.values() if self.cargada(h)]
        if self.pendientes(herramientas):
            especs.append(self.propia(herramientas).espec())
        return especs

    def propia(self, herramientas: Mapping[str, Herramienta]) -> Herramienta:
        """``usar_herramientas``, que dice que grupos faltan y los carga."""
        faltan = self.pendientes(herramientas)
        grupos = "; ".join(f"{g} ({BAJO_DEMANDA[g]})" for g in faltan) or "ninguno"

        def usar(grupos: Any = "") -> str:
            return self.cargar(herramientas, grupos)

        return Herramienta(
            USAR,
            "Carga herramientas que ahora no tienes, para seguir con la orden. Usala antes "
            f"de decir que no puedes hacer algo. Grupos sin cargar: {grupos}. Las que ya ves "
            "estan cargadas: usalas sin pedirlas.",
            usar,
            {"grupos": texto("Uno o varios, separados por comas, ej. 'ficheros, terminal'.")},
            requeridos=("grupos",),
            narrar=lambda a: f"Cargo más herramientas: {_lista(a.get('grupos'))}",
        )

    def cargar(self, herramientas: Mapping[str, Herramienta], grupos: Any) -> str:
        pedidos = [g for g in (plano(x) for x in _trozos(grupos)) if g]
        faltan = self.pendientes(herramientas)
        nuevos = [g for g in pedidos if g in faltan]
        ya = [g for g in pedidos if g not in faltan and g in BAJO_DEMANDA]
        raros = [g for g in pedidos if g not in BAJO_DEMANDA]
        self.cargados |= _con_juntos(nuevos)
        partes = []
        if nuevos:
            nombres = [n for g in _con_juntos(nuevos) for n in faltan.get(g, [])]
            partes.append(f"Cargadas: {', '.join(nombres)}. Ya puedes usarlas.")
        if ya:
            partes.append(f"Ya tenias {', '.join(ya)}: usalas sin volver a pedirlas.")
        if raros:
            hay = ", ".join(faltan) or "ninguno, ya tienes todas"
            partes.append(f"No hay grupo {', '.join(raros)}. Sin cargar: {hay}.")
        if not partes:
            return "Error: di que grupos cargar, ej. 'ficheros'."
        if raros and not nuevos and not ya:
            return "Error: " + " ".join(partes)
        return " ".join(partes)


def _trozos(grupos: Any) -> list[str]:
    if isinstance(grupos, (list, tuple)):
        return [str(g) for g in grupos]
    return re.split(r"[,;\s]+", str(grupos or ""))


def _lista(grupos: Any) -> str:
    return ", ".join(g for g in _trozos(grupos) if g) or "?"
