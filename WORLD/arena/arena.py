"""
Arena: The physical space where simulation occurs.
Provides positioning, obstacles, and environmental queries.
"""
from dataclasses import dataclass
from typing import Dict, List, Tuple, Optional
import enum

class TileType(enum.Enum):
    EMPTY = "empty"
    WALL = "wall"
    OBSTACLE = "obstacle"
    TRAP = "trap"
    SPAWN = "spawn"

@dataclass
class Tile:
    type: TileType
    x: int
    y: int
    trap_effect: Optional[str] = None

class Arena:
    def __init__(self, width: int = 20, height: int = 20):
        self.width = width
        self.height = height
        self.grid: Dict[Tuple[int, int], Tile] = {}
        self._initialize_default_arena()

    def _initialize_default_arena(self):
        for x in range(self.width):
            for y in range(self.height):
                self.grid[(x, y)] = Tile(type=TileType.EMPTY, x=x, y=y)
        
        # Add some walls
        for x in range(self.width):
            self.grid[(x, 0)] = Tile(type=TileType.WALL, x=x, y=0)
            self.grid[(x, self.height-1)] = Tile(type=TileType.WALL, x=x, y=self.height-1)
        for y in range(self.height):
            self.grid[(0, y)] = Tile(type=TileType.WALL, x=0, y=y)
            self.grid[(self.width-1, y)] = Tile(type=TileType.WALL, x=self.width-1, y=y)

        # Add obstacles/traps only when the configured map is large enough.
        for x, y in ((5, 5), (5, 6)):
            if 0 < x < self.width - 1 and 0 < y < self.height - 1:
                self.grid[(x, y)] = Tile(type=TileType.OBSTACLE, x=x, y=y)
        if self.width > 11 and self.height > 11:
            self.grid[(10, 10)] = Tile(type=TileType.TRAP, x=10, y=10, trap_effect="poison")

    def get_tile(self, x: int, y: int) -> Tile:
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.grid.get((x, y), Tile(type=TileType.EMPTY, x=x, y=y))
        return None

    def is_walkable(self, x: int, y: int) -> bool:
        tile = self.get_tile(x, y)
        if not tile: return False
        return tile.type in [TileType.EMPTY, TileType.SPAWN]

    def get_neighbors(self, x: int, y: int) -> List[Tuple[int, int]]:
        neighbors = []
        directions = [(0, 1), (0, -1), (1, 0), (-1, 0)]
        for dx, dy in directions:
            nx, ny = x + dx, y + dy
            if self.is_walkable(nx, ny):
                neighbors.append((nx, ny))
        return neighbors

    def get_distance(self, x1: int, y1: int, x2: int, y2: int) -> int:
        return abs(x1 - x2) + abs(y1 - y2)


class ASCIRenderer:
    """Retro ASCII arena renderer."""
    
    # Symbolic representations
    SYMBOLS = {
        "EMPTY": ".",
        "WALL": "#",
        "OBSTACLE": "X",
        "TRAP": "!",
        "SPAWN": "S",
        "WARRIOR": "@",
        "ENEMY": "E",
    }
    
    # Color codes (ANSI)
    COLORS = {
        "EMPTY": "\033[0m",
        "WALL": "\033[90m",
        "OBSTACLE": "\033[93m",
        "TRAP": "\033[91m",
        "SPAWN": "\033[92m",
        "WARRIOR": "\033[35m",
        "ENEMY": "\033[31m",
    }
    
    def __init__(self, arena: Arena):
        self.arena = arena
    
    def render(self, warriors: List = None, enemies: List = None) -> str:
        """Generate ASCII frame of the arena."""
        if warriors is None:
            warriors = []
        if enemies is None:
            enemies = []
        
        # Map positions to symbols
        pos_map = {}
        color_map = {}
        
        # Add environment
        for x in range(self.arena.width):
            for y in range(self.arena.height):
                tile = self.arena.get_tile(x, y)
                if tile:
                    pos_map[(x, y)] = self.SYMBOLS[tile.type.name]
                    color_map[(x, y)] = self.COLORS[tile.type.name]
        
        # Add warriors
        for w in warriors:
            if w.is_alive:
                pos_map[w.position] = self.SYMBOLS["WARRIOR"]
                color_map[w.position] = self.COLORS["WARRIOR"]
        
        # Add enemies
        for e in enemies:
            if e.is_alive:
                pos_map[e.position] = self.SYMBOLS["ENEMY"]
                color_map[e.position] = self.COLORS["ENEMY"]
        
        # Build output
        output = []
        
        # Header
        output.append("╔" + "═" * (self.arena.width * 2 + 1) + "╗")
        output.append("║" + " WARRIOR ROAD LIFE ".center(self.arena.width * 2) + "║")
        output.append("╠" + "═" * (self.arena.width * 2 + 1) + "╣")
        
        # Arena
        for y in range(self.arena.height):
            row = "║"
            for x in range(self.arena.width):
                symbol = pos_map.get((x, y), " ")
                row += f" {symbol} "
            row += "║"
            output.append(row)
        
        # Footer
        output.append("╚" + "═" * (self.arena.width * 2 + 1) + "╝")
        
        return "\n".join(output)
    
    def render_warrior_status(self, warrior, decisions: List = None) -> str:
        """Render warrior status panel."""
        if decisions is None:
            decisions = []
        
        status = f"""
┌─────────────────────────────────┐
│  {warrior.identity.name}                        │
├─────────────────────────────────┤
│  HP:    {warrior.health:5.1f}/{warrior.max_health:.1f}           │
│  STA:   {warrior.stamina:5.1f}/{warrior.max_stamina:.1f}           │
│  MANA:  {warrior.mana:5.1f}/{warrior.max_mana:.1f}           │
│  POS:   {warrior.position[0]:2d},{warrior.position[1]:2d}            │
│  GEN:   {warrior.genome.generation}                │
├─────────────────────────────────┤
│  DECISIONS:                    │
"""
        
        for decision in decisions[-5:]:
            action = decision.get('action', 'N/A')
            result = decision.get('result', 'N/A')
            status += f"│  {action:10s} → {result:10s}  │\n"
        
        status += "└─────────────────────────────────┘"
        return status
    
    def render_observations(self, observations: Dict) -> str:
        """Render observations panel."""
        obs = f"""
┌─────────────────────────────────┐
│  OBSERVATIONS                   │
├─────────────────────────────────┤
│  Enemy Distance: {observations.get('enemy_distance', 'N/A')}            │
│  Enemy HP:       {observations.get('enemy_health', 'N/A')}            │
│  Own HP:         {observations.get('own_health', 'N/A')}            │
│  Stamina:        {observations.get('stamina', 'N/A')}              │
│  Mana:           {observations.get('mana', 'N/A')}                │
└─────────────────────────────────┘
"""
        return obs
    
    def render_decisions(self, decisions: List[Dict]) -> str:
        """Render decision log."""
        log = "┌─────────────────────────────────┐\n"
        log += "│  DECISION LOG                   │\n"
        log += "├─────────────────────────────────┤\n"
        
        for d in decisions[-8:]:
            action = d.get('action', 'N/A')
            result = d.get('result', 'N/A')
            log += f"│  {action:12s} → {result:8s}  │\n"
        
        log += "└─────────────────────────────────┘"
        return log
