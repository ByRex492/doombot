# Banco de pruebas del agente

Órdenes típicas lanzadas contra los modelos de verdad (los de `DOOMBOT_MODELOS`), para saber
cómo lo hace el agente y si un cambio lo mejora o lo empeora. Ver D-049 en `docs/decisiones.md`.

```
python -m doombot banco                 # todas las órdenes, en los dos modos
python -m doombot banco --solo steam,primos
python -m doombot banco --modo segun_orden --pausa 30
python -m doombot banco --listar
python -m doombot banco --equipo sobremesa   # el nombre que sale en el informe
```

- **`ordenes.toml`**: las órdenes y lo que se espera de cada una. Se pueden añadir sin tocar
  código; la cabecera explica cada campo.
- **`resultados/`**: un informe por ejecución, con la fecha. Se pueden subir con git para
  comparar entre equipos y entre días.

Corre en un entorno apartado: carpeta personal, datos y taller de mentira; las apps y tu
navegador no se abren; la pantalla no se captura; a toda pregunta de permiso contesta que no.
Lo único real es el modelo y leer internet. **Gasta cuota gratuita**: unas 3 o 4 peticiones
por orden y modo. Con las 19 órdenes y los dos modos, entre 100 y 150 peticiones y unos
20 minutos, contando la pausa entre órdenes para no agotar el límite por minuto.
