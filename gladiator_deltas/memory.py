"""Mémoire du gladiateur — livrable 2.

present : état courant + perception. Écrit UNIQUEMENT par l'interpréteur
          (tick_loop.py :: CaptainDeltas). Aucun autre module n'y touche.
past    : fenêtre glissante des N derniers CHANGEMENTS (N = gène
          taille_memoire, défaut 5). Seuls les changements sont retenus :
          transition, dégât (variation de PV, signe inclus), message reçu.
goal    : objectif persistant (défaut "survivre").

Déterministe : aucune horloge murale, aucune dépendance externe.
"""

from collections import deque

GOAL_DEFAULT = "survivre"

# Les seuls kinds de changement retenus dans `past`.
CHANGE_KINDS = ("transition", "damage", "message")


class GladiatorMemory:
    """Mémoire par gladiateur. La fenêtre est bornée par le gène taille_memoire.

    Conventions des événements (seuls les CHANGEMENTS y entrent) :
    - {"kind": "transition", "t": int, "data": {"from": str, "to": str}}
    - {"kind": "damage",     "t": int, "data": {"hp_self": int, "hp_enemy": int}}
      (signe : négatif = dégât, positif = soins ; "damage" couvre toute
      variation de PV, conformément à la spec "transition, dégât, message")
    - {"kind": "message",    "t": int, "data": {"from": str, "action": str,
      "outcome": str}}  (perception d'une action de l'ennemi)

    Les actions sans effet (no_effect) ne sont PAS des changements : elles
    ne sont pas retenues ici (elles sont en revanche journalisées).
    """

    def __init__(self, actor: str, genes: dict, goal: str = GOAL_DEFAULT):
        self.actor = actor
        self.taille_memoire = int(genes.get("taille_memoire", 5))
        self.past = deque(maxlen=self.taille_memoire)
        # Placeholder : sera rempli par CaptainDeltas (seul auteur de "present").
        self.present = {
            "actor": actor,
            "state": None,
            "hp": None,
            "max_hp": None,
            "guarding": False,
            "perception": {"enemy": None, "enemy_state": None, "enemy_hp": None},
        }
        self.goal = goal

    def record_change(self, event: dict) -> None:
        """Retient un changement dans la fenêtre glissante (FIFO : l'ancien
        élément est évincé dès que maxlen est atteint)."""
        kind = event.get("kind")
        if kind not in CHANGE_KINDS:
            raise ValueError(f"event kind inconnu: {kind!r}")
        self.past.append(event)

    def changes_of_kind(self, kind: str) -> list:
        return [e for e in self.past if e["kind"] == kind]

    def snapshot(self) -> dict:
        """Sérialisation complète (tests / debug)."""
        return {
            "actor": self.actor,
            "goal": self.goal,
            "taille_memoire": self.taille_memoire,
            "present": self.present,
            "past": list(self.past),
        }
