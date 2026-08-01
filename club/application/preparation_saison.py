"""Contrats du cas d'utilisation « préparer la saison suivante ».

La migration de la logique actuelle vers ce module sera réalisée progressivement,
après ajout des tests de caractérisation correspondants.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class DecisionRenouvellement:
    adherent_id: int
    renouveler: bool
    date_adhesion: date
    profil: str
    inclure_statistiques: bool
