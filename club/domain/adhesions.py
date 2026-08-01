"""Règles métier pures liées aux adhésions saisonnières."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class NatureAdhesion(StrEnum):
    NOUVELLE = "nouvelle"
    RENOUVELLEMENT = "renouvellement"
    READHESION = "readhesion"


@dataclass(frozen=True, slots=True)
class PeriodeSaison:
    debut: date
    fin: date

    def contient(self, valeur: date) -> bool:
        return self.debut <= valeur <= self.fin

    def borner(self, valeur: date) -> date:
        return min(max(valeur, self.debut), self.fin)


def nature_adhesion(*, a_un_historique: bool, presente_saison_precedente: bool) -> NatureAdhesion:
    """Détermine la nature d'une adhésion sans accès à Django ni à la base."""
    if not a_un_historique:
        return NatureAdhesion.NOUVELLE
    if presente_saison_precedente:
        return NatureAdhesion.RENOUVELLEMENT
    return NatureAdhesion.READHESION
