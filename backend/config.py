# Modelos por tarea. Cambiar de modelo = editar una línea.
MODELO_NARRACION = "claude-haiku-5-5"    # prueba "claude-sonnet-5-5" si la narración queda plana
MODELO_RESUMEN = "claude-haiku-5-5"
MODELO_IMAGEN_PROMPT = "claude-haiku-5-5"
MODELO_GUIA = "claude-sonnet-5-5"   # fusión y revisión de la guía; pon "claude-haiku-5-5" para ahorrar

# Selector de longitud de las descripciones
DETALLE = {
    "breve":    {"palabras": "40-70",   "max_tokens": 800,
                 "estilo": "Conciso y claro. Solo lo imprescindible, sin florituras."},
    "normal":   {"palabras": "100-160", "max_tokens": 1500,
                 "estilo": "Equilibrado: ambiente, elementos relevantes y opciones evidentes."},
    "detallada": {"palabras": "220-350", "max_tokens": 2500,
                  "estilo": "Épico y evocador: ambiente sensorial, tono heroico, detalles vívidos."},
}


def thinking_off(modelo):
    """Parámetro 'thinking' para apagar el razonamiento previo, según el modelo.
    Verificado en la documentación de Anthropic:
      - Haiku 5.5: acepta {"type": "disabled"}
      - Sonnet 5.5: rechaza 'disabled' (400); se usa {"type": "between_tools"}
      - Otros (p. ej. Opus 5.5): no se puede apagar → no se envía el parámetro."""
    if "haiku-5-5" in modelo:
        return {"type": "disabled"}
    if "sonnet-5-5" in modelo:
        return {"type": "between_tools"}
    return None