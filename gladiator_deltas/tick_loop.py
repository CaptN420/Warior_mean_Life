"""Boucle tick + interpréteur Captain Deltas — livrables 1 et noyau.

PRINCIPE
- L'IA du gladiateur est légère : règles + gènes (thinker.py), PAS de modèle
  de langage.
- À chaque tick : observer -> décider -> agir -> écrire un delta.
- Déterministe : graine fixée, combat rejouable à l'identique.

CAPTAIN DELTAS (interpréteur)
- Tout changement d'état passe par lui : aucun module ne modifie "present"
  ni le monde directement. Les observateurs ne reçoivent que des copies.
- Entrée : une proposition {actor, state_before, action}.
- Il valide la transition contre la table (thinker.TRANSITIONS), déclenche
  l'exécution (moteur pur `execute`), mesure l'état après, calcule le delta,
  écrit la ligne de journal, met à jour les mémoires ("present" + "past"),
  prend un snapshot à chaque mort.
- Aucun effet de bord hors journal/snapshots.
- Si l'état après == l'état avant alors qu'un changement était attendu :
  outcome = "no_effect" (action valide mais redondante : fuir en plein
  fuite, se défendre alors qu'on se défend déjà, soins à PV pleins).
  Une attaque manquée est un "fail" (tentative échouée, tirage rng effectué).
- Intégrité : compteur de révision + checksum sha256 du monde canonicalisé.
  Toute modification contournant l'interpréteur est détectée
  (verify_integrity), et les perceptions sont des copies profondes donc
  modification accidentelle impossible.
"""

import copy
import hashlib
import json
import os
import random

from journal import JournalWriter, SnapshotStore
from memory import GladiatorMemory
from thinker import ACTIONS, Thinker, merge_genes, transition_allowed

MAX_HP = 100
HIT_P = 0.70                # chance de toucher
DMG_RANGE = (8, 16)         # dégâts d'une attaque réussie
COUNTER_P = 0.40            # chance de contre-attaque ennemie (sur un coup porté)
COUNTER_RANGE = (4, 10)     # dégâts de la contre-attaque
HEAL_RANGE = (6, 12)        # soins d'un repos

ACTORS = ("gladiator_1", "gladiator_2")

# Gènes par défaut des deux gladiateurs (fixes -> déterministes).
DEFAULT_GENES = {
    "gladiator_1": {"seuil_fuite": 0.35, "seuil_retour": 0.65,
                    "taille_memoire": 5, "seuil_urgence": 0.25},
    "gladiator_2": {"seuil_fuite": 0.25, "seuil_retour": 0.50,
                    "taille_memoire": 8, "seuil_urgence": 0.15},
}


def new_state(hp: int = MAX_HP, max_hp: int = MAX_HP) -> dict:
    return {"hp": hp, "max_hp": max_hp, "state": "FIGHT", "guarding": False}


def other_actor(world: dict, actor: str) -> str:
    return next(a for a in world if a != actor)


