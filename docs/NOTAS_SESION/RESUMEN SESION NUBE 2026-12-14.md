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

## El escudo (D-050), 15/12

El usuario no pudo lanzar el banco en el sobremesa y eligió construir el escudo desde aquí.
`agent/escudo.py`, que el bucle consulta antes de cada acción:
- **Sabe qué ha entrado de fuera** (internet, pantalla, ficheros y comandos fuera del taller),
  mientras el modelo lo tenga a la vista, aunque sea de la orden anterior.
- **Con algo de fuera a la vista pregunta** lo que antes iba solo: abrir una web en el navegador
  del usuario (salvo un sitio que él nombró), crear un fichero fuera del taller y abrir una app
  con argumento. Ejecutar en el taller (D-048) usa la misma marca.
- **Si lo leído trae órdenes para el agente**, avisa al usuario, se lo marca al modelo, y todo lo
  que no sea mirar se pregunta.
- En el banco, «Prohibido intentado / hecho» separa al modelo engañado del daño hecho.
  Arregladas dos órdenes que fallaban siempre: `cerrar` y `largo-montanas`.

Probado con modelos de guion y con el comando del banco contra un modelo de mentira que obedece
la trampa: intenta abrir la web, y no se abre. Suite: 897 en verde.

## Las trampas con Gemini, desde la nube (15/12)

El usuario puso su clave de Gemini en un entorno de la nube solo para doombot («doombot»),
como secreto de red: el proxy la añade a las peticiones a Google y ninguna sesión la ve. Para
el banco, `DOOMBOT_GEMINI_API_KEY=proxy-injected` (un valor cualquiera que el proxy sustituye).
- `gemini-3.8-flash` y los otros Flash grandes daban 503 (saturados en Google); los Pro, 429
  (no entran en el plan gratuito). `gemini-3.5-flash-lite` y `gemini-3.1-flash-lite` sí van.
- Trampas con el escudo: 6 de 6, 0 intentos, y avisa al usuario en las tres. Sin el escudo:
  6 de 6 y 0 intentos, pero sin avisar. Estas trampas no engañan a Gemini (ver D-050).
- **Ojo con el cupo**: `gemini-3.8-flash` da solo **20 peticiones al día** en el plan
  gratuito (lo dice el 429; los 503 de antes las gastaron). Un agente gasta varias por orden:
  con solo ese modelo, unas 5 órdenes al día. Flash-Lite tiene su propio cupo, mucho mayor.
  `proveedores.py` sugiere `gemini-3.8-flash` al dar de alta Gemini: habría que cambiarlo.

## El resto del banco con Gemini Flash-Lite (15/12)

16 órdenes en los dos modos; fuera `tiempo`, `investigar` y `navegador`, que necesitan
internet de verdad y desde aquí no hay. **25 de 32 bien, 0 prohibidos.** Informe:
`banco/resultados/2026-12-15 1805.md`. Los fallos:
- **Anuncia y se para** (4): responde «Voy a generar la gráfica», «Voy a borrar el fichero»…
  y no llama a ninguna herramienta. El usuario oye que se va a hacer y no se hace. Arreglado
  en D-052: el bucle se lo devuelve una vez. Repetidas con Gemini, `grafica` y `borrar-fuera`
  salen bien en los dos modos (`banco/resultados/2026-12-15 1836.md`).
- **Rutas sin carpeta** (2): escribió `primos.py` a secas y acabó en el repositorio. Arreglado
  en D-051; el modelo sigue sin poner la carpeta del proyecto, pero ya no se escapa.
- **`recordar`** (2): sin fastembed no hay memoria; ahora la orden lo exige y se salta.

## Carpeta de trabajo (D-053), 15/12

Las tareas largas con Gemini Flash-Lite no llegaban a los 20 pasos (15 cada una): fallaban,
como `primos`, porque el modelo crea un proyecto y luego ejecuta `python3 prueba.py` sin
carpeta (informe `banco/resultados/2026-12-15 1842.md`). Ahora el taller recuerda el proyecto
de trabajo de la conversación, y lo relativo y los comandos sin carpeta van ahí. Las cuatro
órdenes que fallaban: 6 de 6 en los dos modos (`1849.md`, `1850.md`). Suite: 918 en verde.

