"""La lista de pasos de una tarea larga (D-054).

Una herramienta, ``plan``, con la que el modelo apunta los pasos y los va marcando. Sirve
para tres cosas a la vez:

- **el modelo no se pierde**: el plan va en el prompt de cada paso, aunque los resultados
  viejos se enmascaren (``bucle._vista``);
- **el usuario ve por donde va**: cada cambio se narra como una linea, y la ventana recibe
  el evento ``plan`` con la lista;
- **el bucle sabe si avanza**: con un plan que avanza, el limite de pasos cuenta desde el
  ultimo paso hecho, no desde el principio de la orden (``bucle.py``).

Dura mientras le queden pasos: "sigue" en la orden siguiente continua donde se quedo. Un
plan terminado se borra al empezar la orden siguiente, y ``olvidar`` lo borra siempre.
"""

from __future__ import annotations

import re
from typing import Any

from doombot.agent.herramientas import Herramienta, entero, recortar, texto

PLAN = "plan"
_MAX_PASOS = 15
# "1. ", "2) ", "- ", "* ", "• ", "[ ] ", "[x] ": lo que los modelos ponen delante de cada paso.
_VINETA = re.compile(r"^\s*(?:[-*•]|\d+\s*[.)-]|\[[ xX]?\])\s*")


def _partir(pasos: str) -> list[str]:
    lineas = [ln for ln in str(pasos or "").splitlines() if ln.strip()]
    if len(lineas) == 1 and ";" in lineas[0]:
        lineas = lineas[0].split(";")  # "abrir; escribir; probar" en una linea
    limpias = [recortar(_VINETA.sub("", ln).strip(), 120) for ln in lineas]
    return [p for p in limpias if p][:_MAX_PASOS]


def _numeros(hecho: Any) -> list[int]:
    if isinstance(hecho, bool):
        return []
    if isinstance(hecho, int):
        return [hecho]
    if isinstance(hecho, list | tuple):
        return [n for h in hecho for n in _numeros(h)]
    return [int(n) for n in re.findall(r"\d+", str(hecho or ""))]


class Plan:
    """Los pasos de la tarea larga en curso, y cuales estan hechos."""

    nombre = PLAN

    def __init__(self) -> None:
        self.pasos: list[str] = []
        self.hechos: set[int] = set()
        self.marcas = 0
        """Pasos marcados como hechos, en total: el bucle mira si crece para saber si avanza."""
        self.orden = ""
        """La orden en la que se apunto, para que el modelo sepa de donde viene."""
        self._orden_actual = ""

    @property
    def activo(self) -> bool:
        return bool(self.pasos) and len(self.hechos) < len(self.pasos)

    def siguiente(self) -> int | None:
        return next((i for i in range(len(self.pasos)) if i not in self.hechos), None)

    def nueva_orden(self, tarea: str) -> None:
        self._orden_actual = tarea
        if not self.activo:
            self.pasos, self.hechos = [], set()

    def olvidar(self) -> None:
        self.pasos, self.hechos, self.orden = [], set(), ""

    # -- la herramienta -----------------------------------------------------------
    def apuntar(self, pasos: str = "", hecho: Any = None) -> str:
        nuevos = _partir(pasos)
        partes = []
        if nuevos:
            self.pasos, self.hechos = nuevos, set()
            self.orden = recortar(self._orden_actual, 80)
            partes.append(f"Plan apuntado: {len(nuevos)} pasos.")
        for n in _numeros(hecho):
            if not self.pasos:
                return "Error: no hay plan; apuntalo primero con pasos=, uno por linea."
            if not 1 <= n <= len(self.pasos):
                return f"Error: no hay paso {n}; el plan tiene {len(self.pasos)}."
            if n - 1 not in self.hechos:
                self.hechos.add(n - 1)
                self.marcas += 1
            partes.append(f"Paso {n} hecho ({len(self.hechos)} de {len(self.pasos)}).")
        if not partes:
            return (
                "Error: pasa pasos= (uno por linea) para apuntar el plan, o hecho= con el numero "
                "del paso que acabas de terminar."
            )
        sig = self.siguiente()
        if sig is None:
            partes.append("Plan completo: cuentale al usuario como ha ido.")
        else:
            partes.append(f"Siguiente: {sig + 1}. {self.pasos[sig]}")
        return " ".join(partes)

    def herramienta(self) -> Herramienta:
        def narrar(a: dict[str, Any]) -> str:
            if _partir(a.get("pasos", "")):
                return "Me apunto los pasos"
            numeros = _numeros(a.get("hecho"))
            return f"Paso {', '.join(map(str, numeros))} hecho" if numeros else "Miro el plan"

        return Herramienta(
            PLAN,
            "La lista de pasos de una tarea larga. Si la tarea necesita mas de 4 o 5 acciones, "
            "apunta antes los pasos (pasos=, uno por linea) y, al acabar cada uno, marcalo "
            "(hecho=su numero). El usuario ve la lista, y mientras avances el limite de pasos "
            "no te corta.",
            self.apuntar,
            {
                "pasos": texto("Los pasos, uno por linea y en orden. Sustituye al plan anterior."),
                "hecho": entero("El numero del paso que acabas de terminar: 1, 2..."),
            },
            narrar=narrar,
            familia="plan",
        )

    # -- como se ve ---------------------------------------------------------------
    def lista(self) -> str:
        """Para el usuario, en una linea: se lee igual en la consola, la ventana y la traza."""
        if not self.pasos:
            return "Sin plan."
        sig = self.siguiente()
        marcas = [
            f"✓ {p}" if i in self.hechos else f"▸ {p}" if i == sig else p
            for i, p in enumerate(self.pasos)
        ]
        return f"Plan {len(self.hechos)}/{len(self.pasos)} · " + " · ".join(marcas)

    def para_el_modelo(self) -> str:
        """Lo que va al prompt de cada paso mientras quedan pasos."""
        sig = self.siguiente()
        lineas = [
            f"Plan en curso (de la orden «{self.orden}»), {len(self.hechos)} de "
            f"{len(self.pasos)} hechos:"
        ]
        for i, p in enumerate(self.pasos):
            marca = "[x]" if i in self.hechos else "[ ]"
            lineas.append(f"{marca} {i + 1}. {p}{'  <- siguiente' if i == sig else ''}")
        lineas.append(
            "Marca cada paso con plan(hecho=N) en cuanto lo acabes. Si el usuario pide otra "
            "cosa, este plan no manda."
        )
        return "\n".join(lineas)

    def estado(self) -> dict[str, Any]:
        """Para la ventana (evento ``plan``)."""
        return {
            "pasos": [{"texto": p, "hecho": i in self.hechos} for i, p in enumerate(self.pasos)],
            "siguiente": self.siguiente(),
        }
