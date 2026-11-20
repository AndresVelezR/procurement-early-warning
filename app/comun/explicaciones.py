"""Convierte los motivos del modelo (SHAP) en frases que un auditor entiende, con el valor real del contrato."""
import math

# Segmentos UNSPSC más frecuentes en el alcance (primeros 2 dígitos del código de categoría).
SEGMENTOS = {
    "72": "servicios de construcción y mantenimiento", "81": "servicios de ingeniería e investigación",
    "80": "servicios de gestión y administración", "43": "tecnología e informática", "42": "equipo médico",
    "50": "alimentos y bebidas", "51": "medicamentos", "30": "materiales de construcción", "25": "vehículos",
    "44": "equipos y útiles de oficina", "53": "ropa y calzado", "46": "equipos de defensa y seguridad",
    "86": "servicios educativos", "85": "servicios de salud", "70": "servicios agrícolas y ambientales",
    "39": "equipo eléctrico e iluminación", "40": "sistemas de agua, gas y climatización", "41": "equipo de laboratorio",
    "47": "equipos y suministros de aseo", "56": "muebles", "60": "material educativo", "76": "aseo industrial",
    "77": "servicios ambientales", "78": "transporte y logística", "82": "publicidad y diseño", "83": "servicios públicos",
    "90": "alimentación, viajes y eventos", "92": "orden público y seguridad", "93": "servicios cívicos y comunitarios",
    "15": "combustibles", "27": "herramientas", "31": "componentes de manufactura", "32": "componentes electrónicos",
    "45": "impresión y fotografía", "49": "deportes y recreación", "52": "electrodomésticos", "55": "publicaciones",
    "10": "plantas y animales", "11": "minerales y textiles", "12": "químicos", "14": "papel", "22": "maquinaria de construcción",
    "24": "maquinaria para manejo de materiales", "26": "generación de energía", "95": "terrenos y edificaciones",
}


def _pct(x):
    return f"{100 * x:.0f} %"


def _num(x, dec=0):
    """Número con formato colombiano: punto de miles y coma decimal (1.234.567,8)."""
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def frase(var: str, fila: dict, p0: float, habitual: float | None = None) -> str:
    """habitual = la única referencia que ve el auditor («lo habitual»: tasa de desviación de los contratos terminados
    de 2025-2026, la validación del modelo en uso). p0 (tasa de los años de entrenamiento) es interna del modelo: con
    ella se suavizan las tasas históricas, pero no se muestra como «promedio» para no dar dos referencias distintas."""
    v = fila.get(var)
    nulo = v is None or (isinstance(v, float) and math.isnan(v))
    if var in ("ent_tasa_hist", "prov_tasa_hist"):
        quien = "La entidad" if var.startswith("ent") else "El proveedor"
        pre = var[:3] if var.startswith("ent") else "prov"
        n, d = fila.get(f"{pre}_contratos_previos") or 0, fila.get(f"{pre}_desviaciones_previas") or 0
        if not n:
            return f"{quien} no tiene contratos previos registrados: no hay historial con qué compararla."
        ref = f"; lo habitual es {_pct(habitual)}" if habitual is not None else ""
        return (f"{quien} registró adición o prórroga en {int(d)} de sus {int(n)} contratos previos "
                f"({_pct(d / n)}{ref}).")
    if var in ("ent_contratos_previos", "prov_contratos_previos"):
        quien = "La entidad" if var.startswith("ent") else "El proveedor"
        return f"{quien} tiene {int(v or 0)} contratos previos de estos tipos."
    if nulo:
        faltantes = {"duracion_pactada_dias": "El proceso no reportó la duración pactada.",
                     "log_precio_base": "El proceso no reportó precio base.",
                     "dias_publicacion_a_adjudicacion": "No hay fecha de adjudicación registrada."}
        return faltantes.get(var, f"Dato no reportado: {var.replace('_', ' ')}.")
    if var == "log_precio_base":
        return f"Precio base de $ {_num(math.expm1(v))} ({_num(math.expm1(v) / 1e6)} millones de pesos)."
    if var == "duracion_pactada_dias":
        return f"Plazo pactado de {_num(v)} días (~{_num(v / 30)} meses)."
    if var == "descuento_adjudicacion":
        return (f"Se adjudicó con {_pct(v)} de descuento frente al precio base." if v > 0.005
                else "Se adjudicó prácticamente por el precio base (sin descuento).")
    if var == "oferente_unico":
        return "Hubo un solo oferente." if v == 1 else "Hubo más de un oferente."
    if var == "proveedores_unicos_con":
        return f"Se presentaron {v:.0f} oferentes."
    if var == "dias_publicacion_a_firma":
        return f"Pasaron {v:.0f} días entre la publicación del proceso y la firma."
    if var == "dias_publicacion_a_adjudicacion":
        return f"Pasaron {v:.0f} días entre la publicación y la adjudicación."
    if var == "segmento_unspsc":
        return f"Lo que se compra: {SEGMENTOS.get(str(v), 'segmento UNSPSC ' + str(v))}."
    if var == "ley_garantias":
        return "Se firmó en periodo de Ley de Garantías." if v == 1 else "Se firmó fuera de Ley de Garantías."
    if var == "cierre_vigencia":
        return "Se firmó en noviembre o diciembre (cierre de vigencia)." if v == 1 else "Se firmó fuera del cierre de vigencia."
    if var == "mes_firma":
        return f"Mes de firma: {int(v)}."
    textos = {"tipo_de_contrato": "Tipo de contrato", "modalidad_de_contratacion": "Modalidad",
              "justificacion_modalidad_de": "Justificación de la modalidad", "departamento": "Departamento",
              "sector": "Sector", "orden": "Orden", "rama": "Rama", "origen_de_los_recursos": "Origen de los recursos",
              "destino_gasto": "Destino del gasto", "entidad_centralizada": "Tipo de entidad"}
    if var in textos:
        return f"{textos[var]}: {v}."
    binarias = {"es_grupo": "consorcio o unión temporal", "es_pyme": "proveedor pyme", "pago_adelantado": "pago adelantado",
                "recursos_pgn": "recursos del Presupuesto General", "recursos_sgp": "recursos del SGP",
                "recursos_regalias": "recursos de regalías"}
    if var in binarias:
        return f"{'Con' if v == 1 else 'Sin'} {binarias[var]}."
    return f"{var.replace('_', ' ').capitalize()}: {v:g}." if isinstance(v, (int, float)) else f"{var}: {v}."


def motivos(shap_fila, columnas: list, fila: dict, p0: float, k: int = 3, signo: int = 1,
            habitual: float | None = None) -> list:
    """Las k variables que más suben (signo=1) o bajan (signo=-1) el riesgo, en lenguaje claro."""
    orden = sorted(range(len(columnas)), key=lambda i: -signo * shap_fila[i])
    return [frase(columnas[i], fila, p0, habitual) for i in orden[:k] if signo * shap_fila[i] > 0]
