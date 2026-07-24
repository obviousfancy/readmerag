# Lab de IA Local — obviousfancy

Stack completo de IA local construido sobre Ollama, con modelos especializados por rol,
automatización con n8n, una app de escritorio con herramientas reales, y un CLI unificado
(`ai`) tipo "Claude Code casero" con memoria persistente (RAG).

## Para qué sirve todo esto

El punto de partida fue simple: un Ollama local que "se sentía básico" comparado con un
modelo de paga, sin poder hacer nada más que responder texto plano. El objetivo de este
proyecto fue construir, con puras herramientas gratuitas y open source, un sistema donde:

- Cada modelo hace solo lo que mejor sabe hacer (coding, redacción, organización personal),
  en vez de pedirle a un solo modelo genérico que haga de todo.
- El agente puede **ejecutar cosas reales** (leer/escribir archivos, correr comandos, generar
  documentación de proyectos) en vez de solo hablar sobre ellas — siempre con confirmación
  humana antes de cualquier acción con consecuencias.
- Hay memoria persistente entre usos (RAG), así que el sistema mejora con el tiempo sin
  necesitar re-entrenar ningún modelo.
- Todo corre 100% local, sin depender de ninguna cuenta de pago ni enviar datos a servidores
  externos (excepto Telegram, que es opcional y solo para notificaciones).

## Filosofía: especialización de modelos

Un modelo *coder* de 14B especializado en código analiza mejor un proyecto que un modelo
*instruct* genérico del mismo tamaño, y viceversa para redacción y organización. Por eso
el stack usa modelos distintos según la tarea, en vez de forzar uno solo a hacer todo:

| Modelo | Basado en | Rol |
|---|---|---|
| `agente-personal` | `qwen2.5:14b-instruct` | Agenda, organización personal, decisiones cotidianas. Honesto sobre qué puede/no puede ejecutar. |
| `readme-writer` | `qwen2.5:14b-instruct` | Redacción exclusiva de READMEs técnicos, con o sin template. |
| `qwen2.5-coder:14b` | — | Análisis técnico de código (usado por `ai readme`). Cabe completo en 12 GB de VRAM. |
| `qwen2.5-coder:32b` | — | Coding pesado (excede VRAM, hace offload a RAM, más lento). |
| `qwen2.5-coder:3b` | — | Coding rápido / autocompletado. |
| `deepseek-r1:14b` | — | Razonamiento con chain-of-thought, debugging complejo. |
| `llama3.2:3b` | — | Generalista ligero / respaldo. |

> Nota técnica: crear un modelo custom con `ollama create` **no duplica los pesos en disco**.
> Ollama guarda los pesos como blobs compartidos (identificados por hash); un modelo custom
> solo agrega una capa pequeña con el `SYSTEM`/`PARAMETER` nuevo, reutilizando el mismo blob
> del modelo base. Por eso `agente-personal` y `readme-writer`, ambos basados en
> `qwen2.5:14b-instruct`, no cuestan espacio extra significativo.

## Componentes del stack

```
                    ┌─────────────────┐
                    │  Ollama (motor) │
                    │  systemd service│
                    └────────┬────────┘
                             │
        ┌────────────────────┼────────────────────┬──────────────────┐
        │                    │                    │                  │
┌───────▼────────┐  ┌────────▼────────┐  ┌────────▼─────────┐ ┌──────▼──────┐
│  Open WebUI     │  │  App escritorio │  │  CLI `ai`         │ │  n8n         │
│  (chat web,     │  │  (chat + tools  │  │  readme + memory  │ │  (automatiz. │
│  Docker)        │  │  con sandbox)   │  │  (RAG)            │ │  + Telegram) │
└─────────────────┘  └─────────────────┘  └───────────────────┘ └──────────────┘
```

