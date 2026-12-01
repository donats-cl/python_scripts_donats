from dataclasses import dataclass


@dataclass
class Item:
    id: int
    name: str
    type: str
    cost: int
    is_active: bool
    upgrades: list

    weapon: float
    tech_power: int
    health: int
    bonus_firerate: float

    bullet_resist: float
    spirit_resist: float

    damage: float
    cd: float
    ability_duration: float

    clip_size: float

    debuff_resisit: float
    ability_lifesteal: float

    cdr: float

    bonus_ability_duration: float

    def __repr__(self) -> str:
        return f"{self.name}({self.type})[{self.cost}]"

    def __str__(self) -> str:
        return f"{self.name}:\nType: {self.type}\nWeapon%: {self.weapon}\nSpirit: {self.tech_power}\nHealth: {self.health}\nFireRate: {self.bonus_firerate}\nClip Size: {self.clip_size}\n"