# ----------------------------------------------------------------------------
# Moteur pur : (world, actor, action, rng) -> (new_world, delta, outcome)
# ----------------------------------------------------------------------------
def execute(world: dict, actor: str, action: str, rng: random.Random):
    """Exécute une action déjà validée. Fonction pure : aucun effet de bord.

    Les tirages rng ont lieu dans un ordre fixe (toucher, dégât, contre,
    dégât contre, soins) : rejouer le même journal avec le même état rng
    donne exactement le même résultat.
    """
    enemy = other_actor(world, actor)
    w = copy.deepcopy(world)
    before_state = w[actor]["state"]
    outcome = "no_effect"

    if action == "attack":
        if rng.random() < HIT_P:
            dmg = rng.randint(*DMG_RANGE)
            if w[enemy]["guarding"]:
                dmg = max(1, dmg // 2)      # la garde absorbe la moitié
                w[enemy]["guarding"] = False
            w[enemy]["hp"] -= dmg
            if rng.random() < COUNTER_P:
                cdmg = rng.randint(*COUNTER_RANGE)
                if w[actor]["guarding"]:
                    cdmg = max(1, cdmg // 2)
                    w[actor]["guarding"] = False
                w[actor]["hp"] -= cdmg
            outcome = "success"             # coup porté
        else:
            outcome = "fail"                # raté : le changement attendu n'a pas eu lieu
    elif action == "defend":
        if not w[actor]["guarding"]:
            w[actor]["guarding"] = True
            outcome = "success"
        else:
            outcome = "no_effect"           # déjà sous garde : rien ne change
    elif action == "flee":
        if before_state != "FLEE":
            w[actor]["state"] = "FLEE"
            outcome = "success"
        else:
            outcome = "no_effect"           # déjà en fuite : rien ne change
    elif action == "return":
        if before_state != "FIGHT":
            w[actor]["state"] = "FIGHT"
            outcome = "success"
        else:
            outcome = "no_effect"           # déjà au combat : rien ne change
    elif action == "rest":
        if w[actor]["hp"] < w[actor]["max_hp"]:
            heal = rng.randint(*HEAL_RANGE)
            w[actor]["hp"] = min(w[actor]["max_hp"], w[actor]["hp"] + heal)
            if before_state == "FIGHT":
                w[actor]["state"] = "REST"
            outcome = "success"
        else:
            outcome = "no_effect"           # PV pleins : les soins sont sans effet
    else:
        raise ValueError(f"action inconnue: {action!r}")

    # Mort : PV <= 0 -> DEAD (état absorbant, transition interdite ensuite).
    for a in (actor, enemy):
        if w[a]["hp"] <= 0:
            w[a]["hp"] = 0
            w[a]["state"] = "DEAD"

    # Delta mesuré sur l'état après (signe : négatif = perte, positif = gain).
    delta = {}
    for a in (actor, enemy):
        d = w[a]["hp"] - world[a]["hp"]
        if d:
            delta["hp_self" if a == actor else "hp_enemy"] = d

    # Règle spec : état après == état avant alors qu'un changement était
    # attendu -> no_effect. (Un "fail" reste un fail : tirage rng effectué,
    # tentative échouée.)
    if w == world and outcome == "success":
        outcome = "no_effect"
    return w, delta, outcome


# ----------------------------------------------------------------------------
# Captain Deltas : interpréteur, seul auteur des changements d'état
# ----------------------------------------------------------------------------
class CaptainDeltas:
    """Point d'entrée unique de tout changement d'état.

    Possède le monde, le rng, le journal, les snapshots et les mémoires.
    Toute proposition passe par apply() : validation -> exécution -> mesure
    -> delta -> journal -> mise à jour des mémoires -> snapshot si mort.
    """

    def __init__(self, world: dict, rng: random.Random, journal_path: str,
                 snapshots_path: str, snapshot_interval: int = 50,
                 seed=None):
        self._world = world                    # état autoritaire, jamais exposé brut
        self._rng = rng
        self._journal = JournalWriter(journal_path)
        self._snapshots = SnapshotStore(snapshots_path)
        self._interval = snapshot_interval
        self._seed = seed
        self._tick = 0
        self._revision = 0
        self._last_snapshot_id = None
        self._checksum = self._compute_checksum()
        self._memories = {}

    # -- intégrité -----------------------------------------------------------
    def _canonical(self) -> str:
        return json.dumps(
            {"world": self._world, "tick": self._tick, "revision": self._revision},
            sort_keys=True, separators=(",", ":"),
        )

    def _compute_checksum(self) -> str:
        return hashlib.sha256(self._canonical().encode("utf-8")).hexdigest()

    def verify_integrity(self) -> dict:
        """Recalcule le checksum : détecte toute modification contournant
        l'interpréteur (mutation directe du monde, vol de référence...)."""
        actual = self._compute_checksum()
        return {"ok": actual == self._checksum,
                "expected": self._checksum, "actual": actual,
                "revision": self._revision}

    def _seal(self) -> None:
        self._revision += 1
        self._checksum = self._compute_checksum()

    # -- accès en lecture seule ----------------------------------------------
    def world(self) -> dict:
        return copy.deepcopy(self._world)

    def world_state(self, actor: str) -> str:
        return self._world[actor]["state"]

    def perception(self, actor: str) -> dict:
        """Perception de l'acteur : copie profonde de "present" (lecture seule).
        La modifier ne touche ni le monde ni la mémoire."""
        return copy.deepcopy(self._memories[actor].present)

    def memories_snapshot(self) -> dict:
        return {a: m.snapshot() for a, m in self._memories.items()}

    def begin_tick(self, t: int) -> None:
        self._tick = t

    # -- mémoires : "present" écrit ici, et ici seulement --------------------
    def attach_memories(self, memories: dict) -> None:
        self._memories = memories
        for actor in self._memories:
            self._update_present(actor)

    def _update_present(self, actor: str) -> None:
        mem = self._memories[actor]
        enemy = other_actor(self._world, actor)
        me = self._world[actor]
        mem.present = {
            "actor": actor,
            "state": me["state"],
            "hp": me["hp"],
            "max_hp": me["max_hp"],
            "guarding": me["guarding"],
            "perception": {
                "enemy": enemy,
                "enemy_state": self._world[enemy]["state"],
                "enemy_hp": self._world[enemy]["hp"],
            },
        }

    # -- snapshots ------------------------------------------------------------
    def take_snapshot(self, reason: str = "periodic", deaths=None) -> str:
        snap_id = "snap_%04d" % self._snapshots.count
        rng_state = self._rng.getstate()
        snapshot = {
            "snapshot_id": snap_id,
            "t": self._tick,
            "reason": reason,
            "seed": self._seed,
            "world": copy.deepcopy(self._world),
            # getstate() = (version, tuple(625 ints), gauss_next) -> JSON-safe
            "rng_state": [rng_state[0], list(rng_state[1]), rng_state[2]],
        }
        if deaths:
            snapshot["deaths"] = list(deaths)
        self._snapshots.save(snapshot)
        self._last_snapshot_id = snap_id
        return snap_id

    # -- rejet ----------------------------------------------------------------
    @staticmethod
    def _reject(proposal: dict, reason: str) -> dict:
        """Une transition rejetée n'est PAS exécutée et JOURNALISÉE : aucun
        changement d'état n'a eu lieu, donc rien à écrire dans le journal."""
        return {"rejected": True, "reason": reason, "proposal": proposal}

    # -- entry point -----------------------------------------------------------
    def apply(self, proposal: dict) -> dict:
        """Applique une proposition {actor, state_before, action}.

        Chaîne : validation (acteur, action, fraîcheur, table des transitions)
        -> exécution pure -> mesure -> delta -> journal -> mémoires ->
        snapshot si mort.
        """
        actor = proposal.get("actor")
        action = proposal.get("action")
        state_before = proposal.get("state_before")

        if actor not in self._world:
            return self._reject(proposal, "unknown_actor")
        if action not in ACTIONS:
            return self._reject(proposal, "unknown_action")
        if self._world[actor]["state"] != state_before:
            return self._reject(proposal, "stale_state_before")
        if not transition_allowed(state_before, action):
            return self._reject(proposal, "transition_not_allowed")

        new_world, delta, outcome = execute(self._world, actor, action, self._rng)
        self._world = new_world
        self._seal()

        t = self._tick
        enemy = other_actor(self._world, actor)
        after = self._world[actor]

        # Ligne de journal : format imposé, TOUTES les actions écrites,
        # y compris les no_effect.
        line = {
            "clock": "tick",
            "t": t,
            "actor": actor,
            "state_before": state_before,
            "action": action,
            "delta": delta,
            "outcome": outcome,
            "snapshot_id": self._last_snapshot_id,
        }
        self._journal.write(line)

        # Mémoires : seuls les CHANGEMENTS sont retenus.
        if after["state"] != state_before:
            self._memories[actor].record_change({
                "kind": "transition", "t": t,
                "data": {"from": state_before, "to": after["state"]},
            })
        if delta:
            self._memories[actor].record_change({
                "kind": "damage", "t": t, "data": dict(delta),
            })
        # L'ennemi perçoit l'action : message reçu (même sans effet).
        self._memories[enemy].record_change({
            "kind": "message", "t": t,
            "data": {"from": actor, "action": action, "outcome": outcome},
        })
        # "present" est mis à jour ici, exclusivement.
        for a in self._memories:
            self._update_present(a)

        # Snapshot à chaque mort.
        deaths = [a for a in self._world if self._world[a]["state"] == "DEAD"]
        if deaths:
            self.take_snapshot(reason="death", deaths=deaths)

        return {"rejected": False, "delta": delta, "outcome": outcome,
                "state_after": after["state"], "line": line}

    def close(self) -> None:
        self._journal.close()
        self._snapshots.close()


# ----------------------------------------------------------------------------
# Livrable 1 : la boucle tick (observer -> décider -> agir -> enregistrer)
# ----------------------------------------------------------------------------
def _any_dead(captain: CaptainDeltas) -> bool:
    return any(captain.world_state(a) == "DEAD" for a in ACTORS)


def run_combat(seed: int = 42, genes: dict | None = None,
               out_dir: str = "combat_out", max_ticks: int = 300,
               snapshot_interval: int = 50, max_hp: int = MAX_HP) -> dict:
    """Combat complet, déterministe : même graine -> même journal, octet près.

    Chaque tick : pour chaque gladiateur vivant, observer (perception en
    copie), décider (thinker), agir + enregistrer (Captain Deltas).
    Snapshot initial à t=0, snapshot périodique tous les `snapshot_interval`
    ticks, snapshot à chaque mort. Le combat s'arrête à la première mort.
    """
    os.makedirs(out_dir, exist_ok=True)
    journal_path = os.path.join(out_dir, "journal.jsonl")
    snapshots_path = os.path.join(out_dir, "snapshots.jsonl")
    for p in (journal_path, snapshots_path):
        if os.path.exists(p):
            os.remove(p)  # démo/test : fichiers frais pour comparaison octet

    rng = random.Random(seed)
    world = {a: new_state(max_hp, max_hp) for a in ACTORS}
    captain = CaptainDeltas(world, rng, journal_path, snapshots_path,
                            snapshot_interval=snapshot_interval, seed=seed)

    gene_sets = genes or DEFAULT_GENES
    memories = {a: GladiatorMemory(a, gene_sets.get(a, {})) for a in ACTORS}
    thinkers = {a: Thinker(a, gene_sets.get(a, {})) for a in ACTORS}
    captain.attach_memories(memories)
    captain.take_snapshot(reason="initial")  # snap_0000, t=0

    ticks_run = 0
    for t in range(1, max_ticks + 1):
        captain.begin_tick(t)
        ticks_run = t
        for actor in ACTORS:
            if captain.world_state(actor) == "DEAD":
                continue
            # 1. OBSERVER : perception lecture seule (copie profonde).
            present = captain.perception(actor)
            # 2. DÉCIDER : règles + gènes, prédiction 1 pas recalculée.
            proposal = thinkers[actor].decide(present, memories[actor].past)
            if proposal is None:
                continue
            # 3. AGIR + 4. ENREGISTRER : tout passe par l'interpréteur.
            captain.apply(proposal)
        # Snapshot périodique (avant le test d'arrêt : le tick courant est journalisé).
        if t % snapshot_interval == 0:
            captain.take_snapshot(reason="periodic")
        if _any_dead(captain):
            break

    integrity = captain.verify_integrity()
    result = {
        "seed": seed,
        "ticks": ticks_run,
        "journal": JournalWriter.read(journal_path),
        "snapshots": SnapshotStore.read(snapshots_path),
        "final_world": captain.world(),
        "memories": captain.memories_snapshot(),
        "integrity_ok": integrity["ok"],
    }
    captain.close()
    return result


# ----------------------------------------------------------------------------
# Rejeu depuis un snapshot : reconstruction déterministe
# ----------------------------------------------------------------------------
def replay_from_snapshot(snapshot: dict, journal_lines: list) -> dict:
    """Reconstruit l'état final depuis un snapshot + les deltas qui suivent.

    Ré-exécute chaque action via le même moteur pur avec le même état rng :
    résultat identique. Renvoie (world, applied, mismatches) où mismatches
    compte les lignes dont le delta/outcome recalculé diffère du journal.
    """
    world = copy.deepcopy(snapshot["world"])
    rng = random.Random()
    st = snapshot["rng_state"]
    rng.setstate((st[0], tuple(st[1]), st[2]))
    t0 = snapshot["t"]
    applied = 0
    mismatches = 0
    for line in journal_lines:
        if line["t"] <= t0:
            continue
        world, delta, outcome = execute(world, line["actor"], line["action"], rng)
        applied += 1
        if delta != line["delta"] or outcome != line["outcome"]:
            mismatches += 1
    return {"world": world, "applied": applied, "mismatches": mismatches}


# ----------------------------------------------------------------------------
# Démo
# ----------------------------------------------------------------------------
def main() -> None:
    result = run_combat(seed=42, out_dir=os.path.join(os.path.dirname(
        os.path.abspath(__file__)), "combat_out"))
    print(f"Combat terminé en {result['ticks']} ticks (seed=42)")
    for line in result["journal"]:
        print(json.dumps(line, sort_keys=True))
    print("État final :", json.dumps(result["final_world"], sort_keys=True))
    print("Snapshots  :", [(s["snapshot_id"], s["t"], s["reason"])
                           for s in result["snapshots"]])
    print("Intégrité monde : OK" if result["integrity_ok"] else "Intégrité monde : FAIL")


if __name__ == "__main__":
    main()
