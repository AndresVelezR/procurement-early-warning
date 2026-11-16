"""
Variables del modelo: una sola definición que comparten el entrenamiento y la API.
Si el entrenamiento y la API calcularan las variables con código distinto, el modelo recibiría en
producción algo diferente a lo que vio al entrenar ("training-serving skew"). Por eso viven aquí.
"""
import numpy as np
import pandas as pd

CATEGORICAS = [
    "tipo_de_contrato", "modalidad_de_contratacion", "justificacion_modalidad_de", "orden", "sector",
    "rama", "departamento", "entidad_centralizada", "segmento_unspsc", "origen_de_los_recursos",
    "destino_gasto",
]
NUMERICAS = [
    "mes_firma", "cierre_vigencia", "ley_garantias", "dias_publicacion_a_firma",
    "dias_publicacion_a_adjudicacion", "log_precio_base", "descuento_adjudicacion",
    "duracion_pactada_dias", "proveedores_invitados", "proveedores_que_manifestaron",
    "respuestas_al_procedimiento", "proveedores_unicos_con", "oferente_unico", "numero_de_lotes",
    "es_grupo", "es_pyme", "pago_adelantado", "recursos_pgn", "recursos_sgp", "recursos_regalias",
    "prov_contratos_previos", "ent_contratos_previos",
    # derivadas (se calculan en agregar_tasas_historicas)
    "prov_tasa_hist", "ent_tasa_hist",
]
VARIABLES = CATEGORICAS + NUMERICAS

NOMBRES_LEGIBLES = {
    "tipo_de_contrato": "Tipo de contrato", "modalidad_de_contratacion": "Modalidad de contratación",
    "justificacion_modalidad_de": "Justificación de la modalidad", "orden": "Orden (nacional/territorial)",
    "sector": "Sector", "rama": "Rama", "departamento": "Departamento",
    "entidad_centralizada": "Entidad centralizada", "segmento_unspsc": "Segmento UNSPSC (qué se compra)",
    "origen_de_los_recursos": "Origen de los recursos", "destino_gasto": "Destino del gasto",
    "mes_firma": "Mes de firma", "cierre_vigencia": "Firmado en noviembre-diciembre",
    "ley_garantias": "Firmado en Ley de Garantías", "dias_publicacion_a_firma": "Días de publicación a firma",
    "dias_publicacion_a_adjudicacion": "Días de publicación a adjudicación",
    "log_precio_base": "Precio base (log)", "descuento_adjudicacion": "Descuento frente al precio base",
    "duracion_pactada_dias": "Duración pactada (días)", "proveedores_invitados": "Proveedores invitados",
    "proveedores_que_manifestaron": "Proveedores que manifestaron interés",
    "respuestas_al_procedimiento": "Respuestas al procedimiento",
    "proveedores_unicos_con": "Oferentes únicos", "oferente_unico": "Un solo oferente",
    "numero_de_lotes": "Número de lotes", "es_grupo": "Consorcio o unión temporal", "es_pyme": "Proveedor pyme",
    "pago_adelantado": "Pago adelantado", "recursos_pgn": "Recursos del PGN", "recursos_sgp": "Recursos del SGP",
    "recursos_regalias": "Recursos de regalías", "prov_contratos_previos": "Contratos previos del proveedor",
    "ent_contratos_previos": "Contratos previos de la entidad",
    "prov_tasa_hist": "Tasa histórica de desviación del proveedor",
    "ent_tasa_hist": "Tasa histórica de desviación de la entidad",
}


def agregar_tasas_historicas(df: pd.DataFrame, p0: float, m: float = 20.0) -> pd.DataFrame:
    """Tasa histórica con suavizado bayesiano: (desviaciones + m*p0) / (contratos + m).
    Un proveedor con 1 contrato desviado de 1 no tiene "100 % de riesgo": con pocos datos, la tasa se
    acerca a la tasa general p0; con muchos datos, pesa su propia historia. m = "contratos imaginarios"."""
    df = df.copy()
    for pre in ("prov", "ent"):
        n = df[f"{pre}_contratos_previos"].fillna(0)
        d = df[f"{pre}_desviaciones_previas"].fillna(0)
        df[f"{pre}_tasa_hist"] = (d + m * p0) / (n + m)
    return df


def a_matriz(df: pd.DataFrame, categorias: dict) -> pd.DataFrame:
    """Deja solo las variables, con las categorías fijas del entrenamiento (las nuevas -> NaN)."""
    X = df.reindex(columns=VARIABLES).copy()
    for c in CATEGORICAS:
        X[c] = pd.Categorical(X[c].astype("object"), categories=categorias[c])
    for c in NUMERICAS:
        X[c] = pd.to_numeric(X[c], errors="coerce").astype("float64")
    return X


def motivos_principales(shap_fila: np.ndarray, columnas: list, k: int = 3) -> list:
    """Los k factores que más EMPUJAN el riesgo hacia arriba en un contrato (SHAP positivo más alto)."""
    orden = np.argsort(-shap_fila)
    return [NOMBRES_LEGIBLES.get(columnas[i], columnas[i]) for i in orden[:k] if shap_fila[i] > 0]
