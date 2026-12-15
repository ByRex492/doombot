# Rutinas

Órdenes guardadas que D.O.O.M lanza cuando se las pides por su nombre («lanza buenos días»),
o solas a una hora mientras la ventana está abierta. Ver D-055 en `docs/decisiones.md`.

Una rutina es una nota de esta carpeta. El nombre del fichero es el de la rutina:

```markdown
---
description: El tiempo de hoy y lo que tengo pendiente
cuando: de lunes a viernes a las 08:00
voz: si
---
Dime qué tiempo va a hacer hoy en Madrid y si va a llover.
```

- **description**: una línea, para que D.O.O.M sepa de qué va.
- **cuando**: `a mano` (o sin poner), o días y una hora: `todos los días 08:00`,
  `lunes a viernes 8:30`, `sábados y domingos 10:00`, `lunes, miércoles y viernes 19:00`.
- **voz**: `si` para que, al lanzarse sola, diga el resultado en voz alta.
- Debajo, lo que tiene que hacer, como se lo pedirías.

Sin la cabecera de arriba también vale: es una rutina a mano.

También se le pueden pedir a D.O.O.M («guárdame una rutina que…») y preguntará antes de
guardarla.

**A una hora**, solo con la ventana abierta:

- Si a esa hora está con otra cosa, la lanza en cuanto acaba.
- Si llega más de dos horas tarde (el equipo estaba apagado), se la salta y te lo dice.
- Si algo necesita tu permiso y no contestas, se queda sin hacer.

Esta nota no es una rutina.