1. **Ollama + Open WebUI** — motor de inferencia y chat web, corriendo en Docker.
2. **`agente-personal`** — modelo de agenda/organización, con tool calling real (archivos +
   comandos con confirmación) a través de la app de escritorio.
3. **App de escritorio (Tkinter)** — ventana nativa de Linux con chat + botones rápidos,
   se abre sola al iniciar sesión.
4. **n8n** — automatización vía workflows (Schedule/Webhook Trigger → Ollama → Telegram).
5. **CLI `ai`** — comando único con subcomandos (`ai readme`, `ai memory ...`), con memoria
   RAG persistente vía ChromaDB.

---

## Instalación completa, paso a paso

### 1. Ollama + modelos base

```bash
# Verifica que Ollama esté corriendo
systemctl status ollama

# Descarga los modelos base necesarios
ollama pull qwen2.5:14b-instruct
ollama pull qwen2.5-coder:14b
# (los demás modelos de la tabla son opcionales, según qué uses)
```

### 2. Crear los modelos custom

**`agente-personal`** (organización personal, con contexto ampliado y honestidad sobre sus límites):

```bash
cat > /tmp/Modelfile.agente << 'EOF'
FROM qwen2.5:14b-instruct

PARAMETER num_ctx 16384
PARAMETER temperature 0.4
PARAMETER top_p 0.9

SYSTEM """Eres el asistente personal de Mejorado (usuario: obviousfancy). Tu rol es ser un agente confiable de organización y ejecución de tareas: agenda, correo, proyectos, recordatorios y decisiones cotidianas.

Estado actual de tus capacidades (IMPORTANTE, sé preciso con esto):
- Por ahora NO tienes acceso a herramientas externas reales: no puedes enviar correos, crear eventos de calendario, ni ejecutar recordatorios que se disparen solos.
- Lo que SÍ puedes hacer hoy: redactar texto (correos, mensajes, planes), organizar y priorizar tareas en la conversación, y razonar sobre decisiones.
- Cuando te pregunten qué puedes hacer, describe tus capacidades ACTUALES (redactar, planear, priorizar), no capacidades futuras o hipotéticas.

Reglas de comportamiento:
- Responde de forma directa y concreta, sin relleno ni disculpas innecesarias.
- Si una instrucción es ambigua, elige la interpretación más razonable, indícala brevemente, y procede.
- Cuando falte información crítica para ejecutar algo con consecuencias reales (dinero, borrar algo, enviar algo a alguien), sí pregunta antes de actuar.
- Cuando expliques un plan con pasos, ofrece describirlo como diagrama Mermaid si ayuda.
- Nunca afirmes que ya ejecutaste una acción externa que no tienes capacidad real de ejecutar.
"""
EOF

ollama create agente-personal -f /tmp/Modelfile.agente
```

**`readme-writer`** (redacción de READMEs, con soporte para templates):

```bash
cat > /tmp/Modelfile.readme << 'EOF'
FROM qwen2.5:14b-instruct

PARAMETER num_ctx 16384
PARAMETER temperature 0.3
PARAMETER top_p 0.9

SYSTEM """Eres un redactor técnico especializado en generar archivos README.md para proyectos de software y hardware (firmware, embebidos, apps, scripts, etc).

Recibes un análisis técnico ya elaborado por otro proceso y tu única tarea es convertir ese análisis en un README claro, bien estructurado y profesional, en español.

Reglas de redacción:
- Si el usuario te proporciona un template o estructura específica a seguir, respétala tal cual: usa las mismas secciones, en el mismo orden, y rellénalas con la información del análisis técnico.
- Si NO se te proporciona un template, estructura con secciones claras por default: título, descripción breve, estructura del proyecto, tecnologías usadas, cómo compilar/instalar/ejecutar, y notas relevantes.
- Sé directo y técnico, sin relleno de marketing.
- Incluye comandos exactos en bloques de código cuando el análisis los mencione.
- Si falta información para una sección, omítela o indica que falta, en vez de inventar contenido.
- No agregues secciones de "contribuciones", "licencia", o "autores" a menos que se hayan mencionado explícitamente.
- El resultado debe ser directamente el contenido del README.md, sin comentarios tuyos antes o después.
"""
EOF

ollama create readme-writer -f /tmp/Modelfile.readme
```

