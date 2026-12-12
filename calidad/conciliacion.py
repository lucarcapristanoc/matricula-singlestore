"""Conciliación de conteos por corrida (sin doble conteo).

    leidas    = rechazadas + ganadoras + duplicadas_descartadas
    ganadoras = insertadas + actualizadas + sin_cambio

Las líneas vacías son ESTRUCTURA_INVALIDA (están dentro de `rechazadas`), no una categoría
adicional. `duplicadas_descartadas` son líneas válidas que perdieron el orden
(FEC_CARGA DESC, NOM_ARCHIVO, NUM_FILA) frente a otra línea válida de la misma corrida.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from comun.constantes import UMBRAL_TASA_RECHAZO


@dataclass(frozen=True)
class Conciliacion:
    leidas: int
    rechazadas: int
    ganadoras: int
    duplicadas_descartadas: int
    insertadas: int
    actualizadas: int
    sin_cambio: int

    @property
    def conciliadas(self) -> int:
        return self.rechazadas + self.ganadoras + self.duplicadas_descartadas

    @property
    def cuadra_lectura(self) -> bool:
        return self.leidas == self.conciliadas

    @property
    def cuadra_ganadoras(self) -> bool:
        return self.ganadoras == self.insertadas + self.actualizadas + self.sin_cambio

    @property
    def es_exacta(self) -> bool:
        return self.cuadra_lectura and self.cuadra_ganadoras

    @property
    def sin_datos(self) -> bool:
        return self.leidas == 0

    @property
    def tasa_rechazo(self) -> float | None:
        """rechazadas / leídas; None si la corrida no tiene datos."""
        return None if self.sin_datos else self.rechazadas / self.leidas

    def como_dict(self) -> dict:
        datos = asdict(self)
        datos.update(conciliadas=self.conciliadas, es_exacta=self.es_exacta, tasa_rechazo=self.tasa_rechazo)
        return datos


def evaluar_tasa(tasa: float | None, umbral: float = UMBRAL_TASA_RECHAZO) -> str:
    """PASS si <= umbral, FAIL si lo supera, WARN si no hay datos."""
    if tasa is None:
        return "WARN"
    return "PASS" if tasa <= umbral else "FAIL"
