# Dungeon Master IA 
### _Realizado por José Ramón Buil Peña_


Un director de juego (Dungeon Master) con inteligencia artificial para **Dragones y Mazmorras 3.5**, que dirige la campaña de Eberron *«Sombras de la Última Guerra»* en una aplicación web local.

Proyecto final del curso de Inteligencia Artificial.

El modelo (Claude, de Anthropic) narra, aplica las reglas, solicita tiradas y gestiona el combate. Tú aportas los personajes y **tus propios dados reales**.

## Características

- **Director de juego con IA** que consulta los manuales (RAG sobre SQLite FTS5) y sigue la estructura de la aventura: 6 partes y 45 pasos.
- **Dados reales:** el DM te indica qué dado lanzar y tú tecleas el resultado. Las tiradas del DM son secretas.
- **Información oculta protegida:** no se muestran armaduras, dificultades ni tiradas de los enemigos.
- **Reglas de puntos de golpe de D&D 3.5** (incapacitado, moribundo, muerto) y gestión automática de turnos.
- **Tres longitudes de la descripción de la ambientación:** breve, normal y detallada.
- **Imagen de cada escena** (Pollinations, modelo Flux).
- **Voz:** dictado de acciones y lectura en voz alta de la narración.
- **Grupo de 4 aventureros**, con personajes predefinidos y personajes propios en JSON.
- **Resumen de cada escena** para mantener el contexto reducido.

## Requisitos

| Necesitas | Para qué |
|---|---|
| **Python 3.10 o superior** (desarrollado con 3.14) | Ejecutar la aplicación |
| **Clave de API de Anthropic** | Usar Claude. Es de pago por uso; la suscripción de claude.ai no incluye la API |
| **Navegador Chrome o Edge** | Interfaz y voz. Firefox no ofrece reconocimiento de voz por defecto |
| **Conexión a internet** | API de Claude, imágenes y dictado |
| *(Opcional)* **Tesseract OCR con español** | Solo para preparar la base de conocimiento desde tus PDF |

## Aviso sobre los manuales

Los manuales de D&D son propiedad de sus titulares. **Este repositorio no incluye los PDF ni el contenido derivado de ellos** (texto extraído, índice de búsqueda, fichas de la aventura ni de criaturas). Para jugar necesitas:

- tus propios ejemplares de los manuales y la aventura, y generar los datos con las herramientas de este proyecto (ver [Preparar la base de conocimiento](#preparar-la-base-de-conocimiento)), **o**
- recibir la carpeta `data/` ya generada de quien te la proporcione.

## Estructura del proyecto

```
dm-ia/
├── .env                    ← tu clave de API (no se sube a GitHub)
├── requirements.txt
├── backend/
│   ├── main.py             ← servidor FastAPI (arranque)
│   ├── dm.py               ← motor del Dungeon Master (también modo consola)
│   ├── config.py           ← modelos y longitud de las descripciones
│   ├── dice.py             ← dados del DM
│   ├── rag.py              ← búsqueda en los manuales
│   ├── images.py           ← imágenes de escena
│   └── (scripts de preparación de datos: ocr_completo, indexar, pasos, monstruos…)
├── frontend/
│   └── index.html          ← interfaz web
├── data/
│   ├── personajes.json     ← personajes predefinidos
│   ├── sustituciones.txt   ← criaturas sin ficha → criatura equivalente
│   ├── aventura/           ← estructura.json y fichas de los pasos
│   ├── indice.db           ← índice de búsqueda (generado)
│   └── imagenes/           ← imágenes generadas (caché)
└── saves/
    ├── partida.json        ← partida guardada (automática)
    └── personajes/         ← tus personajes (.json) y retratos (.png)
```

## Instalación

Desde la carpeta del proyecto:

**Windows (PowerShell)**

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Si PowerShell bloquea el script de activación, ejecuta una vez: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

**macOS / Linux**

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Configuración

### 1. Clave de API (obligatoria)

1. Crea una clave en [console.anthropic.com](https://console.anthropic.com) (Settings → API Keys) y carga saldo en Billing. Conviene **fijar un límite de gasto mensual**.
2. Crea un fichero `.env` en la raíz del proyecto (puedes copiar `.env.example`):

```
ANTHROPIC_API_KEY=sk-ant-tu-clave-aqui
```

Sin comillas, sin espacios alrededor del `=`. **No subas nunca este fichero a GitHub.**

### 2. Modelos (opcional)

En `backend/config.py` se elige el modelo de cada tarea:

```python
MODELO_NARRACION     = "claude-haiku-5-5"   # narración y arbitraje
MODELO_RESUMEN       = "claude-haiku-5-5"   # resumen de escenas
MODELO_IMAGEN_PROMPT = "claude-haiku-5-5"   # prompt de la imagen
MODELO_GUIA          = "claude-sonnet-5-5"  # fichas de la aventura (solo preparación de datos)
```

Si la narración te parece plana o el DM comete errores de reglas, prueba `claude-sonnet-5-5` en `MODELO_NARRACION`. Los modelos Haiku y Sonnet no admiten el mismo control del razonamiento; `config.py` lo gestiona en la función `thinking_off`.

### 3. Imágenes (opcional)

Por defecto se usa el servicio gratuito Pollinations sin clave, con límite de peticiones por IP. Si lo alcanzas verás un error 402 con el tiempo de espera. Si dispones de clave de Pollinations, añádela al `.env`:

```
POLLINATIONS_API_KEY=tu-clave
```

### 4. Otros ajustes

| Qué | Dónde |
|---|---|
| Longitud de las descripciones (palabras y tokens) | `DETALLE` en `backend/config.py` |
| Número de aventureros del grupo | `TAM_GRUPO` en `backend/main.py` (por defecto 4) |
| Criaturas sin ficha → criatura equivalente | `data/sustituciones.txt` (`Criatura => Equivalente`) |
| Estructura de la aventura | `data/aventura/estructura.json` |
| Ruta de Tesseract (solo OCR) | variable `tesseract_cmd` en `backend/ocr_completo.py` |

## Ejecución

```bash
python backend/main.py
```

Abre **http://127.0.0.1:8000** en el navegador. Para detener el servidor, pulsa `Ctrl+C` en la terminal (cerrar la pestaña no lo detiene).

### Cómo se juega

1. Elige **exactamente 4 aventureros** y la longitud de las descripciones; pulsa **Empezar partida**.
2. Lee la escena y escribe (o dicta con 🎤) lo que hacen los personajes. `Intro` envía y `Mayús+Intro` inserta un salto de línea.
3. Cuando el DM pida una tirada, aparecerá un panel con el dado y el bonificador. **Lanza tu dado real, teclea el número del dado (sin sumar el bonificador) y pulsa «Enviar tiradas»**.
4. Cuando se cumple la condición de cierre del paso, el DM lo da por completado y se genera un resumen. Pulsa **Siguiente escena** para abrir el siguiente paso.

### Controles de la interfaz

| Control | Función |
|---|---|
| **Breve / Normal / Detallada** | Longitud de las descripciones del DM |
| **Imagen** y su selector | Genera la imagen de la escena: al abrir escena, tras cada narración o manual |
| **Completar paso** | Da por cumplido el paso actual (en Albohogar lo decide el DM al cambiar de sala) |
| **Siguiente escena** | Abre el paso siguiente |
| **Pruebas** + **Ir** | Muestra los títulos de los pasos y permite saltar a uno |
| **Nueva partida** | Abandona la partida y vuelve a elegir el grupo |
| **Cargar partida guardada** | En la pantalla inicial: recupera `saves/partida.json` |
| **🎤** | Dictado por voz (clic para empezar y para parar) |
| **🔊 Voz del DM**, **▶ Leer** | Lectura de la narración en voz alta; selector de voz |
| Panel de personajes | Cada personaje es un desplegable (armas, equipo, monedas) con botón de **ficha completa** |
| **📜 Diario de campaña** | Resumen de lo que saben los jugadores, sin secretos |

## Comandos

### En la interfaz web

Escríbelos en el cuadro de acciones. Los textos que empiezan por `/` **no se envían al DM**.

| Comando | Qué hace |
|---|---|
| `/salir` | Abandona la partida y vuelve a la pantalla de selección de grupo (como **Nueva partida**) |
| `/escena` | Completa el paso actual y genera el resumen (como **Completar paso**) |
| `/siguiente` | Abre el siguiente paso (como **Siguiente escena**) |
| `/guardar` | Informa de que la partida se guarda sola tras cada turno |
| cualquier otro `/…` | Muestra la lista de comandos |

`/salir` no borra `saves/partida.json` ni detiene el servidor.

### En el modo consola

Es una interfaz de pruebas: `python backend/dm.py`.

| Comando | Qué hace |
|---|---|
| `/salir` | Guarda y termina |
| `/guardar` | Guarda la partida |
| `/escena` | Completa el paso actual y genera el resumen |
| `/siguiente` | Abre el siguiente paso |
| `/ir <id>` | Salta a un paso, por ejemplo `/ir 5.4` |
| `/estado` | Muestra el paso actual, PG y oro |
| `/memoria` | Muestra el resumen acumulado |
| `/ayuda` | Lista de comandos |

No uses la consola y la web a la vez: comparten el fichero de guardado.

## Guardado de partidas

- La partida se guarda automáticamente tras cada turno en `saves/partida.json`.
- **Nueva partida** no borra el guardado; se sobrescribe cuando empiezas otra y juegas un turno.
- **Para empezar completamente de cero:** detén el servidor, borra `saves/partida*.json` y el contenido de `data/imagenes/`, y arranca de nuevo. No borres `data/aventura/` ni `saves/personajes/`.
- Se recomienda **no cargar partidas guardadas con una versión anterior** del proyecto.

## Personajes

Cada personaje es un fichero JSON. Los predefinidos están en `data/personajes.json`. Para añadir uno propio, guarda un fichero en `saves/personajes/<id>.json` con la misma estructura y reinicia el servidor.

Campos obligatorios: `id`, `nombre`, `raza`, `clase`, `nivel`, `caracteristicas` (FUE, DES, CON, INT, SAB, CAR), `pg` (`max`, `actual`), `ca` (`total`, `toque`, `desprevenido`), `iniciativa`, `salvaciones`, `bab`, `velocidad` y `ataques`.

Campos habituales: `habilidades`, `dotes`, `aptitudes`, `conjuros` (`por_dia`, `preparados`), `equipo`, `dinero` (`{"po": 100}`), `estados` y `trasfondo`.

```json
{
  "id": "pj_ejemplo",
  "nombre": "Ejemplo",
  "raza": "Humano",
  "clase": "Guerrero",
  "nivel": 3,
  "caracteristicas": {"FUE": 16, "DES": 12, "CON": 14, "INT": 10, "SAB": 10, "CAR": 8},
  "pg": {"max": 28, "actual": 28},
  "ca": {"total": 17, "toque": 11, "desprevenido": 16},
  "iniciativa": 1,
  "salvaciones": {"fortaleza": 5, "reflejos": 2, "voluntad": 1},
  "bab": 3,
  "velocidad": 20,
  "ataques": [{"nombre": "Espada larga", "bono": 6, "daño": "1d8+3", "critico": "19-20/x2"}],
  "dinero": {"po": 100}
}
```

**Retrato:** un PNG (recomendado 50×50) con el mismo nombre que el `id` (`pj_ejemplo.png`), en `data/` o en `saves/personajes/`. Si falta, se muestra la inicial del nombre.

Los datos de los personajes incluidos son un cálculo manual con las reglas 3.5 y pueden contener errores: revísalos con tu manual.

## Preparar la base de conocimiento

Solo necesitas esta sección si partes de tus propios PDF. Los scripts se ejecutan desde la raíz del proyecto. Instala antes las dependencias adicionales:

```bash
pip install -r requirements-datos.txt
```

Y [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) (en Windows, el instalador de UB Mannheim) marcando el idioma **Spanish**. Ajusta `tesseract_cmd` en `backend/ocr_completo.py` si no está en `C:\Program Files\Tesseract-OCR\`.

1. **Copia los PDF** a `data/pdfs/`.
2. **OCR** de cada libro (reanudable; genera `data/texto/<libro>/pagina_NNNN.txt` y un `.txt` unificado). El argumento es una parte del nombre del PDF:
   ```bash
   python backend/ocr_completo.py "Jugador"
   python backend/ocr_completo.py "Guia del Dungeon"
   python backend/ocr_completo.py "Aventurero"
   python backend/ocr_completo.py "Eberron"
   python backend/ocr_completo.py "monstruos i."     # y ii., iii., iv.
   ```
3. **Transcripción con visión** de las páginas donde el OCR no basta (usa la API y tiene coste):
   ```bash
   python backend/transcribir_paginas.py "Jugador" 133 160
   python backend/transcribir_paginas.py "Eberron" 1 50
   ```
4. **Índice de búsqueda:**
   ```bash
   python backend/indexar.py
   ```
5. **Estructura de la aventura.** Define las partes y pasos en `data/aventura/estructura.json` (título de cada capítulo del libro) y genera las fichas:
   ```bash
   python backend/pasos.py indice                 # localiza los títulos en el libro
   python backend/pasos.py encabezados --aplicar  # fija los encabezados exactos y los códigos de sala
   python backend/pasos.py generar                # fichas de cada paso (usa la API)
   python backend/pasos.py ver 1.1                # revisa una ficha
   ```
6. **Fichas de criaturas** de la aventura:
   ```bash
   python backend/monstruos.py lista              # criaturas de la aventura
   python backend/monstruos.py fichas             # fichas desde los manuales
   python backend/monstruos.py eberron            # las que solo están en el libro de la aventura
   python backend/indexar.py                      # reindexa con las fichas
   ```
   Las criaturas sin ficha se sustituyen por otra equivalente en `data/sustituciones.txt`.
7. **Comprobación:**
   ```bash
   python backend/verificar_aventura.py
   python backend/rag.py "ataque de oportunidad" --libro=Jugador
   ```

**Revisa siempre lo generado** contra los libros: las fichas, el resumen y las transcripciones las produce un modelo y pueden contener errores. Son ficheros de texto y puedes editarlos a mano.

## Costes y límites

- El único servicio de pago es la **API de Claude**. Cada llamada del DM envía un contexto de unos 5.000 tokens (estimación a partir del número de caracteres) y un turno puede encadenar varias llamadas. Revisa el consumo en la consola de Anthropic y fija un límite de gasto.
- La preparación de datos con visión consume bastante más: en las mediciones, unos 2.700 tokens de entrada y 2.600 de salida por página transcrita.
- Pollinations es un servicio gratuito sin garantía de disponibilidad.
- El reconocimiento de voz del navegador puede enviar el audio a un servicio externo.

## Solución de problemas

| Síntoma | Causa probable y solución |
|---|---|
| `401 Invalid bearer token` | Clave mal copiada o variable de entorno que pisa el `.env`. Revisa el `.env` (sin comillas ni espacios) |
| `'ThinkingBlock' object has no attribute 'text'` | Se usó `resp.content[0].text`. Filtra los bloques de tipo `text` |
| Respuestas vacías o cortadas | El razonamiento consume los tokens. Revisa `thinking_off` en `config.py` |
| Error al arrancar: falta `estructura.json` | Faltan los datos de la aventura (ver la sección de preparación) |
| Imagen: `HTTP 402` | Límite de Pollinations. Espera el tiempo indicado o usa el modo de imagen manual |
| No aparece el botón 🎤 | Navegador sin reconocimiento de voz. Usa Chrome o Edge |
| No suena la voz del DM | Pulsa **▶ Leer** una vez; comprueba que el equipo tiene voces en español |
| El DM no registra el oro o el equipo | Depende de que el modelo use la herramienta. Corrígelo indicándoselo en el chat |
| Puerto 8000 ocupado | Cierra el otro proceso o cambia el puerto al final de `backend/main.py` |

## Limitaciones

- El OCR no es fiable en tablas numéricas.
- Las fichas generadas por el modelo no se han verificado de forma exhaustiva contra los libros.
- El cumplimiento de las reglas y el cierre de cada paso dependen del modelo; hay controles manuales.
- El equipo de los personajes es estático y no se gestionan experiencia, tesoro ni subida de nivel.

## Licencia y avisos

- *Dungeons & Dragons* y los nombres de sus ambientaciones son marcas de sus respectivos titulares. Este es un proyecto educativo no oficial y no está afiliado a ellos.
- Las llamadas a la API envían a Anthropic el contexto de la partida; la generación de imágenes envía el prompt visual a Pollinations. No se transmiten datos personales.