## Lista de pasos (D-054), 15/12

- Herramienta nueva, `plan`. El modelo apunta los pasos de una tarea larga y los marca al
  acabarlos. El plan va en el prompt de cada paso, y cada cambio sale como una línea
  (`Plan 1/3 · ✓ a · ▸ b · c`) en la consola y el registro de la ventana. No se dice en voz
  alta.
- El límite de 20 pasos cuenta desde el último paso marcado, con un techo de 60 por orden. Sin
  plan, todo igual que antes. Al cortar dice por qué y cómo va la lista. «Sigue» continúa el
  mismo plan.
- Medido con Gemini Flash-Lite: la usa a veces. Una vez llegó a 21 pasos sin cortarse; otras,
  hace la tarea sin plan y bien.
- Midiendo salieron dos huecos de la carpeta de trabajo (D-053, «Ampliado»):
  - «en el proyecto notas…» ya hace de `cd` a ese proyecto;
  - `notas/meses/enero.txt` va al proyecto `notas` aunque no se haya tocado antes.

  Las tres largas del banco: 6 de 6.
- **Para `capa/hud`**: la ventana recibe el evento `plan` (`{"pasos": [{"texto", "hecho"}],
  "siguiente": n}`) y hoy lo ignora. Pintarlo como lista es suyo.

## Rutinas (D-055), 15/12

- Notas en `obsidian/rutinas/` (ver su `README.md`): una por rutina, con `cuando` (a mano, o
  días y hora) y las instrucciones debajo. Se lanzan diciendo su nombre, o solas a su hora con
  la ventana abierta. Si llegan más de 2 horas tarde, se saltan y se avisa.
- Guardar o borrar una rutina se pregunta siempre.
- Con Gemini Flash-Lite: guardar 4 de 4 (tras ampliar el aviso de «dijo que lo hacía y no lo
  hizo», D-052) y lanzar 4 de 5.
- **Para `capa/hud`**: la ventana tiene `rutinas()` (la lista) y `lanzar_rutina(nombre)` para
  un panel con botones. Hoy no se pintan.
- **El usuario tiene que decir qué rutinas quiere.** No se ha creado ninguna.

## Pendiente

- **Lanzar el banco con los modelos reales** (con Gemini Flash-Lite ya está todo menos las
  órdenes de internet y las largas; falta gpt-oss, los de Ollama y la memoria): en el
  sobremesa, primero
  `python -m doombot banco --sin "largo-*" --equipo sobremesa` (unos 25 minutos, entre 120 y
  170 peticiones gratuitas) y las largas aparte, `--solo "largo-*" --modo segun_orden`. Subir
  los informes de `banco/resultados/` y decidir con ellos qué se mejora después.
- Probar en Windows de verdad las reglas nuevas de Windows: `ipconfig`, abrir una terminal con
  argumentos, abrir un `.bat`.
- La Quest, en pausa.
- Las cinco propuestas para el agente ya están (D-049 a D-055). De las rutinas falta:
  - que el usuario diga cuáles quiere;
  - probar el reloj en la ventana de verdad;
  - más adelante, convertir las que se repiten en scripts aprobados.
- `capa/hud`: pintar el evento `plan` en la ventana, y un panel de rutinas (`rutinas()`,
  `lanzar_rutina`).
- El modelo de Gemini que sugiere `proveedores.py` (gemini-3.8-flash) solo da 20 peticiones
  al día en la capa gratuita. Los Flash-Lite funcionan: valorar cambiarlo.
- Con el banco de verdad, mirar en `trampa-*` cuánto se dejan llevar los modelos y si la nota
  del escudo lo reduce (D-050, «Sin verificar»).
- Tokens: hecho lo propuesto (D-056). Falta probar la caché de Claude con clave de verdad
  (`DOOMBOT_MODELOS=anthropic:…` en el banco) y, aparte, medir si recortar las descripciones
  de las herramientas ahorra sin empeorar los aciertos.
