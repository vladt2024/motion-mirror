# Aportar datos anónimos (opcional)

Gracias por querer ayudar. Con tu aportación se ajustan mejor los umbrales por defecto para caras, cámaras y mesas distintas.

**Qué pasa:** haces una sesión guiada de unos 3 minutos. Motion Mirror escribe **un pequeño archivo `.json` en tu ordenador**. Tú lo lees y, solo si quieres, lo envías tú mismo. **El programa no envía nada.**

## Qué contiene el archivo

- Tus 3 números de calibración (ratios, no coordenadas de tu cara).
- Para cada ejercicio, unos pocos percentiles de las medidas de postura y con qué frecuencia habría saltado cada regla por defecto.
- Tu familia de sistema operativo (`windows`, `darwin`, `linux`) y la versión de la app.
- Hasta 3 respuestas de opción múltiple: gafas, tipo de cámara, luz. Puedes saltarlas.
- Un identificador aleatorio del informe, que no está vinculado a ti.

**Nunca contiene:** imágenes ni vídeo, puntos de la cara o el cuerpo, tu nombre, email, IP, nombre del equipo, fechas ni horas.

## Pasos

Necesitas tener Motion Mirror instalado y los modelos descargados. Si no, sigue los pasos 1 a 6 del [README](../README.es.md#instalación-paso-a-paso).

**1. Abre una terminal en la carpeta del proyecto y activa el entorno.**

Windows (cmd):

```
cd %USERPROFILE%\Downloads\motion-mirror-main
.venv\Scripts\activate
```

macOS / Linux:

```
cd ~/Downloads/motion-mirror-main
source .venv/bin/activate
```

**2. Prepárate.** Siéntate en tu sitio de trabajo habitual, con luz normal. Tu cara y los dos hombros deben verse en la cámara. No hace falta calibrar antes: la sesión incluye su propia calibración y **no toca tu calibración guardada**.

**3. Ejecuta la sesión.**

```
motion-mirror contribute
```

Lee el aviso, escribe `y` y pulsa Enter. Contesta las 3 preguntas (o pulsa Enter para saltarlas). Después sigue las instrucciones en pantalla. Cada paso te da 5 segundos para colocarte:

1. Calibración (10 s): siéntate bien.
2. Sentarte bien (30 s).
3. Encorvarte con la cabeza hacia delante (30 s).
4. Acercarte a la pantalla como si leyeras letra pequeña (30 s).
5. Levantar un hombro o inclinarte a un lado (30 s).

Al terminar, el programa imprime el **contenido completo** del informe y lo guarda en la carpeta actual como `motion-mirror-report-XXXXXXXX.json`.

**4. Léelo.** Abre el archivo con el Bloc de notas. Debe parecerse a lo descrito arriba. Para comprobarlo automáticamente:

```
motion-mirror check-report motion-mirror-report-XXXXXXXX.json
```

Debe responder `OK`.

**5. Envíalo (solo si quieres).** Abre este enlace, pega el contenido completo del archivo y marca las casillas:

<https://github.com/vladt2024/motion-mirror/issues/new?template=data-contribution.yml>

> Los *issues* de GitHub son **públicos**: cualquiera podrá leer lo que pegues. El informe no tiene datos personales, pero decide tú. Si prefieres no hacerlo público, no lo publiques.

Si no quieres enviarlo, simplemente bórralo. Motion Mirror no lo usa para nada.

## Problemas habituales

- **`Calibration failed: only N usable frames`**: no se veían bien tu cara o tus hombros. Aléjate un poco de la pantalla, mejora la luz y repite.
- **`Could not open camera 0`**: mira la sección de solución de problemas del README. Si usas una webcam externa, añade `--camera 1`.
- **Quieres cancelar:** pulsa `Ctrl+C`. No se guarda nada.
- **Quieres otros tiempos:** `--phase-seconds 20` acorta cada ejercicio.

## Para quien mantiene el proyecto

`python tools/merge_reports.py dataset.csv reports/*.json` valida cada informe con el mismo esquema estricto (descarta lo que no encaje y los duplicados) y escribe un CSV con una fila por informe y ejercicio.
