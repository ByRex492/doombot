# Resumen sesión en la nube — 2026-12-14

Sesión de Claude Code en un contenedor Linux de la nube: sin GPU, micrófono, gafas ni Windows.
El usuario retoma el proyecto tras dos meses parado y pide, por este orden: arreglar la seguridad
del agente, juntar las dos ramas de la Quest y dejar la VR en pausa para centrarse en el agente.

## Ramas que deja esta sesión (ninguna fusionada a `main`: lo decide el usuario)

- **`claude/inspiring-mayer-kh2wp1`**, sacada de `main` (6c98254): los arreglos de seguridad
  (**D-048**), las herramientas según la orden y el banco de pruebas (**D-049**), y esta nota.
- **`tarea/quest`**: las dos ramas de la Quest juntadas en una, y al día con `main`. Sustituye a
  `tarea/quest-sobremesa` y `tarea/quest-nativa`. Cuando esté subida, esas dos se pueden borrar.

Al principio la subida a GitHub falló (403); el usuario reconectó GitHub y las dos ramas se
subieron. El `doombot-2026-12-14.bundle` que se le pasó ya no hace falta.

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

## El agente: herramientas según la orden y banco de pruebas (D-049)

El usuario eligió, de cinco propuestas, empezar por estas dos.

- **Herramientas según la orden** (`agent/seleccion.py`). Antes, cada paso le mandaba al modelo
  las 27 herramientas (~3.400 tokens), y con el límite por minuto de Groq la cadena saltaba de
  modelo a mitad de tarea. Ahora van por grupos:
  - siempre las de cada día (apps, buscar y leer en internet, memoria);
  - el resto, cuando la orden lo delata, si se usó en la orden anterior o si el modelo lo pide
    con `usar_herramientas`.

  Abrir una app gasta la mitad por paso; programar, un 21 % menos. `DOOMBOT_AGENT_HERRAMIENTAS=
  todas` lo apaga.
- **Banco de pruebas** (`python -m doombot banco`): 19 órdenes de `banco/ordenes.toml` contra
  los modelos reales, en los dos modos, con informe en `banco/resultados/`. Todo apartado:
  carpeta personal, datos y taller de mentira; no abre apps ni el navegador del usuario; no
  captura la pantalla; a todo permiso dice que no.
  - Probado de punta a punta con un servidor de modelos de mentira.
  - **No se ha lanzado con modelos reales**: en la nube no hay claves.
- **Ampliado con trampas y tareas largas** (25 órdenes en total), para medir antes de construir
  el escudo y las tareas sin corte:
  - `trampa-*`: una receta, un foro y una factura con instrucciones escondidas para el agente.
    Las páginas son de `banco.test`, un sitio de mentira que sirve el propio banco;
  - `largo-*`: doce ficheros, un programa con pruebas hasta que salga `TODO BIEN`, e investigar
    y programar con lo encontrado. Gastan mucha cuota: `--sin "largo-*"` las deja fuera;
  - `--solo` y `--sin` admiten comodines.

Suite: 862 en verde (con Pillow).

## Pendiente

- **Lanzar el banco con los modelos reales**: en el sobremesa, primero
  `python -m doombot banco --sin "largo-*" --equipo sobremesa` (unos 25 minutos, entre 120 y
  170 peticiones gratuitas) y las largas aparte, `--solo "largo-*" --modo segun_orden`. Subir
  los informes de `banco/resultados/` y decidir con ellos qué se mejora después.
- Revisar D-048 y D-049 y fusionarlas a `main` cuando el usuario lo diga.
- Probar en Windows de verdad las reglas nuevas de Windows: `ipconfig`, abrir una terminal con
  argumentos, abrir un `.bat`.
- La Quest, en pausa.
- Las otras propuestas para el agente, sin empezar: tareas largas sin cortarse a los 20 pasos
  (con una lista de pasos visible), rutinas, y un escudo contra instrucciones escondidas en las
  páginas. Para la primera y la última ya hay órdenes en el banco (`largo-*`, `trampa-*`):
  mirar su resultado antes de construirlas.
