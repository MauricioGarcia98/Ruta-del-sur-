"""Rutas del Sur: lógica de negocio compartida entre el simulador, el lakehouse (UDF/funciones de UC), los agentes y la app.

La regla del proyecto: el cálculo de una penalidad es UNA función determinística (`penalidades.calcular`). La usan el
simulador (para generar la verdad), la función de Unity Catalog (que llama el agente) y los tests. El agente nunca
"calcula" montos por su cuenta.
"""