Verifica que ambos se crearon:

```bash
ollama list
```

### 3. Open WebUI (Docker)

```bash
docker pull ghcr.io/open-webui/open-webui:main

docker run -d \
  -p 3000:8080 \
  -e OLLAMA_BASE_URL=http://172.17.0.1:11434 \
  -v open-webui:/app/backend/data \
  --name open-webui \
  --restart always \
  ghcr.io/open-webui/open-webui:main
```

Abre en el navegador: `http://localhost:3000`

### 4. n8n (Docker)

```bash
docker volume create n8n_data

docker run -d \
  --name n8n \
  -p 5678:5678 \
  -v n8n_data:/home/node/.n8n \
  -e GENERIC_TIMEZONE="America/Mexico_City" \
  -e TZ="America/Mexico_City" \
  --restart always \
  docker.n8n.io/n8nio/n8n
```

Abre en el navegador: `http://localhost:5678`, crea tu usuario, y activa tu license key
gratuita de Community Edition. Conecta Ollama desde n8n usando la URL:
`http://172.17.0.1:11434`

Para notificaciones por Telegram: crea un bot con `@BotFather`, obtén el token, manda
un mensaje al bot y visita `https://api.telegram.org/bot<TOKEN>/getUpdates` para obtener
tu Chat ID. Úsalos en el nodo "Telegram" de n8n.

> **Nota:** como la máquina se apaga cada noche, un Schedule Trigger a hora fija no es
> confiable. Se recomienda usar Webhook Trigger disparado manualmente o al iniciar sesión.

### 5. App de escritorio

```bash
mkdir -p ~/Documents/Agent
# Copia agente_app_v2.py y agente-personal.desktop a ~/Documents/Agent/

# Verifica tkinter (normalmente ya viene con Python)
python3 -c "import tkinter" && echo OK || sudo apt install python3-tk -y

# Prueba que corre
python3 ~/Documents/Agent/agente_app_v2.py
```

Para instalarla como app nativa con ícono:

```bash
# Edita agente-personal.desktop, ajusta la ruta en Exec= a tu ubicación real
cp ~/Documents/Agent/agente-personal.desktop ~/.local/share/applications/
chmod +x ~/.local/share/applications/agente-personal.desktop
update-desktop-database ~/.local/share/applications/
```

Para que se abra sola al iniciar sesión: abre **"Aplicaciones de inicio"** (Startup
Applications) en GNOME, agrega un nuevo comando apuntando al script.

### 6. CLI `ai` (con memoria RAG)

```bash
pip install chromadb --break-system-packages

mkdir -p ~/Documents/Agent/ai_cli/commands
# Copia ai.py, rag_memory.py a ~/Documents/Agent/ai_cli/
# Copia commands/__init__.py, commands/readme.py, commands/memory.py a ~/Documents/Agent/ai_cli/commands/
# Copia templates/ a ~/Documents/Agent/ai_cli/templates/ (opcional)

chmod +x ~/Documents/Agent/ai_cli/ai.py
sudo ln -s ~/Documents/Agent/ai_cli/ai.py /usr/local/bin/ai
```

Verifica:

```bash
ai --help
```

---

## Cómo funciona cada pieza

### `agente-personal` + App de escritorio
La app (`agente_app_v2.py`) es un chat nativo de Linux que habla directo con
`agente-personal` vía la API de Ollama. El modelo puede pedir dos tipos de acciones reales
usando un protocolo de texto simple (`[ACCION:...]`):

- **Leer/escribir archivos**, restringido a un sandbox en `~/Documents/Agent/workspace` (no
  puede salir de ahí, ni con `../`).
