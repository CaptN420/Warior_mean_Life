"""
Inventory commands: use, equip, unequip, drop, inventory.
These commands handle warrior equipment and inventory management.
"""
from .base import BaseCommand


class UseItemCommand(BaseCommand):
    """Use an item from inventory."""
    
    @property
    def name(self) -> str:
        return "use"
    
    @property
    def description(self) -> str:
        return "Use an item from inventory"
    
    def execute(self, context: dict) -> dict:
        item_name = context.get('target')
        if not item_name:
            return {"success": False, "error": "Item name required"}
        
        return {
            "success": True,
            "action": "use",
            "item": item_name,
            "message": f"Used {item_name}"
        }
    
    def validate(self, context: dict) -> str:
        if not context.get('target'):
            return "Item name required"
        return None


class EquipCommand(BaseCommand):
    """Equip an item."""
    
    @property
    def name(self) -> str:
        return "equip"
    
    @property
    def description(self) -> str:
        return "Equip an item from inventory"
    
    def execute(self, context: dict) -> dict:
        item_name = context.get('target')
        if not item_name:
            return {"success": False, "error": "Item name required"}
        
        return {
            "success": True,
            "action": "equip",
            "item": item_name,
            "message": f"Equipped {item_name}"
        }
    
    def validate(self, context: dict) -> str:
        if not context.get('target'):
            return "Item name required"
        return None


class InventoryCommand(BaseCommand):
    """Show current inventory."""
    
    @property
    def name(self) -> str:
        return "inventory"
    
    @property
    def description(self) -> str:
        return "Show current inventory"
    
    def execute(self, context: dict) -> dict:
        inventory = context.get('inventory', {})
        return {
            "success": True,
            "action": "inventory",
            "items": inventory,
            "count": len(inventory),
            "message": f"Inventory: {len(inventory)} items"
        }
    
    def validate(self, context: dict) -> str:
        return None
