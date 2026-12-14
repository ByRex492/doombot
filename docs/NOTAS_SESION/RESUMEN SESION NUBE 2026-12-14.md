# Resumen sesión en la nube — 2026-12-14

Sesión de Claude Code en un contenedor Linux de la nube: sin GPU, micrófono, gafas ni Windows.
El usuario retoma el proyecto tras dos meses parado y pide, por este orden: arreglar la seguridad
del agente, juntar las dos ramas de la Quest y dejar la VR en pausa para centrarse en el agente.

## Ramas que deja esta sesión (ninguna fusionada a `main`: lo decide el usuario)

- **`claude/inspiring-mayer-kh2wp1`**, sacada de `main` (6c98254): los arreglos de seguridad,
  **D-048**, y esta nota.
- **`tarea/quest`**: las dos ramas de la Quest juntadas en una, y al día con `main`. Sustituye a
  `tarea/quest-sobremesa` y `tarea/quest-nativa`. Cuando esté subida, esas dos se pueden borrar.

**La subida a GitHub falló** (403: la sesión no tenía permiso de escritura en el repo). Si estas
ramas no están en `origin`, el trabajo está en el fichero `doombot-2026-12-14.bundle` que se le
pasó al usuario. Para recuperarlo, en cualquier clon:

```
git fetch doombot-2026-12-14.bundle claude/inspiring-mayer-kh2wp1 tarea/quest
```

## Seguridad del agente (D-048)

En octubre se vio que el agente se podía saltar las confirmaciones, y en diciembre seguía igual.
Lo comprobé con un modelo de guion: leía la clave SSH con `grep -r`, ejecutaba un script con
`rg --pre` y escribía en `.bashrc` con `find -fprintf`, sin preguntar ni una vez. En el taller
se ejecutaba sin preguntar un `python -c` ofuscado o un script recién bajado de internet. Ahora,
con el mismo guion, pregunta tres veces y, si se dice que no, no se ejecuta nada. Qué se cerró:

- **«Solo mira»**: se revisan las opciones que escriben o ejecutan (`find -exec`, `rg --pre`,
  `sort -o`, `git --output`, `ipconfig /release`...). Tampoco cuentan como «solo mira»:
  - `grep` recursivo, y `rg` sobre una carpeta;
  - comodines que llegan a `~/.ssh` o a un `.env`.
- **`buscar_texto`** ya no entra en carpetas de credenciales.
- **Taller**: si en la orden se ha leído internet o la pantalla, lo que se vaya a ejecutar se
  pregunta, y la pregunta lo dice.
- **Web**: `navegar` y `leer_url` solo aceptan `http` y `https`. El navegador abre además
  `mailto`. Nada de `file://` ni de `chrome://`.
- **Apps**: abrir una terminal o un intérprete con argumentos, o una app con un `.bat` o un
  `.exe`, se pregunta.
- **Proyectos**: apuntar en el proyecto algo que viene de fuera también se pregunta.

Suite sin hardware: **786 en verde** con Pillow, y **764** sin él. `test_vision.py` ahora se salta
si falta Pillow, en vez de parar toda la suite.

## Las dos ramas de la Quest, en una

Chocaban en cinco ficheros de Kotlin, y git llegaba a mezclar `ids.xml` quitando `panel_orbe`,
que el código del sobremesa usa, así que no habría compilado. Se queda **el código del sobremesa
tal cual**, que es el que se instaló en las gafas y funcionó. Lo del portátil (la burbuja 3D, los
hilos de luz y el brazalete, D-042) no se pierde:

- va a `quest-app/pendiente-3d/`, fuera de lo que se compila;
- ahí está también `integracion-d042.patch`, con cómo se enganchaba a la app, y un README;
- al final de D-042 se cuenta por qué se hizo así.

Después se fusionó `main` en `tarea/quest`; el único choque fue `docs/decisiones.md`. Pasa los
736 tests de `main`. No se compiló la app: desde esta nube no se llega a `dl.google.com`, de donde
salen el SDK de Android y el plugin de Gradle.

## Pendiente

- **Subir las ramas**. Si no se puede desde la nube, desde el sobremesa con el *bundle*.
- Revisar D-048 y fusionarla a `main` cuando el usuario lo diga.
- Probar en Windows de verdad las reglas nuevas de Windows: `ipconfig`, abrir una terminal con
  argumentos, abrir un `.bat`.
- La Quest, en pausa.
- **Siguiente foco: cómo funciona el agente.** El usuario dirá por dónde empezar.