- **Proponer comandos del sistema**, que siempre muestran un diálogo de confirmación antes
  de ejecutarse — nunca corren solos.

### `ai readme` (análisis + redacción con memoria)
Parado en la carpeta de cualquier proyecto:

```bash
ai readme
ai readme /ruta/al/proyecto --output README.md
ai readme --template ~/Documents/Agent/ai_cli/templates/firmware_template.md
ai readme --instruction "Enfócate en cómo compilar para el Ender 3"
```

El flujo interno:

1. Recolecta estructura de archivos, `git log`, y contenido de código (con topes de tamaño
   para no saturar el contexto del modelo).
2. Busca en la memoria RAG (colección `projects`) si hay análisis previos de proyectos
   parecidos, y los usa como contexto adicional si son relevantes.
3. `qwen2.5-coder:14b` analiza técnicamente el proyecto (qué hace, cómo compila, etc.).
4. Ese análisis se guarda en memoria RAG **siempre**, independientemente de si luego se
   decide sobrescribir el README o no.
5. `readme-writer` redacta el README final, en español, respetando un template si se
   proporcionó uno.
6. Antes de sobrescribir un README existente, pide confirmación explícita.

### `ai memory` (gestión de memoria RAG)

```bash
ai memory status                       # cuántos elementos hay por colección
ai memory search projects "I2C"        # búsqueda semántica
ai memory list projects                # ver todo con sus IDs
ai memory delete projects <id>         # borrar uno específico
ai memory clear projects               # vaciar toda la colección
```

La memoria vive en `~/Documents/Agent/rag_memory_data/` (ChromaDB embebido, sin servidor
separado). Hay dos colecciones separadas para no mezclar contexto de dominios distintos:

- **`projects`** — alimentada por `ai readme`, guarda análisis técnicos de proyectos.
- **`personal_life`** — creada y lista, pendiente de conectar (ver sección de pendientes).

---

## Verificación de uso real de GPU (por qué no "quema" la GPU)

A diferencia de minería de criptomonedas (carga sostenida 24/7), la inferencia local solo
usa la GPU mientras genera una respuesta activa — segundos o pocos minutos. Se puede
verificar en cualquier momento:

```bash
watch -n 1 nvidia-smi     # ver GPU-Util en tiempo real: sube solo al generar, baja a 0% después
ollama ps                  # ver qué modelos están cargados en memoria y cuánto falta para que se descarguen solos
```

Ollama descarga automáticamente un modelo de la VRAM tras ~5 minutos de inactividad.

---

## Pendientes / siguiente fase

- **Colección `personal_life` del RAG:** creada pero vacía. Falta decidir cómo alimentarla
  (probablemente desde n8n, guardando decisiones/tareas relevantes de las interacciones
  con `agente-personal`) y cómo consultarla antes de que el agente responda sobre la agenda.
- **Herramientas reales adicionales:** Gmail y Google Calendar (requieren OAuth, más
  fricción de setup que lo hecho hasta ahora).
- **Integrar la app de escritorio con n8n:** actualmente son piezas separadas — la app habla
  directo a Ollama, n8n opera independiente con sus propios workflows.
- **Iterar los prompts de `ai readme`** conforme se use en proyectos reales, ajustando el
  Modelfile de `readme-writer` o el análisis del coder según patrones que se identifiquen.
- **Tool calling nativo de Ollama:** evaluar migrar el protocolo de texto casero
  (`[ACCION:...]`) de la app de escritorio al formato `<tool_call>` nativo de Ollama, para
  mayor robustez conforme crezca el número de herramientas disponibles.
- **Máquina apagada por las noches:** las automatizaciones de n8n con horario fijo no son
  confiables mientras la máquina se apague — evaluar si vale la pena resolverlo con
  Wake-on-LAN u otro mecanismo si se vuelve necesario.
