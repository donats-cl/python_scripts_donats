from dataclasses import dataclass

from item import Item


@dataclass
class Hero:
    bullet_dmg: float
    ammo: int
    bps: float
    reload_time: float
    l_meele: int
    h_meele: int

    health: int
    move_speed: float
    sprint_speed: float
    spirit: int

    items: list[Item]
