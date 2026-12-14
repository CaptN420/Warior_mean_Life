"""Thinker — livrable 3. Prédiction à 1 pas + validation des transitions.

L'IA du gladiateur est légère : règles + gènes, PAS de modèle de langage.
- Il prédit la prochaine action de l'ennemi depuis `past` (fréquences
  d'actions observées) + `present`, prédiction recalculée à chaque tick.
- Il PROPOSE une transition {actor, state_before, action}.
- Il la valide contre la table des transitions autorisées (défense en
  profondeur : Captain Deltas re-valide au niveau du noyau ; une transition
  absente de la table est rejetée des deux côtés).

La table des transitions vit ici : c'est la référence partagée entre le
thinker (qui propose) et l'interpréteur (qui vérifie).
"""

from collections import Counter

# ------------------------------------------------------------------ états/actions
STATES = ("FIGHT", "FLEE", "REST", "DEAD")
ACTIONS = ("attack", "defend", "flee", "rest", "return")

# Transitions autorisées : état -> ensemble des actions permises.
# DEAD est un état absorbant : aucune action permise.
TRANSITIONS = {
    "FIGHT": {"attack", "defend", "flee", "rest"},
    "FLEE": {"flee", "return"},
    "REST": {"rest", "flee", "return"},
    "DEAD": set(),
}

GENE_DEFAULTS = {
    "seuil_fuite": 0.30,      # ratio PV sous lequel on fuit
    "seuil_retour": 0.60,     # ratio PV au-dessus duquel on revient combattre
    "taille_memoire": 5,      # taille de la fenêtre `past`
    "seuil_urgence": 0.20,    # ratio PV sous lequel on se défend
}


def transition_allowed(state: str, action: str) -> bool:
    """Arbitre unique des transitions autorisées (utilisé par les deux couches)."""
    return action in TRANSITIONS.get(state, set())


def merge_genes(base: dict | None = None, override: dict | None = None) -> dict:
    """Gènes = défauts + base + override (déterministe)."""
    genes = dict(GENE_DEFAULTS)
    if base:
        genes.update(base)
    if override:
        genes.update(override)
    return genes


class Thinker:
    """Décideur 1 pas : prédiction de l'ennemi puis règle gène-pilotée."""

    def __init__(self, actor: str, genes: dict | None = None):
        self.actor = actor
        self.genes = merge_genes(None, genes)

    # -- prédiction à 1 pas --------------------------------------------------
    def predict_enemy_action(self, present: dict, past) -> str:
        """Prédit la prochaine action de l'ennemi depuis past + present.

        Fréquence empirique des actions de l'ennemi observées dans la fenêtre
        glissante (messages reçus) ; départage déterministe (lexicographique).
        Sans données dans la fenêtre : "attack" (priorité par défaut).
        """
        enemy = present["perception"]["enemy"]
        acts = [
            e["data"]["action"]
            for e in past
            if e["kind"] == "message" and e["data"].get("from") == enemy
        ]
        if not acts:
            return "attack"
        counts = Counter(acts)
        best = max(counts.values())
        return sorted(a for a, c in counts.items() if c == best)[0]

    # -- décision -------------------------------------------------------------
    def decide(self, present: dict, past):
        """Propose {actor, state_before, action}, ou None si pas de proposition.

        Le goal ("survivre") oriente les règles : fuir quand les PV baissent,
        revenir quand ils remontent, se défendre en urgence. La proposition
        est validée contre la table des transitions avant d'être retournée.
        """
        state = present["state"]
        if state == "DEAD":
            return None
        ratio = present["hp"] / present["max_hp"]
        g = self.genes
        enemy_pred = self.predict_enemy_action(present, past)

        if state == "FLEE":
            action = "return" if ratio >= g["seuil_retour"] else "flee"
        elif state == "FIGHT":
            if ratio < g["seuil_fuite"]:
                action = "flee"
            elif ratio < g["seuil_urgence"] or (
                enemy_pred == "attack" and ratio < g["seuil_urgence"] * 1.5
            ):
                action = "defend"
            else:
                action = "attack"
        elif state == "REST":
            action = "return" if ratio >= g["seuil_retour"] else "rest"
        else:
            return None

        # Validation thinker : une transition absente de la table n'est pas proposée.
        if not transition_allowed(state, action):
            return None
        return {"actor": self.actor, "state_before": state, "action": action}