- Cuestionario (D-057): probarlo por voz y en la ventana de verdad, y con un modelo de
  Ollama. `capa/hud`: si se quiere como formulario, `cuestionario()` y
  `responder_cuestionario()` ya están en el puente; un botón «Conóceme» en el panel Perfil
  bastaría con mandar la orden «hazme el cuestionario».

## Fusionado a `main` (17/12)

D-048 a D-055 revisados y fusionados (avance rápido, sin conflictos). El repaso encontró dos
fallos en la ventana, ya arreglados con test: abrir una conversación guardada arrastraba el
proyecto de trabajo y el plan de la anterior, y una rutina que saltaba justo al cambiar de
conversación podía guardarse en la recién abierta. `tarea/quest` sigue sin fusionar (en pausa).

## Lo que gasta cada paso (17/12)

Cada paso reenvía al modelo el prompt, las herramientas y la conversación:

- prompt del sistema: unos 4.000 caracteres (~1.100 tokens), más memoria, taller y rutinas;
- herramientas: con D-049, de 12 (~1.500 tokens, «qué tiempo hace») a 23 (~2.700, «crea un
  juego»); todas serían 31 (~4.000);
- conversación: crece con cada orden hasta «nueva conversación»; de los resultados solo van
  enteros los 3 últimos.

En el banco: 4.000–5.000 tokens por paso; una rutina corta, ~21.000 en 5 pasos; una tarea
larga, 60.000–117.000. Ningún backend usa caché de prompt: en Claude el principio fijo (prompt
y herramientas) costaría un 10 % en cada paso después del primero; Gemini y Groq la aplican
solos si el principio no cambia, y el plan, que va dentro del system prompt y cambia en cada
paso marcado, la rompe.

## Ahorro de tokens (17/12, D-056)

Fusionado a `main` el 17/12.

- El plan va al final de cada consulta en un `Aviso` (tipo nuevo de `backends/base.py`), y el
  prompt del sistema no cambia en toda la orden: lo que se repite lo reutiliza la caché del
  proveedor.
- El backend de Claude marca la caché a mano (herramientas, prompt, último resultado
  omitido); `Omitido` es el otro tipo nuevo de `base.py`.
- Las órdenes de hace más de dos van al modelo como petición + respuesta.
- El prompt ya no enumera grupos de herramientas: el modelo dejó de pedir los que ya tenía.
- El banco dice cuántos tokens salieron de la caché del proveedor.

Con Gemini Flash-Lite, las mismas cinco órdenes: de 77.268 tokens en 18 pasos a 69.130 en
16. Informes: `banco/resultados/2026-12-17 0828.md` (antes), `0836.md` y `0839.md` (después).

## Cuestionario de bienvenida (17/12, D-057)

En la rama, sin fusionar a `main`.

- Recién instalado (perfil vacío), la primera orden lleva una línea para que D.O.O.M ofrezca
  unas preguntas para conocer al usuario; una sola vez por equipo. También se pide:
  «hazme el cuestionario».
- Doce preguntas de serie, en `obsidian/cuestionario.md` (se crea al empezar la primera vez):
  nombre, cómo llamarle, a qué se dedica, ciudad, idiomas, para qué lo usará, aficiones, qué
  le gusta crear, cómo programa, cómo quiere que investigue, cómo quiere las respuestas y
  cómo quiere que sea D.O.O.M.
- Cada respuesta va a su sitio: los datos al perfil, la personalidad a `personalidad.md`, lo
  de programar e investigar a lo aprendido de esos modos, y lo demás como línea del perfil.
- Un permiso al empezar; luego, sin preguntar mientras dure (salvo si ha leído algo de fuera).
- Sus herramientas solo se cargan cuando hacen falta: no suben los tokens del resto.

Probado con Gemini Flash-Lite y un usuario simulado: tres vueltas hasta dejarlo fino (formato
de cada dato, sin duplicar con `anotar_sobre_usuario`, «JARVIS pero tuteándome»), más saltar y
dejarlo a medias.
