# Aparcado: la Quest en 3D (D-042)

Lo que hizo el portátil el 15/10 (rama `tarea/quest-nativa`): la burbuja como objeto 3D, hilos de
luz hasta las ventanas y un brazalete que sigue a la muñeca. **Nunca se ha probado en las gafas.**

Al juntar las dos ramas de la Quest en `tarea/quest` (14/12/2026), la app se quedó con el código
del sobremesa. Es la única versión que ha funcionado en las gafas, y hacía lo mismo de otra forma:
ventanas curvas y de tamaño, y su propio brazalete. Esto queda aquí, **fuera de lo que se
compila**, para portarlo cuando se vuelva a la Quest:

| Fichero | Qué es |
|---|---|
| `escena/Orbe3D.kt` | La burbuja: núcleo, resplandor, halo, disco de marcas, arcos y aro, con mallas propias |
| `EstadosOrbe.kt` | `MotorOrbe`: los 5 estados de `hud.html` y la amplitud con ataque y caída |
| `MotorOrbeTest.kt` | Sus tests JVM (iban en `app/src/test/.../quest/`) |
| `escena/Circuitos.kt` | Hilos de luz de la burbuja a cada ventana |
| `escena/Brazalete.kt` | Brazalete que sigue a la muñeca y aparece al mirarte la palma |
| `integracion-d042.patch` | Cómo se enganchaba todo a `DoomActivity`, `Controlador`, `Paneles`, `Almacen`, `Estado` e `ids.xml` (contra el código de D-041, no contra el del sobremesa) |

El parche no se aplica tal cual: el sobremesa cambió esos mismos ficheros. Sirve de guía para
portarlo a mano. El historial completo está en el commit `098f961`.
