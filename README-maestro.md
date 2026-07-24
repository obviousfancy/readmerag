# Lab de IA Local — obviousfancy

Arquitectura completa del setup de IA local construido sobre Ollama + Open WebUI + n8n,
con una app de escritorio y un CLI tipo "Claude Code" casero para trabajar con los modelos
de forma especializada según la tarea.

## Filosofía del setup

En vez de usar un solo modelo genérico para todo, cada modelo está asignado a lo que hace
mejor. Un modelo *coder* de 32B especializado en código será mejor generando/entendiendo
código que un modelo *instruct* genérico del mismo tamaño, y viceversa para redacción y
seguimiento de instrucciones. El setup completo separa "quién entiende" de "quién redacta"
de "quién ejecuta".

## Inventario de hardware y modelos

- **GPU:** RTX 5070, 12 GB VRAM
- **Ollama:** servicio systemd, corre siempre que la máquina está encendida

| Modelo | Tamaño | Rol |
|---|---|---|
| `agente-personal` (custom, sobre `qwen2.5:14b-instruct`) | 9 GB | Agente de organización personal, redacción, decisiones cotidianas |
| `qwen2.5-coder:14b` | ~9 GB | Analizador de código para el CLI (cabe completo en VRAM) |
| `qwen2.5-coder:32b` / `-custom` | 19 GB | Coding pesado, excede VRAM → offload parcial a RAM, más lento |
| `qwen2.5-coder:3b` | 1.9 GB | Coding rápido / autocompletado |
| `deepseek-r1:14b` | 9 GB | Razonamiento con chain-of-thought, debugging complejo |
| `llama3.2:3b` | 2.0 GB | Generalista ligero / respaldo |

> Ningún modelo traía `num_ctx` configurado por default (Ollama usa 2048 tokens si no se
> especifica) — esto se corrigió en `agente-personal` con `PARAMETER num_ctx 16384`.

## Componentes del stack

### 1. Ollama + Open WebUI
Motor de inferencia local + interfaz web de chat. Corre en Docker, actualizado vía
`docker pull` sobre el tag `main`. Ver `README-openwebui-maintenance.md` para comandos
de mantenimiento, diagnóstico y troubleshooting.

### 2. `agente-personal` (modelo custom)
Modelo basado en `qwen2.5:14b-instruct` con:
- Contexto ampliado a 16384 tokens
- System prompt que lo mantiene honesto sobre sus capacidades reales (no finge haber
  ejecutado acciones que no puede ejecutar)
- Temperatura 0.4 para balance entre creatividad y consistencia

Ver `README-agente-personal.md` para el Modelfile completo y el proceso de iteración
del prompt.

### 3. n8n (automatización)
Corre en Docker (`docker.n8n.io/n8nio/n8n`, puerto 5678). Permite crear workflows que:
- Se disparan por horario (Schedule Trigger) o webhook
- Llaman a Ollama vía el nodo nativo "Basic LLM Chain" / "Ollama Model"
- Pueden mandar resultados a Telegram (bot creado vía @BotFather)

**Limitación importante:** como la máquina se apaga cada noche, un Schedule Trigger a
hora fija no es confiable — se recomienda usar Webhook Trigger disparado manualmente o
al iniciar sesión, en vez de depender de que la PC esté prendida a una hora específica.

### 4. App de escritorio (`agente_app_v2.py`)
App nativa de Linux (Tkinter, sin dependencias externas) con:
- Chat de texto libre + botones de acciones rápidas
- **Tool calling real:** el modelo puede pedir leer/escribir archivos (dentro de un
  sandbox en `~/Documents/Agent/workspace`) o proponer comandos del sistema, que
  **siempre requieren confirmación explícita del usuario** antes de ejecutarse
- Se abre sola al iniciar sesión (configurado vía "Aplicaciones de inicio" de GNOME)
- Instalada como app nativa con ícono vía archivo `.desktop`

Ver `INSTALAR.md` (dentro de `agente_app/`) para el proceso de instalación completo,
incluyendo el troubleshooting de por qué el `.desktop` no arrancaba (se resolvió con
un reinicio, causa raíz no confirmada al 100% pero probablemente caché de GNOME).

### 5. CLI `analiza-proyecto` (tipo Claude Code casero)
Script instalado como comando global (`/usr/local/bin/analiza-proyecto`) que, parado
en la carpeta de un proyecto:

1. Recolecta estructura de archivos, `git log`, y contenido de código relevante
2. Manda ese contexto a `qwen2.5-coder:14b` para un análisis técnico
3. Manda ese análisis a `agente-personal` para redactar el README final en español
4. Pide confirmación antes de sobrescribir un README existente

A diferencia de la app de escritorio, este CLI **tiene acceso de lectura a cualquier
carpeta indicada** (no vive en un sandbox fijo) — decisión deliberada para poder
analizar cualquier proyecto real sin restricciones, aceptando el trade-off de menor
aislamiento a cambio de mayor flexibilidad.

Ver `INSTALAR_CLI.md` para instalación y uso, incluyendo cómo cambiar los modelos
usados (`CODER_MODEL` e `INSTRUCT_MODEL` al inicio del script).

## Diagrama general del flujo

```
                    ┌─────────────────┐
                    │  Ollama (motor) │
                    │  systemd service│
                    └────────┬────────┘
                             │
        ┌────────────────────┼────────────────────┐
        │                    │                    │
┌───────▼────────┐  ┌────────▼────────┐  ┌────────▼─────────┐
│  Open WebUI     │  │  App escritorio │  │  CLI              │
│  (chat web,     │  │  (chat + tools  │  │  analiza-proyecto │
│  Docker)        │  │  con sandbox)   │  │  (coder+instruct) │
└─────────────────┘  └─────────────────┘  └───────────────────┘
        │
┌───────▼────────┐
│  n8n            │
│  (automatización│
│  + Telegram)    │
└─────────────────┘
```

## Pendientes / siguiente fase (no iniciado)

- Conectar Gmail/Calendar como herramientas reales (requiere OAuth de Google, más
  fricción de setup que lo hecho hasta ahora)
- Integrar la app de escritorio con los workflows de n8n (actualmente son piezas
  separadas — la app habla directo a Ollama, n8n opera independiente)
- Resolver el problema de "la máquina se apaga cada noche" de forma más elegante que
  solo triggers manuales, si se vuelve necesario tener automatizaciones que sí requieran
  horario fijo
- Iterar los prompts de análisis/redacción del CLI conforme se use en proyectos reales
  (TacoSim, UNIT, etc.) y se identifiquen patrones de mejora
- Evaluar si vale la pena agregar tool calling nativo de Ollama (formato `<tool_call>`)
  en vez del protocolo de texto casero (`[ACCION:...]`) usado actualmente en la app de
  escritorio, para mayor robustez conforme crezcan las herramientas disponibles
