"""
Límites legales de las desviaciones, por tipo de contrato. Lo usan la base (vista v_contratos) y la API.

VALOR (adiciones):
  Regla general · Ley 80 de 1993, art. 40, parágrafo: un contrato no puede adicionarse en más del 50 % de su valor
                  inicial EXPRESADO EN SALARIOS MÍNIMOS (SMMLV). Por eso el % se mide en SMMLV y no en pesos: un
                  contrato firmado en 2025 (SMMLV $ 1.423.500) y adicionado en 2026 (SMMLV $ 1.750.905) puede
                  sumar hasta ≈ 61,5 % en pesos sin pasar el tope.
                  Aplica a obra, consultoría, suministros y compraventa del Estatuto General de Contratación.
  Interventoría · Ley 1474 de 2011, art. 85: si se prorroga junto con el contrato que vigila, su valor se ajusta a
                  esas obligaciones SIN el tope del 50 %. No se puede saber desde SECOP si fue así: se avisa, no se
                  marca como exceso.
  Obra          · Agencia Nacional de Contratación (concepto C-017 de 2025, siguiendo al Consejo de Estado): las
                  mayores cantidades de obra en contratos a precios unitarios no son adición y no cuentan para el
                  tope; las obras adicionales sí. SECOP no distingue unas de otras: un exceso en obra es "posible".
  Régimen especial (modalidad "Contratación régimen especial"): la entidad no se rige por la Ley 80 sino por su
                  manual de contratación (empresas de servicios públicos, ESE, universidades, etc.): no aplica el tope.
PLAZO (prórrogas): la ley no fija un porcentaje máximo. La prórroga debe pactarse antes de que venza el plazo, estar
                  justificada y no cambiar el objeto del contrato.

Aproximación (conservadora): el valor actual se convierte con el SMMLV del año de la PRIMERA adición en valor. Si hubo
adiciones en años posteriores, el % real en SMMLV es igual o menor que el calculado.
"""

TOPE_ADICION = 0.50
CERCA_DEL_TOPE = 0.45
# Salario mínimo mensual legal vigente (decretos anuales del Gobierno Nacional). 2026: Decreto 1469 de 2025.
SMMLV = {2021: 908_526, 2022: 1_000_000, 2023: 1_160_000, 2024: 1_300_000, 2025: 1_423_500, 2026: 1_750_905}


def smmlv(anio):
    if anio is None:
        return None
    return SMMLV.get(int(anio), SMMLV[max(SMMLV)] if int(anio) > max(SMMLV) else SMMLV[min(SMMLV)])


def smmlv_sql(columna_anio: str) -> str:
    """El mismo diccionario como expresión SQL (una sola fuente de verdad para la base y la API)."""
    casos = " ".join(f"WHEN {a} THEN {v}" for a, v in SMMLV.items())
    return (f"(CASE {columna_anio} {casos} ELSE CASE WHEN {columna_anio} > {max(SMMLV)} THEN {SMMLV[max(SMMLV)]} "
            f"ELSE {SMMLV[min(SMMLV)]} END END)")


def es_regimen_especial(modalidad) -> bool:
    return "régimen especial" in str(modalidad or "").lower()


def pct_en_smmlv(valor_inicial, anio_firma, valor_actual, anio_adicion):
    """Cuánto creció el contrato medido en salarios mínimos (la unidad de la ley). None si no se puede calcular."""
    if not valor_inicial or not valor_actual or valor_inicial <= 0 or not anio_firma or not anio_adicion:
        return None
    r = (valor_actual / smmlv(anio_adicion)) / (valor_inicial / smmlv(anio_firma)) - 1
    return r if -0.01 <= r <= 5 else None


def tope_legal(tipo, modalidad, pct_smmlv):
    """Qué dice la ley para ESTE contrato y dónde está frente al tope. Devuelve estado y una frase corta."""
    if es_regimen_especial(modalidad):
        return {"estado": "no_aplica", "texto": "Régimen especial: no aplica el tope de la Ley 80; rige el manual de "
                                                "contratación de la entidad."}
    if tipo == "Interventoría":
        base = "Interventoría: sin tope del 50 % si se prorrogó junto con el contrato vigilado (Ley 1474, art. 85)."
        return {"estado": "excepcion" if (pct_smmlv or 0) > TOPE_ADICION else "dentro", "texto": base}
    nota_obra = (" En obra a precios unitarios, las mayores cantidades de obra no cuentan (concepto C-017 de 2025)."
                 if tipo == "Obra" else "")
    if pct_smmlv is None:
        return {"estado": "sin_dato", "texto": "Tope: 50 % del valor inicial en SMMLV (Ley 80, art. 40)." + nota_obra}
    if pct_smmlv > TOPE_ADICION:
        estado = "posible_exceso" if tipo == "Obra" else "excede"
    elif pct_smmlv >= CERCA_DEL_TOPE:
        estado = "cerca"
    else:
        estado = "dentro"
    return {"estado": estado, "texto": "Tope: 50 % del valor inicial en SMMLV (Ley 80, art. 40)." + nota_obra}
